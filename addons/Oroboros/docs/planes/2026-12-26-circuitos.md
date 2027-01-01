# Circuitos: la recolección como carrera (fase 14)

Aprobado el 26/12/2026. Parte de la propuesta de Zartch del 24/12. Este documento cierra las reglas comunes y la
**entrega 1**, que está **hecha fuera del juego; nada visto en el juego**. La entrega 2 (27/12) está más abajo, hecha
también fuera del juego y con reglas aún sin repasar por Zartch. Las entregas 3 y 4, más abajo, igual.

**Para qué:** que farmear en vuelta sea un juego contra uno mismo. Cada zona con vuelta es un circuito y cada pasada, una
vuelta con sus marcas. Se celebra lo mejor y también lo peor: perder tiene que tener gracia.

## Lo que hay antes de diseñar

- La vuelta existe (`Ruta.lua`, modo vuelta): `Ruta.Circuit(map)` da el circuito de la zona (uno por mapa), `lapNote`
  apunta cada parada y `closeLap` cierra. Se cierra al volver a una parada ya visitada con media vuelta hecha; sin visitar
  nada en 15 minutos (`LAP_IDLE`) se da por dejada; hacen falta 3 paradas (`LAP_MIN`).
- De cada vuelta se guarda `{ m, t, secs, stops, hits, n }` (30 vueltas, `OroborosDB.ruta.laps`). No hay plantas por
  parada, oro ni orden de paso.
- Cada recogida es un apunte de `Farm.lua` (`farm.picks`: mapa, posición, hora, tipo `n` nodo o `k` criatura, `it` con
  lo que dio). Forever dobla lo que dan las plantas y el apunte se corrige con las bolsas **después** de cerrar el botín
  (`settleBags`): el `it` de un apunte no es definitivo en el momento de `Ruta.OnPick`.
- El precio de una unidad es `ns.Inventory.UnitValue(id)` (subasta, historial o vendedor).
- La sesión ya existe: es la visita a la zona (`Farm.Current()`, con `secs`, `nodes` y lo recogido por subzona), y
  `Ruta.PaceNum()` saca de ella nodos y oro por hora desde los 5 minutos.
- El servidor repone el grupo de puntos en otro sitio, no el mismo punto: nada del juego puede ir por punto.
- La barra de la ruta (`buildHud`, 576×62) tiene tres líneas; la tercera es el ritmo de la sesión.
- El registro de combate está prohibido en Forever: de otros jugadores solo se sabe lo que se apunte a mano y lo que se
  deduce de las paradas vacías (ya hay aviso a las tres seguidas).

## Decidido con Zartch

- Las marcas serias de la vuelta son dos: **plantas** y **oro**. El tiempo va al antipodio.
- **Sin límite de tiempo.** Esperar la reaparición es una estrategia válida. El contrapeso es llevar **dos cuentas a la
  vez**, la de la vuelta y la de la sesión, y que se vean juntas: una vuelta gorda a base de esperar tiene que notarse en
  lo que le cuesta a la sesión.
- La marca seria de la sesión es el **oro por hora** (con un mínimo de duración); el **oro total** va como curiosidad.
- Por entregas, en este orden: (1) la carrera, (2) fantasmas y sector maldito, (3) azar y apuesta, (4) rivales y copas.

## Objetivos, lo que no es y lo que sería un fracaso

- **Sí (entrega 1):** los cuatro momentos de la propuesta. Durante la vuelta, saber si vas mejor o peor que tu mejor
  vuelta; en el último tramo, cuánto falta para el récord; en la meta, un resumen con titular; y un tablón con podio y
  antipodio.
- **No:** límites ni penalizaciones; compararse con otros jugadores; compartir marcas; nada en el panel de escritorio
  (eso llega con el mapa por tramos de la entrega 2); nada que actúe por el jugador.
- **Sería un fracaso** que el juego empujara a ganar menos oro por hora sin que se vea, que hubiera que tocar algo en
  cada vuelta para que cuente, o que un fallo del marcador rompiera la flecha de la ruta.

## Enfoques

