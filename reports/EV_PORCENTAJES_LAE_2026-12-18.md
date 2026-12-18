# EV con porcentajes LAE al corte — 2026-12-18

## Objetivo

Cerrar el **Plan B del punto D3 del GOAL_MAESTRO** («porcentajes LAE = dinero
real del público por casilla → validación modelo-vs-público en vivo»): medir si
el motor añade señal sobre el **dinero real apostado** a cada casilla de La
Quiniela, si detecta valor que el dinero no ve, y estimar el EV aproximado de
las estrategias de casilla. Es la re-edición honesta del experimento de
divergencia modelo-mercado (2026-08-02/03, id. de los registros 2026-08-02/03)
sustituyendo cuotas de bookmaker por dinero público real, que hasta ahora no
existía como dataset auditado.

No se alteran CSV, pesos, bandas ni umbrales: la configuración de producción
`motor_quinielistico_v4` queda congelada y el experimento es solo evaluación.

## Datos (captura y procedencia)

- **Fuente de mercado:** XML oficial de porcentajes LAE vía `quinielista.es`
  (`xml2/porcentajes_lae.asp`), descargado el 2026-12-17 con
  `scripts/datos/DESCARGAR_QUINIELISTA_XML.py` + driver
  `DESCARGA_MASIVA_QUINIELISTA_XML.py`: **295 XML con manifiesto SHA-256**
  (temporadas 2023-24, 2024-25, 2025-26 y 2026-27). Cada jornada activa aporta
  el reparto del dinero público por casilla: `porc_1/porc_X/porc_2` en los
  partidos 1-14 y buckets `porc_15L/porc_15V` (0/1/2/M) en el Pleno al 15.
  Las sumas de porcentajes son exactamente 100 en **todas** las casillas
  (3.570 partidos 1X2 + 253 plenos con datos).
- **Dataset derivado:** `DATOS/porcentajes_lae/porcentajes_lae_{temporada}.json`
  (local y regenerable con `scripts/datos/PREPARAR_PORCENTAJES_LAE.py`; fuente
  documentada en `DATOS/PROCEDENCIA_DATOS.json`. No se versiona por peso: los
  295 XML crudos con su SHA-256 y hora de captura quedan en
  `salida/quinielista_raw/`, con manifiesto por jornada).
- **Resultados independientes:** combinación ganadora LAE de
  `DATOS/jornadas_lae/` (históricas 2023-24..2025-26) y walk-forward oficial
  (viva 2026-27, resultados del dataset hasta 2026-12-02).
- **Lección de captura:** para la temporada viva quinielista sirve
  composiciones futuras pre-publicadas con porcentajes ya acumulados. El
  protocolo defensivo (ver abajo) excluye cualquier celda cuyo resultado no se
  pueda contrastar con una fuente independiente.

## Diseño

- **Script:** `scripts/backtests/EV_PORCENTAJES_LAE.py` (solo lectura; escribe
  en `salida/ev_porcentajes_lae/`). Tests: `tests/test_ev_porcentajes_lae.py`
  (14 casos). Suite completa: **479 tests en verde**.
- **Join motor↔XML:** por equipo canónico (tabla LAE de
  `IMPORTAR_BOLETOS_QUINIELA15` + alias locales), alineación k-ésima ocurrencia
  por temporada (ida/vuelta), ventana de fechas |fecha CSV − fecha LAE| ≤ 6
  días y verificación de signo contra la combinación ganadora LAE en históricas.
- **Protocolo defensivo** (anti-datos-residuales): solo se evalúa una celda si
  su resultado está contrastado; las jornadas activas futuras de la temporada
  viva (J15-J34 pre-publicadas) quedan fuera automáticamente al no existir
  resultado.
- **Verificación de la unión (auditoría triple):**
  - Signo inconsistente contra combinación LAE: **1 de 1.664** celdas
    históricas comparadas (0,06 %) → excluida. Fuera de ventana de fechas:
    25 celdas excluidas.
  - Cruce contra boletos reales de quiniela15.com (tercera fuente): **87/87
    signos coincidentes** (2025-26, J1-J8 y J10).
  - Alineación ida/vuelta estable: 548+550+565 celdas históricas + 182 vivas.
- **Muestra final:** **1.845 celdas 1X2 con probabilidades del motor** (el
  motor cubre Primera/Segunda; los nórdicos, Liga F, Copa y Europa entran solo
  en la calibración del público) y **133 Plenos al 15 unibles**.

