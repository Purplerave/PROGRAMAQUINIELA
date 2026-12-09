"""Pruebas unitarias de rutas de Liga M y Dixon-Coles sin tocar su lógica."""

import csv
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from scripts.motor import dixon_coles, ligam_model, pleno_model


def test_canon_ligam_normaliza_alias_acentos_y_nombres_desconocidos():
    assert ligam_model.canon_ligam("Ath. Madrid") == "atletico"
    assert ligam_model.canon_ligam("Real Sociedad") == "rso"
    assert ligam_model.canon_ligam("Club Real Sociedad B") == "rso"
    assert ligam_model.canon_ligam("Córdoba CF") == "cordoba"
    assert ligam_model.canon_ligam("Club Inventado") == "club inventado"


def _write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=["Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"]
        )
        writer.writeheader()
        writer.writerows(rows)


def test_cargar_historico_omite_partidos_malos_y_ordena_ligas_y_temporadas(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(ligam_model, "ROOT", tmp_path)
    monkeypatch.setattr(
        ligam_model,
        "TEMPORADAS",
        [("PRIMERA", ["2324.csv", "2425.csv", "missing.csv"]), ("SEGUNDA", ["2425.csv"])],
    )
    _write_csv(
        tmp_path / "DATOS/historico_raw/PRIMERA/SP1_2324.csv",
        [
            {"Date": "14/08/2024", "HomeTeam": "Ath Madrid", "AwayTeam": "Sociedad", "FTHG": "2", "FTAG": "1"},
            {"Date": "fecha", "HomeTeam": "A", "AwayTeam": "B", "FTHG": "1", "FTAG": "0"},
            {"Date": "15/08/2024", "HomeTeam": "A", "AwayTeam": "B", "FTHG": "no-numero", "FTAG": "0"},
        ],
    )
    _write_csv(
        tmp_path / "DATOS/historico_raw/PRIMERA/SP1_2425.csv",
        [{"Date": "01/08/2024", "HomeTeam": "Celta", "AwayTeam": "Betis", "FTHG": "0", "FTAG": "0"}],
    )
    _write_csv(
        tmp_path / "DATOS/historico_raw/SEGUNDA/SP2_2425.csv",
        [{"Date": "02/08/2024", "HomeTeam": "La Coruna", "AwayTeam": "Cadiz", "FTHG": "1", "FTAG": "3"}],
    )

    matches = ligam_model.cargar_historico()

    assert len(matches) == 3
    assert [match["fecha"] for match in matches] == sorted(match["fecha"] for match in matches)
    assert matches[-1]["local"] == "atletico"
    assert matches[-1]["visitante"] == "rso"
    assert matches[0]["local"] == "celta"
    assert matches[1]["local"] == "deportivo"
    assert [match["gh"] for match in matches] == [0, 1, 2]


def test_ajustar_entrena_ratings_desde_partidos_sinteticos():
    matches = [
        {"fecha": datetime(2024, 1, day), "local": home, "visitante": away, "gh": hg, "ga": ag}
        for day, home, away, hg, ag in [
            (1, "a", "b", 2, 0),
            (2, "b", "c", 1, 1),
            (3, "c", "a", 0, 1),
            (4, "a", "c", 1, 0),
            (5, "b", "a", 0, 2),
            (6, "c", "b", 1, 0),
        ]
    ]

    ratings, mu, gamma = ligam_model.ajustar(matches)

    assert set(ratings) == {"a", "b", "c"}
    assert all(set(rating) == {"att", "def"} for rating in ratings.values())
    assert np.isfinite([mu, gamma, *[v for rating in ratings.values() for v in rating.values()]]).all()


def test_ajustar_falla_explicita_si_optimizador_no_converge(monkeypatch):
    matches = [
        {"fecha": datetime(2024, 1, 1), "local": "a", "visitante": "b", "gh": 1, "ga": 0}
    ]
    monkeypatch.setattr(
        ligam_model,
        "minimize",
        lambda objective, x0, method: SimpleNamespace(
            success=False, x=x0, message="convergencia simulada"
        ),
    )

    with pytest.raises(RuntimeError, match="convergencia simulada"):
        ligam_model.ajustar(matches)


def test_probs_1x2_suman_uno_y_predecir_informa_fallback_por_equipo():
    p1, px, p2 = ligam_model.probs_1x2(1.35, 0.9)
    result = ligam_model.predecir(
        "Ath Madrid", "Equipo sin historial", {"atletico": {"att": 0.1, "def": -0.1}}, 0.2, 0.15
    )

    assert p1 + px + p2 == pytest.approx(1.0)
    assert all(0 <= p <= 1 for p in (p1, px, p2))
    assert result["local"] == "Ath Madrid"
    assert result["fuente_ratings"] == "fitted_ligam vs NEUTRO_sin_historial"
    assert result["signo"] in {"1", "X", "2"}
    assert result["p1"] + result["px"] + result["p2"] == pytest.approx(1.0, abs=0.002)


def test_tau_matriz_aplica_formulas_a_los_cuatro_marcadores_bajos():
    lam_h = np.array([1.5, 0.8])
    lam_a = np.array([1.2, 1.1])

    tau = dixon_coles.dc_tau_matrix(lam_h, lam_a, rho=0.1, goals=3)

    assert tau.shape == (2, 3, 3)
    assert tau[0, 0, 0] == pytest.approx(1 - 1.5 * 1.2 * 0.1)
    assert tau[0, 1, 0] == pytest.approx(1 + 1.5 * 0.1)
    assert tau[1, 0, 1] == pytest.approx(1 + 1.1 * 0.1)
    assert tau[1, 1, 1] == pytest.approx(1 - 0.1)
    assert tau[0, 2, 2] == 1.0


def test_dc_score_probs_recorta_factor_negativo_y_normaliza_resultados():
    probs = dixon_coles.dc_score_probs([3.0, 1.2], [3.0, 0.7], rho=0.3, max_goals=5)

    assert probs.shape == (2, 6, 6)
    assert np.all(probs > 0)
    np.testing.assert_allclose(probs.sum(axis=(1, 2)), 1.0)


def test_dc_1x2_y_top_scorelines_resumen_matriz_de_marcadores():
    outcomes = dixon_coles.dc_1x2([1.4, 0.8], [0.7, 1.3], rho=-0.08, max_goals=5)
    top = dixon_coles.top_scorelines([0.2, 1.1], [0.2, 0.9], rho=0.0, max_goals=5, top_n=2)

    assert outcomes.shape == (2, 3)
    np.testing.assert_allclose(outcomes.sum(axis=1), 1.0)
    assert len(top) == 2
    assert all(len(rows) == 2 for rows in top)
    for rows in top:
        assert rows[0]["prob"] >= rows[1]["prob"]
        assert all(set(row) == {"score", "prob", "local", "visitante"} for row in rows)


def test_estimate_rho_respeta_grid_y_acota_marcadores_fuera_de_rango():
    result = dixon_coles.estimate_rho(
        np.array([0.8, 1.1]),
        np.array([0.9, 0.7]),
        np.array([0, 9]),
        np.array([0, 1]),
        grid=np.array([-0.2, 0.0, 0.1]),
        max_goals=4,
    )

    assert result in {-0.2, 0.0, 0.1}
    default_grid_result = dixon_coles.estimate_rho(
        np.array([0.9]), np.array([1.0]), np.array([1]), np.array([0]), max_goals=3
    )
    assert default_grid_result in dixon_coles.DEFAULT_RHO_GRID


def test_pleno_model_distribuye_en_16_signos_y_conserva_probabilidad():
    labels, probs = pleno_model.distribucion_pleno(1.4, 0.8)

    assert labels == pleno_model.ETIQUETAS_PLENO
    assert len(labels) == len(probs) == 16
    assert labels[-1] == "M-M"
    assert all(0 <= p <= 1 for p in probs)
    assert sum(probs) == pytest.approx(1.0)


def test_predecir_pleno_usa_fallback_neutro_y_devuelve_top3():
    prediction = pleno_model.predecir_pleno(
        "Known", "Unknown", {"known": {"att": 0.1, "def": -0.2}}, 0.2, 0.1,
        canon_fn=lambda name: name.lower(), origen="test",
    )

    assert len(prediction["etiquetas"]) == len(prediction["probs"]) == 16
    assert len(prediction["top3"]) == 3
    assert sum(prediction["probs"]) == pytest.approx(1.0, abs=0.0001)
    assert prediction["fuente_ratings"] == "fitted_test vs NEUTRO"
    assert prediction["signo"] in prediction["etiquetas"]


def test_poisson_truncada_agrupa_goles_tres_o_mas():
    distribution = pleno_model._poisson_truncada(1.7)

    assert len(distribution) == 4
    assert sum(distribution) == pytest.approx(1.0)
    assert distribution[3] == pytest.approx(1.0 - sum(distribution[:3]))