1. **`Carrera.lua` aparte, escuchando a la ruta** (elegido por el constructor; Zartch dejó el cómo en sus manos).
   `Ruta.lua` avisa de tres cosas (vuelta abierta, parada apuntada, vuelta cerrada o dejada) y la carrera lleva cuentas,
   marcas y pantallas. `Ruta.lua` no crece (1.950 líneas) y la carrera se apaga sin tocar la ruta.
2. Ampliar `lapS` y `closeLap` dentro de `Ruta.lua`: menos cableado, pero mezcla el juego con la lógica de por dónde ir,
   que aún no está validada en el cliente.
3. Calcularlo fuera, en el panel de escritorio, con `farm_picks`: tablón más vistoso, pero nada en directo durante la
   vuelta.

## Reglas

- **Circuito** = la zona (el mapa). Editar la vuelta en Mapas no reinicia el tablón: mejorar el circuito es parte del
  juego. Cada marca guarda cuántas paradas tenía el circuito.
- **Vuelta** = la del modo vuelta, tal cual abre y cierra hoy. Solo puntúa la que se **cierra**; la dejada (15 minutos
  sin visitar nada, cambio de zona, `/reload`) no entra en el tablón. Con el modo vuelta apagado no hay carrera.
- **Cuándo hay carrera:** con la ruta encendida y en modo vuelta. `lapNote` corre también con la ruta apagada y en el
  modo anterior; ahí la carrera no apunta nada.
- **Planta** = un nodo de hierba o de mineral recogido en el mapa del circuito mientras la vuelta está abierta, esté o
  no en una parada, y con el loto negro incluido. Cuenta uno, dé las unidades que dé. Las criaturas no cuentan, y los
  cofres y demás objetos tampoco (`Farm.lua` apunta como `k = "n"` cualquier objeto del mundo): un apunte es planta si
  lo que dio trae una hierba o un mineral (clase de objeto del juego, `GetItemInfoInstant`); si el juego no lo dice,
  cuenta.
- **Oro de la vuelta** = lo que dieron esas plantas, a `UnitValue` del momento en que se cierra la vuelta, y se guarda
  ya en cobre: una marca no cambia si luego se mueve el precio. En directo se suma al leer (por la corrección de bolsas).
- **A qué parada va una planta:** por su hora, a la parada apuntada más reciente que no sea posterior a ella. Así un
  racimo es una parada con varias plantas y lo recogido de camino se suma al tramo que acabas de empezar. No vale el
  orden de llegada: el apunte de un racimo llega al cerrarlo, con la hora de su primera planta (`closePend`).
- **Sesión** = la visita a la zona con al menos una vuelta cerrada en ella (una tarde matando bichos no es una sesión
  del circuito). Su oro es todo lo de la visita (plantas, criaturas y cobre), como ya lo cuenta la barra, a precio del
  cierre y guardado en cobre. Puntúa en oro por hora si dura 20 minutos o más; el total se guarda aparte. La visita se
  cierra en cada cambio de zona y se retoma si vuelves antes de 5 minutos: la sesión se apunta por su hora de inicio y
  se actualiza, no se duplica.
- **Comparar «a la misma altura»**: por número de paradas hechas, no por parada concreta («tras 7 paradas, tu récord
  llevaba 9 plantas»). Aguanta el botón «Revés», empezar por otra parada y editar el circuito.
- **Último tramo**: cuando, siguiendo el sentido de la vuelta, quedan 3 puestos o menos del circuito hasta la parada
  de salida, un aviso, una vez por vuelta: lo que falta para el récord de plantas o de oro, o que ya está batido. Se
  cuenta por puestos y no por paradas vistas, porque la ruta se salta las que aún no tocan. En circuitos de menos de 6
  paradas no hay aviso.
- **Vuelta entera** (decidido por Zartch: solo puntúa la que vuelve a la salida). La ruta cierra una vuelta al volver
  a cualquier parada ya visitada con media hecha, así que seis paradas y un paso atrás en un circuito de doce es una
  vuelta cerrada. Solo puntúa la que se cierra en la parada de salida o en una de las dos siguientes (las que la ruta
  se salta no impiden cerrarla); la otra se guarda como media vuelta, sin tablón.
  - Añadido al construirlo: además, entre las paradas visitadas no puede quedar un hueco de medio circuito o más
    seguido. Sin esto, dar tres paradas y volver a la segunda contaba como entera (se cierra en «una de las dos
    siguientes»). En un circuito de 6, saltarse 2 seguidas vale; 3, no.

