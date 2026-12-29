#!/usr/bin/env python3
"""
Oroboros — planificador (pasos 2, 3 y 4).

Lee el SQLite del exportador y calcula:
  * qué recetas aprendidas dan dinero hoy y cuántas hacer sin hundir el precio (paso 2)
  * transformaciones: cuándo fabricar un material intermedio sale más barato que comprarlo (paso 3)
  * qué recetas/profesiones aprender y en cuántos días se pagan (paso 4)
  * qué tienes (bolsas, banco, banco de banda), cuánto vale y qué hacer con ello
  * una ruta por personaje en el formato que entiende el addon

  python oroboros_plan.py --db oroboros.sqlite --html plan.html --json plan.json
"""
import argparse
import copy
import json
import math
import os
import re
import sqlite3
import statistics
import time
from collections import defaultdict

import oroboros_auditoria
import oroboros_cocina
import oroboros_eventos
import oroboros_ideas
import oroboros_hours
from oroboros_cebos import FLOOR_SHARE, depth_floor   # el precio con volumen vive con la regla de cebos

AH_CUT = 0.05
TIERS = (1.10, 1.25, 1.5, 2.0)
CONF_FACTOR = {"alta": 1.0, "media": 0.75, "baja": 0.5}
# Sin histórico para saber cuánto se vende al día, solo un lote de prueba
TRIAL_UNITS = 20          # unidades como mucho
TRIAL_INVEST = 10000      # 1 oro de inversión como mucho
LOW_CONF_SHARE = 0.3      # parte del presupuesto que puede ir a cosas de confianza baja
RISK_SHARE = 0.5          # de esa parte, lo que no es lote de prueba (reventas…) usa como mucho la mitad
MIN_MARGIN = 0.08
# Depósito de Forever (docs/hoja-de-ruta.md, fase 5): parte del precio de vendedor según la duración.
# Se devuelve al vender y se pierde si la subasta caduca o se cancela. Son las cifras de las guías;
# con DEPOSIT_MIN_SAMPLES depósitos reales apuntados por el addon, manda el porcentaje medido.
DEPOSIT_RATE = {2: 0.05, 8: 0.20, 24: 0.60}
POST_HOURS = 24           # el plan publica a 24 h (el máximo de Forever)
DEPOSIT_MIN_SAMPLES = 3
SELL_SHARE = 0.5          # parte de las ventas del día que te llevas tú (no siempre eres el más barato)
MAX_LOST_POSTS = 3.0      # tope de publicaciones perdidas por unidad
FLIP_GAP = 0.25           # reventa: salto mínimo entre lo que compras y el escalón siguiente
FLIP_MIN_MARGIN = 0.15    # reventa: margen mínimo sobre lo pagado, ya con comisión y depósitos
FLIP_MIN_PROFIT = 10000   # menos de 1 oro no merece los clics
LOW_CEIL = 1.15           # reventa: no cuento con vender más de un 15 % por encima de lo más barato de cada día
STRESS_VOL = 0.5          # prueba de esfuerzo: el lote no debe dar pérdidas si se vende la mitad de lo estimado
CRAFT_SECONDS = 3         # lo que tarda una fabricación
# Norma: nada que gane menos que farmear el mismo rato. El ritmo es el medido (farm_rate) o FARM_GPH_DEFAULT.
BUY_SECONDS = 15          # buscar y comprar un material en la subasta
VENDOR_SECONDS = 5        # comprarlo al vendedor
POST_SECONDS = 15         # publicar lo fabricado o revendido (y recoger el oro del correo)
NEUTRAL_MIN_SOLD = 1.0    # Aguasnegras → tu casa: ventas comprobadas al día en tu casa
NEUTRAL_MIN_PROFIT = 2000 # por objeto, 20 platas
NEUTRAL_MIN_TRIP = 20000  # el viaje a la subasta neutral compensa a partir de 2 oro en total
NEUTRAL_MAX_AGE = 3 * 3600  # una foto de Aguasnegras de más de 3 h ya no sirve para ir a comprar
NEUTRAL_TRIP_H = 7.33 / 60  # Ventormenta → Bahía del Botín y vuelta: 7:20 medido el 1/12 sin farmear (catalog.json, neutral_trip)
NEUTRAL_ITEM_H = 1 / 60   # comprar un objeto allí y publicarlo en tu casa: un minuto
FARM_GPH_DEFAULT = 50000  # oro por hora farmeando si no hay bastante medido (5 oro)
NEUTRAL_TRIP_COST = 1134  # vuelos de ida y vuelta (5s 67c cada uno, medido el 1/12) si catalog.json no dice otra cosa
NEUTRAL_CUT = 0.15        # comisión de la subasta neutral al vender (catalog.json, neutral_ah; sin comprobar en Forever)
NEUTRAL_DEPOSIT_MULT = 5  # y su depósito, tantas veces el de tu casa
NEUTRAL_CURVE = (100000, 250000, 500000, 1000000)   # «invirtiendo X»: 10, 25, 50 y 100 oro
COOLDOWN_USES_DAY = 2     # un enfriamiento corto no se usa cada hora: cuento con entrar dos veces al día


MIN_PRICE = 1              # cobre: más barato no se puede publicar; a ese precio no te puedes adelantar a nadie


def lost_posts(units, vol):
    """Publicaciones que caducan, de media por unidad, al vender `units` con `vol` ventas al día.
    Cada POST_HOURS vendes tu parte de las ventas (SELL_SHARE); lo que queda se vuelve a publicar y
    pierde su depósito. Con el lote dentro de lo que vendes en un día, 0. Sin ventas conocidas, 1."""
    if not units or units <= 0:
        return 0.0
    if not vol or vol <= 0:
        return 1.0
    per_post = vol * SELL_SHARE * POST_HOURS / 24
    lost, d = 0.0, 1
    while lost < MAX_LOST_POSTS:
        left = 1 - d * per_post / units
        if left <= 0:
            break
        lost += left
        d += 1
    return min(lost, MAX_LOST_POSTS)
HERE = os.path.dirname(os.path.abspath(__file__))


def money(c, signed=False):
    if c is None:
        return "?"
    neg = c < 0
    c = int(round(abs(c)))
    g, s, cu = c // 10000, (c % 10000) // 100, c % 100
    if g:
        txt = f"{g:,}".replace(",", ".") + f"g {s:02d}s"
    elif s:
        txt = f"{s}s {cu:02d}c"
    else:
        txt = f"{cu}c"
    return ("−" if neg else ("+" if signed else "")) + txt


def num(x):
    """1.0 → 1 (los SQLite REAL vuelven como float)."""
    return int(x) if isinstance(x, float) and x.is_integer() else x


def short_char(ck):
    return ck.split("-")[0]


# ----------------------------------------------------------------------
# Carga de datos
DROP_MIN_DAYS, DROP_MAX_DAYS = 0.5, 3   # separación válida entre dos datos para medir ventas/día
API_MIN_DAYS = 3          # días de fotos de la API para que sus ventas por día manden


def daily_drops(hist):
    """Bajadas de lo publicado por día entre datos seguidos del histórico.

    Cada bajada se divide por el tiempo real entre los dos datos (la hora del escaneo si está;
    si no, los días de calendario). Separaciones de menos de medio día (eso lo miden las franjas
    horarias) o de más de 3 días (demasiado vagas) no cuentan. Una subida cuenta 0.
    """
    import datetime as _d
    pts = [x for x in hist if x.get("qty") is not None]
    out = []
    for a, b in zip(pts, pts[1:]):
        if a.get("t") and b.get("t"):
            gap = (b["t"] - a["t"]) / 86400
        else:
            gap = (_d.date.fromisoformat(b["day"]) - _d.date.fromisoformat(a["day"])).days
        if DROP_MIN_DAYS <= gap <= DROP_MAX_DAYS:
            drop = max(0, a["qty"] - b["qty"]) / gap
            out.append(int(drop) if drop == int(drop) else drop)
    return out


