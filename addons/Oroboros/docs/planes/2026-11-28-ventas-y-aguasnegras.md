# Ventas fiables y Aguasnegras en los dos sentidos (28/11)

Diseño del 28/11, pendiente de que el usuario lo apruebe. El plan de trabajo (pasos y pruebas) se escribe después.

## Qué pide el usuario y por qué

- **Aguasnegras prioriza mal.** Quiere ver lo que más cambia de precio entre Aguasnegras y su casa, y cuánto ganaría invirtiendo X, siempre que las ventas calculadas en destino cubran lo que compra.
- **Los dos sentidos:** comprar en Aguasnegras y vender en Ventormenta, y también comprar en Ventormenta y vender en Aguasnegras, contando que allí la subasta cobra más.
- **Las ventas son lo más importante.** Hay que distinguir qué es una venta de verdad, qué es una recolocación del dueño y qué es una reventa (alguien compra barato y lo vuelve a poner caro), por ejemplo mirando el tamaño total del mercado.
- La norma de farmeo sigue igual. Nada que gane menos que farmear ese rato. Se ordena por ganancia total, no por %, y el viaje cuenta su tiempo y su coste (`docs/arquitectura.md`, `CLAUDE.md`).

**Para más adelante, fuera de esta fase:** comprar barato lo que rota mucho y revenderlo (hoy, «Gangas» en el panel), y los resets de mercado. Las dos cosas se apoyan en la parte 1.

## Lo que hay hoy

- `oroboros_api.classify` compara dos fotos seguidas de la API. Una subasta que desaparece cuenta como:
  - **vendida**, si era barata (≤ mínimo × `CHEAP` 1,25) y no sigue viva una más barata;
  - **cancelada**, si no se cumple eso o si en la misma foto reaparece la misma cantidad hasta un 20 % más barata (`RELIST_DROP`);
  - **caducada**, si le quedaba poco tiempo.
- `api_item_hour` guarda esos movimientos por hora. `calibrate` compara con tus ventas del libro, y `is_calibrated` pide cobertura ≥ 0,8 y que la casa no rote más de una vez al día.
- `proven_sales` (plan) solo da por buenas las ventas de tus escaneos del juego o las de la API ya calibrada. Hoy la API no está calibrada, así que Aguasnegras solo ve objetos que has escaneado tú.
- `find_neutral` solo va de Aguasnegras a tu casa. Ordena objetos enteros por ganancia total, llena el oro libre y reduce el que no cabe. Da una sola cifra.

## Lo que dicen los que hacen reventa

Investigado el 28/11; las fuentes están en la conversación.

- **Mínimo para no perder:** el precio de venta tiene que superar el de compra ÷ (1 − comisión), más el depósito perdido si no vende. Se apunta a un 15–30 % de margen. El plan ya usa `FLIP_MIN_MARGIN` 0,15.
- **Subasta neutral:** cobra un 15 % y un depósito más alto, que según una guía de Forever es 5 veces el normal (sin verificar). Al comprar no se paga comisión.
- **Ventas a partir de fotos:** nadie publica cómo distinguir una venta de una retirada. TSM lo calcula en sus servidores sin contar cómo, así que hay que calibrar con ventas reales.

## Enfoques

1. **Elegido: unidad a unidad en los dos sentidos, con ventas por categoría.** Se clasifica mejor lo que desaparece (venta, recolocación, reventa), se calcula la demanda final de cada casa y se reparte el oro unidad a unidad por lo que deja cada oro, con una curva de «invirtiendo X ganas Y».
2. **Descartado: solo arreglar el orden.** Ordenar por diferencia de precio y seguir con el tope de tus escaneos. Es rápido, pero no ve lo que no escaneas ni vende en Aguasnegras, donde no escaneas nunca.
3. **Descartado: usar las vendidas de la API tal cual.** Hoy cuentan recolocaciones y reventas como ventas; propondría cantidades que no se venden.

## Parte 1: ventas fiables

### Categorías nuevas al comparar fotos

Además de vendida, cancelada, caducada y parcial:

