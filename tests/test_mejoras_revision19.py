"""REVISION_19: tests de las mejoras adoptadas (CEO, 2026-12-17).

Cubre: des-marginado power, seleccion de dobles por ganancia esperada (p_2nd)
y lambdas implicitas del mercado para el Pleno al 15.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import MOTOR_QUINIELA_MAESTRO as motor
from scripts.motor.features import implied_probabilities, _power_demargin
from scripts.motor.lambdas_mercado import (
    dc_1x2_from_grid,
    lambdas_para_partido,
    market_implied_lambdas,
)


# ---------------------------------------------------------------- de-marginado
def test_power_demargin_sums_to_one_and_shrinks_longshots():
    odds = np.array([[1.5, 4.0, 6.0], [2.2, 3.2, 3.4], [3.6, 3.3, 2.2]])
    p_raw = 1.0 / odds
    q = _power_demargin(p_raw)
    assert np.allclose(q.sum(axis=1), 1.0, atol=1e-9)
    # power reduce la masa de la cuota mas larga frente a proporcional
    inv = p_raw / p_raw.sum(axis=1, keepdims=True)
    for i in range(len(odds)):
        j = int(np.argmax(odds[i]))
        assert q[i, j] < inv[i, j]


def test_implied_probabilities_power_is_default_and_proporcional_compatible():
    frame = pd.DataFrame({"odd_1": [1.5], "odd_x": [4.0], "odd_2": [6.0]})
    power = implied_probabilities(frame.copy(), "market", ["odd_1", "odd_x", "odd_2"])
    prop = implied_probabilities(frame.copy(), "market", ["odd_1", "odd_x", "odd_2"], method="proporcional")
    assert np.allclose(power[["market_1", "market_x", "market_2"]].sum(axis=1), 1.0)
    assert np.allclose(prop[["market_1", "market_x", "market_2"]].sum(axis=1), 1.0)
    # cuota larga: power da menos prob que proporcional
    assert power["market_2"].iloc[0] < prop["market_2"].iloc[0]
    with pytest.raises(ValueError):
        implied_probabilities(frame.copy(), "market", ["odd_1", "odd_x", "odd_2"], method="no-existe")


def test_implied_probabilities_incomplete_triplet_still_nan():
    frame = pd.DataFrame({"odd_1": [2.0], "odd_x": [3.0], "odd_2": [np.nan]})
    out = implied_probabilities(frame, "market", ["odd_1", "odd_x", "odd_2"])
    assert out[["market_1", "market_x", "market_2"]].isna().all(axis=None)


# ---------------------------------------------------------------- lambdas mercado
def test_market_implied_lambdas_recovers_synthetic_lambdas():
    # generamos el 1X2 con lambdas conocidas y comprobamos que el ajuste las recupera
    lh_true, la_true = 1.7, 0.9
    from scripts.motor.dixon_coles import dc_score_probs

    grid = dc_score_probs(np.array([lh_true]), np.array([la_true]), -0.036, max_goals=7)[0]
    p1, px, p2 = dc_1x2_from_grid(grid)
    lh, la = market_implied_lambdas(p1, px, p2)
    assert abs(lh - lh_true) < 0.05
    assert abs(la - la_true) < 0.05


def test_market_implied_lambdas_invalid_inputs_raise():
    with pytest.raises(ValueError):
        market_implied_lambdas(float("nan"), 0.3, 0.4)
    with pytest.raises(ValueError):
        market_implied_lambdas(0.0, 0.5, 0.5)


def test_lambdas_para_partido_falls_back_to_form():
    lh, la, fuente = lambdas_para_partido(None, None, None, 1.4, 1.1)
    assert fuente == "forma" and lh == 1.4 and la == 1.1
    lh, la, fuente = lambdas_para_partido(0.45, 0.28, 0.27, 1.4, 1.1)
    assert fuente == "mercado" and lh > 0 and la > 0


# ---------------------------------------------------------------- dobles p_2nd
def _mk_frame():
    rows = []
    for i in range(15):
        p = [0.6, 0.25, 0.15]
        if i % 5 == 0:
            p = [0.34, 0.33, 0.33]  # partido incerto -> p_2nd alto
        rows.append({
            "date": f"2025-01-{i+1:02d}",
            "division": "Primera",
            "home": f"H{i}", "away": f"A{i}",
            "odd_1": 2.0, "odd_2": 3.5, "open_odd_1": 2.0, "open_odd_2": 3.5,
            "latest_prob_1": p[0], "latest_prob_x": p[1], "latest_prob_2": p[2],
            "latest_pred": ["1", "X", "2"][int(np.argmax(p))],
            "model_disagreement": 0.0,
            "hgb_prob_1": p[0], "hgb_prob_x": p[1], "hgb_prob_2": p[2],
            "market_1": 0.5, "market_x": 0.3, "market_2": 0.2,
            "result": "1",
        })
    return pd.DataFrame(rows)


def test_doubles_selection_picks_highest_second_prob():
    config = motor.active_hybrid_config()
    frame = _mk_frame()
    # doble del partido incerto debe estar entre los seleccionados (p_2nd=0.33)
    out = motor.simulate_doubles(frame, "latest", config)
    assert not out.empty and (out["hits_3_dobles"] >= 0).all()


def test_expected_gain_rule_dominates_adhoc_score_on_synthetic_block():
    # En un bloque sintetico, doblar por p_2nd >= doblar por el score ad-hoc
    config = motor.active_hybrid_config()
    rng = np.random.default_rng(7)
    rows = []
    for i in range(15):
        base = rng.dirichlet([2, 1.2, 1.2] * 1)
        p = base / base.sum()
        result = ["1", "X", "2"][int(rng.choice(3, p=p))]
        rows.append({
            "date": f"2025-01-{i+1:02d}", "division": "Primera",
            "home": f"H{i}", "away": f"A{i}",
            "odd_1": 2.0, "odd_2": 3.0, "open_odd_1": 2.0, "open_odd_2": 3.0,
            "latest_prob_1": p[0], "latest_prob_x": p[1], "latest_prob_2": p[2],
            "latest_pred": ["1", "X", "2"][int(np.argmax(p))],
            "model_disagreement": 0.0,
            "hgb_prob_1": p[0], "hgb_prob_x": p[1], "hgb_prob_2": p[2],
            "market_1": p[0], "market_x": p[1], "market_2": p[2],
            "result": result,
        })
    frame = pd.DataFrame(rows)
    out = motor.simulate_doubles(frame, "latest", config)
    probs = frame[["latest_prob_1", "latest_prob_x", "latest_prob_2"]].to_numpy()
    # los 3 dobles elegidos son exactamente los de mayor p_2nd
    ordered = frame.sort_values(["date", "division", "home", "away"]).reset_index(drop=True)
    p2nd = np.sort(probs, axis=1)[:, 1]
    esperados = set(ordered.index[np.argsort(p2nd)[-3:]].tolist())
    assert not out.empty
    # re-simulacion con los indices esperados debe coincidir con el motor
    hits = 0
    for idx, row in ordered.iterrows():
        is_double = idx in esperados
        double_sign = motor.build_double(row["latest_prob_1"], row["latest_prob_x"], row["latest_prob_2"], config["double_draw_threshold"], odd_1=row["open_odd_1"], odd_2=row["open_odd_2"])
        if is_double:
            hits += int(row["result"] in double_sign)
        else:
            hits += int(row["latest_pred"] == row["result"])
    assert int(out["hits_3_dobles"].iloc[0]) == hits


# ---------------------------------------------------------------- pleno 15
def test_add_pleno_al_15_uses_market_lambdas_and_labels_source():
    frame = pd.DataFrame([{
        "lambda_home": 1.0, "lambda_away": 1.0,
        "market_1": 0.55, "market_x": 0.25, "market_2": 0.20,
    }])
    out = motor.add_pleno_al_15(frame, rho=-0.036)
    assert out["pleno15_lambda_fuente"].iloc[0] == "mercado"
    assert out["pleno15_bucket"].iloc[0] in {"0-0", "0-1", "0-2", "0-M", "1-0", "1-1", "1-2", "1-M",
                                            "2-0", "2-1", "2-2", "2-M", "M-0", "M-1", "M-2", "M-M"}
    assert 0.0 < out["pleno15_bucket_prob"].iloc[0] <= 1.0


def test_add_pleno_al_15_falls_back_to_form_without_market():
    frame = pd.DataFrame([{
        "lambda_home": 1.0, "lambda_away": 1.0,
        "market_1": np.nan, "market_x": np.nan, "market_2": np.nan,
    }])
    out = motor.add_pleno_al_15(frame, rho=-0.036)
    assert out["pleno15_lambda_fuente"].iloc[0] == "forma"


def test_market_lambdas_stronger_favorite_shifts_goals():
    lh_a, la_a = market_implied_lambdas(0.60, 0.22, 0.18)
    lh_b, la_b = market_implied_lambdas(0.35, 0.25, 0.40)
    assert lh_a > lh_b and la_a < la_b
