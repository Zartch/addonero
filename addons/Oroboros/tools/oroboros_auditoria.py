"""
Oroboros: auditoría de planes (docs/planes/2026-12-17-auditoria-de-planes.md).

Cuánto deja de verdad lo que se compra porque lo pedía el plan. Regla: si compras lo que el plan pide, es del plan.
Dos tablas del archivo permanente, y todo se recalcula desde ellas (repetirlo no duplica nada):
  trades  copia del libro del juego (allí solo caben 2.000 líneas)
  plans   lo que pedía cada plan: {"items": {objeto: {qty, need, max}}, "props": [propuesta]}

Una propuesta: {key, kind, name, out, units, cost, sell, profit_u, max, why, per}; `per` es lo que gasta cada unidad:
{objeto: {qty, unit, method}}, con las recetas intermedias ya deshechas hasta lo que se compra.
"""
import json
import math
import time
from collections import Counter

WINDOW = 48 * 3600      # una compra es del plan si la pedía uno de las 48 h anteriores
EPS = 1e-6
MAX_ROWS = 100


# ----------------------------------------------------------------------
# Lo que pide un plan
# ----------------------------------------------------------------------
def leaves(nodes, per=None, times=1.0):
    """Lo que hay que comprar por unidad: {objeto: {qty, unit, method}}, bajando por lo que se fabrica."""
    per = {} if per is None else per
    for n in nodes:
        q = n["per_craft"] * times
        if n["method"] == "fabricar":
            leaves(n["children"], per, q / n["yield"])
        else:
            e = per.setdefault(n["item"], {"qty": 0, "unit": n["unit"], "method": n["method"]})
            e["qty"] += q
    return per


def asks(chosen, chars, ideas, neutral):
    """Lo que manda comprar el plan: lo elegido en la ruta, las ideas incluidas y Aguasnegras si el viaje compensa."""
    items, props = {}, []

    def want(item, qty, mx):
        e = items.setdefault(item, {"qty": 0, "need": 0, "max": 0})
        e["qty"] += qty
        e["max"] = max(e["max"], mx or 0)

    def prop(key, kind, name, out, units, cost, sell, profit_u, mx, why, per=None, **kw):
        per = per or {out: {"qty": 1, "unit": cost, "method": "subasta"}}
        props.append({"key": key, "kind": kind, "name": name, "out": out, "units": units, "cost": cost, "sell": sell,
                      "profit_u": profit_u, "max": mx, "why": (why or [""])[0], "per": per, **kw})

    for o in chosen:
        if o["kind"] == "flip":
            prop(f"reventa:{o['out_item']}", "reventa", o["name"], o["out_item"], o["units"], o["cost"], o["sell"],
                 o["profit"], o["max_buy"], o["why"])
        else:
            y = o["yield"]
            prop(f"receta:{o['recipe']}", "fabricar", o["name"], o["out_item"], o["units"], o["cost"] / y, o["sell"],
                 o["profit"] / y, None, o["why"], leaves(o["tree"], times=1 / y))
    for c in chars.values():
        for item, b in c["buy"].items():
            want(item, math.ceil(b["qty"] - EPS), b["max"])
        for item, qty, mx in c["flip_buy"]:
            want(item, qty, mx)
    for c in ideas["ideas"]:
        if c["included"]:
            per = c.get("per")
            prop(f"idea:{c['item']}", "idea", f"{c['label']}: {c['name']}", c["item"], c["qty"], c["entry"], c["target"],
                 c["profit_u"], c["max_buy"], c["why"], per, saving=bool(c.get("saving")))
            for item, e in (per or {c["item"]: {"qty": 1, "unit": c["max_buy"], "method": "subasta"}}).items():
                if e["method"] == "subasta":
                    want(item, math.ceil(e["qty"] * c["qty"] - EPS), e["unit"])
    if neutral["worth"]:
        for f in neutral["items"]:
            if f["included"]:
                prop(f"aguasnegras:{f['dir']}:{f['out_item']}", "aguasnegras", f["name"], f["out_item"], f["units"],
                     f["cost"], f["sell"], f["profit"], f["max_buy"], f["why"])
                want(f["out_item"], f["units"], f["max_buy"])
    for p in props:
        for item, e in p["per"].items():
            if item in items and e["method"] == "subasta":
                items[item]["need"] += e["qty"] * p["units"]
    return {"items": items, "props": props}


def known_until(data):
    """Hasta cuándo conoce el plan tus compras: lo último que guardó el juego."""
    return max([e["t"] or 0 for e in data.ledger] + [c["t"] or 0 for c in data.chars.values()] + [0])


# ----------------------------------------------------------------------
# Archivo
# ----------------------------------------------------------------------
def record(con, t, known_t, asked):
    if asked["items"]:
        con.execute("INSERT OR REPLACE INTO plans VALUES (?,?,?)",
                    (int(t), int(known_t), json.dumps(asked, ensure_ascii=False)))
        con.commit()


