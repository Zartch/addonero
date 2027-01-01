# Dónde farmear para vender en la subasta

Diseño del 20/11/2026. Estado: **aprobado y construido el 20/11** (falta probarlo en el juego; ver «Cambios al construirlo» al final). Enfoque elegido por el usuario (ajustado el 20/11): **la base es lo que mide el addon**; AzerothCore es solo una **estimación inicial** para proponer sitios donde aún no se ha farmeado, y la recolección sale de GatherMate2 (datos de Forever). Se calcula fuera del juego.

## Para qué

El usuario quiere que Oroboros **proponga dónde ir a farmear** para vender en la subasta, también en sitios donde aún no ha estado. Condiciones:
- criaturas de **mundo abierto**;
- **sin grupos de élites**;
- según el **nivel** del personaje.

Se calcula **fuera del juego**, como el plan. Dentro solo entra un resumen pequeño, para no alargar la carga ni el `/reload`.

## Lo que hay (comprobado el 20/11)

- El juego **no da a los addons tablas de botín**. Lo que sí ve un addon mientras se juega: cada muerte, el botín al despojar (y de qué criatura sale), el nivel y la clasificación de la criatura que tienes como objetivo, y la zona.
- **AzerothCore** (servidor de código abierto de WotLK, licencia AGPL-3.0) publica la base de datos del mundo clásico. Las tablas necesarias pesan unos 45 MB y se descargan de GitHub:
  - `creature_template`: `entry`, `name`, `minlevel`, `maxlevel`, `rank` (0 normal, 1 élite, 2 élite rara, 3 jefe, 4 rara), `type`, `unit_flags`, `lootid`, `skinloot`, `mingold`, `maxgold`;
  - `creature`: cada aparición, con `id1`, `map`, `zoneId`, `areaId` y `spawntimesecs`;
  - `creature_loot_template`, `reference_loot_template`, `skinning_loot_template`;
  - `item_template`: `SellPrice`, `Quality`, `Bonding` y si es de misión.
- **Los números de objeto de Forever coinciden con los clásicos** (comprobado con pociones, hierbas y paños). Los de criatura, previsiblemente también.
- **Pero el botín de Forever no es el clásico** (comprobado el 20/11 en otra sesión, al estudiar un addon de equipo): casi la mitad del equipo es nuevo (números de objeto ≥ 250000), y el botín de los objetos antiguos cambió de criaturas y de porcentajes. Por eso AzerothCore solo vale como **aproximación para materiales** (paño, cuero, carne, polvos, objetos grises de vendedor y oro suelto), no para equipo.
- Otras fuentes de Forever, por si hacen falta más adelante: **Pro Item Forever** (instalado, sin licencia: 866 objetos con origen y porcentaje, centrado en equipo; se puede leer del disco, no copiar) y foreverchanges.pro (no permite copiar en bloque). Quedan fuera de este diseño.
- **GatherMate2_Data/Forever** (instalado; 629 KB): nodos de hierbas (~14 650), minerales, pesca y tesoros, con la forma `[uiMapID] = { [coordenada] = tipoDeNodo }`.
- Precios: el archivo (`daily`) y el precio de vendedor (`items.vendor_sell` o, si falta, `item_template.SellPrice`).

## Objetivos

- Para cada personaje: las **mejores zonas** para su nivel, con oro por hora estimado, las criaturas que matar y lo que sueltan que más vale.
- Lo mismo para **recolectar** (hierbas, minerales, pesca), según las profesiones del personaje.
- **Lo medido manda**: donde el usuario ya ha farmeado, la cifra es la suya (lo que le cayó y a qué ritmo). La estimación de AzerothCore solo sirve para **proponer sitios por explorar**, marcada como «estimación inicial (aproximada)».
- Verlo en la página del plan (pestaña **Farmear**) y en el juego (`/oro farmear` y un aviso al entrar en una zona).

## Fuera de alcance

- Rutas, flechas o navegación por el mapa.
- Mazmorras, bandas, criaturas élite, élites raras y jefes.
- Zonas exclusivas de Forever que no están en AzerothCore: solo aparecen si el usuario ya ha farmeado allí (medido) o si son de recolección (GatherMate2 sí las tiene).
- Cualquier automatización del farmeo. Es botting.

## Lo que sería un fracaso

- Dar cifras que parezcan exactas sin serlo. Cada zona lleva su **origen** (estimado o medido) y su **confianza**, y el oro por hora se muestra como un rango.
- Proponer farmear cosas que el mercado no absorbe: 300 paños por hora no se venden a su precio si se venden 40 al día.
- Alargar la carga del juego: el archivo para el juego ocupa como mucho ~50 KB.
- Subir a git los datos de AzerothCore o datos reales del usuario.

## Enfoques considerados

| Enfoque | Decisión |
|---|---|
| **Medición propia como base + AzerothCore como estimación inicial de materiales + GatherMate2** | **Elegido por el usuario** (ajustado el 20/11: antes AzerothCore era la base y lo medido la corrección) |
| Solo medición propia (exacta, pero no propone sitios nuevos) | Descartado como única fuente: no propondría dónde ir por primera vez |
| AzerothCore como base | Descartado: el botín de Forever cambió y las cifras serían engañosas |
| Wowhead (tiene datos de Forever) | Descartado: sus condiciones no permiten copiarlos |
| Cargar la base de botín dentro del juego | Descartado: decenas de MB y cargas lentas |

## Diseño

**Orden de construcción**: primero la medición en el juego (sección 5), que da valor desde el primer día y es la base de todo. Después la estimación inicial (secciones 1 a 3) y la recolección (4). Por último el resultado (6).

### 1. Fuentes (fuera del juego, `tools/oroboros_farm.py`)

- `--descargar`: baja las seis tablas de AzerothCore a `work/fuentes/azerothcore/` (ignorado en git), con la fecha en un archivo. Fuente: repositorio `azerothcore/azerothcore-wotlk`, rama `master`, `data/sql/base/db_world/<tabla>.sql` (comprobado el 20/11: se descargan; unos 45 MB). Las tablas `*_dbc` de ese repositorio (zonas, facciones) son solo correcciones parciales, así que no sirven. Solo se descarga cuando no están o con `--descargar` explícito; el vigilante nunca descarga.
- Lector de los volcados SQL (`INSERT INTO ... VALUES (...)`) que extrae solo las columnas necesarias.
- Lector de GatherMate2_Data/Forever desde la carpeta de WoW (`find` como ProfessionDB).

### 2. Valor de una criatura

- **Candidatas** (sin tabla de facciones no se puede saber «hostil» con exactitud; filtro aproximado que corrige lo medido):
  - sin servicios (`npcflag = 0`: deja fuera vendedores, instructores, posaderos…);
  - sueltan botín u oro (`lootid > 0` o `maxgold > 0`);
  - fuera de las seis capitales (`zoneId` 1519 Ventormenta, 1537 Forjaz, 1657 Darnassus, 1637 Orgrimmar, 1638 Cima del Trueno, 1497 Entrañas);
  - `rank = 0`;
  - no son alimañas (`type` 8);
  - no tienen las marcas de «no atacable» ni «no seleccionable» en `unit_flags`;
  - aparecen en los continentes de mundo abierto (`map` 0 o 1).
- **Grupos de élites**: en cada subzona (`areaId`), si al menos el 30 % de las apariciones que pasan el filtro anterior (sin contar el `rank`) son élites, la subzona se marca «zona de élites» y sus criaturas normales se descartan.
- **Valor por muerte** = oro medio ((mingold + maxgold) / 2) + Σ (probabilidad × cantidad media × valor unitario).
  - Las referencias (`reference_loot_template`) se expanden.
  - En un grupo de botín (`groupid > 0`) cae como mucho uno: los objetos con probabilidad explícita la usan, y los que tienen 0 se reparten lo que queda a partes iguales.
  - Se excluyen los objetos de misión (`QuestRequired`) y los ligados al recogerlos que no se venden al vendedor.
- **Qué cuenta la estimación inicial**: solo materiales y objetos de vendedor, porque el botín de equipo de Forever cambió. En concreto: oro suelto; objetos de clase «artículos de comercio» (`class` 7), consumibles (`class` 0) y componentes (`class` 5), y objetos grises (`Quality` 0) a precio de vendedor. El equipo (armas y armaduras, `class` 2 y 4) **no se estima**: aparece como «equipo: sin estimar» hasta que se mide.
- **Valor unitario**: mediana de 7 días del valor de mercado **del mercado del personaje** (el mismo criterio que el plan) si el objeto se vende en la subasta; si no, el precio de vendedor.
- **Versión del mundo**: Forever es 1–60 y solo los continentes clásicos (mapas 0 y 1). AzerothCore es la base de WotLK (3.3.5): algún porcentaje de botín difiere del de Vanilla. Se acepta como **estimación de partida**; lo medido la corrige. Una base más fiel a Vanilla (VMaNGOS) se distribuye en 7z, que la biblioteca estándar de Python no abre: queda como mejora futura.
- **Saturación**: si lo que caería en una hora supera lo que la subasta vende en un día (`vol`), lo que pasa de esa cantidad vale el precio de vendedor. La zona lo avisa.
- **Desuello**: si el personaje tiene Desuello y la criatura tiene `skinloot`, se suma su valor (mismo cálculo).

### 3. Ritmo y nivel

- **Criaturas por hora** (suposición, se corrige con lo medido): 40 por hora a tu mismo nivel, +10 % por cada nivel por debajo (como mucho ×2). Tope: apariciones × 3600 / `spawntimesecs` × 0,5 (no te las encuentras todas).
- **Nivel**: criaturas con `maxlevel` ≤ nivel del personaje + 1 y `minlevel` ≥ nivel − 12.
- **Oro por hora de una subzona** = Σ (criaturas por hora × valor por muerte), repartiendo el ritmo según el peso de las apariciones de cada criatura en la subzona. Se da como rango: el de la estimación ±30 % y, si está medido, el de lo medido.

### 4. Recolección

- Por mapa: número de nodos de cada tipo y valor del objeto que dan (hierba, mineral, pez).
- **Nodos por hora** (suposición): 30 por hora en un mapa con nodos densos. Se corrige con lo medido.
- Solo con las profesiones del personaje.
- **Nivel de profesión**: el que pide cada tipo de nodo, si GatherMate2 o ProfessionDB lo traen. Si no, «nivel sin comprobar», como en «qué aprender».

### 5. Medición en el juego (`Oroboros/Farm.lua`)

- Cuenta una muerte por cada cadáver de criatura que despojas (cambiado el 20/11: el registro de combate, `COMBAT_LOG_EVENT_UNFILTERED`, es una acción prohibida para los addons en la API de Midnight y el juego bloqueaba Oroboros). Lo que no suelta nada no cuenta.
- Apunta el botín al despojar: con `LOOT_OPENED`, recoge `GetLootSourceInfo` (de qué criatura sale cada objeto), objetos, cantidades y dinero.
- Cuando tienes una criatura como objetivo, guarda su nivel y su clasificación (`UnitClassification`).
- Calcula el tiempo activo: suma de los huecos entre muertes seguidas de menos de 2 minutos.
- Guarda **sumas por criatura y subzona** en `OroborosDB.farm`: muertes, botín, cobre, segundos activos, nivel y clasificación. Pocos KB.
- **Qué subzona es**: el juego da el nombre de la subzona (`GetSubZoneText`) y el mapa (`C_Map.GetBestMapForUnit`), no el `areaId`. El addon traduce a su nombre en español cada `areaId` de `Farmeo.lua` (`C_Map.GetAreaInfo`), los compara con la subzona actual y guarda esa tabla `areaId → nombre` en `OroborosDB.farmAreas`. Lo medido se guarda con el `areaId` que coincide, o con el nombre si no coincide ninguno. El exportador empareja estimado y medido con esa tabla.
- **«Medido»** = oro recogido + botín valorado a los precios de hoy (como hace Goblinomics), no lo cobrado al vender.
- Recolección: nodos recogidos y objetos (los hechizos de recolección, `UNIT_SPELLCAST_SUCCEEDED` y el botín).
- **Tiempo de recolección (28/11):** un solo reloj para muertes y nodos; el hueco hasta un nodo cuenta para la recolección si es de menos de 3 minutos (hasta una muerte, 2). Así el ritmo de farmeo del plan incluye las plantas sin contar dos veces el mismo rato. Los nodos de antes no tienen tiempo: cuentan lo que suele costar un nodo (si no hay ninguno con tiempo, no cuentan).
- **Sesión (28/11):** además del tiempo activo, cada criatura y cada recolección guardan `span`, los huecos de hasta 10 minutos (descansos, moverse entre grupos). El ritmo del plan usa la parte activa de la sesión para amortizar esos ratos y suma 10 minutos por hora de viajes a vender.
- **Donde ya has farmeado (28/11), por zona:** «Cuando pasaste por <zona> ganaste X en Y activos: Z/h contando descansos y viajes a vender» y, dentro, cada criatura con todas sus subzonas juntas (muertes, por muerte, ganado, oro por hora, lo que más soltó) y lo recogido. Lo que va a `Farmeo.lua` sigue siendo por subzona.
- El exportador lo pasa al archivo (tablas `farm_obs`).
- **Lo medido manda**:
  - con **30 muertes o más** de una criatura en una subzona, su valor por muerte y su ritmo son los medidos, sin mezclar;
  - con menos, se mezcla: peso de lo medido = muertes / 30, y el resto, la estimación inicial. Si no hay estimación (criatura de Forever que no está en AzerothCore), cuenta solo lo medido y la confianza baja;
  - el equipo que suelte se valora a partir de lo medido (precio de la subasta de cada pieza, o de vendedor), como cualquier otro objeto.
- **Confianza**:
  - **alta**: medido con ≥ 30 muertes y ≥ 20 minutos activos;
  - **media**: con medición parcial;
  - **baja**: solo estimación inicial.

### 6. Resultado

