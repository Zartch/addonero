# Vaciadas

Una **vaciada** es cuando se llevan lo barato de un objeto y su mínimo salta. El 20, el 27 y el 28 de diciembre de 2026 (dos domingos y un lunes, hacia las 19:00) la gromsanguina pasó de 33–34 s a 44–50 s en una hora y en tres ya había vuelto. A la vez subieron el sansam, la hojasueño, la flor de peste y los frascos: es la gente preparando la raid.

Sirve para tres cosas: publicar con una orden de 24 h por encima del mercado, comprar los días baratos para vender en la vaciada (con riesgo) y saber qué merece la pena farmear.

## Qué se guarda

Tabla `api_drain` del archivo, una fila por vaciada y para siempre (`tools/oroboros_vaciadas.py`):

| Campo | Qué es |
|---|---|
| `t0` | primera foto con el mínimo ya arriba |
| `base` | mínimo habitual de antes: mediana de las 12 fotos tranquilas anteriores |
| `q0` | lo más que hubo a la venta en las 3 h de antes |
| `peak`, `t_peak` | hasta dónde llegó el mínimo y cuándo |
| `gone` | unidades que se llevaron hasta el pico (vendidas, compras parciales y reventa de la API) |
| `t_end` | cuándo volvió a menos de un 8 % sobre la base; vacío si sigue arriba |

El detalle por hora de la API se borra a los 14 días; esto no. Con los filtros de hoy salen unas 900 al día entre las tres casas (unos 15 MB al año).

## La regla

- El mínimo sube al menos un 20 % sobre la base, con 4 fotos tranquilas o más en las 18 h de antes.
- Había al menos 100 unidades a la venta, se llevaron al menos el 10 % y eso valía 1 oro o más. Sin esto, un cebo comprado contaría como vaciada.
- Si a las 24 h no ha vuelto, se cierra y ese precio pasa a ser la base: no era una vaciada, es el precio nuevo.

Se repasa tras cada foto nueva (`oroboros_api.note_drains`): la primera vez los 14 días, después solo los 3 últimos.

## Lo que se enseña

Por objeto con 2 vaciadas o más en 60 días (`summary`, bloque `vaciadas` de `Resumen.lua`):

- cuántas, cuánto sube (mediana) y cuánto se llevan de lo que había;
- en qué días de la semana caen (los que juntan la cuarta parte o más) y en qué franja de 4 h;
- **la orden de 24 h**: sobre los 21 últimos días de `daily`, cada día se mira cuánto subió su mínimo más alto sobre la base de los 3 días de antes. La orden es la subida que más deja de media (veces que habría entrado × lo que sube), si entró 3 días o más y no pasa del triple. Se aplica a la base de hoy;
- **el precio de compra para revender**: lo que se espera cobrar, comisión del 5 % descontada. Cuenta la orden las veces que entra y la base el resto. Para esta cuenta la orden entra **una vez menos** de las vistas (`chance`): se eligió mirando esos mismos días y eso siempre sale mejor de lo que luego pasa. No cuenta el depósito.

Son cosas que ya pasaron, no predicciones. El mínimo más alto del día de la API se queda corto (las fotos son cada hora), así que la orden entra algo más de lo que dice.

## Dónde sale

- **En el juego**, panel de precios (`PriceHistory.lua`, `PH.DrainLines`): las vaciadas del objeto, la orden y el precio de compra. Compara el precio en vivo con la base: a un 20 % por encima dice «Vaciada en curso».
- **Pestaña Vaciadas** del panel de escritorio (`oroboros_panel.vaciadas`, `/api/vaciadas`): por casa, todos los objetos ordenados por lo que mueve una vaciada (unidades que se llevan × lo que sube), con filtro «Solo lo que farmeo» y buscador. Arriba, lo que está pasando ahora: vaciada en curso o barato para guardar.
- **Farmear** (`oroboros_farm._drain`): cada zona medida y cada mapa de recolección dicen lo que dejaría de más vender en la vaciada. No cambia el orden de las zonas ni su oro por hora: es una orden que puede no entrar.
- **Ideas del plan** (`oroboros_ideas.detect_drain`, etiqueta «Vaciada», riesgo alto): comprar hoy y publicar a la orden con 24 h.

### Ventana `/oro vaciadas` (juego)

`Oroboros/VaciadasPanel.lua`. Tres bloques, cada uno ordenado por lo que deja de más:

- **Publicar hoy**: lo que llevas (bolsas y banco de este personaje) y hoy es su día.
- **Lo que llevas, otro día**.
- **Para recoger o comprar**: las 40 que más dejan de lo que no llevas.

Cada objeto dice la orden, cuántos días habría entrado, **qué días y a qué hora publicar** y en qué franja se vacía. La hora es 2 h antes de la franja (`PH.DRAIN_LEAD`); si la franja es la de madrugada, toca la noche anterior. Pasada la franja de hoy, lo dice. «De más» es sobre vender a la base: la subida tras la comisión, por las veces que entra (una menos) y por lo que llevas, con el tope de la cuarta parte de lo que se llevan. La ventana no publica nada.

## Reglas de la apuesta

- **Barato para guardar** (`cheap`): el valor de mercado está un 10 % o más por debajo del precio de compra y la apuesta deja al menos 1 oro. Se mira el valor de mercado y no el mínimo, porque la base también es valor de mercado y el mínimo siempre va algo por debajo.
- **Cuántas unidades** (`SHARE`): como mucho la cuarta parte de lo que se llevan en una vaciada. Vale para la idea y para el extra del farmeo.
- **La idea** no sale si el precio viene bajando ni si deja menos que farmear los 30 s de comprar y publicar.

Con los datos del 29/12: 919 objetos con vaciadas en la Alianza, 83 baratos para guardar y 64 ideas, de las que el plan enseña las 4 mejores.

## Pendiente

- Ver en el juego: que las líneas caben en el panel de precios (330 de ancho).
- Ver en la ventana del panel la pestaña Vaciadas y la línea de Farmear (solo se comprobó que el JavaScript no tiene errores y que el servidor da los datos).
- Ver en el juego la ventana `/oro vaciadas`: anchos de fila, que `GetItemCount` cuenta el banco, y que la hora del PC y la del reino coinciden (las franjas salen de la hora del PC).
- El panel `/oro farmear` del juego no enseña el extra de la vaciada.
- Repasar con Zartch los umbrales: 20 %, 100 unidades, 1 oro, 3 días de entrada, la cuarta parte (subida desde la décima el 29/12, a petición de Zartch) y la entrada de menos.