## Marcas

Por circuito, tres puestos en cada una.

- **Podio:** más plantas en una vuelta; más oro en una vuelta; mejor oro por hora de una sesión. Curiosidad: la sesión
  de más oro total.
- **Antipodio:** *Correr para nada* (la vuelta más rápida), *Paseo dominical* (la más lenta), *Vuelta de la miseria*
  (la de menos oro) y *Racha seca* (más paradas vacías seguidas en una vuelta). *Sector maldito* llega en la entrega 2.
- Empates: gana la más antigua (hay que batir la marca, no igualarla).
- Las 30 vueltas ya guardadas no llevan plantas ni oro: el tablón empieza vacío.

## Lo que se guarda

`OroborosDB.carrera`, por mapa:

- `laps`: las últimas 40 vueltas cerradas, cada una con hora, duración, paradas del circuito, plantas, cobre, racha
  seca más larga y el paso por cada parada en orden `{ i, s = segundos desde la salida, n = plantas, c = cobre }`. Ese
  detalle es lo que usarán los fantasmas y el sector maldito.
- `top`: las vueltas y sesiones que ocupan un puesto, copiadas enteras, para que no se pierdan al caducar de `laps`.
- `ses`: las últimas 40 sesiones `{ t, secs, copper, nodes }`.

Nada de esto lleva nombres de otros jugadores. Fuera del juego no se lee todavía.

## Pantallas

**Marcador** (una cuarta línea en la barra de la ruta, que pasa de 62 a 79 de alto; la tercera sigue siendo la sesión):

```
3. Gromsanguina · racimo ×2
140 yd · 0:18 · 70 %
Sesión: 41 min · 212 oro · 310 oro/h · tu mejor aquí: 340
Vuelta 4 · 7 plantas · 38 oro · +2 sobre tu récord (tras 7 paradas)
```

Con la barra plegada en el icono no se ve; los avisos de último tramo y de meta salen igual.

**Meta** (un cartel centrado que se va solo a los 12 segundos o con un clic, y las mismas líneas en el chat):

```
«Once plantas y ni un alma delante»
Vuelta 4 de Frondavil · 11 plantas (récord, antes 9) · 62 oro (2.º) · 6:40
La sesión va a 318 oro/h (esta vuelta la sube 8)
```

**Tablón** (`/oro carrera`, ventana con el estilo de las demás; elige circuito, por defecto el de la zona):

```
Frondavil · 23 vueltas · 6 sesiones
PODIO                              ANTIPODIO
Plantas   11 · 9 · 9               Correr para nada      3:12 · 2 plantas
Oro       71 · 62 · 58             Paseo dominical      14:05
Sesión    340 · 318 · 290 oro/h    Vuelta de la miseria  1 oro
          (la de más oro: 612)     Racha seca            6 paradas
```

Cada marca enseña su fecha al pasar el ratón.

**Titular:** una frase elegida por cómo fue la vuelta (récord, casi récord, normal, mala, peor marca), con varias por
caso para que no se repita. Las frases y los cortes los pone Zartch.

## Construcción

- `Oroboros/Carrera.lua` (nuevo, en el TOC detrás de `Ruta.lua`): cuentas, marcas, titular, cartel de meta, tablón y el
  comando `/oro carrera`. La lógica de cuentas y marcas, en funciones sin marcos, para probarlas en `tests/`.
- `Ruta.lua`: tres avisos a `ns.Carrera` con `pcall` (abrir, parada, cerrar o dejar), la cuarta línea de la barra y su
  alto. `lapS` guarda además la racha seca más larga.
- `Farm.lua`: un aviso al cerrar la visita, para apuntar la sesión.
- Pruebas en `tests/run_tests.py` con la simulación: plantas y oro de una vuelta (con la corrección de bolsas llegando
  tarde), la comparación por paradas hechas, el aviso de último tramo, podio y antipodio con empates, vuelta dejada que
  no puntúa, y sesión corta que no puntúa.
- `README.md`, `CLAUDE.md` (estado y lo que queda por validar en el juego) y la hoja de ruta, al acabar.