- **Pestaña «Farmear»** en la página del plan, para cada personaje, en tres bloques:
  - **«Donde ya has farmeado»**, con lo medido: oro por hora real, muertes, tiempo y lo que más te dejó;
  - **«Por explorar»**, las 10 mejores subzonas de la estimación inicial, marcadas «aproximado: solo materiales»;
  - **«Recolección»**, las 5 mejores.
  - Oro por hora (rango) y nivel de las criaturas.
  - Qué matar, con sus 3 objetos más valiosos.
  - Aviso de saturación.
  - Origen (estimado o medido) y confianza.
- **En el juego**: `tools/oroboros_farm.py` escribe `Oroboros/Farmeo.lua` (ignorado en git) con las 15 mejores subzonas por tramo de 5 niveles y los ids de zona.
  - `/oro farmear` abre un panel con el estilo actual: primero las medidas y después las «por explorar», para el nivel del personaje.
  - Al entrar en una subzona de la lista, una línea en el chat: «Farmeo aquí: ≈ X/h (estimado)».
  - Los nombres de zona se resuelven en el juego (`C_Map.GetAreaInfo`, `C_Map.GetMapInfo`), y el addon guarda una caché de esos nombres para que la página los muestre en español.
- El vigilante regenera `Farmeo.lua` junto al plan cuando ya hay fuentes descargadas.

## Restricciones

- Python solo con biblioteca estándar. Lua 5.1, interfaz 16001, todo en `ns`.
- Los datos de AzerothCore no se suben al repositorio: se descargan a `work/`.
- Cada parte, con pruebas en `tests/run_tests.py`, usando volcados de AzerothCore y nodos de GatherMate2 en miniatura escritos por la prueba.

## Cambios al construirlo (20/11)

- **Cuadrículas en vez de subzonas.** En los volcados reales de AzerothCore, `creature.zoneId` y `areaId` vienen a 0. Las criaturas se agrupan en cuadrículas de 400 m del continente (`CELL`), por su posición. Una cuadrícula con ≥ 20 % de PNJ con servicios (`npcflag` ≠ 0) se considera ciudad o campamento y queda fuera (`CITY_SHARE`). La regla de capitales se mantiene, pero con zona 0 no hace nada.
- **Nombres resueltos en el juego.** En lugar de `C_Map.GetAreaInfo` por `areaId`, `FarmPanel.lua` traduce la posición media de cada cuadrícula con `C_Map.GetMapPosFromWorldPos` y guarda la zona y las coordenadas en `OroborosDB.farmPlaces`; los mapas de la recolección van a `farmMaps`. El orden x/y que espera el juego se calibra con la posición del jugador (`UnitPosition` frente a `C_Map.GetPlayerMapPosition`). Se supone que (`position_x`, `position_y`) de AzerothCore son los dos primeros valores de `UnitPosition`. El exportador guarda los nombres en `meta` del archivo y la página los usa.
- **Aviso al entrar:** el addon compara la cuadrícula del jugador con las de su tramo de nivel y, para lo medido, la subzona. Salta con los eventos de cambio de zona y de subzona.
- **Lo medido se empareja por criatura**, sumando todas sus subzonas. La combinación es W × medido + (1 − W) × estimado, donde W es la media de min(1, muertes/30) ponderada por las apariciones. «Medido» usa el oro y los objetos que soltaron, al ritmo de muertes estimado. Lo medido por subzona se muestra aparte («Donde ya has farmeado»), con su oro por hora real.
- **Recolección:** el botín de cada tipo de nodo sale de los nodos de AzerothCore con el mismo nombre (`gameobject_template` tipo 3 → `gameobject_loot_template`). Todos los nodos de Forever lo tienen. Ni GatherMate2 ni ProfessionDB dan el nivel de profesión, así que va en `tools/gather_skill.json`, con niveles del clásico sin comprobar en Forever. El Loto negro está marcado como raro: GatherMate2 guarda cada punto donde ha salido, pero solo aparece en uno de vez en cuando, y sin esto inflaba el oro por hora a más de 100 de oro. En Forever en español, Herboristería se llama «Botánica».
- **`Farmeo.lua`:**
  - las 15 mejores cuadrículas de cada tramo de 5 niveles (0 a 60);
  - la recolección, por tramos de 25 de nivel de profesión;
  - lo medido.

  Con los datos reales ocupa unos 40 KB. Generarlo, con el plan, tarda unos 20 s.

## Decisiones del constructor (propuestas)

- Las cifras de ritmo de la estimación inicial (40/h, +10 % por nivel, ×0,5 de apariciones, 30 nodos/h), el 30 % para «zona de élites», el margen de nivel (+1 / −12), las 30 muertes y 20 minutos para fiarse de lo medido, y las clases de objeto que entran en la estimación. Van como constantes con nombre y se documentan.
- Tablas exactas de `farm_obs` en el archivo y formato compacto de `Farmeo.lua`.
- Diseño visual del panel `/oro farmear`, con el estilo actual.

## Visitas con entrada y salida (16/12)

Sustituye al reloj de la sección 5 (tiempo activo, `span`, huecos entre botines), a `measured_places` y a la tabla por tiempo activo.

**Qué fallaba.** El tiempo se apuntaba entre un botín y el siguiente, y solo si el hueco era de menos de 2 minutos (3 para plantas). De 384 muertes, 216 tenían 0 segundos, y los 8 nodos de Monte Hyjal, casi todos sin tiempo. A lo que no tenía tiempo se le suponía una media, y luego todo se dividía por un factor global de descansos. Además, `/oro farmear` no contaba las plantas y la página sí.

**Cómo se mide ahora** (`Oroboros/Farm.lua`, `OroborosDB.farm.visits`):
- Al entrar en una zona se apunta la hora y al salir, otra. Entre medias, el tiempo se reparte por subzona. Cuenta todo: matar, recoger, descansar y moverse.
- No cuenta el rato ausente (AFK). Una visita sin botín (ciudad, de paso) no se guarda. Las mazmorras se miden de otra forma (apartado siguiente).
- Volver a la misma zona antes de 5 minutos, o un `/reload`, sigue la misma visita.
- El botín se lee en `LOOT_READY` y en `LOOT_OPENED` (los addons de botín rápido vacían los huecos entre los dos), y solo se suma lo que no estaba contado. Si el mismo objeto viene en dos huecos, se juntan.
- El juego guarda las últimas 150 visitas; el archivo, todas (`farm_visits`).

**Cómo se calcula:** oro por hora = todo lo que cayó (oro, botín, plantas y minerales) entre el tiempo de la visita. Por zona y por subzona, cada una con su tiempo.
- Se guardan **cantidades**, no precios: se valora siempre al precio de hoy (el valor de mercado, la media del 15 % más barato, que no se deja engañar por un cebo como el mínimo). Así se comparan visitas de días distintos. Lo gris y lo que no tiene precio en la subasta vale lo que da el vendedor.
- Con menos de 5 minutos no hay oro por hora. Confianza: baja con menos de 30 minutos, alta con 2 horas.
- El ritmo del plan (`farm_rate`) es lo mismo con todas las zonas, menos 10 minutos por hora de viajes a vender.

**Lo anterior al 16/12** (`farm.mobs`, `farm.gather`) ya no se toca. Sale en filas aparte, «antes del 16/12, aproximado», con el tiempo que se llegó a medir y siempre de confianza baja.

**La página y `/oro farmear` enseñan lo mismo.** `Farmeo.lua` lleva las filas de la página: zonas, subzonas, últimas visitas y, por personaje, «por explorar» y «recolección» (los tramos de nivel quedan para un personaje nuevo o que ha subido de nivel). El juego añade delante «De esta sesión»: las visitas que aún no han llegado a la página, valoradas con sus propios precios.

**El lanzador** procesa al arrancar la sesión anterior si quedó pendiente (juego cerrado sin lanzador ni panel).

Por validar en el juego: que `LOOT_READY` trae el origen del botín en Forever, que las visitas se abren y cierran bien al volar y con piedra de hogar, y que `UnitIsAFK` funciona.

## Pasadas de mazmorra (19/12)

Dentro de una instancia el juego oculta de qué criatura sale cada cosa (valores secretos), así que no se lee el botín. Una pasada es una visita con `inst = true` y zona «Nombre (mazmorra)»:
- El tiempo va de la entrada a la salida. Un `/reload` dentro sigue la misma pasada.
- El botín es lo que hay de más en bolsas y dinero al salir, respecto a la última foto tomada fuera. Lo gastado dentro (pociones, agua) no resta, y lo que vendas o compres fuera antes de entrar no cuenta.
- Cada pasada es una visita. Reiniciar la mazmorra (`ResetInstances`, se apunta en `farm.instReset`) o tardar más de 30 minutos en volver empieza otra. Salir y volver a entrar sin reiniciarla (morir, vaciar bolsas) sigue la misma, y ese rato de fuera también cuenta.
- Asomarse menos de un minuto sin botín no se guarda. Si al salir no se pueden leer las bolsas, queda solo el tiempo y se avisa en el chat.
- Al salir, el chat dice los minutos de la pasada y lo que deja.

En la página y en `/oro farmear` sale como una zona más. Como no hay muertes ni nodos, su valor va en la columna de lo recogido. El equipo se valora como el resto: precio de subasta si lo tiene y, si no, el del vendedor.

Por validar en el juego: que `GetMoney` y la lectura de bolsas no son valores secretos al salir, que `GetInstanceInfo` da el nombre dentro, que la entrada y la salida llegan con `PLAYER_ENTERING_WORLD`, y que reiniciar desde el menú del retrato pasa por `ResetInstances`. No cuenta la reparación ni lo que gastes en agua.

## Ruta de reaparición (21/12)

Para sitios con competencia: en vez de dar la vuelta a ojo, ir a cada grupo de plantas y bichos cuando le toca volver a salir. Diseño en `docs/planes/2026-12-21-ruta-de-reaparicion.md`.

- **Apuntes** (`Farm.lua`, `farm.picks`). Cada nodo recogido y cada criatura saqueada deja mapa, posición del jugador (de 0 a 1), hora, qué era y qué dio. Se guardan 14 días, 3.000 como mucho, y van a la tabla `farm_picks` del archivo. Sin posición no se apunta.
- **Grupos** (`tools/oroboros_ruta.py`). Los nodos de GatherMate2 y los apuntes a menos de 80 yardas forman un grupo. Hierbas y minerales van en grupos aparte, y un apunte es de la profesión del nodo conocido más cercano. Los grupos de criaturas salen solo de los apuntes, y solo con las que por muerte dan lo que el ritmo de farmeo en un minuto.
- **Valor de una pasada.** Con apuntes: lo recogido en el grupo entre el número de pasadas (recogidas a menos de 4 minutos son la misma). Sin apuntes: lo que da un nodo de ese tipo según AzerothCore, por los nodos que suele haber a la vez (el 30 %, o lo que salga de los grupos con datos).
- **Reaparición.** Cada hueco entre dos pasadas propias con botín es un máximo; se propone el segundo más corto, con tres huecos como mínimo. Si no, la mediana del mapa, y si tampoco, 10 minutos los nodos y 6 las criaturas. En el mapa, un tiempo supuesto lleva «~» delante.
- **Tamaño del mapa.** El addon guarda el del juego (`farm.mapSize`). Mientras no lo haya, se supone una zona de 3.500 por 2.333 yardas.
- **En el juego** (`Ruta.lua`, `/oro ruta`). Cada grupo guarda la hora de la última recogida. El juego no deja leer los puntos del rastreo del minimapa (lo confirman Gather Radar, FarmMap y NodeSight en Forever), pero el jugador los ve: pasar a 80 yardas del centro de un grupo (`/oro ruta alcance <yardas>`) y alejarse 30 más sin recoger nada lo marca como vacío, sin llegar al nodo. Puede haber varios grupos a la vista a la vez; `/oro ruta vacio` y el botón «Vacío» hacen lo mismo a mano. Las marcas duran 2 horas y sobreviven a un `/reload`.
- **Siguiente parada.** Cada grupo puntúa su valor por la probabilidad de que esté (sube de 0 a 1 hasta su reaparición; 0,6 si no se ha tocado) entre los segundos de viaje y de parada. Se encadenan 5. Se recalcula al recoger, al marcar vacío y cada 2 segundos.
- **Viaje.** A pie (7 yardas por segundo) o montando (3 segundos más la distancia a la velocidad que el addon te ha visto montado; hasta entonces, 11,2), lo que sea más rápido.
- **Dibujo.** Aviso movible con la parada, la distancia, el tiempo y la probabilidad. En el mapa grande: grupos en dorado si tienen datos tuyos y en gris si solo son de GatherMate2, borde verde si ya toca, el tiempo que falta, la vuelta base en línea fina y las paradas siguientes en línea gruesa. En el minimapa (desde el 21/12 por la tarde), la ruta punteada desde donde estás por las 5 paradas siguientes, con un punto cada 30 yardas y una marca en cada parada; la primera, verde, se queda en el borde si está lejos. El aviso lleva una flecha que apunta a la siguiente parada según hacia dónde miras (`GetPlayerFacing`) y se mueve 10 veces por segundo.

Cambios al construirlo: el vacío automático al pasar por un grupo sin recoger (para no tener que tocar nada), hierbas y minerales en grupos aparte, y solo van al juego los mapas visitados o propuestos (con todos, `Farmeo.lua` pesaba medio mega; así, unos 350 KB). La vuelta base mezcla hierbas y minerales: a quien solo tiene una profesión se le dibuja saltando los grupos que no le sirven.

## Destellos (21/12)

`/oro destellos` hace brillar la planta o la veta que tienes al lado, para no pasártela. Sustituye a NodeSight, Nodeworthy y NodeRadar, que hacían lo mismo y se solapaban.