# ----------------------------------------------------------------------
class Data:
    def __init__(self, db_path, catalog_path, now=None, archive=None):
        self.farm_gph, self.farm_est = FARM_GPH_DEFAULT, True     # main() pone el medido con set_farm
        self.farm_info = None
        con = sqlite3.connect(db_path)
        con.row_factory = sqlite3.Row
        q = lambda sql, *a: con.execute(sql, a).fetchall()
        self.now = now or int(time.time())
        self.items = {r["item_id"]: dict(r) for r in q("SELECT * FROM items")}
        self.vendor_buy = {i: r["vendor_buy"] for i, r in self.items.items() if r["vendor_buy"]}
        self.chars = {r["char"]: dict(r) for r in q("SELECT * FROM characters")}
        markets = [c["market"] for c in self.chars.values() if c["market"]]
        self.market = max(set(markets), key=markets.count) if markets else None
        self.other_markets = sorted(set(markets) - {self.market})
        self.archive = archive if archive and os.path.exists(archive) else None
        self.work_dir = os.path.dirname(os.path.abspath(db_path))
        # franjas horarias desde el archivo de escaneos (docs/franjas-horarias.md); vacío sin --archive
        self.hours = (oroboros_hours.analyze(archive, self.market)
                      if archive and os.path.exists(archive) else {})
        # ventas por día estimadas con la API de Blizzard (docs/planes/2026-11-23-api-blizzard.md)
        self.api_rates, self.api_days, self.api_calibrated = {}, 0, False
        # demanda final de la API con su confianza (sin ventas tuyas): manda sobre los escaneos
        self.api_demand = {"house_ok": False, "turnover": None, "days": 0, "items": {}}
        self.api_rule_t = None        # desde cuándo clasifica la API con la regla actual (reventa aparte)
        self.icons = {}           # {objeto: número de icono} pedidos a la API (para la página)
        if archive and os.path.exists(archive):
            import oroboros_api
            acon = sqlite3.connect(archive)
            self.icons = oroboros_api.icons(acon)
            acon.close()
        if archive and os.path.exists(archive) and self.market:
            import oroboros_api
            acon = sqlite3.connect(archive)
            house = oroboros_api.house_for_market(acon, self.market)
            if house is not None:
                self.api_rates, self.api_days = oroboros_api.sold_rates(acon, house, self.now)
                self.api_calibrated = oroboros_api.is_calibrated(acon, house)
                self.api_demand = oroboros_api.demand(acon, house, self.now)
                self.api_rule_t = oroboros_api.rule_since(acon)
            acon.close()
        # variantes de equipo y lista completa de precios de la última foto de la API (fase 5)
        self.variants, self.ladders, self.neutral = set(), {}, None
        self.variants_known = False   # ¿la última foto guardó variantes? Sin ellas, el equipo no se revende
        if archive and os.path.exists(archive) and self.market:
            import oroboros_api
            acon = sqlite3.connect(archive)
            try:
                house = oroboros_api.house_for_market(acon, self.market)
                if house is not None:
                    self.variants = oroboros_api.variant_items(acon, house)
                    self.variants_known = oroboros_api.has_variants(acon, house)
                    self.ladders = oroboros_api.ladders(acon, house)
                    nh = oroboros_api.neutral_house(acon, house)
                    if nh and nh[2]:
                        self.neutral = {"house": nh[0], "name": nh[1], "t": nh[2],
                                        "ladders": oroboros_api.ladders(acon, nh[0]),
                                        "variants": oroboros_api.variant_items(acon, nh[0]),
                                        "demand": oroboros_api.demand(acon, nh[0], self.now),
                                        "lows": neutral_lows(acon, nh[0], self.now)}
                        # para la ficha de Mercado: su historia diaria y sus franjas (docs/planes/2026-12-04-…)
                        mk = acon.execute("""SELECT m.market_id, m.key FROM api_houses h JOIN markets m USING (market_id)
                                             WHERE h.house=?""", (nh[0],)).fetchone()
                        if mk:
                            self.neutral["market"] = mk[1]
                            self.neutral["hist"] = neutral_hist(acon, mk[0])
                            self.neutral["hours"] = oroboros_hours.analyze(archive, mk[1])
            except sqlite3.OperationalError:
                pass                                    # archivo sin tablas de la API o sin la columna de variante
            acon.close()
        self.prices = {r["item_id"]: dict(r) for r in q("SELECT * FROM prices WHERE market=?", self.market)}
        self.history = defaultdict(list)
        for r in q("SELECT * FROM history WHERE market=? ORDER BY day", self.market):
            self.history[r["item_id"]].append(dict(r))
        self.inventory = defaultdict(dict)
        for r in q("SELECT * FROM inventory"):
            self.inventory[(r["char"], r["location"])][r["item_id"]] = r["count"]
        self.slots = {(r["char"], r["location"]): dict(r) for r in q("SELECT * FROM slots")}
        try:
            self.ledger = [dict(r) for r in q("SELECT * FROM ledger ORDER BY t")]
            self.positions = [dict(r) for r in q("SELECT * FROM positions")]
        except sqlite3.OperationalError:      # SQLite de una versión anterior
            self.ledger, self.positions = [], []
        try:
            self.config = {r["key"]: r["value"] for r in q("SELECT * FROM config")}
        except sqlite3.OperationalError:
            self.config = {}
        try:      # recompensa de las misiones que empiezan con un objeto (Oroboros/Misiones.lua)
            self.quest_items = {r["item_id"]: dict(r, rewards=json.loads(r["rewards"] or "[]"),
                                                   choices=json.loads(r["choices"] or "[]"))
                                for r in q("SELECT * FROM quest_items")}
        except sqlite3.OperationalError:      # SQLite de una versión anterior
            self.quest_items = {}
        self.professions = defaultdict(dict)
        for r in q("SELECT * FROM professions"):
            self.professions[r["char"]][r["profession"]] = dict(r)
        reagents = defaultdict(list)
        for r in q("SELECT * FROM reagents"):
            reagents[r["recipe_id"]].append((r["item_id"], num(r["qty"])))
        with open(catalog_path, encoding="utf-8") as fh:
            self.catalog = json.load(fh)
        cat = self.catalog.get("recipes", {})
        self.recipes = []
        for r in q("SELECT * FROM recipes"):
            extra = cat.get(str(r["recipe_id"]), {})
            self.recipes.append({
                "id": r["recipe_id"], "char": r["char"], "prof": r["profession"], "name": r["name"],
                "learned": bool(r["learned"]), "out": r["output_item"],
                "yield": num(((r["qmin"] or 1) + (r["qmax"] or r["qmin"] or 1)) / 2),
                "reagents": reagents.get(r["recipe_id"], []), "source": r["source"],
                "cd_until": r["cd_until"], "enchant": bool(r["enchant"]),
                "cooldown_h": extra.get("cooldown_h") or (24 if r["cd_until"] else None),
                "skill_req": extra.get("skill"), "learn_cost": extra.get("learn_cost"),
                "learn_note": extra.get("learn_note"),
                "difficulty": r["difficulty"],
            })
        # ProfessionDB (si el exportador la encontró): nivel requerido, origen, vendedor…
        self.pdb, self.pdb_reagents = {}, defaultdict(list)
        try:
            for r in q("SELECT * FROM pdb_recipes"):
                d = dict(r)
                d["sources"] = json.loads(d["sources"] or "{}")
                d["vendor"] = json.loads(d["vendor"] or "[]")
                self.pdb[d["recipe_id"]] = d
            for r in q("SELECT * FROM pdb_reagents"):
                self.pdb_reagents[r["recipe_id"]].append((r["item_id"], num(r["qty"])))
        except sqlite3.OperationalError:
            pass                                    # SQLite sin ProfessionDB
        # Maestro cocinero: con puntos en el talento, las recetas de cocina de ese personaje dan más de media
        for i, r in enumerate(self.recipes):
            pts = oroboros_cocina.points(self.config, r["char"])
            if pts and oroboros_cocina.is_cooking(self, r):
                self.recipes[i] = oroboros_cocina.with_points(r, pts)
        # recetas aprendidas sin enfriamiento → fuentes para fabricar intermedios
        self.craft_sources = defaultdict(list)
        for r in self.recipes:
            if r["learned"] and r["out"] and not r["cooldown_h"] and not r["enchant"]:
                self.craft_sources[r["out"]].append(r)
        # porcentaje de depósito: el medido en el juego si hay muestras; si no, el de las guías
        self.deposit_rate, self.deposit_measured = DEPOSIT_RATE[POST_HOURS], 0
        try:
            ratios = []
            for r in q("SELECT item_id, hours, qty, deposit FROM deposits"):
                vend = (self.items.get(r["item_id"]) or {}).get("vendor_sell") or 0
                if vend and r["qty"] and r["deposit"] and r["deposit"] > 1 and r["hours"] in DEPOSIT_RATE:
                    # se lleva a 24 h con la proporción entre duraciones de las guías
                    ratios.append(r["deposit"] / (r["qty"] * vend) * DEPOSIT_RATE[POST_HOURS] / DEPOSIT_RATE[r["hours"]])
            if len(ratios) >= DEPOSIT_MIN_SAMPLES:
                self.deposit_rate, self.deposit_measured = statistics.median(ratios), len(ratios)
        except sqlite3.OperationalError:
            pass                                    # SQLite de una versión anterior
        self.today = time.strftime("%Y-%m-%d", time.localtime(self.now))
        self._stats = {}
        self._src = {}
        # lo que subió cada objeto las veces que ya ha habido cada evento, y lo que sube ahora sin saber por qué
        self.event_memory, self.moves = {}, {"rows": [], "day": None}
        self.drains = {}                            # vaciadas por objeto (docs/vaciadas.md)
        if archive and os.path.exists(archive) and self.market:
            acon = sqlite3.connect(archive, timeout=30)
            try:
                self.event_memory = oroboros_eventos.learn(acon, self.market, self.catalog, self.today)
                self.moves = oroboros_eventos.moves(acon, self.market, self.today, self.name, self.variants, self.catalog)
            except sqlite3.OperationalError:
                pass                                    # archivo de una versión anterior
            import oroboros_vaciadas
            self.drains = oroboros_vaciadas.for_market(acon, self.market, self.now)
            acon.close()

    def name(self, item_id):
        it = self.items.get(item_id)
        return (it and it["name"]) or f"item:{item_id}"

    def deposit(self, item_id):
        """Depósito por unidad de una publicación de POST_HOURS (mínimo 1 cobre)."""
        vend = (self.items.get(item_id) or {}).get("vendor_sell") or 0
        return max(1.0, vend * self.deposit_rate)

    def item_by_name(self, name):
        """Objeto con ese nombre (sin mayúsculas); el de id más bajo si hay varios."""
        if not hasattr(self, "_by_name"):
            self._by_name = {}
            for i in sorted(self.items, reverse=True):
                n = self.items[i].get("name")
                if n:
                    self._by_name[n.lower()] = i
        return self._by_name.get((name or "").strip().lower())

    def stack(self, item_id):
        it = self.items.get(item_id)
        return (it and it["stack"]) or 1

    # ------------------------------------------------------------------
    # Estadísticas de mercado
    # ------------------------------------------------------------------
    def recipes_catalog_skill(self, recipe_id):
        """Nivel de la receta en catalog.json, si lo trae (manda sobre ProfessionDB)."""
        return (self.catalog.get("recipes") or {}).get(str(recipe_id), {}).get("skill")

    def stats(self, item_id):
        if item_id in self._stats:
            return self._stats[item_id]
        p = self.prices.get(item_id)
        h = self.history.get(item_id, [])
        past = [x for x in h if x["day"] < self.today]
        last7 = [x["mv"] for x in past[-7:] if x["mv"]]
        med7 = statistics.median(last7) if len(last7) >= 3 else None
        # lo más barato de cada día: a ese precio se vende de verdad. El valor de mercado (media del 15 %
        # más barato) salta al escalón de arriba cuando el de abajo es fino, y entonces engaña.
        lows = [x.get("min") or x["mv"] for x in past[-7:] if x.get("min") or x["mv"]]
        low7 = statistics.median(lows) if len(lows) >= 3 else None
        mvs = [x["mv"] for x in h[-14:] if x["mv"]]
        cv = statistics.pstdev(mvs) / statistics.mean(mvs) if len(mvs) >= 4 else None
        drops = daily_drops(h)
        vol = statistics.mean(drops) if len(drops) >= 3 else None
        vol_est = vol is None          # sin días suficientes: ventas/día supuestas, no medidas
        vol_src = "escaneos" if vol is not None else None
        vol_conf = None
        dm = getattr(self, "api_demand", None) or {}
        di = (dm.get("items") or {}).get(item_id)
        if dm.get("house_ok") and di and di["conf"] in ("media", "alta"):
            # la API mira la casa entera cada hora: con confianza propia, manda (docs/planes/2026-11-28-ventas-y-aguasnegras.md)
            vol, vol_src, vol_est, vol_conf = di["per_day"], "api", False, di["conf"]
        elif self.api_days >= API_MIN_DAYS and item_id in self.api_rates:
            api = self.api_rates[item_id]
            if self.api_calibrated:
                vol, vol_src, vol_est = api, "api", False        # comprobada con tus ventas: manda
            elif vol is None:
                vol, vol_src, vol_est = api, "api", True         # sin comprobar: estimada (lotes de prueba)
            else:
                vol = min(vol, api)     # hay medida de tus escaneos: la API sin comprobar solo puede bajarla
        qty = p["qty"] if p else 0
        if vol is None and qty:
            vol = qty * 0.1
        cur = p["mv"] if p and qty else None
        note = None
        if cur and med7:
            sell = min(cur, med7 * 1.15)
            if cur > med7 * 1.15:
                note = (f"Hoy está a {money(cur)}, muy por encima de su mediana de 7 días ({money(med7)}): "
                        f"cuento con {money(sell)} para no fiarme de un pico.")
        elif cur:
            sell = cur
        elif med7:
            sell = med7
            note = f"Ahora no hay nadie vendiendo: uso la mediana de 7 días ({money(med7)})."
        else:
            sell = None
        # con la lista completa de la API, el precio lo marca donde hay volumen, no las sueltas de abajo
        # (en lo que se vende mucho, lo más barato de cada día es un lote suelto que no dura nada)
        lad = (getattr(self, "ladders", None) or {}).get(item_id)
        floor, loose = depth_floor(lad, (vol or 0) / 24) if lad else (None, 0)
        queue_h = None
        if sell and floor:
            if sell > floor:
                sell = floor
                note = (f"El grueso empieza en {money(floor)}" + (f" (por debajo solo hay {loose:g} sueltas)" if loose else "")
                        + f": cuento con {money(floor)}.")
            if sell <= MIN_PRICE and vol:
                # al precio mínimo no te adelantas a nadie: vendes después de todo lo que ya está a ese precio
                queue_h = sum(q for pr, q in lad if pr <= MIN_PRICE) / (vol / 24)
        # sin la lista: el valor de mercado puede estar en el escalón de arriba; a ese precio no se vende si
        # cada día ha habido género más barato. Mismo techo que en las reventas.
        elif sell and low7 and sell > low7 * LOW_CEIL:
            sell = low7 * LOW_CEIL
            note = (f"Hoy está a {money(cur or med7)}, pero lo más barato de cada día ha rondado {money(low7)} en la última "
                    f"semana: cuento con {money(sell)}.")
        trend = None
        if len(mvs) >= 6:
            trend = statistics.mean(mvs[-3:]) / statistics.mean(mvs[:-3]) - 1
        days = len(h)
        if days < 4 or vol is None or (cv or 0) > 0.2 or vol < 3:
            conf = "baja"
        elif (cv or 0) > 0.12 or vol < 10 or days < 7:
            conf = "media"
        else:
            conf = "alta"
        depth = self._depth(p)
        depth_est = bool(depth) and not self._depth_real(p)
        if depth_est and conf == "alta":
            conf = "media"          # sin profundidad real (precio de Auctionator) no damos confianza alta
        age_h = (self.now - p["t"]) / 3600 if p and p["t"] else None
        st = {"min": p["min"] if p else None, "mv": cur, "qty": qty, "med7": med7, "low7": low7, "cv": cv, "vol": vol,
              "sell": sell, "sell_note": note, "trend": trend, "days": days, "conf": conf, "age_h": age_h,
              "depth": depth, "depth_est": depth_est, "src": (p or {}).get("src"), "vol_est": vol_est, "vol_src": vol_src,
              "vol_conf": vol_conf, "floor": floor, "queue_h": queue_h}
        self._stats[item_id] = st
        return st

    @staticmethod
    def _depth_real(p):
        return bool(p) and all(p.get(k) is not None for k in ("d110", "d125", "d150", "d200"))

    @staticmethod
    def _depth(p):
        if not p or not p["qty"]:
            return None
        d = [p.get("d110"), p.get("d125"), p.get("d150"), p.get("d200")]
        if any(x is None for x in d):
            d = [max(1, int(p["qty"] * f)) for f in (0.2, 0.45, 0.75, 0.95)]
        return d

    def buy_unit(self, item_id, n):
        """Coste medio y precio máximo para comprar n unidades en subasta (o None si no hay tantas)."""
        p = self.prices.get(item_id)
        st = self.stats(item_id)
        if not p or not p["qty"] or not st["depth"]:
            return None
        mn, mv = p["min"], p["mv"] or p["min"]
        for mult, d in zip(TIERS, st["depth"]):
            if n <= d:
                marginal = mn * mult
                avg = mv if mult == TIERS[0] else (mv + marginal) / 2
                return max(avg, mn), marginal
        return None

    # ------------------------------------------------------------------
    # Paso 3: de dónde sale cada material (vendedor, subasta o fabricarlo)
    # ------------------------------------------------------------------
    def best_source(self, item_id, n, stack=()):
        key = (item_id, max(1, int(math.ceil(n))), stack)
        if key in self._src:
            return self._src[key]
        opts = []
        if item_id in self.vendor_buy:
            opts.append({"method": "vendedor", "unit": self.vendor_buy[item_id]})
        ah = self.buy_unit(item_id, n)
        if ah:
            opts.append({"method": "subasta", "unit": ah[0], "max": ah[1]})
        if len(stack) < 4 and item_id not in stack:
            for r in self.craft_sources.get(item_id, []):
                crafts = math.ceil(n / r["yield"])
                children, total = [], 0
                for rid, rq in r["reagents"]:
                    c = self.best_source(rid, rq * crafts, stack + (item_id,))
                    if c is None:
                        break
                    children.append({"item": rid, "name": self.name(rid), "per_craft": rq, **c})
                    total += c["unit"] * rq
                else:
                    opts.append({"method": "fabricar", "unit": total / r["yield"], "recipe": r["id"],
                                 "recipe_name": r["name"], "char": r["char"], "yield": r["yield"],
                                 "children": children})
        if not opts:
            self._src[key] = None
            return None
        best = dict(min(opts, key=lambda o: o["unit"]))
        best["alts"] = {o["method"]: o["unit"] for o in opts}
        self._src[key] = best
        return best


HOUR_MIN_DIFF = 0.10      # una franja se menciona si se aparta ≥ 10 % de la media


def _band_txt(i):
    a, b = oroboros_hours.BANDS[i]
    return f"de {a} a {b} h"


def hour_sell_note(data, item):
    """Franja en la que más desaparece lo barato del objeto, si hay datos fiables."""
    s = oroboros_hours.summary(data.hours.get(item) or [])
    if not s or not s["avg_rate"] or s["sell_rate"] < s["avg_rate"] * (1 + HOUR_MIN_DIFF):
        return []
    return [f"Desaparece sobre todo {_band_txt(s['sell_band'])} (≈{s['sell_rate']:.0f}/h barato, frente a "
            f"{s['avg_rate']:.0f}/h de media): publica antes de esa franja."]


def hour_buy_note(data, item, name):
    """Franja en la que el objeto suele estar más barato, si hay datos fiables."""
    s = oroboros_hours.summary(data.hours.get(item) or [])
    if not s or s["cheap_band"] is None or (s["cheap_pct"] or 0) < HOUR_MIN_DIFF:
        return []
    return [f"{name}: suele estar más barato {_band_txt(s['cheap_band'])} "
            f"(−{s['cheap_pct'] * 100:.0f} % frente a la media)."]