def add_trades(con, rows):
    """Añade las líneas del libro (t, char, op, objeto, cantidad, precio, total, origen) que falten. Dos líneas
    iguales son dos movimientos. Devuelve cuántas ha añadido."""
    rows = [tuple(r) for r in rows if r[0]]
    if not rows:
        return 0
    have = Counter(con.execute("SELECT t, char, op, item_id, qty, unit, total, src FROM trades WHERE t >= ?",
                               (min(r[0] for r in rows),)).fetchall())
    new = []
    for r in rows:
        if have[r] > 0:
            have[r] -= 1
        else:
            new.append(r)
    con.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?)", new)
    con.commit()
    return len(new)


def _load_plans(con):
    out = []
    for t, known, js in con.execute("SELECT t, known_t, asks FROM plans ORDER BY t DESC"):
        a = json.loads(js)
        for p in a["props"]:
            p["per"] = {int(i): e for i, e in p["per"].items()}
        out.append({"t": t, "known": known, "items": {int(i): e for i, e in a["items"].items()}, "props": a["props"]})
    return out


# ----------------------------------------------------------------------
# Cuenta
# ----------------------------------------------------------------------
class _Audit:
    def __init__(self, con, name, skip_chars=()):
        self.name, self.plans, self.used = name, _load_plans(con), set()
        self.lots, self.rows, self.current = [], [], {}
        # a la misma hora, primero las compras
        for t, char, op, item, qty, unit, total in con.execute(
                "SELECT t, char, op, item_id, qty, unit, total FROM trades ORDER BY t, op, rowid"):
            if char in skip_chars or not qty:
                continue
            if op == "BUY":
                self.buy(t, item, qty, total if total is not None else unit and unit * qty)
            elif op == "SELL":
                self.sell(t, item, qty, total or 0)

    # compras ----------------------------------------------------------
    def buy(self, t, item, qty, total):
        plan = next((p for p in self.plans if t - WINDOW <= p["t"] <= t and item in p["items"]), None)
        if not plan:
            return
        # lo comprado después de lo que el plan conocía ya cubre parte de lo que pide
        done = sum(l["qty"] for l in self.lots if l["item"] == item and l["t"] > plan["known"])
        take = min(qty, plan["items"][item]["qty"] - done)
        props = [p for p in plan["props"] if p["per"].get(item, {}).get("method") == "subasta"]
        if take <= EPS or not props:
            return
        self.used.add(plan["t"])
        unit = total / qty if total is not None else props[0]["per"][item]["unit"]
        ask = plan["items"][item]
        lot = {"item": item, "t": t, "qty": take, "left": take, "unit": unit, "cands": []}
        for p in props:
            row = self.row(p, t)
            if not any(q is p for q, _ in row["uses"]):
                row["uses"].append((p, plan["items"]))
            lot["cands"].append((row, p))
            row["moves"].append({"t": t, "op": "BUY", "name": self.name(item), "qty": take, "total": take * unit,
                                 "max": ask["max"], "shared": len(props) > 1})
        self.lots.append(lot)

    def row(self, p, t):
        r = self.current.get(p["key"])
        if r and t - r["last"] <= WINDOW and not (r["sold"] and not self.lots_of(r)):
            r["last"] = t
            return r
        r = {"prop": p, "t": t, "last": t, "uses": [], "moves": [], "eaten": Counter(), "sold": 0, "got": 0.0,
             "paid": 0.0, "own": 0.0, "expected": 0.0, "stock": 0.0}
        self.current[p["key"]] = r
        self.rows.append(r)
        return r

    def lots_of(self, row, item=None):
        return [l for l in self.lots if l["left"] > EPS and (item is None or l["item"] == item)
                and any(c is row for c, _ in l["cands"])]

    # ventas -----------------------------------------------------------
    def sell(self, t, item, qty, total):
        price, left = total / qty, qty
        while left > EPS:
            src = self.source(item)
            if not src:
                return
            _, kind, row, p, x = src
            n = min(left, x["left"] if kind != "craft" else x)
            paid, own = (self.eat(row, p, n) if kind == "craft" else (self.take(x, n, row), 0.0))
            row["sold"] += n
            row["got"] += n * price
            row["paid"] += paid
            row["own"] += own
            row["expected"] += n * p["profit_u"] if kind != "raw" else 0
            row["moves"].append({"t": t, "op": "SELL", "name": self.name(item), "qty": n, "total": n * price,
                                 "paid": paid, "own": own, "raw": kind == "raw"})
            left -= n

    def source(self, item):
        """De dónde sale lo vendido: la compra más antigua que lo explique. Un material vendido tal cual, lo último."""
        found, raw = [], []
        for l in self.lots:
            if l["item"] != item or l["left"] <= EPS:
                continue
            direct = [(r, p) for r, p in l["cands"] if p["out"] == item]
            if direct:
                r, p = next(((r, p) for r, p in direct if r["sold"] < p["units"]), direct[0])
                found.append((l["t"], "direct", r, p, l))
            else:
                raw.append((l["t"], "raw", *l["cands"][0], l))
        for r in self.rows:
            if r["prop"]["out"] != item:
                continue
            for p, items in r["uses"]:
                if item in p["per"]:
                    continue
                units = self.covers(r, p, items)
                if units:
                    found.append((self.lots_of(r)[0]["t"], "craft", r, p, units))
                    break
        return min(found or raw, key=lambda s: s[0], default=None)

    @staticmethod
    def bought_share(items, item):
        """Qué parte de ese material pedía comprar el plan (el resto ya lo tenías)."""
        e = items.get(item)
        return min(1.0, e["qty"] / e["need"]) if e and e["need"] else 0.0

    def covers(self, row, p, items):
        """Cuántas unidades del producto explican los materiales comprados que quedan."""
        best = 0.0
        for i, e in p["per"].items():
            share = self.bought_share(items, i)
            if e["method"] == "subasta" and share > 0:
                best = max(best, sum(l["left"] for l in self.lots_of(row, i)) / (e["qty"] * share))
        return math.ceil(best - EPS)

    def take(self, lot, n, row):
        lot["left"] -= n
        row["eaten"][lot["item"]] += n
        return n * lot["unit"]

    def eat(self, row, p, units):
        """Gasta los materiales de `units` productos: (pagado, valor de los tuyos)."""
        items = next(i for q, i in row["uses"] if q is p)
        paid = own = 0.0
        for i, e in p["per"].items():
            need = e["qty"] * units
            if e["method"] != "subasta":
                paid += need * e["unit"]
                continue
            bought = need * self.bought_share(items, i)
            pantry = [l for l in self.lots if l["item"] == i and all(q.get("saving") for _, q in l["cands"])]
            for lots, cap in ((self.lots_of(row, i), bought), (pantry, need)):
                # primero lo comprado para esto; lo demás, de la despensa antes que de lo tuyo
                cap = min(cap, need)
                for l in lots:
                    n = min(l["left"], cap)
                    if n > 0:
                        paid += self.take(l, n, row)
                        cap -= n
                        need -= n
            own += need * e["unit"] if need > EPS else 0
        return paid, own

    # resultado --------------------------------------------------------
    def result(self):
        for l in self.lots:
            if l["left"] <= EPS:
                continue
            need = [p["units"] * p["per"][l["item"]]["qty"] for _, p in l["cands"]]
            pend = [max(0.0, n - r["eaten"][l["item"]]) for n, (r, _) in zip(need, l["cands"])]
            w = pend if sum(pend) > EPS else need
            for (r, _), x in zip(l["cands"], w):
                r["stock"] += l["left"] * l["unit"] * x / sum(w)
        out = []
        for r in self.rows:
            if not r["sold"] and r["stock"] <= EPS:
                continue                     # compartía un material que acabó en otra propuesta
            p = r["prop"]
            out.append({"key": p["key"], "kind": p["kind"], "name": p["name"], "item": p["out"], "t": r["t"],
                        "status": "comprado" if not r["sold"] else "a medias" if r["stock"] > EPS else "vendido",
                        "saving": bool(p.get("saving")), "why": p["why"],
                        "plan": {k: p[k] for k in ("units", "cost", "sell", "max")},
                        "sold": r["sold"], "paid": r["paid"], "got": r["got"], "own": r["own"], "stock": r["stock"],
                        "gain": r["got"] - r["paid"], "expected": r["expected"],
                        "moves": [dict(m, txt=time.strftime("%d/%m %H:%M", time.localtime(m["t"]))) for m in r["moves"]]})
        out.sort(key=lambda r: -r["t"])
        tot = {k: sum(r[k] for r in out) for k in ("paid", "got", "gain", "expected", "stock")}
        return {"rows": out[:MAX_ROWS], "n": len(out), **tot}


def audit(con, name, skip_chars=()):
    """La cuenta de todos los planes. name(objeto) → nombre; skip_chars: personajes de otro mercado."""
    return _Audit(con, name, skip_chars).result()


def prune(con, known_t):
    """Borra los planes de los que no salió ninguna compra y ya no puede salir. Devuelve cuántos."""
    used = _Audit(con, str).used
    old = [(t,) for t, in con.execute("SELECT t FROM plans WHERE t < ?", (known_t - WINDOW,)) if t not in used]
    con.executemany("DELETE FROM plans WHERE t=?", old)
    con.commit()
    return len(old)
