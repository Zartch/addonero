# Ventana de la subasta con pestañas y vigilados (diseño, 29/12)

## Para qué

Hoy la ventana que sale a la derecha de la subasta solo lleva el escaneo y la ruta. Los vigilados se ven por el chat (`/oro vigilar`) y los cebos y las vaciadas en ventanas sueltas. Zartch quiere actuar desde un solo sitio: abrir la subasta, ver qué vigilados están a precio, hacer clic para buscarlos, y añadir o quitar vigilados sin comandos ni tocar `work/vigilar.json` a mano.

## Qué se quiere

- La ventana de la derecha tiene pestañas: **Ruta**, **Vigilados**, **Cebos**, **Vaciadas**.
- Vigilados: lista navegable con precio y objetivo; clic en una fila busca el objeto en la subasta; cada fila tiene un botón para quitarla.
- Añadir: una **estrella en la cabecera del panel de precios** de Oroboros (`PriceHistory.lua`), encendida si el objeto ya se vigila. Clic: lo añade o lo quita.
- Una sola lista: lo que se añade o quita en el juego vale también para el plan y para el aviso de Windows.

## Qué no

- No se engancha nada a las filas de resultados de la subasta de Blizzard (descartado por frágil).
- No hay Alt+clic para vigilar (Zartch eligió solo la estrella).
- No compra nada: buscar es un clic del jugador; comprar sigue siendo a mano.
- No se rehace el contenido de Cebos ni de Vaciadas: se muestran dentro de la pestaña tal como son.

## Lo que lo haría un fracaso

- Que añadir en el juego no llegue al plan (dos listas otra vez).
- Que un vigilado quitado vuelva al regenerar el plan.
- Que la ventana tape la subasta o dé tirones al abrirla.

## Maneras que se miraron

1. **Estrella en el panel de precios** (elegida). Código nuestro, sin depender de marcos de Blizzard.
2. Estrella en cada fila de resultados de Blizzard. Lo más cómodo, pero depende de marcos que en Forever no sabemos si se dejan enganchar y que cambian con los parches.
3. Alt+clic sobre cualquier objeto. Barato y vale en todas partes, pero sin icono a la vista.

## Diseño

### Ventana (`UI.lua`)

```
┌ Oroboros v0.9 ─────────────── 1.234 oros ┐
│ [Escaneo completo] [Lo que tienes]        │
│ estado: …                                 │
│ [Ruta] [Vigilados 3] [Cebos 2] [Vaciadas] │
│ ───────── contenido de la pestaña ─────── │
│ PRÓX. ESCANEO     ÚLTIMO     SIN EXPORTAR │
└───────────────────────────────────────────┘
```

- Arriba queda lo común: escaneo, «Lo que tienes» y el estado. Debajo, la fila de pestañas; abajo, el pie de siempre.
- **Ruta**: Siguiente, Saltar, Importar ruta y el texto de la ruta (lo de hoy, movido dentro).
- El número de cada pestaña: vigilados a su objetivo, cebos con algo que hacer. Sin nada, sin número.
- Se recuerda la última pestaña (`OroborosDB.cfg`). Al abrir la subasta, si hay vigilados a su objetivo con precio reciente, se abre en Vigilados.
- Ancho: sube de 330 a 380 para que quepan filas con icono, dos líneas y botón.
- Cebos y Vaciadas: sus ventanas se parten en «pintar filas en un marco dado» y «ventana propia»; la pestaña usa lo primero y `/oro cebos` y `/oro vaciadas` siguen abriendo la ventana suelta.

### Pestaña Vigilados (`VigilarPanel.lua`, nuevo)

- Filas como las de Cebos: icono, nombre, y debajo «45 oros · objetivo 48 · foto de las 13:14» o «no hay a la venta». Las que están a su objetivo, primero y resaltadas (el orden de `Vigilar.Rows`).
- Clic en la fila: busca el objeto en la subasta (`C_AuctionHouse.SendSearchQuery`, como ya hace el escáner) y abre su panel de precios.
- Botón «✕» en la fila: lo quita.
- Clic derecho en la fila: cambiar el objetivo (cuadro pequeño con los oros; vacío = automático).
- Rueda del ratón para bajar, como en Cebos.

### Estrella (`PriceHistory.lua`)

- `Style.IconButton` en la cabecera, a la izquierda del cierre. Encendida (dorada) si el objeto está en la lista; apagada (gris) si no.
- Clic: `Vigilar.Toggle(itemID)`. Al añadir, objetivo automático.

### Una sola lista (`Vigilar.lua` + exportador + plan)

- En el juego: `OroborosDB.vigilar[id] = cobre` (objetivo fijo) o `0` (automático). `OroborosDB.vigilarOcultos[id] = true` para lo quitado.
- Quitar siempre apunta en ocultos; volver a añadir lo borra de ocultos.
- Exportador (`oroboros_export.py`): al procesar, mezcla en `work/vigilar.json`: añade lo del juego (0 → `null`), borra lo que esté en ocultos. El archivo sigue pudiéndose editar a mano.
- Plan (`watch_list`): no saca los automáticos (pergaminos rentables) que estén en ocultos. En `Recetas.lua`, cada vigilado lleva `manual = true` si viene de `vigilar.json`, para que el juego lo distinga.
- Un objeto recién añadido con objetivo automático no tiene objetivo hasta que se procesa: la fila dice «objetivo: al procesar».

## Pruebas

En `tests/run_tests.py`, con la simulación: `Vigilar.Toggle` y ocultos; las filas de la pestaña (orden, textos, «al procesar»); que el clic llama a la búsqueda con el objeto; la estrella encendida y apagada; el exportador mezclando juego → `vigilar.json` (añadir, quitar, 0 → null); el plan saltándose los ocultos.

## Por validar en el juego

Que la búsqueda desde un clic de un marco nuestro funciona en Forever, que las pestañas caben en 380, que Cebos y Vaciadas se ven bien incrustadas y que la estrella no pisa el título del panel de precios.

## Decisiones mías, por repasar

- Ancho 380 y el orden de las pestañas.
- Abrir en Vigilados si hay alguno a su objetivo.
- Clic derecho para cambiar el objetivo.
- «Importar ruta» pasa a la pestaña Ruta.