- El juego elige solo el objeto más cercano con el que puedes interactuar (`softinteract`) y le pone una placa con su icono. Si el icono es de recoger hierbas o de picar, y el personaje tiene esa profesión, se dibujan cinco destellos sobre la placa: verdes para hierbas, dorados para vetas.
- Límites del juego: un solo objeto a la vez, y las plantas no se eligen a más de unas 15 yardas, se ponga el alcance que se ponga.
- Hace falta cambiar cuatro ajustes de la tecla de interacción. Se guardan los que había (`OroborosDB.destellos.saved`) y se devuelven al apagar, salvo el que el jugador haya cambiado después. En combate se espera.
- No se enciende la placa de cadáveres ni de PNJ (`SoftTargetNameplateInteract`), que es lo que en los otros addons ponía placas sobre lo que mirabas.
- Un nodo visto así es un dato seguro para la ruta: el grupo donde estás pasa a probabilidad 1 y no se marca vacío al irte.

### Botón de nodos

Un botón en la barra de la ruta, junto a «Vacío» («Nodos: sí» / «Nodos: no», `Oroboros/Nodos.lua`) apaga de un clic la ruta y los destellos, y con otro clic vuelve a lo que estaba encendido. `/oro nodos` hace lo mismo. Con la ruta apagada la barra se queda, encogida, para poder encender. `/oro nodos boton` lo quita o lo pone.

### Flechas en el minimapa

El camino del minimapa son flechas doradas pequeñas, una cada 35 yardas, que apuntan en el sentido de la marcha; cada parada es un punto dorado, y la primera es una flecha verde grande que se queda en el borde si está lejos y apunta de ti a ella. Si el minimapa gira contigo (`rotateMinimap`), las flechas giran al revés. Por validar en el juego: que la textura apunta hacia arriba sin girar (si salen al revés, es un signo en `Ruta.MiniTurn`).

### Solo datos propios (22/12)

Probado en el juego, las rutas hechas con los puntos de GatherMate2 eran muy malas: mandaban a sitios sin nada. Desde el 22/12 la ruta solo usa los grupos donde el jugador ha recogido o cazado (`o` distinto de `gm`), y los de GatherMate2 no se proponen ni se dibujan. `/oro ruta externos` los vuelve a meter (`OroborosDB.ruta.ext`). Consecuencia: en un mapa nuevo no hay ruta hasta haber recogido allí y pasado el vigilante.

Desde el 22/12 las marcas del minimapa las coloca Oroboros (`Ruta.MiniTurn`: distancia en yardas, zoom, giro y borde, diez veces por segundo) y ya no hace falta HereBeDragons-Pins ni GatherMate2: en el juego la biblioteca no aparecía y no se dibujaba nada. `/oro ruta minimapa` dice cuántas marcas hay y, si no sale nada, por qué. Se supone un minimapa redondo.

### Loto negro y lo que pilla de camino (22/12)

Probado en Las Estepas Ardientes, la ruta mandaba de loto negro a loto negro saltándose las hojasueño. Dos causas y dos arreglos:

- **El loto negro no se puede rondar.** Sale de uno en uno, tarda una hora y cada vez en un punto distinto; haber cogido uno en un sitio no dice nada de ese sitio. Con su precio, dos recogidas dejaban dos grupos a 4 y 10 oros por pasada cada 10 minutos, y los 32 puntos de GatherMate2 a 20 oros. Ya no cuenta: ni lo recogido ni los puntos conocidos (`ROAMING_NODES`, `ROAMING_ITEMS` en `tools/oroboros_ruta.py`).
- **De camino.** `Ruta.Next` elige el grupo con más valor por segundo y, antes de ir, mete lo que queda de paso: un rodeo de menos de 40 yardas o del 30 % del tramo, con probabilidad de al menos 0,5 (`DETOUR`, `DETOUR_MIN`, `WAY_PROB`).

El mismo día, a petición del jugador, los puntos de loto negro vuelven a la ruta como grupos aparte (`rare`): los conocidos de GatherMate2 y donde se ha cogido alguno, cada uno con `precio × ROAM_UP (0,25) / puntos del mapa` y una hora de reaparición. Entran aunque el resto de la ruta use solo datos propios. Valen poco cada uno, así que no son destino pero sí parada de camino. `ROAM_UP` es un supuesto.

### Grupos más grandes y contadores (22/12)

Los grupos quedaban demasiado pegados. El radio de agrupar pasa de 80 a 120 yardas (`RADIUS`), y un punto de loto negro que cae en un grupo con datos propios le suma su parte del premio en vez de hacer otro grupo encima: un grupo es un sitio, no un tipo de planta. En el minimapa cada grupo es un aro con su contador de reaparición debajo (lo que falta desde la última recogida o el último vacío; con «~» si el tiempo es supuesto; sin número si ya toca o no se sabe). Además de las paradas de la ruta salen en gris los grupos a menos de 300 yardas (`AROUND`, máximo 20).

### Relieve aprendido, «Vacío» y textos del mapa (22/12)

- **Tramos medidos.** El juego no da el relieve. Entre dos recogidas de nodo seguidas en el mismo mapa (a 60 yardas o más y menos de 10 minutos) se apunta lo tardado de verdad, sin el tiempo en combate ni los 6 s de recoger, dividido por lo que daría la línea recta (`Ruta.Leg`). De cada par de grupos vale la mejor proporción vista, entre 0,7 y 6, y sirve en los dos sentidos si solo hay uno medido (`Ruta.LegF`). `Ruta.Next` multiplica la distancia por esa proporción, también al decidir qué pilla de camino. Se guardan los dos puntos (`OroborosDB.ruta.legs`, 600 como mucho), no los grupos. Límites: las líneas y flechas siguen rectas; un tramo hecho a pie queda caro hasta repetirlo montado.
- **«Vacío»** marca la siguiente parada (la de la flecha), no el grupo donde estás; sin ruta en el mapa, el grupo donde estás.
- **Mapa grande.** Encima de cada parada, en dorado, «2º · llegas en 40s»; debajo de cada grupo, en naranja, «sale en ~8m» o, en verde, «listo». Letra con borde y de tamaño fijo en pantalla aunque se acerque el mapa, y una leyenda arriba a la izquierda.

### Formas de los grupos (22/12)

No todos los grupos son iguales, y con datos propios se distinguen (`shape` en `tools/oroboros_ruta.py`). Las recogidas de un grupo a menos de 25 yardas son un mismo punto de aparición (`SPOT`).

- **Punto fijo** (`t="f"`): dos pasadas o más y un solo punto. Aro pequeño en el sitio exacto.
- **Zona** (`t="z"`): una planta por pasada, cada vez en un punto. Círculo del tamaño de la zona (`rad`), con el contador en el centro.
- **Racimo** (`t="c"`): 1,5 plantas o más por pasada. Un aro pequeño en cada punto (`pts`) y «×n» plantas esperadas. La primera recogida no lo cierra: sigue siendo la parada, apuntando al punto que falta, hasta coger las esperadas, alejarse o pasar 4 minutos (`Ruta.Pending`, `Ruta.Target`).
- **Sin clasificar** (`t="u"`): una sola recogida. Como antes.

El centro de un grupo con datos propios es ahora el de lo recogido, no el de los puntos de GatherMate2. La barra dice el tipo («· zona», «· racimo, llevas 1 de 2»). Con pocas pasadas la clasificación cambia de una vuelta a otra.

### Expoliados y reaparición aprendida (22/12)

La ruta aprende en el juego quién se llevó cada grupo y cuándo vuelve (`Oroboros/Ruta.lua`, apartado «Aprendizaje»).

- **Estado de cada grupo.** «Tuyo»: lo cogiste a la hora t. «Vacío»: lo viste sin nada. Es **expoliado** si debía estar (probabilidad de 0,5 o más) y no estaba. Verlo vacío antes de que le toque no es un expolio ni mueve su reloj.
- **Ventana de vuelta** (`Ruta.Window`). Tuyo: entre t + mínimo y t + máximo. Vacío: no antes de la última vez que lo viste vacío, ni antes de (lo más pronto que se lo pudieron llevar + mínimo), y como muy tarde a (primera vez que lo viste vacío + máximo). Si lo cogiste tú antes, se lo llevaron después de que reapareciera. Cada nueva visita en vacío estrecha la ventana. La probabilidad sube en línea recta dentro de la ventana (`Ruta.ProbAt`).
- **Límites de la reaparición** por mapa y profesión (`OroborosDB.ruta.resp`, `Ruta.Bounds`). El máximo baja al hueco más corto entre dos recogidas tuyas seguidas en un grupo. El mínimo sube a la segunda espera más larga en que volviste a un grupo tuyo antes del máximo y seguía vacío (una sola puede ser otro jugador). Huecos de menos de 2 minutos no cuentan. Los grupos con reaparición medida por pasadas usan esa, entre el 80 % y el 100 %. El loto negro va aparte.
- **Lo que se ve.** Contador con el intervalo («~3m-9m») en el minimapa y el mapa; «expoliado» en rojo en el mapa y en la barra.
- **Límites.** El máximo solo baja: si la reaparición real es más larga que los 10 minutos supuestos y nunca recoges dos veces seguidas, cada vacío parece un expolio. No distingue «se lo llevó otro» de «aún no había salido» más allá de esos límites. Las marcas duran 2 horas.

Una zona o un racimo solo se dan por vistos cuando todos sus puntos caben en el alcance: hay que pasar a `alcance − radio` yardas del centro (25 como poco). Pendiente: juntar dos grupos vecinos que son la misma planta alternando de sitio; hacen falta pasadas que lo demuestren.

### Horquilla de reaparición, cuenta imaginada y corte de la ruta (22/12, tarde)

**Investigación.** Los 10 minutos supuestos no eran buenos. Dos fuentes:

- AzerothCore (`gameobject.spawntimesecs`, tablas `pool_*`; descargadas el 22/12 solo para mirarlas): todas las hierbas de nivel alto a 900 s (15 min), el loto negro a 3.600 s. Y van en grupos compartidos: «Blasted Lands - Nethergarde / Dark Portal - Gromsblood - 3/12» son 3 plantas a la vez repartidas entre 12 puntos. Por eso una planta «salta» de sitio: no reaparece el punto, reaparece el grupo.
- Datos propios en Forever (87 recogidas): el mismo punto dio planta otra vez a los 2,9 min (Gromsanguina, Tierras Devastadas) y a los 4,2 min (Hojasueño, Estepas); entre pasadas a un mismo grupo, de 5,6 a 9 min. Forever no va a 15.

**Horquilla.** La reaparición es un intervalo. Sin medir, hierbas y vetas van de 3 a 15 minutos (`RESPAWN_RANGE`, en `Farmeo.lua` como `r0` y `r`); con medida por pasadas, del 80 % a la medida. En el juego se sigue cerrando (apartado anterior).

**Cuenta imaginada.** Cada grupo lleva la hora en que se supone que se lo llevaron por última vez (`s.a`). Marcarlo vacío antes de tiempo no la mueve. Si ya tenía que estar y no está (expoliado), la cuenta avanza de vuelta en vuelta desde donde iba (cada vuelta, la mitad de la horquilla), como si se lo hubieran ido llevando al salir; no empieza de cero.

**Corte.** La ruta solo lleva a un grupo si al llegar ya debería estar: la mitad de su horquilla, con 30 s de margen (`SOON`, `Ruta.Due`). Los grupos de los que no se sabe nada entran siempre. Si no hay nada listo, la barra dice cuánto falta para lo primero.

### Grupos al momento (22/12)

Los grupos de `Farmeo.lua` los hace el vigilante con lo guardado, y el juego solo guarda al recargar o al salir: una planta recogida en un sitio nuevo no salía en el mapa hasta recargar, pasar el vigilante y volver a recargar. Ahora cada recogida de nodo sin grupo propio a menos de 120 yardas hace en el juego un grupo provisional (`Ruta.Live`, `g.live`), con el valor medio de los grupos propios del mapa (10 platas si no hay), horquilla de 3 a 15 minutos y sin clasificar. Se rehacen al cargar con `OroborosDB.farm.picks` del personaje y desaparecen cuando `Farmeo.lua` ya trae un grupo ahí. Valen también en un mapa sin ruta. El loto negro no hace grupo. De paso, `Ruta.Nearest` ya solo mira los grupos que entran en la ruta del personaje: antes una recogida podía apuntarse a un grupo oculto de GatherMate2.

### La misma planta en 300 yardas (22/12; sustituida el 25/12 por las reglas de nodos, al final)

Regla del jugador: la misma planta (mismo nodo) en un radio de 300 yardas (`POOL`), de la que solo se coge una por pasada, es un único nodo que salta de sitio. Con dos pasadas o más y todas de una sola recogida, esas recogidas van en un solo grupo (`pool`), que sale como zona con todos sus puntos; si en alguna pasada salieron dos, no se juntan. Coincide con los grupos compartidos de AzerothCore.

En el juego, una zona o un racimo con puntos conocidos ya no se da por vista desde el centro: queda vacía cuando has pasado a la distancia del rastreo de todos sus puntos sin recoger, en menos de 15 minutos (`looked`). La flecha lleva al punto más cercano que falta por mirar, cada punto es un aro pequeño en el minimapa, y lo recogido junto a cualquiera de sus puntos se apunta a la zona. Riesgo: dos nodos distintos de la misma planta, visitados siempre con más de 4 minutos entre uno y otro, se juntan por error hasta que una pasada los pille a la vez.

### Modo vuelta, medida por vuelta y ritmo (22/12, tras repasar las guías)

**Por qué.** Las guías de hierbas farmean en vuelta cerrada y, con alguien delante, la dan al revés. El servidor no repone el punto sino el grupo de puntos, en otro sitio (cmangos: 9 de 56 puntos llenos en Frondavil y uno nuevo 5 minutos después de recoger otro). Un contador por grupo promete más de lo que se puede saber, y elegir «lo mejor ahora» a cada paso daba saltos.