## Ratio de retorno empírico (C) para el EV aproximado

La cuota por casilla se aproxima como `cuota_s = C / q_s` (q = porcentaje/100).
C se mide en **premios LAE reales** (premio × acertantes de las categorías
pleno15/14/13/12/11/10 sobre recaudación, por jornada): mediana **C = 0,4487**
sobre 220 jornadas (por temporada: 0,4547 / 0,4466 / 0,4502). 169 jornadas del
import histórico registran la recaudación en céntimos (×100); la corrección,
documentada y trazada, es determinista (ratio < 0,05 → ×100) y está testada.
⚠️ Es una **aproximación**: los premios reales se reparten por categorías, no
por casilla; el ROI aproximado solo sirve para comparar estrategias entre sí.

## Resultado principal: ¿bate el motor al dinero público? (n = 1.845)

| Contraste pareado | Acierto | Gap | McNemar p | IC95 bootstrap |
|---|---:|---:|---:|---|
| **Motor** | **51,38 %** | **+1,84 pp vs dinero público** | **0,0137** | [+0,43; +3,31] pp |
| Dinero público (favorito de casilla) | 49,54 % | **−1,68 pp vs cuotas B365** | **0,0239** | [−3,09; −0,27] pp |
| Motor vs cuotas B365 | 51,38 % vs 51,22 % | +0,16 pp | 0,749 | — |

| Temporada | Motor | Público | Gap | p |
|---|---:|---:|---:|---:|
| 2023-2024 | 49,09 % | 48,91 % | +0,18 pp | 1,000 |
| 2024-2025 | 51,09 % | 49,09 % | +2,00 pp | 0,161 |
| 2025-2026 | 53,27 % | 48,85 % | **+4,42 pp** | **0,0002** |
| 2026-2027 (en vivo, n=182) | 53,30 % | 54,95 % | −1,65 pp | 0,549 |

- **El motor bate al dinero público con significancia del 5 %** (discordantes
  107 vs 73; p = 0,0137). El dinero público es un **mercado débil**: pierde
  ~1,7 pp frente a las cuotas B365 (significativo en 2025-26, p = 0,0066).
- **El motor NO bate a las cuotas** (+0,16 pp, p = 0,749): consistente con la
  ablación del régimen de cuotas (id=16) y con la auditoría: el edge observable
  es frente al público, no frente al bookmaker.
- Probabilístico: Brier motor 0,5889 vs público 0,6131; LogLoss 0,9863 vs
  1,0231 → las probabilidades del motor son mejor aproximación a la realidad
  que el dinero crudo.

## ¿Detecta el motor valor que el dinero no ve? Curva de valor y control

Curva por divergencia Δ = p_motor(s) − q_s sobre todas las casillas unidas
(5.535 = 1.845 × 3), con multiplicador h/q = acierto real / probabilidad
implícita del dinero (media por celda):

| Bin de divergencia | n | q media | acierto real | h/q motor | h/q control (cuotas B365) |
|---|---:|---:|---:|---:|---:|
| ≤ −0,20 | 218 | 0,719 | 0,482 | 0,655 | 0,657 |
| −0,20..−0,10 | 699 | 0,659 | 0,515 | 0,754 | 0,760 |
| −0,10..−0,05 | 484 | 0,502 | 0,442 | 0,851 | 0,855 |
| −0,05..+0,05 | 2.211 | 0,299 | 0,307 | 1,056 | 1,066 |
| +0,05..+0,10 | 1.288 | 0,172 | 0,230 | 1,395 | 1,382 |
| +0,10..+0,20 | 618 | 0,160 | 0,299 | 1,982 | 1,864 |
| ≥ +0,20 | 17 | 0,207 | 0,412 | 2,092 | 2,767 (n=16) |

- La curva del motor es **monotona y estable en las 4 temporadas**.
- **Hallazgo clave (control): la curva de las cuotas B365 contra el dinero
  público es prácticamente idéntica.** El patrón no es señal exclusiva del
  motor: es el **sesgo estructural favorito-frenado del dinero parimutuel** —
  el público sobreapuesta favoritos (h/q ≈ 0,65 en casillas muy apostadas) y
  infraapuesta lo demás (h/q ≈ 2 en lo que desprecia). Cualquier fuente de
  probabilidad razonable (cuotas o motor) lo ve igual.
