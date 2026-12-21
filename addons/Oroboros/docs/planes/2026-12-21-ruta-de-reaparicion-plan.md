# Plan: ruta de reaparición (fase 13)

Diseño aprobado: `docs/planes/2026-12-21-ruta-de-reaparicion.md`. Cada tarea lleva su prueba en `tests/run_tests.py` y acaba con todo en `TODO OK`. Sin commits hasta que los pidas.

## Tareas

1. **Coordenadas de GatherMate2** (`tools/gathermate.py`)
   - Función nueva `load_points(base)`: por mapa y tipo, la lista de `(x, y, tipo)`.
   - `load()` no cambia; la pestaña Farmear sigue igual.
2. **Apuntar dónde y cuándo** (`Oroboros/Farm.lua`)
   - En cada nodo recogido y criatura saqueada: mapa, posición, hora, qué era y qué dio, en `OroborosDB.farm.picks`.
   - 14 días y tope de 3.000 apuntes; fuera de mazmorras; sin posición, no se apunta.
   - Guardar una vez el tamaño de cada mapa en yardas, si el juego lo da.
3. **Llevarlo al archivo** (`tools/oroboros_archive.py`)
   - Tabla nueva `farm_picks`, sin duplicar al volver a leer el mismo guardado.
4. **Agrupar** (`tools/oroboros_ruta.py`, nuevo)
   - Juntar nodos de GatherMate2 y apuntes a menos de 80 yardas; si no hay tamaño del mapa, 2,4 % del ancho.
   - De cada grupo: centro, qué sale, origen (GatherMate2, propio o los dos).
5. **Valor y reaparición de cada grupo** (`tools/oroboros_ruta.py`)
   - Valor de una pasada a precio de hoy.
   - Reaparición: por defecto 10 min las hierbas y 6 min los bichos, marcada como supuesta; con datos, el hueco más corto que se repite.
   - Grupos de bichos solo con criaturas que rindan al menos el ritmo de farmeo.
6. **Vuelta base y salida al juego** (`tools/oroboros_ruta.py`, `tools/oroboros_farm.py`)
   - Orden por vecino más cercano y mejora por intercambio.
   - Bloque `ruta` en `Farmeo.lua`, por mapa; el vigilante lo genera solo.
7. **Temporizadores y siguiente parada** (`Oroboros/Ruta.lua`, nuevo)
   - Hora de la última recogida por grupo; `/oro ruta vacio` marca vacío el grupo donde estás.
   - Puntuación por valor, probabilidad y viaje; siguiente parada más las 4 que siguen.
   - Tiempo de viaje según tu velocidad real: el addon lee la que llevas montado (60 % o épica al 100 %) y la recuerda por personaje; hasta verte montado, supone montura normal.
   - En tramos cortos compara ir a pie o en forma de viaje con montar (que cuesta el lanzamiento) y cuenta lo más rápido.
   - Se recalcula al recoger, al marcar vacío y cada pocos segundos.
8. **Dibujo** (`Oroboros/Ruta.lua`, `Core.lua`)
   - Mapa grande: grupos con su tiempo, vuelta base fina y paradas siguientes gruesas.
   - Minimapa: marca hacia la siguiente parada, con la biblioteca de GatherMate2 si está.
   - Colores: dorado con datos propios, gris solo GatherMate2, borde verde si toca.
   - `/oro ruta` enciende y apaga; entra en la ayuda de `/oro`.
9. **Documentación**
   - Fase 13 en `docs/hoja-de-ruta.md`, estado en `CLAUDE.md`, apartado en `docs/farmeo.md` y `README.md`.
   - Lista de lo que hay que validar en el juego.

## Orden y riesgos

- Las tareas 1 a 6 se prueban enteras fuera del juego con tus datos reales de Las Tierras Devastadas.
- La 2 hay que tenerla cargada en el juego cuanto antes: sin apuntes no hay afinado. Con un `/reload` tras la tarea 2 ya empiezas a acumular.
- La 8 es la que más puede fallar en Forever (líneas en el mapa, minimapa). Si el minimapa no sale, queda el mapa grande.

## Estado (21/12)

Las 9 tareas hechas, con 44 comprobaciones nuevas en `tests/run_tests.py` (bloques «Ruta de reaparición»). Lo que cambió
al construirlo está al final del diseño. Queda todo lo del juego por validar (lista en `CLAUDE.md`, «Estado»).