- **Vuelta** (`Ruta.Circuit`, `Ruta.Lap`; modo por defecto): circuito cerrado por los grupos de nodos propios, calculado en el juego (vecino más cercano y 2-opt), así que incluye los grupos al momento. La siguiente parada es la que sigue a la última visitada; los contadores solo saltan lo que aún no toca. Loto negro y criaturas no son del circuito: entran si pillan de camino. `/oro ruta modo` vuelve al modo anterior (`Ruta.Next`); `/oro ruta reves` y el botón «Revés» cambian el sentido.
- **Medida por vuelta** (`OroborosDB.ruta.laps`, `Ruta.LapStats`, `Ruta.LapAdvice`, `/oro ruta vuelta`): cada vuelta apunta lo que duró, las paradas visitadas y las que tenían algo. Con menos de la mitad llenas, vas más rápido que la reaparición (alargar o alternar); con el 85 % o más, sobra.
- **Competencia**: tres paradas seguidas vacías en una vuelta avisan en el chat, el botón pasa a «¡Revés!» y se propone el mejor otro sitio medido (`Ruta.Elsewhere`). No usa los «expoliados»: con la horquilla de 3 a 15 minutos y vueltas de 6, casi nunca se puede afirmar un expolio.
- **Ritmo** (`Ruta.Pace`, tercera línea de la barra): nodos y oro por hora de la visita abierta (desde los 5 minutos) y tu mejor visita de más de 10 minutos a esa zona.
- **Loto negro**: las dos recogidas de loto con posición salieron de su propio nodo (176589), no de hierbas. Las paradas de loto se quedan.
- La prueba `/oro ruta mirar` (`Mirar.lua`) se quitó el 22/12 sin haberla probado en el juego y se repuso el 24/12: sigue pendiente de probar.
- Por probar en el juego: Frondavil (las guías lo ponen primero para Gromsanguina y Hojasueño) con una visita medida de 30 minutos.

### Barra recogida en un icono (22/12)

Con la ruta apagada ya no queda la barra encogida en pantalla: se recoge en un icono de 30 píxeles (`OroborosRutaIcono`, arrastrable). Un clic lo despliega y enciende la ruta (`Ruta.Unfold`); el botón «Nodos» de la barra la apaga y la recoge. `/oro nodos boton` quita también el icono.

### Loto negro de regalo (23/12)

El 22/12 dos Gromsanguinas (nodo 142145) de Las Tierras Devastadas dieron un loto negro además de su planta: Forever tiene lo de los reinos Aniversario (las hierbas altas dan a veces loto). Antes, una recogida con loto se trataba como un punto de loto y hacía una parada «rare» donde había salido; ahora solo cuenta como punto de loto el nodo de loto (176589). El loto de regalo se quita del valor del sitio donde salió y se reparte: cada nodo de `LOTUS_HERBS` (las seis hierbas de la lista de Aniversario; visto solo en Gromsanguina) vale lo suyo más precio del loto × frecuencia medida (`lotus_rate`: lotos de regalo entre nodos propios de esas hierbas, con 50 nodos como mínimo). A 23/12: 2 lotos en 122 nodos, 1,6 %. La Solea no está en la lista y lleva 75 nodos sin loto.

### La ruta en el mapa grande, solo mientras farmeas (23/12)

El mapa grande pinta la ruta (líneas, grupos y textos) solo si has recogido algo en los últimos 30 minutos (`MAP_IDLE`) o acabas de encender la ruta. Pasado ese tiempo deja de pintarla; recoger una planta o una veta la vuelve a pintar. Un botón con el icono de herboristería, abajo a la izquierda del mapa, la quita o la pone a mano: si la quitas, no vuelve hasta que recojas o pulses otra vez. Marcar un sitio vacío no cuenta como recoger. La barra y el minimapa no cambian. Por validar en el juego: dónde cae el botón y que no tapa nada.

## Mapas de farmeo: la capa de edición (23/12)

Pestaña **Mapas** del panel de escritorio (`tools/oroboros_mapas.py`, rutas `/api/mapas`). Enseña, por cada mapa
donde has recogido algo, tus grupos, tus recogidas (un puntito por recogida, de un color por planta, unido a su
grupo) y la vuelta. Lo que se cambia a mano se guarda en `work/ruta_edits.json`, manda sobre lo calculado y no se
pierde al rehacer los datos. Al guardar se reescribe solo el bloque `ruta` de `Farmeo.lua`
(`oroboros_farm.patch_ruta`): el juego lo ve con el siguiente `/reload`.

- **Un sitio es una parada.** Antes de nada, los grupos tuyos de la misma profesión cuyos centros están a menos de
  60 yardas (`MERGE`) se juntan, sea cual sea la planta. La regla de «la misma planta en 300 yardas» sigue decidiendo
  la forma (zona ancha), pero ya no deja un grupo por planta en el mismo sitio.
- **Herramientas**: unir grupos, partir uno entre varios centros, mover la parada, quitar un grupo de la ruta,
  incluir un punto conocido solo por GatherMate2, ordenar la vuelta a clics y dibujar zonas prohibidas.
- **Las ediciones nombran los grupos por el punto donde estaban**, no por su número: los grupos se rehacen con cada
  recogida. Una edición que ya no encuentra su grupo (a más de 240 yardas) sale marcada y no hace nada.
- **Zonas prohibidas**: polígonos. La distancia entre dos paradas es el camino que los rodea por sus esquinas
  (`path`), y la vuelta se calcula con esas distancias. Una parada dentro de una zona no queda aislada. En el juego
  las líneas siguen siendo rectas: el rodeo solo cuenta para el orden y para el tiempo.
- **La vuelta por tiempo** (`laps`): yardas a 14 yardas/s más 6 s por parada. Se compara con la reaparición (la
  mediana de las paradas; sin medir, la mitad de la horquilla de 3 a 15 minutos). Es una previsión: lo medido de
  verdad son las vueltas del juego (`/oro ruta vuelta`).
- **El ajuste** (apagado mientras no lo pidas): si la vuelta dura más que la reaparición, se queda con las mejores
  paradas mientras suba lo que se gana por hora; si dura menos, se alterna con un segundo circuito de puntos
  conocidos sin comprobar (GatherMate2), que el juego recorre a continuación del primero. Partir tus propias paradas
  en dos circuitos no sirve de nada: el ciclo dura lo mismo que una sola vuelta por todas.
- **El juego** (`Ruta.lua`): `off` saca un grupo, `inc` mete uno de GatherMate2, y si el mapa trae `lap`, el
  circuito es ese y no se recalcula; solo se añaden, donde menos desvían, los grupos provisionales de la sesión.
- **Fondo**: los mapas del juego no se pueden sacar. Se pega una captura del mapa con Ctrl+V en la pestaña (o se
  elige el archivo) y queda en `work/mapas/<mapa>.png`. Con la herramienta «Fondo» se encaja sobre los puntos
  (arrastrar y rueda; con Mayús se mueve la vista) y el encaje se guarda en `work/mapas/<mapa>.json`.

Sin hacer: pintar las recogidas en el mapa grande del juego y enseñar la vuelta medida junto a la prevista.

**Fondo sin captura (23/12).** El botón «Buscar el mapa» de la herramienta Fondo trae el mapa de la zona de guildorder.com (`oroboros_mapas.buscar_fondo`): van por número de mapa del juego y a tamaño completo, así que las coordenadas coinciden y no hay que encajar nada. Solo se pide al pulsar el botón; si no tienen esa zona (pasa con los continentes), queda la captura pegada con Ctrl+V. La imagen se queda en `work/mapas/`, fuera de git.

**Bajadas (24/12).** Además de las zonas prohibidas (polígonos por los que no se pasa), el editor tiene la herramienta «Bajada» para los cortados que se bajan pero no se suben: una línea a lo largo del borde, con flechas hacia el lado al que se puede cruzar («invertir» en la lista le da la vuelta). Va en `bajadas` de las ediciones del mapa. `oroboros_ruta._oneway` corta los tramos que la cruzan a contramano y `path` los rodea por los extremos de la línea, así que ir de A a B ya no mide lo mismo que de B a A; por eso `_tour`, cuando las distancias no son iguales en los dos sentidos, mide la vuelta entera en cada cambio, prueba a mover paradas de puesto y elige el sentido de giro más corto. Solo cuenta para el orden y el tiempo de la vuelta: el juego sigue ese orden, pero su flecha apunta en línea recta.

**Rodeos en el juego y barra plegable (24/12).** Hasta ahora a `Farmeo.lua` solo iba el orden de la vuelta: el panel rodeaba las zonas, pero el juego pintaba y medía cada tramo en línea recta, cruzándolas. Ahora `lua_lines` escribe también `via = { ["de:a"] = { {x, y}, … } }` con los puntos intermedios de cada tramo con rodeo, y `Ruta.lua` los usa (`Ruta.Via`, `Ruta.Path`, `Ruta.PathYards`): la línea del mapa grande, las flechitas del minimapa, las yardas y el tiempo de la barra («· con rodeo») y la flecha, que apunta al siguiente punto del rodeo y no a la parada. El rodeo solo se sigue de una parada de la vuelta a la siguiente; desde otro sitio (al empezar, tras un desvío) el tramo va recto. Al revés se usan los mismos puntos en orden contrario, lo que con una bajada puede no valer. El modo «mejor» (`/oro ruta modo`) no conoce las zonas. La barra lleva un botón «–» (`/oro ruta plegar`) que la recoge en el icono sin apagar la ruta. `/oro ruta mirar` apunta cada lectura en `OroborosDB.mirar` (las últimas 60) para repasar fuera del juego cuándo acierta. Por validar en el juego: todo.

**PathLab (24/12).** PathLab es un addon aparte que lleva la malla de por dónde se puede andar y ofrece una API pública (`PathlabAPI`, versión 3: `SetGoal`, `ClearGoal`, `GetGoal`, `HasRoute`, `GetRoute`, `FindWorldPath`, `Subscribe`). No se copia nada suyo: si está cargado, `Ruta.Guide` (en cada repaso) le pasa la primera parada como destino a nombre de «Oroboros», y entonces la línea del primer tramo es la suya, la barra da sus yardas («· PathLab», con nuestro tiempo de montura) y la flecha apunta a la siguiente esquina de su camino. Un destino puesto por el jugador o por otro addon no se pisa. `/oro ruta pathlab` lo apaga y lo enciende; al apagar la ruta se quita el destino. Sin PathLab todo va como antes (rodeos del panel). Pendiente, si las rutas son buenas en el juego: pedir con `FindWorldPath` las yardas reales entre paradas y ordenar la vuelta con ellas. Por validar en el juego: todo.

**Reglas de nodos (25/12).** La regla de las 300 yardas encadenaba puntos y salían «zonas» de más de 200 yardas de radio, donde una planta recogida muchas veces no se marcaba. Estudio de Tierras Devastadas (296 recogidas, 64 puntos, 8 sesiones): de 61 pasadas con dos o más plantas a menos de 120 yardas, 53 eran de plantas distintas; es decir, cada planta tiene su propio nodo en cada sitio. `find_nodes` (en `oroboros_ruta.py`) lo decide con todas las recogidas del mapa:

1. Un nodo es de una planta; cada punto (`SPOT`, 25 yardas) es de entrada un nodo. Si un punto ha dado varias plantas y nunca a la vez, es un nodo de varias plantas.
2. Dos puntos de la misma planta recogidos en la misma pasada (`SAME_PASS`, 120 s: menos que la reaparición más corta medida) son dos nodos.
3. Los que nunca coinciden, a menos de `NODE` (120 yardas) del primero y sin encadenar, son un nodo que cambia de punto, si suman `UNION_PASSES` (3) pasadas; con menos, cada punto queda suelto.
4. Una parada es lo que se ve a la vez: los puntos conocidos y los nodos propios a `STOP` (80 yardas) del centro. Cada nodo va entero a una parada.
5. Lo editado a mano (unir, partir) sigue mandando.

El tipo de la parada sale de sus nodos: `c` varios nodos, `z` un nodo de varios puntos, `f` un nodo en un punto, `u` una sola pasada. Cada grupo lleva `nodes` (plantas, puntos, recogidas, pasadas y cobre por planta), y a `Farmeo.lua` va `nd = { {v, id, pts}, … }` en las paradas de varios nodos; el juego aún no lo usa (paso 2: contadores por nodo y expolio selectivo). Con los datos del 25/12, Tierras Devastadas queda en 29 paradas y 46 nodos, 12 de ellos de varios puntos (el de gromsanguina del oeste, con sus cuatro) y uno de dos plantas; el radio mayor baja de 282 a 134 yardas. Límite conocido: solo se guardan recogidas, no lo que se ve vacío, así que «nunca coinciden» puede ser casualidad con pocas pasadas; los nodos enlazados a más distancia esperan a que se apunten las observaciones.

**Contadores por nodo y expolio selectivo (25/12, `Oroboros/RutaNodos.lua`).** El juego lee `nd` y lleva una cuenta de reaparición por nodo: recoger uno no pone a cero los demás de la parada. Una parada con varios nodos (o con alguno enlazado) se valora nodo a nodo: lo probable que es que haya algo es la media pesada por lo que vale cada planta, y la parada vuelve a tocar cuando vuelve el primero de sus nodos. Al acabar la visita (te alejas, pasan 4 minutos o la parada se da por vacía), los nodos que no cogiste ni viste quedan vacíos; uno vacío cuando ya tenía que estar es un expolio de ese nodo solo. **Expolio selectivo**: en una visita, el nodo caro expoliado y alguno barato presente. «Caro» es el doble de la planta mediana de tus nodos del mapa. A los 3 seguidos (`SEL_WARN`) avisa en el chat, el valor esperado de los nodos caros baja a la mitad (`SEL_CUT`) y la vuelta deja de dar un rodeo de más de 40 yardas por una parada que casi solo tiene eso; volver a coger una planta cara lo desmiente.

**Lectura automática del minimapa (25/12, `Mirar.lua`).** `Mirar.Auto` lee solo, cada segundo como mucho una tanda de tres puntos y con 3 s entre tandas, los puntos de los nodos que tienes a la vista (hasta 185 yardas o lo que enseñe el zoom). Solo con el ratón quieto un repaso entero, sin botones pulsados, fuera de combate, con el mapa grande cerrado y el puntero sobre el mundo (no sobre una ventana). Una respuesta vacía se pregunta otra vez antes de darla por buena. «Hay algo» vale a cualquier distancia; «no hay nada» solo cuenta dentro de tu alcance del rastreo (`/oro ruta alcance`), porque más lejos el juego puede no enseñarlo todavía. Resultado por punto: con algo, el nodo queda seguro y verde, y es a donde apunta la flecha; vacíos todos los puntos de un nodo, gris, y arranca su cuenta (o su expolio). Si estaba y deja de estar sin que lo recojas, se apunta «se lo llevó otro», con duda. Con todos los nodos de una parada leídos vacíos, la parada se da por vista sin llegar. `/oro ruta mirar auto` la apaga; `/oro ruta mirar` sigue siendo la lectura a mano. Mientras lee, el minimapa desaparece unos fotogramas: es el precio de la técnica. Cada lectura queda en `OroborosDB.mirar` (`auto = 1`).

