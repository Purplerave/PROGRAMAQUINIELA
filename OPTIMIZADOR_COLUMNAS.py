"""OPTIMIZADOR_COLUMNAS.py — Construcción global del boleto de La Quiniela.

Contrato de columnas (P0, auditoría externa 04/08/2026, `CONFIG_MOTOR_V2.json`):

    - Por defecto: 3 dobles sobre los 14 partidos del bloque principal.
    - Por defecto: 8 columnas (2^3).
    - Opción `n_dobles=0` / `--sin-dobles`: 1 columna con los 14 sencillos.
    - 0,75 EUR por columna.
    - Coste máximo por defecto del boleto: 6,00 EUR.
    - El Pleno al 15 se mantiene separado (signo 1X2 + marcador por buckets).

Método de selección (por defecto):

    1. Se evalúan EXHAUSTIVAMENTE las C(14, 3) = 364 combinaciones posibles
       de tres dobles sobre los 14 partidos principales.
    2. Para cada combinación se construye el desarrollo (3 dobles con los dos
       signos más probables + 11 simples con el favorito) y se calcula su
       acierto esperado:  E[aciertos] = sum_i P(acierto del partido i).
       Como sumar un doble al favorito del partido i añade exactamente la
       probabilidad del segundo signo más probable, maximizar E[aciertos] es
       equivalente a seleccionar por SEGUNDA PROBABILIDAD. El ranking de las
       364 combinaciones por E[aciertos] y por suma de segunda probabilidad
       es idéntico.
    3. Se selecciona la combinación con mayor acierto esperado (desempate:
       primera combinación en orden lexicográfico, resultado determinista).
    4. Para la combinación ganadora (y para cada una de las 364) se calculan
       EXACTAMENTE P(≥10), P(≥11), P(≥12), P(≥13) y P(≥14) mediante la
       convolución exacta de las distribuciones Bernoulli independientes por
       partido (sin Monte Carlo).
    5. El Pleno al 15 se excluye del desarrollo y se juega como simple del
       favorito (1X2), separado del marcador.

Entradas (CLI):

    --jornada N            JSON con los partidos (DATOS/QUINIELA15_J{N}.json)
    --probabilidades FILE  JSON con probabilidades del modelo (opcional)
    --fuente-prob q15|lae|apu|modelo   de dónde salen las probabilidades 1/X/2
    --publico lae|apu|q15  fuente de popularidad del público (por defecto: lae)
    --alpha VAL            exponente de valor anti-popularidad (solo ranking
                           de las 8 columnas por valor; no afecta al desarrollo)
    --pleno-num N          nº del partido de Pleno al 15 (0 = no excluir ninguno)
    --n-sims N             simulaciones del Monte Carlo comparativo

Uso como módulo (T2):

    from OPTIMIZADOR_COLUMNAS import optimize_jornada
    payload = optimize_jornada(74, fuente_prob="q15", publico="lae")
    # payload["desarrollo"]: 3 dobles + 11 simples (8 columnas, 6,00 EUR)
    # payload["probabilidades_exactas"]: P(>=10) ... P(>=14)
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import settings
from scripts.json_output import write_json
from scripts.motor.boletos import load_jornada_json, normalized_triplet, require_positions, validate_jornada

SIGNS = ("1", "X", "2")
SIGN_INDEX = {s: i for i, s in enumerate(SIGNS)}
EPS = 1e-12

# Categorías exigidas por la auditoría: P(≥10) ... P(≥14) sobre 14 partidos.
TAIL_THRESHOLDS = (10, 11, 12, 13, 14)


def columns_contract(config: dict | None = None) -> dict:
    """Contrato de columnas validado a partir de `CONFIG_MOTOR_V2.json`.

    Elimina la ambigüedad previa entre `default_budget` y `beam_size`: el
    boleto queda fijado por {doubles, columns_per_ticket, price_per_column,
    max_cost}. Valida las identidades 2^doubles == columns_per_ticket y
    columns_per_ticket * price_per_column == max_cost.
    """
    section = (config if config is not None else settings.CONFIG).get("columns", {})
    doubles = int(section.get("doubles", 3))
    columns = int(section.get("columns_per_ticket", 2 ** doubles))
    price = float(section.get("price_per_column", 0.75))
    max_cost = float(section.get("max_cost", columns * price))
    if 2 ** doubles != columns:
        raise ValueError(
            f"Contrato de columnas inconsistente: 2^{doubles} = {2 ** doubles} "
            f"!= columns_per_ticket = {columns}"
        )
    if abs(columns * price - max_cost) > 1e-9:
        raise ValueError(
            f"Contrato de columnas inconsistente: {columns} * {price} = "
            f"{columns * price} != max_cost = {max_cost}"
        )
    return {
        "contract_version": str(section.get("contract_version", "2026-08-04")),
        "doubles": doubles,
        "columns_per_ticket": columns,
        "price_per_column": price,
        "max_cost": max_cost,
    }


def pct_to_prob(values: dict | None) -> np.ndarray | None:
    """Convierte {signo: porcentaje} en probabilidades normalizadas (1,X,2)."""
    probs = normalized_triplet(values)
    return np.array([probs[s] for s in SIGNS]) if probs is not None else None


def publico_per_match(partidos: list[dict], fuente: str) -> list[np.ndarray | None]:
    return [pct_to_prob(m.get(fuente)) for m in partidos]


def second_probability(p: np.ndarray) -> float:
    """Probabilidad del segundo signo más probable de un partido."""
    return float(np.sort(np.asarray(p, dtype=float))[-2])


def second_probabilities(probs: list[np.ndarray]) -> np.ndarray:
    """Segunda probabilidad de cada partido (criterio de selección de dobles)."""
    return np.array([second_probability(p) for p in probs], dtype=float)


def three_double_combinations(n_matches: int, n_doubles: int = 3) -> list[tuple[int, ...]]:
    """Todas las combinaciones posibles de n_doubles dobles sobre n_matches.

    Para 14 partidos y 3 dobles devuelve exactamente C(14, 3) = 364
    combinaciones, en orden lexicográfico determinista.
    """
    if n_matches < n_doubles:
        raise ValueError(
            f"Se necesitan al menos {n_doubles} partidos para {n_doubles} dobles "
            f"(hay {n_matches})."
        )
    return list(itertools.combinations(range(n_matches), n_doubles))


def _odds_for_match(match: dict | None, p: np.ndarray) -> tuple[float | None, float | None]:
    if match:
        for key_h, key_a in (("open_odd_1", "open_odd_2"), ("odd_1", "odd_2")):
            try:
                h, a = float(match[key_h]), float(match[key_a])
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if all(math.isfinite(v) and v > 1.01 for v in (h, a)):
                return h, a
    from scripts.motor.cobertura_bandas import odds_from_probs

    o1, _, o2 = odds_from_probs(p)
    return o1, o2


def build_double_development(
    probs: list[np.ndarray],
    double_indices: tuple[int, ...],
    matches: list[dict] | None = None,
) -> list[tuple[str, tuple[str, ...]]]:
    """Desarrollo: dobles con 2 signos (banda 1X si aplica) y simples al favorito.

    REVISION_17: en visita 2.5-4.0 y local 1.4-1.8 el doble es 1X. Sigue habiendo
    exactamente 3 dobles (contrato 6 EUR).
    """
    from scripts.motor.cobertura_bandas import signo_doble_banda

    selected: list[tuple[str, tuple[str, ...]]] = []
    for i, p in enumerate(probs):
        best = SIGNS[int(np.argmax(p))]
        if i in double_indices:
            forced = None
            if matches and i < len(matches) and settings.config_section("cobertura_dobles_banda").get("enabled", True):
                o1, o2 = _odds_for_match(matches[i], p)
                forced = signo_doble_banda(o1, o2, probs=p)
            if forced and best in forced:
                signs = tuple(forced)
                label = forced
            else:
                top2 = [int(j) for j in np.argsort(-p, kind="stable")[:2]]
                signs = tuple(sorted((SIGNS[j] for j in top2), key=lambda s: SIGN_INDEX[s]))
                label = "".join(signs)
        else:
            signs = (best,)
            label = best
        selected.append((label, signs))
    return selected


def coverage_distribution(probs: list[np.ndarray], selected: list[tuple]) -> np.ndarray:
    """Distribución EXACTA de P(k aciertos del desarrollo) para k=0..n.

    Cada partido contribuye una Bernoulli independiente con probabilidad de
    acierto igual a la cobertura del desarrollo (suma de probabilidades de los
    signos jugados). La convolución exacta de las 14 Bernoulli produce la
    distribución de aciertos sin aproximación.
    """
    dist = np.array([1.0])
    for i, (_, signs) in enumerate(selected):
        hit = float(sum(probs[i][SIGN_INDEX[s]] for s in signs))
        new = np.zeros(len(dist) + 1)
        new[:-1] += dist * (1.0 - hit)
        new[1:] += dist * hit
        dist = new
    return dist


def exact_tail_probabilities(dist: np.ndarray) -> dict[str, float]:
    """P(≥k) exactas a partir de la distribución de aciertos (convolución)."""
    total = len(dist) - 1
    out: dict[str, float] = {}
    for k in TAIL_THRESHOLDS:
        if k > total:
            continue
        out[f"p_ge_{k}"] = float(dist[k:].sum())
    return out


def expected_hits(probs: list[np.ndarray], selected: list[tuple]) -> float:
    """E[aciertos] = suma de las coberturas por partido del desarrollo."""
    return float(
        sum(
            probs[i][SIGN_INDEX[s]]
            for i, (_, signs) in enumerate(selected)
            for s in signs
        )
    )


def evaluate_development(
    probs: list[np.ndarray], selected: list[tuple], double_indices: tuple[int, ...]
) -> dict:
    """Métricas exactas de un desarrollo: E[aciertos], suma de segunda
    probabilidad de los dobles y P(≥10) ... P(≥14)."""
    dist = coverage_distribution(probs, selected)
    segunda = float(sum(second_probabilities(probs)[i] for i in double_indices))
    return {
        "dobles": list(double_indices),
        "n_columnas": int(2 ** len(double_indices)),
        "aciertos_esperados": expected_hits(probs, selected),
        "suma_segunda_probabilidad": segunda,
        "probabilidades_exactas": exact_tail_probabilities(dist),
        "distribucion_aciertos": {str(k): float(dist[k]) for k in range(len(dist))},
    }


def evaluate_all_three_doubles(
    probs: list[np.ndarray], n_doubles: int = 3, matches: list[dict] | None = None
) -> dict:
    """Evalúa exhaustivamente las C(14, n_doubles) combinaciones de dobles.

    Para cada combinación calcula E[aciertos] para los signos realmente
    cubiertos, incluidas las bandas si se usan, y las P(≥k) exactas. Selecciona la
    combinación con mayor acierto esperado; los empates se resuelven a favor
    de la primera combinación en orden lexicográfico (determinista).
    """
    combos = three_double_combinations(len(probs), n_doubles)
    singles = build_double_development(probs, ())
    doubles = build_double_development(probs, tuple(range(len(probs))), matches)
    results = []
    for combo in combos:
        selected = [doubles[i] if i in combo else singles[i] for i in range(len(probs))]
        metrics = evaluate_development(probs, selected, combo)
        metrics["desarrollo"] = selected
        results.append(metrics)

    # `max` devuelve el primer máximo: con combos en orden lexicográfico el
    # desempate es determinista.
    best = max(results, key=lambda r: r["aciertos_esperados"])
    return {
        "n_combinaciones": len(results),
        "criterio": "maximizar los aciertos esperados de los signos de la cobertura efectiva",
        "mejor_combinacion": {
            "dobles": best["dobles"],
            "aciertos_esperados": best["aciertos_esperados"],
            "suma_segunda_probabilidad": best["suma_segunda_probabilidad"],
            "probabilidades_exactas": best["probabilidades_exactas"],
        },
        "top_10": [
            {
                "dobles": r["dobles"],
                "aciertos_esperados": r["aciertos_esperados"],
                "suma_segunda_probabilidad": r["suma_segunda_probabilidad"],
            }
            for r in sorted(results, key=lambda r: r["aciertos_esperados"], reverse=True)[:10]
        ],
        "ranking_completo": [
            {
                "dobles": r["dobles"],
                "aciertos_esperados": r["aciertos_esperados"],
                "suma_segunda_probabilidad": r["suma_segunda_probabilidad"],
                "probabilidades_exactas": r["probabilidades_exactas"],
            }
            for r in sorted(results, key=lambda r: r["aciertos_esperados"], reverse=True)
        ],
    }


def enumerate_columns(selected: list[tuple]) -> list[tuple[str, ...]]:
    """Todas las columnas del desarrollo (producto cartesiano de signos)."""
    per_match = [list(signs) for _, signs in selected]
    return list(itertools.product(*per_match))


def column_value(col: tuple[str, ...], probs: list[np.ndarray], public: list[np.ndarray], alpha: float) -> float:
    lp = sum(math.log(np.clip(probs[i][SIGN_INDEX[s]], EPS, 1.0)) for i, s in enumerate(col))
    lq = sum(math.log(np.clip(public[i][SIGN_INDEX[s]], EPS, 1.0)) for i, s in enumerate(col))
    return lp - alpha * lq


# --- Estrategias de referencia (solo comparativa) -----------------------------

def dev_singles(probs: list[np.ndarray]) -> list[tuple]:
    """Desarrollo de simples con el favorito de cada fuente."""
    return [(SIGNS[int(np.argmax(p))],) for p in probs]


def dev_from_field(partidos: list[dict], field: str) -> list[tuple] | None:
    """Desarrollo de simples a partir de un campo de la jornada ('sistema', 'comunidad')."""
    out = []
    for m in partidos:
        v = m.get(field)
        if v not in SIGNS:
            return None
        out.append((v,))
    return out


def monte_carlo(
    probs: list[np.ndarray],
    developments: dict[str, list[tuple]],
    column_sets: dict[str, list[tuple[str, ...]]],
    n_sims: int = 20000,
    seed: int = 42,
) -> dict[str, dict[str, float]]:
    """Simula jornadas y mide la distribución del mejor acierto de cada estrategia."""
    rng = np.random.default_rng(seed)
    n_matches = len(probs)
    results = np.zeros((n_sims, n_matches), dtype=int)
    for j, p in enumerate(probs):
        results[:, j] = rng.choice(3, size=n_sims, p=p)

    out: dict[str, dict[str, float]] = {}
    for name, sets in developments.items():
        hits = np.zeros(n_sims, dtype=int)
        for j, allowed in enumerate(sets):
            hits += np.isin(results[:, j], [SIGN_INDEX[s] for s in allowed])
        out[name] = summarize_hits(hits)
    for name, cols in column_sets.items():
        if not cols:
            continue
        mat = np.array([[SIGN_INDEX[s] for s in col] for col in cols])
        best = np.zeros(n_sims, dtype=int)
        for c in range(mat.shape[0]):
            best = np.maximum(best, (results == mat[c]).sum(axis=1))
        out[name] = summarize_hits(best)
    return out


def summarize_hits(hits: np.ndarray) -> dict[str, float]:
    return {
        "esperanza": float(hits.mean()),
        **{f"p_ge_{k}": float((hits >= k).mean()) for k in TAIL_THRESHOLDS},
    }


def render_ticket(partidos: list[dict], selected: list[tuple]) -> str:
    lines = []
    for m, (label, signs) in zip(partidos, selected, strict=False):
        local = str(m.get("local", "?"))
        visit = str(m.get("visitante", "?"))
        row = "".join("X" if s in signs else "." for s in ("1", "X", "2"))
        lines.append(f"  {m.get('num', '?'):>2}  {local:<22} vs {visit:<22}  [{row}]  ({label})")
    return "\n".join(lines)


# --- Núcleo reutilizable (T2) -------------------------------------------------

def _prob_for(match: dict, fuente_prob: str, override: dict | None) -> np.ndarray | None:
    """Probabilidades de un partido: override (modelo) > fuente_prob > None."""
    num = match.get("num")
    if override and num in override:
        p = override[num]
        if isinstance(p, dict) and all(s in p for s in SIGNS):
            return pct_to_prob(p)
    return pct_to_prob(match.get(fuente_prob))


def _signo_desde_marcador(score: object) -> str | None:
    """Infiere 1/X/2 de un marcador numérico `local-visitante`, sin inventar."""
    if not isinstance(score, str):
        return None
    parts = score.strip().split("-")
    if len(parts) != 2:
        return None
    try:
        home, away = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if home > away:
        return "1"
    if home < away:
        return "2"
    return "X"


def _optimize_partidos(
    partidos: list[dict],
    *,
    jornada: int,
    fuente_prob: str = "q15",
    publico: str = "lae",
    alpha: float = 0.6,
    pleno_num: int = 15,
    probs_override: dict | None = None,
    pleno_modelo: dict | None = None,
    n_sims: int = 20000,
    n_dobles: int | None = None,
) -> dict:
    """Optimiza el boleto de una lista de partidos bajo el contrato de columnas.

    - Por defecto, los 14 partidos del bloque principal se cubren con 3 dobles
      (evaluación exhaustiva de las 364 combinaciones) y 11 simples: 8 columnas.
    - `n_dobles=0` genera un boleto de una sola columna con los 14 favoritos.
    - El Pleno al 15 (pleno_num) se excluye del desarrollo y se juega aparte.
    """
    contract = columns_contract()
    if n_dobles is not None:
        if type(n_dobles) is not int or not 0 <= n_dobles <= contract["doubles"]:
            raise ValueError(f"n_dobles debe estar entre 0 y {contract['doubles']}")
        columns = 2 ** n_dobles
        contract = {
            **contract,
            "doubles": n_dobles,
            "columns_per_ticket": columns,
            "max_cost": round(columns * contract["price_per_column"], 2),
        }
    if pleno_num != 15:
        raise ValueError("Contrato 14+1: el Pleno debe ocupar la casilla 15")
    if type(n_sims) is not int or n_sims < 1 or not math.isfinite(alpha) or alpha < 0:
        raise ValueError("Se necesitan simulaciones positivas y alpha finito no negativo")
    ordered = sorted(require_positions(partidos), key=lambda m: m["num"])
    main_matches, pleno_match = ordered[:-1], ordered[-1]
    probs = [_prob_for(m, fuente_prob, probs_override) for m in main_matches]
    missing = [m["num"] for m, p in zip(main_matches, probs, strict=False) if p is None]
    if missing:
        raise ValueError(f"Sin probabilidades válidas en las casillas {missing}")
    public = publico_per_match(main_matches, publico)
    public_missing = [m["num"] for m, p in zip(main_matches, public, strict=False) if p is None]
    rank_by_public = not public_missing and alpha > 0

    exhaustive = evaluate_all_three_doubles(probs, n_doubles=contract["doubles"], matches=main_matches)
    best_combo = tuple(exhaustive["mejor_combinacion"]["dobles"])
    selected = build_double_development(probs, best_combo, matches=main_matches)
    best_metrics = evaluate_development(probs, selected, best_combo)

    n_columns = contract["columns_per_ticket"]
    cost = n_columns * contract["price_per_column"]

    all_cols = enumerate_columns(selected)
    # Las 8 columnas del boleto, ordenadas por valor (anti-popularidad).
    ranked_cols = sorted(
        all_cols, key=lambda c: column_value(c, probs, public, alpha) if rank_by_public
        else math.prod(probs[i][SIGN_INDEX[s]] for i, s in enumerate(c)), reverse=True
    )

    dev_sistema = dev_from_field(main_matches, "sistema")
    dev_comunidad = dev_from_field(main_matches, "comunidad")
    developments: dict[str, list[tuple]] = {
        "Boleto modelo (favoritos)": dev_singles(probs),
        f"Boleto optimizado ({contract['doubles']} dobles)": [s for _, s in selected],
    }
    if not public_missing:
        developments["Boleto popular (público)"] = dev_singles(public)
    if dev_sistema:
        developments["Boleto sistema quiniela15"] = dev_sistema
    if dev_comunidad:
        developments["Boleto comunidad"] = dev_comunidad
    column_sets: dict[str, list[tuple[str, ...]]] = {
        f"{n_columns} columnas del boleto": all_cols,
    }
    sims = monte_carlo(probs, developments, column_sets, n_sims=n_sims)

    pleno_info = None
    if pleno_match is not None:
        pp = _prob_for(pleno_match, fuente_prob, probs_override)
        pleno_info = {
            "num": pleno_match.get("num"),
            "signo": SIGNS[int(np.argmax(pp))] if pp is not None else None,
            "prob_favorito": round(float(np.max(pp)), 4) if pp is not None else None,
        }
        # Enriquecer con goles del modelo Dixon-Coles si están disponibles
        mm = pleno_match.get("modelo_maestro", {})
        if not isinstance(mm, dict) or not mm.get("disponible"):
            mm = pleno_modelo or {}
        if isinstance(mm, dict) and mm.get("disponible") and mm.get("tipo") == "pleno_15_marcador":
            pleno_info["marcador_predicho"] = mm.get("marcador_predicho")
            pleno_info["top_marcadores"] = mm.get("top_marcadores")
            pleno_info["goles_local"] = mm.get("goles_local")
            pleno_info["goles_visitante"] = mm.get("goles_visitante")
            pleno_info["goles_conjuntos"] = mm.get("goles_conjuntos")
            pleno_info["lambdas"] = mm.get("lambdas")
            pleno_info["seleccion"] = mm.get("seleccion")
            if pleno_info.get("signo") is None:
                pleno_info["signo"] = _signo_desde_marcador(pleno_info.get("marcador_predicho"))

    return {
        "jornada": jornada,
        "fuente_prob": fuente_prob,
        "publico": publico,
        "publico_ausente_en": public_missing,
        "ranking_columnas": "valor_anti_popularidad" if rank_by_public else "probabilidad",
        "contrato": contract,
        "n_dobles": contract["doubles"],
        "n_columnas": n_columns,
        "coste_euros": round(cost, 2),
        "aciertos_esperados": best_metrics["aciertos_esperados"],
        "desarrollo": [
            {
                "num": m.get("num"),
                "local": m.get("local"),
                "visitante": m.get("visitante"),
                "signos": list(s),
                "label": etiqueta,
                "segunda_probabilidad": round(second_probability(p), 4),
            }
            for m, (etiqueta, s), p in zip(main_matches, selected, probs, strict=False)
        ],
        "pleno15": pleno_info,
        "probabilidades_exactas": best_metrics["probabilidades_exactas"],
        "distribucion_aciertos": best_metrics["distribucion_aciertos"],
        "evaluacion_exhaustiva": exhaustive,
        "monte_carlo": sims,
        "columnas_top": [list(c) for c in ranked_cols],
    }


def optimize_jornada(
    jornada: int,
    *,
    fuente_prob: str = "q15",
    publico: str = "lae",
    alpha: float = 0.6,
    pleno_num: int = 15,
    probs_override: dict | None = None,
    pleno_modelo: dict | None = None,
    n_sims: int = 20000,
    cutoff_date: object = None,
    jornada_data: dict | None = None,
    n_dobles: int | None = None,
) -> dict:
    """Optimiza el boleto de una jornada completa (14 partidos + pleno aparte).

    El contrato por defecto es FIJO (3 dobles = 8 columnas = 6,00 EUR) y se
    lee de `CONFIG_MOTOR_V2.json`. Con `n_dobles=0` se genera una sola columna
    con los 14 favoritos, sin dobles.

    probs_override: dict {num_partido: {"1": p1, "X": px, "2": p2}} con las
    probabilidades del modelo (si se proporcionan, tienen prioridad sobre
    fuente_prob).
    """
    data = load_jornada_json(jornada) if jornada_data is None else jornada_data
    from scripts.motor.odds_at_cutoff import ODDS_GROUPS, odds_at_cutoff

    odds_keys = {key for group in ODDS_GROUPS for key in group} | {"cuota_1", "cuota_x", "cuota_2"}
    matches = []
    for match in validate_jornada(data, jornada):
        snapshot = {k: v for k, v in match.items() if k not in odds_keys}
        if cutoff_date is not None:
            verified, _ = odds_at_cutoff(match, cutoff_date)
            snapshot.update(verified)
        matches.append(snapshot)
    return _optimize_partidos(
        matches, jornada=jornada, fuente_prob=fuente_prob, publico=publico,
        alpha=alpha, pleno_num=pleno_num, probs_override=probs_override,
        pleno_modelo=pleno_modelo, n_sims=n_sims, n_dobles=n_dobles,
    )


# --- CLI ----------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Optimizador de boletos de La Quiniela (por defecto 3 dobles = 8 columnas = 6,00 EUR; --sin-dobles: 1 columna)"
    )
    parser.add_argument("--jornada", type=int, required=True, help="número de jornada (DATOS/QUINIELA15_J{N}.json)")
    parser.add_argument("--probabilidades", type=str, default=None, help="JSON con probabilidades del modelo (opcional)")
    parser.add_argument("--fuente-prob", choices=("q15", "lae", "apu", "modelo"), default="q15")
    parser.add_argument("--publico", choices=("lae", "apu", "q15"), default="lae")
    parser.add_argument("--alpha", type=float, default=0.6, help="exponente de valor anti-popularidad (solo ranking de columnas)")
    parser.add_argument("--pleno-num", type=int, choices=(15,), default=15, help="casilla fija del Pleno (15)")
    parser.add_argument("--n-sims", type=int, default=20000)
    parser.add_argument(
        "--sin-dobles",
        action="store_true",
        help="Una sola columna: los 14 partidos a signo simple (sin dobles)",
    )
    args = parser.parse_args()

    override = None
    if args.probabilidades:
        probs_file = Path(args.probabilidades)
        if not probs_file.exists():
            raise FileNotFoundError(f"No existe {probs_file}")
        with open(probs_file, encoding="utf-8-sig") as fh:
            prob_data = json.load(fh)
        items = prob_data if isinstance(prob_data, list) else prob_data.get("partidos", [])
        override = {}
        for i, item in enumerate(items, start=1):
            if isinstance(item, dict):
                inner = item.get("probabilidades", item)
                if isinstance(inner, dict):
                    inner = inner.get("modelo", inner)
                    num = item.get("numero", item.get("num", i))
                    if num in override or type(num) is not int or not 1 <= num <= 14:
                        raise ValueError(f"Probabilidades externas con número repetido o inválido: {num}")
                    override[num] = inner

    payload = optimize_jornada(
        args.jornada, fuente_prob=args.fuente_prob, publico=args.publico,
        alpha=args.alpha, pleno_num=args.pleno_num,
        probs_override=override or None, n_sims=args.n_sims,
        n_dobles=0 if args.sin_dobles else None,
    )

    contract = payload["contrato"]
    main_matches = payload["desarrollo"]
    selected = [(d["label"], tuple(d["signos"])) for d in payload["desarrollo"]]

    print("=" * 82)
    print(f"OPTIMIZADOR DE BOLETOS — jornada {args.jornada}  (prob: {payload['fuente_prob']} | público: {payload['publico']})")
    print("=" * 82)
    print(
        f"Contrato: {contract['doubles']} dobles = {contract['columns_per_ticket']} columnas "
        f"a {contract['price_per_column']:.2f} EUR = {contract['max_cost']:.2f} EUR max. "
        f"(v{contract['contract_version']})"
    )
    print(f"\nDesarrollo recomendado ({payload['n_columnas']} columnas, {payload['coste_euros']:.2f} EUR, "
          f"E[aciertos]={payload['aciertos_esperados']:.4f}):")
    print(render_ticket(main_matches, selected))
    print("  Pleno al 15: separado del desarrollo 1X2.")
    print(f"\nLas {len(payload['columnas_top'])} columnas por {payload['ranking_columnas']}:")
    for i, col in enumerate(payload["columnas_top"], 1):
        print(f"  {i:>2}. {''.join(col)}")

    exact = payload["probabilidades_exactas"]
    print("\nProbabilidades EXACTAS del desarrollo ganador (convolución, sin Monte Carlo):")
    for k in TAIL_THRESHOLDS:
        if f"p_ge_{k}" in exact:
            print(f"  ≥{k:>2}: {exact[f'p_ge_{k}']:>6.2%}")

    ev = payload["evaluacion_exhaustiva"]
    print(f"\nEvaluación exhaustiva: {ev['n_combinaciones']} combinaciones de {contract['doubles']} dobles evaluadas")
    print(f"  Mejor combinación (dobles en partidos {[i + 1 for i in ev['mejor_combinacion']['dobles']]}): "
          f"E[aciertos]={ev['mejor_combinacion']['aciertos_esperados']:.4f} | "
          f"suma 2ª probabilidad={ev['mejor_combinacion']['suma_segunda_probabilidad']:.4f}")
    print("  Top 5 por acierto esperado:")
    for i, r in enumerate(ev["top_10"][:5], 1):
        print(
            f"    {i}. dobles {[j + 1 for j in r['dobles']]} | "
            f"E[aciertos]={r['aciertos_esperados']:.4f} | "
            f"suma 2ª prob={r['suma_segunda_probabilidad']:.4f}"
        )

    print(f"\nComparación de estrategias — Monte Carlo ({args.n_sims:,} simulaciones):")
    sims = payload["monte_carlo"]
    price = contract["price_per_column"]

    def coste_estrategia(name: str) -> float:
        if name == "Boleto optimizado (3 dobles)":
            return float(payload["coste_euros"])
        if name == "8 columnas del boleto":
            return payload["n_columnas"] * price
        return price  # estrategias de simples = 1 columna

    thresholds = sorted(TAIL_THRESHOLDS, reverse=True)
    header = f"{'Estrategia':<30}{'Coste':>8}{'E[aciertos]':>12}" + "".join(f"{'P(≥' + str(k) + ')':>9}" for k in thresholds)
    print(header)
    print("-" * len(header))
    for name, m in sims.items():
        tails = "".join(f"{m[f'p_ge_{k}']:>9.2%}" for k in thresholds)
        print(f"{name:<30}{coste_estrategia(name):>7.2f}€{m['esperanza']:>12.3f}{tails}")
    print("  (nota: el desarrollo se elige por evaluación exhaustiva de las 364 combinaciones;")
    print("   las de simples de referencia son 1 columna (14 simples + pleno))")

    out_dir = settings.SALIDA_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"opt_boleto_j{args.jornada}.json"
    write_json(out_path, payload)
    print(f"\nGuardado en {out_path}")


if __name__ == "__main__":
    main()
