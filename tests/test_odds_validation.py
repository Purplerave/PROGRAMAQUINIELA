"""Tests de la validación opcional de cuotas (P0, auditoría externa 04/08/2026).

Invariante: odds_observed_at <= prediction_cutoff_at < kickoff_at.
La validación es opt-in (`check_odds_timestamps=True` en
`compute_features_for_upcoming` o llamada directa a `validate_odds_timestamps`).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import MOTOR_QUINIELA_MAESTRO as motor
from scripts.motor.features import (
    ODDS_TIMESTAMP_FIELDS,
    compute_features_for_upcoming,
    validate_odds_timestamps,
)


def _match(num: int, odds: str, cutoff: str, kickoff: str) -> dict:
    return {
        "num": num,
        "odds_observed_at": odds,
        "prediction_cutoff_at": cutoff,
        "kickoff_at": kickoff,
    }


def test_invariante_valida_secuencia_correcta():
    m = _match(1, "2026-08-03T12:00:00", "2026-08-03T18:00:00", "2026-08-04T20:00:00")
    report = validate_odds_timestamps([m])
    assert report["ok"] is True
    assert report["partidos_validados"] == 1
    assert report["violaciones"] == []


def test_igualdad_odds_corte_es_valida():
    """odds_observed_at == prediction_cutoff_at cumple la invariante (<=)."""
    m = _match(1, "2026-08-03T18:00:00", "2026-08-03T18:00:00", "2026-08-04T20:00:00")
    assert validate_odds_timestamps([m])["ok"] is True


def test_cuotas_observadas_despues_del_corte_es_violacion():
    m = _match(2, "2026-08-04T21:00:00", "2026-08-04T18:00:00", "2026-08-04T20:00:00")
    report = validate_odds_timestamps([m])
    assert report["ok"] is False
    assert "cuotas_observadas_despues_del_corte" in report["violaciones"][0]["issues"]


def test_corte_igual_al_kickoff_es_violacion():
    """El corte debe ser ESTRICTAMENTE anterior al inicio del partido."""
    m = _match(3, "2026-08-04T18:00:00", "2026-08-04T20:00:00", "2026-08-04T20:00:00")
    report = validate_odds_timestamps([m])
    assert report["ok"] is False
    assert "corte_no_anterior_al_kickoff" in report["violaciones"][0]["issues"]


def test_corte_posterior_al_kickoff_es_violacion():
    m = _match(4, "2026-08-04T12:00:00", "2026-08-04T21:00:00", "2026-08-04T20:00:00")
    report = validate_odds_timestamps([m])
    assert report["ok"] is False
    assert "corte_no_anterior_al_kickoff" in report["violaciones"][0]["issues"]


def test_timestamps_ausentes_son_violacion():
    report = validate_odds_timestamps([{"num": 5}])
    assert report["ok"] is False
    issues = report["violaciones"][0]["issues"]
    assert "odds_observed_at_ausente" in issues
    assert "prediction_cutoff_at_ausente" in issues
    assert "kickoff_at_ausente" in issues


def test_timestamps_invalidos_son_violacion():
    m = _match(6, "no-es-una-fecha", "2026-08-03T18:00:00", "2026-08-04T20:00:00")
    report = validate_odds_timestamps([m])
    assert report["ok"] is False
    assert "odds_observed_at_invalido" in report["violaciones"][0]["issues"]


def test_validacion_mixta_cuenta_partidos_validados():
    ok = _match(1, "2026-08-03T12:00:00", "2026-08-03T18:00:00", "2026-08-04T20:00:00")
    bad = _match(2, "2026-08-04T21:00:00", "2026-08-04T18:00:00", "2026-08-04T20:00:00")
    report = validate_odds_timestamps([ok, bad, ok])
    assert report["ok"] is False
    assert report["partidos_validados"] == 2
    assert len(report["violaciones"]) == 1


def test_campos_personalizables():
    m = {"num": 1, "observada": "2026-08-03T12:00:00", "corte": "2026-08-03T18:00:00", "inicio": "2026-08-04T20:00:00"}
    report = validate_odds_timestamps([m], fields=("observada", "corte", "inicio"))
    assert report["ok"] is True


def test_constante_de_campos_por_defecto():
    assert ODDS_TIMESTAMP_FIELDS == ("odds_observed_at", "prediction_cutoff_at", "kickoff_at")


def test_issue34_tz_aware_vs_naive_no_lanza():
    """Issue #34: offset +02:00 vs naive no debe tumbar la validación."""
    m = _match(
        6,
        "2026-09-11T19:00:00+02:00",
        "2026-09-11T19:30:00",
        "2026-09-12T18:00:00",
    )
    report = validate_odds_timestamps([m])
    assert report["ok"] is True
    assert report["partidos_validados"] == 1


