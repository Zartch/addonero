# Maestro cocinero — plan de implementación

> **Para quien lo ejecute:** superpowers:executing-plans, tarea a tarea.

**Objetivo:** enseñar lo que deja la cocina con 0 a 5 puntos del talento, en la página y en el panel de recetas del juego.

**Arquitectura:** `tools/oroboros_cocina.py` (nuevo) tiene la regla del talento y la comparación; `oroboros_plan.py` la usa
al cargar las recetas y al escribir el plan y `Recetas.lua`; `RecipePanel.lua` solo enseña.

**Diseño:** `docs/planes/2026-12-17-maestro-cocinero.md`.

## Normas

- Se ejecuta desde `addons/Oroboros/`. `python tests/run_tests.py` acaba en `TODO OK`. Pruebas sin red.
- Con 0 puntos el plan no cambia en nada.
- `Recetas.lua` y `plan.json` antiguos, sin los datos nuevos, siguen funcionando.

## Lo que hay que vigilar

1. Producción no entera (1,1): la ruta solo lleva unidades enteras, redondeadas hacia abajo.
2. Puntos guardados raros (texto, 9, negativo): se quedan entre 0 y 5; lo ilegible es 0.
3. Nadie sabe cocina: no hay bloque en la página ni error.
4. Receta sin precio de venta o sin materiales: no suma ni rompe la comparación.
5. Personaje que ya tiene puntos: el panel dice «sin él» en vez de repetir lo que ya cuenta la ganancia.

## Tareas

- [ ] **1. Cálculo.** `tools/oroboros_cocina.py`: `BONUS = 0.10`, `MAX_POINTS = 5`, `NOT_FOOD` (ids de hogueras y horno),
  `is_cooking(data, r)`, `points(config, char)`, `with_points(r, n)`, `profits(data, r, horizon_h)` → 6 evaluaciones,
  `compare(data, horizon_h)` → `{"char", "now", "rows", "gains"}` o `None`. En `Data`: cada receta de cocina lleva
  `base_yield` y su `yield` con los puntos de su personaje. En `evaluate`: unidades enteras si hay puntos.
- [ ] **2. Salida.** `plan["cocina"]`, bloque en la pestaña Recetas y `cook = {now, p0, p1, p5, sure}` en cada receta de
  cocina de `Recetas.lua`.
- [ ] **3. Juego.** Línea en `RP.SideText(c, cook)` solo en tu casa, y `/oro cocinero <0-5>`, que guarda
  `OroborosDB.config["cocinero:" .. ns.CharKey()]`.
- [ ] **4. Cierre.** README, CLAUDE.md, hoja de ruta; prueba con los datos reales.
