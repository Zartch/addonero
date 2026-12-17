"""Maestro cocinero: cuánto deja la cocina con 0 a 5 puntos del talento de legado.

Cada punto da un 10 % de sacar un resultado extra al cocinar, así que la producción media de una receta es la normal
× (1 + 0,10 × puntos). Todo lo demás (ventas al día, depósito, profundidad, farmeo) es el `evaluate` del plan.
Los puntos que tiene cada personaje se apuntan en el juego con `/oro cocinero <0-5>`.
Diseño: docs/planes/2026-12-17-maestro-cocinero.md
"""
BONUS = 0.10              # probabilidad de resultado extra por punto
MAX_POINTS = 5
COOKING = 185             # id de la profesión en ProfessionDB
COOKING_NAMES = ("Cocina", "Cooking")
# Recetas de cocina que no son comida (hogueras básica, de oficial y de experto, y Horno de hierro):
# se cuenta que el talento vale para ellas, pero falta comprobarlo en el juego.
NOT_FOOD = {1229737, 1283400, 1291341, 1263067}


def is_cooking(data, r):
    info = data.pdb.get(r["id"])
    return info["prof_id"] == COOKING if info else r["prof"] in COOKING_NAMES


def points(config, char):
    """Puntos apuntados por ese personaje, entre 0 y 5. Lo que no se entiende es 0."""
    try:
        n = int(float(config.get(f"cocinero:{char}") or 0))
    except (TypeError, ValueError, OverflowError):
        return 0
    return max(0, min(MAX_POINTS, n))


def with_points(r, n):
    """Copia de la receta con la producción media de n puntos (siempre desde la producción normal)."""
    base = r.get("base_yield", r["yield"])
    return dict(r, base_yield=base, cook_points=n, **{"yield": base * (1 + BONUS * n) if n else base})


def profits(data, r, horizon_h):
    """Las evaluaciones de la receta con 0, 1… 5 puntos."""
    from oroboros_plan import evaluate
    return [evaluate(data, with_points(r, n), horizon_h) for n in range(MAX_POINTS + 1)]


def main_cook(data):
    """El personaje con más habilidad de cocina de los que tienen recetas guardadas, o None."""
    skill = {}
    for r in data.recipes:
        if is_cooking(data, r):
            prof = data.professions.get(r["char"], {}).get(r["prof"]) or {}
            skill[r["char"]] = prof.get("skill") or 0
    return max(sorted(skill), key=skill.get) if skill else None


def compare(data, horizon_h):
    """Ganancia de la cocina de tu mejor cocinero por número de puntos, y las recetas que pasan a ganar.
    Es un techo: suma las recetas como si no compartieran materiales. None si nadie cocina."""
    char = main_cook(data)
    if char is None:
        return None
    rows = [{"points": n, "known": {"n": 0, "profit": 0}, "all": {"n": 0, "profit": 0}} for n in range(MAX_POINTS + 1)]
    gains = []
    for r in data.recipes:
        if r["char"] != char or not is_cooking(data, r):
            continue
        if not r["learned"] and (data.pdb.get(r["id"]) or {}).get("hidden"):
            continue                                # nunca existió en el juego
        evs = profits(data, r, horizon_h)
        wins = [n for n, e in enumerate(evs) if not e.get("reason")]
        for n in wins:
            for k in ("known", "all") if r["learned"] else ("all",):
                rows[n][k]["n"] += 1
                rows[n][k]["profit"] += evs[n]["profit_total"]
        if wins and wins[0] > 0:
            top = evs[MAX_POINTS]
            gains.append({"recipe": r["id"], "name": r["name"], "out_item": r["out"], "learned": r["learned"],
                          "sure": r["id"] not in NOT_FOOD, "from": wins[0], "p0": evs[0].get("profit"),
                          "p5": top.get("profit"), "total5": top.get("profit_total"), "conf": top.get("conf")})
    gains.sort(key=lambda g: (not g["learned"], -(g["total5"] or 0)))
    return {"char": char, "now": points(data.config, char), "horizon_h": horizon_h, "rows": rows, "gains": gains}


def for_game(data, recipe_id, char, horizon_h):
    """Lo que enseña el panel de recetas del juego: ganancia por fabricación con 0, 1 y 5 puntos. None si no es cocina."""
    r = next((x for x in data.recipes if x["id"] == recipe_id and x["char"] == char), None)
    if r is None or not is_cooking(data, r):
        return None
    evs = profits(data, r, horizon_h)
    return {"now": points(data.config, char), "p0": evs[0].get("profit"), "p1": evs[1].get("profit"),
            "p5": evs[MAX_POINTS].get("profit"), "sure": recipe_id not in NOT_FOOD}
