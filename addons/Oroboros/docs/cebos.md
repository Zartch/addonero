# Muros y cebos: lo que está muy barato por debajo del precio de siempre

Diseño del 12/12/2026 (revisado el mismo día con la foto real de las tres casas). Estado: **diseño, sin implementar**.

## Para qué

En los objetos que se venden mucho, la mayoría de la gente pone el mismo precio y se forma un **muro**: muchas unidades a un precio, a veces más de mil. Por debajo aparecen lotes pequeños mucho más baratos que desaparecen enseguida. Ejemplo real (API, 12/12, Alianza): Tierra de Un'Goro, 1 unidad a 2s y justo encima 279 a 4,20s; una hora después ya no estaba.

El usuario los llama **cebos**: quien los ve copia ese precio (Auctionator y la cola de Oroboros rebajan la subasta más barata). Quiere:

1. **Que no le arrastren al vender**: el precio de venta sale del muro, no de lo más barato. Es donde está el dinero: 200 Tierras a 2s en vez de a 4,20s son más de 4 oros perdidos en una venta.
2. **Comprarlos cuando son de algo que compra a menudo** (Tierra de Un'Goro, plantas que gasta): no para revender, sino para pagar menos por lo que iba a comprar igual. Aviso al entrar con el personaje banco y pestaña en el panel de escritorio para decidir si entra.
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
- `Resumen.lua` (`OroborosResumen`): por objeto lleva `med7` y las vendidas al día con su confianza.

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

Entrada: lista de precios del objeto `[(precio por unidad, unidades)]` de barato a caro, sin las de solo puja y sin las subastas propias; `med7` del objeto (el de `Resumen.lua`) y sus vendidas por hora si se conocen.

1. **Muro** = `depth_floor(lista, vendidas por hora)`: el primer precio en el que lo acumulado llega al 1 % de lo publicado o a una hora de ventas.
2. **Precio habitual**: el muro tiene que estar entre `med7 × 0,80` y `med7 × 1,25`. Si no, o si no hay `med7`, no hay muro fiable y no se marca nada (ni se toca el precio de venta).
3. **Cebos**: todas las unidades a ≤ `muro × 0,75`. Por construcción son pocas (menos del 1 % de lo publicado o de una hora de ventas). Lo que queda entre ese precio y el muro no cuenta.
4. **Mínimo de mercado**: solo objetos con al menos 100 unidades publicadas; con menos no hay muro que valga. Y el muro tiene que valer al menos 10 cobres: por debajo, un cobre de diferencia ya es «un 25 %» y no es un cebo.

Salida por objeto: `muro`, `ceboMin`, `ceboMax`, `unidadesCebo`, `ahorro` = Σ (muro − precio) × unidades (lo que te ahorras frente a comprar al muro; sin comisión, porque no es para revender) y `frecuencia` = parte de las horas de los últimos 7 días con cebo en `api_item_hour`: `min ≤ 0,75 × mv`, y además esa hora había al menos 100 unidades publicadas y `mv` estaba entre `med7 × 0,80` y `med7 × 1,25` y valía al menos 10 cobres. Solo objetos apilables (solo la calcula Python; el juego la lee de `Resumen.lua`).

Las cifras (0,80–1,25; 0,75; 100) salen de la prueba del 12/12. Repasadas con la foto del 12/12 a las 19:37 y aprobadas por el usuario, con dos añadidos: el muro mínimo de 10 cobres (salían objetos de 1 y 2 cobres) y los filtros de la frecuencia (sin ellos, unos 890 objetos por casa pasaban del 5 %, casi todos equipo que no se apila).

Casos que fijan las pruebas:
- Tierra de Un'Goro (1 a 2s; 279 a 4,20s; 36 a 4,24s; …; `med7` 4s) → muro 4,20s, cebo 1 a 2s, ahorro 2,20s.
- Lo mismo con `med7` 0,40s (muro inflado) → nada.
- Sin `med7` → nada.
- Escalera suave (precios que suben un 1 % cada vez) → muro y ningún cebo.
- Menos de 100 unidades publicadas → nada.

## En el juego

- **Datos**: `oroboros_summary.py` añade `OroborosResumen.cebos[casa] = { t, items }` para las casas del reino (la suya y Aguasnegras): por objeto con cebo, `muro, ceboMin, ceboMax, unidadesCebo, ahorro`. Y por objeto, aparte, su `frecuencia` cuando no es cero (para que la ventana la enseñe también tras un escaneo).
- **Escaneo completo**: al terminar calcula la regla con `acc.byItem` y guarda `OroborosDB.cebos.escaneo[casa] = { t, items }` (solo objetos con cebo). Para cada casa se usa lo más reciente, escaneo o foto de la API, y se dice cuál y de qué hora.
- **Personaje banco**: casilla «Este es mi banco» en la ventana, guardada por personaje.
- **Aviso al entrar** (`PLAYER_LOGIN`, con un pequeño retraso, solo con el banco): si hay cebos de objetos de la **lista blanca** y el dato tiene menos de 90 minutos, una línea en el chat (`Oroboros: Tierra de Un'Goro a 2s (muro 4,20s), foto de las 14:00. /oro cebos`) y la ventana abierta. Si no, nada. Sin sonidos.
- **Ventana Cebos** (`Cebos.lua`, `/oro cebos`, estilo de `Style.lua`): hora y fuente del dato; tres bloques: lista blanca (arriba, abierta; salen todos sus objetos, tengan cebo ahora o no, con su muro y su frecuencia), sin clasificar (los que tienen cebo ahora) y lista negra (plegada). Fila: icono, nombre, muro, cebo (precio × unidades), ahorro, «con cebo el N % de las horas»; botones **Blanca** / **Negra** (o **Quitar**) y **Comprar** si hay cebo. Orden por ahorro.
- **Comprar**: añade a la cola una compra con precio máximo = `ceboMax` y cantidad = `unidadesCebo`. Se ejecuta con la cola de siempre.
- **Listas**: `OroborosDB.cebos = { blanca = {[itemID]=true}, negra = {…}, banco = {[personaje]=true}, escaneo = {…} }`. Por objeto, para todas las casas.
- **Precio de venta** (`Queue.planSell`): aplicar la regla a las filas de la búsqueda (sin las propias). Si lo más barato es cebo, publicar a `muro − undercut` y decirlo: «Hay 1 cebo a 2s; publico bajo el muro de 4,20s.» Si no hay muro fiable, como ahora.

## En el panel de escritorio

- **Exportación**: `oroboros_export.py` lleva `OroborosDB.cebos` (listas) al SQLite del plan.
- **Cálculo**: tras cada foto, la regla para las tres casas con `ladders()`, `sold_rates()` y el `med7` que usa el resumen.
- **Pestaña Cebos** (`planner_ui.html`, ruta `/api/cebos`): por casa, hora de la foto y hace cuánto; los mismos tres bloques y columnas, sin botones (nota: se clasifica en el juego). Aviso de que es una foto de hasta una hora.

## Pruebas

- Python: la regla con los casos de arriba; la frecuencia con horas sintéticas; `Resumen.lua` con `cebos`; `/api/cebos` con fotos sintéticas (sin red).
- Lua (`mock_wow.lua`): los mismos casos con el mismo resultado; listas (añadir, quitar, cambiar); aviso solo con el banco, solo por lista blanca y solo con dato reciente; `planSell` publica bajo el muro con un cebo delante y no cambia sin `med7`; **Comprar** añade una compra a la cola y no compra nada.

## Lo que queda al constructor

- Dónde vive la regla en Python (se reutiliza `depth_floor`; decidir si se mueve a un módulo común para no importar el plan desde el resumen).
- Detalles visuales de la ventana y la pestaña dentro del estilo existente.
- Nombres de las constantes.
