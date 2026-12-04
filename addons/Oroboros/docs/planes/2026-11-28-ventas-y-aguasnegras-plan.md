# Ventas fiables y Aguasnegras en los dos sentidos: plan de trabajo

> Para agentes: se ejecuta tarea a tarea (superpowers:executing-plans). Los pasos son casillas (`- [ ]`).

**Objetivo:** separar en la API la venta de verdad de la reventa y la recolocación, sacar de ahí la demanda final con su confianza (sin depender de tus ventas) y usarla para Aguasnegras en los dos sentidos, con reparto del oro unidad a unidad y una curva de «invirtiendo X ganas Y».

**Arquitectura:**
- `oroboros_api` clasifica cada foto con la categoría nueva `resold`. Un día de foto más tarde corrige la clasificación de la foto anterior (`api_gone`) y calcula `demand()` por casa.
- `oroboros_plan` usa esa demanda en `stats()` y `proven_sales()` y reescribe `find_neutral()` sobre una lista de tramos de las dos direcciones.
- La página enseña la curva y una tabla por sentido.

**Tecnología:** Python 3, solo la biblioteca estándar, SQLite; Lua 5.1 sin cambios en el addon; pruebas en `tests/run_tests.py` con `check(cond, msg)`.

**Diseño:** `docs/planes/2026-11-28-ventas-y-aguasnegras.md` (léelo antes).

## Reglas generales

- Todo en castellano (comentarios, textos de la página, documentación).
- `python tests/run_tests.py` acaba en «TODO OK» antes de cada commit; ninguna prueba usa la red.
- La norma de farmeo no cambia: nada que gane menos que farmear ese rato (`farm_value`, `item_min`, `trip_min`).
- Las acciones protegidas, siempre con un clic: la ruta solo lleva `BUY`, `SELL` y `NOTE`.
- Valores del diseño:
  - reventa: precio nuevo en (p, 3·p];
  - días medidos: < 3 no cuenta, 3–6 baja, ≥ 7 con variación < 0,5 media, ≥ 10 con variación < 0,3 alta;
  - un día cuenta si la casa tiene ≥ 12 h medidas ese día;
  - rotación de la casa ≤ 1;
  - Aguasnegras: comisión 0,15 y depósito ×5 (`catalog.json` → `neutral_ah`);
  - curva en 10 g, 25 g, 50 g y 100 g, más el oro libre y «sin límite».

## Puntos a vigilar en la revisión

1. **Clasificación hecha con la regla anterior.** Las fotos de antes cuentan recolocaciones y reventas como ventas, y se ve en la rotación de casi 2 de las tres casas. La regla nueva empieza en su propia foto (`api_rule_v` = 2); lo anterior no cuenta para `demand()`. Prueba en la tarea 2.
2. **Fotos con hueco (> 90 min).** No se corrige la foto anterior ni se guarda `api_gone`. Prueba en la tarea 2.
3. **Casa con rotación increíble.** `demand()` devuelve `house_ok=False`, y el plan no usa nada de esa casa; para las ventas en casa vuelve a los escaneos. Prueba en la tarea 4.
4. **Aguasnegras sin foto reciente o sin `daily` propio.** El sentido casa → Aguasnegras no propone nada (sin precio de venta allí), y el otro sigue funcionando. Prueba en la tarea 5.
5. **Oro libre 0 o negativo.** La curva sale igual (para eso es) y el plan propone 0. Prueba en la tarea 5.

---

### Tarea 1: `classify` con reventa y lotes partidos

**Archivos:** modificar `tools/oroboros_api.py` (`classify`, nuevo `_classify`, constante `RESOLD_MAX = 3.0`); pruebas en `tests/run_tests.py` (bloque de recolocaciones, ~l. 2168, y la prueba exacta de ~l. 1573).

**Interfaces:**
- **Produce `_classify(prev, cur, gap=False) -> (out, gone_sold, fresh_left)`.**
  - `out` es como hoy, con la clave nueva `"resold"`.
  - `gone_sold` es una lista de `(objeto, variante, cantidad, precio)` dadas por vendidas.
  - `fresh_left` es `{(objeto, variante): [(precio, cantidad), …]}` con las nuevas que no emparejaron.
- `classify(prev, cur, gap=False) -> out` es el envoltorio de siempre.

