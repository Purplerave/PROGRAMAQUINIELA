"""EXP-D: Boleto del motor vs jornadas oficiales LAE (2023-24 a 2025-26) con premios reales.

Cruza las predicciones walk-forward del motor (point-in-time) con las jornadas
oficiales de DATOS/jornadas_lae (combinacion_ganadora + premios reales por
categoria). Reconstruye el boleto contrato: 14 signos fijos + 3 dobles =
8 columnas a 0,75 EUR (6,00 EUR/jornada). Compara:
  - regla de dobles ACTIVA (score ad-hoc)
  - regla de dobles p_2nd (ganancia esperada)
y calcula el retorno con los premios REALES de cada jornada (no estimados).

El Pleno al 15 se evalua aparte como acierto de bucket (se juega separado).
Las jornadas con equipos internacionales (Champions, Copa con equipos
extranjeros) se descartan: fuera del dominio Primera/Segunda del historico.
"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import MOTOR_QUINIELA_MAESTRO as motor
from scripts.motor.team_names import resolve_history_name

OUT_DIR = ROOT / "experimentos_ceo" / "resultados"


def load_predictions() -> pd.DataFrame:
    frames = []
    for y in range(2023, 2026):
        s = f"{y}-{y+1}"
        frames.append(pd.read_csv(ROOT / "salida" / f"predicciones_backtest_temporada_{s.replace('-', '_')}.csv"))
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df


def load_jornadas() -> list[dict]:
    out = []
    for y in range(2023, 2026):
        s = f"{y}-{y+1}"
        path = ROOT / "DATOS" / "jornadas_lae" / f"jornadas_lae_{s}.json"
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        out.extend(data["jornadas"])
    return out


def find_prediction(df: pd.DataFrame, local: str, visitante: str, fecha, season: str):
    home = resolve_history_name(local)
    away = resolve_history_name(visitante)
    sub = df[(df["home"] == home) & (df["away"] == away) & (df["season"] == season)]
    if sub.empty:
        sub = df[(df["home"] == home) & (df["away"] == away)]
        if sub.empty:
            return None
    if fecha is not None:
        sub = sub.assign(_d=[abs((d - fecha).days) for d in sub["date"]])
        sub = sub.sort_values("_d")
        if sub.iloc[0]["_d"] > 10:
            return None
    return sub.iloc[0]


def build_ticket(group: pd.DataFrame, rule: str, config: dict) -> list[str]:
    """Lista de signos/dobles del boleto en el orden de la jornada."""
    if rule == "activo":
        score = (
            (1 - group[["latest_prob_1", "latest_prob_x", "latest_prob_2"]].max(axis=1))
            + config["double_draw_weight"] * group["latest_prob_x"]
            + config["double_disagreement_weight"] * group["model_disagreement"]
            + np.where(group["division"].eq("Segunda"), config["double_segunda_bonus"], 0.0)
        ).to_numpy(dtype=float)
    elif rule == "p2nd":
        score = np.sort(group[["latest_prob_1", "latest_prob_x", "latest_prob_2"]].to_numpy(), axis=1)[:, 1]
    else:
        raise ValueError(rule)
    idx_doubles = set(group.index[np.argsort(score)[-3:]].tolist())
    signs = []
    for idx, row in group.iterrows():
        if idx in idx_doubles:
            signs.append(motor.build_double(
                row["latest_prob_1"], row["latest_prob_x"], row["latest_prob_2"],
                config["double_draw_threshold"], odd_1=row.get("open_odd_1"), odd_2=row.get("open_odd_2"),
            ))
        else:
            signs.append(row["latest_pred"])
    return signs


def hits_column(signs: list[str], ganadora: list[str]) -> list[int]:
    """Aciertos de cada una de las 8 columnas del boleto expandido."""
    options = [list(s) if len(s) > 1 else [s] for s in signs]
    hits = []
    for combo in itertools.product(*options):
        h = sum(1 for a, b in zip(combo, ganadora[:14]) if a == b)
        hits.append(h)
    return hits


def pleno_bucket_str(goals: int) -> str:
    return "M" if goals >= 3 else str(goals)


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True, parents=True)
    df = load_predictions()
    jornadas = load_jornadas()
    config = motor.active_hybrid_config()

    stats = {
        "activo": {"jornadas": 0, "hits": [], "premio": [], "p12": 0, "p13": 0, "p14": 0},
        "p2nd": {"jornadas": 0, "hits": [], "premio": [], "p12": 0, "p13": 0, "p14": 0},
    }
    pleno_hits = pleno_total = 0
    matches_found = matches_total = 0
    skipped = []

    for jornada in jornadas:
        fecha = pd.to_datetime(jornada.get("fecha")).date() if jornada.get("fecha") else None
        season = jornada["temporada"]
        ganadora = jornada.get("combinacion_ganadora")
        if not ganadora or len(ganadora) != 15:
            continue
        premios = {k: (v or {}).get("premio_euros") for k, v in (jornada.get("premios") or {}).items()}
        rows, found = [], 0
        for p in jornada["partidos"][:14]:
            matches_total += 1
            pred = find_prediction(df, p["local"], p["visitante"], fecha, season)
            if pred is not None:
                rows.append(pred)
                found += 1
        p15 = jornada.get("pleno15") or {}
        pred15 = find_prediction(df, p15.get("local", ""), p15.get("visitante", ""), fecha, season) if p15 else None

        if found < 14:
            skipped.append({"temporada": season, "jornada": jornada.get("jornada"), "encontrados": found})
            continue
        matches_found += found
        group = pd.DataFrame(rows)

        bucket_real = None
        if pred15 is not None and isinstance(ganadora[14], str) and len(ganadora[14]) == 2:
            real_local = pleno_bucket_str(int(ganadora[14][0])) if ganadora[14][0].isdigit() else "M"
            real_vis = pleno_bucket_str(int(ganadora[14][1])) if ganadora[14][1].isdigit() else "M"
            bucket_real = real_local + real_vis
            # bucket PRONOSTICADO por el motor (columna pleno15_bucket, formato "2-2")
            bucket_pred = str(pred15["pleno15_bucket"]).replace("-", "")
            pleno_total += 1
            pleno_hits += int(bucket_pred == bucket_real)

        for rule in ("activo", "p2nd"):
            signs = build_ticket(group, rule, config)
            col_hits = hits_column(signs, ganadora[:14])
            best = max(col_hits)
            premio_total = sum(float(premios[str(h)]) for h in col_hits if premios.get(str(h)))
            st = stats[rule]
            st["jornadas"] += 1
            st["hits"].append(best)
            st["premio"].append(premio_total)
            st["p12"] += int(best >= 12)
            st["p13"] += int(best >= 13)
            st["p14"] += int(best >= 14)

    results = {}
    for rule, st in stats.items():
        hits = np.array(st["hits"])
        premios = np.array(st["premio"])
        results[rule] = {
            "jornadas_evaluadas": st["jornadas"],
            "media_hits_max_columna": float(hits.mean()) if len(hits) else None,
            "P12": st["p12"] / st["jornadas"] if st["jornadas"] else None,
            "P13": st["p13"] / st["jornadas"] if st["jornadas"] else None,
            "P14": st["p14"] / st["jornadas"] if st["jornadas"] else None,
            "premio_medio_eur": float(premios.mean()) if len(premios) else None,
            "coste_eur": 6.0,
            "rentabilidad_pct": (float(premios.mean()) - 6.0) / 6.0 * 100 if len(premios) else None,
            "jornadas_con_premio": int((premios > 0).sum()) if len(premios) else 0,
        }
    results["pleno15_bucket_acierto"] = pleno_hits / pleno_total if pleno_total else None
    results["pleno15_jornadas"] = pleno_total
    results["jornadas_descartadas"] = skipped
    results["cobertura_partidos"] = f"{matches_found}/{matches_total}"

    (OUT_DIR / "exp_d_boletos_reales.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    for rule in ("activo", "p2nd"):
        v = results[rule]
        print(f"{rule}: jornadas={v['jornadas_evaluadas']} hits_max_col={v['media_hits_max_columna']:.3f} "
              f"P12={v['P12']:.3f} premio_medio={v['premio_medio_eur']:.2f} EUR ROI={v['rentabilidad_pct']:.1f}%")
    print(f"pleno15 bucket acc: {results['pleno15_bucket_acierto']:.4f} sobre {pleno_total} jornadas | cobertura: {results['cobertura_partidos']}")


if __name__ == "__main__":
    main()
