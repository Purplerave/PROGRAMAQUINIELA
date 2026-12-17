"""Ablación del régimen de cuotas 2010-2019 (fallback a apertura).

Experimento recomendado por reports/AUDITORIA_FALLBACK_CIERRE_2026-12-09.md:
medir cuánto influye en el walk-forward oficial el bloque de filas de
entrenamiento sin cuotas de cierre real (7.552 filas 2010-2019 cuyo
market_source es open_b365). La auditoría deja explícito que NO se alteran
CSV, fallback, pesos ni umbrales: este script es solo lectura de datos y
escribe resultados en su propia carpeta de salida.

Diseño (dos brazos, mismo test, misma configuración de producción
motor_quinielistico_v4, mismas features point-in-time):

- control:  entrenamiento oficial (todas las filas anteriores al test).
- ablacion: entrenamiento solo con filas market_source == close_avg
            (cierre real observado). La temporada 2019-2020 no es entrenable
            en este brazo (no existe cierre real antes de su primer partido)
            y se registra como omitida; la comparación pareada se calcula
            sobre la intersección de partidos evaluados por ambos brazos.

Las features rodantes (forma, goles, tiros...) se calculan sobre todo el
histórico en ambos brazos y no dependen de cuotas: la única diferencia entre
brazos es el CONJUNTO DE FILAS DE ENTRENAMIENTO del ensemble (HGB + pesos
activos), tal y como pide la ablación de la auditoría.

Métricas por temporada y agregadas: acierto simple, favorito de mercado,
media de 3 dobles, log-loss y Brier multicategoría, y contrastes pareados
McNemar con IC bootstrap (misma semilla y método que el backtest oficial):
control vs mercado, ablación vs mercado y control vs ablación (el contraste
causal de interés).

Uso:
    python scripts/backtests/ABLACION_REGIMEN_CIERRE.py [--historico saneado]
        [--from-season 2019-2020] [--to-season 2025-2026]
        [--out-dir salida/ablacion_regimen_cierre]
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import MOTOR_QUINIELA_MAESTRO as motor
from scripts.json_output import write_json

BOOTSTRAP_SEED = 20260824  # misma semilla que BACKTEST_HISTORICO_TEMPORADAS


def _season(value: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{4}", value) or int(value[5:]) != int(value[:4]) + 1:
        raise argparse.ArgumentTypeError(f"Temporada inválida: {value!r}; usa AAAA-AAAA en años consecutivos")
    return value


def close_real_filter(train: pd.DataFrame) -> pd.Series:
    """Máscara de la ablación: solo filas cuyo mercado es cierre real."""
    return train["market_source"].eq("close_avg")


def evaluation_protocol(source: str, from_season: str, to_season: str) -> dict:
    """Identifica dataset, código, configuración y entorno del experimento."""
    if source == "saneado":
        files = [motor.SANITIZED_HISTORY]
    elif source == "original":
        files = sorted(
            path for division in motor.DIVISION_LABELS for path in (motor.RAW_BASE / division).glob("*.csv")
        )
    else:
        raise ValueError(f"Fuente histórica no válida: {source}")
    hashes = [hashlib.sha256(path.read_bytes()).hexdigest() for path in files]
    dataset_hash = hashes[0] if source == "saneado" else hashlib.sha256("".join(hashes).encode("ascii")).hexdigest()
    code_files = [Path(__file__), Path(motor.__file__), Path(motor.settings.__file__)]
    code_hashes = [hashlib.sha256(p.read_bytes()).hexdigest() for p in code_files]
    return {
        "tipo": "ablacion_regimen_cierre_v1",
        "codigo_sha256": hashlib.sha256("".join(code_hashes).encode("ascii")).hexdigest(),
        "entorno_numerico": {"python": platform.python_version(), **{
            name: importlib.metadata.version(name) for name in ("numpy", "pandas", "scipy", "scikit-learn")
        }},
        "modo": "production",
        "historico": source,
        "historico_sha256": dataset_hash,
        "config_sha256": hashlib.sha256(motor.settings.CONFIG_PATH.read_bytes()).hexdigest(),
        "desde_temporada": from_season,
        "hasta_temporada": to_season,
        "filtro_ablacion": "train.market_source == 'close_avg'",
        "nota": "Features rodantes idénticas en ambos brazos; solo cambia el conjunto de filas de entrenamiento.",
    }


def paired_statistics(frame: pd.DataFrame, left: str, right: str) -> dict:
    """McNemar pareado + IC bootstrap entre dos columnas de acierto."""
    required = {left, right}
    if not required.issubset(frame.columns):
        return {"n": 0, "mcnemar_pvalue": None}
    valid = frame.dropna(subset=[left, right])
    if valid.empty:
        return {"n": 0, "mcnemar_pvalue": None}
    a = valid[left].astype(bool).to_numpy()
    b = valid[right].astype(bool).to_numpy()
    a_only = int((a & ~b).sum())
    b_only = int((~a & b).sum())
    discordant = a_only + b_only
    pvalue = (
        float(binomtest(a_only, discordant, 0.5, alternative="two-sided").pvalue) if discordant else 1.0
    )
    differences = a.astype(float) - b.astype(float)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    samples = np.concatenate([
        rng.choice(differences, size=(100, len(differences)), replace=True).mean(axis=1)
        for _ in range(50)
    ])
    low, high = np.quantile(samples, [0.025, 0.975])
    return {
        "n": int(len(valid)),
        f"{left}_accuracy": float(a.mean()),
        f"{right}_accuracy": float(b.mean()),
        "gap": float(differences.mean()),
        "discordant_left_only": a_only,
        "discordant_right_only": b_only,
        "mcnemar_pvalue": pvalue,
        "bootstrap_gap_ci95": [float(low), float(high)],
    }


def probabilistic_scores(frame: pd.DataFrame, model_prefix: str) -> dict:
    """Brier y log-loss multiclase del modelo con prefijo dado vs mercado."""
    model_keys = [f"{model_prefix}_prob_{s}" for s in ("1", "x", "2")]
    market_keys = [f"market_{s}" for s in ("1", "x", "2")]
    keys = model_keys + market_keys
    if not set(keys + ["result"]).issubset(frame.columns):
        return {"n": 0}
    numbers = frame[keys].to_numpy(dtype=float)
    valid = np.isfinite(numbers).all(axis=1) & frame["result"].isin(motor.LABEL_MAP).to_numpy()
    if not valid.any():
        return {"n": 0}
    labels = frame.loc[valid, "result"].map(motor.LABEL_MAP).to_numpy(dtype=int)
    encoded = np.eye(3)[labels]

    def score(probs: np.ndarray) -> dict:
        observed = probs[np.arange(len(labels)), labels]
        return {
            "brier": float(np.square(probs - encoded).sum(axis=1).mean()),
            "log_loss": float(-np.log(np.maximum(observed, np.finfo(float).eps)).mean()),
        }

    return {"n": int(valid.sum()), "modelo": score(numbers[valid, :3]), "mercado": score(numbers[valid, 3:])}


def season_row(season: str, arm: str, predictions: pd.DataFrame, metrics: dict, elapsed: float) -> dict:
    model = metrics["latest_season_model"]
    return {
        "season": season,
        "brazo": arm,
        "train_matches": metrics["train_matches"],
        "train_seasons": len(metrics["train_seasons"]),
        "test_matches": metrics["test_matches"],
        "accuracy_simple": model["accuracy_simple"],
        "accuracy_market_favorite": model["accuracy_market_favorite"],
        "mean_hits_3_dobles": model["mean_hits_3_dobles"],
        "segundos": round(elapsed, 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ablación: entrenamiento con/ sin filas sin cierre real (auditoría 2026-12-09)."
    )
    parser.add_argument("--from-season", default="2019-2020", type=_season)
    parser.add_argument("--to-season", type=_season, help="Por defecto, la última disponible")
    parser.add_argument("--historico", choices=("saneado", "original"), default=motor.settings.official_history_source())
    parser.add_argument("--out-dir", type=Path, default=PROJECT_ROOT / "salida" / "ablacion_regimen_cierre")
    args = parser.parse_args()
    if args.to_season and args.to_season < args.from_season:
        parser.error("--to-season no puede ser anterior a --from-season")

    raw = motor.load_raw_history(args.historico)
    seasons = sorted(
        raw.loc[raw["result"].isin(motor.LABEL_MAP), "season"].dropna().unique(), key=motor.season_sort_key
    )
    selected = [s for s in seasons if args.from_season <= s and (not args.to_season or s <= args.to_season)]
    if not selected:
        parser.error("No hay temporadas evaluables en el rango solicitado")
    end = args.to_season or selected[-1]

    protocol = evaluation_protocol(args.historico, selected[0], end)
    features = motor.rolling_team_features(raw)
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []
    control_frames: list[pd.DataFrame] = []
    ablation_frames: list[pd.DataFrame] = []
    omitted: list[dict] = []

    for season in selected:
        print(f"== {season} ==", flush=True)
        t0 = time.time()
        try:
            control_preds, control_metrics = motor.run_season_backtest(features, season)
        except ValueError as exc:
            print(f"  control: ERROR: {exc}", file=sys.stderr)
            rows.append({"season": season, "brazo": "control", "error": str(exc)})
            control_preds = None
        else:
            control_frames.append(control_preds)
            rows.append(season_row(season, "control", control_preds, control_metrics, time.time() - t0))
            control_preds.to_csv(out_dir / f"predicciones_control_{season}.csv", index=False, encoding="utf-8-sig")
            print(
                f"  control: simple {rows[-1]['accuracy_simple']:.2%} | mercado "
                f"{rows[-1]['accuracy_market_favorite']:.2%} | 3 dobles {rows[-1]['mean_hits_3_dobles']:.2f} "
                f"| train {rows[-1]['train_matches']} | {rows[-1]['segundos']}s"
            )

        t1 = time.time()
        try:
            ablation_preds, ablation_metrics = motor.run_season_backtest(
                features, season, train_row_filter=close_real_filter
            )
        except ValueError as exc:
            print(f"  ablacion: OMITIDA ({exc})", file=sys.stderr)
            omitted.append({"season": season, "motivo": str(exc)})
        else:
            ablation_frames.append(ablation_preds)
            rows.append(season_row(season, "ablacion", ablation_preds, ablation_metrics, time.time() - t1))
            ablation_preds.to_csv(out_dir / f"predicciones_ablacion_{season}.csv", index=False, encoding="utf-8-sig")
            print(
                f"  ablacion: simple {rows[-1]['accuracy_simple']:.2%} | mercado "
                f"{rows[-1]['accuracy_market_favorite']:.2%} | 3 dobles {rows[-1]['mean_hits_3_dobles']:.2f} "
                f"| train {rows[-1]['train_matches']} | {rows[-1]['segundos']}s"
            )

    frame = pd.DataFrame(rows)
    frame.to_csv(out_dir / "ablacion_regimen_cierre.csv", index=False, encoding="utf-8-sig")

    summary: dict = {"protocolo": protocol, "temporadas": selected, "omisiones": omitted}
    if control_frames and ablation_frames:
        control_all = pd.concat(control_frames, ignore_index=True)
        ablation_all = pd.concat(ablation_frames, ignore_index=True)
        keys = ["season", "date", "division", "home", "away"]
        control_keep = control_all[keys + [
            "latest_hit", "favorite_market_hit", "result",
            "latest_prob_1", "latest_prob_x", "latest_prob_2",
            "market_1", "market_x", "market_2",
        ]].copy()
        ablation_keep = ablation_all[keys + ["latest_hit", "latest_prob_1", "latest_prob_x", "latest_prob_2"]].copy()
        ablation_keep = ablation_keep.rename(columns={
            "latest_hit": "ablation_hit",
            "latest_prob_1": "ablation_prob_1",
            "latest_prob_x": "ablation_prob_x",
            "latest_prob_2": "ablation_prob_2",
        })
        common = control_keep.merge(ablation_keep, on=keys, how="inner")
        summary["interseccion_partidos"] = int(len(common))
        summary["pareado_comun"] = {
            "control_vs_mercado": paired_statistics(common, "latest_hit", "favorite_market_hit"),
            "ablacion_vs_mercado": paired_statistics(common, "ablation_hit", "favorite_market_hit"),
            "control_vs_ablacion": paired_statistics(common, "latest_hit", "ablation_hit"),
        }
        summary["scores_prob_comun"] = {
            "control": probabilistic_scores(common, "latest"),
            "ablacion": probabilistic_scores(common, "ablation"),
        }
        # 3 dobles medio por brazo (proxy del motor, mismos bloques mecánicos)
        cfg = motor.active_hybrid_config()
        for name, preds in (("control", control_all), ("ablacion", ablation_all)):
            dobles = motor.simulate_doubles(preds.copy(), "latest", cfg)
            hit_col = "hits_3_dobles" if "hits_3_dobles" in dobles.columns else next(
                (c for c in dobles.columns if "hits" in c), None
            )
            if hit_col is not None:
                summary[f"media_3_dobles_{name}"] = float(dobles[hit_col].mean())

    write_json(out_dir / "ablacion_regimen_cierre.json", {"protocolo": protocol, "rows": rows, "resumen": summary})
    write_json(out_dir / "ablacion_regimen_cierre_resumen.json", summary)
    print(json.dumps(summary.get("pareado_comun", {}), ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in summary.items() if k.startswith("media_3_dobles")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