**Lo observado (25/12).** Todo lo que se ve de un punto, se recoja o no, se apunta en `OroborosDB.farm.obs` (`s`: h hay algo, v vacío, o se la llevó otro, a ha salido; `w`: m minimapa, p al pasar de largo, b botón, d deducido; `o = 1` durante una observación) y pasa al archivo (`farm_obs`). Es lo que faltaba para distinguir «nunca coinciden» de «nunca se miró».

**Modo observación (25/12).** `/oro ruta observar` empieza a observar las paradas que tienes a la vista: dos reapariciones largas si se conoce la del mapa, 10 minutos si no. Mientras dura, la ruta no manda a otro sitio, la barra enseña el reloj y el estado de cada nodo, el minimapa se relee cada 8 s y los botones de la barra pasan a ser «Ha salido» y «Otro» (también `/oro ruta salio [n]` y `/oro ruta otro [n]`; sin número, el nodo más cercano). «Otro» confirma lo que el addon ya había deducido con duda. Termina sola al acabar el tiempo o al alejarte 150 yardas, o con el mismo comando; resume en el chat cuántas veces salió cada nodo, cada cuánto vuelve y si dos tuvieron planta a la vez, y guarda la sesión en `OroborosDB.ruta.watches`.

**La ruta como barrido y forma de viaje (25/12).** `sweep` (planificador) acerca cada parada de la vuelta a la línea que une la anterior con la siguiente, tanto como deja su radio (`SWEEP_REACH` 80 − margen 10 − radio): desde ese punto se ve la parada entera sin llegar al centro. No se mueve la que tiene un rodeo a la entrada o a la salida. A `Farmeo.lua` van `bx, by` por parada, `ls` (segundos de la vuelta barrida) y `sr`. En el juego la flecha lleva al punto de barrido; llegar a 15 yardas de él sin nada a la vista da la parada por barrida (`Ruta.Pass`) y la vuelta sigue, sin esperar a alejarte (el vacío se sigue apuntando al pasar de largo). Lo que el minimapa enseña pasa por delante de la vuelta: la planta más cara primero (`RutaNodos.Chain`); una barata solo se deja si ir a por ella cuesta más de lo que vale a tu ritmo de la visita. Un druida hace los tramos cortos en forma de viaje (40 % más que a pie, sin invocar; se aprende la velocidad al verle en ella) y monta a partir de unas 98 yardas con la épica (`Ruta.Cut`); la barra dice cuál toca. `/oro ruta vuelta` compara la vuelta prevista con la medida. Con los datos del 25/12, la vuelta de Tierras Devastadas baja de 4.192 a 3.584 yardas.

**Nodos enlazados y aprendizaje (25/12).** `find_links` mira los pares de nodos de la misma planta a menos de 600 yardas: están enlazados si se han visto los dos en la misma vuelta (observaciones a menos de 300 s) al menos 8 veces, nunca con planta a la vez, y eso saldría por casualidad menos de un 5 % de las veces con lo que da cada uno; una sola vez con planta en los dos los desenlaza. En el editor, «Enlazar» los une sin esperar a los datos y «No son el mismo» lo impide. Un enlace lleva un solo contador en el juego (`lk`): recoger en uno pone la cuenta en todos, la planta vista en uno salta los demás, y ver vacío uno no dice nada hasta haber mirado todos. `learn_resp` saca la horquilla de reaparición del mapa de las observaciones con hora de recogida conocida (30 para dar el mapa por «medido»); la ajusta con el primer 70 % y solo la usa si, con el 30 % final, acierta más que la supuesta. Lo aprendido y los enlaces quedan en `work/ruta_params.json`, y la pestaña Mapas lo enseña («Lo que se sabe de este mapa»).

**Lo que faltaba de aquel plan (25/12, segunda tanda).**

- *Botón «Observar»* en la barra (pasa a «Terminar» mientras dura); la barra mide 576 de ancho.
- *Elegir el nodo.* Con varios nodos a la vista, «Ha salido» y «Otro» ya no suponen el más cercano: sale bajo la barra una lista con un botón por nodo (número, planta y yardas) y el chat dice cómo hacerlo por comando (`/oro ruta otro 2`). Con uno solo, va directo.
- *Corregir lo observado.* La pestaña Mapas enseña las últimas 60 observaciones del mapa («Lo observado»): se cambia lo que se vio (un «vacío» que fue «se la llevó otro»), se borra una lectura o, con una parada elegida, se añade una que faltó con su fecha y hora. Las correcciones van en `work/ruta_edits.json` (`obs`: `quitar`, `cambiar`, `poner`) y `edit_obs` las aplica cada vez sobre lo que manda el juego, que vuelve a exportar sus apuntes durante 14 días y pisaría un cambio hecho en el archivo.
- *Parámetros por mapa.* Radio de nodo, radio de parada, vueltas para enlazar y rareza se pueden fijar por mapa en el editor (`params` de las ediciones, con sus límites en `PARAM_LIMITS`); lo fijado a mano manda. El radio de nodo además se aprende (`learn_node`): con el primer 70 % de las recogidas se hacen los nodos con cada radio de 60 a 200 yardas y con el resto se cuenta cuántas uniones aguantan y cuántas quedan desmentidas (sus dos puntos dan planta en la misma pasada). **Solo se encoge**: se toma el mayor radio, sin pasar de 120, con menos uniones desmentidas. Agrandarlo no se aprende de las recogidas, porque unir más siempre parece acertar más («nunca coinciden» sale también por casualidad); con los datos del 25/12 esa medida elegía 200 yardas y devolvía las zonas gigantes. Para lo que salta lejos están los enlaces, que se comprueban con lo que se ve vacío. En Tierras Devastadas, a 120 yardas aguantan 25 uniones y 2 quedan desmentidas; ningún radio menor lo mejora, así que se queda en 120. La tabla va en `params` de cada mapa y en `work/ruta_params.json`.

**Plantas contadas a la mitad y lo cobrado de verdad (26/12).** Cruzando el libro de ventas con lo medido salió que se vendía el doble de lo apuntado (982 gromsanguinas vendidas, 501 recogidas; la misma proporción cada día) y que ninguna de 562 recogidas pasaba de 3 unidades, cuando en el juego se ven hasta 6: Forever dobla la recolección de plantas y `GetLootSourceInfo` (cantidad por origen) daba la cantidad sin doblar. Es una hipótesis que cuadra con los números; no está comprobada en el juego.

- *En el juego* (`Farm.lua`): la cantidad de un hueco es la mayor entre la suma de sus orígenes y lo que enseña la ventana (`GetLootSlotInfo`). Además, de cada objeto recogido de un nodo se guarda cuánto llevabas (`GetItemCount`) y, al cerrarse el botín y actualizarse las bolsas, si ha entrado más de lo contado la diferencia se suma al mismo nodo y a su apunte de ruta; si entra menos (bolsas llenas) no se resta. `farm.qfix = { t, slot, bag }` dice desde cuándo se cuenta así y cuántas unidades añadió cada comprobación: con esos dos contadores se sabe cuál de las dos hacía falta.
- *Lo ya apuntado*: lo recogido de nodos antes de `qfix.t` se multiplica por 2 al leerlo (`GATHER_X`, en `read_measured` y `read_picks`), y la zona lleva la etiqueta «plantas ×2 corregido». Hasta que no llega una exportación con `qfix` no se corrige nada, porque no se sabe dónde acaba lo viejo. Vale para plantas; si la minería no está doblada en Forever, lo de minería anterior saldría de más (el personaje actual no es minero).
- *Lo cobrado* (`measured_zones`): cada venta de la subasta desde la primera visita (tabla `trades`, todos los personajes, porque se vende con otros) se reparte entre las zonas en proporción a lo que se sacó allí de ese objeto. Si se vendió más de lo sacado (comprado o fabricado, como la mañagrana), lo de más no es de ninguna zona. Lo sacado y aún sin vender cuenta al precio de hoy. «De verdad» = cobrado + sin vender + monedas, y su oro por hora sale junto al de «a precio de hoy». Es un reparto, no un seguimiento de lotes: una planta vendida no lleva escrito dónde se recogió. El ritmo de farmeo que usa el plan para comparar (`farm_rate`) sigue siendo a precio de hoy, ahora con las plantas corregidas.

### Circuitos, entregas 3 y 4 (27/12)

Parada dorada (una al azar por vuelta, con racha de premios), racimos que dicen si salieron llenos o vacíos, apuesta de
salida, rivales apuntados a mano con némesis, copas de varios circuitos y, en el tablón, el dibujo del circuito por
tramos con la última vuelta parada a parada. Reglas en `docs/planes/2026-12-26-circuitos.md`, apartado «Entregas 3 y 4».

### La vuelta en el mapa, PathLab por los rodeos y la suerte (27/12)

El mapa grande pinta en modo vuelta el circuito entero (azul, con puntas de flecha y rodeos), la meta y las paradas
hechas. Con PathLab, la vuelta la pinta siempre Oroboros y el destino que se le da es la esquina del rodeo o, sin
rodeo, la planta. Cada vuelta guarda sus unidades y su suerte frente a lo que suele dar cada nodo. Detalle en
`docs/planes/2026-12-26-circuitos.md`, apartado «Tras la primera prueba en el juego».

### Circuitos, entrega 2: fantasma y sector maldito (27/12)

La peor vuelta guardada te persigue en la cuarta línea de la barra y avisa si te adelanta. La parada que menos plantas
da por paso es el sector maldito: tiene nombre, avisa al entrar y celebra la venganza. Cada paso guarda el centro de su
parada, porque los números de grupo cambian al rehacer la ruta. Las vueltas pasan al archivo (`carrera_laps`) y la
pestaña Mapas las pinta con «Ver tramos». Reglas y dudas en `docs/planes/2026-12-26-circuitos.md`, apartado «Entrega 2».

### Circuitos: la vuelta como carrera (26/12)

El modo vuelta tiene ahora marcas (`Oroboros/Carrera.lua`, `/oro carrera`): plantas y oro de cada vuelta entera, oro por hora de la sesión, podio y antipodio. `Ruta.lua` solo avisa (vuelta abierta, parada, cerrada o dejada) y `Farm.Close` apunta la sesión; lo medido por vuelta de antes (`OroborosDB.ruta.laps`, `/oro ruta vuelta`) sigue igual. Reglas, pantallas y lo que queda por validar, en `docs/planes/2026-12-26-circuitos.md`.

## Panel cerrado, todo en silencio (28/12)

Todo lo de los nodos pasa solo con el panel (la barra de la ruta) abierto. El botón «–» y `/oro ruta plegar` ya no pliegan la barra dejando la ruta encendida: la cierran (`Ruta.Fold`) y apagan la ruta. Cerrado no se lee el minimapa, no se pinta nada en el minimapa ni en el mapa grande, PathLab se queda sin destino y no hay carrera ni avisos; queda el icono, y lo recogido se sigue apuntando en silencio (`Farm.lua`). Un clic en el icono abre (`Ruta.Unfold`). Lo guardado como «plegado y encendido» pasa a cerrado al entrar. El estado es de la cuenta, no del personaje: si cierras con uno, entras cerrado con todos.

Los destellos van aparte: no dependen del panel (solo los apaga `/oro destellos`; el botón «Nodos» enciende o apaga la ruta y no los toca). Brillan plantas y vetas (verde y dorado), objetos de misión (amarillo) y botín que se coge (blanco); no brilla lo que solo se usa o se lee (libros, palancas, buzones). La regla va por el nombre del icono que pone el juego (`Destellos.KindOf`: «quest», «pickup» o «loot»); cada icono visto se apunta en `OroborosDB.destellos.seen` con lo decidido, para afinarla. Un objeto de misión al que el juego le ponga el engranaje genérico no se distingue de un libro y no brilla.

## El panel, el mapa y las opciones, rehechos (28/12)

Diseño y decisiones en `docs/planes/2026-12-28-panel.md`. En corto:

- **Panel** (`Oroboros/RutaBarra.lua`, 430 de ancho): la parada (número y nombre), una línea con solo yardas, tiempo y probabilidad (en verde, ámbar o rojo), y una insignia con explicación por cada cosa que antes era texto (forma, PathLab, rodeo, expoliado, sin datos, a la vista, cómo ir, «se llevan lo caro»). Los botones son seis iconos con explicación. Con vuelta en curso, cuatro casillas (plantas, oro, tiempo, fantasma) en verde o rojo frente a tu mejor vuelta (`Carrera.Cells`). Los datos salen de `Ruta.Info`; `Ruta.Summary` da las mismas dos frases de antes. El panel y el icono recuerdan su sitio (`OroborosDB.ruta.pos`) y el clic derecho abre un menú corto.
- **Mapa** (`Oroboros/RutaMapa.lua`): cada parada es un punto del color de su estado (verde lista, ámbar en menos de 2 minutos, gris le falta, rojo expoliada, dorado sin pasar), con el número de orden dentro si es de las siguientes y la cuenta atrás debajo, pequeña y al 70 %. La meta es un aro blanco y la dorada una estrella. El círculo y los sitios de una zona, solo en la siguiente parada. El detalle sale al pasar el ratón por el punto y la leyenda en un botón «?». Clic derecho en el botón del mapa: todo o solo la vuelta.
- **Tablón** (`/oro carrera`): una tabla con marca, podio, cuándo, última vuelta y diferencia (en verde o rojo; resaltada la marca que tiene la última vuelta) y una segunda pestaña con la última vuelta parada a parada.
- **Avisos**: `/oro carrera avisos todo|marcas|silencio`; los carteles salen de uno en uno.
- **Por personaje**: el panel abierto o cerrado (`OroborosDB.ruta.byChar`, `Ruta.CharSwap`).
- **Opciones** (`Oroboros/Opciones.lua`): una sola lista (`Opciones.LIST`) que se registra en Ajustes → Addons si el cliente tiene `Settings.RegisterVerticalLayoutCategory`; si no, `/oro opciones` abre una ventana propia con lo mismo.
- **Colores**: la paleta por significado está en `Style.Sem` y la usan el panel, el mapa, el minimapa y el tablón.