## Decisiones mías (para corregir)

- Planta = nodo, minerales y loto negro incluidos, y también lo recogido fuera de parada.
- El precio se congela al cerrar la vuelta.
- Comparación por número de paradas hechas.
- Último tramo = quedan 3 paradas o menos; un solo aviso por vuelta.
- 20 minutos de mínimo para que una sesión puntúe; 40 vueltas y 40 sesiones guardadas por circuito; tres puestos.
- La vuelta se sigue dejando a los 15 minutos sin visitar nada, también con «sin límite»: esperar más que eso en una
  parada pierde la vuelta. Si molesta al jugar, se sube.
- Tras un `/reload` la vuelta en curso se pierde (hoy ya es así).
- La cuarta línea en la barra, en vez de una ventana aparte.
- El oro de la sesión cuenta también criaturas y cobre; el de la vuelta, solo plantas.
- Los cofres no son plantas ni suman oro a la vuelta.
- Una sesión necesita al menos una vuelta cerrada.
- El «tu mejor aquí» de la tercera línea pasa a ser la marca de sesión de la carrera cuando la hay (20 minutos,
  precios del juego); sin marca, sigue saliendo el del panel de escritorio (`OroborosFarmeo.visits`).
- La vuelta dejada se detecta como hoy: al siguiente apunte en otro mapa o tras 15 minutos, no en el cambio de zona.
- Los titulares salen con un juego de frases de arranque en una tabla aparte al principio de `Carrera.lua`
  (`Carrera.FRASES`), para que Zartch las cambie; no bloquean la entrega. El caso de cada vuelta lo decide
  `Carrera.Caso`: de momento solo distingue el récord; los cortes de «casi», «mala» y «peor» los escribe Zartch.
- La barra con vuelta en curso mide 82 de alto, no 79: la cuarta línea va por debajo de los botones, a todo lo ancho.
- Una media vuelta lo dice en el chat (plantas y oro), sin cartel.
- El aviso de último tramo sale en el chat y en el cartel (6 segundos). En la primera vuelta de un circuito no hay
  aviso: aún no hay récord.
- La sesión entra en el tablón al cerrar cada vuelta entera, sin esperar a salir de la zona, y se actualiza al salir.
- La vuelta repasa las últimas 300 recogidas apuntadas: una vuelta con más de 300 entre plantas y criaturas contaría
  de menos.

## Entrega 2: fantasmas y sector maldito (27/12)

**Hecha fuera del juego; nada visto en el juego.** Zartch pidió seguir mientras probaba la entrega 1, así que las
reglas de abajo son **todas decisiones mías, para corregir**: no pasaron por él antes de construirse.

- **Fantasma** = tu peor vuelta entera de las 40 guardadas: la de menos plantas y, a igualdad, la de menos oro. Hacen
  falta dos vueltas enteras y que no sea a la vez el récord. La cuarta línea de la barra lleva los dos, a la misma
  altura: `· 1 bajo tu récord · le sacas 2 al fantasma (tras 4 paradas)`, «el fantasma te alcanza» o «el fantasma te
  saca 1». Si te adelanta, un aviso en el chat, una vez por vuelta y nunca antes de dos paradas completas (se compara
  lo recogido antes de llegar a la parada con lo que él llevaba tras las mismas paradas). Una vuelta peor que el
  fantasma lo releva y la meta lo dice; empatar no lo releva.
- **Sector** = una parada del circuito y lo recogido hasta la siguiente (el reparto por hora de la entrega 1).
- **Sector maldito** = la parada con menos plantas por paso en las vueltas guardadas (medias vueltas incluidas), entre
  las que tienen 4 pasos o más. Hacen falta 3 paradas juzgables y que quede por debajo de la media de ellas; a
  igualdad, la de más pasos en blanco.
- **Tiene nombre.** Sale por turno de `Carrera.MALDITOS` (seis de arranque, para que Zartch ponga los suyos) y se queda
  con la parada mientras siga maldita. Si otra pasa a ser la peor, la maldición se muda y estrena el siguiente nombre.
  No se muda a media vuelta: se fija al abrirla.
