# Fuente de SP1_2627.csv y SP2_2627.csv

- **Origen original**: Highlightly Football API (plan PRO del fundador),
  descargado el 08/09/2026 (jornadas 1-4: 41 partidos de Primera y 44 de
  Segunda).
- **Actualización 04/12/2026**: se sustituyen los dos CSV parciales por las
  descargas completas de la misma temporada desde football-data.co.uk
  (`https://www.football-data.co.uk/mmz4281/2627/SP1.csv` y `SP2.csv`), la
  fuente ya declarada para `DATOS/historico_raw`. Contienen todos los partidos
  disputados hasta el 03/12/2026 (141 de Primera y 173 de Segunda) con
  marcador, tiros y cuotas de apertura/cierre (Avg y casas).
- **Motivo**: el motor necesita la forma y el Elo de la temporada en curso
  para la jornada 27 (05-07/12/2026). Sin esta actualización solo había datos
  hasta el 07/09/2026.
- **Cuotas**: se mantienen las columnas de football-data (`AvgH/AvgD/AvgA`,
  `B365H/...`, `AvgCH/...`). El pipeline `load_raw_history` selecciona una
  tripleta completa por partido; no se imputan cuotas ausentes.
- **Columnas xG**: se descartan `HxG`/`AxG`, que football-data solo publica
  para la temporada en curso. El repositorio no dispone de xG histórico
  consistente y el motor lo excluye por diseño (ver
  `VERIFICAR_FEATURES_FUTURAS.py`); mantener dos columnas aisladas rompería
  esa invariante y no aportaría features utilizables.
- **Nombres**: convención football-data (`Athletic Club` -> `Ath Bilbao`,
  `Racing Santander` -> `Santander`, `Rayo Vallecano` -> `Vallecano`,
  `Real Sociedad` -> `Sociedad`, `Atlético Madrid` -> `Ath Madrid`, etc.).
- **Validación**: `SANEAR_DATOS` acepta las filas y `load_raw_history` carga
  las temporadas 2010-11 a 2026-27 sin NaN en la tripleta de cuotas.
- **Trazabilidad**: el manifiesto `DATOS/PROCEDENCIA_DATOS.json` conserva la
  fuente `football-data.co.uk` (licencia no verificada, uso interno) y sus
  hashes se regeneran con `python scripts/datos/VERIFICAR_PROCEDENCIA.py
  --actualizar`.