## Cambio de capa: contadores a cero (28/12)

Al pasar a otra capa del mismo mapa (un grupo, o el juego que te mueve) las plantas son otras, y lo apuntado de
cada parada deja de valer. `Oroboros/RutaCapa.lua` lo nota y lo borra.

- **Cómo se nota.** El juego no avisa. Cada criatura lleva en su identificador el número de la zona en la que vive
  (el quinto trozo), distinto en cada capa. Se miran el objetivo, lo que hay bajo el ratón y las placas que aparecen.
- **Cuándo se da por bueno.** Cuando dos criaturas distintas seguidas traen el mismo número nuevo en el mismo mapa.
  Una sola no basta, y una de la capa de siempre entre medias borra la sospecha. Cada mapa lleva su número.
- **Qué se borra.** Las horas de las paradas y de los nodos (`marks`, `nmarks`) y el aviso de «alguien se lleva lo
  caro». La vuelta en curso se suelta: no puntúa a medias entre dos capas.
- **Qué no se borra.** Lo aprendido: horquillas de reaparición, tramos medidos y marcas de la carrera.
- **A mano.** `/oro ruta capa` lo hace en el momento; `/oro ruta capa auto` (o la opción) apaga el reinicio solo.
- **Registro.** Cada cambio queda en `OroborosDB.ruta.capas` (hora, mapa, número viejo y nuevo), para ver en el juego
  si salta sin motivo.

Pendiente: el planificador no sabe de capas, así que al aprender la reaparición puede medir un hueco que cruza un
cambio.

## Cartel pequeño y números grandes en el panel (28/12)

- **Cartel.** Sale arriba (a 36 del borde de la pantalla, antes a 210), con el fondo al 60 % y del tamaño de su
  texto: de 140 a 520 de ancho y 15 de alto por línea. Se arrastra y recuerda el sitio; un clic lo quita.
- **Panel.** Mide 540 (antes 430), con 12 de aire a cada lado.
- **Tabla de la vuelta** (`Carrera.Table`), al pie del panel; sustituye a las cuatro casillas y a los seis números
  grandes de la primera versión. Seis columnas y, de arriba abajo, lo de ahora (grande y de color), su diferencia,
  el récord, la media y la peor de tus vueltas enteras en este circuito (la peor pide dos):
  - PLANTAS: frente al récord a la misma altura, y «fin ~N»: dónde acabas si lo que queda da lo de siempre (la
    media de lo que dieron tus vueltas desde esta parada). Verde si igualas o superas el récord, rojo si vas por
    debajo de tu peor vuelta, ámbar entre medias.
  - ORO: frente a tu vuelta de más oro a la misma altura.
  - TIEMPO: frente a lo que tardó tu mejor vuelta en llegar a esta parada. El récord es la más rápida.
  - POR PLANTA: unidades por recogida; debajo, la suerte (`Carrera.Luck`) o la diferencia con lo normal.
  - PARADAS: hechas de cuántas, y la racha en blanco más larga de la vuelta. El récord es la menor.
  - SESIÓN: oro por hora de la visita frente a tus sesiones en este circuito.
- Sin vuelta en curso salen el récord, la media y la peor. Se quita con la opción «Tabla de la vuelta en el panel».
- El panel entero mide 540 × 150 con tabla (66 sin ella). La frase de la vuelta sale al pasar el ratón por la tabla.

## Lectura que descarta sola, PathLab al llegar y la vuelta en el minimapa (29/12)

Tres cosas que fallaban en el juego.

- **La lectura no descartaba nodos.** En los datos guardados, 51 de 60 lecturas automáticas decían «nada» y casi ninguna servía: se leía el punto a 100–180 yardas, eso no prueba nada (más allá del alcance el juego puede no enseñarlo todavía) y, aun así, el punto no se volvía a leer en 45 segundos; para entonces ya habías llegado y tocaba pulsar «Vacío». Ahora una lectura lejana vacía no gasta la espera: se repite al entrar en el alcance o al acercarte 30 yardas (`FAR_CLOSER`, `farAt` en `RutaNodos.lua`). Las tandas van cada 2 segundos en vez de 3.
- **El alcance seguro se aprende** (`Mirar.Sight`). Cada lectura automática se apunta por su distancia en `OroborosDB.mirarYd` (tramos de 10 yardas; `a` con algo, `v` vacías). El tramo más lejano en el que ya se ha visto algo tres veces marca hasta dónde «no hay nada» es que está vacío (tope 180). Sin datos vale el alcance del rastreo (80); si lo pones a mano con `/oro ruta alcance`, manda el tuyo. La regla de pasar de largo sigue con el alcance de siempre.
- **PathLab repetía «you are at the goal».** Al llegar, PathLab quita el destino; Oroboros se lo volvía a poner en el repaso siguiente y PathLab volvía a llegar. Ahora el destino al que has llegado (o que has quitado tú, o del que estás a menos de 8 yardas) queda hecho hasta que la ruta proponga otro punto (`guideDone` en `Ruta.Guide`).
- **La vuelta y la meta en el minimapa.** Puntitos azules cada 22 yardas por donde pasa la vuelta (con sus rodeos), solo a menos de 290 yardas de ti, y una banderita de cuadros en la meta de la vuelta en curso, que se queda en el borde si está lejos. Solo en modo vuelta; se quita en las opciones («Vuelta y meta en el minimapa», `miniLap`).

Hecho con la simulación. Por validar en el juego: que con esto las paradas vacías se salten solas (si no, mirar `OroborosDB.mirarYd` y `OroborosDB.mirar`), que el alcance aprendido no dé vacíos falsos, que PathLab calle al llegar y que los puntitos y la bandera se vean sin estorbar.

## El mapa grande, más limpio (29/12)

El mapa se veía recargado: puntos opacos, letra con contorno grueso y tiempos con letras («~8m», «3m-9m»). Ahora:

- La cuenta atrás va como en un reloj y con un solo número: «3:01» es lo que falta para que pueda salir; «<3:01», con la horquilla ya abierta, lo que falta como mucho (`Ruta.Count`, `Style.Time`). Lo mismo en el minimapa. El detalle con palabras sigue al pasar el ratón.
- Letra estrecha (`Style.NUM_FONT`, Arial Narrow) sin contorno, sobre una pastilla oscura del tamaño del texto y translúcida.
- Cada punto lleva un borde oscuro fino y es algo transparente: 0,85 las siguientes paradas, 0,7 las demás y 0,3 las ya hechas. Las líneas son más finas y dejan ver el mapa (vuelta 0,45; lo siguiente 0,7; círculo de zona 0,3). La meta es un aro blanco alrededor del punto, sin el disco negro de antes.
- Todo el aspecto está junto en la tabla `LOOK` de `RutaMapa.lua`, para retocarlo en un sitio.

Hecho con la simulación; por validar en el juego: que `Fonts\ARIALN.TTF` existe en Forever (si no, no saldría letra), que la pastilla cae justo detrás del número y el conjunto se lee con el mapa de fondo.

## La vuelta, como el plano de un circuito (29/12)

Sustituye a la línea azul del mapa y a los puntitos del minimapa (apartados anteriores).

- **Pista.** Cada tramo se pinta dos veces: un borde fino del color de la vuelta y, encima, una banda de asfalto oscuro algo más estrecha, las dos translúcidas. En el mapa lleva flechas blancas de sentido y, por lo siguiente, la trazada en dorado, fina. En el minimapa la pista son líneas recortadas al círculo (`Ruta._clip`), no puntos: solo los trozos a menos de 320 yardas.
- **Línea de meta.** Dos filas de cuadros blancos y negros atravesadas a la pista, justo delante de la parada de salida (`Ruta.Checker`, común al mapa y al minimapa). En el minimapa se queda en el borde si la meta está lejos. Ya no hay aro blanco ni banderita.
- El aspecto sigue junto en `LOOK` (`RutaMapa.lua`) y `MINI` (`Ruta.lua`).

Hecho con la simulación; por validar en el juego: que las líneas se pueden crear sobre el minimapa (`CreateLine` en un marco hijo suyo), que los cuadros giran con `SetRotation`, y que la pista no tapa demasiado.

## Grandes premios: correr cuando tú digas (29/12)

Hasta ahora toda vuelta contaba: tiempos, récords y carteles saltaban aunque fueras de paseo. Ahora hay dos estados.

- **Libre** (lo normal). La ruta guía, pero nada cuenta: ni vueltas, ni tiempos, ni récords, ni carteles. El panel lo dice en su tercera línea.
- **Gran premio** (`Oroboros/GranPremio.lua`, `/oro gp`). `/oro gp 5`, o el botón del cronómetro del panel, abre uno de cinco vueltas en el circuito del mapa donde estás. Clic derecho en el botón cambia las vueltas (3, 5, 7, 10) o, con uno en marcha, lo para.
  - **Salida fija** por circuito (`OroborosDB.carrera[mapa].start`): la primera vez queda en la parada del circuito más cercana a ti; `/oro gp salida` la mueve. Es la meta que pintan el mapa y el minimapa, haya carrera o no.
  - **Calentamiento** hasta llegar a 45 yardas de la salida. Ahí empieza la primera vuelta.
  - **Una vuelta** se cierra al volver a cruzar la salida después de haberte alejado 110 yardas y de haber pasado a 160 de la parada de la otra punta del circuito. No depende de cuántas paradas visites: en la segunda vuelta la ruta se salta lo que aún no ha reaparecido, y la vuelta cuenta igual.
  - Por dentro, cada vuelta la sigue llevando `Carrera.lua` (plantas, oro, fantasma, récords de vuelta, tabla del panel).
  - **Al acabar** la última vuelta: totales (plantas, oro, tiempo), la mejor vuelta y la comparación con tu mejor gran premio de las mismas vueltas en ese circuito (por oro). Se guarda en `OroborosDB.carrera[mapa].gps` (60 por circuito).
  - `/oro gp parar`: en el calentamiento, se cancela sin rastro; en carrera, se guarda como abandonado con las vueltas hechas y no entra en la clasificación. Dos horas sin novedad lo abandonan solo.
  - `/oro gp lista` junta los grandes premios de cada día con su total; `lista detalle` los desglosa vuelta a vuelta (`GP.Days`).
- La opción «Contar también fuera de un gran premio» (`libre`) deja la carrera como antes. Las pruebas antiguas de la carrera corren así (`GP.legacy`).

Hecho con la simulación; por validar en el juego: todo. Decidido sin Zartch, por repasar: las tres distancias, que el récord sea por oro y solo entre grandes premios de las mismas vueltas, y que las vueltas de antes sigan en el tablón.

### Zona de carrera, sectores, pestaña del tablón y archivo (29/12, segunda tanda)

- **Zona de carrera** (`OroborosDB.carrera[mapa].zona`). Un polígono dibujado en el mapa grande: botón del mapa a la derecha de la ayuda, o `/oro gp zona`; un clic por esquina, clic derecho o `/oro gp zona fin` la cierra, `/oro gp zona borrar` la quita. Con zona, el circuito (`Ruta.Circuit`) son solo las paradas de dentro, y la ruta ya no te saca de ahí. Hacen falta tres paradas dentro. Cada gran premio guarda la zona con la que se corrió (`z`) y solo se compara con los de esa misma zona; al borrarla vuelven los récords del mapa entero. Una por mapa, de momento. Su contorno sale en el mapa, fino y blanco.
- **Sectores** (`GP.SectorOf`, `GP.LapSectors`, `GP.SectorStats`). El circuito se parte en tres tercios desde la salida, en el sentido de la vuelta. De cada vuelta de un gran premio se guarda lo que dio cada uno (plantas, oro, tiempo). En el mapa, con salida puesta, el borde de la pista va por sectores: rojo, azul y amarillo.
- **Tablón**: tercera pestaña, «Grandes premios» (`GP.Text`): el circuito (zona y salida), el récord de cada número de vueltas, la media por vuelta de cada sector y lo corrido por días, con las plantas de cada vuelta y la mejor en verde.
- **Archivo**: `append_carrera` copia también los grandes premios a la tabla `carrera_gps` (vuelta a vuelta y con sectores). El panel de escritorio aún no los enseña.

Hecho con la simulación; por validar en el juego: que los clics sobre el mapa se recogen bien (`GetNormalizedCursorPosition` del mapa; si no existe, se calcula con el cursor y el lienzo) y que el texto de la pestaña cabe.

### Sonido de los grandes premios (29/12, tercera tanda)

`Oroboros/Sonido.lua` (`ns.Sonido`) y la carpeta `Oroboros/Sonidos/`. Solo suena con un gran premio corriendo; fuera, nada.

- **Por planta** (`Sonido.Judge`, al cerrarse el botín y con la cantidad ya corregida por la bolsa): según las unidades que dio (`Sonido.CORTES`): 1, `fallo`; 2 o 3, `poco`; 4 o 5, `notbad`; 6 o más, `wow`. Los cofres no suenan.
- **Por momento**: `calentamiento` al abrir, `salida` (semáforo) al cruzar la salida, `vuelta` al cerrar una, `rapida` si es la mejor del gran premio hasta entonces, `ultima` (campana) al empezar la última, y al acabar `meta`, `record` (si bate el récord de esas vueltas) o `abandono`.
- **Música** (`Sonido.Sync`, cada 2 s y tras cada cambio): `musica` en carrera y `musica_final` (más rápida y un tono arriba) en la última vuelta; nada en el calentamiento. Se calla al acabar, al cerrar el panel o al apagar la opción, y vuelve sola tras un `/reload`. Sustituye a la música de la zona y sigue el volumen de música del juego (con la música del juego apagada, no suena).
- **Opciones**: «Efectos de sonido en los grandes premios» y «Música en los grandes premios» (`sonidos` y `musica` de `Carrera.Cfg`).
- **Los archivos** los fabrica `python tools/oroboros_sonidos.py` (síntesis propia de 8 bits: cuadradas, triangular y ruido; hace falta ffmpeg; `--wav` para oírlos sin él). Para cambiar uno: otro `.ogg` con el mismo nombre en `Oroboros/Sonidos/` y reiniciar el juego (`/reload` no ve archivos nuevos). Si se vuelve a lanzar el generador, pisa los que haya.

