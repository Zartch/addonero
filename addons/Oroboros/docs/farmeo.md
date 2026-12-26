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
