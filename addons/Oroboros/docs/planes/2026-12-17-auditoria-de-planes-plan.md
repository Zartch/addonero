# Auditoría de planes — plan de implementación

> **Para quien lo ejecute:** superpowers:executing-plans, tarea a tarea.

**Objetivo:** apuntar solo lo que se compra porque lo pedía el plan y enseñar la ganancia real al venderlo.

**Arquitectura:** `tools/oroboros_auditoria.py` (nuevo). El exportador copia el libro al archivo; el planificador guarda lo
que pide cada plan y calcula la auditoría entera desde esas dos tablas, sin guardar resultados. La página solo enseña.

**Diseño:** `docs/planes/2026-12-17-auditoria-de-planes.md`.

## Normas

- `python tests/run_tests.py` acaba en `TODO OK`. Pruebas sin red. El addon no cambia.
- Los planes sintéticos no se apuntan. Sin `--archive`, todo sigue como antes.

## Lo que hay que vigilar

1. El panel regenera el plan cada hora sin conocer las compras de la sesión y vuelve a pedir lo mismo: cada plan guarda
   hasta cuándo conocía el libro (`known_t`), y lo comprado después de esa hora descuenta de lo que pide.
2. Dos líneas idénticas en el libro (mismo segundo, objeto y precio) son dos ventas: no se pierde ninguna.
3. Compra sin precio apuntado: cuenta al precio que preveía el plan.
4. Material en parte propio: la propuesta cubre todas sus unidades, no solo las que salen de lo comprado.
5. El archivo no crece sin fin: los planes de los que ya no puede salir una compra se borran.

## Tareas

- [x] **1. Cálculo.** Tablas `trades` y `plans` en `oroboros_archive.SCHEMA`. En `oroboros_auditoria.py`:
  `add_trades(con, rows)`, `asks(chosen, chars, ideas, neutral)`, `record(con, t, known_t, asks)`,
  `audit(con, name, skip_chars=())` → `{"rows", "paid", "got", "gain", "expected", "stock"}`, `prune(con, known_t)`.
- [x] **2. Proceso.** `update_archive` llama a `add_trades`; `build_plan` devuelve `pedido`; `main` lo apunta, lo quita de la
  página y pone `plan["auditoria"]`.
- [x] **3. Página.** Bloque «Planes hechos» en `renderCartera`, con el detalle al pulsar cada fila.
- [x] **4. Datos reales y documentación.** Prueba sobre una copia del archivo, captura de la página, README, `CLAUDE.md`,
  arquitectura y hoja de ruta.
