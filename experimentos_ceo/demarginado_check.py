"""Comparacion rapida de metodos de de-marginado (proporcional vs Shin vs power).

Evalua Brier/LogLoss de las probabilidades de mercado "crudas" sobre el
historico completo. No sustituye al walk-forward: es un cribado inicial para
decidir que metodos merecen el backtest completo.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from scipy.optimize import brentq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import MOTOR_QUINIELA_MAESTRO as motor


def proportional(odds: np.ndarray) -> np.ndarray:
    inv = 1.0 / odds
    return inv / inv.sum(axis=1, keepdims=True)


def shin_probs(odds: np.ndarray) -> np.ndarray:
    """Shin (1993): descuenta margen asumiendo fraccion z de 'insiders'."""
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


def power_probs(odds: np.ndarray) -> np.ndarray:
    """Metodo power: p_i^k con k comun por partido, ajustado para que sumen 1."""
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


def main() -> None:
    import MOTOR_QUINIELA_MAESTRO as motor

    raw = motor.load_raw_history("saneado")
    df = raw[raw["result"].isin(["1", "X", "2"])].copy()
    for c_h, c_d, c_a, src in (("odd_1", "odd_x", "odd_2", "mercado"), ("open_odd_1", "open_odd_x", "open_odd_2", "apertura")):
        mask = df[[c_h, c_d, c_a]].notna().all(axis=1)
        odds = df.loc[mask, [c_h, c_d, c_a]].to_numpy(float)
        res = df.loc[mask, "result"].map({"1": 0, "X": 1, "2": 2}).to_numpy()
        y = np.eye(3)[res]

        for name, fn in (("proporcional", proportional), ("shin", shin_probs), ("power", power_probs)):
            q = fn(odds)
            brier = float(((q - y) ** 2).sum(axis=1).mean())
            ll = float(-np.log(np.clip(q[np.arange(len(res)), res], 1e-12, 1)).mean())
            fav = q.argmax(axis=1)
            acc = float((fav == res).mean())
            draw_mean = float(q[:, 1].mean())
            draw_obs = float((res == 1).mean())
            print(f"{src:9s} {name:12s} n={int(mask.sum()):5d} acc={acc:.4f} brier={brier:.5f} logloss={ll:.5f} mediaX={draw_mean:.4f} obsX={draw_obs:.4f}")


if __name__ == "__main__":
    main()
