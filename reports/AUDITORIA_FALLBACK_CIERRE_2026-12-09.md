# Auditoría del fallback de cuotas de cierre — 2026-12-09

## Alcance y método

Inspección solo lectura de los CSV bajo `DATOS/historico_raw`, usando el auditor
`dataset_quality` que ejecuta `scripts/datos/VALIDAR_DATASETS.py`. No se modificaron CSV,
configuración, pesos ni umbrales. «Sin cierre real» significa que no hay una tripleta completa
`AvgC*` o `B365C*`; el cierre efectivo puede entonces proceder de un fallback. El porcentaje se
calcula sobre filas no vacías de cada archivo. `Usables` conserva la definición del validador y no
es el denominador de ese porcentaje.

Reproducción, desde la raíz del repositorio:

```bash
python scripts/datos/VALIDAR_DATASETS.py
python scripts/datos/VALIDAR_DATASETS.py --json /tmp/auditoria_fallback_cierre.json
```

El JSON se escribe solo si se solicita y la ruta no existe. El análisis de abajo no depende de
modificar ni regenerar datos.

## Magnitud por temporada y división

| División | Temporada | Filas no vacías | Usables | Sin cierre real | % sin cierre real |
|---|---:|---:|---:|---:|---:|
| Primera | 2010-2011 | 380 | 380 | 380 | 100,0 % |
| Primera | 2011-2012 | 380 | 380 | 380 | 100,0 % |
| Primera | 2012-2013 | 380 | 380 | 380 | 100,0 % |
| Primera | 2013-2014 | 380 | 380 | 380 | 100,0 % |
| Primera | 2014-2015 | 380 | 380 | 380 | 100,0 % |
| Primera | 2015-2016 | 380 | 380 | 380 | 100,0 % |
| Primera | 2016-2017 | 380 | 380 | 380 | 100,0 % |
| Primera | 2017-2018 | 380 | 380 | 380 | 100,0 % |
| Primera | 2018-2019 | 380 | 380 | 380 | 100,0 % |
| Primera | 2019-2020 | 380 | 380 | 0 | 0,0 % |
| Primera | 2020-2021 | 380 | 380 | 0 | 0,0 % |
| Primera | 2021-2022 | 380 | 380 | 0 | 0,0 % |
| Primera | 2022-2023 | 380 | 380 | 0 | 0,0 % |
| Primera | 2023-2024 | 380 | 380 | 0 | 0,0 % |
| Primera | 2024-2025 | 380 | 380 | 0 | 0,0 % |
| Primera | 2025-2026 | 380 | 380 | 0 | 0,0 % |
| Primera | 2026-2027 | 141 | 141 | 0 | 0,0 % |
| Segunda | 2010-2011 | 462 | 461 | 462 | 100,0 % |
| Segunda | 2011-2012 | 462 | 460 | 462 | 100,0 % |
| Segunda | 2012-2013 | 462 | 461 | 462 | 100,0 % |
| Segunda | 2013-2014 | 462 | 462 | 462 | 100,0 % |
| Segunda | 2014-2015 | 462 | 462 | 462 | 100,0 % |
| Segunda | 2015-2016 | 462 | 462 | 462 | 100,0 % |
| Segunda | 2016-2017 | 462 | 462 | 462 | 100,0 % |
| Segunda | 2017-2018 | 462 | 461 | 462 | 100,0 % |
| Segunda | 2018-2019 | 462 | 441 | 462 | 100,0 % |
| Segunda | 2019-2020 | 462 | 462 | 0 | 0,0 % |
| Segunda | 2020-2021 | 462 | 462 | 0 | 0,0 % |
| Segunda | 2021-2022 | 462 | 462 | 0 | 0,0 % |
| Segunda | 2022-2023 | 462 | 462 | 0 | 0,0 % |
| Segunda | 2023-2024 | 462 | 462 | 0 | 0,0 % |
| Segunda | 2024-2025 | 462 | 462 | 0 | 0,0 % |
| Segunda | 2025-2026 | 462 | 462 | 0 | 0,0 % |
| Segunda | 2026-2027 | 173 | 173 | 0 | 0,0 % |

**Totales:** 7.578 de 13.786 filas no vacías no tienen cierre real (54,97 %). Las 7.578
pertenecen íntegramente a las nueve temporadas 2010-2011 a 2018-2019: 3.420 filas de Primera y
4.158 de Segunda. Desde 2019-2020 en adelante, el auditor encuentra cierre real en todas las
filas observadas. De las 7.578 filas antiguas, 7.552 tienen apertura y cierre efectivo iguales;
las otras 26 no deben interpretarse como un cierre real por el hecho de que los valores difieran.

## ¿Qué afirmaciones dependen de estas filas?

### Sí dependen o requieren una salvedad

- **Cualquier afirmación histórica de movimiento apertura→cierre o valor de cierre** que incluya
  2010-2019: para esas filas el cierre no está observado. Una igualdad entre apertura y cierre
  efectivo no es evidencia de que el mercado no se moviese.
- **El entrenamiento walk-forward sí consume parte de este régimen.** `MOTOR_QUINIELA_MAESTRO.py`
  selecciona primero tripletas de cierre y luego tripletas de apertura; `market_source` conserva
  esa procedencia. Las features de cuotas (`odd_*`, probabilidades de mercado y derivadas) están
  entre las columnas de entrenamiento. Por tanto, las temporadas de 2010-2019 entran como datos de
  apertura/fallback al entrenar modelos posteriores. Sus predicciones no son independientes de ese
  régimen de datos.
- Las evaluaciones que comparen desempeño **por fuente de mercado** deben mantener el desglose
  `cierre_real` / `apertura_fallback`; no deben combinarse y describirse como una comparación de
  cierres reales.

### Lo que esta auditoría no invalida por sí sola

- En la referencia de producción versionada en `reports/production_reference.json`, las 5.894
  observaciones evaluadas entre 2019-2020 y 2025-2026 aparecen en el desglose como `cierre_real`
  (`close_avg`). Eso concuerda con el inventario actual: ninguna fila de prueba de esas temporadas
  está marcada sin cierre real. Así que **la cuota de mercado de prueba** en esa referencia no se
  sustituye por apertura.
- Esto **no demuestra que la puntuación del modelo sea independiente del fallback**: el set de
  entrenamiento de esas evaluaciones incluye temporadas anteriores y sus features de mercado.
  Haría falta repetir el walk-forward con una comparación controlada (entrenamiento histórico
  completo frente a entrenamiento sin esas filas, manteniendo intacto el test y la configuración)
  para medir cuánto cambian las métricas. No se ha ejecutado esa ablación aquí.
- Resultados basados solo en goles/resultados o modelos que no usan cuotas no dependen directamente
  de que falte un cierre, aunque todavía pueden compartir el mismo corte temporal o corpus.

## Decisión recomendada

No alterar ni borrar los CSV ni cambiar fallback, pesos o umbrales. Mantener explícito el origen de
cada tripleta en los análisis. Para valorar la importancia causal del bloque 2010-2019, ejecutar
como experimento separado una ablación de filas de entrenamiento sin cierres reales, con el mismo
periodo de test 2019-2026 y comparativa con el favorito de mercado. Hasta entonces, las cifras
actuales son válidas como resultados de un pipeline entrenado con cuotas de apertura en ese tramo,
pero no deben presentarse como si todo el histórico de entrenamiento tuviera cierres observados.
