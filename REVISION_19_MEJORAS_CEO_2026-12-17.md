# REVISION 19 — Mejoras CEO: de-marginado power, dobles por ganancia esperada y Pleno al 15 con lambdas implícitas del mercado

**Fecha:** 2026-12-17 · **Autor:** CEO técnico (sesión autónoma de mejora) · **Estado: APLICADAS las tres, tras walk-forward estricto**

## Alcance

Tres cambios sobre el motor, cada uno validado con *walk-forward* por temporadas (2019-20 a 2026-27 parcial, 6.208 partidos, histórico saneado, modo producción, sin fuga). Los pesos del ensemble **no cambian**: sigue siendo mercado (0,951) + HGB (0,049).

| # | Cambio | Archivos |
|---|---|---|
| A | De-marginado de cuotas por **método power** (antes: reparto proporcional) | `scripts/motor/features.py` |
| B | Selección de los 3 dobles por **ganancia esperada p₂nd** (antes: score ad-hoc) | `MOTOR_QUINIELA_MAESTRO.py::simulate_doubles` |
| C | **Pleno al 15 con lambdas implícitas del mercado** (antes: medias rodantes de goles) | `scripts/motor/lambdas_mercado.py` (nuevo), `MOTOR_QUINIELA_MAESTRO.py::add_pleno_al_15`, `MOTOR_PREDICCION_JORNADA.py` |

## A. De-marginado power de las cuotas

**Motivo.** El reparto proporcional del margen hereda el sesgo favorito-apuesta larga: sobre-estima la probabilidad de las cuotas largas. El método power (pᵢ^k con k común por partido, búsqueda binaria) es una corrección mecánica **sin parámetros ajustados a resultados**.

**Cribado inicial** (probabilidades de mercado crudas, cierre, n=13.760 partidos 2010-2026): Brier 0,59635 → 0,59586 (power), LogLoss 0,99786 → 0,99714; Shin intermedio. La apertura confirma la dirección.

**Walk-forward completo** (mismo pipeline, config producción):

| Método | Acierto | Brier | LogLoss | 3 dobles |
|---|---|---|---|---|
| proporcional (v4) | 50,29 % | 0,60087 | 1,00429 | 8,481 |
| shin | 50,34 % | 0,60057 | 1,00381 | 8,513 |
| **power (adoptado)** | **50,32 %** | **0,60043** | **1,00363** | **8,518** |

Power gana o empata en todas las métricas; mejora el Brier/LogLoss de las probabilidades que alimentan el ensemble, los dobles, las bandas y el Pleno. **Descartado: shin** (peor que power en todo).

## B. Dobles por ganancia esperada (p₂nd)

**Argumento.** E[aciertos del boleto] es aditivo por partido y doblar el partido i añade exactamente P(segundo signo de i). Por tanto la regla óptima para maximizar la media de aciertos con 3 dobles es **doblar los 3 partidos con mayor p₂nd**: sin parámetros y sin pesos ajustables. La regla anterior ((1-confianza) + 0,7·p_X + 0,2·disagreement + bonus Segunda − penalización sobreconfianza) era un proxy ad-hoc.

**Walk-forward sobre las mismas 413 bloques de 15** (predicciones v4, sin reentrenar):

| Regla | Media aciertos/bloque | Δ pareado | McNemar p |
|---|---|---|---|
| activa (reconstrucción exacta, verificada contra `simulate_doubles`) | 8,4286 | — | — |
| **p₂nd (adoptada)** | **8,5109** | **+0,0823 ± 0,045** | **0,050** |
| p₂nd + penalización sobreconfianza | 8,4189 | — | descartada |
| p₂nd + bonus Segunda | 8,5036 | P(≥12) 4,6 % → 6,3 % | descartada (parámetro ajustado) |

En las predicciones v5 (con power) ambas reglas son estadísticamente indistinguibles (Δ = −0,019, p = 0,82): el cambio es inocuo en el peor caso y óptimo en esperanza; se elimina la penalización de sobreconfianza porque p₂nd ya incorpora el segundo signo real (la regla ad-hoc lo sustituía por p₂nd + p₃rd).

**Jornadas oficiales LAE (EXP-D, 68 jornadas 2023-24 a 2025-26 con premios reales):** p₂nd da premio medio 1,15 € → 1,94 € (v5) y P(≥12) 2 → 3 jornadas. Muestra pequeña; solo como confirmación de dirección.

## C. Pleno al 15 con lambdas implícitas del mercado

**Motivo.** Las lambdas de forma (medias rodantes de goles/tiros) ignoran la información agregada del mercado 1X2. Ajustamos (λ_local, λ_visit) de Dixon-Coles por mínimos cuadrados contra las probabilidades implícitas del mercado al corte (sin fuga: cuotas previas al cierre). Fallback a lambdas de forma sin mercado.

