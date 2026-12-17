# Ablación del régimen de cuotas 2010-2019 — 2026-12-18

## Objetivo

Cerrar la recomendación de [la auditoría del fallback de cuotas de cierre](AUDITORIA_FALLBACK_CIERRE_2026-12-09.md):
medir la importancia causal del bloque 2010-2019 (7.552 filas de entrenamiento cuyo
`market_source` es `open_b365`, es decir, cuotas de apertura usadas como fallback por
ausencia de cierre real) sobre las métricas oficiales del walk-forward 2019-2026.

El auditor del 09/12/2026 pedía exactamente esto: «una ablación de filas de
entrenamiento sin cierres reales, con el mismo periodo de test 2019-2026 y
comparativa con el favorito de mercado». No se alteran CSV, pesos, bandas ni umbrales.

## Diseño

- **Script:** `scripts/backtests/ABLACION_REGIMEN_CIERRE.py` (solo lectura de datos;
  escribe en `salida/ablacion_regimen_cierre/`).
- **Cambio en el motor:** `run_season_backtest()` acepta un parámetro opcional
  `train_row_filter` (callable que devuelve una máscara sobre el train). El camino
  oficial no pasa ningún filtro y su comportamiento es idéntico (suite completa:
  465 tests en verde antes y después del cambio).
- **Brazo control:** entrenamiento oficial, todas las filas anteriores al test
  (incluye el bloque fallback 2010-2019).
- **Brazo ablación:** mismo walk-forward, misma configuración de producción
  (`motor_quinielistico_v4`, pesos congelados), mismas features rodantes
  point-in-time; la única diferencia es que el conjunto de entrenamiento excluye
  las filas sin cierre real (`train.market_source == 'close_avg'`).
- **Ventana:** test 2019-2020 a 2026-2027. La temporada 2019-2020 no es entrenable
  en el brazo ablación (no existe ninguna fila con cierre real antes de su primer
  partido) y se registra como omitida. La comparación pareada principal usa la
  intersección de partidos evaluados por ambos brazos; el resumen citable para
  comparar con la referencia oficial es la ventana cerrada 2020-2026.

## Resultados por temporada (acierto simple del motor)

| Temporada | Control | Ablación | Mercado | Train control | Train ablación |
|---|---:|---:|---:|---:|---:|
| 2019-2020 | 46,91 % | omitida | 45,96 % | 7.552 | 0 |
| 2020-2021 | 50,83 % | 50,95 % | 50,24 % | 8.394 | 842 |
| 2021-2022 | 48,69 % | 48,93 % | 47,98 % | 9.236 | 1.684 |
| 2022-2023 | 50,12 % | 51,07 % | 50,12 % | 10.078 | 2.526 |
| 2023-2024 | 50,59 % | 50,48 % | 50,59 % | 10.920 | 3.368 |
| 2024-2025 | 52,38 % | 52,02 % | 52,38 % | 11.762 | 4.210 |
| 2025-2026 | 51,54 % | 51,31 % | 51,54 % | 12.604 | 5.052 |
| 2026-2027 (parcial) | 52,87 % | 52,87 % | 52,55 % | 13.446 | 5.894 |

## Conclusión principal (ventana cerrada 2020-2026, 5.052 partidos comunes)

| Contraste | Acierto | Gap | McNemar p |
|---|---:|---:|---:|
| Control | 50,69 % | +0,218 pp vs mercado | 0,386 |
| Ablación | 50,79 % | +0,317 pp vs mercado | 0,263 |
| **Control vs ablación** | — | **−0,099 pp** | **0,712** |

- El contraste causal de interés (control vs ablación) es **estadísticamente
  indistinguible de cero** (p = 0,712; IC95 bootstrap por partido [−0,009; +0,011]).
- En la ventana común completa (5.366 partidos, 2020-2027 parcial): control 50,82 %,
  ablación 50,91 %, gap −0,09 pp, p = 0,712. Mismo veredicto.
- **Métricas secundarias apuntan en la misma dirección** (todas dentro del ruido):
  - 3 dobles medio (bloques mecánicos): control 8,429 vs ablación 8,518.
  - Brier multicategoría: 0,5978 vs 0,5977.
  - Log-loss multicategoría: 1,0002 vs 1,0001.
  - La ablación es numéricamente mejor o igual en las tres, sin significancia.

## Respuesta a la pregunta de la auditoría

**El bloque 2010-2019 con cuotas fallback no aporta señal mensurable al modelo en
la ventana de evaluación oficial.** Quitarlo del entrenamiento no empeora ninguna
métrica citable (acierto, 3 dobles, Brier, log-loss) y numéricamente las deja igual
o ligeramente mejores. Las cifras oficiales de `production_reference` (que solo
evalúa 2019-2026) **no dependen materialmente** de ese régimen de datos: la salvedad
metodológica que la auditoría imponía a las afirmaciones históricas queda acotada
como robustez (la conclusión del pipeline es la misma con o sin esas filas).

## Qué NO concluye este experimento

- No demuestra que el modelo "bate al mercado": ambos brazos siguen siendo
  indistinguibles del favorito (p ≥ 0,26). El +0,32 pp de la ablación es ruido
  con la misma estructura que el +0,32 pp ya conocido del motor.
- No evalúa ROI ni premios: este experimento mide acierto y scores probabilísticos,
  no dinero.
- No elimina la precaución sobre afirmaciones de movimiento apertura→cierre que
  usen las filas 2010-2019 como observaciones de cierre: ahí el fallback sigue
  siendo apertura, no cierre.
- La temporada 2019-2020 queda fuera del brazo ablación por construcción (no hay
  cierre real previo); por eso el citable pareado es la ventana 2020-2026.

## Decisión operativa

1. **No se cambia el pipeline oficial.** La regla del proyecto (GOAL_MAESTRO §5)
   prohíbe tocar pesos/bandas/umbrales durante la ventana de evaluación
   prospectiva, y este experimento no ofrece mejora significativa que justifique
   una excepción.
2. La infraestructura de ablación (`train_row_filter`) queda disponible para
   futuros experimentos de composición de entrenamiento sin duplicar código.
3. Las cifras de este informe pueden citarse como prueba de robustez del backtest
   oficial frente al régimen de cuotas del entrenamiento.

## Reproducción

```bash
python scripts/backtests/ABLACION_REGIMEN_CIERRE.py
# salida: salida/ablacion_regimen_cierre/{ablacion_regimen_cierre.json,csv,
#         ablacion_regimen_cierre_resumen.json, predicciones_{control,ablacion}_*.csv}
```

Protocolo completo (SHA-256 del histórico saneado, del código, de la configuración
y entorno numérico) en `salida/ablacion_regimen_cierre/ablacion_regimen_cierre.json`
→ clave `protocolo`.
