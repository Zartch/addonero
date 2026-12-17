# Maestro cocinero: cuánto deja la cocina con y sin el talento — diseño

Estado: aprobado el 17/12/2026. Plan de tareas en `docs/planes/2026-12-17-maestro-cocinero-plan.md`. Es la fase 10 de `docs/hoja-de-ruta.md`.

## Para qué

El talento de legado «Maestro cocinero» da un 10 % por punto (máximo 5) de sacar un resultado extra al cocinar. Para
empezar a ponerle puntos hay que gastar antes 5 en la rama, y el usuario tiene 6: hoy podría poner uno, y lo deja para
más adelante. Quiere ver la diferencia entre tenerlo y no tenerlo, para decidir si merece sus puntos.

## Qué se verá

**En la página**, pestaña Recetas, un bloque «Maestro cocinero»:

- Una fila por número de puntos (0 a 5): ganancia en 48 h y cuántas recetas dan dinero, con las que sabes y con todas.
- Las recetas que pasan de perder a ganar, y con cuántos puntos empieza cada una.
- Un aviso: es un techo. Suma las recetas como si no compartieran materiales, y la columna «todas» no descuenta lo que
  cuesta aprenderlas.

**En el juego**, una línea más en el panel de la receta (solo en las de cocina), en tu casa:

    Ganancia: -1s 66c por fabricación
    Con Maestro cocinero: 1 punto -67c · 5 puntos +3s 27c

**Comando** `/oro cocinero <0-5>`: apunta los puntos que tiene ese personaje. Sin número, dice los apuntados.

## Cómo se calcula

- Producción media = producción normal × (1 + 0,10 × puntos). Todo lo demás es el `evaluate` de siempre: ventas al día,
  depósito, profundidad, margen mínimo y ritmo de farmeo.
- La demanda no crece con el talento: con más puntos se fabrica menos para vender lo mismo, o entran recetas nuevas.
- El plan y las rutas usan los puntos reales del personaje (0 mientras no los apunte). Las filas de 0 a 5 son solo
  comparación y nunca entran en la ruta.
- Las recetas de cocina se reconocen por ProfessionDB (profesión 185) y, si no está, por el nombre de la profesión.
- Los puntos se guardan en `OroborosDB.config` con una clave por personaje; el exportador ya copia esa tabla.

## Maneras consideradas

- **A. Calcular en Python y enseñarlo en el juego (elegida por el usuario).** Los mismos números en los dos sitios. Los
  precios son los del último plan.
- **B. Todo en Lua.** Precios del momento, pero repite ventas, depósitos y profundidad, y no coincidiría con la página.
- **C. Solo la línea del juego.** Lo más rápido, pero sin el total, que es lo que sirve para decidir.

## Fuera de esto

- Leer los puntos de legado del juego: no sabemos si hay función para ello. Se apuntan a mano.
- Aguasnegras con el talento, y el coste de aprender las recetas que faltan (ya lo mira «Qué aprender»).

## Por comprobar en el juego

- Si el talento vale para lo que no es comida (hogueras, Horno de hierro). Se cuenta que sí, y esas recetas llevan la
  marca «sin confirmar».

## Pruebas

- Con 0 puntos, el plan sale idéntico al de antes.
- Con 5 puntos, una receta de cocina produce 1,5 y una de alquimia sigue igual.
- Una receta que pierde con 0 y gana con 5 sale en la lista con el punto correcto.
- `Recetas.lua` sin los datos nuevos: el panel sale como hoy.
- `/oro cocinero`: acepta de 0 a 5 y rechaza lo demás.