- **Reventa (`resold`).** Una subasta barata desaparece y, en la misma foto o en la siguiente, aparece en esa casa la misma cantidad del mismo objeto (y variante) a un precio más alto. Puede ser alguien que la compró para revenderla o el dueño subiéndole el precio. Para lo que nos importa da igual: las unidades siguen en el mercado y no son demanda final.
- **Recolocación (cancelada), ampliada.** El emparejamiento de hoy (misma cantidad, hasta un 20 % más barata) mira también la foto siguiente, no solo la misma.
- **Lotes partidos.** Cuenta como la misma cantidad si varias subastas nuevas al mismo precio por unidad suman lo que desapareció; por ejemplo, un lote de 20 que reaparece como 4 de 5. Vale tanto para reventa como para recolocación.
- **Una subasta nueva solo empareja con una desaparecida**, como hoy.
- **Límites (decisión mía, a revisar con la calibración):**
  - Solo pasan a reventa las que se habrían dado por vendidas.
  - Si encajan las dos, gana la recolocación (más barata) sobre la reventa.
  - La reventa pide un precio nuevo por encima del de antes y como mucho 3 veces ese precio. Más caro, lo más probable es que sea otra subasta que no tiene nada que ver.
  - En lo apilable, las cantidades redondas (20, 200) coinciden a menudo por casualidad. Si la calibración muestra que la reventa se come ventas de verdad, se endurece la regla.

**Mirar la foto siguiente:** al meter la foto *t*, se repasan las desaparecidas de *t − 1* que se dieron por vendidas. Si alguna empareja con una nueva de *t*, se pasa de `sold` a `resold` (o a `cancelled`) en la fila de *t − 1* de `api_item_hour`. Solo una foto hacia atrás y solo si el hueco entre fotos es normal (sin `gap`). `api_band_week` se acumula al meter cada foto, así que la corrección también tiene que llegar ahí: o se aplaza su suma una foto, o se resta y se suma. Lo decide quien lo construya, con prueba.

### Demanda final y control del total

- **Demanda final** por objeto, casa y día = vendidas + parciales. La reventa es una categoría aparte que sale de las vendidas, así que no se resta otra vez. Las compras parciales cuentan siempre como demanda (decisión mía). Es lo que usa el plan para saber cuántas puedes colocar tú.
- **Control del total:** en cada par de fotos, las unidades que había, más las nuevas, menos las de ahora, tienen que ser la suma de todas las categorías. Si no cuadra, es un error de clasificación y la prueba falla. Es la comprobación de que nada se cuenta dos veces, no una medida nueva.
- La página de Subasta (panel) enseña, por casa, cuánto de lo que desaparece es venta, recolocación, reventa y caducado. Así se ve si un objeto rota mucho por ventas o porque lo mueven los revendedores.

### Calibración y confianza

### Confianza sin calibrar con tus ventas

El usuario vende poco: con sus ventas no se va a calibrar nada. Y la API ya es lo mejor que hay, porque mira todas las casas cada hora. Por eso la calibración con el libro deja de ser un requisito: si hay ventas tuyas, sirven de comprobación y se enseñan («de tus 6 ventas, la API vio 5»), pero no deciden nada.

La confianza de las ventas al día de cada objeto sale de los propios datos de la API:
- **Días medidos:** al menos 3 para contar, al menos 7 para media.
- **Estabilidad:** de un día a otro, variación por debajo del 50 % para media.
- **Coherencia:** no se vende más de lo que había a la venta. La rotación de la casa tiene que ser creíble (`turnover` ≤ 1 al día, como hoy, que no necesita ventas tuyas). Con la reventa y la recolocación aparte, lo que queda tiene que cuadrar en el control del total.

`proven_sales` acepta la demanda final de la API de un objeto con confianza media o alta, en cualquier casa, Aguasnegras incluida. Si la casa entera no pasa la rotación creíble, nada de esa casa cuenta.

**API frente a escaneos:** manda la API, que es cada hora y completa. Los escaneos del juego solo cuentan para un objeto que la API no tenga medido.

**Lo que sigue sin verse:** lo que se publica y se compra dentro de la misma hora no aparece en ninguna foto, así que cuenta de menos (por el lado prudente). Una retirada y vuelta a publicar con otra cantidad cuenta como venta, que es cuenta de más; la regla de lotes partidos cubre parte de ese caso.

## Parte 2: Aguasnegras en los dos sentidos

### Qué deja cada unidad

