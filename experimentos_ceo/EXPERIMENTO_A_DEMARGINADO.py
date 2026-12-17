"""EXP-A: De-marginado de cuotas proporcional vs Shin vs power, walk-forward.

Reutiliza el pipeline oficial (run_season_backtest en modo produccion) pero
recalcula las columnas derivadas de mercado (market_*, open_market_*, moves,
entropy, gaps) con cada metodo de de-marginado. El resto del motor queda
intacto. Salida: JSON comparativo por metodo.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import MOTOR_QUINIELA_MAESTRO as motor
from scripts.json_output import write_json

OUT_DIR = ROOT / "experimentos_ceo" / "resultados"


def _implied_shin(odds: np.ndarray) -> np.ndarray:
    p = 1.0 / odds
    out = np.zeros_like(p)
    for i, p_row in enumerate(p):
        booksum = p_row.sum()

        def dev(z: float) -> float:
            num = np.sqrt(z**2 + 4.0 * (1.0 - z) * (p_row**2) / booksum)
            return float((((num - z) / (2.0 * (1.0 - z))).sum()) - 1.0)

        try:
            z = brentq(dev, 1e-8, 0.30)
        except ValueError:
            z = 0.0
        if z > 0:
            num = np.sqrt(z**2 + 4.0 * (1.0 - z) * (p_row**2) / booksum)
            out[i] = (num - z) / (2.0 * (1.0 - z))
        else:
            out[i] = p_row / booksum
    return out


def _implied_power(odds: np.ndarray) -> np.ndarray:
    p = 1.0 / odds
    out = np.zeros_like(p)
    for i, p_row in enumerate(p):
        lo, hi = 1e-3, 5.0
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            s = float((p_row**mid).sum())
            if s > 1.0:
                lo = mid
            else:
                hi = mid
        q = p_row**((lo + hi) / 2.0)
        out[i] = q / q.sum()
    return out


def apply_implied(df: pd.DataFrame, prefix: str, cols: list[str], method: str) -> pd.DataFrame:
    odds = df[cols]
    usable = (np.isfinite(odds) & odds.gt(1.01)).all(axis=1)
    arr = odds.where(usable).to_numpy(dtype=float)
    if arr.shape[0] == 0:
        for s in ("1", "x", "2"):
            df[f"{prefix}_{s}"] = np.nan
        return df
    if method == "proporcional":
        inv = 1.0 / arr
        q = inv / inv.sum(axis=1, keepdims=True)
    elif method == "shin":
        q = _implied_shin(arr)
    elif method == "power":
        q = _implied_power(arr)
    else:
        raise ValueError(method)
    for j, s in enumerate(("1", "x", "2")):
        df[f"{prefix}_{s}"] = np.where(usable, q[:, j], np.nan)
    return df


def recompute_market_columns(df: pd.DataFrame, method: str) -> pd.DataFrame:
    out = df.copy()
    out = apply_implied(out, "market", ["odd_1", "odd_x", "odd_2"], method)
    out = apply_implied(out, "open_market", ["open_odd_1", "open_odd_x", "open_odd_2"], method)
    out["market_move_1"] = out["market_1"] - out["open_market_1"]
    out["market_move_x"] = out["market_x"] - out["open_market_x"]
    out["market_move_2"] = out["market_2"] - out["open_market_2"]
    out["market_entropy"] = -(
        out["market_1"] * np.log(out["market_1"])
        + out["market_x"] * np.log(out["market_x"])
        + out["market_2"] * np.log(out["market_2"])
    )
    out["close_open_fav_gap"] = out[["market_1", "market_x", "market_2"]].max(axis=1) - out[
        ["open_market_1", "open_market_x", "open_market_2"]
    ].max(axis=1)
    return out


def validate_sum(df: pd.DataFrame) -> None:
    total = df[["market_1", "market_x", "market_2"]].sum(axis=1, skipna=False)
    valid = total.notna()
    assert np.allclose(total[valid], 1.0, atol=1e-6), "las probabilidades de mercado no suman 1"


def run_variant(name: str, feats: pd.DataFrame, seasons: list[str]) -> dict:
    rows = []
    all_preds = []
    for season in seasons:
        predictions, metrics = motor.run_season_backtest(feats, season)
        model = metrics["latest_season_model"]
        rows.append({
            "season": season,
            "accuracy_simple": model["accuracy_simple"],
            "accuracy_market_favorite": model["accuracy_market_favorite"],
            "mean_hits_3_dobles": model["mean_hits_3_dobles"],
            "test_matches": metrics["test_matches"],
            "brier": model.get("brier"),
            "logloss": model.get("logloss"),
        })
        all_preds.append(predictions)
        print(f"  [{name}] {season}: acc {model['accuracy_simple']:.4f} | mkt {model['accuracy_market_favorite']:.4f} | 3d {model['mean_hits_3_dobles']:.2f}", flush=True)
    frame = pd.DataFrame(rows)
    combined = pd.concat(all_preds, ignore_index=True)
    from scripts.motor.calibration import brier_multiclass
    from sklearn.metrics import log_loss
    y = combined["result"].map(motor.LABEL_MAP).to_numpy()
    probs = combined[["latest_prob_1", "latest_prob_x", "latest_prob_2"]].to_numpy(float)
    mask = np.isfinite(probs).all(axis=1) & np.isin(y, [0, 1, 2])
    global_brier = float(brier_multiclass(y[mask].astype(int), probs[mask]))
    global_ll = float(log_loss(y[mask].astype(int), probs[mask], labels=[0, 1, 2]))
    return {
        "metodo": name,
        "n": int(mask.sum()),
        "accuracy_simple": float(combined["latest_hit"].mean()),
        "accuracy_market": float(combined["favorite_market_hit"].mean()),
        "brier_global": global_brier,
        "logloss_global": global_ll,
        "media_3_dobles": float(frame["mean_hits_3_dobles"].mean()),
        "por_temporada": rows,
    }


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True, parents=True)
    raw = motor.load_raw_history("saneado")
    seasons = [f"{y}-{y+1}" for y in range(2019, 2027)]
    print("Calculando features base (una vez)...", flush=True)
    feats_base = motor.rolling_team_features(raw)

    results = {}
    for method in ("proporcional", "shin", "power"):
        print(f"== Variante: {method}", flush=True)
        feats = recompute_market_columns(feats_base, method)
        validate_sum(feats)
        results[method] = run_variant(method, feats, seasons)
        write_json(OUT_DIR / f"exp_a_demarginado_{method}.json", results[method])
    write_json(OUT_DIR / "exp_a_demarginado_resumen.json", results)
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "por_temporada"} for k, v in results.items()}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