- **Avisos en la vuelta:** al entrar («Entras en El Secarral (parada 3): en blanco 4 de 4 veces»); al salir en blanco
  («El Secarral se cobra otra»), y la **venganza**: cartel de 6 segundos y chat. El corte es `Carrera.Venganza(n,
  sec)`, una función aparte para que Zartch lo cambie: de arranque, rendir como una parada normal (tantas plantas como
  la media del circuito redondeada hacia arriba, una como poco, y más de lo que suele dar). Las venganzas se cuentan.
  Si la venganza coincide con el aviso de último tramo, los dos comparten cartel.
- **Las paradas se reconocen por su centro, no por su número.** Los números de grupo cambian cuando el panel rehace la
  ruta, así que cada paso guarda además el centro de su parada (`x`, `y`) y se asigna a la parada de hoy más cercana
  (120 yardas). Las vueltas del 26/12, sin centro, van por número en el juego y no se pintan en el panel.
- **Tablón:** una quinta fila en cada columna. Antipodio: «Sector maldito» (nombre, parada, media; en blanco, media
  del circuito y venganzas al pasar el ratón). La otra: «Tu fantasma». La ventana crece de 620 a 660 de ancho.
- **Panel de escritorio:** las vueltas pasan al archivo (`carrera_laps`, sin duplicarse; el juego solo guarda 40 por
  circuito, el archivo todas). La pestaña Mapas tiene el botón «Ver tramos»: cada parada de la vuelta se pinta de rojo
  a verde según las plantas que da por paso (verde = el doble de la media; gris = menos de 4 pasos), el sector maldito
  lleva un aro rojo y al lado sale la tabla de paradas de peor a mejor (`oroboros_mapas.tramos`, misma regla que en
  el juego). Se colorean las paradas, no las líneas entre ellas.

Por validar en el juego: que los avisos no sean demasiados (entrada, salida, adelantamiento y último tramo pueden caer
en pocas paradas), que la cuarta línea quepa con los dos fantasmas (520 de ancho) y que la quinta fila del tablón se
lea. En el panel: ver «Ver tramos» con vueltas reales.

## Tras la primera prueba en el juego (27/12)

Zartch probó la entrega 1 y pidió tres cosas. Hechas fuera del juego; nada visto en el juego.

- **La vuelta, clara en el mapa.** En modo vuelta el mapa grande pinta el circuito entero en azul claro (antes, una
  línea blanca casi invisible), con sus rodeos y una punta de flecha por tramo que dice el sentido (cambia con
  «Revés»). La parada de salida de la vuelta en curso lleva un aro blanco y el texto «META»; las ya hechas dicen
  «hecha». La línea dorada (lo siguiente desde donde estás) se pinta siempre, también el primer tramo con PathLab.
- **Por las zonas, no de punto a punto.** Con PathLab, la línea y las flechas de Oroboros dejaban de pintarse en el
  primer tramo y PathLab llevaba derecho a la parada, saltándose los rodeos de las zonas prohibidas. Ahora la vuelta
  la pinta siempre Oroboros, y a PathLab se le da el siguiente punto: la esquina del rodeo mientras quede alguna y, ya
  sin rodeo, la planta. Es mi lectura de «la línea nuestra, la vuelta; PathLab, la directa a la planta»: por repasar.
- **La suerte: cuánto sale, no solo cuántas.** Cada vuelta guarda sus unidades (`u`) y su suerte (`lk`): las unidades
  que dieron sus nodos entre lo que suelen dar esos mismos nodos (la media de cada nodo en lo apuntado desde que el
  juego cuenta bien las cantidades; hacen falta 5 recogidas de un nodo para saber lo suyo y 3 plantas así en la
  vuelta). ×1 es lo normal. La meta tiene una cuarta línea («Suerte ×0,80: 19 unidades en 11 plantas · mejor nodo 7
  · peor 1»; en el chat, con el nombre de la planta), el tablón dos filas («Más suerte» y «Gafe») y `Carrera.Caso`
  recibe `ctx.suerte` para los titulares. Decisiones mías: se compara con lo normal de cada nodo y no con un número
  fijo (1 gromsanguina es un desastre, pero 1 de otra planta puede ser lo suyo); no hay aviso planta a planta, porque
  la cantidad se corrige con las bolsas después de cerrar el botín; la barra no lleva la suerte (no cabe).

