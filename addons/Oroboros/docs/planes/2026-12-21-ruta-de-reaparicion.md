# Ruta de reaparición (fase 13)

Aprobado el 21/12/2026. **Hecho fuera del juego; nada visto en el juego.**

**Para qué:** en un sitio con mucha competencia (Las Tierras Devastadas: 32-37 oro por hora, dos tercios de hierbas),
llegar a cada grupo de plantas y bichos cuando le toca volver a salir, antes que los demás, en vez de dar la vuelta a ojo.

## Lo que hay antes de diseñar

- `Farm.lua` cuenta nodos y muertes por subzona; no guarda ni dónde ni cuándo fue cada uno.
- `tools/gathermate.py` lee los mapas de GatherMate2 pero solo cuenta nodos por tipo: tira las coordenadas, que están en
  la clave de cada nodo (`x = clave // 1000000 / 10000`, `y = clave % 1000000 // 100 / 10000`).
- Las Tierras Devastadas (mapa 1419): 145 nodos de 3 hierbas. Juntando los que están a menos de 80 yardas salen 33
  grupos de 2 a 9 nodos; a 120 yardas, 19 grupos.
- GatherMate2 trae HereBeDragons-Pins, la biblioteca que pone marcas en el mapa y el minimapa.
- El juego no deja saber si un nodo está o no, ni lo que recogen otros.

## Objetivos y lo que no es

- **Sí:** grupos de puntos con lo que suele salir en cada uno, un temporizador por grupo, un tiempo de reaparición
  propuesto, y una ruta en el mapa y el minimapa que se recalcula sola.
- **No:** el punto exacto de cada planta, detectar a otros jugadores, compartir datos, ni nada que actúe por ti. Solo
  enseña información.
- **Sería un fracaso** que mandara a grupos vacíos más veces que la vuelta a ojo, o que hiciera falta tocar algo en
  cada nodo para que funcione.

## Enfoques

1. **Mapas de GatherMate2 afinados con lo recogido** (elegido). Hay ruta desde el primer minuto, también en zonas nuevas;
   lo propio corrige qué sale y cuánto tarda.
2. Solo lo recogido: sin dependencias, pero sin ruta las primeras pasadas, y con competencia se tarda en descubrir los
   puntos que se llevan otros.
3. Las subzonas del juego como grupos: ya existe, pero «Las Tierras Devastadas» entera es una sola subzona.

## Diseño

- **Apuntar** (`Farm.lua`). En cada nodo recogido y en cada criatura saqueada: mapa, posición del jugador, hora, qué era
  y qué dio. Se guardan los últimos 14 días en `OroborosDB.farm.picks`, con tope. Fuera de mazmorras; si el juego no da
  la posición, no se apunta.
- **Agrupar** (fuera del juego, `tools/oroboros_ruta.py`). Por mapa: los nodos de GatherMate2 y lo apuntado se juntan
  por cercanía (80 yardas). De cada grupo sale el centro, qué hierbas tiene, lo que vale una pasada a precio de hoy y su
  origen: solo GatherMate2, solo propio o los dos. Los grupos de bichos salen solo de lo apuntado, y solo entran las
  criaturas que valgan la pena por muerte (así los jabalíes entran o no según los números).
- **Reaparición propuesta.** Sin datos: un valor por defecto por tipo (hierba, criatura), marcado como supuesto. Con
  datos: el hueco más corto que se repite entre dos recogidas propias en el mismo grupo, que es el máximo real.
- **Orden base.** La vuelta más corta por todos los grupos (vecino más cercano y mejora por intercambio), para dibujarla.
- **Lo que llega al juego.** Un bloque nuevo en `Farmeo.lua` (`ruta`, por mapa) con los grupos, su valor, su tiempo y la
  vuelta. Lo lee `Oroboros/Ruta.lua`.
- **Temporizadores** (`Ruta.lua`). Cada grupo guarda cuándo se recogió por última vez. `/oro ruta vacio` (y un botón)
  marca el grupo donde estás como vacío ahora: es la manera de apuntar lo que se llevó otro.
- **Siguiente parada.** Cada grupo puntúa su valor por lo probable que es que esté (sube con el tiempo hasta su
  reaparición; un grupo sin tocar en la sesión cuenta como probable). Se elige el de mejor puntuación por segundo de
  viaje y se encadenan las 4 paradas siguientes. Se recalcula al recoger, al marcar vacío y cada pocos segundos.
- **Dibujo.** En el mapa grande: cada grupo con su tiempo, la vuelta base en línea fina y las paradas siguientes en línea
  gruesa. En el minimapa: marca hacia la siguiente parada. Colores: con datos propios, dorado; solo GatherMate2, gris;
  listo, borde verde. `/oro ruta` lo enciende y lo apaga.

## Decisiones mías (para corregir)

- Radio de 80 yardas, igual para hierbas y bichos.
- La posición apuntada es la del jugador al saquear, no la del nodo: con grupos basta.
- El minimapa usa HereBeDragons-Pins si está cargada; si no, solo hay mapa grande.
- Sirve igual para minería: no cuesta nada y el personaje la puede tener.
- «Óptima» es una buena ruta por puntuación y distancia, no la mejor demostrable.

## Pruebas y lo que queda para el juego

- Con pruebas: agrupar, asignar lo apuntado, reaparición propuesta, orden base, apuntar al saquear, temporizadores,
  puntuación y elección de la siguiente parada.
- Por validar en el juego: que el juego da la posición al saquear, que las marcas caen donde toca, el dibujo de líneas
  en el mapa, el minimapa, y que no hay tirones al recalcular.

## Cambios al construirlo

- **Viaje según la montura** (pedido al revisar el plan): el addon lee la velocidad que llevas montado y la recuerda por
  personaje; en tramos cortos compara con ir a pie.
- **Vacío automático:** llegar al centro de un grupo y marcharse sin recoger nada lo marca como vacío. El comando y el
  botón quedan para cuando no llegas al centro.
- **Hierbas y minerales en grupos aparte:** la cuenta tiene personajes con minería y la ruta mandaba al druida a las
  vetas. Cada personaje solo ve los grupos de sus profesiones.
- **Solo los mapas visitados o propuestos** van al juego, por tamaño.
- El detalle de cada regla, con sus números, está en `docs/farmeo.md` («Ruta de reaparición»).