def test_issue34_mismo_instante_distinto_offset_es_valido():
    """19:00+02:00 == 17:00Z: la comparación debe ser en UTC, no por string."""
    m = _match(
        7,
        "2026-09-11T19:00:00+02:00",
        "2026-09-11T17:00:00Z",
        "2026-09-12T18:00:00",
    )
    assert validate_odds_timestamps([m])["ok"] is True


# --- Integración con compute_features_for_upcoming (opt-in) -------------------

@pytest.fixture(scope="module")
def sample_history() -> pd.DataFrame:
    raw = motor.load_raw_history()
    raw["date"] = pd.to_datetime(raw["date"])
    return raw[raw["date"] < "2025-01-01"].copy()


def test_flag_opt_in_lanza_valueerror_con_violaciones(sample_history):
    m = _match(2, "2026-08-04T21:00:00", "2026-08-04T18:00:00", "2026-08-04T20:00:00")
    m.update({"home": "Real Madrid", "away": "Barcelona", "date": "2025-01-10"})
    with pytest.raises(ValueError, match="Validación de cuotas fallida"):
        compute_features_for_upcoming(
            [m], sample_history, cutoff_date="2025-01-01", check_odds_timestamps=True
        )


def test_flag_opt_in_pasa_con_timestamps_correctos(sample_history):
    m = _match(1, "2025-01-09T12:00:00", "2025-01-09T18:00:00", "2025-01-10T20:00:00")
    m.update({"home": "Real Madrid", "away": "Barcelona", "date": "2025-01-10"})
    df = compute_features_for_upcoming(
        [m], sample_history, cutoff_date="2025-01-01", check_odds_timestamps=True
    )
    assert len(df) == 1
    assert np.isnan(df.loc[0, "FTHG"])


def test_sin_flag_la_validacion_no_interfiere(sample_history):
    """Por defecto la validación está desactivada (opcional)."""
    m = _match(2, "2026-08-04T21:00:00", "2026-08-04T18:00:00", "2026-08-04T20:00:00")
    m.update({"home": "Real Madrid", "away": "Barcelona", "date": "2025-01-10"})
    df = compute_features_for_upcoming([m], sample_history, cutoff_date="2025-01-01")
    assert len(df) == 1


# --- odds_at_cutoff: la decisión de qué cuotas entran en el motor -------------
#
# `odds_at_cutoff` es la puerta que decide si una cuota puede usarse en la
# predicción. Sus ramas de rechazo son lo que impide entrenar o predecir con
# cuotas observadas después del corte, así que se prueban una a una.


def _partido(**extra):
    base = {
        "num": 1,
        "fecha": "2026-08-05",
        "hora": "20:00",
        "odd_1": 2.10,
        "odd_x": 3.20,
        "odd_2": 3.40,
        "odds_observed_at": "2026-08-04T12:00:00",
    }
    base.update(extra)
    return base


def test_odds_at_cutoff_acepta_cuota_observada_antes_del_corte():
    from scripts.motor.odds_at_cutoff import odds_at_cutoff

    odds, entry = odds_at_cutoff(_partido(), "2026-08-04T18:00:00")
    assert entry["estado"] == "auditable"
    assert entry["fuente_tripleta"] == "principal"
    assert entry["usadas_en_motor_1x2"] is True
    assert odds == {"odd_1": 2.10, "odd_x": 3.20, "odd_2": 3.40}


