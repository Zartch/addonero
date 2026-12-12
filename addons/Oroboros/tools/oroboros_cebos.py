#!/usr/bin/env python3
"""
Oroboros — muros y cebos (docs/cebos.md, sección «La regla»).

Un «muro» es el precio donde empieza el volumen en la lista de la subasta; un «cebo» es una publicación
mucho más barata que el muro (un error de precio de otro jugador). Los cebos se compran para consumo propio
(lo que el usuario gasta de forma recurrente); el personaje «banco» es el que recibe el aviso al entrar.
Aquí solo está la regla, pura y sin red; el addon la repite en Lua con las mismas constantes.
"""

NEAR_LOW = 0.80           # el muro debe estar entre el precio habitual × NEAR_LOW …
NEAR_HIGH = 1.25          # … y el precio habitual × NEAR_HIGH
BAIT_GAP = 0.25           # cebo: a un 25 % o más por debajo del muro
MIN_UNITS = 100           # con menos unidades publicadas no hay muro fiable
FREQ_SHARE = 0.75         # una hora «con cebos» tiene el mínimo a ≤ 75 % del valor de mercado

MIN_WALL = 10             # muro por debajo de 10 cobres: los precios son demasiado bajos para tener cebos
FREQ_DAYS = 7             # días de api_item_hour con los que se mide la frecuencia de cebos
FREQ_MIN = 0.05           # por debajo de este parte de horas con cebos, el objeto no entra en `freq`

FLOOR_SHARE = 0.01        # precio con volumen: lo de debajo que no llega al 1 % de lo publicado (ni a una hora de ventas) son sueltas


def depth_floor(lad, per_hour=0.0):
    """Precio donde empieza el volumen en una lista de precios [(precio, unidades), …] de barato a caro: el
    primer escalón en el que lo acumulado llega a lo que se vende en una hora o al 1 % de lo publicado (y al
    menos 1 unidad). Lo de debajo son sueltas que se van en seguida y no marcan el precio.
    Devuelve (precio, unidades sueltas por debajo) o (None, 0) sin lista."""
    if not lad:
        return None, 0
    need = max(1.0, per_hour or 0.0, FLOOR_SHARE * sum(q for _, q in lad))
    acc = 0
    for price, q in lad:
        if acc + q >= need:
            return price, acc
        acc += q
    return lad[-1][0], acc - lad[-1][1]


def detect(lad, usual, per_hour=0.0):
    """Muro y cebos de una lista [(precio, unidades), …] de barato a caro.
    `usual` es el precio habitual (media de 7 días). Devuelve None si no hay muro fiable; si lo hay,
    {"muro", "cebo_min", "cebo_max", "units", "ahorro"} (sin cebos: units 0, ahorro 0 y precios None)."""
    if not lad or not usual:
        return None
    if sum(q for _, q in lad) < MIN_UNITS:
        return None
    wall, _ = depth_floor(lad, per_hour)
    if wall is None or wall < MIN_WALL or not (usual * NEAR_LOW <= wall <= usual * NEAR_HIGH):
        return None
    limit = wall * (1 - BAIT_GAP)
    baits = [(p, q) for p, q in lad if p <= limit]
    if not baits:
        return {"muro": int(wall), "cebo_min": None, "cebo_max": None, "units": 0, "ahorro": 0}
    return {"muro": int(wall),
            "cebo_min": int(min(p for p, _ in baits)),
            "cebo_max": int(max(p for p, _ in baits)),
            "units": int(sum(q for _, q in baits)),
            "ahorro": int(sum((wall - p) * q for p, q in baits) + 0.5)}


def pct(f):
    """Frecuencia (0-1) como % entero, redondeado hacia arriba en el medio como el `floor(x + 0.5)` de Lua."""
    return int(f * 100 + 0.5)


def frequency(hours, usual):
    """Parte de las horas con cebos. `hours` = [(min, mv, qty), …] por hora. Cuenta una hora si hay volumen
    (qty >= MIN_UNITS), el valor de mercado es de verdad (>= MIN_WALL y dentro de la banda del precio habitual
    `usual`) y el mínimo está a <= 75 % de él. El total son todas las horas. 0.0 sin horas o sin `usual`."""
    if not hours or not usual:
        return 0.0
    n = sum(1 for mn, mv, q in hours
            if (q or 0) >= MIN_UNITS and mv >= MIN_WALL and usual * NEAR_LOW <= mv <= usual * NEAR_HIGH
            and mn <= FREQ_SHARE * mv)
    return n / len(hours)


def snapshot(con, today=None, always=(), only=None):
    """Cebos de la última foto de cada mercado con casa de la API (solo los de `only`, si se da):
    {clave_mercado: {"t": hora de la última foto, "house": casa,
                     "items": {objeto: dict de detect + "freq"}, "freq": {objeto: parte de horas con cebos}}}.
    `items` lleva los objetos apilables con cebo y los de `always` con muro (con o sin cebo).
    `freq` lleva los objetos apilables con frecuencia >= FREQ_MIN en los últimos FREQ_DAYS días."""
    import datetime
    import sqlite3
    import oroboros_api
    import oroboros_summary
    today = today or datetime.date.today()
    always = set(always or ())
    stacks = dict(con.execute("SELECT item_id, stack FROM items"))
    stackable = lambda i: (stacks.get(i) or 0) > 1
    out = {}
    for mid, key in con.execute("SELECT market_id, key FROM markets ORDER BY key").fetchall():
        if only is not None and key not in only:
            continue
        house = oroboros_api.house_of(con, key)
        if house is None:
            continue
        try:
            t = con.execute("SELECT MAX(t) FROM api_snaps WHERE house=?", (house,)).fetchone()[0]
            if t is None:
                continue
            inputs = oroboros_summary.price_inputs(con, mid, house, today)
            hours = {}
            for item, mn, mv, qty in con.execute(
                    "SELECT item_id, min, mv, qty FROM api_item_hour WHERE house=? AND t>? AND min IS NOT NULL AND mv IS NOT NULL",
                    (house, t - FREQ_DAYS * 86400)):
                if item in inputs and stackable(item):
                    hours.setdefault(item, []).append((mn, mv, qty or 0))
            freq = {i: frequency(h, inputs[i][0]) for i, h in hours.items()}
            items = {}
            for item, lad in oroboros_api.ladders(con, house).items():
                if item not in inputs:
                    continue
                usual, per_hour = inputs[item]
                d = detect(lad, usual, per_hour)
                if d is None:
                    continue
                if item in always or (stackable(item) and d["units"] > 0):
                    f = freq.get(item, 0.0)
                    items[item] = dict(d, freq=f if f >= FREQ_MIN else 0.0)   # como `freq`: por debajo del 5 % no cuenta
        except sqlite3.OperationalError as e:
            if "no such table" not in str(e):      # solo se salta el mercado si al archivo le falta una tabla
                raise
            continue
        out[key] = {"t": int(t), "house": house, "items": items,
                    "freq": {i: f for i, f in freq.items() if f >= FREQ_MIN}}
    return out
