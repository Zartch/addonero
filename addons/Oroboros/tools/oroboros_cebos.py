#!/usr/bin/env python3
"""
Oroboros — muros y cebos (docs/cebos.md, sección «La regla»).

Un «muro» es el precio donde empieza el volumen en la lista de la subasta; un «cebo» es una publicación
mucho más barata que el muro (un error de precio de otro jugador) que se puede comprar y revender al muro.
Aquí solo está la regla, pura y sin red; el addon la repite en Lua con las mismas constantes.
"""

NEAR_LOW = 0.80           # el muro debe estar entre el precio habitual × NEAR_LOW …
NEAR_HIGH = 1.25          # … y el precio habitual × NEAR_HIGH
BAIT_GAP = 0.25           # cebo: a un 25 % o más por debajo del muro
MIN_UNITS = 100           # con menos unidades publicadas no hay muro fiable
FREQ_SHARE = 0.75         # una hora «con cebos» tiene el mínimo a ≤ 75 % del valor de mercado

FLOOR_SHARE = 0.01         # precio con volumen: lo de debajo que no llega al 1 % de lo publicado (ni a una hora de ventas) son sueltas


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
    if wall is None or not (usual * NEAR_LOW <= wall <= usual * NEAR_HIGH):
        return None
    limit = wall * (1 - BAIT_GAP)
    baits = [(p, q) for p, q in lad if p <= limit]
    if not baits:
        return {"muro": int(wall), "cebo_min": None, "cebo_max": None, "units": 0, "ahorro": 0}
    return {"muro": int(wall),
            "cebo_min": int(min(p for p, _ in baits)),
            "cebo_max": int(max(p for p, _ in baits)),
            "units": int(sum(q for _, q in baits)),
            "ahorro": int(round(sum((wall - p) * q for p, q in baits)))}


def frequency(hours):
    """Parte de las horas con cebos. `hours` = [(min, mv), …] por hora; cuenta las de min <= 0.75 × mv.
    0.0 con lista vacía."""
    if not hours:
        return 0.0
    return sum(1 for mn, mv in hours if mn <= FREQ_SHARE * mv) / len(hours)