- [ ] **Paso 1: pruebas que fallan.**
  - Cambiar la prueba de l. 2176 (más cara = venta) a: `_rl(_o, [_o[1], _au(3,100,5,1100,"LONG")])` da `sold == 0 and resold == 5`.
  - Nuevas:
    - a 3,5× (`_au(3,100,5,3500,…)`) sigue siendo `sold == 5`;
    - lote partido: prev `[_au(1,100,20,1000), _au(2,100,5,1500)]`, cur `[_o2, 4 × _au(3..6,100,5,1000)]` da `cancelled == 20`;
    - partido y más caro (4 × 5 a 1200) da `resold == 20`;
    - si encajan las dos, gana la recolocación: dos nuevas de 5, una a 950 y otra a 1200, para una desaparecida de 5 a 1000, dan `cancelled == 5 and resold == 0`.
  - En l. 1573, añadir `"resold": 0` a los diccionarios esperados.
  - **Control del total** (`_tot_ok(prev, cur)`): para las fotos de las pruebas, unidades antes + `new` − unidades ahora == `sold + resold + cancelled + expired + partial` por objeto.
- [ ] **Paso 2:** `python tests/run_tests.py` falla en esas pruebas.
- [ ] **Paso 3: implementar.**
  - Orden de emparejamiento para cada desaparecida barata (ya sería `sold`), de cara a barata como hoy:
    1. recolocación con una nueva de la misma cantidad;
    2. recolocación con un lote partido;
    3. reventa con la misma cantidad;
    4. reventa con un lote partido.
  - Lote partido: nuevas del mismo objeto y variante **al mismo precio por unidad** cuya suma de cantidades es exactamente `q`, tomadas de mayor a menor cantidad, sin buscar combinaciones.
  - Cada nueva empareja una sola vez.
- [ ] **Paso 4:** `python tests/run_tests.py` da «TODO OK».
- [ ] **Paso 5: commit.** «Oroboros API: reventa y lotes partidos al clasificar».

### Tarea 2: corrección con la foto siguiente, esquema y regla nueva

**Archivos:** modificar `tools/oroboros_api.py`:
- `SCHEMA`: tabla `api_gone (house, item_id, var, qty, price)`; columnas `resold` en `api_item_hour` y `api_band_week`;
- `_migrate`: añade las columnas que falten;
- `MOVES`: añade `"resold"` al final, y con él `HOUR_SQL`, `BAND_UPSERT`, `_band_row`, `band_stats` y el INSERT de `ingest` con las columnas por nombre;
- `ingest`, y la función nueva `band_delta`.

Pruebas en `tests/run_tests.py`, bloque de ingestión.

**Interfaces:**
- Consume `_classify` (tarea 1).
- **Produce `match_late(gone, fresh_left) -> {objeto: {"resold": u, "cancelled": u}}`**, con las mismas reglas de la tarea 1. Lo que empareja pasa de `sold` a esa categoría en la foto anterior.
- **Produce `band_delta(con, house, item, t, prev_t, deltas)`:** reparte `deltas` (`{mov: unidades}`) entre las franjas de `(prev_t, t)` como `contributions`, y suma **solo** los movimientos en `api_band_week`, sin horas, `n` ni días.
- `rule_since(con)` devuelve la primera foto con `api_rule_v` = 2.

- [ ] **Paso 1: pruebas que fallan.** Archivo temporal y tres fotos:
  1. A: lote de 5 a 1000 y otro de 5 a 1500.
  2. B (+1 h): desaparece el de 1000 y no entra nada, así que queda `sold = 5` en B.
  3. C (+2 h): aparece un lote de 5 a 1300.

  Comprobar:
  - tras C, la fila B de `api_item_hour` tiene `sold == 0 and resold == 5`;
  - la suma de `resold` en `api_band_week` es 5 y la de `sold` es 0;
  - `hours` en `api_band_week` es la misma que sin la corrección;
  - con C a más de 90 min de B, no se corrige nada y `api_gone` queda vacía;
  - en un archivo con `api_rule_t` y sin `api_rule_v`, tras meter una foto, `rule_since` es la hora de esa foto;
  - `_migrate` sobre un archivo sin las columnas `resold` las añade.
- [ ] **Paso 2:** falla.
- [ ] **Paso 3: implementar.**
  - En `ingest`, si no es la primera foto ni hay hueco:
    - leer `api_gone`, llamar a `match_late` con el `fresh_left` de `_classify`;
    - actualizar la fila del `t` anterior y llamar a `band_delta` con `{"sold": -u, "resold": u}` o `{"sold": -u, "cancelled": u}`;
    - después, sustituir `api_gone` por el `gone_sold` de esta foto.
  - Con hueco, solo vaciar `api_gone`.
  - En `ingest`, cambiar la lógica de `api_rule_t`: si `api_rule_v` no es "2", guardar `api_rule_t = t` (0 si el archivo no tiene fotos) y `api_rule_v = 2`.
- [ ] **Paso 4:** «TODO OK».
- [ ] **Paso 5: commit.** «Oroboros API: corrige la foto anterior cuando la venta resulta ser reventa».