**Walk-forward** (6.208 partidos, rho = −0,036):

| Variante | Acierto bucket (16) | Marcador top-1 | Marcador top-3 |
|---|---|---|---|
| forma (v4) | 13,39 % | 13,34 % | 34,79 % |
| **mercado (adoptado)** | **14,88 %** | **14,48 %** | **38,61 %** |
| blend 50/50 | 14,05 % | 13,69 % | 37,64 % |
| blend 30/70 | 14,64 % | 14,03 % | 37,89 % |

**Pareado:** 581 partidos ganados por mercado vs 488 por forma; **McNemar p = 0,0049**. Es la mejora más clara de la revisión. **Descartados: los blends** (el mercado puro domina). En el motor oficial v5 (rho estimado por temporada): bucket 13,39 % → **14,61 %**.

**Backtest de jornadas reales LAE** (66 plenos jugados): 19,7 % → 16,7 % acierto de bucket; diferencia no significativa (13 vs 11 aciertos; muestra pequeña, la evidencia válida es el walk-forward).

## Resultado global v5 (backtest oficial, 6.208 partidos, 2019-20 → 2026-27 parcial)

| Métrica | v4 (baseline) | v5 | Δ |
|---|---|---|---|
| Acierto simple motor | 50,29 % | **50,32 %** | +0,03 pp |
| Acierto favorito mercado | 49,97 % | 49,97 % | — |
| Gap motor-mercado | +0,32 pp (p=0,128) | **+0,35 pp (p=0,084)** | hacia significancia |
| Brier modelo | 0,60087 | **0,60043** | −0,00044 |
| LogLoss modelo | 1,00429 | **1,00363** | −0,00066 |
| 3 dobles (media de medias por temporada) | 8,481 | **8,499** | +0,018 |
| Pleno al 15: bucket | 13,39 % | **14,61 %** | +1,22 pp |
| Pleno al 15: marcador top-1 | 13,34 % | **14,11 %** | +0,77 pp |
| Pleno al 15: marcador top-3 | 34,79 % | **38,56 %** | +3,8 pp |

Lectura honesta: el motor sigue **sin batir al mercado** de forma significativa (p=0,084, IC95 [−0,03; +0,74] pp). Lo que mejora v5 es la **calidad de las probabilidades** (Brier/LogLoss frente al propio mercado de-marginado) y **todas las métricas del Pleno al 15**, que era el punto más débil del motor. La ventaja publicada no debe citarse como victoria; la evidencia prospectiva sigue a cero hasta llenar el registro append-only.

## Experimentos ejecutados y descartados (resumen)

| Experimento | Veredicto | Motivo |
|---|---|---|
| EXP-A: de-marginado power | **ADOPTADO** | Brier/LogLoss/3 dobles mejores walk-forward; transformación mecánica sin fuga |
| EXP-A: de-marginado Shin | descartado | Mejora menos que power en todo |
| EXP-B: dobles p₂nd | **ADOPTADO** | Óptimo teórico sin parámetros; +0,082 aciertos/bloque (p=0,05) en v4; inocuo en v5 |
| EXP-B: p₂nd + penalización / + bonus Segunda | descartados | Peor o parámetro ajustado sin ganancia consistente |
| EXP-C: lambdas mercado Pleno | **ADOPTADO** | +1,50 pp bucket, p=0,005; top-3 +3,8 pp |
| EXP-C: blends forma/mercado | descartados | El mercado puro domina ambos |
| EXP-D: boletos reales LAE con premios reales | herramienta nueva | 68 jornadas; contrato 6 € recupera ~1,15-1,94 €: el RTP sin Pleno es estructuralmente malo; sirve como métrica prospectiva |

## Reproducibilidad

```bash
python3 experimentos_ceo/demarginado_check.py            # cribado A
python3 experimentos_ceo/EXPERIMENTO_A_DEMARGINADO.py    # walk-forward A (reevalúa features)
python3 experimentos_ceo/EXPERIMENTO_B_DOBLES_ESPERANZA.py
python3 experimentos_ceo/EXPERIMENTO_C_PLENO_MERCADO.py
python3 experimentos_ceo/EXPERIMENTO_D_BOLETOS_REALES.py # exige jornadas LAE en DATOS/
python3 scripts/backtests/BACKTEST_HISTORICO_TEMPORADAS.py --save-predictions  # backtest oficial
python3 -m pytest tests/test_mejoras_revision19.py -q    # tests de las tres piezas
```

## Límites

- Las probabilidades de cierre siguen siendo la entrada: no sirve para afirmar ROI de value betting (limitación ya documentada).
- El EV de los premios de jornadas LAE usa los premios REALES publicados por categoría, pero el Pleno al 15 se juega aparte y su premio no entra en el contrato de 6 €.
- 2026-27 es temporada parcial (314 partidos).
