"""EXP-C: Pleno al 15 con lambdas implicitas del mercado vs lambdas de forma.

La cadena activa deriva lambda_home/lambda_away de medias rodantes de goles
(forma + tiros). La informacion agregada del mercado (probabilidades 1X2
implicitas) contiene una expectativa de goles mas informada. Ajustamos
(lambda_h, lambda_a) por partido para que las probabilidades 1X2 de
Dixon-Coles coincidan con las del mercado (disponible al corte, sin fuga).

Metricas sobre las mismas 6208 filas walk-forward del baseline:
- acierto del bucket Pleno al 15 (16 buckets 0/1/2/M x 0/1/2/M)
- acierto del marcador exacto top-1
- acierto del marcador dentro del top-3
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.motor.dixon_coles import dc_score_probs


def bucket(hg: int, ag: int) -> str:
    h = "M" if hg >= 3 else str(hg)
    a = "M" if ag >= 3 else str(ag)
    return f"{h}-{a}"


def market_implied_lambdas(mkt1: float, mktx: float, mkt2: float, rho: float = -0.036) -> tuple[float, float]:
    """Ajusta lambdas DC para minimizar distancia a las probs de mercado."""

    def loss(x: np.ndarray) -> float:
        lh, la = np.exp(x)
        grid = dc_score_probs(np.array([lh]), np.array([la]), rho, max_goals=7)[0]
        p1 = np.tril(grid, -1).sum()
        px = np.trace(grid)
        p2 = np.triu(grid, 1).sum()
        return (p1 - mkt1) ** 2 + (px - mktx) ** 2 + (p2 - mkt2) ** 2

    # Inicializacion por heuristicas: prob X -> goles totales; sesgo 1/2 -> diferencia
    total = np.clip(2.7 - 1.6 * (mktx - 0.27), 1.4, 3.6)
    skew = np.clip((mkt1 - mkt2) * 1.6, -1.7, 1.7)
    lh0 = np.clip((total + skew) / 2, 0.25, 3.5)
    la0 = np.clip((total - skew) / 2, 0.20, 3.2)
    best_x, best_v = None, np.inf
    for d in (0.0, 0.2, -0.2):
        x0 = np.log([max(lh0 + d, 0.2), max(la0 - d, 0.15)])
        r = minimize(loss, x0, method="Nelder-Mead", options={"xatol": 1e-3, "fatol": 1e-7, "maxiter": 80})
        if r.fun < best_v:
            best_v, best_x = float(r.fun), r.x
    lh, la = np.exp(best_x)
    return float(lh), float(la)


def evaluate(frame: pd.DataFrame, lh_col: str, la_col: str, rho: float, label: str) -> dict:
    n = len(frame)
    bucket_hit = exact_hit = top3_hit = 0
    res_bucket = frame["res_bucket"].to_numpy()
    res_score = frame["res_score"].to_numpy()
    lambdas = frame[[lh_col, la_col]].to_numpy(float)
    for i in range(n):
        lh, la = lambdas[i]
        if np.isnan(lh) or np.isnan(la):
            continue
        grid = dc_score_probs(np.array([lh]), np.array([la]), rho, max_goals=5)[0]
        buckets: dict[str, float] = {}
        for hg in range(6):
            for ag in range(6):
                b = bucket(hg, ag)
                buckets[b] = buckets.get(b, 0.0) + float(grid[hg, ag])
        best_bucket = max(buckets.items(), key=lambda kv: kv[1])[0]
        flat = grid.reshape(-1)
        idx = np.argsort(flat)[::-1]
        top_scores = [(int(j // 6), int(j % 6)) for j in idx[:3]]
        hg_act, ag_act = (int(x) for x in res_score[i].split("-"))
        bucket_hit += int(best_bucket == res_bucket[i])
        exact_hit += int(f"{top_scores[0][0]}-{top_scores[0][1]}" == res_score[i])
        top3_hit += int((hg_act, ag_act) in top_scores)
    return {
        "variante": label,
        "n_evaluado": n,
        "acierto_bucket": bucket_hit / n,
        "acierto_marcador_top1": exact_hit / n,
        "acierto_marcador_top3": top3_hit / n,
    }


def main() -> None:
    frames = []
    for y in range(2019, 2027):
        s = f"{y}-{y+1}"
        frames.append(pd.read_csv(ROOT / "salida" / f"predicciones_backtest_temporada_{s.replace('-', '_')}.csv"))
    df = pd.concat(frames, ignore_index=True)
    df = df[df["result"].isin(["1", "X", "2"])].copy()
    df["res_score"] = df["FTHG"].astype(int).astype(str) + "-" + df["FTAG"].astype(int).astype(str)
    df["res_bucket"] = [bucket(int(h), int(a)) for h, a in zip(df["FTHG"], df["FTAG"])]

    # Baseline: columnas pleno15 ya calculadas por el motor (lambdas de forma, DC rho=-0.036)
    base_bucket = (df["pleno15_bucket"] == df["res_bucket"]).mean()
    base_top1 = (df["pleno15_marcador"] == df["res_score"]).mean()
    print(f"baseline forma: bucket={base_bucket:.4f} top1={base_top1:.4f}")

    # Variante mercado: ajustar lambdas a las probs de mercado (con cache)
    cache = ROOT / "experimentos_ceo" / "resultados" / "exp_c_lambdas_mercado.csv"
    mkt = df[["market_1", "market_x", "market_2"]].to_numpy(float)
    valid = np.isfinite(mkt).all(axis=1)
    if cache.is_file():
        cached = pd.read_csv(cache)
        df["lambda_mkt_h"] = cached["lh"].to_numpy()
        df["lambda_mkt_a"] = cached["la"].to_numpy()
        print("lambdas de mercado cargadas de cache")
    else:
        lh = np.full(len(df), np.nan)
        la = np.full(len(df), np.nan)
        for i in np.where(valid)[0]:
            lh[i], la[i] = market_implied_lambdas(*mkt[i])
        df["lambda_mkt_h"] = lh
        df["lambda_mkt_a"] = la
        pd.DataFrame({"lh": lh, "la": la}).to_csv(cache, index=False)
    print(f"lambdas de mercado ajustadas: {int(valid.sum())} partidos")

    rho = -0.036
    results = {}

    # blends primero (columnas), luego evaluacion sobre el mismo subconjunto
    df["lambda_blend_h"] = (df["lambda_home"] + df["lambda_mkt_h"]) / 2
    df["lambda_blend_a"] = (df["lambda_away"] + df["lambda_mkt_a"]) / 2
    df["lambda_blend2_h"] = 0.3 * df["lambda_home"] + 0.7 * df["lambda_mkt_h"]
    df["lambda_blend2_a"] = 0.3 * df["lambda_away"] + 0.7 * df["lambda_mkt_a"]

    sub = df[valid].copy()
    results["forma"] = evaluate(sub, "lambda_home", "lambda_away", rho, "lambdas de forma (baseline)")
    results["mercado"] = evaluate(sub, "lambda_mkt_h", "lambda_mkt_a", rho, "lambdas implicitas del mercado")
    results["blend50"] = evaluate(sub, "lambda_blend_h", "lambda_blend_a", rho, "blend 50% forma / 50% mercado")
    results["blend30_70"] = evaluate(sub, "lambda_blend2_h", "lambda_blend2_a", rho, "blend 30% forma / 70% mercado")

    out = ROOT / "experimentos_ceo" / "resultados" / "exp_c_pleno_resumen.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