## Entregas 3 y 4 y el resumen por parada (27/12)

**Hechas fuera del juego; nada visto en el juego.** Zartch pidió acabarlo todo salvo lo que tuviera que decidir él.
No hay puntos ni moneda en este juego, así que los premios son marcas, rachas y drama: con eso no quedó ninguna
decisión que no tuviera un valor de arranque razonable. Todo lo de abajo son **decisiones mías, para corregir**.

**Entrega 3: azar y apuesta**

- **Parada dorada.** Al apuntar la primera parada de la vuelta se sortea una parada del circuito que no sea la de
  salida (circuitos de 4 paradas o más) y se dice en el chat; en el mapa grande lleva el texto «DORADA». Al dejarla:
  si dio alguna planta, premio (cartel y racha de premios seguidos); si no, «Drama: la parada dorada, vacía». Si la
  ruta se la salta, no cuenta ni rompe la racha. No cambia las marcas de plantas ni de oro.
- **Racimos como cajas sorpresa.** Al dejar un racimo se dice si salió lleno o vacío (lo de en medio no hace ruido), y
  cada paso por un racimo guarda de cuántas era (`of`) para el resumen.
- **Apuesta de salida.** `/oro carrera apuesta <plantas>`: entra en la vuelta en curso si lleva dos paradas o menos;
  si no, en la siguiente. Una por vuelta y hay que volver a decirla (es opcional: sin apuesta todo cuenta igual). En
  la meta: clavada (hace racha), fallada por cuántas, o **cobarde** si apostaste por debajo de tu media redondeada
  hacia abajo, que no cuenta. Solo acertar exacto es clavarla. Una media vuelta anula la apuesta.

**Entrega 4: rivales y copas**

- **Rival, a mano y privado.** `/oro carrera rival` con el jugador seleccionado (o `rival <nombre>`) apunta un cruce.
  El juego no deja saber quién se lleva las plantas (el registro de combate está prohibido en Forever): esto es lo
  que tú ves. Las tres paradas siguientes al cruce, si salen vacías, se le apuntan a él, y la meta lo dice. **Némesis**
  = el rival con más cruces (dos como poco). `rivales` los lista y `rival olvidar <nombre>` borra uno. Se guarda en
  `OroborosDB.rivales`, no va al archivo ni al panel.
- **Copa.** `/oro carrera copa` la abre; cada vuelta entera suma (la mejor en oro de cada circuito) y, con dos
  circuitos o más, el mismo comando la cierra y da el resultado conjunto: plantas, oro y el tiempo desde la primera
  vuelta hasta la última, viajes incluidos. Se guarda la mejor copa de cada combinación de circuitos. `copa cancelar`
  la deja; sin vueltas nuevas en tres horas se da por dejada.

**Resumen por parada, dentro del juego.** El tablón crece: ocho filas por columna (se añaden Parada dorada y Apuestas
a un lado; Némesis y Copa al otro) y, debajo, el dibujo del circuito con cada parada coloreada por lo que suele dar
(de rojo a verde; gris, pocos pasos), aro blanco en la salida de la última vuelta y rojo en el sector maldito. Al lado,
la última vuelta parada a parada, sus racimos, la dorada y la apuesta (`Carrera.Resumen`, `Carrera.Sketch`).

Por validar en el juego: todo. Lo más dudoso: el tamaño del tablón (660 × 450 más o menos), que el dibujo se lea, que
`UnitName("target")` dé el nombre de otro jugador sin valores secretos, y que tantos avisos en el chat no cansen.

## Lo que queda de la propuesta

Nada por construir. Quedan las cosas de Zartch (cortes de `Carrera.Caso`, frases de `Carrera.FRASES`, nombres de
`Carrera.MALDITOS`, corte de `Carrera.Venganza`), repasar las reglas que se decidieron sin él y verlo todo en el juego.

## Por validar en el juego

Todo. Lo más dudoso: que la vuelta se cierre donde el jugador siente que está la meta, que el oro en directo no baile
mientras llega la corrección de bolsas, que la barra más alta no estorbe y que el cartel de meta no tape nada al montar.
