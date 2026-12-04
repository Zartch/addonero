# Aguasnegras en Mercado y en Recetas: diseño corto y plan

> **Para quien lo ejecute:** se hace tarea a tarea, con pruebas en `tests/run_tests.py` (debe acabar en «TODO OK»).

## Diseño (aprobado por el usuario el 4/12)

**Para qué:** ver la subasta de Aguasnegras al lado de la tuya sin cambiar de pestaña, y saber qué daría una receta comprando y vendiendo allí.

- **Ficha de un objeto en Mercado** (al pulsar un objeto de la lista):
  - Gráfica de precio con una segunda línea para Aguasnegras: valor de mercado diario de `daily` en su mercado. Mismo eje de fechas, otro color, con leyenda.
  - «Ventas/día en Aguasnegras» al lado de las tuyas, con la `demand()` de la casa neutral y su confianza. Si aún no hay demanda medida, se pone «sin medir» y por qué.
  - Franjas horarias: las de tu casa y las de Aguasnegras (`oroboros_hours.analyze` con el mercado neutral), en una tabla de dos filas.
- **Recetas:** dos columnas nuevas, «Coste AN» y «Gana AN», por fabricación como las demás.
  - **Coste AN:** los materiales comprados en Aguasnegras, recorriendo su lista de precios (precio medio de las unidades que hacen falta, sin comisión al comprar). Lo que va al vendedor cuesta lo mismo. Lo intermedio se fabrica o se compra allí, lo que salga más barato. Si falta algún material allí, no hay coste y se dice cuál falta.
  - **Gana AN:** se vende en Aguasnegras justo por debajo de donde empieza el volumen (`depth_floor`, como en `neutral_stats`), menos el 15 % de comisión, menos el coste AN y menos el depósito (5 veces el tuyo, con `lost_posts` según las ventas de allí, o una publicación si no se saben).
  - **Solo para comparar:** la ruta no cambia y el viaje (7:20 y 11s 34c) no se descuenta. El detalle de la receta lo explica.

**Decisión mía:** «Gana AN» es todo en Aguasnegras (comprar allí y vender allí), para que las dos columnas cuadren entre sí. Las mezclas (comprar en casa y vender allí) quedan para cuando el plan elija.

**Fuera de esto:** que el plan meta las recetas de Aguasnegras en la ruta.

## Plan

**Archivos:** `tools/oroboros_plan.py` (datos), `tools/planner_ui.html` (página), `tests/run_tests.py`, `README.md`.

### Tarea 1: datos de Aguasnegras por objeto

- `Data.neutral` gana `"market"` (clave del mercado neutral), `"hist"` (`{objeto: [[día, mv, qty_max], …]}` de `daily`) y `"hours"` (`oroboros_hours.analyze(archive, clave_neutral)`).
- En `items` del plan, cada objeto lleva `"an"`: `{"hist", "hours", "vol", "vol_conf"}` o `None` sin casa neutral.
- Pruebas:
  - el objeto trae la historia y las franjas de Aguasnegras;
  - las ventas/día salen de la `demand` neutral con confianza media o alta; si no, `vol` es `None`.

### Tarea 2: receta en Aguasnegras

- `ladder_buy(lad, n) -> float | None`: precio medio de comprar `n` unidades de barato a caro; `None` si no hay bastantes.
- `neutral_recipe(data, o) -> dict | None`: `{"cost", "sell", "net", "deposit", "profit", "profit_total", "vol", "vol_conf", "missing"}` por fabricación, a partir de `o["tree"]`, `o["yield"]` y `o["crafts"]`. `None` sin casa neutral.
- Se guarda en cada oportunidad como `o["an"]`.
- Pruebas:
  - `ladder_buy([(10, 5), (20, 5)], 8) == (5*10 + 3*20) / 8` y `ladder_buy([(10, 5)], 6) is None`;
  - una receta con un material comprado en Aguasnegras y otro del vendedor da el coste esperado;
  - si falta un material allí, `cost` es `None` y `missing` lo nombra;
  - la ganancia descuenta el 15 % y el depósito ×5.

### Tarea 3: página

- `lineChart`: segunda serie por fecha (`it.an.hist`), con leyenda «tu casa» y «Aguasnegras».
- Estadísticas: «Ventas/día en Aguasnegras ≈ X (confianza)» o «sin medir».
- Tabla de franjas con dos filas (tu casa y Aguasnegras) en la ficha de Mercado.
- Recetas: columnas «Coste AN» y «Gana AN», y una línea en el detalle con la venta allí, las ventas/día y el aviso de que el viaje no está descontado.
- Prueba: la plantilla contiene las nuevas cabeceras y el plan generado con datos sintéticos lleva `an` en los objetos.

### Tarea 4 (añadida el 4/12): el panel del juego

El usuario miraba el panel del juego (Alt+clic), no la página.
- `Resumen.lua` lleva siempre Aguasnegras de tu reino (`<reino>-Neutral`).
- `PriceHistory.lua`: `PH.GetNeutral`; segunda serie en la gráfica de 14 días (`Chart.SetData(..., pts2)`, color `alt`); y una línea «Aguasnegras: hoy X · unas N vendidas al día · se vende más de A a B h».
- `vendidasDia` sale de `demand()` (3 días medidos, casa creíble), no de `sold_rates`, que extrapolaba aunque solo hubiera una hora.

## Lo que hay que vigilar

1. Sin casa neutral o sin fotos de la API, la página no se rompe: no sale la segunda línea ni las columnas tienen valor.
2. Recetas que dan varias unidades: el coste y la ganancia van por fabricación.
3. Material intermedio que no se puede comprar en Aguasnegras pero sí fabricar con lo de allí.
4. Días en los que Aguasnegras no tiene precio: la línea se corta, no cae a cero.
5. Mientras el panel no use la regla nueva, las ventas de Aguasnegras salen como «sin medir», no como 0.
