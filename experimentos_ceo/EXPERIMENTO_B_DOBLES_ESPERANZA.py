"""EXP-B: Seleccion de dobles por ganancia esperada (p_2nd) vs regla activa.

Teoria: E[hits de un boleto] = suma por partido de E[hits_i]. Doblar el partido
i anade exactamente p_segundo_signo(i) al valor esperado. Por tanto la regla
OPTIMA para maximizar la media de aciertos con 3 dobles es doblar los 3
partidos con mayor p_2nd. La regla activa usa un score ad-hoc
(1-confianza + 0.7*p_x + 0.2*disagreement + bonus Segunda - penalizacion
sobreconfianza).

Se reevalua la seleccion de dobles sobre las predicciones walk-forward YA
GUARDADAS del baseline (sin reentrenar): comparativa exacta sobre las mismas
6208 filas, misma simulacion por bloques de 15 que el motor.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import MOTOR_QUINIELA_MAESTRO as motor

OUT_DIR = ROOT / "experimentos_ceo" / "resultados"


def load_all() -> pd.DataFrame:
    frames = []
    for y in range(2019, 2027):
        season = f"{y}-{y+1}"
        path = ROOT / "salida" / f"predicciones_backtest_temporada_{season.replace('-', '_')}.csv"
        frames.append(pd.read_csv(path))
    return pd.concat(frames, ignore_index=True)


def simulate_block(block: pd.DataFrame, double_idx: set[int]) -> int:
    hits = 0
    for idx, row in block.iterrows():
        if idx in double_idx:
            if row["result"] in row["double"]:
                hits += 1
        elif row["latest_pred"] == row["result"]:
            hits += 1
    return hits


def evaluate_rule(frame: pd.DataFrame, score_col: str, desc: str, config: dict) -> dict:
    ordered = frame.sort_values(["date", "division", "home", "away"], kind="mergesort").reset_index(drop=True).copy()
    ordered["double"] = [
        motor.build_double(p1, px, p2, config["double_draw_threshold"], odd_1=h, odd_2=a)
        for p1, px, p2, h, a in zip(
            ordered["latest_prob_1"], ordered["latest_prob_x"], ordered["latest_prob_2"],
            ordered["open_odd_1"], ordered["open_odd_2"], strict=False,
        )
    ]
    hits = []
    for start in range(0, len(ordered), 15):
        group = ordered.iloc[start:start + 15]
        if len(group) < 15:
            continue
        double_idx = set(group.nlargest(3, score_col).index.tolist())
        hits.append(simulate_block(group, double_idx))
    hits_arr = np.array(hits)
    dist = {str(k): int(v) for k, v in zip(*np.unique(hits_arr, return_counts=True))}
    return {
        "regla": desc,
        "bloques": int(len(hits_arr)),
        "media_hits": float(hits_arr.mean()),
        "std_hits": float(hits_arr.std()),
        "p12": float((hits_arr >= 12).mean()),
        "p13": float((hits_arr >= 13).mean()),
        "p14": float((hits_arr >= 14).mean()),
        "max": int(hits_arr.max()),
        "distribucion": dist,
    }


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True, parents=True)
    frame = load_all()
    print(f"Filas: {len(frame)}")
    config = motor.active_hybrid_config()

    probs = frame[["latest_prob_1", "latest_prob_x", "latest_prob_2"]].to_numpy(float)
    confidence = probs.max(axis=1)
    p2 = np.sort(probs, axis=1)[:, 1]

    # Regla activa: score ad-hoc + penalizacion de sobreconfianza HGB-mercado
    hgb = frame[["hgb_prob_1", "hgb_prob_x", "hgb_prob_2"]].to_numpy(float)
    mkt = frame[["market_1", "market_x", "market_2"]].to_numpy(float)
    top = hgb.argmax(axis=1)
    # Igual que el motor: si el mercado falta, diff=NaN -> no excluye
    with np.errstate(invalid="ignore"):
        diff = hgb[np.arange(len(hgb)), top] - mkt[np.arange(len(mkt)), top]
        sobreconfianza = (diff > config["double_avoid_overconfidence_threshold"]).astype(float)
        sobreconfianza = np.nan_to_num(sobreconfianza, nan=0.0)

    frame["score_activo"] = (
        (1 - confidence)
        + config["double_draw_weight"] * frame["latest_prob_x"]
        + config["double_disagreement_weight"] * frame["model_disagreement"]
        + np.where(frame["division"].eq("Segunda"), config["double_segunda_bonus"], 0.0)
        - sobreconfianza
    )

    frame["score_p2nd"] = p2
    frame["score_p2nd_penalizada"] = p2 - sobreconfianza
    frame["score_p2nd_segunda"] = p2 + np.where(frame["division"].eq("Segunda"), config["double_segunda_bonus"], 0.0)

    results = {}
    results["activo_reconstruido"] = evaluate_rule(frame, "score_activo", "regla activa (reconstruida)", config)
    results["p2nd"] = evaluate_rule(frame, "score_p2nd", "ganancia esperada p_2nd", config)
    results["p2nd_penalizada"] = evaluate_rule(frame, "score_p2nd_penalizada", "p_2nd con penalizacion sobreconfianza", config)
    results["p2nd_segunda"] = evaluate_rule(frame, "score_p2nd_segunda", "p_2nd + bonus Segunda", config)

    (OUT_DIR / "exp_b_dobles_resumen.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