### Tarea 3: `demand()` con confianza propia

**Archivos:** modificar `tools/oroboros_api.py`. `turnover` usa `sold + partial`, como ahora: la reventa ya no está dentro. Pruebas en `tests/run_tests.py`.

**Interfaces:**
- **Produce `demand(con, house, now=None, days=7) -> {"house_ok": bool, "turnover": float|None, "days": float, "items": {objeto: {"per_day": float, "days": int, "cv": float|None, "conf": "baja"|"media"|"alta"}}}`.**
  - Solo cuentan las fotos con la regla 2.
  - Un día cuenta si la casa tiene ≥ 12 h medidas ese día (hora local, `_day`).
  - El valor de cada día es `(sold + partial)` × 24 / horas medidas ese día; 0 si el objeto no se movió.
  - Lo que tiene menos de 3 días no sale.
  - `house_ok` es `turnover ≤ CALIB_MAX_TURNOVER`, o `True` si `turnover` es `None`.
- Constantes: `DEMAND_MIN_DAYS = 3`, `DEMAND_MED_DAYS = 7`, `DEMAND_MED_CV = 0.5`, `DEMAND_HIGH_DAYS = 10`, `DEMAND_HIGH_CV = 0.3`, `DEMAND_DAY_HOURS = 12`.

- [ ] **Paso 1: pruebas que fallan.** Archivo con 8 días de fotos cada hora, en el que se venden 10 al día de forma estable. Comprobar:
  - `conf == "media"` y `per_day ≈ 10`;
  - con 2 días, el objeto no sale;
  - con días de 2 y 30, `conf == "baja"`;
  - un día con solo 6 h de fotos no cuenta;
  - una casa con rotación > 1 da `house_ok is False`.
- [ ] **Paso 2:** falla.
- [ ] **Paso 3: implementar.** Una sola consulta agrupada por objeto y día sobre `api_item_hour` con `api_snaps`, como `move_rates`.
- [ ] **Paso 4:** «TODO OK».
- [ ] **Paso 5: commit.** «Oroboros API: demanda final por objeto con su confianza».

### Tarea 4: el plan usa la demanda de la API

**Archivos:** modificar `tools/oroboros_plan.py`:
- `Data.__init__`: `self.api_demand` en casa y `self.neutral["demand"]`, `["house_ok"]` y `["lows"]` (mínimos diarios de `daily` del mercado neutral, como `bargains`);
- `stats()`;
- `proven_sales()`.

Pruebas en `tests/run_tests.py`.

**Interfaces:**
- **Consume `demand()`** (tarea 3).
- **`stats()`:**
  - si `api_demand["house_ok"]` y el objeto tiene confianza media o alta: `vol = per_day`, `vol_src = "api"`, `vol_est = False`, `vol_conf = conf`;
  - si no, la lógica de hoy (escaneos, y la API calibrada si lo está);
  - `vol_conf` es `None` cuando no viene de la API.
- `proven_sales()` no cambia de firma.
- **Produce `neutral_stats(data, item_id) -> {"vol", "vol_conf", "low7", "sell"} | None`** para Aguasnegras:
  - `sell` es min(lo más barato de su lista × 0,99, low7 × `LOW_CEIL`);
  - `None` si `house_ok` es falso, si el objeto no tiene confianza media o si no hay ≥ 3 días de mínimos.

- [ ] **Paso 1: pruebas que fallan.** Con un `Data` falso (`_f5`) y `api_demand` puesto a mano, comprobar que:
  - un objeto con confianza media cuenta en `proven_sales` aunque `api_calibrated` sea falso;
  - con confianza baja, no cuenta;
  - con `house_ok` falso, se usan los escaneos;
  - la API manda sobre los escaneos (escaneos 3 al día, API 10, da `vol == 10`);
  - `neutral_stats` devuelve `None` sin mínimos.
- [ ] **Paso 2:** falla.
- [ ] **Paso 3: implementar.** En `stats()`, la rama nueva va antes de la de `api_rates`.
- [ ] **Paso 4:** «TODO OK».
- [ ] **Paso 5: commit.** «Oroboros plan: ventas al día de la API con confianza propia».

### Tarea 5: Aguasnegras en los dos sentidos, reparto y curva

**Archivos:**
- modificar `tools/oroboros_plan.py`: `find_neutral` se reescribe y entran `neutral_tranches`, `allocate` y la constante `NEUTRAL_CURVE = (100000, 250000, 500000, 1000000)`;
- `tools/catalog.json`: `neutral_ah {_nota, cut 0.15, deposit_mult 5}`;
- pruebas en `tests/run_tests.py`: el bloque de Aguasnegras de ~l. 1997–2074 se adapta y crece.

