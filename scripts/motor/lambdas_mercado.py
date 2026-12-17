"""scripts/motor/lambdas_mercado.py — Lambdas implicitas del mercado (REVISION_19).

Ajusta (lambda_local, lambda_visitante) de un modelo Dixon-Coles para que las
probabilidades 1X2 resultantes coincidan con las probabilidades implicitas del
mercado (disponibles antes del corte: sin fuga temporal). La expectativa de
goles implcita en el mercado 1X2 mejora el Pleno al 15 frente a las lambdas de
forma (medias rodantes de goles/tiros).

Evidencia walk-forward (REVISION_19, 6.208 partidos 2019-20 a 2026-27):
  acierto bucket 13,39% -> 14,88% (McNemar p=0,0049)
  marcador top-3 34,79% -> 38,61%
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize

from scripts.motor.dixon_coles import dc_score_probs

DEFAULT_RHO = -0.036
DEFAULT_MAX_GOALS = 7


def dc_1x2_from_grid(grid: np.ndarray) -> tuple[float, float, float]:
    """Suma probabilidades 1/X/2 desde una matriz de marcadores."""
    p1 = float(np.tril(grid, -1).sum())
    px = float(np.trace(grid))
    p2 = float(np.triu(grid, 1).sum())
    return p1, px, p2


def market_implied_lambdas(
    mkt_1: float,
    mkt_x: float,
    mkt_2: float,
    rho: float = DEFAULT_RHO,
    max_goals: int = DEFAULT_MAX_GOALS,
) -> tuple[float, float]:
    """Lambdas (local, visitante) cuyo Dixon-Coles 1X2 replica el mercado.

    Minimiza la distancia cuadratica entre el 1X2 del modelo y las
    probabilidades implicitas del mercado. Acepta probabilidades ya
    des-marginadas (deben sumar 1); si no suman 1, se normalizan.
    """
    target = np.array([mkt_1, mkt_x, mkt_2], dtype=float)
    if not np.isfinite(target).all() or (target <= 0).any():
        raise ValueError("probabilidades de mercado invalidas")
    total = float(target.sum())
    if abs(total - 1.0) > 1e-6:
        target = target / total

    def loss(x: np.ndarray) -> float:
        lh, la = np.exp(x)
        grid = dc_score_probs(np.array([lh]), np.array([la]), rho, max_goals=max_goals)[0]
        p1, px, p2 = dc_1x2_from_grid(grid)
        return (p1 - target[0]) ** 2 + (px - target[1]) ** 2 + (p2 - target[2]) ** 2

    # Inicializacion: mas prob de X -> menos goles totales; sesgo 1/2 -> diferencia
    total_g = float(np.clip(2.7 - 1.6 * (target[1] - 0.27), 1.4, 3.6))
    skew = float(np.clip((target[0] - target[2]) * 1.6, -1.7, 1.7))
    lh0 = float(np.clip((total_g + skew) / 2, 0.25, 3.5))
    la0 = float(np.clip((total_g - skew) / 2, 0.20, 3.2))

    best_x, best_v = None, np.inf
    for d in (0.0, 0.2, -0.2):
        x0 = np.log([max(lh0 + d, 0.2), max(la0 - d, 0.15)])
        res = minimize(loss, x0, method="Nelder-Mead", options={"xatol": 1e-3, "fatol": 1e-7, "maxiter": 80})
        if res.fun < best_v:
            best_v, best_x = float(res.fun), res.x
    lh, la = np.exp(best_x)
    return float(lh), float(la)


def lambdas_para_partido(
    market_1: float | None,
    market_x: float | None,
    market_2: float | None,
    lambda_forma_h: float | None,
    lambda_forma_a: float | None,
    rho: float = DEFAULT_RHO,
) -> tuple[float, float, str]:
    """Devuelve (lambda_h, lambda_a, fuente) con fallback a las de forma."""
    mkt = (market_1, market_x, market_2)
    if all(v is not None and np.isfinite(v) for v in mkt):
        try:
            lh, la = market_implied_lambdas(*mkt, rho=rho)
            return lh, la, "mercado"
        except ValueError:
            pass
    if lambda_forma_h is not None and lambda_forma_a is not None and np.isfinite(lambda_forma_h) and np.isfinite(lambda_forma_a):
        return float(lambda_forma_h), float(lambda_forma_a), "forma"
    raise ValueError("sin lambdas disponibles (ni mercado ni forma)")
