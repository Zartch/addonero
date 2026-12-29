# Oroboros — contexto para trabajar en local

Addon del proyecto Addonero (ver `../../CLAUDE.md`). Los comandos de abajo se ejecutan desde `addons/Oroboros/`.

Addon de subasta para **WoW Forever** + planificador de oro en Python. El usuario (Zartch) habla español; los textos del addon, de la página y de la documentación van en español.

Lee `README.md` (uso y funciones) y `docs/arquitectura.md` (decisiones y reglas) antes de cambiar nada.

## Estructura

- `Oroboros/` — el addon (Lua 5.1, API moderna de Midnight, interfaz 16001 de Forever; el TOC también lista 120105). Archivos: `Core`, `DB`, `Scanner`, `Professions`, `Ledger`, `Queue`, `UI`; muros y cebos en `Cebos.lua` (regla, listas, aviso al entrar, compra) y `CebosPanel.lua` (ventana `/oro cebos`); vaciadas en `VaciadasPanel.lua` (ventana `/oro vaciadas`: qué publicar, qué día y a qué hora; las reglas, en `PriceHistory.lua`).
- `tools/oroboros_export.py` — SavedVariables → SQLite/JSON (con `--auctionator`, añade los precios de Auctionator).
- `tools/auctionator_source.py` — lee `Auctionator.lua` (base en CBOR) y la mezcla en el SQLite.
- `tools/oroboros_archive.py` — añade los últimos 12 escaneos del juego a `work/archivo.sqlite` (permanente).
- `tools/oroboros_hours.py` — franjas horarias: lo que desaparece (total y barato) y el precio por franja.
- `tools/oroboros_watch.py` — vigilante: cuando el juego guarda Oroboros.lua, exporta, archiva y genera el plan y Resumen.lua (`--once` para una vez).
- `tools/oroboros_api.py` — subasta con la API oficial de Blizzard, sin entrar al juego (`docs/api-subasta-blizzard.md`, apartado 0): descarga cada hora las casas 111/114/117 (Alianza/Horda/Aguasnegras de nuestro grupo) con `If-Modified-Since`, guarda en el archivo (`api_houses`, `api_snaps`, `api_live`, `api_item_hour` 14 días, `api_band_week` acumulada al meter cada foto, `daily` con `src='api'`), estima vendidas/caducadas/canceladas por id de subasta, pide nombres (`static-forever-eu`) y calibra con el libro (`--calibrar`). Credenciales en `work/bnet.env` o `BNET_CLIENT_ID`/`BNET_CLIENT_SECRET`.
- `tools/oroboros_panel.py` — panel de escritorio: hilo de descarga cada hora + servidor en 127.0.0.1:8737 (página del plan con pestañas Inicio, Subasta, Ventas y Cebos, JSON en `/api/*`) + ventana de Edge en modo aplicación. Una sola copia (mutex).
- `tools/oroboros_cebos.py` — muros y cebos (`docs/cebos.md`): la regla (`detect`, `depth_floor`, `frequency`) y `snapshot()`, la foto de cebos por casa; la repite `Oroboros/Cebos.lua` con las mismas constantes. Lo usan el resumen (`OroborosResumen.cebos`), el plan (`depth_floor`) y la pestaña Cebos del panel (`/api/cebos`).
- `tools/oroboros_summary.py` — resumen de precios por objeto → `Oroboros/Resumen.lua` (ignorado en git), que lee el panel `Oroboros/PriceHistory.lua`.
- `tools/oroboros_plan.py` — planificador: rutas, transformaciones, qué aprender, inventario → `plan.html`.
- `tools/oroboros_farm.py` — dónde farmear (`docs/farmeo.md`): combina lo medido (`Oroboros/Farm.lua`) con la estimación de AzerothCore (`tools/azerothcore.py`, en `work/fuentes/`) y la recolección de GatherMate2 (`tools/gathermate.py`, `tools/gather_skill.json`); escribe la pestaña Farmear y `Oroboros/Farmeo.lua` (ignorado en git), que lee `Oroboros/FarmPanel.lua` (`/oro farmear`).
- `tools/oroboros_ruta.py` — ruta de reaparición (fase 13): junta por cercanía los nodos de GatherMate2 (`gathermate.load_points`) y lo apuntado en el juego (`farm.picks`, tabla `farm_picks`), y saca de cada grupo su valor, su reaparición y el orden de la vuelta; va en `Farmeo.lua` (bloque `ruta`) y lo lee `Oroboros/Ruta.lua` (`/oro ruta`).
- `Oroboros/RutaNodos.lua` — los nodos de cada parada de la ruta en el juego: contadores por nodo, expolio selectivo, lectura del minimapa, modo observación y nodos enlazados (25/12, final de `docs/farmeo.md`).
- `tools/oroboros_mapas.py` — pestaña Mapas del panel: editor de grupos y rutas de farmeo (unir, partir, mover, quitar, orden, zonas prohibidas y bajadas de un solo sentido). Guarda en `work/ruta_edits.json`, rehace la ruta con `work/ruta_base.json` (la deja el plan) y reescribe el bloque `ruta` de `Farmeo.lua`. Detalle al final de `docs/farmeo.md`.
- `tools/oroboros_cocina.py` — Maestro cocinero: lo que deja la cocina con 0 a 5 puntos del talento de legado; lo usan el plan (`plan["cocina"]`, con los puntos de `/oro cocinero`) y `Recetas.lua` (`cook`).
- `tools/oroboros_auditoria.py` — auditoría de planes: lo que se compra porque lo pedía el plan y lo que deja al venderlo (`plan["auditoria"]`, bloque «Planes hechos» de la Cartera). Tablas `trades` y `plans` del archivo.
- `tools/oroboros_eventos.py` — eventos que mueven precios: calendario (`events` de `catalog.json`), lo que subió cada objeto la última vez y lo que sube en las dos facciones a la vez (`plan["eventos"]`, pestaña Eventos).
- `tools/oroboros_noticias.py` — avisos de Blizzard sobre Forever (RSS, tabla `news`); los lee el panel y salen en Inicio. Cuando el usuario pida «mirar las novedades»: leerlos, investigar qué objetos mueven y apuntarlo en `events`, con su fuente.
- `tools/oroboros_vaciadas.py` — vaciadas (`docs/vaciadas.md`, fase 15): detecta cuándo se llevan lo barato y salta el mínimo, lo apunta en `api_drain` (permanente; lo llama `oroboros_api.note_drains` tras cada foto) y resume por objeto la orden de 24 h. Lo usan el bloque `vaciadas` de `Resumen.lua` (que lee `PriceHistory.lua`, `PH.DrainLines`), la pestaña Vaciadas del panel, Farmear y las ideas del plan (`Data.drains`).
- `tools/oroboros_ideas.py` — ideas de especulación y cartera.
- `tools/planner_ui.html` — plantilla de la página (el plan se incrusta en `/*__PLAN__*/null`).
- `tools/make_synthetic.py` — datos inventados para probar.
- `tools/catalog.json` — lo que el juego no da (valores de ejemplo).
- `tests/` — simulación de la API de WoW (`mock_wow.lua`) y pruebas (`run_tests.py`).