Hecho con la simulación; por validar en el juego: todo. Lo más dudoso: que `PlaySoundFile` y `PlayMusic` acepten la ruta del addon en Forever, que la música haga el bucle sin corte, los volúmenes, y que el sonido por planta no llegue tarde (espera 0,4 s a la bolsa).

### En vivo: sectores, diferencia, combo y medallas (29/12, cuarta tanda)

Todo en `GranPremio.lua`, colgado de `GP.OnStop` (lo llama `Carrera.Stop` con cada parada nueva de la vuelta en carrera) y de `GP.Lap`.

- **Sector cerrado** (al pisar la primera parada del sector siguiente, o al cruzar la meta): color por el oro que dio frente a todas tus vueltas en esa zona. Morado, el mejor de siempre; verde, por encima de tu media; amarillo, por debajo; gris, sin historia. Cartel corto, sonido (`sector_morado`, `sector_verde`, `sector_amarillo`) y `S1 S2 S3` con su color en la tercera línea del panel.
- **Diferencia contra el récord** (`GP.RefAt`): en cada sector cerrado, el oro y el tiempo que llevas frente a lo que llevaba en ese mismo punto el mejor gran premio de las mismas vueltas y zona. Sale en el cartel del sector y, el oro, en el panel. Solo se compara con récords que ya guardan sectores.
- **Combo**: paradas seguidas con planta. Desde la segunda suena (`combo2` a `combo5`, cada vez más agudo) y el panel pone `x3`; una parada marcada vacía lo rompe (`combo_roto`). No puntúa: el mejor combo se guarda en el gran premio (`cb`) y sale en el resumen.
- **Medallas** (`GP.Medal`, `GP.Medals`, constantes `MEDAL`): con dos grandes premios enteros anteriores de las mismas vueltas y zona. Oro, al 95 % de la marca a batir o más; plata, tu media o más; bronce, el 85 % de tu media o más. Se guarda en el gran premio (`md`) y sale en el resumen, la lista y el tablón.

Hecho con la simulación; por validar en el juego: todo. Reglas decididas sin Zartch, por repasar: los umbrales de las medallas, que el color vaya por oro y no por tiempo, y que el combo cuente paradas y no plantas. Lo más dudoso: demasiados sonidos juntos al recoger en una parada que cambia de sector (planta, combo y sector).

### Varias zonas, titular de la meta y grandes premios en el panel (29/12, quinta tanda)

- **Varias zonas por mapa** (`GP.Zones`, `GP.UseZone`; `carrera[mapa].zonas`, hasta 8). Dibujar una zona ya no pisa la anterior: se añade y queda puesta. `/oro gp zona lista` las enseña, `/oro gp zona <n>` pone una y `/oro gp zona 0` vuelve al mapa entero; `zona borrar` quita la puesta. Cada zona recuerda su salida y tiene sus récords, sus sectores y sus medallas. La zona única de antes pasa a ser la número 1.
- **Titular de la meta** (`Carrera.Caso`, cortes en `Carrera.CASO`): «casi», a menos de un 10 % del récord de oro; «peor», la de menos oro de todas; «mala», por debajo del 70 % de tu media; con menos de tres vueltas enteras no se juzga. Seis frases por caso y doce nombres de sector maldito. La regla de la venganza (`Carrera.Venganza`) se queda como estaba.
- **Panel de escritorio**: en la pestaña Mapas, «Ver tramos» enseña también los grandes premios del mapa (`oroboros_mapas.read_gps`, `gps_view`): récord por zona y número de vueltas, media de cada sector y lo corrido por días con las plantas de cada vuelta. En el panel las zonas van numeradas por orden de aparición, que puede no coincidir con el número del juego.

Hecho con la simulación; por validar: en el juego, cambiar de zona y que la salida de cada una vuelve; en el panel, ver la tabla en la ventana (solo se comprobó que el JavaScript no tiene errores y que el servidor da los datos). Los cortes del titular se decidieron sin Zartch.

### Circuito de una sola planta (29/12, sexta tanda)

**Lo que dicen los datos** (Tierras Devastadas, 21 a 29/12: 800 recogidas, 338 de gromsanguina, 10 h 30 min de sesiones):

- La gromsanguina es entre el 73 % y el 81 % del oro de cada día, con el 42 % de las recogidas. Vale 37,9 de plata la unidad; la flor de fuego 8,1 y el sansam 8,7.
- Entre dos gromsanguinas seguidas pasan unos 72 s si no se coge nada en medio, y 30 s más por cada otra planta. Una gromsanguina deja 1,54 de oro (4,06 unidades de media desde el arreglo del 26/12); otra planta, unos 0,33. Pararse por otra planta rinde a unos 40 de oro por hora; el ritmo medido de las sesiones es de 56 a 86.
- Hay 27 sitios de gromsanguina repartidos por todo el mapa: la vuelta que pasa solo por ellos mide 4.050 yardas, casi lo mismo que la completa (4.400). No se ahorra camino: se ahorran paradas.
- Se cogen de 30 a 45 gromsanguinas por hora, muy por debajo de lo que darían 27 sitios con la reaparición medida (unos 6 minutos). O no están todos activos a la vez, o hay competencia. Por eso los datos no dicen si ir solo a por ella da más por hora: si lo que limita es cuántas salen, ir más rápido no da más. Hay que correrlo y comparar.

**El modo** (`/oro gp planta gromsanguina`, o `/oro gp solo …`; `GP.SetPlant`, `GP.FindPlant`): es una zona más del mapa (`zona.item`), sin contorno. El circuito son las paradas que tienen esa planta (18 de las 29 en las Tierras Devastadas). Como cualquier zona, tiene su salida, sus récords, sus sectores y sus medallas, y `/oro gp zona 0` vuelve al mapa entero.

- En cada parada, los nodos de otra planta no deciden si toca ir ni cuánto promete (`minor` en `RutaNodos.lua`, con los objetos del juego que dan la planta, sacados de lo ya recogido: `zona.objs`). Si están y los coges de paso, cuentan igual.
- **Comparativa** (`GP.Compare`): oro por hora, tiempo por vuelta y plantas por vuelta de los grandes premios enteros de cada circuito del mapa. Sale en la pestaña «Grandes premios» del tablón y en `/oro gp zona lista`.

Hecho con la simulación; por validar en el juego: todo. Lo más dudoso: que los objetos de `nd.id` de `Farmeo.lua` sean los mismos números que guarda `farm.picks` (si no, ningún nodo se trata como «de otra planta» y la parada se comporta como siempre). Sin hacer: visitar de paso paradas sin la planta cuando caen en el camino.

### Ocupación: las plantas saltan de sitio (29/12, séptima tanda)

**El fallo.** La ruta daba cada nodo por lleno en cuanto pasaba su reaparición: con 48 nodos en la vuelta de las Tierras Devastadas esperaba unas 40 plantas. Las vueltas enteras medidas dan de 5 a 9.

**Lo que dicen los datos** (3.418 observaciones de un nodo con hora conocida de la última planta):

- Tras irse la planta, la probabilidad de volver a verla en ese sitio sube durante unos 6 minutos y se queda plana en el **23 %**, aunque pasen horas (25 % con más de una hora). No es que tarde: es que vuelve a salir en otro sitio.
- Sitios de la misma planta a menos de 80 yardas casi nunca tienen planta a la vez (2 coincidencias donde por azar tocarían 10); más allá de 150 yardas ya van por libre. El salto es sobre todo entre vecinos.
- Vivas a la vez en todo el mapa: unas 5 gromsanguinas (en 20 sitios), 3 flores de fuego (en 16) y 3 sansam (en 12). Unas 11 plantas, no 48.

**El arreglo** (`oroboros_ruta.learn_occ`, `params["occ"]`): la ocupación se mide (de las observaciones con más de 10 minutos desde que se fue la planta, cuántas la tienen) junto con la horquilla en la que sube; cada nodo lleva la suya, tirando hacia la media del mapa cuando tiene pocas pasadas; un grupo enlazado es un solo nodo. Solo se usa si acierta más que darlo todo por lleno (en las Tierras Devastadas falla 0,14 frente a 0,61). No se han fusionado sitios a mano: la ocupación ya recoge el salto sin tener que adivinar qué sitios comparten planta.

- El planificador da `plants` (plantas esperadas por vuelta: 10,9 allí) y el oro por hora con la ocupación (55 de oro por hora en vez de 190); la pestaña Mapas lo enseña en «La vuelta» y en «Lo que se sabe de este mapa».
- `Farmeo.lua` lleva `oc` en cada parada y en cada nodo. En el juego, la probabilidad de una parada o de un nodo al que ya le toca es `oc`, no 1 (`Ruta.ProbAt`, `RutaNodos.Prob`).
- `Ruta.Fill`: la parte de las paradas con algo que es normal en el circuito. Con ella, el aviso de «llevas a alguien delante» pide más paradas vacías seguidas (las que por azar solo pasarían 3 de cada 100 veces) y el consejo de ritmo de `/oro ruta vuelta` compara con lo normal, no con «todo lleno».

Por validar en el juego: que la ruta en modo «mejor» y los avisos se comportan con sentido con probabilidades tan bajas. Hace falta regenerar `Farmeo.lua` (reiniciar el panel o lanzar el plan) y `/reload`. Los mapas con pocas observaciones siguen como antes hasta juntar 40 tardías.

## Medir la vuelta con PathLab (29/12)

En mapas con relieve (Cuna del Invierno) la vuelta ordenada en línea recta cruza montañas. Dibujar zonas prohibidas a mano no escala, y los datos de PathLab no se leen fuera del juego (son paquetes suyos, comprimidos). Se le pregunta dentro:

- **En el juego** (`Oroboros/RutaMedir.lua`, `/oro ruta medir`): por cada parada de la vuelta del mapa en que estás, pide a PathLab (`PathlabAPI.FindWorldPath`) el camino a pie a sus 6 vecinas más cercanas, de una en una. Apunta en `OroborosDB.farm.paths` las yardas y hasta 10 puntos del camino; `-1` si no hay camino a pie. Lo ya medido no se repite (`/oro ruta medir todo` sí; `parar` lo corta). Solo pregunta y apunta: no mueve al personaje ni cambia el destino de PathLab.
- **Al archivo**: tabla `farm_paths` (un tramo por pareja de extremos; la última medida manda).
- **Fuera** (`oroboros_ruta.read_paths`, `real_graph`, `real_leg`; parámetro `real` de `laps`): un tramo medido es de la parada que tenga a menos de 40 yardas (`REAL_NEAR`). Entre dos paradas medidas la distancia es la del camino real; si no se midieron entre sí, se encadenan tramos medidos pasando por las paradas de en medio. Medidas las dos y sin manera de unirlas, la recta por 3 (`REAL_CUT`). Lo medido manda sobre las zonas dibujadas a mano; lo no medido sigue como antes. Los puntos del camino van a `Farmeo.lua` como `via`, así que el juego pinta y mide el tramo por donde se pasa. `lap["real"]` dice cuántos tramos de la vuelta son medidos.

El ciclo: recoger en el mapa → `/reload` → el panel hace las paradas → `/oro ruta medir` en el mapa → `/reload` → el panel reordena la vuelta.

Hecho con la simulación. Por validar en el juego: que `C_Map.GetWorldPosFromMapPos` da las yardas que espera PathLab, cuánto tarda en contestar cada tramo, que no estorba a su guía mientras mide, y que las paradas no se mueven tanto entre dos procesados como para dejar de casar con sus tramos (40 yardas).

### La ruta de una sola planta lleva su propio orden (29/12, octava tanda)

Hasta ahora el circuito de una planta (`/oro gp planta gromsanguina`) era la vuelta del panel sin las paradas que sobran, en el mismo orden. Esa vuelta está pensada para pasar por las 29 paradas; al quitarle 11, quedan rodeos. Desde ahora `Ruta.Circuit` hace el orden de nuevo (vecino más cercano y 2-opt) cuando la zona es de una planta. Las zonas dibujadas siguen con el orden del panel.

Cuentas con los datos de las Tierras Devastadas (simulación: 5 gromsanguinas, 3 flores de fuego y 3 sansam vivas a la vez, que al recogerse vuelven en 60–240 s a otro sitio; ritmo sacado de 45 vueltas reales: 29,6 yardas por segundo y 26 s por planta; competencia ajustada para que la vuelta entera dé lo que das tú, unas 7 plantas en 5 minutos):

| Ruta | Yardas | Vuelta | Gromsanguinas/h | Oro/h |
|---|---|---|---|---|
| Entera, cogiendo todo | 4.405 | 300–350 s | 32–36 | 66–75 |
| Gromsanguina, orden de la entera | 3.861 | 183–198 s | 40–48 | 68–80 |
| Gromsanguina, orden propio | 3.336 | 166–179 s | 45–52 | 75–87 |
| Propio, cogiendo también lo que haya en sus paradas | 3.336 | 202–222 s | 42–48 | 77–87 |

El orden propio da un 9–11 % más de gromsanguinas que el heredado y un 14–16 % más de oro que la vuelta entera. Coger las otras plantas de las mismas paradas ni suma ni resta oro (cada una cuesta 26 s y vale 0,3; una gromsanguina, 1,7). Los números son de una simulación, no medidos: los grandes premios de cada circuito (`GP.Compare`) dirán. Por validar en el juego: todo; el orden propio no conoce el orden puesto a mano ni las bajadas de un solo sentido del panel (sí los rodeos de las zonas prohibidas entre paradas que ya los tenían).