**Interfaces:**
- **Consume `neutral_stats`, `stats`, `proven_sales`, `lost_posts`, `resale_price` y `farm_value`.**
- **`neutral_tranches(data, horizon_h) -> list[dict]`.** Cada tramo es un escalón de la lista de origen: `{item, dir: "an_casa"|"casa_an", price, qty, gain_u}`, con estas reglas:
  - solo entran los tramos con `gain_u ≥ price × FLIP_MIN_MARGIN`;
  - tope por objeto: demanda en destino × días × `SELL_SHARE`, con 1 día en `casa_an`;
  - en `an_casa`, `gain_u` = venta en casa × 0,95 − depósito × `lost_posts` − precio;
  - en `casa_an`, `gain_u` = venta allí × (1 − cut) − depósito × deposit_mult × min(1, `lost_posts`) − precio.
- **`allocate(tranches, budget, item_min) -> {"by_item": {(item, dir): {"units", "invest", "profit"}}, "invest", "gross"}`:**
  - ordena por `gain_u / price` y toma unidades enteras hasta `budget` (`None` = sin límite);
  - quita los objetos con ganancia < `item_min` y repite hasta que no cambie.
- **`find_neutral(...)`:**
  - devuelve las claves de hoy (`items`, `invest`, `profit`, `gross`, `worth`, `route`, `trip_*`, `farm_*`, `budget`) más `curve`, una lista de `{"budget", "invest", "gross", "n"}`;
  - cada objeto de `items` lleva también `dir`, `src_price`, `dst_price`, `gap`, `vol_dest` y `vol_conf`;
  - orden de `items`: primero los que entran, por ganancia; después los que no, por `gap`.

- [ ] **Paso 1: pruebas que fallan.**
  - Adaptar `_n7`/`_n8`: el objeto en casa con `api_demand` de confianza media y `neutral` con `demand`, `house_ok` y `lows`.
  - **Comprobar:**
    1. `casa_an`: comprar en casa a 400 y vender allí a 1000 da `gain_u ≈ 1000 × 0,99 × 0,85 − depósito×5 − 400`.
    2. Reparto: con oro para 10 unidades, la mezcla de A (margen alto, pocas) y B gana más que llenar primero con B entero.
    3. `curve` crece con el presupuesto y deja de crecer cuando se acaban los tramos.
    4. Un objeto por debajo de `item_min` sale y su oro pasa a otro.
    5. Los vuelos se restan una sola vez con los dos sentidos.
    6. Sin `lows` de Aguasnegras, el sentido `casa_an` sale vacío y `an_casa` sigue.
    7. Con oro libre 0, `items` sin incluidos y `curve` con cifras.
    8. La ruta lleva `BUY` (casa), `NOTE`, `SELL` y `BUY` (Aguasnegras), y `ns.Queue.Parse` no da errores.
  - Las pruebas de l. 2048–2059 que comprobaban «se reduce para que quepa» se cambian por la 2.
- [ ] **Paso 2:** falla.
- [ ] **Paso 3: implementar.** Los textos de `why` y `skip`, en el tono de los de hoy.
- [ ] **Paso 4:** «TODO OK».
- [ ] **Paso 5: commit.** «Oroboros plan: Aguasnegras en los dos sentidos con curva de inversión».

### Tarea 6: página, documentación y prueba con datos reales

**Archivos:**
- `tools/planner_ui.html`: la sección Aguasnegras pasa a la curva y dos tablas;
- `README.md`, `docs/arquitectura.md`, `docs/hoja-de-ruta.md` (fila «9» en Estado y su apartado) y `docs/api-subasta-blizzard.md` (categorías).

- [ ] **Paso 1:**
  - **Página:**
    - la curva («Invirtiendo X → ganas Y (N objetos)», con la fila del oro libre tras los vuelos);
    - una tabla por sentido, con estas columnas: objeto, precio en origen, precio en destino, diferencia, vendidas al día en destino (con `confPill`), unidades, inversión, ganancia y qué hace.
  - Comprobar la sintaxis con `node -e "new Function(...)"` sobre el `<script>`, como en otras veces.
- [ ] **Paso 2: datos reales.**
  - `python tools/oroboros_watch.py --find "F:/World of Warcraft/_forever_" --once`;
  - mirar `work/plan.json` → `neutral`;
  - **Se espera** que, mientras no haya 3 días con la regla 2, no haya demanda de la API: Aguasnegras solo con escaneos en `an_casa` y vacío en `casa_an`. Decirlo así en la página («las ventas de la API empiezan a contar el …»).
- [ ] **Paso 3:** documentación; `python tests/run_tests.py` da «TODO OK».
- [ ] **Paso 4: commit.** «Oroboros: Aguasnegras en la página y documentación de las ventas».
