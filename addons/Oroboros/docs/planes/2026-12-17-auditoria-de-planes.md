# Auditoría de planes: cuánto deja de verdad lo que el plan manda comprar — diseño

Estado: aprobado (17/12/2026). Es la fase 11 de `docs/hoja-de-ruta.md`.

## Para qué

Si el plan dice «compra 600 huevos a 2s» y se compran, hay que guardar a cuánto, para saber la ganancia al venderlos.
No es un registro de todas las compras: solo de las que pedía el plan. Regla del usuario: **si compro lo que el plan
pide, es del plan**. Sin botones ni rutas que pegar.

Los eventos (fase 12) serán propuestas del plan como las demás, así que quedarán registrados igual.

## Qué se verá

En la página, pestaña Cartera, un bloque «Planes hechos»: total pagado, total cobrado y ganancia, y una fila por
propuesta, con las compras y ventas que la forman al pulsarla:

    Lingote de arcanita · fabricar · 13/12                         vendido
    Plan:  coste 11g 40s  → vender a 24g 36s
    Real:  pagaste 11g 52s → cobraste 26g 03s
    Ganancia: +14g 50s  (el plan esperaba +11g 74s)

Estados: comprado (nada vendido), a medias, vendido. (Ejemplo con cifras reales del 13 y 14/12; las previstas, inventadas.)

## Cómo funciona

1. **Memoria de lo que pide el plan.** Cada vez que se genera, se guarda en `work/archivo.sqlite` lo que manda comprar
   (ruta, ideas y Aguasnegras; solo lo que entra, no lo descartado): objeto, cantidad, precio máximo, para qué propuesta,
   motivo, coste y venta previstos, y la receta si se fabrica.
2. **Compras.** Una compra del libro es del plan si un plan generado en las 48 h anteriores pedía ese objeto. Manda el
   último anterior a la compra. Si se compra más de lo que pedía, el resto queda fuera.
3. **Ventas.** Una venta se suma a la propuesta mientras le quede algo sin vender, empezando por la compra más antigua.
   Si además farmeas ese objeto, cuenta primero lo del plan.
4. **Lo fabricado.** La venta del producto descuenta los materiales comprados según la receta. Un material que piden
   varias propuestas (Sangrerregia para tres pociones) se carga a la que se vende.
5. **Ganancia** = cobrado por correo (ya sin la comisión) − pagado por lo vendido. Lo que no pasa por la subasta (viales del
   vendedor) cuenta a su precio de vendedor. Los materiales que ya tenías salen aparte, «tuyos por valor de X».
6. El libro del juego guarda solo 2.000 líneas: las compras y ventas se copian también al archivo, que es permanente.

## Maneras consideradas

- **A. Botón «Lo hago» en el panel.** Más seguro, pero un clic más en cada propuesta.
- **B. Automático, por lo que pedía el plan (elegida por el usuario).** Nada que hacer. Si compras para ti algo que el
  plan pedía, cuenta como del plan.
- **C. Desde la ruta pegada en el juego.** Exacto, pero obliga a pegarla, y hoy no hay ninguna pegada.

## Fuera de esto

- Compras anteriores a esta fase: no se guardó lo que pedía el plan, así que el registro empieza vacío.
- Depósitos perdidos y subastas caducadas: el libro no los apunta. La ganancia real será algo menor; la página lo dice.
- Cambios en el addon: ninguno. Todo sale del libro que ya existe.

## Pruebas

- Compra pedida por el plan: entra. No pedida, o pedida hace más de 48 h: no entra.
- El plan cambia entre la compra y el `/reload`: manda el de la hora de la compra.
- Comprar 800 cuando pedía 600: entran 600.
- Venta parcial, y venta de más unidades de las compradas.
- Fabricar con material compartido por dos propuestas, y con parte del material propio.
- Pasar el proceso dos veces con los mismos datos no duplica nada.