- **De Aguasnegras a casa:** se compra en Aguasnegras al precio de cada escalón, sin comisión. Se vende en casa a `resale_price` (como hoy), menos el 5 % y el depósito que se pierde al republicar (`lost_posts`).
- **De casa a Aguasnegras:** se compra en tu casa al precio de cada escalón. Se publica en Aguasnegras a su precio de reventa allí, menos el 15 % y el depósito de allí. Lo que no se vende vuelve por correo, pero republicar pide otro viaje, así que el depósito perdido se cuenta con una sola publicación de 24 h.
- La comisión y el depósito de Aguasnegras van en `catalog.json` (`neutral_ah`: `cut` 0,15 y `deposit_mult` 5), con nota de que están sin verificar en Forever.
- **Tope de unidades:** la demanda final en destino × días del horizonte × `SELL_SHARE` (0,5), menos lo que ya tienes publicado de ese objeto en destino.
  - En el sentido casa → Aguasnegras, el horizonte es de un día (una publicación de 24 h): no vuelves a republicar.
  - Lo que no se venda vuelve por correo y lo vendes en casa; con ese tope se cuenta solo el depósito perdido, no el objeto (decisión mía). Si las ventas en destino no están probadas (`proven_sales`), el objeto no entra.
- **Exclusiones de hoy:** solo apilables y sin variantes, y nada que venga bajando de precio en destino.

### Reparto del oro y curva

- Todas las unidades de todos los objetos, en los dos sentidos, en una sola lista. Cada unidad tiene lo que cuesta y lo que deja; solo entran las que dejan al menos `FLIP_MIN_MARGIN` sobre lo pagado.
- Para un oro X se toman las unidades por lo que deja cada oro (ganancia ÷ coste), de mayor a menor, hasta agotar X. Es lo que da la mayor ganancia total para ese X.
- Después, cada objeto que quede por debajo del mínimo de farmeo (`item_min`) sale, y se repite el reparto sin él. El viaje entero tiene que superar `trip_min` tras pagar los vuelos, como hoy. El viaje es uno: compras aquí, vas, vendes y compras allí, y vuelves. Los vuelos se pagan una vez.
- **Curva:** el mismo reparto para 10 g, 25 g, 50 g, 100 g, para tu oro libre (la suma de lo que les sobra a todos × 0,9, como hoy) y sin límite. Así se ve cuánto vale la pena llevar encima. El plan propone el del oro libre.
- **El oro de los dos sentidos sale del mismo bote.** Lo que vendes en Aguasnegras llega por correo después, así que no paga las compras del mismo viaje.

### Lo que enseña la página (pestaña Aguasnegras)

- Arriba, la curva: «Invirtiendo X → ganas Y (N objetos)» y, en la fila del oro libre, lo que queda tras los vuelos.
- Una tabla por sentido, con estas columnas: objeto, precio en origen, precio en destino, diferencia (%), vendidas al día en destino con su confianza, unidades, inversión, ganancia y qué hace («entra», «reducido», o el motivo de quedarse fuera).
- **Orden de la tabla:** primero lo que entra y, dentro, por ganancia; la diferencia (%) va en su columna. Las que no entran, por diferencia (%), para ver lo que más cambia de precio aunque no se venda.
- **Ruta:** `BUY` de lo de casa antes de salir, una `NOTE` del viaje, `SELL` en Aguasnegras y `BUY` de lo de Aguasnegras. Tienen que tener su clic cada una, como siempre.

## Decisiones de quien construye

- Cómo pasar la corrección de la foto siguiente a `api_band_week` (ver arriba).
- Los pasos exactos de la curva, si 10/25/50/100 g no encajan con el oro que se mueve.
- Si `Queue.lua` necesita algo para un `SELL` en una casa distinta de la tuya.

## Por comprobar en el juego

- La comisión y el depósito de Aguasnegras en Forever (el addon ya apunta los depósitos reales en `deposits`; habría que saber en qué casa se publicó).
- Que lo que vendes en Aguasnegras llega por correo a cualquier personaje.

## Pruebas (resumen; el detalle va en el plan)

- **`classify`:**
  - una barata que desaparece y reaparece igual pero más cara, en la misma foto o en la siguiente, cuenta como reventa;
  - un lote de 20 partido en 4 de 5 al mismo precio empareja;
  - el control del total cuadra.
- **Corrección hacia atrás:** pasa de `sold` a `resold` en la fila anterior y en `api_band_week`.
- **`proven_sales`:**
  - acepta un objeto con confianza media sin ventas tuyas;
  - rechaza uno con 2 días o con días muy dispares;
  - no acepta nada de una casa con rotación increíble;
  - la API manda sobre los escaneos.
- **Aguasnegras:**
  - los dos sentidos con sus comisiones;
  - el reparto por lo que deja cada oro gana más que por objetos enteros con oro limitado;
  - la curva crece con X y para cuando se acaban las unidades;
  - un objeto bajo el mínimo de farmeo sale y su oro pasa a otro;
  - los vuelos se pagan una vez.