# ----------------------------------------------------------------------
# Paso 2: evaluar una receta
# ----------------------------------------------------------------------
def evaluate(data, r, horizon_h, crafts_override=None):
    out = {"recipe": r["id"], "name": r["name"], "char": r["char"], "prof": r["prof"],
           "out_item": r["out"], "learned": r["learned"]}
    if r["enchant"] or not r["out"]:
        out["reason"] = "Encantamiento sobre equipo: no produce un objeto que se pueda vender en subasta."
        return out
    st = data.stats(r["out"])
    if not st["sell"]:
        out["reason"] = "No hay precio de venta (nunca se ha visto en subasta)."
        return out
    y = r["yield"]
    vol = st["vol"] or 0
    cap_units = vol * SELL_SHARE * horizon_h / 24      # tu parte de lo que se vende, como en las reventas
    if st["qty"]:
        cap_units = min(cap_units, max(2, st["qty"] * 0.3))
    crafts = max(1, int(cap_units / y))
    cd_note = None
    if r["cooldown_h"]:
        crafts = min(crafts, max(1, int(horizon_h // r["cooldown_h"])))
        cd_note = f"Tiene enfriamiento de {r['cooldown_h']:.0f} h: como mucho {crafts} en {horizon_h} h."
        if r["cd_until"] and r["cd_until"] > data.now:
            cd_note += f" Disponible dentro de {(r['cd_until'] - data.now) / 3600:.0f} h."

    trial = bool(st["vol_est"]) and not crafts_override
    if trial:
        crafts = min(crafts, max(1, int(TRIAL_UNITS / y)))
    if crafts_override:
        crafts = crafts_override
    nodes = None
    while crafts >= 1:
        nodes = []
        for rid, rq in r["reagents"]:
            src = data.best_source(rid, rq * crafts)
            if src is None:
                nodes = None
                break
            nodes.append({"item": rid, "name": data.name(rid), "per_craft": rq, **src})
        if nodes is not None:
            break
        crafts //= 2
    if not nodes:
        missing = [data.name(rid) for rid, rq in r["reagents"] if data.best_source(rid, rq) is None]
        out["reason"] = ("No se pueden conseguir los materiales: " + ", ".join(missing)
                         if missing else "No hay suficientes materiales en subasta.")
        return out

    cost = sum(n["unit"] * n["per_craft"] for n in nodes)
    if trial and cost * crafts > TRIAL_INVEST:
        crafts = max(1, int(TRIAL_INVEST // max(cost, 1)))
    net = st["sell"] * (1 - AH_CUT)
    # prueba de esfuerzo: las ventas por día son una estimación. Si con la mitad el depósito perdido al
    # republicar se come el margen, el lote se encoge hasta que no dé pérdidas en ese caso.
    dep_u, crafts_full = data.deposit(r["out"]), crafts
    if not crafts_override and dep_u > 0 and net * y > cost:
        while crafts > 1 and net * y - cost - dep_u * lost_posts(crafts * y, vol * STRESS_VOL) * y < 0:
            crafts = max(1, int(crafts * 0.8))
    # depósitos que se pierden por republicar lo que no se vende en un día (por fabricación)
    lost = lost_posts(crafts * y, vol)
    deposit = dep_u * lost * y
    profit = net * y - cost - deposit
    margin = profit / cost if cost else 0
    breakeven = (cost + deposit) / y / (1 - AH_CUT)
    units = num(crafts * y)
    if r.get("cook_points"):
        units = int(crafts * y + 1e-9)      # la media no es entera (1,1…) y la ruta solo lleva unidades enteras
    out.update({
        "crafts": crafts, "units": units, "yield": y, "cost": cost, "sell": st["sell"], "net": net,
        "profit": profit, "profit_total": profit * crafts, "margin": margin, "breakeven": breakeven,
        "min_sell": int(math.ceil(breakeven * 1.05)), "conf": st["conf"], "vol": st["vol"], "qty": st["qty"],
        "deposit": deposit, "vol_src": st.get("vol_src"), "vol_conf": st.get("vol_conf"),
        "cv": st["cv"], "trend": st["trend"], "tree": nodes, "cooldown_h": r["cooldown_h"],
        "investment": None, "trial": trial,
    })

    # Explicación en lenguaje llano
    parts = []
    for n in nodes:
        how = {"vendedor": "vendedor", "subasta": "subasta", "fabricar": "lo fabricas"}[n["method"]]
        parts.append(f"{n['per_craft']:g}× {n['name']} ({money(n['unit'] * n['per_craft'])}, {how})")
    per = "por unidad" if y == 1 else f"por fabricación ({y:g} unidades)"
    why = [
        f"Materiales {per}: {money(cost)} = " + " + ".join(parts) + ".",
        f"Se vende a {money(st['sell'])}{' cada una' if y != 1 else ''}; quitando el 5 % de la subasta te quedan {money(net)}.",
        f"{'Ganas' if profit > 0 else 'Pierdes'} {money(abs(profit))} {per} ({margin * 100:.0f} % sobre el coste).",
    ]
    if deposit >= 0.02 * net * y:
        why.append(f"Depósito: {money(data.deposit(r['out']))} por unidad y publicación de {POST_HOURS} h; no todo se "
                   f"vende a la primera, así que cuento {money(deposit)} perdidos por fabricación en republicar.")
    if crafts < crafts_full:
        why.append(f"Depósito alto para su margen ({money(dep_u)} por unidad y publicación, y ganas {money(net * y - cost)} "
                   f"por fabricación): con {num(crafts_full * y):g} perderías dinero si se vendiera la mitad de lo estimado. "
                   f"Lote reducido a {units:g}.")
    if trial:
        why.append(f"Aún no hay días de escaneo suficientes para saber cuánto se vende ({st['days']} días con datos): "
                   f"lote de prueba de {units:g} (como mucho {TRIAL_UNITS} unidades o {money(TRIAL_INVEST)}).")
    elif st["vol"] is not None:
        why.append(f"Hay {st['qty']} publicadas y se venden unas {st['vol']:.0f} al día (estimación). "
                   f"Propongo {units:g} en {horizon_h} h para no hundir el precio.")
    if st["sell_note"]:
        why.append(st["sell_note"])
    for n in nodes:
        if n["method"] == "fabricar" and "subasta" in n["alts"]:
            why.append(f"{n['name']}: fabricarlo tú ({money(n['unit'])}) sale más barato que comprarlo "
                       f"({money(n['alts']['subasta'])}).")
        elif n["method"] == "subasta" and "fabricar" in n["alts"]:
            why.append(f"{n['name']}: comprarlo ({money(n['unit'])}) sale más barato que fabricarlo "
                       f"({money(n['alts']['fabricar'])}).")
    if cd_note:
        why.append(cd_note)
    why += hour_sell_note(data, r["out"])
    for n in nodes:
        if n["method"] == "subasta":
            why += hour_buy_note(data, n["item"], n["name"])
    if st["cv"] is not None and st["cv"] > 0.12:
        why.append(f"Ojo: el precio se mueve mucho (±{st['cv'] * 100:.0f} % en 14 días).")
    if st["trend"] is not None and abs(st["trend"]) > 0.05:
        why.append(f"Tendencia de los últimos días: {'sube' if st['trend'] > 0 else 'baja'} "
                   f"{abs(st['trend']) * 100:.0f} %.")
    out["why"] = why
    if profit <= 0:
        out["reason"] = (f"Pierdes {money(-profit)} {per}: los materiales ({money(cost)}) cuestan más "
                         f"que lo que cobras al venderlo ({money(net * y)}).")
    elif st.get("queue_h") and st["queue_h"] > horizon_h:
        out["reason"] = (f"Está al precio mínimo ({money(MIN_PRICE)}): no puedes ponerlo más barato y delante tienes "
                         f"unos {st['queue_h'] / 24:.0f} días de ventas a ese precio. No se vendería en {horizon_h} h.")
    elif margin < MIN_MARGIN:
        out["reason"] = f"Margen demasiado pequeño ({margin * 100:.1f} %): no compensa el riesgo ni el tiempo."
    elif profit < farm_value(data, CRAFT_SECONDS):
        out["reason"] = (f"Ganas {money(profit)} por fabricación: a {CRAFT_SECONDS} s cada una son "
                         f"{money(profit * 3600 / CRAFT_SECONDS)} a la hora, menos de lo que sacas farmeando "
                         f"({money(data.farm_gph)} a la hora). No merece el tiempo.")
    return out


# ----------------------------------------------------------------------
# Rutas: reparto de stock, compras, fabricación y ventas por personaje
# ----------------------------------------------------------------------
class RoutePlan:
    def __init__(self, data, banker=None):
        self.data = data
        self.banker = banker        # personaje que hace todas las compras y ventas en subasta (o None)
        self.pool = {}
        for (ch, loc), items in data.inventory.items():
            for it, n in items.items():
                self.pool[(ch, loc, it)] = n
        self.chars = {ck: {"withdraw": defaultdict(int), "mail_in": defaultdict(int), "mail_out": [],
                           "buy": {}, "vendor": defaultdict(int), "craft": [], "sell": [], "stock_sell": [],
                           "flip_buy": [], "flip_sell": [], "spend": 0.0} for ck in data.chars}
        self.used = defaultdict(int)          # (char, loc, item) → usado por la ruta

    def clone(self):
        c = RoutePlan.__new__(RoutePlan)
        c.data = self.data
        c.banker = self.banker
        c.pool = dict(self.pool)
        c.chars = copy.deepcopy(self.chars)
        c.used = defaultdict(int, self.used)
        return c

    def take(self, item, qty, char):
        order = [(char, "bags"), (char, "bank"), ("Banda", "warband")]
        others = sorted((o for o in self.data.chars if o != char), key=lambda o: o != self.banker)
        order += [(o, l) for o in others for l in ("bags", "bank")]
        got = []
        for owner, loc in order:
            have = self.pool.get((owner, loc, item), 0)
            if have <= 0 or qty <= 0:
                continue
            n = min(have, qty)
            self.pool[(owner, loc, item)] = have - n
            self.used[(owner, loc, item)] += n
            qty -= n
            got.append((owner, loc, n))
            c = self.chars[char]
            if owner == char and loc == "bank":
                c["withdraw"][item] += n
            elif loc == "warband":
                c["withdraw"][("warband", item)] += n
            elif owner != char:
                c["mail_in"][(owner, item)] += n
                oc = self.chars[owner]
                if loc == "bank":
                    oc["withdraw"][item] += n
                oc["mail_out"].append((char, item, n))
        return got, qty

    def ship(self, frm, to, item, qty):
        """Correo entre personajes."""
        if frm == to or qty <= 0:
            return
        self.chars[frm]["mail_out"].append((to, item, qty))
        self.chars[to]["mail_in"][(frm, item)] += qty

    def expand(self, item, qty, char, node):
        got, rem = self.take(item, qty, char)
        owned = sum(n for _, _, n in got)
        if rem <= 0:
            return owned
        if node["method"] == "fabricar":
            crafter = node["char"]
            crafts = math.ceil(rem / node["yield"])
            for ch in node["children"]:
                owned += self.expand(ch["item"], ch["per_craft"] * crafts, crafter, ch)
            self.chars[crafter]["craft"].append((node["recipe"], crafts, node["recipe_name"]))
            if crafter != char:
                self.chars[crafter]["mail_out"].append((char, item, rem))
                self.chars[char]["mail_in"][(crafter, item)] += rem
        elif node["method"] == "vendedor":
            self.chars[char]["vendor"][item] += rem
            self.chars[char]["spend"] += rem * node["unit"]
        else:
            buyer = self.banker or char      # con banquero, él compra y lo envía a quien lo necesita
            b = self.chars[buyer]["buy"].setdefault(item, {"qty": 0, "max": 0, "spend": 0})
            b["qty"] += rem
            b["max"] = max(b["max"], node.get("max") or node["unit"])
            b["spend"] += rem * node["unit"]
            self.chars[buyer]["spend"] += rem * node["unit"]
            self.ship(buyer, char, item, rem)
        return owned

    def spend(self):
        return sum(c["spend"] for c in self.chars.values())


def apply_opportunity(plan, opp):
    owned = 0
    for n in opp["tree"]:
        owned += plan.expand(n["item"], n["per_craft"] * opp["crafts"], opp["char"], n)
    plan.chars[opp["char"]]["craft"].append((opp["recipe"], opp["crafts"], opp["name"]))
    seller = plan.banker or opp["char"]      # con banquero, el artesano le envía lo fabricado
    plan.ship(opp["char"], seller, opp["out_item"], opp["units"])
    plan.chars[seller]["sell"].append((opp["out_item"], opp["units"], opp["min_sell"]))
    return owned


def select(data, plan, opps, budget, horizon_h):
    chosen = []
    # inversión que necesitaría cada oportunidad por separado (lo que ya tienes no cuenta)
    for o in opps:
        t = plan.clone()
        (apply_opportunity if o["kind"] == "craft" else apply_flip)(t, o)
        o["solo_investment"] = t.spend()
    # primero lo que más gana en total, ponderado por confianza (el % no: el tiempo cuesta lo mismo)
    key = lambda o: o["profit_total"] * CONF_FACTOR[o["conf"]]
    low_cap, low_spent = budget * LOW_CONF_SHARE, 0.0
    risk_cap, risk_spent = low_cap * RISK_SHARE, 0.0       # el resto queda para lotes de prueba
    for o in sorted(opps, key=key, reverse=True):
        low = o["conf"] == "baja"
        risky = low and not o.get("trial")
        for attempt in range(3):
            secs = op_seconds(o)
            o["seconds"] = secs
            if o["profit_total"] < farm_value(data, secs):        # norma: más que farmear el mismo rato
                took = f"{secs:.0f} s" if secs < 90 else f"{round(secs / 60)} min"
                work = "comprar, fabricar y publicar" if o["kind"] == "craft" else "comprar y publicar"
                o["reason"] = (f"Ganas {money(o['profit_total'])} en unos {took} de {work}: farmeando ese rato "
                               f"sacas {money(farm_value(data, secs))}.")
                break
            trial = plan.clone()
            before = trial.spend()
            if o["kind"] == "craft":
                owned = apply_opportunity(trial, o)
            else:
                owned = apply_flip(trial, o)
            inv = trial.spend() - before
            # lo de confianza baja no puede pasar del 30 % del presupuesto en total
            limit = min(budget, before + max(0.0, low_cap - low_spent)) if low else budget
            if risky:
                limit = min(limit, before + max(0.0, risk_cap - risk_spent))
            if before + inv <= limit:
                plan.__dict__.update(trial.__dict__)
                o["investment"], o["included"] = inv, True
                o["owned_used"] = owned
                chosen.append(o)
                if low:
                    low_spent += inv
                if risky:
                    risk_spent += inv
                break
            room = limit - before
            if room <= 0 or o["crafts"] <= 1:
                break
            scale = max(0.0, room / inv) * 0.95
            new = int(o["crafts"] * scale)
            if new < 1:
                break
            if o["profit"] * new < 10000:
                break
            if o["kind"] == "craft":
                r = next(x for x in data.recipes if x["id"] == o["recipe"] and x["char"] == o["char"])
                o.update(evaluate(data, r, horizon_h, crafts_override=new))   # recalcula precios para la nueva cantidad
            else:
                o["profit_total"] = o["profit"] * new
                o["crafts"], o["units"] = new, num(new * o.get("yield", 1))
            o.setdefault("why", []).append(f"Reducido a {new} para que quepa en el presupuesto.")
        else:
            pass
        if not o.get("included"):
            o["included"] = False
            if o.get("reason") is not None:
                o["skip"] = o["reason"]
            elif risky and risk_spent >= risk_cap * 0.95:
                o["skip"] = (f"Riesgo: lo de confianza baja que no es lote de prueba ya usa su "
                             f"{LOW_CONF_SHARE * RISK_SHARE * 100:.0f} % del presupuesto (el resto, para lotes de prueba).")
            elif low and low_spent >= low_cap * 0.95:
                o["skip"] = (f"Confianza baja: ya va el {LOW_CONF_SHARE * 100:.0f} % del presupuesto "
                             "a cosas sin histórico suficiente.")
            elif low:
                o["skip"] = (f"Confianza baja: no cabe en lo que queda de la parte del presupuesto reservada a lo "
                             f"arriesgado ({LOW_CONF_SHARE * 100:.0f} %).")
            else:
                o["skip"] = "No cabe en el presupuesto."
    return chosen


# ----------------------------------------------------------------------
# Reventa (comprar barato lo que alguien ha tirado de precio)
# ----------------------------------------------------------------------
def _flip(data, char, item_id, qty, unit, max_buy, sell, conf, why, min_profit=FLIP_MIN_PROFIT):
    """Una reventa como oportunidad, ya con comisión y depósitos; None si no llega al mínimo."""
    st = data.stats(item_id)
    dep = data.deposit(item_id) * lost_posts(qty, st["vol"])
    profit = sell * (1 - AH_CUT) - unit - dep
    if profit <= 0 or profit * qty < min_profit or profit / unit < FLIP_MIN_MARGIN:
        return None
    if dep >= 0.02 * sell:
        why = why + [f"Depósito: cuento {money(dep)} perdidos por unidad en republicar lo que no se venda el primer día."]
    return {
        "kind": "flip", "char": char, "name": f"Reventa: {data.name(item_id)}", "out_item": item_id,
        "crafts": qty, "units": qty, "yield": 1, "cost": unit, "sell": sell, "net": sell * (1 - AH_CUT),
        "profit": profit, "profit_total": profit * qty, "margin": profit / unit, "conf": conf,
        "max_buy": int(math.ceil(max_buy)), "min_sell": int(math.ceil((unit + dep) * 1.1 / (1 - AH_CUT))),
        "vol": st["vol"], "qty": st["qty"],
        "why": why + hour_buy_note(data, item_id, "Para comprar") + hour_sell_note(data, item_id),
    }


def resale_price(st, ceiling):
    """A cuánto cuento con revender: bajo `ceiling` (el escalón siguiente o lo más barato de tu casa), sin
    pasar de la mediana de 7 días ni de LOW_CEIL × lo más barato de cada día. Si cada día vuelve a haber
    género al precio de hoy, ese es su precio y no hay reventa."""
    sell = min(ceiling, st["med7"])
    if st.get("low7"):
        sell = min(sell, st["low7"] * LOW_CEIL)
    return sell


def ladder_flip(data, item_id, horizon_h, char):
    """Reventa por escalones, con la lista completa de precios de la API: comprar todo lo que hay por
    debajo de un salto de precio (≥ FLIP_GAP) y volver a ponerlo justo bajo el escalón siguiente, sin
    pasar de la mediana de 7 días y sin comprar más de lo que el mercado te deja vender en el horizonte."""
    lad = data.ladders.get(item_id)
    st = data.stats(item_id)
    if not lad or len(lad) < 2 or not st["med7"] or not st["vol"] or st["vol"] < 0.5:
        return None
    cap = max(1, int(st["vol"] * SELL_SHARE * horizon_h / 24))
    if st["vol_est"]:
        cap = min(cap, TRIAL_UNITS)
    best, units, cost = None, 0, 0.0
    for (p, q), (wall, _) in zip(lad, lad[1:]):
        units += q
        cost += p * q
        if units > cap or (st["vol_est"] and cost > TRIAL_INVEST):
            break
        if wall < p * (1 + FLIP_GAP):
            continue
        sell = resale_price(st, wall * 0.99)
        conf = "media" if st["vol"] >= 5 and (st["cv"] or 0) < 0.15 and not st["vol_est"] else "baja"
        f = _flip(data, char, item_id, units, cost / units, p, sell, conf, [
            f"Hay {units} a {money(p)} o menos y lo siguiente está a {money(wall)} "
            f"({(wall / p - 1) * 100:.0f} % más caro); su mediana de 7 días es {money(st['med7'])} "
            f"y lo más barato de cada día ha rondado {money(st['low7'] or st['med7'])}.",
            f"Compras las {units} (a {money(cost / units)} de media) y las vuelves a poner a ~{money(sell)}.",
            f"Se venden unas {st['vol']:.0f} al día y cuento con que te llevas la mitad: "
            "es una oportunidad puntual (puede que alguien vuelva a publicar barato).",
        ])
        if f and (best is None or f["profit_total"] > best["profit_total"]):
            best = f
    return best


def find_flips(data, horizon_h, char):
    flips = []
    for item_id, p in data.prices.items():
        if item_id in data.variants:
            continue          # equipo con variantes: su precio por número de objeto mezcla productos distintos
        if data.ladders and not data.variants_known and (data.items.get(item_id, {}).get("stack") or 1) <= 1:
            continue          # sin variantes guardadas, lo que no se apila puede ser equipo con sufijo
        st = data.stats(item_id)
        if not p["qty"] or not st["med7"] or not st["vol"] or not st["depth"]:
            continue
        # si ayer ya estaba a este precio, es su precio nuevo y no una bajada puntual
        past = [x for x in data.history.get(item_id, []) if x["day"] < data.today and x["mv"]]
        lows = [x.get("min") or x["mv"] for x in past[-7:]]
        if lows and lows[-1] <= p["min"] * oroboros_ideas.FRESH:
            continue
        # ni un precio que viene bajando: el escalón de arriba es género viejo que ya no se vende
        if oroboros_ideas.falling(lows, p["min"]):
            continue
        if data.ladders:      # con la lista completa de la API: por escalones
            f = ladder_flip(data, item_id, horizon_h, char)
            if f:
                flips.append(f)
            continue
        if p["min"] >= st["med7"] * 0.75 or st["vol"] < 0.5:
            continue
        qty = max(1, min(st["depth"][0], int(st["vol"] * horizon_h / 24)))
        if st["vol_est"]:
            qty = max(1, min(qty, TRIAL_UNITS, int(TRIAL_INVEST // max(p["min"], 1))))
        buy = data.buy_unit(item_id, qty)
        if not buy:
            continue
        sell = resale_price(st, st["med7"] * 0.97)
        conf = "media" if st["vol"] >= 5 and (st["cv"] or 0) < 0.15 else "baja"
        f = _flip(data, char, item_id, qty, buy[0], buy[1], sell, conf, [
            f"Ahora se vende a {money(p['min'])} y su mediana de 7 días es {money(st['med7'])} "
            f"({(1 - p['min'] / st['med7']) * 100:.0f} % más barato).",
            f"Compras {qty} y las vuelves a poner a ~{money(sell)}.",
            f"Solo hay {st['depth'][0]}{' (estimado: sin búsqueda propia)' if st['depth_est'] else ''} a ese precio "
            f"y se venden unas {st['vol']:.0f} al día: "
            "es una oportunidad puntual y con riesgo (puede que el precio no vuelva).",
        ])
        if f:
            flips.append(f)
    return flips


def proven_sales(data, item_id):
    """Ventas al día comprobadas en tu casa, o None: las de tus escaneos (lo que desaparece de un día a
    otro, con 3 días o más) o las de la API cuando ya está calibrada con tus ventas reales. Las ventas
    supuestas (un 10 % de lo publicado) y las de la API sin calibrar no cuentan."""
    st = data.stats(item_id)
    return st["vol"] if st["vol"] and not st["vol_est"] else None


def neutral_lows(con, house, now, days=7):
    """Lo más barato de cada día en una casa (la de Aguasnegras) en los `days` días anteriores a hoy, de `daily`
    (lo escribe la API): {objeto: [mínimos]}. A ese precio se vende de verdad."""
    import oroboros_api
    mk = con.execute("SELECT market_id FROM api_houses WHERE house=?", (house,)).fetchone()
    out = defaultdict(list)
    if not mk:
        return {}
    for item, v in con.execute("""SELECT item_id, COALESCE(min_low, mv) FROM daily WHERE market_id=? AND day>=? AND day<?
                                  AND COALESCE(min_low, mv) IS NOT NULL ORDER BY day""",
                               (mk[0], oroboros_api._day(now - days * 86400), oroboros_api._day(now))):
        out[item].append(v)
    return dict(out)


def neutral_hist(con, market_id):
    """Historia diaria de la casa neutral: {objeto: [[día, valor de mercado, publicadas], …]} (de `daily`)."""
    out = defaultdict(list)
    for item, day, mv, qty in con.execute("""SELECT item_id, day, COALESCE(mv, min_low), qty_max FROM daily
                                             WHERE market_id=? ORDER BY day""", (market_id,)):
        out[item].append([day, mv, qty])
    return dict(out)


def neutral_item(data, item_id):
    """Lo de Aguasnegras para la ficha de Mercado: historia, franjas y ventas al día (solo con la demanda de la
    API con confianza media o alta; si no, vol None). None sin casa neutral."""
    nt = getattr(data, "neutral", None)
    if not nt:
        return None
    di = ((nt.get("demand") or {}).get("items") or {}).get(item_id)
    ok = (nt.get("demand") or {}).get("house_ok") and di and di["conf"] in ("media", "alta")
    return {"hist": (nt.get("hist") or {}).get(item_id, []), "hours": (nt.get("hours") or {}).get(item_id),
            "vol": di["per_day"] if ok else None, "vol_conf": di["conf"] if ok else None,
            "days": (nt.get("demand") or {}).get("days", 0)}


def ladder_buy(lad, n):
    """Precio medio por unidad comprando `n` unidades de una lista [(precio, unidades), …] de barato a caro;
    None si no hay bastantes."""
    if not lad or n <= 0:
        return None
    left, paid = n, 0.0
    for price, q in lad:
        take = min(left, q)
        paid += take * price
        left -= take
        if left <= 0:
            return paid / n
    return None


def neutral_recipe(data, o):
    """La receta `o` hecha toda en Aguasnegras, por fabricación: materiales comprados allí (lista de precios, sin
    comisión al comprar; lo del vendedor cuesta igual; lo intermedio, fabricado o comprado allí, lo más barato) y
    venta allí justo bajo donde empieza el volumen, con su comisión y su depósito. Solo para comparar: no cuenta
    el viaje. None sin casa neutral o sin árbol de materiales."""
    nt = getattr(data, "neutral", None)
    if not nt or not o.get("tree"):
        return None
    lads = nt.get("ladders") or {}

    def unit(node, n):
        """(precio por unidad en Aguasnegras o None, materiales que faltan allí)"""
        if node["method"] == "vendedor":
            return node["unit"], []
        buy = ladder_buy(lads.get(node["item"]), n)
        if node["method"] == "fabricar" and node.get("children"):
            y = node.get("yield") or 1
            crafts = math.ceil(n / y)
            kids = [unit(ch, ch["per_craft"] * crafts) for ch in node["children"]]
            if all(k[0] is not None for k in kids):
                made = sum(k[0] * ch["per_craft"] for k, ch in zip(kids, node["children"])) / y
                return (made if buy is None else min(buy, made)), []
            if buy is None:
                return None, [m for k in kids for m in k[1]]
        return buy, ([] if buy is not None else [node["name"]])

    crafts = o.get("crafts") or 1
    res = [unit(n, n["per_craft"] * crafts) for n in o["tree"]]
    missing = [m for r in res for m in r[1]]
    cost = None if missing else sum(r[0] * n["per_craft"] for r, n in zip(res, o["tree"]))
    ah = data.catalog.get("neutral_ah") or {}
    cut, mult = ah.get("cut", NEUTRAL_CUT), ah.get("deposit_mult", NEUTRAL_DEPOSIT_MULT)
    di = ((nt.get("demand") or {}).get("items") or {}).get(o["out_item"])
    ok = (nt.get("demand") or {}).get("house_ok") and di and di["conf"] in ("media", "alta")
    vol = di["per_day"] if ok else None
    lad = lads.get(o["out_item"])
    if lad:
        sell = depth_floor(lad, (vol or 0) / 24)[0] * 0.99
    else:
        lows = (nt.get("lows") or {}).get(o["out_item"]) or []
        sell = statistics.median(lows) if lows else None
    y = o.get("yield") or 1
    net = sell * (1 - cut) if sell else None
    # sin demanda fiable, lo que baja cada día lo publicado allí (marcado «sin confianza»)
    drops = daily_drops([{"day": h[0], "qty": h[2]} for h in (nt.get("hist") or {}).get(o["out_item"], [])[-15:]])
    rough = sum(drops) / len(drops) if vol is None and len(drops) >= 3 and sum(drops) > 0 else None
    # el depósito perdido usa las mismas ventas que se enseñan: sin ninguna cifra, lost_posts cuenta que no se vende
    # nada y se pierde un depósito entero por unidad (5/12: 18 s por lingote de oro con ~178 vendidos al día)
    deposit = data.deposit(o["out_item"]) * mult * lost_posts(crafts * y, vol or rough or 0) * y
    profit = net * y - cost - deposit if net is not None and cost is not None else None
    parts = [{"item": n["item"], "name": n["name"], "per_craft": n["per_craft"], "unit": r[0], "method": n["method"]}
             for r, n in zip(res, o["tree"])]
    return {"cost": cost, "sell": sell, "net": net, "deposit": deposit, "profit": profit,
            "profit_total": profit * crafts if profit is not None else None, "units": num(crafts * y),
            "vol": vol, "vol_conf": di["conf"] if ok else None, "vol_rough": rough,
            "parts": parts, "missing": sorted(set(missing))}


def neutral_stats(data, item_id):
    """Ventas al día y precio de venta de un objeto en Aguasnegras, o None si no se sabe lo bastante: la casa
    tiene que rotar de forma creíble, el objeto tener confianza media o alta (demand) y 3 días de precios. El
    precio, como en tu casa: bajo lo más barato de ahora y sin pasar de un 15 % sobre lo más barato de cada día."""
    nt = getattr(data, "neutral", None) or {}
    dm = nt.get("demand") or {}
    di = (dm.get("items") or {}).get(item_id)
    lows = (nt.get("lows") or {}).get(item_id) or []
    if not dm.get("house_ok") or not di or di["conf"] not in ("media", "alta") or len(lows) < 3:
        return None
    low7 = statistics.median(lows)
    lad = (nt.get("ladders") or {}).get(item_id)
    # con lista: justo por debajo de donde empieza el volumen allí (las sueltas de abajo no marcan el precio)
    sell = depth_floor(lad, di["per_day"] / 24)[0] * 0.99 if lad else low7
    return {"vol": di["per_day"], "vol_conf": di["conf"], "low7": low7, "sell": sell}


def farm_value(data, seconds):
    """Lo que sacarías farmeando `seconds` segundos: el mínimo que tiene que ganar cualquier cosa del plan."""
    return (getattr(data, "farm_gph", None) or FARM_GPH_DEFAULT) * seconds / 3600


def set_farm(data, rate):
    """Ritmo de farmeo medido: el de oroboros_farm.farm_rate (con su confianza) o un número; None deja el supuesto."""
    if isinstance(rate, dict):
        data.farm_info = rate
        rate = rate.get("gph")
    if rate:
        data.farm_gph, data.farm_est = rate, False


def _tree_seconds(nodes, crafts):
    secs = 0.0
    for n in nodes:
        if n["method"] == "fabricar":
            c = math.ceil(n["per_craft"] * crafts / (n.get("yield") or 1))
            secs += c * CRAFT_SECONDS + _tree_seconds(n.get("children") or [], c)
        elif n["method"] == "vendedor":
            secs += VENDOR_SECONDS
        else:
            secs += BUY_SECONDS
    return secs


def op_seconds(o):
    """Lo que tardas en una oportunidad: comprar cada material, fabricar (también lo intermedio) y publicar."""
    if o["kind"] != "craft":
        return BUY_SECONDS + POST_SECONDS
    return o["crafts"] * CRAFT_SECONDS + _tree_seconds(o.get("tree") or [], o["crafts"]) + POST_SECONDS


def farm_summary(data):
    """El ritmo de farmeo que usa el plan, para la página: cuánto, de dónde sale y con qué confianza."""
    info = getattr(data, "farm_info", None) or {}
    est = getattr(data, "farm_est", True)
    return {"gph": farm_value(data, 3600), "est": est, "conf": None if est else info.get("conf", "media"),
            "secs": info.get("secs"), "mobs": info.get("mobs"), "gather": info.get("gather"),
            "gph_zone": info.get("gph_zone"), "old_secs": info.get("old_secs"), "visits": info.get("visits"),
            "town_min_per_h": info.get("town_min_per_h")}


def _tranches(item_id, direction, ladder, cap, net_u, extra):
    """Escalones de la lista de origen que dejan margen: [{item, dir, price, qty, gain_u, …}], como mucho `cap`
    unidades. La lista va de barato a caro: el primero que no deja FLIP_MIN_MARGIN corta."""
    out, left = [], cap
    for p, q in ladder:
        if left <= 0 or net_u - p < p * FLIP_MIN_MARGIN:
            break
        take = min(q, left)
        out.append(dict(extra, item=item_id, dir=direction, price=p, qty=take, gain_u=net_u - p))
        left -= take
    return out


def neutral_tranches(data, horizon_h):
    """Lo que se puede llevar de una casa a otra, por escalones, en los dos sentidos:
      an_casa: comprar en Aguasnegras (sin comisión) y vender en tu casa (5 % y depósito), con tope en lo que se
               vende en tu casa durante el horizonte (ventas comprobadas: proven_sales);
      casa_an: comprar en tu casa y vender en Aguasnegras (comisión y depósito de allí, catalog.json neutral_ah),
               con tope en lo que se vende allí en un día: no vuelves a republicar.
    Solo materiales que se apilan, sin variantes, y nada que venga bajando de precio en destino."""
    nt = data.neutral or {}
    ah = data.catalog.get("neutral_ah") or {}
    cut, mult = ah.get("cut", NEUTRAL_CUT), ah.get("deposit_mult", NEUTRAL_DEPOSIT_MULT)
    nlad = nt.get("ladders") or {}
    out = []
    for item_id in sorted(set(nlad) | set(data.ladders)):
        if item_id in data.variants or item_id in (nt.get("variants") or ()) or data.stack(item_id) <= 1:
            continue
        lad, own = nlad.get(item_id), data.ladders.get(item_id)
        if lad and own:
            vol = proven_sales(data, item_id)
            st = data.stats(item_id)
            past = [x for x in data.history.get(item_id, []) if x["day"] < data.today and x["mv"]]
            if (vol and vol >= NEUTRAL_MIN_SOLD and st["med7"]
                    and not oroboros_ideas.falling([x.get("min") or x["mv"] for x in past[-7:]], own[0][0])):
                sell = resale_price(st, own[0][0] * 0.99)
                cap = max(1, int(vol * SELL_SHARE * horizon_h / 24))
                dep = data.deposit(item_id) * lost_posts(cap, vol)
                conf = st.get("vol_conf") or ("media" if vol >= 5 and (st["cv"] or 0) < 0.15 else "baja")
                out += _tranches(item_id, "an_casa", lad, cap, sell * (1 - AH_CUT) - dep,
                                 {"sell": sell, "dep_u": dep, "vol": vol, "vol_conf": conf, "vol_src": st.get("vol_src"),
                                  "src_price": lad[0][0], "dst_low": own[0][0], "med7": st["med7"]})
        if own:
            ns = neutral_stats(data, item_id)
            lows = (nt.get("lows") or {}).get(item_id) or []
            if (ns and ns["vol"] >= NEUTRAL_MIN_SOLD
                    and not oroboros_ideas.falling(lows[-7:], lad[0][0] if lad else ns["low7"])):
                cap = max(1, int(ns["vol"] * SELL_SHARE))
                dep = data.deposit(item_id) * mult * min(1.0, lost_posts(cap, ns["vol"]))
                out += _tranches(item_id, "casa_an", own, cap, ns["sell"] * (1 - cut) - dep,
                                 {"sell": ns["sell"], "dep_u": dep, "vol": ns["vol"], "vol_conf": ns["vol_conf"],
                                  "vol_src": "api", "src_price": own[0][0], "dst_low": lad[0][0] if lad else None,
                                  "low7": ns["low7"], "cut": cut, "mult": mult})
    return out


def allocate(tranches, budget, item_min):
    """Reparte `budget` (None: sin límite) entre los escalones por lo que deja cada oro (ganancia ÷ precio), de
    mayor a menor, en unidades enteras: con el oro limitado es lo que da más ganancia total. Después, lo que gana
    menos que farmear (item_min) sale y se repite sin ello, para que su oro pase a otro.
    Devuelve {"by_item": {(objeto, sentido): {units, invest, profit, max_buy}}, "invest", "gross"}."""
    drop = set()
    while True:
        left, by = budget, {}
        for tr in sorted((t for t in tranches if (t["item"], t["dir"]) not in drop),
                         key=lambda t: (-t["gain_u"] / t["price"], t["price"])):
            n = tr["qty"] if left is None else min(tr["qty"], int(left // tr["price"]))
            if n <= 0:
                continue
            b = by.setdefault((tr["item"], tr["dir"]), {"units": 0, "invest": 0.0, "profit": 0.0, "max_buy": 0})
            b["units"] += n
            b["invest"] += n * tr["price"]
            b["profit"] += n * tr["gain_u"]
            b["max_buy"] = max(b["max_buy"], tr["price"])
            if left is not None:
                left -= n * tr["price"]
        low = {k for k, b in by.items() if b["profit"] < item_min}
        if not low:
            break
        drop |= low
    return {"by_item": by, "invest": sum(b["invest"] for b in by.values()),
            "gross": sum(b["profit"] for b in by.values())}


def find_neutral(data, horizon_h, char, budget, farm_gph=None):
    """Aguasnegras y tu casa, en los dos sentidos (neutral_tranches): lo que está más barato en una que en la
    otra y se vende en destino. El oro se reparte unidad a unidad por lo que deja cada oro (allocate), con la
    norma de farmeo por objeto y por viaje, y una curva de «invirtiendo X ganas Y» para ver cuánto llevar.
    No entra en la ruta normal: hay que ir a una subasta neutral, así que va en su propia lista."""
    if farm_gph:
        set_farm(data, farm_gph)
    farm = data.farm_gph
    trip = data.catalog.get("neutral_trip") or {}
    trip_h = (trip.get("minutes") or NEUTRAL_TRIP_H * 60) / 60
    trip_cost = trip.get("cost", NEUTRAL_TRIP_COST)
    ah = data.catalog.get("neutral_ah") or {}
    # el viaje tiene que pagar los vuelos y dar más que farmear ese rato; cada objeto, más que farmear lo que cuesta
    trip_min = max(NEUTRAL_MIN_TRIP, farm * trip_h)
    item_min = max(NEUTRAL_MIN_PROFIT, farm * NEUTRAL_ITEM_H)
    out = {"house": None, "name": None, "t": None, "stale": False, "items": [], "invest": 0, "profit": 0,
           "gross": 0, "worth": False, "route": "", "budget": budget, "farm_gph": farm, "farm_est": data.farm_est,
           "trip_min": trip_min, "item_min": item_min, "trip_minutes": round(trip_h * 60), "trip_cost": trip_cost,
           "trip_cost_est": "cost" not in trip, "curve": [], "neutral_cut": ah.get("cut", NEUTRAL_CUT),
           "neutral_deposit_mult": ah.get("deposit_mult", NEUTRAL_DEPOSIT_MULT), "neutral_ah_est": not ah,
           # cuántos días lleva medidos la API con la regla actual en cada casa (hacen falta 3 para contar, 7 para media)
           "demand": {"rule_t": getattr(data, "api_rule_t", None), "min_days": 3, "med_days": 7,
                      "home": {k: (getattr(data, "api_demand", None) or {}).get(k) for k in ("days", "house_ok", "turnover")},
                      "neutral": {k: ((data.neutral or {}).get("demand") or {}).get(k) for k in ("days", "house_ok", "turnover")}}}
    nt = data.neutral
    if not nt:
        return out
    out.update({"house": nt["house"], "name": nt["name"], "t": nt["t"],
                "stale": data.now - nt["t"] > NEUTRAL_MAX_AGE})
    trs = neutral_tranches(data, horizon_h)
    plan = allocate(trs, budget, item_min)
    full = allocate(trs, None, 0)                       # lo que daría cada objeto con oro de sobra
    # curva: el mismo reparto con más o menos oro; la fila de tu oro libre, marcada
    budgets = sorted({b for b in NEUTRAL_CURVE if b < full["invest"]} | {budget}) + [None]
    for b in budgets:
        a = plan if b == budget else allocate(trs, b, item_min)
        out["curve"].append({"budget": b, "invest": a["invest"], "gross": a["gross"], "n": len(a["by_item"]),
                             "profit": a["gross"] - trip_cost if a["by_item"] else 0, "free": b == budget})
    first = {}
    for tr in trs:
        first.setdefault((tr["item"], tr["dir"]), tr)
    for key, pot in full["by_item"].items():
        item_id, direction = key
        tr = first[key]
        got = plan["by_item"].get(key)
        units = got["units"] if got else pot["units"]
        invest = got["invest"] if got else pot["invest"]
        prof = got["profit"] if got else pot["profit"]
        here, there = ("Aguasnegras", "tu casa") if direction == "an_casa" else ("tu casa", "Aguasnegras")
        if direction == "an_casa":
            why = [f"En Aguasnegras hay {pot['units']} a {money(pot['max_buy'])} o menos; en tu casa lo más barato está "
                   f"a {money(tr['dst_low'])} y su mediana de 7 días es {money(tr['med7'])}.",
                   f"Las pones en tu casa a ~{money(tr['sell'])}, menos el 5 %: se venden unas {tr['vol']:.0f} al día "
                   f"({'medido con la API' if tr.get('vol_src') == 'api' else 'medido con tus escaneos'}) y cuento con que "
                   "te llevas la mitad."]
        else:
            why = [f"En tu casa hay {pot['units']} a {money(pot['max_buy'])} o menos; en Aguasnegras lo más barato de cada "
                   f"día ha rondado {money(tr['low7'])}"
                   + (f" y ahora está a {money(tr['dst_low'])}." if tr.get("dst_low") else " y ahora no hay nadie vendiendo."),
                   f"Las pones allí a ~{money(tr['sell'])}: se venden unas {tr['vol']:.0f} al día (medido con la API) y cuento "
                   "con la mitad de un día, porque no vuelves a republicar. Lo que no se venda vuelve por correo.",
                   f"Allí la comisión es del {round(tr['cut'] * 100)} % y el depósito {tr['mult']:g} veces el de tu casa"
                   + (" (sin comprobar en Forever)." if not ah else ".")]
        f = {"kind": "neutral", "dir": direction, "char": char, "out_item": item_id, "name": data.name(item_id),
             "units": units, "crafts": units, "cost": invest / units if units else 0, "max_buy": int(math.ceil(
                 got["max_buy"] if got else pot["max_buy"])),
             "sell": tr["sell"], "src_price": tr["src_price"], "dst_price": tr["sell"],
             "gap": tr["sell"] / tr["src_price"] - 1 if tr["src_price"] else None,
             "vol_dest": tr["vol"], "vol_conf": tr["vol_conf"], "conf": tr["vol_conf"] or "baja",
             "investment": invest, "profit_total": prof, "profit": prof / units if units else 0,
             "margin": prof / invest if invest else 0, "from": here, "to": there,
             "min_sell": int(math.ceil((invest / units + tr["dep_u"]) * 1.1 / (1 - (tr.get("cut") or AH_CUT)))) if units else 0,
             "included": bool(got), "why": why}
        if got and got["units"] < pot["units"]:
            f["why"].append(f"Reducido de {pot['units']} a {got['units']} para que quepa en el oro libre.")
        if not got:
            f["skip"] = (f"Gana {money(pot['profit'])}: farmeando sacas {money(item_min)} en lo que tardas en comprarlo "
                         "y publicarlo." if pot["profit"] < item_min else f"No cabe en el oro libre ({money(budget)}).")
        out["items"].append(f)
    out["items"].sort(key=lambda f: (not f["included"], -f["profit_total"] if f["included"] else -(f["gap"] or 0)))
    inc = [f for f in out["items"] if f["included"]]
    out["invest"] = plan["invest"]
    out["gross"] = plan["gross"]
    out["profit"] = out["gross"] - trip_cost if inc else 0        # lo que queda tras pagar los vuelos
    out["worth"] = out["profit"] >= trip_min and not out["stale"]
    if inc:
        gen = time.strftime("%d/%m %H:%M", time.localtime(nt["t"]))
        home = [f for f in inc if f["dir"] == "casa_an"]
        there = [f for f in inc if f["dir"] == "an_casa"]
        lines = [f"# Viaje a Aguasnegras (subasta neutral) con {short_char(char)} — foto del {gen}"]
        if home:
            lines.append("# Antes de salir, en tu casa: lo que vas a vender allí")
            lines += [f"BUY {f['out_item']} {f['units']} {f['max_buy']}   # {f['name']} (para Aguasnegras)" for f in home]
        lines.append("NOTE Vuela a Bahía del Botín y abre la subasta.")
        if home:
            lines += [f"SELL {f['out_item']} {f['units']} {f['min_sell']}   # {f['name']}" for f in home]
        if there:
            lines += [f"BUY {f['out_item']} {f['units']} {f['max_buy']}   # {f['name']}" for f in there]
            lines.append("NOTE Vende esto en la subasta de tu facción: saldrá en la ruta del próximo plan.")
        out["route"] = "\n".join(lines) + "\n"
    return out


def cooldown_groups(data, opps):
    """Recetas que comparten enfriamiento (catalog.json, cooldown_groups): por personaje solo se puede usar
    una en cada enfriamiento, así que se queda la que más da y las demás salen con su motivo."""
    groups = data.catalog.get("cooldown_groups") or {}
    of = {int(rid): g for g, ids in groups.items() if not g.startswith("_") for rid in ids}
    best, keep, drop = {}, [], []
    for o in opps:
        k = (o.get("char"), of.get(o.get("recipe")))
        if k[1] and (k not in best or o["profit_total"] > best[k]["profit_total"]):
            best[k] = o
    for o in opps:
        k = (o.get("char"), of.get(o.get("recipe")))
        if k[1] and best[k] is not o:
            o["reason"] = (f"Comparte enfriamiento con {best[k]['name']}, que da más "
                           f"({money(best[k]['profit_total'])} frente a {money(o['profit_total'])}).")
            drop.append(o)
        else:
            keep.append(o)
    return keep, drop


def apply_flip(plan, f):
    c = plan.chars[f["char"]]
    c["flip_buy"].append((f["out_item"], f["units"], f["max_buy"]))
    c["flip_sell"].append((f["out_item"], f["units"], f["min_sell"]))
    c["spend"] += f["cost"] * f["units"]
    return 0


# ----------------------------------------------------------------------
# Paso 4: qué aprender
# ----------------------------------------------------------------------
NEW_PROF_TOP = 30           # «si cambiaras de profesión»: las mejores 30


WATCH_UNITS = 30        # un pergamino está «a buen precio» si se paga con estas unidades vendidas…
WATCH_QUART = 0.25      # …y además está en el cuarto más barato de su historial por horas
WATCH_HOURS = 24        # horas de historial mínimas para fiarse de ese cuarto
WATCH_MIN_DAY = 10000   # cobre al día: por debajo de un oro, vigilarlo es ruido


def watch_history(data, items):
    """Por objeto, (precio del cuarto más barato, mínimo) de sus horas en la API de tu casa. Sin archivo, {}."""
    out = {}
    if not data.archive or not items:
        return out
    con = sqlite3.connect(data.archive, timeout=30)
    try:
        h = con.execute("SELECT h.house FROM api_houses h JOIN markets m USING (market_id) WHERE m.key=?",
                        (data.market,)).fetchone()
        if not h:
            return out
        for it in items:
            ps = sorted(r[0] for r in con.execute(
                "SELECT min FROM api_item_hour WHERE house=? AND item_id=? AND min>0", (h[0], it)))
            if len(ps) >= WATCH_HOURS:
                out[it] = (ps[int(len(ps) * WATCH_QUART)], ps[0])
    except sqlite3.OperationalError:
        pass                                    # archivo sin las tablas de la API
    finally:
        con.close()
    return out


def watch_manual(data):
    """Lo que el usuario vigila a mano fuera del juego: work/vigilar.json, {"objeto": objetivo en cobre o null}.
    Con null el objetivo es el cuarto más barato de su historial. Sin archivo, {}."""
    try:
        with open(os.path.join(getattr(data, "work_dir", None) or "", "vigilar.json"), encoding="utf-8") as fh:
            return {int(k): v for k, v in json.load(fh).items() if str(k).isdigit()}
    except (OSError, ValueError, AttributeError):
        return {}


def watch_list(data, learn):
    """Vigilados: los pergaminos de las recetas que ganan dinero, que tu personaje ya puede aprender y que
    solo se consiguen (o salen más baratos) en la subasta. `target` = lo que se paga con WATCH_UNITS unidades,
    sin pasar del cuarto más barato de su historial; `hit` = hoy está a ese precio o menos."""
    rows = {}
    for e in learn:
        it = e.get("scroll")
        if (not it or e.get("new_profession") or e.get("reach") != "ok" or (e.get("daily_profit") or 0) < WATCH_MIN_DAY
                or (e.get("profit") or 0) <= 0 or it in rows):
            continue
        if e.get("learn_vendor") and (not e.get("learn_ah") or e["learn_vendor"] <= e["learn_ah"]):
            continue                            # el vendedor lo da más barato: no hay nada que vigilar
        rows[it] = {"item": it, "name": data.name(it), "recipe": e["recipe"], "recipe_name": e["name"],
                    "prof": e["prof"], "char": e.get("char"), "profit": e["profit"],
                    "daily_profit": e["daily_profit"], "price": e.get("learn_ah"), "qty": e.get("learn_ah_qty") or 0,
                    "pays": e["profit"] * WATCH_UNITS}
    manual = watch_manual(data)
    for it, target in manual.items():           # materiales y demás: sin receta, el objetivo sale del historial
        p = data.prices.get(it)
        rows[it] = {"item": it, "name": data.name(it), "manual": True, "fixed": target,
                    "price": (p["min"] or p["mv"]) if p and p["qty"] else None, "qty": p["qty"] if p else 0}
    hist = watch_history(data, list(rows))
    for it, w in rows.items():
        low, lo = hist.get(it, (None, None))
        w["low"], w["min"] = low, lo
        if w.get("manual"):
            w["target"] = int(w["fixed"]) if w["fixed"] else int(low) if low else None
            w["pay_units"] = None
        else:
            w["target"] = int(min(w["pays"], low) if low else w["pays"])
            w["pay_units"] = math.ceil(w["price"] / w["profit"]) if w["price"] else None
        w["hit"] = bool(w["price"] and w["target"] and w["price"] <= w["target"])
    return sorted(rows.values(), key=lambda w: (not w["hit"], not w.get("manual"), -(w.get("daily_profit") or 0)))


def pdb_source_text(info):
    """Dónde se aprende una receta, en una línea, a partir de ProfessionDB."""
    if not info:
        return None
    parts, src = [], info.get("sources") or {}
    if info.get("acquire") == 1:
        parts.append("se aprende con la profesión")
    if "t" in src:
        parts.append("instructor")
    if "v" in src:
        vs = info.get("vendor") or []
        best = next((v for v in vs if v[1]), vs[0] if vs else None)
        txt = "vendedor" if not best else f"vendedor {best[0]}" + (f" ({money(best[1])})" if best[1] else "")
        if len(vs) > 1:
            txt += f" y {len(vs) - 1} más"
        parts.append(txt)
    if "q" in src:
        parts.append("misión")
    if "c" in src:
        parts.append("contenedor")
    if "d" in src:
        parts.append(f"botín ({src['d']} criaturas)" if src["d"] > 1 else "botín")
    return " · ".join(parts) or None


PAYBACK_SLOW = 14       # días: más allá, el mercado de hoy ya no vale para decidir


def pdb_vendor_cost(info):
    return next((v[1] for v in (info or {}).get("vendor") or [] if v[1]), None)


def scroll_price(data, info):
    """Lo que cuesta hoy en la subasta el objeto que enseña la receta: (objeto, precio, a la venta)."""
    it = (info or {}).get("scroll")
    p = data.prices.get(it) if it else None
    if not p or not p["qty"]:
        return it, None, 0
    return it, p["min"] or p["mv"], p["qty"]


def learn_suggestions(data, horizon_h):
    out = []
    cands = []
    gold = sum(c["money"] or 0 for c in data.chars.values())
    for r in data.recipes:
        if r["learned"]:
            continue
        info = data.pdb.get(r["id"])
        if info and info["hidden"]:
            continue                                # nunca existió en el juego
        if info:
            r = dict(r)
            r["skill_req"] = r.get("skill_req") or info["required_skill"]
            r["borrowed"] = bool(info["req_borrowed"]) and not data.recipes_catalog_skill(r["id"])
            r["learn_cost"] = r.get("learn_cost") or pdb_vendor_cost(info)
            r["source"] = r.get("source") or pdb_source_text(info)
            r["scroll"], r["learn_ah"], r["learn_ah_qty"] = scroll_price(data, info)
        cands.append(r)
    my_profs = {p for profs in data.professions.values() for p in profs}
    if data.pdb:
        for rid, info in data.pdb.items():
            out_item = info["crafted_item"]
            if (info["profession"] in my_profs or info["hidden"] or not out_item
                    or out_item not in data.prices or not data.pdb_reagents.get(rid)):
                continue
            extra = data.catalog.get("recipes", {}).get(str(rid), {})
            cands.append({"id": rid, "char": None, "prof": info["profession"],
                          "name": info["name"] or data.name(out_item), "learned": False, "out": out_item,
                          "yield": 1, "reagents": data.pdb_reagents[rid], "source": pdb_source_text(info),
                          "cd_until": None, "enchant": False, "cooldown_h": extra.get("cooldown_h"),
                          "skill_req": extra.get("skill") or info["required_skill"],
                          "learn_cost": extra.get("learn_cost") or pdb_vendor_cost(info),
                          "learn_note": extra.get("learn_note"), "new_profession": True,
                          "borrowed": bool(info["req_borrowed"])})
    for prof, info in ({} if data.pdb else data.catalog.get("professions", {})).items():
        if any(prof in p for p in data.professions.values()):
            continue
        for rid, cr in info.get("recipes", {}).items():
            cands.append({"id": int(rid), "char": None, "prof": prof, "name": cr["n"], "learned": False,
                          "out": cr["out"], "yield": cr.get("yield", 1), "reagents": [tuple(x) for x in cr["r"]],
                          "source": cr.get("src"), "cd_until": None, "enchant": False,
                          "cooldown_h": cr.get("cooldown_h"), "skill_req": cr.get("skill"),
                          "learn_cost": cr.get("learn_cost"), "learn_note": info.get("level_note"),
                          "new_profession": True})
    for r in cands:
        e = evaluate(data, r, 24)
        if "profit" not in e:
            e.update({"daily_profit": None})
        else:
            # como en la ruta: de lo que se vende al día, cuento con que te llevas tu parte, no todo
            per_day = (e["vol"] or 0) * SELL_SHARE / r["yield"]
            if r["cooldown_h"]:
                per_day = min(per_day, 24 / r["cooldown_h"], COOLDOWN_USES_DAY)
            # no fabricas al día más de lo que tu oro compra: lo vendido se cobra después
            afford = gold / e["cost"] if e.get("cost") and e["cost"] > 0 else None
            e["afford"] = afford
            if afford is not None and (afford < 1 or afford < per_day):
                per_day, e["gold_cap"] = (afford if afford >= 1 else 0.0), True
            e["per_day"] = per_day
            e["income"] = bool(r["cooldown_h"])
            e["daily_profit"] = e["profit"] * per_day if e["profit"] > 0 else e["profit"] * per_day
        cost = r.get("learn_cost")
        if cost is None and r.get("source"):
            m = re.search(r"(\d+)g(?:\s*(\d+)s)?", r["source"])
            if m:
                cost = int(m.group(1)) * 10000 + int(m.group(2) or 0) * 100
        # el pergamino en la subasta: muchas recetas solo salen de botín o de un vendedor lejano
        vendor, ah = cost, r.get("learn_ah")
        cost = min(c for c in (vendor, ah) if c) if (vendor or ah) else None
        e["learn_cost"] = cost
        e["learn_how"] = None if not cost else "subasta" if cost == ah and cost != vendor else "vendedor"
        e["learn_vendor"], e["learn_ah"], e["learn_ah_qty"] = vendor, ah, r.get("learn_ah_qty") or 0
        e["scroll"] = r.get("scroll")
        e["source"] = r.get("source")
        e["learn_note"] = r.get("learn_note")
        e["new_profession"] = r.get("new_profession", False)
        skill = None
        if r["char"]:
            skill = (data.professions.get(r["char"], {}).get(r["prof"]) or {}).get("skill")
        e["skill"], e["skill_req"] = skill, r.get("skill_req")
        e["skill_gap"] = max(0, (r.get("skill_req") or 0) - (skill or 0)) if skill is not None and r.get("skill_req") else None
        # ¿Te llega el nivel? En Forever el juego no da el nivel que pide una receta no aprendida.
        # relativeDifficulty 1-3 (media, fácil, trivial) = ya está a tu alcance; 0 es ambiguo
        # (naranja, o muy por encima de tu nivel).
        if r.get("new_profession"):
            e["reach"] = "nueva"
        elif r.get("skill_req") and skill is not None:
            e["reach"] = "ok" if skill >= r["skill_req"] else "falta"
        elif r.get("difficulty") in (1, 2, 3):
            e["reach"] = "ok"
        else:
            e["reach"] = "desconocido"
        dp = e.get("daily_profit")
        # sin saber lo que cuesta aprenderla no hay plazo: decir «menos de un día» sería inventarlo
        e["payback_days"] = (cost / dp) if (cost and dp and dp > 0) else None
        e["pay_units"] = math.ceil(cost / e["profit"]) if cost and (e.get("profit") or 0) > 0 else None
        if r.get("new_profession"):
            e["payback_days"] = None        # subir la profesión cuesta oro y tiempo que aquí no se cuentan
        verdict = []
        if dp is None:
            verdict.append(e.get("reason", "Sin datos suficientes."))
        elif e.get("gold_cap") and not e["per_day"]:
            verdict.append(f"No te llega el oro: los materiales de una sola fabricación cuestan {money(e['cost'])} y entre "
                           f"todos tus personajes tienes {money(gold)}.")
        elif dp <= 0:
            verdict.append(f"Hoy no compensa: {e.get('reason', 'pierde dinero')}")
        else:
            if e.get("income"):
                verdict.append(f"Renta: tiene {r['cooldown_h']:g} h de enfriamiento y cada uso deja {money(e['profit'])}: "
                               f"unos {money(dp)} al día con {e['per_day']:.1f} usos al día.")
            elif e.get("gold_cap"):
                verdict.append(f"≈{money(dp)} al día (fabricando ~{e['per_day']:.1f}/día: lo que tu oro, {money(gold)}, "
                               f"compra en un día; cada fabricación cuesta {money(e['cost'])}).")
            else:
                verdict.append(f"≈{money(dp)} al día (fabricando ~{e['per_day']:.1f}/día: la mitad de lo que se vende hoy).")
            if r.get("new_profession"):
                verdict.append("Profesión nueva: subirla" + (f" hasta {r['skill_req']}" if r.get("skill_req") else "")
                               + " cuesta materiales y tiempo que aquí no se cuentan.")
            elif cost:
                pb = e["payback_days"]
                where = (f"El pergamino cuesta {money(cost)} en la subasta ({e['learn_ah_qty']} a la venta)"
                         if e["learn_how"] == "subasta" else f"Aprenderla cuesta {money(cost)} en el vendedor")
                units = f" con {e['pay_units']} unidades vendidas," if e.get("pay_units") else ""
                verdict.append(f"{where}: se paga{units} en "
                               + ("menos de un día." if pb < 1 else f"{pb:.1f} días."))
                if e["learn_how"] == "vendedor" and ah:
                    verdict.append(f"En la subasta el pergamino está a {money(ah)}: más caro que el vendedor.")
                if pb > PAYBACK_SLOW:
                    verdict.append(f"Tarda más de {PAYBACK_SLOW} días en pagarse y el precio de hoy no dura tanto: "
                                   "no la compres por esto.")
            else:
                verdict.append("Se aprende en el instructor: lo que cobra no está en los datos."
                               if "instructor" in (r.get("source") or "") or "profesión" in (r.get("source") or "")
                               else "No sé lo que cuesta aprenderla: ni vendedor con precio ni pergamino en la subasta.")
            if e["skill_gap"]:
                verdict.append(f"Te faltan {e['skill_gap']} puntos de {r['prof']} ({skill}/{r['skill_req']}).")
            elif skill is not None and r.get("skill_req"):
                verdict.append(f"Ya tienes el nivel ({skill}/{r['skill_req']}).")
            if e["reach"] == "desconocido":
                verdict.append("No sé qué nivel pide: en Forever el juego no lo dice y puede estar muy por "
                               "encima del tuyo. Compruébalo antes de buscarla.")
            if data.stats(r["out"]).get("vol_est") if r.get("out") else False:
                verdict.append("Ventas por día supuestas: aún no hay días de escaneo suficientes.")
            if r.get("learn_note"):
                verdict.append(r["learn_note"])

        if r.get("source"):
            verdict.append(f"Dónde: {r['source']}.")
        if r.get("borrowed") and r.get("skill_req"):
            verdict.append("El nivel requerido viene de Vanilla: en Forever puede ser otro.")
        e["verdict"] = verdict
        out.append(e)
    # enfriamiento compartido: las rentas de un mismo grupo no se suman; vale la mejor
    groups = data.catalog.get("cooldown_groups") or {}
    of = {int(rid): g for g, ids in groups.items() if not g.startswith("_") for rid in ids}
    best = {}
    for e in out:
        k = (e.get("char"), of.get(e.get("recipe")))
        if k[1] and e.get("income") and (e.get("daily_profit") or 0) > 0 \
                and (k not in best or e["daily_profit"] > best[k]["daily_profit"]):
            best[k] = e
    for e in out:
        k = (e.get("char"), of.get(e.get("recipe")))
        if k in best and e.get("income") and best[k] is not e:
            e["income_shared"] = best[k]["name"]
            e["verdict"].append(f"Comparte enfriamiento con {best[k]['name']}, que da más: no se suman, se usa una u otra.")
    out.sort(key=lambda e: (e.get("reach") == "desconocido", e.get("daily_profit") is None,
                            -(e.get("daily_profit") or -1e12)))
    # «si cambiaras de profesión»: solo las mejores, para que la página no se llene de miles de recetas
    keep, n_new = [], 0
    for e in out:
        if e.get("new_profession"):
            n_new += 1
            if n_new > NEW_PROF_TOP:
                continue
        keep.append(e)
    out = keep
    return out


# ----------------------------------------------------------------------
# Paso 3 (tabla): transformaciones
# ----------------------------------------------------------------------
def transformations(data):
    rows = []
    for item_id, recipes in data.craft_sources.items():
        src = data.best_source(item_id, 1)
        if not src or "fabricar" not in src["alts"]:
            continue
        craft = src["alts"]["fabricar"]
        buy = src["alts"].get("subasta") or src["alts"].get("vendedor")
        st = data.stats(item_id)
        net = st["sell"] * (1 - AH_CUT) if st["sell"] else None
        r = recipes[0]
        chain = " + ".join(f"{q:g}× {data.name(i)}" for i, q in r["reagents"]) + f" → {data.name(item_id)}"
        rows.append({
            "item": item_id, "name": data.name(item_id), "recipe": r["name"], "char": short_char(r["char"]),
            "chain": chain, "craft": craft, "buy": buy, "net": net,
            "saving": (buy - craft) if buy else None,
            "value_added": (net - craft) if net else None,
            "depth": _chain_depth(src),
            "advice": (
                "Fabrícalo: sale más barato que comprarlo." if buy and craft < buy * 0.97 else
                "Cómpralo: fabricarlo no ahorra." if buy and craft >= buy else
                "Casi igual: compra si tienes prisa."),
        })
    rows.sort(key=lambda r: -(r["value_added"] or -1e12))
    return rows


def _chain_depth(node):
    if node.get("method") != "fabricar":
        return 0
    return 1 + max((_chain_depth(c) for c in node["children"]), default=0)


# ----------------------------------------------------------------------
# Qué tienes
# ----------------------------------------------------------------------
QUEST_SCROLL = "Libranza del artesano:"     # pergaminos que dan una misión de fabricación
FLOOR = 0.85                                # no publicar por debajo del 85 % del precio recomendado


def _sell_value(data, item):
    """Lo que sacas por una unidad: subasta neta o vendedor, lo que sea más."""
    st = data.stats(item)
    ah = st["sell"] * (1 - AH_CUT) if st["sell"] else 0
    return max(ah, (data.items.get(item) or {}).get("vendor_sell") or 0)


def quest_scroll(data, item, sell, owned):
    """¿Vender la libranza o cumplir su misión? None si el objeto no da una misión.
    sell: lo que sacas vendiéndola (neto); owned: {objeto: cantidad} del personaje."""
    name = data.name(item)
    qi = data.quest_items.get(item)
    if not qi and not name.startswith(QUEST_SCROLL):
        return None
    want = name.split(":", 1)[1].strip() if name.startswith(QUEST_SCROLL) else None
    req = data.item_by_name(want) if want else None
    obj = (qi or {}).get("objective") or ""
    m = re.search(r"\b(\d{1,3})\b", obj)
    qty, qty_est = (int(m.group(1)), False) if m and int(m.group(1)) > 0 else (1, True)
    cost, how = None, None
    if req:
        if owned.get(req, 0) >= qty:
            cost, how = _sell_value(data, req) * qty, "ya lo tienes: cuento lo que sacarías vendiéndolo"
        else:
            src = data.best_source(req, qty)
            if src:
                cost = src["unit"] * qty
                how = {"fabricar": "fabricándolo", "subasta": "comprándolo en subasta",
                       "vendedor": "comprándolo al vendedor"}[src["method"]]
    out = {"req": req, "req_name": data.name(req) if req else want, "qty": qty, "qty_est": qty_est,
           "cost": cost, "sell": sell, "reward": None, "gain": None, "known": bool(qi)}
    what = (f"{qty}× {out['req_name']}" + (" (cantidad supuesta)" if qty_est else "")) if out["req_name"] \
        else "lo que pide"
    cost_txt = f"{what} cuesta {money(cost)} ({how})" if cost is not None else f"no sé cuánto cuesta {what}"
    if qi:
        items = sum(_sell_value(data, i) * n for i, n in qi["rewards"])
        choice = max((_sell_value(data, i) * n for i, n in qi["choices"]), default=0)
        reward = (qi["money"] or 0) + items + choice
        gain = reward - (cost or 0)
        out["reward"], out["gain"] = reward, gain
        parts = [money(qi["money"])] if qi["money"] else []
        if qi["rewards"]:
            parts.append("objetos por " + money(items))
        if choice:
            parts.append("a elegir, lo mejor vale " + money(choice))
        da = ("da " + ", ".join(parts)) if parts else "no da oro ni objetos"
        xp = f" (y {num(qi['xp'])} de experiencia, que aquí no se pasa a oro)" if qi.get("xp") else ""
        if gain > (sell or 0):
            out["action"] = "cumplir"
            out["why"] = (f"Cúmplela: {da}{xp}; {cost_txt}. Ganas {money(gain)}, más que vendiéndola "
                          f"({money(sell or 0)}).")
        else:
            out["action"] = "subasta" if sell else "nada"
            out["why"] = (f"Véndela: la misión {da}{xp} y {cost_txt}; te deja {money(gain)} y venderla "
                          f"{money(sell or 0)}.")
    elif sell and cost is not None and cost >= sell:
        out["action"] = "subasta"
        out["why"] = (f"Véndela: {cost_txt}, más de lo que sacas vendiéndola ({money(sell)}). "
                      "Solo compensaría si la recompensa diera mucho.")
    else:
        out["action"] = "mirar"
        out["why"] = (f"Ábrela en el juego (clic derecho y mira la ventana, sin aceptar) para que se apunte la "
                      f"recompensa. Venderla da {money(sell or 0)}; {cost_txt}.")
    return out


def inventory_view(data, plan, learn, horizon_h, positions=None, bets=None):
    positions, bets = positions or {}, bets or {}
    reserve = {}

    def walk(nodes, why):
        for n in nodes or []:
            reserve.setdefault(n["item"], why)
            walk(n.get("children"), why)

    for r in data.recipes:     # materiales de recetas con enfriamiento: se usan cada día
        if r["learned"] and r["cooldown_h"]:
            for it, _ in r["reagents"]:
                reserve.setdefault(it, f"{r['name']} (enfriamiento: lo usarás en la próxima)")
    for e in learn[:6]:
        if e.get("daily_profit") and e["daily_profit"] > 0 and (e.get("payback_days") or 0) <= 7 \
                and not e.get("new_profession"):
            walk(e.get("tree"), f"{e['name']}, que te conviene aprender")
    owners = list(data.chars) + ["Banda"]
    views = []
    for ow in owners:
        locs = ("bags", "bank") if ow != "Banda" else ("warband",)
        entries = []
        owned = defaultdict(int)
        for loc in locs:
            for item, count in data.inventory.get((ow, loc), {}).items():
                owned[item] += count
        for loc in locs:
            for item, count in sorted(data.inventory.get((ow, loc), {}).items()):
                st = data.stats(item)
                ah = st["sell"] * (1 - AH_CUT) if st["sell"] else None
                if ah:      # menos los depósitos que se pierden si no cabe en las ventas de un día
                    ah = max(0.0, ah - data.deposit(item) * lost_posts(count, st["vol"]))
                vend = (data.items.get(item) or {}).get("vendor_sell") or 0
                used = plan.used.get((ow, loc, item), 0)
                free = count - used
                unit = max(ah or 0, vend)
                stack = data.stack(item)
                slots = math.ceil(count / stack)
                scroll = quest_scroll(data, item, ah, owned)
                if used and free <= 0:
                    action, why = "ruta", f"La ruta usa las {used}."
                elif item in positions:
                    action, why = "cartera", "Apuesta abierta. " + positions[item]["advice"]
                elif item in bets and ah:
                    action, why = "guardar", (f"Guárdalo: hoy hay señal de compra ({bets[item]}); "
                                              "mira la pestaña Ideas antes de venderlo.")
                elif item in reserve:
                    action, why = "guardar", f"Guárdalo: es material de {reserve[item]}."
                elif scroll:
                    action, why = scroll["action"], scroll["why"]
                elif ah and ah >= vend * 1.2 and (st["vol"] or 0) >= 1:
                    action = "subasta"
                    why = "Véndelo en subasta."
                    if used:
                        why = f"La ruta usa {used}; el resto ({free}) véndelo en subasta."
                elif vend:
                    action = "vendedor"
                    why = f"Al vendedor: {money(vend)} cada uno" + vendor_reason(ah, vend, st["vol"])
                else:
                    action, why = "nada", "Sin valor de venta conocido."
                if used and action in ("guardar", "vendedor", "nada", "mirar", "cumplir"):
                    why = f"La ruta usa {used}; con el resto ({free}): " + why[0].lower() + why[1:]
                # a qué precio publicarlo y cuántas se venden: lo mismo que usa el plan
                price = st["sell"] if action == "subasta" else None
                if price:
                    why += sale_hint(data, item, ah)
                entries.append({"item": item, "name": data.name(item), "loc": loc, "count": count, "used": used,
                                "free": free, "unit": unit, "ah": ah, "vendor": vend, "total": unit * count,
                                "slots": slots, "per_slot": unit * count / slots if slots else 0,
                                "action": action, "why": why, "price": price,
                                "floor": price * FLOOR if price else None,
                                "vol": st["vol"] if price else None,
                                "vol_est": bool(st.get("vol_est")) if price else None, "scroll": scroll})
        slot_info = {loc: data.slots.get((ow, loc)) for loc in locs}
        views.append({"owner": ow, "short": short_char(ow) if ow != "Banda" else "Banco de banda",
                      "money": (data.chars.get(ow) or {}).get("money"), "slots": slot_info, "items": entries,
                      "value": sum(e["total"] for e in entries)})
    return views, reserve


def vendor_reason(ah, vend, vol):
    """Por qué al vendedor y no a subasta (la subasta tiene que dar un 20 % más y venderse a diario)."""
    if not ah:
        return " (no se vende en subasta)."
    if ah <= vend:
        return f" (en subasta solo sacas {money(ah)})."
    if (vol or 0) < 1:
        return f". En subasta sacarías {money(ah)}, pero se vende menos de uno al día."
    return (f". En subasta sacarías {money(ah)}, menos de un 20 % más: no compensa el depósito ni la espera.")


def sale_hint(data, item, ah):
    """« Publícalo a X (~Y neto) y no bajes de Z. Se venden ~N al día.»"""
    st = data.stats(item)
    return (f" Publícalo a {money(st['sell'])} cada uno (~{money(ah)} neto) y no bajes de "
            f"{money(st['sell'] * FLOOR)}. Se venden ~{st['vol'] or 0:.0f} al día"
            + (" (supuesto: aún faltan días de datos)." if st.get("vol_est") else "."))


def add_stock_sales(data, plan, views, horizon_h):
    def selling(item):
        tot = 0
        for c in plan.chars.values():
            tot += sum(q for i, q, _ in c["sell"] + c["stock_sell"] + c["flip_sell"] if i == item)
        return tot

    richest = plan.banker or max(data.chars, key=lambda k: data.chars[k]["money"] or 0)
    for v in views:
        banda = v["owner"] == "Banda"
        holder = richest if banda else v["owner"]
        seller = plan.banker or holder
        c, cs = plan.chars[holder], plan.chars[seller]
        # lo que tiene el personaje de cada objeto (bolsas + banco): «vale muy poco» se decide con el total
        owned_free = defaultdict(int)
        for e in v["items"]:
            if e["action"] == "subasta":
                owned_free[e["item"]] += max(0, e["free"])
        for e in v["items"]:
            if e["action"] == "subasta" and e["free"] > 0:
                st = data.stats(e["item"])
                cap = st["vol"] * horizon_h / 24 if st["vol"] else e["free"]
                if st["qty"]:
                    cap = min(cap, max(2, st["qty"] * 0.3))
                already = selling(e["item"])
                q = min(e["free"], int(cap - already))
                if q <= 0:
                    e["action"] = "esperar"
                    e["why"] = (f"La ruta ya vende {num(already)}; guarda estas y véndelas más adelante "
                                "para no hundir el precio.")
                    continue
                if e["ah"] * owned_free[e["item"]] < 2000:
                    e["action"] = "vendedor"
                    e["why"] = (f"Vale muy poco ({money(e['ah'] * e['free'])} en total): véndelo al vendedor "
                                "o tíralo para liberar hueco.")
                    c.setdefault("to_vendor", []).append((e["item"], e["free"], e["loc"]))
                    continue
                if e["loc"] == "bank":
                    c["withdraw"][e["item"]] += q
                elif e["loc"] == "warband":
                    c["withdraw"][("warband", e["item"])] += q
                if seller != v["owner"]:
                    e["why"] += f" Lo vende {short_char(seller)}."
                plan.ship(holder, seller, e["item"], q)
                for k, (i, qq, mn) in enumerate(cs["sell"]):
                    if i == e["item"]:
                        cs["sell"][k] = (i, num(qq + q), mn)
                        break
                else:
                    cs["stock_sell"].append((e["item"], q, int(e["ah"] / (1 - AH_CUT) * FLOOR)))
                e["sell_now"] = q
                if q < e["free"]:
                    e["why"] += f" Vende {q} ahora y el resto más adelante (el mercado no absorbe más)."
            elif e["action"] == "vendedor" and e["free"] > 0:
                c.setdefault("to_vendor", []).append((e["item"], e["free"], e["loc"]))


def add_position_sales(data, plan, views, positions):
    """Apuestas que toca vender (objetivo, stop o fecha): a la ruta de quien las tenga."""
    richest = plan.banker or max(data.chars, key=lambda k: data.chars[k]["money"] or 0)
    for item, pos in positions.items():
        if not pos["sell"]:
            continue
        left = pos["qty"]
        floor = int(pos["mv"] * (0.85 if pos["status"] == "stop" else 0.92))
        for v in views:
            holder = richest if v["owner"] == "Banda" else v["owner"]
            c = plan.chars[holder]
            for e in v["items"]:
                if e["item"] != item or e["action"] != "cartera" or left <= 0:
                    continue
                q = int(min(e["free"], left))
                left -= q
                if e["loc"] == "bank":
                    c["withdraw"][item] += q
                elif e["loc"] == "warband":
                    c["withdraw"][("warband", item)] += q
                seller = plan.banker or holder
                plan.ship(holder, seller, item, q)
                plan.chars[seller].setdefault("pos_sell", []).append((item, q, floor, pos["status"]))


# ----------------------------------------------------------------------
# Texto de ruta
# ----------------------------------------------------------------------
def route_text(data, plan, ck, generated):
    """Ruta de un personaje. Orden: preparar (banco, correo, vendedor) → comprar → fabricar → enviar → vender.
    El banquero va en dos fases: compra y reparte; cuando los artesanos terminan, recoge y vende."""
    c = plan.chars[ck]
    n = data.name
    is_banker = plan.banker == ck
    L = [f"# Ruta Oroboros — {short_char(ck)} — {generated}"]
    take_bank = [f"{q:g}× {n(i)}" for i, q in c["withdraw"].items() if not isinstance(i, tuple)]
    take_wb = [f"{q:g}× {n(i[1])}" for i, q in c["withdraw"].items() if isinstance(i, tuple)]
    if take_bank:
        L.append("NOTE Saca del banco: " + ", ".join(take_bank))
    if take_wb:
        L.append("NOTE Saca del banco de banda: " + ", ".join(take_wb))

    def mail_in():
        by = defaultdict(list)
        for (frm, i), q in c["mail_in"].items():
            by[frm].append(f"{q:g}× {n(i)}")
        return [f"NOTE Recoge del correo (de {short_char(frm)}): " + ", ".join(v) for frm, v in by.items()]

    def mail_out():
        by = defaultdict(lambda: defaultdict(float))
        for to, i, q in c["mail_out"]:
            by[to][i] += q
        return [f"NOTE Envía por correo a {short_char(to)}: " + ", ".join(f"{q:g}× {n(i)}" for i, q in v.items())
                for to, v in by.items()]

    if not is_banker:
        L += mail_in()
    for i, q in c["vendor"].items():
        L.append(f"NOTE Compra al vendedor: {q:g}× {n(i)}")
    for v in c.get("to_vendor", []):
        L.append(f"NOTE Vende al vendedor: {v[1]}× {n(v[0])}" + {"bank": " (está en el banco)", "warband": " (está en el banco de banda)"}.get(v[2], ""))
    for i, b in c["buy"].items():
        L.append(f"BUY {i} {b['qty']:g} {int(math.ceil(b['max'] * 1.02))}   # {n(i)}")
    for i, q, mx in c["flip_buy"]:
        L.append(f"BUY {i} {q} {mx}   # reventa: {n(i)}")
    merged = defaultdict(int)
    names = {}
    order = []
    for rid, crafts, name in c["craft"]:
        if rid not in merged:
            order.append(rid)
        merged[rid] += crafts
        names[rid] = name
    for rid in order:
        L.append(f"CRAFT {rid} {merged[rid]}   # {names[rid]}")
    L += mail_out()
    if is_banker and c["mail_in"]:
        who = sorted({short_char(frm) for frm, _ in c["mail_in"]})
        L.append("NOTE Ahora entra con " + ", ".join(who) + " y haz su parte; después vuelve aquí")
        L += mail_in()
    for i, q, mn in c["sell"]:
        L.append(f"SELL {i} {q:g} {mn}   # {n(i)}")
    for i, q, mn in c["flip_sell"]:
        L.append(f"SELL {i} {q} {mn}   # reventa: {n(i)}")
    for i, q, mn in c["stock_sell"]:
        L.append(f"SELL {i} {q} {mn}   # stock: {n(i)}")
    for i, q, mn, why in c.get("pos_sell", []):
        L.append(f"SELL {i} {q} {mn}   # cartera ({why}): {n(i)}")
    return "\n".join(L) + "\n"


def combined_route(routes, order, title):
    """Una sola ruta con secciones CHAR: se pega una vez y el addon reparte cada parte a su personaje."""
    out = [f"# {title}"]
    for ck in order:
        body = [l for l in routes[ck]["text"].splitlines() if l and not l.startswith("#")]
        if body:
            out.append(f"CHAR {routes[ck]['short']}")
            out += body
    return "\n".join(out) + "\n"


def count_clicks(text):
    k = {"BUY": 3, "SELL": 2, "CRAFT": 1, "NOTE": 1, "HOLD": 1}
    return sum(k.get(l.split()[0], 0) for l in text.splitlines() if l and not l.startswith("#"))


# ----------------------------------------------------------------------
# Plan completo
# ----------------------------------------------------------------------
def pick_banker(data, name=None):
    """El banquero: --banker Nombre, o el marcado en el juego con /oro banquero."""
    want = name or data.config.get("banker")
    if not want or want == "none":
        return None
    for ck in data.chars:
        if ck == want or short_char(ck).lower() == want.lower():
            return ck
    raise SystemExit(f"No conozco al personaje «{want}». Personajes: " + ", ".join(short_char(c) for c in data.chars))


def build_plan(data, horizon_h=48, budget_pct=0.8, synthetic=False, spec_pct=0.15, banker=None):
    total_gold = sum(c["money"] or 0 for c in data.chars.values())
    budget = total_gold * budget_pct
    banker = pick_banker(data, banker)
    richest = banker or max(data.chars, key=lambda k: data.chars[k]["money"] or 0)

    evaluated = [evaluate(data, r, horizon_h) for r in data.recipes if r["learned"]]
    good, bad = [], []
    for e in evaluated:
        (bad if e.get("reason") else good).append(e)
    good, shared = cooldown_groups(data, good)
    bad += shared
    for e in good:
        e["kind"] = "craft"
    flips = find_flips(data, horizon_h, richest)

    plan = RoutePlan(data, banker)
    learn = learn_suggestions(data, horizon_h)
    chosen = select(data, plan, good + flips, budget, horizon_h)

    portfolio = oroboros_ideas.portfolio(data)
    open_pos = {p["item"]: p for p in portfolio["positions"] if p["status"] != "cerrada"}
    bets = oroboros_ideas.hold_signals(data, {f["out_item"] for f in flips})
    views, reserve = inventory_view(data, plan, learn, horizon_h, open_pos, bets)
    add_stock_sales(data, plan, views, horizon_h)
    add_position_sales(data, plan, views, open_pos)

    gen = time.strftime("%d/%m %H:%M", time.localtime(data.now))
    routes = {}
    for ck in data.chars:
        text = route_text(data, plan, ck, gen + (" (datos sintéticos)" if synthetic else ""))
        c = plan.chars[ck]
        need = c["spend"]
        money_ = data.chars[ck]["money"] or 0
        routes[ck] = {"short": short_char(ck), "text": text, "spend": need, "money": money_,
                      "clicks": count_clicks(text),
                      "profit": sum(o["profit_total"] for o in chosen if o["char"] == ck),
                      "stock_value": sum(q * mn * (1 - AH_CUT) for _, q, mn in c["stock_sell"]),
                      "lines": len([l for l in text.splitlines() if l and not l.startswith("#")])}
    # oro entre personajes
    gold_moves = []
    for ck, r in routes.items():
        if r["spend"] > r["money"] * 0.95:
            need = r["spend"] - r["money"] * 0.9
            donor = max((k for k in routes if k != ck), key=lambda k: routes[k]["money"] - routes[k]["spend"],
                        default=None)
            if donor:
                gold_moves.append({"from": short_char(donor), "to": short_char(ck), "amount": need})
                routes[donor]["text"] = routes[donor]["text"].replace(
                    "\n", f"\nNOTE Envía {money(math.ceil(need / 10000) * 10000)} por correo a {short_char(ck)}\n", 1)
                routes[ck]["text"] = routes[ck]["text"].replace(
                    "\n", f"\nNOTE Recoge {money(math.ceil(need / 10000) * 10000)} del correo (de {short_char(donor)})\n", 1)
    # orden: el banquero primero; entre artesanos, antes el que fabrica para otro artesano
    feeds = lambda k: sum(1 for to, _, _ in plan.chars[k]["mail_out"] if to != banker)
    crafters_first = sorted(routes, key=lambda k: (k != banker, -feeds(k)))
    steps = [f"{g['from']} envía {money(math.ceil(g['amount'] / 10000) * 10000)} a {g['to']}" for g in gold_moves]
    names = [short_char(k) for k in crafters_first if routes[k]["lines"]]
    if banker and len(names) > 1:
        steps.append(f"{names[0]} compra en la subasta y envía los materiales")
        steps.append(", ".join(names[1:]) + " recogen el correo, fabrican y le devuelven lo fabricado")
        steps.append(f"{names[0]} recoge y vende")
    elif len(names) > 1:
        steps.append(f"{names[0]} hace su ruta y envía por correo lo que necesita el otro")
        steps.append("después " + ", ".join(names[1:]))
    order_txt = ("Orden: " + "; ".join(steps) + ".") if steps else "Una sola ruta."
    route_all = combined_route(routes, crafters_first,
                               f"Ruta Oroboros — todos los personajes — {gen}" + (" (datos sintéticos)" if synthetic else ""))

    # ideas de especulación: con el oro que sobra tras la ruta
    moved = defaultdict(float)
    for g in gold_moves:
        amt = math.ceil(g["amount"] / 10000) * 10000
        moved[g["from"]] -= amt
        moved[g["to"]] += amt
    leftover = {ck: r["money"] - r["spend"] + moved[r["short"]] for ck, r in routes.items()}
    buyer = banker or max(leftover, key=leftover.get)
    spec_budget = max(0, min(total_gold * spec_pct, leftover[buyer] * 0.9))
    storages = [(f"el banco de {short_char(ck)}", data.slots[(ck, "bank")]["free"])
                for ck in sorted(data.chars, key=lambda k: k != banker) if (ck, "bank") in data.slots]
    if ("Banda", "warband") in data.slots:
        storages.append(("el banco de banda", data.slots[("Banda", "warband")]["free"]))
    route_buys = defaultdict(float)
    for c in plan.chars.values():
        for it, b in c["buy"].items():
            route_buys[it] += b["qty"]
    ideas = oroboros_ideas.build_ideas(data, spec_budget, buyer, storages, route_buys,
                                       {f["out_item"] for f in flips}, horizon_h, held=set(open_pos), banker=banker)
    ideas["buyer"] = short_char(buyer)
    # Aguasnegras no es una apuesta: es reventa con el precio de tu casa a la vista, así que usa el oro libre
    # (el de todos: el que no lo tiene se lo pide por correo al otro)
    neutral = find_neutral(data, horizon_h, buyer, max(0, sum(leftover.values()) * 0.9 - ideas["invest"]))
    ideas["spec_pct"] = spec_pct

    warnings = []
    for ck in data.chars:        # recetas viejas o sin leer: el plan solo sabe lo que cada personaje enseñó al addon
        profs = data.professions.get(ck, {})
        old = [p for p, v in profs.items() if v["t"] and data.now - v["t"] > 7 * 86400]
        if old:
            warnings.append(f"{short_char(ck)}: las recetas de {', '.join(old)} se leyeron hace más de una semana. "
                            "Entra con ese personaje y abre la profesión.")
        elif not profs and ck != banker and (data.chars[ck]["level"] or 0) >= 10:
            warnings.append(f"{short_char(ck)}: no tengo sus recetas. Entra con ese personaje y abre cada profesión una vez.")
    if not banker and len(data.chars) > 1:
        warnings.append("No hay banquero marcado: cada personaje compra y vende lo suyo. "
                        "Marca uno con /oro banquero o con --banker Nombre.")
    if synthetic:
        warnings.append("Datos SINTÉTICOS: precios, inventario y recetas son inventados para probar el planificador.")
    ages = [s["age_h"] for s in (data.stats(i) for i in data.prices) if s["age_h"] is not None]
    if ages and min(ages) > 6:
        warnings.append(f"El último escaneo tiene {min(ages):.0f} h: los precios pueden haber cambiado.")
    for (ow, loc), sl in data.slots.items():
        if sl["total"] and sl["free"] / sl["total"] < 0.1:
            where = {"bags": "las bolsas", "bank": "el banco", "warband": "el banco de banda"}[loc]
            warnings.append(f"{short_char(ow)}: {where} está casi lleno ({sl['free']}/{sl['total']} huecos libres). "
                            "Mira en «Qué tienes» qué ocupa sitio y vale poco.")
    if data.other_markets:
        warnings.append("Hay personajes en otros mercados (" + ", ".join(data.other_markets) +
                        "); este plan solo usa " + str(data.market) + ".")
    for p in portfolio["positions"]:
        if p["status"] in ("stop", "objetivo", "vencida"):
            warnings.append(f"Cartera: {p['name']} — {p['advice']}")
    for g in gold_moves:
        warnings.append(f"{g['to']} no tiene oro suficiente: {g['from']} le envía {money(g['amount'])} (incluido en las rutas).")

    items_used = set()
    for o in good + bad + flips + learn:
        if o.get("out_item"):
            items_used.add(o["out_item"])
        for n in o.get("tree") or []:
            items_used.add(n["item"])
    for v in views:
        for e in v["items"]:
            items_used.add(e["item"])
    for c in ideas["ideas"]:
        items_used.add(c["item"])
    for p in portfolio["positions"]:
        items_used.add(p["item"])
    eventos = {**oroboros_eventos.calendar(data, ideas["ideas"]), "moves": data.moves}
    for e in eventos["next"] + eventos["past"] + [data.moves]:      # su ficha, en la pestaña Mercado
        items_used |= {x["id"] for x in e.get("items", e.get("rows")) if data.history.get(x["id"])}
    items = {}
    for i in items_used:
        st = data.stats(i)
        items[i] = {"name": data.name(i), "min": st["min"], "mv": st["mv"], "med7": st["med7"], "qty": st["qty"],
                    "vol": st["vol"], "conf": st["conf"], "cv": st["cv"], "trend": st["trend"],
                    "vendor_buy": data.vendor_buy.get(i),
                    "hist": [[h["day"], h["mv"], h["qty"]] for h in data.history.get(i, [])],
                    "hours": data.hours.get(i), "an": neutral_item(data, i)}
    for o in good + flips:
        if o.get("kind") != "flip":
            o["an"] = neutral_recipe(data, o)

    game = game_recipes(data, good + bad, horizon_h)
    profit = sum(o["profit_total"] for o in chosen)
    invest = sum(o["investment"] or 0 for o in chosen)
    return {
        "generated": data.now, "generated_txt": gen, "market": data.market, "synthetic": synthetic,
        "game_recipes": game,
        "settings": {"horizon_h": horizon_h, "budget_pct": budget_pct, "budget": budget, "min_margin": MIN_MARGIN},
        "summary": {"profit": profit, "investment": invest, "roi": profit / invest if invest else None,
                    "gold": total_gold, "stock_sale": sum(r["stock_value"] for r in routes.values()),
                    "n_chosen": len(chosen), "clicks": sum(r["clicks"] for r in routes.values()),
                    "order": [short_char(k) for k in crafters_first], "order_txt": order_txt},
        "warnings": warnings,
        "opportunities": sorted(good + flips, key=lambda o: -o["profit_total"]),
        "not_profitable": sorted(bad, key=lambda o: -(o.get("profit") or -1e12)),
        "transformations": transformations(data),
        "learn": learn,
        "watch": {"t": int(data.now), "items": watch_list(data, learn)},
        "cocina": oroboros_cocina.compare(data, horizon_h),
        "ideas": ideas,
        "eventos": eventos,
        "neutral": neutral,
        "farm_rate": farm_summary(data),
        "portfolio": portfolio,
        "pedido": oroboros_auditoria.asks(chosen, plan.chars, ideas, neutral),
        "inventory": views,
        "routes": routes,
        "route_all": route_all,
        "banker": short_char(banker) if banker else None,
        "chars": {k: {"short": short_char(k), "money": v["money"], "level": v["level"], "class": v["class"],
                      "professions": data.professions.get(k, {})} for k, v in data.chars.items()},
        "items": items,
        # número de icono de cada objeto que sale en el plan (la imagen: oroboros_api.ICON_URL)
        "icons": {i: data.icons[i] for i in items_used | {f["out_item"] for f in neutral["items"]} if i in data.icons},
    }


# ----------------------------------------------------------------------
# Recetas.lua: el desglose de cada receta para la ventana de profesiones del juego (RecipePanel.lua)
# ----------------------------------------------------------------------
def best_band(hours):
    """Franja (0-5, de 4 h) en la que más se vende (más baja de lo barato por hora), o None."""
    ok = [(b.get("gone_cheap_h"), i) for i, b in enumerate(hours or []) if b and b.get("gone_cheap_h")]
    return max(ok)[1] if ok else None


def _side(parts, cost, sell, net, deposit, profit, profit_total, crafts, units, vol, vol_txt, band, missing=None):
    return {"parts": parts, "cost": cost, "sell": sell, "net": net, "deposit": deposit, "profit": profit,
            "total": profit_total, "crafts": crafts, "units": units, "vol": vol, "volTxt": vol_txt,
            "band": band, "missing": ", ".join(missing) if missing else None}


def game_recipes(data, evaluated, horizon_h=48):
    """{receta: {"name", "char", "home", "an"}} con el desglose de tu casa y de Aguasnegras, los mismos números
    que la página (pestaña Recetas). Si varios personajes saben la receta, la que más gana."""
    HOW = {"vendedor": "del vendedor", "subasta": "", "fabricar": "lo fabricas"}
    nt = getattr(data, "neutral", None) or {}
    out = {}
    for o in evaluated:
        if not o.get("tree") or o.get("kind") == "flip":
            continue
        src = o.get("vol_src")
        if src == "api":
            vol_txt = "API, confianza " + o["vol_conf"] if o.get("vol_conf") else "API"
        else:
            vol_txt = "por lo que baja cada día lo publicado" if src == "escaneos" else "supuesto"
        home = _side([{"name": n["name"], "n": n["per_craft"], "unit": n["unit"], "how": HOW.get(n["method"], "")}
                      for n in o["tree"]], o["cost"], o["sell"], o["net"], o.get("deposit"), o["profit"],
                     o["profit_total"], o["crafts"], o["units"], o.get("vol"), vol_txt, best_band(data.hours.get(o["out_item"])))
        a = o.get("an") if "an" in o else neutral_recipe(data, o)
        an = None
        if a:
            trusted = a["vol"] is not None
            an = _side([{"name": p["name"], "n": p["per_craft"], "unit": p["unit"],
                         "how": "del vendedor" if p["method"] == "vendedor" else ""} for p in a["parts"]],
                       a["cost"], a["sell"], a["net"], a["deposit"], a["profit"], a["profit_total"], o["crafts"],
                       a["units"], a["vol"] if trusted else a["vol_rough"],
                       f"API, confianza {a['vol_conf']}" if trusted else "sin confianza",
                       best_band((nt.get("hours") or {}).get(o["out_item"])), a["missing"])
        prev = out.get(o["recipe"])
        if prev is None or (o["profit"] or 0) > (prev["_p"] or 0):
            out[o["recipe"]] = {"name": o["name"], "char": short_char(o["char"]), "home": home, "an": an,
                                "_p": o["profit"], "_c": o["char"]}
    for rid, v in out.items():
        v.pop("_p")
        cook = oroboros_cocina.for_game(data, rid, v.pop("_c"), horizon_h)
        if cook:
            v["cook"] = cook
    return out


def to_lua(x):
    """Valor de Python → literal de Lua (dict, list, str, número, bool, None)."""
    from oroboros_summary import lua_str
    if x is None:
        return "nil"
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, (int, float)):
        return repr(round(x, 2)) if isinstance(x, float) else str(x)
    if isinstance(x, str):
        return lua_str(x)
    if isinstance(x, (list, tuple)):
        return "{" + ",".join(to_lua(v) for v in x) + "}"
    return "{" + ",".join(f"[{k}]={to_lua(v)}" if isinstance(k, int) else f"{k}={to_lua(v)}"
                          for k, v in x.items() if v is not None) + "}"


def write_recetas(recipes, path, market, generated, watch=None):
    """Escribe Oroboros/Recetas.lua (ignorado en git), que lee RecipePanel.lua. Devuelve su tamaño en bytes."""
    lines = [f"-- Generado por tools/oroboros_plan.py el {time.strftime('%d/%m/%Y %H:%M', time.localtime(generated))}. No editar.",
             f"OroborosRecetas = {{ v = 1, t = {int(generated)}, market = {to_lua(market)}, recipes = {{"]
    lines += [f"[{int(r)}] = {to_lua(v)}," for r, v in sorted(recipes.items())]
    lines.append("}, vigilar = {")           # pergaminos vigilados: precio objetivo y lo que costaba al generar
    lines += [f"[{int(w['item'])}] = {to_lua({'target': w['target'], 'price': w['price'], 'qty': w['qty'], 'units': w['pay_units'], 'recipe': w.get('recipe_name')})},"
              for w in (watch or []) if w.get("target")]
    lines.append("} }")
    text = "\n".join(lines) + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return len(text.encode("utf-8"))


def write_html(plan, path):
    with open(os.path.join(HERE, "planner_ui.html"), encoding="utf-8") as fh:
        tpl = fh.read()
    blob = json.dumps(plan, ensure_ascii=False, default=str).replace("</", "<\\/")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(tpl.replace("/*__PLAN__*/null", blob))


def main():
    from oroboros_export import utf8_output
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True, help="SQLite generado por oroboros_export.py")
    ap.add_argument("--catalog", default=os.path.join(HERE, "catalog.json"))
    ap.add_argument("--horizon", type=int, default=48, help="horas que cubre la ruta (por defecto 48)")
    ap.add_argument("--budget", type=float, default=0.8, help="fracción del oro total que se puede invertir")
    ap.add_argument("--json", help="guardar el plan en JSON")
    ap.add_argument("--html", help="guardar la interfaz HTML")
    ap.add_argument("--routes", help="carpeta donde guardar una ruta .txt por personaje")
    ap.add_argument("--banker", help="personaje que compra y vende en la subasta (por defecto, el marcado con "
                    "/oro banquero; «none» para que cada uno compre lo suyo)")
    ap.add_argument("--spec", type=float, default=0.15, help="fracción del oro total para ideas de especulación")
    ap.add_argument("--brief", help="guardar un resumen del mercado en Markdown para pedir más ideas a un LLM")
    ap.add_argument("--synthetic", action="store_true", help="marcar el plan como datos sintéticos")
    ap.add_argument("--archive", help="archivo de escaneos (work/archivo.sqlite) para las franjas horarias")
    ap.add_argument("--azerothcore", help="carpeta de AzerothCore (work/fuentes/azerothcore) para la estimación del farmeo")
    ap.add_argument("--farmeo", help="dónde escribir Farmeo.lua para el juego (necesita --azerothcore)")
    ap.add_argument("--recetas", help="dónde escribir Recetas.lua para la ventana de profesiones del juego")
    ap.add_argument("--wow", help="cualquier ruta dentro de la carpeta de WoW (p. ej. Oroboros.lua), para GatherMate2")
    ap.add_argument("--now", help="hora de referencia (ISO o segundos); por defecto, ahora. Para pruebas")
    a = ap.parse_args()

    from make_synthetic import parse_now
    data = Data(a.db, a.catalog, now=parse_now(a.now), archive=a.archive)
    import oroboros_farm
    farm = oroboros_farm.for_plan(data, a.archive, a.azerothcore, a.wow, a.farmeo)
    set_farm(data, farm.get("rate"))          # antes del plan: es el mínimo de todo lo que propone
    plan = build_plan(data, a.horizon, a.budget, a.synthetic, a.spec, a.banker)
    plan["farm"] = farm
    if plan["farm"].get("farmeo_bytes"):
        print(f"Farmeo.lua: {plan['farm']['farmeo_bytes'] / 1024:.0f} KB → {a.farmeo}")
    game = plan.pop("game_recipes", {})      # va al juego, no a la página
    if a.recetas:
        n = write_recetas(game, a.recetas, data.market, data.now, plan["watch"]["items"])
        print(f"Recetas.lua: {len(game)} recetas, {n / 1024:.0f} KB → {a.recetas}")
    asked = plan.pop("pedido")               # va al archivo: es la memoria de la auditoría
    if a.archive:
        import oroboros_archive
        con = oroboros_archive.open_archive(a.archive)
        if not a.synthetic:
            known = oroboros_auditoria.known_until(data)
            oroboros_auditoria.record(con, data.now, known, asked)
            oroboros_auditoria.prune(con, known)
        others = {ck for ck, c in data.chars.items() if c["market"] != data.market}
        plan["auditoria"] = oroboros_auditoria.audit(con, data.name, others)
        con.close()
    if a.brief:
        with open(a.brief, "w", encoding="utf-8") as fh:
            fh.write(oroboros_ideas.brief(data, plan))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, ensure_ascii=False, indent=1, default=str)
    if a.html:
        write_html(plan, a.html)
    if a.routes:
        os.makedirs(a.routes, exist_ok=True)
        for r in plan["routes"].values():
            with open(os.path.join(a.routes, f"ruta_{r['short']}.txt"), "w", encoding="utf-8") as fh:
                fh.write(r["text"])
        with open(os.path.join(a.routes, "ruta_todo.txt"), "w", encoding="utf-8") as fh:
            fh.write(plan["route_all"])
        with open(os.path.join(a.routes, "ideas_todo.txt"), "w", encoding="utf-8") as fh:
            fh.write(plan["ideas"]["route_all"])
        for r in plan["ideas"]["routes"].values():
            with open(os.path.join(a.routes, f"ideas_{r['short']}.txt"), "w", encoding="utf-8") as fh:
                fh.write(r["text"])
    s = plan["summary"]
    print(f"Beneficio estimado: {money(s['profit'])} invirtiendo {money(s['investment'])} "
          f"({(s['roi'] or 0) * 100:.0f} %). Oportunidades elegidas: {s['n_chosen']}.")
    i = plan["ideas"]
    print(f"Ideas: {sum(1 for c in i['ideas'] if c['included'])} con {money(i['invest'])} "
          f"→ {money(i['profit'])} si se cumplen; {money(i['loss_stop'])} de pérdida si saltan todos los stops.")
    for w in plan["warnings"]:
        print("  ! " + w)


if __name__ == "__main__":
    main()