## Comandos

```
pip install lupa                      # una vez
python tests/run_tests.py             # debe acabar en "TODO OK"

python tools/make_synthetic.py --out work/Oroboros.lua
python tools/oroboros_export.py work/Oroboros.lua --sqlite work/oroboros.sqlite
python tools/oroboros_plan.py --db work/oroboros.sqlite --html work/plan.html --routes work/rutas --synthetic
```

Con datos reales: `python tools/oroboros_export.py --find "<carpeta WoW>" --sqlite work/oroboros.sqlite`.

Para probar el addon en el juego, enlaza la carpeta en vez de copiarla (así los cambios se ven con `/reload`):

- Windows (unión, sin administrador): `mklink /J "<WoW>\_forever_\Interface\AddOns\Oroboros" "<repo>\addons\Oroboros\Oroboros"`
- Instalación del usuario: `F:\World of Warcraft\_forever_\` (cliente 1.60.1, interfaz 16001).
- macOS/Linux: `ln -s <repo>/addons/Oroboros/Oroboros "<WoW>/<Forever>/Interface/AddOns/Oroboros"`

## Reglas que no se rompen

- **Un clic o una tecla por acción protegida** (comprar, publicar, fabricar). Nada de automatizarlo: es botting y hay baneo.
- El addon no tiene red ni escribe archivos: solo SavedVariables (se escriben en `/reload` o al salir).
- Los números los calcula código; un LLM solo explica o propone ideas.
- Nada que gane menos que farmear el mismo rato: cualquier propuesta nueva del plan pasa por `farm_value` (tiempo × ritmo de farmeo) y ordena por ganancia total, no por %. Los viajes cuentan su tiempo y su coste.
- Los objetivos de las ideas son escenarios, no predicciones: siempre con riesgo y stop.
- Cada cambio de lógica lleva su comprobación en `tests/run_tests.py`.
- Eventos o funciones del juego que puedan no existir en Forever: registrar con `ns.On` (ya usa `pcall`) o comprobar antes de llamar.
- La API de Blizzard solo lee. Las credenciales (`work/bnet.env`) y las fotos (`work/api/`) nunca van a git ni salen en mensajes o registros. Las pruebas no usan la red (cliente falso y fotos sintéticas).

## Estado

- Probado en el cliente real: carga del addon, interfaz 16001 y escaneo completo propio. El resto solo con la simulación y datos sintéticos.
- API de Blizzard y panel (24/11): probados con datos reales (descarga, archivo, plan, Resumen.lua y rutas del panel, sin la ventana). Pendiente: que la ventana de Edge se vea bien, que las «vendidas» sean ventas (la calibración del 24/11 pasó contando recolocaciones; desde el 25/11 pide además una rotación creíble de la casa, ver fase 8 de la hoja de ruta) y confirmar con un personaje de la Horda que su casa es la 114.
- Lo siguiente que hay que validar en el juego: lectura del banco (¿pestañas o clásico?), libro de compras (compra de equipo, facturas del correo), tooltip.
- Muros y cebos (12/12, `docs/cebos.md`), por validar en el juego: que la ventana se ve bien (la casilla `UICheckButtonTemplate` de «Este es mi banco» y los anchos de fila); que el aviso sale al entrar con el banco; que `C_Item.GetItemMaxStackSizeByID` existe en Forever (si no, todo se trata como apilable); que tras un escaneo completo la lista coincide con lo que se ve en la subasta; que la cola publica bajo el muro con un cebo delante; que no hay tirón al terminar el escaneo completo (`FromScan` recorre todo en un fotograma); el comportamiento en una subasta neutral (la ventana usa el mercado de la facción, el escaneo se guarda con el mercado neutral); y, en el panel de escritorio, que la pestaña Cebos se ve bien en la ventana de Edge. Solo probado con la simulación y con datos reales fuera del juego (la función del panel sobre el archivo real).
- Farmeo por visitas (16/12, final de `docs/farmeo.md`), por validar en el juego: que las visitas se abren y cierran al cambiar de zona, que `LOOT_READY` trae el origen del botín, el aviso al entrar en un sitio, que los nombres resueltos (`OroborosDB.farmPlaces`) caen donde están las criaturas, y los niveles de `tools/gather_skill.json`.
- Pasadas de mazmorra (19/12, `docs/farmeo.md`), por validar en el juego: que al salir se leen bolsas y dinero (sin valores secretos), el nombre de la mazmorra y que la entrada y la salida se detectan.
- Ruta de reaparición (21/12, fase 13 de la hoja de ruta), por validar en el juego: todo. Que `C_Map.GetPlayerMapPosition` da la posición al saquear y `C_Map.GetMapWorldSize` el tamaño del mapa; que los grupos caen donde están las plantas; el aviso en pantalla y su botón «Vacío»; puntos, tiempos y líneas en el mapa grande (un marco hijo del lienzo de `WorldMapFrame`); la ruta punteada del minimapa (con `HereBeDragons-Pins-2.0` de GatherMate2) y la flecha del aviso (`GetPlayerFacing`, que apunte bien y no al revés); que `GetUnitSpeed` da 11,2 con montura normal y 14 con la épica; y que el repaso cada 2 segundos no da tirones.
- Ruta, segunda tanda (22/12, final de `docs/farmeo.md`), por validar en el juego: las flechas y los aros del minimapa (los coloca Oroboros, sin HereBeDragons; `/oro ruta minimapa` dice por qué no sale nada), la flecha de la barra, el botón «Nodos» y la barra encogida con la ruta apagada, los textos y círculos del mapa grande, los grupos al momento (`Ruta.Live`), las formas (punto fijo, zona, racimo; la misma planta en 300 yardas como un solo nodo), el aprendizaje de expoliados y la horquilla de reaparición (3 a 15 minutos sin medir; el corte a media horquilla es una decisión por revisar), los tramos medidos entre recogidas y el loto negro como parada de paso. El jugador vio en el juego la barra y el mapa; el minimapa no salía con la biblioteca y se rehízo sin ella.
- Vigilados (23/12, `Vigilar.lua`, `watch_list` del plan, `vigilados` y `toast` del panel), por validar en el juego: el aviso al entrar, `/oro vigilar` con un enlace de objeto y que el aviso de Windows sale con el panel arrancado.
- Mapas de farmeo (23/12, final de `docs/farmeo.md`): probado con la simulación, con los datos reales fuera del juego y una captura de la pestaña. Por validar: usar el editor a mano (clics, arrastre, rueda), y en el juego que `lap`, `off` e `inc` se respetan tras un `/reload`.
- Rodeos en el juego, barra plegable y `/oro ruta mirar` (24/12, final de `docs/farmeo.md`), por validar en el juego: que la línea y la flecha siguen el rodeo de las zonas, el botón «–» de la barra, y la lectura del minimapa (`Mirar.lua`, repuesta; el jugador dice que acierta a ratos: mirar `OroborosDB.mirar` en sus SavedVariables antes de hacerla automática).
- Nodos, observación y barrido (25/12, final de `docs/farmeo.md`): `find_nodes` sustituye a la regla de las 300 yardas; `Oroboros/RutaNodos.lua` lleva los contadores por nodo, el expolio selectivo, lo que lee el minimapa (`Mirar.Auto`, encendida por defecto), el modo observación (`/oro ruta observar`), los nodos enlazados y lo de recoger primero la planta más cara a la vista; el planificador calcula el punto de barrido de cada parada (`sweep`), los enlaces (`find_links`) y la reaparición aprendida (`learn_resp`, `work/ruta_params.json`) con lo observado (`farm.obs`, tabla `farm_obs`). Probado con la simulación y con los datos reales fuera del juego. Por validar en el juego: todo. Lo más dudoso: que la lectura automática acierte y no moleste (el minimapa parpadea al leer), que «no hay nada» dentro del alcance sea fiable, que `GetMouseFoci` diga bien si el ratón está sobre el mundo, la velocidad en forma de viaje (`GetShapeshiftForm`), y que el punto de barrido deje ver la parada entera.
- Lo que faltaba de los nodos (25/12, segunda tanda, final de `docs/farmeo.md`): botón «Observar» en la barra, lista para elegir el nodo cuando hay varios a la vista, corregir lo observado en la pestaña Mapas (`edit_obs`, `obs` de las ediciones) y parámetros por mapa (`params` de las ediciones, `PARAM_LIMITS`; el radio de nodo solo se encoge solo, `learn_node`). Probado con la simulación y con datos reales fuera del juego. Por validar: en el juego, que el botón cabe en la barra (576 de ancho) y que la lista de nodos se ve y se pulsa bien; en el panel, usar a mano las dos tablas nuevas de Mapas (solo se comprobó que el JavaScript no tiene errores y que el servidor da los datos).
- PathLab (24/12, final de `docs/farmeo.md`), por validar en el juego: que con PathLab cargado la siguiente parada sale como destino suyo, que la flecha de la barra sigue su camino (`UnitPosition` y sus puntos: x norte, y oeste) y que no pisa un destino puesto a mano.
- Rendimiento del panel (24/12): `Memo` en `oroboros_panel.py` guarda las cuentas lentas de Inicio, Ventas y Cebos hasta la siguiente foto y un hilo las deja hechas; `_Poly` en `oroboros_ruta.py` acelera los cortes con zonas. Medido con datos reales: Cebos de 17 s a instantáneo, Inicio de 6 s a 0,1 s, un mapa de 9 s a 1,6 s.
- Modo vuelta (22/12, final de `docs/farmeo.md`), por validar en el juego: todo. Que el circuito tiene sentido sobre el terreno, que la flecha sigue la vuelta, el botón «Revés», el aviso de tres paradas vacías, lo que dice `/oro ruta vuelta` tras dos o tres vueltas y la tercera línea de la barra (ritmo de la visita).
- Destellos (21/12, `Oroboros/Destellos.lua`, `/oro destellos`), por validar en el juego: que el icono de la placa de `softinteract` trae «herb» o «mine» en su textura o atlas, que los destellos se ven sobre el nodo, que los cuatro ajustes (`softTargetInteract`, `SoftTargetIconGameObject`, `SoftTargetInteractArc`, `SoftTargetInteractRange`) se aceptan y se devuelven, y que no aparece ningún marco sobre las placas de los enemigos.
- Vaciadas (29/12, fase 15, `docs/vaciadas.md`): detección (`api_drain`), líneas en el panel de precios del juego, pestaña Vaciadas del panel (`/api/vaciadas`), extra en Farmear (`drain` de cada zona y mapa) e idea «Vaciada» del plan (`detect_drain`). Hecho con la simulación y con los datos reales fuera del juego (encuentra las de gromsanguina del 20, 27 y 28/12). Por validar: en el juego, que las líneas caben en el panel de precios y que «Vaciada en curso» sale con el precio en vivo; en la ventana del panel, la pestaña y la línea de Farmear. Los umbrales se decidieron sin Zartch (lista al final del documento).
- Maestro cocinero (17/12), por validar en el juego: la línea nueva del panel de recetas y si el talento vale para lo que no es comida (`NOT_FOOD` en `oroboros_cocina.py`).

## Fuente de precios: Auctionator (hecho, sin probar en el juego)

El usuario usa **Auctionator** con su escaneo completo activado. Detalle y referencias a su código en `docs/fuentes-de-precios.md`.

- En el juego: si Auctionator hace el escaneo completo, `Scanner.FullScan` no llama a `ReplicateItems`; Oroboros lee su resultado al llegar `REPLICATE_ITEM_LIST_UPDATE` (lectura pasiva). `/oro scan forzar` lanza el propio.
- Fuera del juego: `oroboros_export.py --auctionator` mezcla su base (precio, histórico de 21 días y cantidad). Gana Oroboros si tiene dato del mismo día.
- Sin profundidad real, el planificador la estima y no da confianza alta (`stats()["depth_est"]`).

Comprobado en el cliente real (18/11/2026): el addon carga con interfaz 16001 (cliente 1.60.1.70959) y el escaneo completo propio guarda ~6900 objetos con profundidad. `/oro cliente` dio: reino interno `CAMWOWEU5Realm5PvE`, nombres regionales `true`, `GetRegionalRulesetName()` = `nil`, sin reinos conectados. Clave de mercado actual: `CAMWOWEU5Realm5PvE-<Facción>` (se mantiene).

Por validar en el juego: la lectura pasiva con el escaneo completo de Auctionator (el usuario no lo tiene activado; escanea con Oroboros); duraciones de publicación (Auctionator usa 2/8/24 h en Forever, `postDuration` asume 12/24/48 h).

Goblinomics (instalado) es contabilidad y patrimonio sobre precios de TSM/Auctionator: no escanea, no ejecuta acciones ni planifica. Se solapa con el libro de compras e inventario de Oroboros, no con el escaneo, la cola ni el planificador.

## Siguiente trabajo: hoja de ruta por fases

**Lee primero `docs/hoja-de-ruta.md`.** Ahí está qué esperamos de cada fase (modelo de datos, seguimiento de precios al estilo Camel, automatización, cálculos y, desde el 24/11, las fases 5 a 8 del repaso de las maneras de ganar oro: están hechas fuera del juego; cada una lista lo que queda por comprobar) y en qué estado está; el detalle técnico está en `docs/modelo-y-seguimiento.md`. Se trabaja una fase cada vez: plan en `docs/planes/`, ejecución con pruebas y commits, y al acabar se actualiza el estado en la hoja de ruta.

Otros pendientes: ver `docs/arquitectura.md`, sección Pendiente.