## PathLab fuera del juego y la vuelta de cada planta (29/12, novena tanda)

**PathLab fuera del juego** (`tools/oroboros_pathlab.py`, `tools/pathlab_harness.lua`). Los mapas de PathLab van comprimidos con un formato suyo, pero su código es Lua: se carga el addon instalado, tal cual, en un Lua 5.1 (lupa) con una API de WoW de mentira, y se le pregunta con su función pública `PathlabAPI.FindWorldPath` el camino a pie entre paradas. Contesta en un segundo por tramo. No se copia nada suyo al repositorio. Lo que contesta va a `farm_paths`, la misma tabla que llena `/oro ruta medir` en el juego, así que el planificador ya lo usa (`real`): ordena la vuelta con esas yardas y pinta los tramos por donde se pasa. No hacen falta zonas prohibidas dibujadas a mano en los mapas medidos.

```
python tools/oroboros_pathlab.py --find "F:/World of Warcraft/_forever_" --map 1423
```

- **La caja del mapa.** PathLab trabaja en yardas del mundo y la ruta de 0 a 1 dentro del mapa. La esquina del mapa se saca casando tus recogidas con los puntos de aparición de AzerothCore (`work/fuentes/azerothcore/gameobject.sql`, 10 MB, se descarga una vez): cada pareja vota una esquina y gana la más votada (`fit_box`). En Peste del Este, 58 recogidas casan a 3,3 yardas. Hacen falta 4 recogidas en el mapa.
- **Qué se mide.** Cada parada con sus 6 vecinas, y además las paradas de cada planta entre sí (`plant_stops`), para que la vuelta de una planta no encadene tramos pasando por paradas ajenas. Lo ya medido no se repite (`--todo` sí).
- **Límites.** Depende de la versión instalada de PathLab (probado con la 3.1.0): si cambia por dentro, el arnés puede dejar de cargarlo. Solo carga el continente del mapa.

**La vuelta de cada planta sale del planificador** (`laps` → `plant`, `pl` en `Farmeo.lua`). Para cada planta que tengan 3 paradas o más de la vuelta (y no todas), el planificador hace su propia vuelta con las mismas yardas (a pie, si están medidas) y sus rodeos. En el juego, `/oro gp planta <nombre>` usa esa (`r.pl[objeto]`); si no viene, la calcula como antes.

**Lo que pilla de camino con la ocupación medida** (`Ruta.WayMin`). Para desviarse un poco a por una parada que no es del circuito hacía falta un 50 % de probabilidad; con la ocupación medida ninguna llega. Ahora basta la mitad de lo normal del mapa. Es lo que hace que en la vuelta de una planta se recoja lo demás que quede de paso (rodeo de menos de 40 yardas o del 30 % del tramo).

**Peste del Este (1423), con las primeras vueltas (58 recogidas, 52 paradas).** 362 tramos medidos, todos con camino a pie. El terreno casi no estorba: la mitad de los tramos mide lo mismo que la recta y solo 11 se alargan más de un 30 %, casi todos hacia una parada (34, 40). La vuelta entera: 14.257 yardas a pie (12.766 en recta), unos 22 minutos. La de hojasueño: 12 paradas, 7.365 yardas (6.766 en recta), unos 10 minutos. Sin ocupación medida todavía (hacen falta más pasadas). Por validar en el juego: todo.

## La vuelta de cada planta, el interruptor de paradas y el suelo de PathLab en el panel (décima tanda, 29/12)

En la pestaña Mapas del panel:

- **Vueltas por planta.** Bajo las herramientas hay una fila «Vuelta entera / Solo <planta>». Al elegir una planta se pinta en verde su vuelta (la de `/oro gp planta …`, `lap.plant` del planificador, `pl` en `Farmeo.lua`), numerada, con sus caminos medidos; la vuelta entera queda atenuada debajo.
- **Activar / quitar.** La herramienta «Quitar» es ahora un interruptor: un clic saca la parada de la ruta (`borrar`) y otro clic sobre una quitada la devuelve. Con la vuelta de una planta elegida, el clic la quita o la devuelve **solo en esa vuelta**: se guarda en las ediciones como `plantas: {"<objeto>": {"off": [[x, y], …]}}` (`clean_edits`), `laps()` la respeta y la parada sigue en la vuelta entera. Con menos de tres paradas no hay vuelta: lo quitado no se aplica.
- **Suelo de PathLab.** `oroboros_pathlab.py` lee la malla de PathLab (sus teselas, con `PackReader.read`) y pinta cada triángulo en una rejilla de 6 yardas (`GROUND` en `pathlab_harness.lua`): tierra, agua o nada. Sale `work/mapas/<mapa>_suelo.png` (rojo: sin suelo por el que andar; azul: agua; transparente: tierra), que el panel pinta sobre el mapa (botón «Ver suelo», `/api/mapas/<mapa>/suelo`). Tarda segundos. Peste del Este: 84 % tierra, 5 % agua, 11 % sin paso.
- **Importar de PathLab** (botón, `POST /api/mapas/<mapa>/pathlab`): hace lo mismo que `python tools/oroboros_pathlab.py --find <WoW> --map <n>` (caja del mapa, tramos a pie que falten y suelo) y rehace la ruta. Necesita que el panel se haya arrancado con `--find`. `--suelo` en la línea de comandos saca solo la imagen.

Límites: el suelo dice dónde hay malla, no si dos sitios están unidos (un cortado con suelo arriba y abajo sale todo como tierra); para eso están los tramos medidos, que son los que ordenan la vuelta. La imagen no cambia la ruta por sí sola. De PathLab no se copia nada al repositorio: la imagen y los tramos viven en `work/`.

## Capas, competidores y lo que dicen los datos de la reaparición (undécima tanda, 30/12)

**El fallo.** El 30/12 el jugador pasó por cuatro capas de las Tierras Devastadas en 18 minutos (lo apuntó LayerSwap) y Oroboros no notó ninguna. `RutaCapa.lua` miraba el quinto trozo del identificador de las criaturas, que en Forever cambia de una criatura a otra, así que dos criaturas nunca traían «el mismo número nuevo». La capa es el **tercer** trozo (el servidor), el mismo que usa LayerSwap. Además el juego avisa de los traslados con `SHARD_TRANSFER`: tras ese aviso basta una criatura.

**Qué hace ahora** (`Oroboros/RutaCapa.lua`, `/oro capa`):

- Numera las capas de cada mapa (1, 2, 3…; no son las letras de LayerSwap) y las recuerda un día.
- Al cambiar, guarda las horas de las paradas de la capa que dejas y recupera las de la capa a la que llegas si ya estuviste (hasta dos horas). Una capa nueva empieza a cero. La vuelta en curso se suelta.
- **Competidores**: `/oro capa rival` (jugador seleccionado, o con nombre) o el menú del clic derecho. Son los mismos rivales de la carrera (`OroborosDB.rivales`). Cuando uno apuntado aparece (objetivo, ratón o placa) se anota en la capa actual y se le mira la velocidad: 14 yardas por segundo es montura épica (cuenta 2; la normal 1; sin verlo montado 1,5). Cuentan tres horas.
- **Ocupación en vivo** (`Capa.Look`, `Capa.Fill`): de los nodos mirados en la capa en los últimos 20 minutos (un nodo, una vez cada 4), cuántos tenían planta. Hacen falta 12 miradas.
- Encima del panel, en pequeño: «Capa 2 · 12 % con planta · 2 rivales: Ana*, Luis». Al pasar el ratón o con `/oro capa`, todas las capas y cuál es la mejor: primero la de más ocupación medida (si difieren 5 puntos o más), luego la de menos competidores.
- `/oro capa reset` (o `/oro ruta capa`) pone los contadores a cero a mano; `/oro capa auto` apaga el seguimiento.

**Lo que dicen los datos** (Tierras Devastadas, 48 nodos, 6.100 apuntes; el estudio no está en el repositorio, solo sus conclusiones):

- Tras recoger una planta, ese sitio no rebrota antes de 2 minutos (0 de 31 miradas entre 1 y 2 minutos). A partir de 2–4 minutos tiene planta el 16–25 % de las veces **y ahí se queda**: a los 5 minutos, a la media hora y a las horas es lo mismo. No hay un contador por sitio que «madure»: hay un fondo de plantas vivas que se reparten entre los sitios (unas 4,5 gromsanguinas vivas para 20 sitios, 3,4 flores de fuego para 16, 3,3 soleas para 12).
- Una planta vista y no recogida dura poco: al volver a los 5–10 minutos sigue ahí el 9–16 % de las veces. Se la lleva otro.
- La ocupación depende sobre todo de la gente: 9–10 % de 12 a 18 h, 15 % de 18 a 21 h y 27 % de 21 a 3 h. Triplica de la tarde a la noche. Por eso se mide en vivo por capa, y el planificador la da también por franja (`hours` de `learn_occ`, en la pestaña Mapas).
- No se ha podido ver en los datos si recoger una planta hace salir otra en otro sitio (casi todas las miradas tienen una recogida cerca en el tiempo: no hay con qué comparar).
- Fuera: AzerothCore da 900 s de reaparición a estas hierbas y 26 sitios de gromsanguina en la zona; Forever va claramente más rápido. En los foros de Classic se describe el mismo modelo de fondo común (la planta recogida vuelve en otro punto de la zona), sin cifras fiables.

Lo que ya hacía el modelo (un mínimo de 2–3 minutos y después la ocupación de cada nodo) coincide con esto; no se han tocado sus números. Lo nuevo es no fiarse de una ocupación fija del mapa.

Por validar en el juego: todo. Lo más dudoso: que el tercer trozo sea de verdad la capa (si salen cambios sin motivo, `OroborosDB.ruta.capas` los guarda), que `SHARD_TRANSFER` exista, que `GetUnitSpeed` dé la velocidad de otros jugadores y que la línea de encima del panel no estorbe.

## Duodécima tanda (30/12): que no haga falta pulsar «Vacío»

Lo pedido: al entrar un nodo en el minimapa se comprueba solo (verde si hay planta, gris si no), y si una planta que estaba deja de estar es que se la han llevado. Sin botón.

Lo medido antes de tocar: de los vacíos apuntados el 30/12, 347 salieron del minimapa y 378 de pasar de largo o del botón. La lectura sí llega lejos (ha visto plantas en todos los tramos hasta 180 yardas), así que lo que fallaba no era el alcance sino cuándo se podía leer y cuándo se daba la parada por resuelta.

- **Leer antes.** El juego solo contesta bajo el ratón, con el ratón quieto y sin botones pulsados. Antes se pedía un repaso entero (1 s) sin moverlo; ahora se mide fotograma a fotograma y basta una pausa de 0,3 s (`STILL_SECS`, `Mirar.StillFor`). Lo que impide leer cuando había algo que leer se cuenta en `OroborosDB.mirarNo` (`raton`, `boton`, `ventana`), para saber qué estorba de verdad.
- **La parada a la que vas, primero.** `N.Wants` pone sus puntos por delante de los demás y los relee cada 12 s (`READ_TARGET`), no cada 45: si se la llevan de camino, se nota antes de llegar.
- **Desviarte es decir «vacío»** (`veering` en `Ruta.lua`). Si la parada ha estado entera dentro de lo que enseña tu minimapa (`Mirar.View`: el alcance aprendido, sin pasar del 90 % del radio del zoom) y te alejas 30 yardas (`VEER`) desde lo más cerca que estuviste sin recoger nada, se marca vacía. Para la parada a la que vas vale todo lo que ves; para las demás, solo el alcance corto de siempre (80 yardas), porque de lejos no es seguro que las hayas mirado. No se aplica a las raras (loto negro).
- **Competidores solos** (`Capa.Suspect`, `Capa.Accuse`). Cuando una planta que estaba a la vista desaparece sin cogerla tú, quedan apuntados en la capa los jugadores que hayas tenido delante en los 45 s anteriores y los que veas en los 30 s siguientes (objetivo, ratón encima o placa; el juego no da la posición de otros jugadores, así que «cerca» es «a la vista»). Llevan la marca `auto` y la cuenta `rob`; se quitan con `/oro capa olvidar <nombre>` y se apaga con `/oro capa solo`. `/oro capa rival` sin nombre ni objetivo apunta al jugador bajo el ratón.

Límite que no se puede saltar: con el botón derecho pulsado para girar la cámara el juego no deja leer el minimapa. Ahí lo que resuelve la parada es desviarte.

Por validar en el juego: todo. Lo más dudoso: que 0,3 s de ratón quieto basten para una lectura limpia, que desviarte 30 yardas no dé por vacías paradas que no habías mirado, y que los apuntados solos sean de verdad competidores.

## Tramos por sentido y zonas que cierran lo medido (30/12)

Dos cosas que PathLab no arreglaba solo:

- **Cortados.** PathLab da por bueno bajar de un salto, y el tramo se medía en un solo sentido y se usaba en los dos. En Cuna del Invierno, 8 de 168 parejas miden distinto según el sentido (hasta un 40 % más al subir). Desde ahora `oroboros_pathlab.py` mide cada pareja en los dos sentidos y `real_graph` lleva cada uno con lo suyo; un tramo medido en uno solo (los de `/oro ruta medir` en el juego) sigue valiendo en los dos.
- **Sitios por los que se puede pasar pero no quieres** (una cueva llena de bichos). Antes lo medido mandaba sobre las zonas prohibidas. Ahora un tramo medido que pisa una zona dibujada no se usa (`cut` de `real_graph`): la vuelta encadena los demás tramos medidos y, si no hay manera, rodea la zona como sin medir. Una parada dentro de la zona sigue siendo alcanzable (esa zona no cuenta para sus tramos).

Límites: de cada camino se guardan 10 puntos, así que una zona muy fina puede colarse entre dos; dibújala ancha. El botón «Revés» del juego recorre los mismos puntos al revés, sin las yardas del otro sentido.
