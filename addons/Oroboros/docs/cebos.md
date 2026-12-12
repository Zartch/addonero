# Muros y cebos: lo que está muy barato por debajo del precio de siempre

Diseño del 12/12/2026 (revisado el mismo día con la foto real de las tres casas). Estado: **implementado el 12/12/2026** (plan en `docs/planes/2026-12-12-cebos.md`), probado solo con la simulación del juego y con datos reales fuera del juego; nada visto aún en el cliente. Ver «Estado» al final.

## Para qué

En los objetos que se venden mucho, la mayoría de la gente pone el mismo precio y se forma un **muro**: muchas unidades a un precio, a veces más de mil. Por debajo aparecen lotes pequeños mucho más baratos que desaparecen enseguida. Ejemplo real (API, 12/12, Alianza): Tierra de Un'Goro, 1 unidad a 2s y justo encima 279 a 4,20s; una hora después ya no estaba.

El usuario los llama **cebos**: quien los ve copia ese precio (Auctionator y la cola de Oroboros rebajan la subasta más barata). Quiere:

1. **Que no le arrastren al vender**: el precio de venta sale del muro, no de lo más barato. Es donde está el dinero: 200 Tierras a 2s en vez de a 4,20s son más de 4 oros perdidos en una venta.
2. **Comprar barato lo que necesita de forma recurrente** (Tierra de Un'Goro, plantas que gasta): la lista blanca son sus compras habituales. No es para revender: el ahorro se calcula sin comisión. Aviso al entrar con el personaje banco y pestaña en el panel de escritorio para decidir si entra.
3. **Clasificar los objetos**: lista blanca (lo que le interesa, siempre a la vista), lista negra (plegada) y el resto con botones para ponerlos en una de las dos.

## Lo que dicen los datos (12/12, `work/archivo.sqlite`)

- Una regla de muro que solo mire la foto («primer escalón con el 10 % de lo publicado») da 18 a 48 cebos por casa y casi todos son falsos: el «muro» es género inflado y el «cebo» es el precio de verdad (Cajón saqueado: menas de artesano, «muro» 5,00s y precio habitual 0,04s; Esencia astral inferior, 79s frente a 5,85s). Por eso el muro se compara con el precio habitual.
- Con la regla de abajo quedan 3 o 4 cebos por casa y revenderlos todos dejaría 0,15 a 0,20 de oro. **Comprar para revender no compensa**; comprar lo que uno gasta sí tiene sentido, y por eso el aviso va por la lista blanca.
- Las mercancías se compran empezando por lo más barato, así que cualquier comprador se lleva el cebo. Que desaparezcan rápido no demuestra que alguien los cace.
- El histórico por horas (`api_item_hour`, 14 días) permite saber en qué parte de las horas un objeto tiene cebo: Piedra basta 46 %, Carne de lobo rojo 32 %, Tierra de Un'Goro 9 %.

## Lo que ya existe y se usa

- `oroboros_plan.depth_floor(lad, per_hour)`: precio donde empieza el volumen; lo de debajo son «sueltas». **Es la definición de muro**; no se crea otra.
- `oroboros_api.ladders(con, house)`: lista de precios de la última foto por objeto.
- `oroboros_api.bargains()` («Gangas» en Inicio): lo nuevo de la foto frente al precio habitual. Sigue igual; un cebo necesita además un muro encima.
- `oroboros_plan.ladder_flip()`: reventa por escalones. Sigue igual.
- `Queue.lua`: `planSell` publica hoy a `más barato ajeno − undercut` (ahí muerde el cebo); `planBuy` compra una mercancía hasta un precio máximo, un clic por compra.
- `Scanner.ReadReplicateRow`: el escaneo completo ya guarda `acc.byItem[itemID] = {{precio, unidades}, …}`.
- `Resumen.lua` (`OroborosResumen`): por objeto lleva `avg7` (media de 7 días, no mediana) y las vendidas al día con su confianza.

## Objetivos

- La misma regla en Python (API) y en Lua (escaneo propio y búsqueda de la cola).
- Precio de venta de la cola sacado del muro cuando lo más barato es un cebo.
- En el juego: ventana **Cebos**, aviso al entrar con el personaje banco por los objetos de la lista blanca, y puesta al día con cada escaneo completo.
- En el panel de escritorio: pestaña **Cebos** que se recalcula con cada descarga de la API.
- Listas blanca y negra, guardadas en el juego y respetadas por el panel.
- Comprar un cebo desde la ventana: un botón lo mete en la cola como compra y se pulsa Siguiente como siempre.
- Decir cada cuánto tiene cebo cada objeto (horas con cebo en 7 días).

## Fuera de alcance

- Saber quién pone o compra los cebos: la API no da vendedores ni compradores.
- Ver los cebos que duran minutos: la API da una foto por hora y el escaneo es una foto del momento. La ventana dice la hora de la foto.
- Equipo con variantes y lo que no se apila: solo mercancías apilables.
- Clasificar desde el panel de escritorio: el addon no lo leería hasta un `/reload`.
- Proponer cebos como reventa en el plan: no pasan la norma de farmeo.

## Lo que sería un fracaso

- **Automatizar la compra.** Cada compra es un clic. Nada de comprar solo al detectar.
- Llamar muro a un precio inflado que no se vende (lo que pasaba con la primera regla).
- Un aviso al entrar por cosas que no están en la lista blanca: ruido.
- Que la regla dé resultados distintos en el juego y en el panel con los mismos datos.

## Enfoques considerados

| Enfoque | Qué es | Por qué sí o no |
|---|---|---|
| **A. Juego + panel (elegido)** | El vigilante calcula con la API y lo escribe en `Resumen.lua` y en la pestaña del panel; el juego lo pone al día con su escaneo; las listas viven en el juego y el panel las lee al exportar. | Se compra y se clasifica donde ocurre; el panel sirve para decidir si entrar. Elegido por el usuario. |
| B. Listas en el panel | Clasificar en el panel y que el juego solo avise. | El juego no ve los cambios hasta un `/reload`; dos sitios para clasificar. |
| C. Solo aviso desde la API | Sin escaneo en el juego. | Una hora de retraso o más. |
| Sin la parte de comprar | Solo proteger la venta y enseñar la lista. | Propuesto en la revisión porque revender no compensa; el usuario la mantiene para sus compras recurrentes. |

## La regla (la misma en Python y en Lua)

Entrada: lista de precios del objeto `[(precio por unidad, unidades)]` de barato a caro, sin las de solo puja y sin las subastas propias; `avg7` del objeto (el de `Resumen.lua`: media de 7 días de `daily.mv`) y sus vendidas por hora si se conocen.

1. **Muro** = `depth_floor(lista, vendidas por hora)`: el primer precio en el que lo acumulado llega al 1 % de lo publicado o a una hora de ventas.
2. **Precio habitual**: el muro tiene que estar entre `avg7 × 0,80` y `avg7 × 1,25`. Si no, o si no hay `avg7`, no hay muro fiable y no se marca nada (ni se toca el precio de venta).
3. **Cebos**: todas las unidades a ≤ `muro × 0,75`. Por construcción son pocas (menos del 1 % de lo publicado o de una hora de ventas). Lo que queda entre ese precio y el muro no cuenta.
4. **Mínimo de mercado**: solo objetos con al menos 100 unidades publicadas; con menos no hay muro que valga. Y el muro tiene que valer al menos 10 cobres: por debajo, un cobre de diferencia ya es «un 25 %» y no es un cebo.

Salida por objeto: `muro`, `ceboMin`, `ceboMax`, `unidadesCebo`, `ahorro` = Σ (muro − precio) × unidades (lo que te ahorras frente a comprar al muro; sin comisión, porque no es para revender) y `frecuencia` = parte de las horas de los últimos 7 días con cebo en `api_item_hour`: `min ≤ 0,75 × mv`, y además esa hora había al menos 100 unidades publicadas y `mv` estaba entre `avg7 × 0,80` y `avg7 × 1,25` y valía al menos 10 cobres. Solo objetos apilables (solo la calcula Python; el juego la lee de `Resumen.lua`).

Las cifras (0,80–1,25; 0,75; 100) salen de la prueba del 12/12. Repasadas con la foto del 12/12 a las 19:37 y aprobadas por el usuario, con dos añadidos: el muro mínimo de 10 cobres (salían objetos de 1 y 2 cobres) y los filtros de la frecuencia (sin ellos, unos 890 objetos por casa pasaban del 5 %, casi todos equipo que no se apila).

Casos que fijan las pruebas:
- Tierra de Un'Goro (1 a 2s; 279 a 4,20s; 36 a 4,24s; …; `avg7` 4s) → muro 4,20s, cebo 1 a 2s, ahorro 2,20s.
- Lo mismo con `avg7` 0,40s (muro inflado) → nada.
- Sin `avg7` → nada.
- Escalera suave (precios que suben un 1 % cada vez) → muro y ningún cebo.
- Menos de 100 unidades publicadas → nada.

## En el juego

- **Datos**: `oroboros_summary.py` añade `OroborosResumen.cebos[casa] = { t, items }` para las casas del reino (la suya y Aguasnegras): por objeto con cebo, `muro, ceboMin, ceboMax, unidadesCebo, ahorro`. Y por objeto, aparte, su `frecuencia` cuando llega al 5 % (`FREQ_MIN`; por debajo sale 0 y la página pone «—»), para que la ventana la enseñe también tras un escaneo.
- **Escaneo completo**: al terminar calcula la regla con `acc.byItem` y guarda `OroborosDB.cebos.escaneo[casa] = { t, items }` (solo objetos con cebo). Sin `Resumen.lua` (sin `markets[casa]`) no hay precio habitual: el escaneo no guarda nada, para que un dato vacío con hora nueva no tape la foto de la API. Para cada casa se usa lo más reciente, escaneo o foto de la API, y se dice cuál y de qué hora.
- **Personaje banco**: casilla «Este es mi banco» en la ventana, guardada por personaje.
- **Aviso al entrar** (`PLAYER_LOGIN`, con un pequeño retraso, solo con el banco): si hay cebos de objetos de la **lista blanca** y el dato tiene menos de 90 minutos, una línea en el chat (`Oroboros: Tierra de Un'Goro a 2s 00c (muro 4s 20c), foto de las 14:00. /oro cebos`) y la ventana abierta. Si no, nada. Sin sonidos.
- **Ventana Cebos** (`CebosPanel.lua`, `/oro cebos`, estilo de `Style.lua`): hora y fuente del dato (con un dato de más de 90 minutos lleva el día y «(dato antiguo)», y las filas no enseñan **Comprar**; sin datos dice que hace falta el resumen del panel de escritorio); tres bloques: lista blanca (arriba, abierta; salen todos sus objetos, tengan cebo ahora o no, con su muro y su frecuencia), sin clasificar (los que tienen cebo ahora) y lista negra (plegada). Fila: icono, nombre, muro, cebo (precio × unidades), ahorro, «con cebo el N % de las horas»; botones **Blanca** / **Negra** (o **Quitar**) y **Comprar** si hay cebo. Orden por ahorro.
- **Comprar**: solo añade a la cola una línea `BUY <objeto> <unidadesCebo> <ceboMax>` (precio máximo = `ceboMax`); la compra sigue siendo un clic en **Siguiente**. Si ya hay una compra pendiente de ese objeto en la cola, no añade otra.
- **Listas**: `OroborosDB.cebos = { blanca = {[itemID]=true}, negra = {…}, banco = {[personaje]=true}, escaneo = {…} }`. Por objeto, para todas las casas.
- **Precio de venta** (`Queue.planSell`): aplicar la regla a las filas de la búsqueda (sin las propias). Solo con mercancías (commodities). Si lo más barato es cebo, publicar a `muro − undercut` y decirlo en la línea de estado: «Hay 1 a 2s por debajo del muro de 4,20s; publico bajo el muro. Publicar …». Si el precio sale por debajo del mínimo de la ruta, no publica y lo dice con el muro. Si no hay muro fiable o no hay cebo, como antes.

## En el panel de escritorio

- **Exportación**: `oroboros_export.py` lleva `OroborosDB.cebos` (listas) al SQLite del plan.
- **Cálculo**: `oroboros_cebos.snapshot()` aplica la regla a la última foto de cada casa con `ladders()` y el precio habitual y las ventas por hora que usa el resumen. Se calcula al pedir la pestaña, no se guarda.
- **Pestaña Cebos** (`planner_ui.html`, ruta `/api/cebos`, función `cebos` de `oroboros_panel.py`): por casa, hora de la foto y hace cuánto; los mismos tres bloques y columnas, sin botones (el panel solo lee: se clasifica en el juego). Aviso de que es una foto de hasta una hora.
- **Diferencia conocida con el juego**: un objeto de la lista blanca sin cebo sale en el juego con el precio mínimo del último escaneo como «muro»; en el panel solo sale si tiene muro en la foto de esa casa.

## Pruebas

- Python: la regla con los casos de arriba; la frecuencia con horas sintéticas; `Resumen.lua` con `cebos`; `/api/cebos` con fotos sintéticas (sin red).
- Lua (`mock_wow.lua`): los mismos casos con el mismo resultado; listas (añadir, quitar, cambiar); aviso solo con el banco, solo por lista blanca y solo con dato reciente; `planSell` publica bajo el muro con un cebo delante y no cambia sin `avg7`; **Comprar** añade una compra a la cola y no compra nada.

## Estado

Implementado el 12/12/2026. Piezas: `oroboros_cebos.py` (regla, frecuencia y foto por casa), `Cebos.lua` (regla, listas, aviso y compra), `CebosPanel.lua` (ventana), el cambio de `planSell` en `Queue.lua`, `OroborosResumen.cebos` en `oroboros_summary.py`, la tabla `cebos_listas` en `oroboros_export.py` y la pestaña Cebos del panel. Las pruebas de `tests/run_tests.py` cubren la regla en los dos lenguajes, las listas, el aviso, la compra, `planSell`, el resumen y la función del panel; esta se ha probado también con el archivo real.

Por validar en el juego: ver `CLAUDE.md`.

## Queda apuntado

- **Comprar** reinicia el paso en curso de la cola (`Queue.Import`).
- El orden de casas del panel es por número de casa.
- Con ventas por hora altas el muro sube y «cebo» pueden ser muchas unidades; depende de que las vendidas de la API sean fiables.

## Decisiones del constructor

- `depth_floor` y `FLOOR_SHARE` se movieron de `oroboros_plan.py` a `oroboros_cebos.py`; el plan los importa de ahí. Así el resumen no importa el plan y sigue habiendo una sola definición de muro.
- Las constantes `NEAR_LOW`, `NEAR_HIGH`, `BAIT_GAP`, `MIN_UNITS` y `MIN_WALL` están en `oroboros_cebos.py` y repetidas en `Cebos.lua`, con los mismos valores; `FREQ_DAYS` y `FREQ_MIN` solo existen en Python (la frecuencia solo la calcula Python); `ALERT_MAX_AGE` (5400 s) solo en Lua (`ns.Cebos.ALERT_MAX_AGE`, que usa también la ventana).
- La ventana usa el estilo de `Style.lua` (700 px de ancho, filas de 36, 11 filas visibles, rueda del ratón); la pestaña, las tablas de las demás.