def test_odds_at_cutoff_sin_odds_observed_at_no_audita():
    from scripts.motor.odds_at_cutoff import odds_at_cutoff

    odds, entry = odds_at_cutoff(_partido(odds_observed_at=None), "2026-08-04T18:00:00")
    assert odds == {}
    assert entry["estado"] == "no_auditado"
    assert entry["motivo"] == "odds_observed_at_ausente"
    assert entry["usadas_en_motor_1x2"] is False


def test_odds_at_cutoff_sin_kickoff_no_audita():
    from scripts.motor.odds_at_cutoff import odds_at_cutoff

    m = _partido()
    del m["fecha"], m["hora"]
    odds, entry = odds_at_cutoff(m, "2026-08-04T18:00:00")
    assert odds == {}
    assert entry["motivo"] == "kickoff_at_ausente"


def test_odds_at_cutoff_rechaza_fecha_sin_hora():
    """Una fecha suelta no dice cuándo se vio la cuota: no es auditable."""
    from scripts.motor.odds_at_cutoff import odds_at_cutoff

    odds, entry = odds_at_cutoff(_partido(odds_observed_at="2026-08-04"), "2026-08-04T18:00:00")
    assert odds == {}
    assert entry["estado"] == "no_auditado"
    assert entry["motivo"] == "odds_observed_at_sin_hora"


def test_odds_at_cutoff_marca_violacion_si_la_cuota_es_posterior_al_corte():
    from scripts.motor.odds_at_cutoff import odds_at_cutoff

    odds, entry = odds_at_cutoff(_partido(odds_observed_at="2026-08-04T19:00:00"), "2026-08-04T18:00:00")
    assert odds == {}
    assert entry["estado"] == "violacion"
    assert "cuotas_observadas_despues_del_corte" in entry["issues"]


def test_odds_at_cutoff_marca_violacion_si_el_corte_no_es_anterior_al_kickoff():
    from scripts.motor.odds_at_cutoff import odds_at_cutoff

    odds, entry = odds_at_cutoff(_partido(), "2026-08-05T20:00:00")
    assert odds == {}
    assert entry["estado"] == "violacion"
    assert "corte_no_anterior_al_kickoff" in entry["issues"]


def test_odds_at_cutoff_usa_apertura_como_fallback_declarado():
    """Sin tripleta principal, la apertura completa hace de mercado.

    Contrato actual: se conservan las claves `open_*` y además se exponen como
    `odd_*` (mismos valores). Los consumidores excluyen ambas familias antes de
    reinyectar lo verificado, así que la duplicación no altera ningún cálculo;
    se documenta aquí para que un cambio futuro no la rompa en silencio.
    """
    from scripts.motor.odds_at_cutoff import odds_at_cutoff

    m = _partido()
    for clave in ("odd_1", "odd_x", "odd_2"):
        del m[clave]
    m.update(open_odd_1=2.05, open_odd_x=3.30, open_odd_2=3.55)
    odds, entry = odds_at_cutoff(m, "2026-08-04T18:00:00")
    assert entry["fuente_tripleta"] == "apertura_fallback"
    assert odds["odd_1"] == pytest.approx(2.05)
    assert odds["odd_2"] == pytest.approx(3.55)
    assert odds["open_odd_1"] == odds["odd_1"]
    assert entry["usadas_en_motor_1x2"] is True


def test_odds_at_cutoff_descarta_tripletas_no_finitas_o_degeneradas():
    """Cuotas <= 1.01 o NaN no son mercado real y se ignoran sin romper."""
    from scripts.motor.odds_at_cutoff import odds_at_cutoff

    odds, entry = odds_at_cutoff(_partido(odd_1=1.0), "2026-08-04T18:00:00")
    assert odds == {}
    assert entry["fuente_tripleta"] is None
    assert entry["usadas_en_motor_1x2"] is False


def test_odds_at_cutoff_excluye_el_pleno_15_del_mercado_1x2():
    """El partido 15 es el pleno al quince: no alimenta el 1X2."""
    from scripts.motor.odds_at_cutoff import odds_at_cutoff

    _, entry = odds_at_cutoff(_partido(num=15), "2026-08-04T18:00:00")
    assert entry["estado"] == "auditable"
    assert entry["usadas_en_motor_1x2"] is False