- El motor no aporta valor *adicional* sobre las cuotas en esta dimensión;
  lo que sí confirma es que **los porcentajes LAE crudos no deben usarse como
  probabilidades** en el optimizador parimutuel (D5): hay que de-biassearlos.

## EV aproximado por estrategia (cuota = C/q, C = 0,4487)

| Estrategia | n apuestas | acierto | h/q | ROI aproximado | EV teórico (probs. del motor) |
|---|---:|---:|---:|---:|---:|
| Favorito del dinero público | 1.845 | 49,5 % | 0,866 | **−61,1 %** | −53,1 % |
| Pick del motor | 1.845 | 51,4 % | 0,972 | **−56,4 %** | −48,3 % |
| Casillas valor Δ ≥ 0,10 | 635 | 30,2 % | 1,985 | **−10,9 %** | +10,5 % |
| Control: cuotas Δ ≥ 0,10 | 726 | 27,7 % | 1,884 | −15,5 % | — |
| Casillas valor Δ ≥ 0,20 | 17 | 41,2 % | 2,092 | −6,1 % | +26,9 % |

- **EV real negativo en todas las estrategias de casilla** con la aproximación
  honesta: el takeout (~45-55 %) se come la ventaja estructural. Apostar casilla
  a casilla contra el dinero público no es rentable con la señal actual.
- El EV teórico calculado con las probabilidades del motor (+10,5 %) sobreestima
  el realizado (−10,9 %): **sobrepromete ~20 pp** — la sobreconfianza del motor
  en su divergencia ya documentada en el experimento de divergencia de 2026-08.
- Sensibilidad del ROI a C (lineal): con C = 0,55 el mejor bin (Δ ≥ 0,10) sigue
  siendo negativo (−8,9 %… +9,0 % solo en el bin ≥ +0,20 con n=17, ruido).

## Pleno al 15

| Métrica | n | Valor |
|---|---:|---|
| Top-bucket del motor | 133 | **16,54 %** |
| Top-bucket del dinero público | 133 | 13,53 % |
| Gap pareado | — | +3,01 pp (McNemar p = 0,557, ns) |
| Brier público 16 buckets (boleto completo, 222 plenos) | 222 | 0,925-0,958 por temporada |

- Dirección favorable al modelo de Pleno del motor (+3 pp sobre el dinero
  público en su mejor bucket) pero **sin significancia** con n=133. Base
  aleatoria del bucket más probable del público ≈ 12-16 %: el margen hay que
  seguirlo con más jornadas en vivo; no hay base para tocar `pleno_model.py`.

## Temporada viva 2026-27 (validación en vivo, n = 182)

- Motor 53,30 % vs dinero público 54,95 % (−1,65 pp, p = 0,549; Brier 0,558 vs
  0,564): sin diferencia detectable; muestra pequeña.
- Los porcentajes de las jornadas cerradas de 26-27 capturados hoy son el
  estado **final al corte** (los días previos al cierre no quedan registrados
  en ninguna fuente pública accesible; limitación documentada).
- La infraestructura de captura queda lista para repetirse mensualmente:
  `DESCARGA_MASIVA_QUINIELISTA_XML.py` (reanudable, no sobrescribe evidencia)
  + `PREPARAR_PORCENTAJES_LAE.py` + `EV_PORCENTAJES_LAE.py`.

## Decisión (regla de freeze prospectivo)

**COMPLETADO; SIN CAMBIO OPERATIVO.** D3 queda **desbloqueado en su vertiente
de validación en vivo** (el dinero público al corte ya es un mercado medible y
auditado para el boleto completo; el gate «bate al mercado» del motor sigue
anclado a las cuotas B365, que son el mercado fuerte y contra el que el motor
es indistinguible). Acciones derivadas:

1. **No usar porcentajes LAE crudos como probabilidades** en el modelo de
   público del `OPTIMIZADOR_COLUMNAS` (D5): cuantificado el sesgo
   favorito-frenado (h/q 0,65→2,09); si se integra, de-bias con las
   probabilidades del motor o un modelo de sesgo explícito.
2. **No hay camino a ROI positivo por selección de casillas** con la señal
   actual: el takeout del juego domina. El edge real del motor sigue siendo
   batir al favorito del público y a los métodos ingenuos, no al bookmaker.
3. Repetir la captura al cierre de cada jornada de 26-27 para acumular la
   muestra en vivo del Pleno (la pieza donde el motor apunta mejor que el
   dinero público) y re-evaluar con n ≥ 400.
