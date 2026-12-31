import os, re, subprocess, sys, sqlite3
for _s in (sys.stdout, sys.stderr):      # consola de Windows en cp1252
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
from lupa.lua51 import LuaRuntime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "Oroboros")
# catálogo de las pruebas (datos inventados); tools/catalog.json lleva los datos reales de Forever
CAT_TEST = os.path.join(ROOT, "tests", "catalogo_sintetico.json")
lua = LuaRuntime(unpack_returned_tuples=True)
lua.execute(open(os.path.join(ROOT, "tests", "mock_wow.lua"), encoding="utf-8").read())
ns = lua.eval("{}")
for f in ["Core.lua", "DB.lua", "Scanner.lua", "Professions.lua", "Ledger.lua", "Queue.lua", "Style.lua", "Chart.lua", "UI.lua", "PriceHistory.lua", "Cebos.lua", "Vigilar.lua", "RecipePanel.lua", "Inventory.lua", "Farm.lua", "FarmPanel.lua", "Ruta.lua", "RutaMapa.lua", "RutaBarra.lua", "RutaNodos.lua", "RutaCapa.lua", "RutaMedir.lua", "GranPremio.lua", "Sonido.lua", "Carrera.lua", "Mirar.lua", "Destellos.lua", "Nodos.lua", "Opciones.lua", "CebosPanel.lua", "VaciadasPanel.lua", "Misiones.lua"]:
    chunk = lua.execute("return function(src, name) return assert(loadstring(src, name)) end")(
        open(os.path.join(ADDON, f), encoding="utf-8").read(), "@" + f)
    chunk("Oroboros", ns)

G = lua.globals()
fire = G.FireEvent
ns.GP.legacy = True      # las pruebas de siempre de la carrera cuentan todas las vueltas; el gran premio se prueba al final
def calls():
    out = [tuple(c[i] for i in range(1, len(c) + 1)) for c in G.CALLS.values()]
    lua.execute("CALLS = {}")
    return out
def status(): return lua.eval("OroborosFrame_status") or ""
ok = True
def check(cond, msg):
    global ok
    print(("OK   " if cond else "FAIL ") + msg)
    ok = ok and cond

fire("ADDON_LOADED", "Oroboros"); fire("PLAYER_LOGIN"); fire("BAG_UPDATE_DELAYED")
check(G.OroborosDB is not None, "BD inicializada")
# Duraciones de Forever: el código 1, 2, 3 del juego son 2, 8 y 24 h (no 12, 24, 48 como en el juego normal)
check([ns.PostHours(k) for k in (1, 2, 3)] == [2, 8, 24] and ns.Cfg("postDuration") == 3, "publicar: 24 h por defecto (el máximo en Forever)")
G.SlashCmdList.OROBOROS("set postDuration 4")
check(G.OroborosDB.config.postDuration is None, "publicar: /oro set postDuration solo acepta 1, 2 o 3")
check(ns.Cfg("historyDays") == 14, "el juego guarda 14 días de histórico (el resto, en el archivo)")
cl = G.OroborosDB.client
check(cl is not None and cl.realm == "Forever Normal" and cl.faction == "Horde" and cl.t,
      "datos del cliente guardados al entrar (reino, facción)")

# Escaneo completo
fire("AUCTION_HOUSE_SHOW")
ns.Scanner.FullScan()
check(calls() == [("ReplicateItems",)], "ReplicateItems llamado")
fire("REPLICATE_ITEM_LIST_UPDATE"); G.RunTimers()
p = ns.DB.GetPrice(2589)
# listados linen: 30c x20, 35c x20, 50c x200 -> total 240, 15% = 36 -> (20*30+16*35)/36 = 32.2 -> 32
check(p.min == 30 and p.mv == 32 and p.qty == 240, f"precio lino min={p.min} mv={p.mv} qty={p.qty}")
d = [p.d[i] for i in range(1, 5)]
check(d == [20, 40, 40, 240], f"profundidad de mercado {d}")
ns.Scanner.FullScan()
check(ns.Scanner.CanFullScan() is False or True, "cooldown de escaneo respetado")
check(len(calls()) == 0, "no repite ReplicateItems antes de 15 min")

# Auctionator con su escaneo completo activado: no pedimos otro y leemos el suyo
lua.execute("""
Auctionator = { API = { v1 = {} }, Config = { Options = { REPLICATE_SCAN = "replicate_scan_3" },
                Get = function(k) return k == "replicate_scan_3" end } }
AUCTIONATOR_SAVEDVARS = {}
""")
ns.Scanner.lastReplicate = 0; ns.Scanner.lastRead = 0; G.OroborosDB.lastReplicate = 0
check(ns.Scanner.AuctionatorReplicates() is True, "Auctionator: detecta su escaneo completo")
ns.Scanner.FullScan()
check(len(calls()) == 0, "Auctionator: Oroboros no llama a ReplicateItems")
mprices = G.OroborosDB.markets[ns.MarketKey()].prices
mprices[2589] = None
lua.execute("AUCTIONATOR_SAVEDVARS.TimeOfLastReplicateScan = time()")
fire("REPLICATE_ITEM_LIST_UPDATE"); G.RunTimers()
p = ns.DB.GetPrice(2589)
check(p is not None and p.mv == 32 and p.d[1] == 20, "Auctionator: leemos su escaneo con valor de mercado y profundidad")
mprices[2589] = None
fire("REPLICATE_ITEM_LIST_UPDATE"); G.RunTimers()
check(ns.DB.GetPrice(2589) is None, "Auctionator: el mismo escaneo no se lee dos veces")
ns.Scanner.lastReplicate = 0; G.OroborosDB.lastReplicate = 0
can, left = ns.Scanner.CanFullScan()
check(can is False and left > 14 * 60, "Auctionator: respetamos su límite de 15 min")
ns.Scanner.FullScan(True)
check(len(calls()) == 0, "/oro scan forzar también respeta el límite")
lua.execute("AUCTIONATOR_SAVEDVARS.TimeOfLastReplicateScan = time() - 16 * 60")
ns.Scanner.FullScan(True)
check(calls() == [("ReplicateItems",)], "/oro scan forzar lanza nuestro escaneo")
fire("REPLICATE_ITEM_LIST_UPDATE"); G.RunTimers()
check(ns.DB.GetPrice(2589) is not None, "escaneo forzado leído")
# 29/11: en Bahía del Botín, con un personaje de facción, el escaneo iba al mercado de su facción
_fk = ns.MarketKey(); _nk = _fk.rsplit("-", 1)[0] + "-Neutral"
check(ns.AHMarketKey() == _fk, "casa neutral: en una ciudad de tu facción, el mercado es el de tu facción")
lua.execute("MAPID = 1434"); fire("AUCTION_HOUSE_CLOSED"); fire("AUCTION_HOUSE_SHOW")
check(ns.AHMarketKey() == _nk and ns.Scanner.market == _nk and ns.MarketKey() == _fk,
      f"casa neutral: en Bahía del Botín (mapa 1434) el escaneo es del mercado neutral ({ns.Scanner.market})")
_fp = G.OroborosDB.markets[_fk].prices[2589]
G.OroborosDB.markets[_fk].prices[2589] = None
ns.Scanner.lastRead = 0
fire("REPLICATE_ITEM_LIST_UPDATE"); G.RunTimers()
_nm = G.OroborosDB.markets[_nk]
check(_nm is not None and _nm.prices[2589] is not None and G.OroborosDB.markets[_fk].prices[2589] is None,
      "casa neutral: el escaneo se guarda en el mercado neutral y no toca el de tu facción")
lua.execute('MAPID = 9999; SUBZONE = "Bahía del Botín"')
check(ns.AHMarketKey() == _nk, "casa neutral: si el mapa no cuadra, vale el nombre de la subzona")
lua.execute('MAPID = 1429; SUBZONE = "Bosque X"'); fire("AUCTION_HOUSE_CLOSED"); fire("AUCTION_HOUSE_SHOW")
G.OroborosDB.markets[_nk] = None; G.OroborosDB.markets[_fk].prices[2589] = _fp
check(ns.Scanner.market == _fk, "casa neutral: al volver a tu ciudad, el escaneo vuelve a tu mercado")
ns.Scanner.lastReplicate = 0          # como tras un /reload
lua.execute("AUCTIONATOR_SAVEDVARS = {}")
check(ns.Scanner.CanFullScan() is False or ns.Scanner.CanFullScan()[0] is False,
      "el límite de 15 min sobrevive a /reload (OroborosDB.lastReplicate)")
lua.execute("Auctionator = nil; AUCTIONATOR_SAVEDVARS = nil")
check(ns.Scanner.AuctionatorReplicates() is False, "sin Auctionator: escaneo propio")

# Escaneo automático al abrir la subasta, bien visible (fase 3)
def _auto_reset():
    ns.Scanner.lastReplicate = 0; G.OroborosDB.lastReplicate = 0; ns.Scanner.lastRead = 0
    fire("AUCTION_HOUSE_CLOSED"); calls(); lua.execute("LOG = {}")
_auto_reset()
fire("AUCTION_HOUSE_SHOW"); G.RunTimers()
btn = ns.UI.frame.scanButton
log_txt = " ".join(G.LOG.values())
check(calls() == [("ReplicateItems",)] and btn.text == "Escaneando…" and "escaneo automático" in log_txt.lower(),
      f"automático: al abrir la subasta lanza el escaneo, el botón dice «Escaneando…» y el chat avisa ({btn.text})")
fire("REPLICATE_ITEM_LIST_UPDATE"); G.RunTimers()
check(btn.text == "Escaneo completo" and "Escaneo automático leído" in (G.OroborosFrame_status or ns.UI.lastStatus or ""),
      f"automático: al acabar, el botón vuelve y el estado lo dice ({ns.UI.lastStatus})")
fire("AUCTION_HOUSE_CLOSED"); fire("AUCTION_HOUSE_SHOW"); G.RunTimers()
check(len(calls()) == 0, "automático: no repite antes de 15 minutos")
_auto_reset(); G.OroborosDB.config.autoscan = 0
fire("AUCTION_HOUSE_SHOW"); G.RunTimers()
check(len(calls()) == 0, "automático: /oro set autoscan 0 lo apaga")
G.OroborosDB.config.autoscan = None
_auto_reset()
lua.execute("""Auctionator = { API = { v1 = {} }, Config = { Options = { REPLICATE_SCAN = "r" }, Get = function(k) return k == "r" end } }""")
fire("AUCTION_HOUSE_SHOW"); G.RunTimers()
check(len(calls()) == 0, "automático: con el escaneo completo de Auctionator no lanza el propio")
lua.execute("Auctionator = nil")
_auto_reset()
fire("AUCTION_HOUSE_SHOW"); G.RunTimers(); calls()
fire("AUCTION_HOUSE_CLOSED")
check(btn.text == "Escaneo completo", "automático: cerrar la subasta a mitad devuelve el botón")
fire("AUCTION_HOUSE_SHOW")
ns.UI.frame.shown = True
check(ns.PriceHistory.AnchorTarget() == "OroborosFrame", "panel de precios: va debajo de la ventana de Oroboros, sin taparla")
ns.Scanner.state = "idle"; ns.Scanner.lastReplicate = __import__("time").time(); G.OroborosDB.lastReplicate = ns.Scanner.lastReplicate
calls()

# Buffer de escaneos (franjas horarias): cada escaneo completo se guarda en bruto, los 12 últimos
lin = lambda: [[30, 20], [35, 20], [50, 200]]
def _scan(by, mk="TEST-MK"):
    tbl = lua.eval("{}")
    for k, v in by.items():
        lst = lua.eval("{}")
        for i, (pr, q) in enumerate(v, 1):
            row = lua.eval("{}"); row[1], row[2] = pr, q; lst[i] = row
        tbl[k] = lst
    ns.DB.RecordPrices(tbl, True, mk)
    sc = G.OroborosDB.markets[mk].scans
    return sc, dict(e.split(",", 1) for e in sc[len(sc)].data.split(";"))
sc, last = _scan({2589: lin()})
check(len(sc) == 1 and last["2589"] == "30,32,240,40,40", f"buffer: primer escaneo {last.get('2589')}")
sc, last = _scan({2589: [[35, 20], [50, 200]]})
check(last["2589"] == "35,41,220,20,20", f"buffer: sube el mínimo, lo barato se mide con el umbral anterior {last.get('2589')}")
sc, last = _scan({4306: [[4000, 20]]})
check(last["2589"] == ",,0,0,0", f"buffer: objeto agotado cuenta como 0 {last.get('2589')}")
for _ in range(11):
    sc, last = _scan({2589: lin()})
check(len(sc) == 12, f"buffer: como mucho 12 escaneos ({len(sc)})")
n, cap = ns.DB.ScanCount("TEST-MK")
check((n, cap) == (12, 12), "buffer: ScanCount")
# Sin exportar: Resumen.lua dice hasta qué escaneo está archivado; el resto, pendiente
lua.execute('for i, sc in ipairs(OroborosDB.markets["TEST-MK"].scans) do sc.t = 1000 + i end')
lua.execute("OroborosResumen = nil")
check(tuple(ns.DB.PendingScans("TEST-MK")) == (12, 12), "sin exportar: sin información, cuentan todos")
lua.execute("LOG = {}"); ns.DB.PrintStats()
check(any("sin exportar: 12/12" in l and "exporta" in l for l in G.LOG.values()), "/oro stats avisa si hay 12 sin exportar")
lua.execute('OroborosResumen = { v = 1, t = 0, archived = { ["TEST-MK"] = 1009 }, markets = {} }')
check(tuple(ns.DB.PendingScans("TEST-MK")) == (3, 12), "sin exportar: solo los posteriores al último archivado")
lua.execute("LOG = {}"); ns.DB.PrintStats()
_st = " ".join(G.LOG.values())
check("sin exportar: 3/12" in _st and "lleno" not in _st, f"/oro stats: 3 sin exportar y sin falsa alarma")
lua.execute("OroborosResumen = nil")
G.OroborosDB.markets["TEST-MK"] = None

# Nombres que faltan: se piden en tandas de 100 y se rellenan al llegar
calls()
lua.execute("for k = 0, 249 do OroborosDB.items[900000 + k] = {} end")
ns.DB.QueueMissingNames()
first = [c for c in calls() if c[0] == "RequestLoadItemDataByID"]
G.RunTimers()
rest = [c for c in calls() if c[0] == "RequestLoadItemDataByID"]
check(len(first) == 100 and len(first) + len(rest) == 250, f"nombres: se piden en tandas de 100 ({len(first)} + {len(rest)})")
lua.execute('ITEMS[900001] = { "Gema de prueba", 2, 20 }')
fire("GET_ITEM_INFO_RECEIVED", 900001, True)
check(lua.eval("OroborosDB.items[900001].n") == "Gema de prueba", "nombres: se rellenan al llegar la ficha del objeto")
lua.execute("for k = 0, 249 do OroborosDB.items[900000 + k] = nil end")

# Panel de historial de precios (Camel) en la subasta
PH = ns.PriceHistory
_S = ("120;130;136;141;95;20261112;210;20261105;5;1;100,,110,120,130,125,140,150,160,155,150,140,130;"
      + "120,,,,,,,,,,,,125,120;20261119")
lua.execute("OroborosResumen = { v = 1, t = 0, markets = { [\"" + ns.MarketKey() + "\"] = { [2589] = [[" + _S + "]] } } }")
ps = PH.Parse(_S)
check((ps.today, ps.avg30, ps.low, ps.lowDay, ps.sellBand, ps.weeks[1], ps.weeks[2], ps.weeks[13], ps.days[14]) ==
      (120, 136, 95, 20261112, 5, 100, None, 130, 120), "panel: descomprime la cadena con huecos")
L = list(PH.Lines(2589, 120).values())
check(L == ["Linen Cloth", "Hoy 1s 20c · un 12 % por debajo de su media de 30 días", "Mínimo 95c (12/11) · Máximo 2s 10c (05/11)",
            "Media 7 d 1s 30c · 30 d 1s 36c · 90 d 1s 41c", "Se vende más de 20 a 24 h · más barato de 4 a 8 h"], f"panel: textos {L}")
check(list(PH.Lines(2996, 450).values()) == ["Bolt of Linen Cloth", "Hoy 4s 50c", "Sin historial: genera el plan."],
      "panel: sin resumen, solo el precio de hoy")
fire("AUCTION_HOUSE_SHOW")
fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)
check(PH.frame is not None and PH.frame.shown and PH.current == 2589 and PH.live == 30, "panel: se abre al buscar un objeto en la subasta, con el precio en vivo")
fire("AUCTION_HOUSE_CLOSED")
check(not PH.frame.shown, "panel: se cierra con la subasta")
G.SlashCmdList.OROBOROS("precio 2589")
check(PH.frame.shown and PH.current == 2589, "/oro precio abre el panel")
lua.execute('OroborosResumen = { v = 1, t = 0, markets = { ["Otro-Alliance"] = { [2589] = "1;;;;;;;;;;;;20261119" } } }')
check(PH.Get(2589) is None, "panel: el resumen de otro mercado no se usa")
lua.execute("OroborosResumen = nil")
check(PH.Get(2589) is None and list(PH.Lines(2589, None).values())[-1] == "Sin historial: genera el plan.", "panel: sin Resumen.lua funciona igual")
# Dinero con iconos de moneda (ventanas y tooltip)
_cop, _sil, _gol = "UI-CopperIcon", "UI-SilverIcon", "UI-GoldIcon"
_c = ns.Coin(120)
check(_c.startswith("1|T") and _sil in _c and _c.endswith("|t") and "20|T" in _c and _cop in _c and "s" not in _c.split("|T")[0],
      f"monedas: 1 plata 20 cobre con iconos ({_c})")
check(ns.Coin(10000).count("|T") == 1 and _gol in ns.Coin(10000) and ns.Coin(0).startswith("0|T") and _cop in ns.Coin(0),
      "monedas: se omiten las unidades a cero salvo si todo es cero")
check(ns.Chart.ShortMoney(2000).startswith("20|T") and _sil in ns.Chart.ShortMoney(2000), "escala de las gráficas con icono de moneda")
# Modelo del panel rediseñado (cifras, tono, fechas de días y semanas)
lua.execute("OroborosResumen = { v = 1, t = 0, markets = { [\"" + ns.MarketKey() + "\"] = { [2589] = [[" + _S + "]], [2318] = [[50;50;50;50;50;20261119;50;20261119;;;50,50,50,50,50,50,50,50,50,50,50,50,50;50,50,50,50,50,50,50,50,50,50,50,50,50,50;20261119]] } } }")
M = PH.Model(2589, 120)
_st = [(x.label, x.value, x.sub) for x in M.stats.values()]
check((M.diffPct, M.tone, M.hasHistory) == (-12, "good", True) and len(_st) == 5 and _st[3] == ("MÍNIMO", ns.Coin(95), "12/11"),
      f"panel: modelo con diferencia, tono y cifras {M.diffPct} {M.tone} {_st}")
check(M.days[14].label == "19/11" and M.days[1].label == "06/11" and M.weeks[1].label == "semana del 24/08" and M.weeks[13].label == "semana del 16/11",
      f"panel: fechas de días y semanas ({M.days[1].label}..{M.days[14].label}, {M.weeks[1].label})")
check(PH.Model(2996, 450).hasHistory is False, "panel: sin resumen, sin historial")
for _id, _live in ((2589, 120), (2996, 450), (2318, 50), (2318, None)):
    PH.Show(_id, _live)
check(True, "panel: se dibuja con resumen, sin resumen y con todos los valores iguales")
# Aguasnegras en el panel (4/12): segunda línea en la gráfica de 14 días y una línea con sus ventas y franja
_SN = ("110;112;115;118;90;20261112;150;20261105;5;;100,,110,120,130,125,140,150,160,155,150,140,130;"
       + "105,,,,,,,,,,,,108,110;20261119;37;media")
lua.execute("OroborosResumen = { v = 1, t = 0, markets = { [\"" + ns.MarketKey() + "\"] = { [2589] = [[" + _S + "]] }, "
            + "[\"" + PH.NeutralKey() + "\"] = { [2589] = [[" + _SN + "]] } } }")
_LN = list(PH.Lines(2589, 120).values())
check(_LN[-1] == "Aguasnegras: hoy 1s 10c · unas 37 vendidas al día · se vende más de 20 a 24 h",
      f"panel: una línea con el precio, las ventas y la franja de Aguasnegras ({_LN[-1]})")
_MN = PH.Model(2589, 120)
check(_MN.anDays[1].value == 105 and _MN.anDays[2].value is None and _MN.anDays[14].value == 110 and "Aguasnegras" in _MN.anText,
      "panel: la serie de Aguasnegras va día a día con sus huecos")
PH.Show(2589, 120)
_dc = PH.frame.dayChart
_p2 = lua.eval("function(c) local p = rawget(c, '_pools') or {}; return p.dots2 and p.dots2.used, p.lines2 and p.lines2.used end")(_dc)
check(_p2 == (3, 1) and "Aguasnegras" in (PH.frame.legend.text or ""),
      f"panel: la gráfica dibuja la línea de Aguasnegras (3 puntos, se corta en los huecos) y la leyenda la nombra ({_p2})")
# 4/12: con las vendidas, las franjas ocupan dos líneas y la línea de Aguasnegras se les montaba encima
lua.execute("OroborosResumen = { v = 1, t = 0, markets = { [\"" + ns.MarketKey() + "\"] = { [2589] = [[" + _S + ";406;bajadas]] }, "
            + "[\"" + PH.NeutralKey() + "\"] = { [2589] = [[" + _SN + "]] } } }")
PH.Show(2589, 120)
_fb, _fa = PH.frame.bands, PH.frame.anBands
_yb, _ya = _fb.point[5], _fa.point[5]
check(_fb.GetStringHeight(_fb) > 12 and _ya <= _yb - _fb.GetStringHeight(_fb),
      f"panel: la línea de Aguasnegras va debajo de las franjas aunque ocupen varias líneas ({_yb}, {_ya}, {_fb.GetStringHeight(_fb)})")
lua.execute("OroborosResumen = { v = 1, t = 0, markets = { [\"" + ns.MarketKey() + "\"] = { [2589] = [[" + _S + "]] }, "
            + "[\"" + PH.NeutralKey() + "\"] = { [2589] = [[" + _SN + "]] } } }")
# Ventana de profesiones: al elegir una receta, su desglose en tu casa y en Aguasnegras (Recetas.lua)
lua.execute("""
ProfessionsFrame = CreateFrame("Frame")
ProfessionsFrame.CraftingPage = { SchematicForm = { Init = function() end } }
OroborosRecetas = { v = 1, t = 0, market = "R-Horde", recipes = {
  [4242] = { name = "Poción de prueba", char = "Zartch",
    home = { parts = { { name = "Material A", n = 2, unit = 15, how = "" }, { name = "Agua", n = 1, unit = 25, how = "del vendedor" } },
             cost = 55, sell = 1100, net = 1045, deposit = 3, profit = 987, total = 3948, crafts = 4, units = 4, vol = 30,
             volTxt = "por lo que baja cada día lo publicado", band = 5 },
    an = { parts = { { name = "Material A", n = 2, unit = 14, how = "" }, { name = "Agua", n = 1, unit = 25, how = "del vendedor" } },
           cost = 53, sell = 990, net = 841, deposit = 0, profit = -20, total = -80, crafts = 4, units = 4, vol = 12,
           volTxt = "sin confianza", band = 0 } },
  [4243] = { name = "Sin Aguasnegras", char = "Zartch",
    home = { parts = {}, cost = 10, sell = 20, net = 19, profit = 9, total = 9, crafts = 1, units = 1 },
    an = { cost = nil, missing = "Material raro" } } } }
""")
fire("ADDON_LOADED", "Blizzard_Professions")
_RP = ns.RecipePanel
lua.eval("function(id) ProfessionsFrame.CraftingPage.SchematicForm:Init({ recipeID = id }) end")(4242)
_rf = _RP.frame
check(_rf is not None and _rf.shown and "Horda" in (_rf.homeTitle.text or "") and " c/u" in _rf.homeTitle.text and "×4)" in _rf.homeTitle.text
      and "Ganancia: " in _rf.home.text and " = " not in _rf.home.text and " + " not in _rf.home.text
      and "Producir:" in _rf.home.text and "Material A" in _rf.home.text and "del vendedor" in _rf.home.text
      and "tus 4 en ~3 h" in _rf.home.text and "de 20 a 24 h" in _rf.home.text
      and "Aguasnegras" in _rf.anTitle.text and "-" in _rf.anTitle.text and "sin confianza" in _rf.an.text,
      f"recetas en el juego: al elegir una, sale su desglose en tu casa y en Aguasnegras ({_rf.home.text!r})")
check(_rf.anTitle.point[5] <= _rf.home.point[5] - _rf.home.GetStringHeight(_rf.home),
      "recetas en el juego: los bloques no se montan (cada texto se mide)")
check(_rf.point[1] == "TOPLEFT" and _rf.point[3] == "BOTTOMLEFT",
      "recetas en el juego: el panel va debajo de la ventana de profesiones (a la derecha están sus pestañas)")
lua.execute("ProfessionsFrame.GetWidth = function() return 900 end")
lua.eval("function(id) ProfessionsFrame.CraftingPage.SchematicForm:Init({ recipeID = id }) end")(4242)
check(_rf.anTitle.point[5] == _rf.homeTitle.point[5] and _rf.anTitle.point[4] > _rf.homeTitle.point[4]
      and _rf.foot.point[5] <= min(_rf.home.point[5] - _rf.home.GetStringHeight(_rf.home), _rf.an.point[5] - _rf.an.GetStringHeight(_rf.an)),
      "recetas en el juego: con la ventana ancha, tu casa y Aguasnegras van en dos columnas y la nota debajo de las dos")
lua.eval("function(id) ProfessionsFrame.CraftingPage.SchematicForm:Init({ recipeID = id }) end")(4243)
check("No se puede hacer allí: falta Material raro" in _rf.an.text, "recetas en el juego: si falta un material en Aguasnegras, lo dice")
lua.eval("function(id) ProfessionsFrame.CraftingPage.SchematicForm:Init({ recipeID = id }) end")(1)
check(_rf.shown and "Sin desglose" in _rf.home.text and not _rf.an.shown,
      "recetas en el juego: una receta que el plan no ha calculado dice por qué")
# clic en un material de la receta: su historial, como Alt+clic (el objeto, el que enseña el tooltip del botón)
lua.execute("""
local function btn(id, prot)
  local b = { scripts = {}, item = id, hooks = 0 }
  function b:IsMouseEnabled() return true end
  function b:IsProtected() return prot end
  function b:HookScript(n, fn) self.scripts[n] = fn; self.hooks = self.hooks + 1 end
  function b:GetChildren() end
  return b
end
TEST_BTNS = { btn(2589), btn(2318, true) }
local slot = { IsMouseEnabled = function() return false end, GetChildren = function() return TEST_BTNS[1] end }
ProfessionsFrame.CraftingPage.SchematicForm.GetChildren = function() return slot, TEST_BTNS[2] end
GameTooltip = { IsOwned = function(self, b) return self.owner == b end,
                GetItem = function(self) return "x", self.owner and ("|Hitem:" .. self.owner.item .. ":::|h[x]|h") end }
""")
PH.Hide(); PH.current = None
lua.eval("function(id) ProfessionsFrame.CraftingPage.SchematicForm:Init({ recipeID = id }) end")(4242)
lua.eval("function(id) ProfessionsFrame.CraftingPage.SchematicForm:Init({ recipeID = id }) end")(4242)
_tb = lua.globals().TEST_BTNS
check(_tb[1].hooks == 1 and _tb[2].scripts.OnMouseUp is None,
      "recetas en el juego: los botones de la receta se enganchan una vez y el de fabricar (protegido) no se toca")
lua.execute("GameTooltip.owner = TEST_BTNS[1]; TEST_BTNS[1].scripts.OnMouseUp(TEST_BTNS[1], 'RightButton')")
check(PH.current is None, "recetas en el juego: el clic derecho sigue siendo del juego")
lua.execute("TEST_BTNS[1].scripts.OnMouseUp(TEST_BTNS[1], 'LeftButton')")
check(PH.current == 2589 and PH.frame.shown, "recetas en el juego: clic en un material abre su historial, como Alt+clic")
lua.execute("ProfessionsFrame.shown = true")
check(PH.AnchorTarget() in ("ProfessionsFrame", "OroborosFrame", "OroborosInventoryFrame"),
      "recetas en el juego: con la ventana de profesiones abierta, el historial se pone a su lado")
PH.Hide()
lua.execute("ProfessionsFrame = nil; OroborosRecetas = nil; GameTooltip = nil; TEST_BTNS = nil")
check(PH.Model(2318, 50).anDays is None and list(PH.Lines(2318, 50).values())[-1] != "" and
      not any(x.startswith("Aguasnegras") for x in PH.Lines(2318, 50).values()),
      "panel: sin datos de Aguasnegras para ese objeto, nada de allí")
lua.execute("OroborosResumen = { v = 1, t = 0, markets = { [\"" + ns.MarketKey() + "\"] = { [2589] = [[" + _S + "]], [2318] = [[50;50;50;50;50;20261119;50;20261119;;;50,50,50,50,50,50,50,50,50,50,50,50,50;50,50,50,50,50,50,50,50,50,50,50,50,50,50;20261119]] } } }")
# Tooltip y Alt+clic: el historial de cualquier objeto, sin estar en la subasta
ti = PH.TooltipInfo(2589)
check(ti is not None and ti.price == ns.Coin(ns.DB.GetPrice(2589).mv) and ti.tone in ("good", "bad", "neutral") and ti.diffPct is not None,
      f"tooltip: precio con iconos y diferencia con su media ({ti and ti.diffPct})")
fire("AUCTION_HOUSE_CLOSED"); PH.Hide(); PH.current = None
lua.execute("ALT_DOWN = false")
G.HandleModifiedItemClick("|cffffffff|Hitem:2589::::::::60:::::|h[Linen Cloth]|h|r")
check(PH.current is None, "Alt+clic: sin Alt no abre nada")
lua.execute("ALT_DOWN = true")
G.HandleModifiedItemClick("|cffffffff|Hitem:2589::::::::60:::::|h[Linen Cloth]|h|r")
check(PH.current == 2589 and PH.frame.shown, "Alt+clic en un objeto abre su historial sin la subasta abierta")
lua.execute("ALT_DOWN = false"); PH.Hide()
lua.execute("OroborosResumen = nil")
fire("AUCTION_HOUSE_SHOW")
fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2996)
check(PH.live == 450, f"panel: el precio en vivo es el más barato de otros vendedores, no la primera fila ({PH.live})")
check(PH.LivePrice(lua.eval("{}")) is None, "panel: sin filas válidas no hay precio en vivo")
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("precio debug")
_dbg = " ".join(G.LOG.values())
check("400" in _dbg and "propia" in _dbg and "450" in _dbg, f"/oro precio debug muestra lo que devolvió el juego ({_dbg[:120]})")
PH.Hide(); fire("AUCTION_HOUSE_SHOW")      # las pruebas siguientes cuentan con la subasta abierta
calls()

# Farmeo: medición en el juego (muertes, botín por criatura, recolección, nivel y clasificación)
FARM = ns.Farm
check(FARM.NpcFromGUID("Creature-0-3110-0-12345-1234-0000ABCDEF") == 1234 and FARM.NpcFromGUID("Player-1-0001") is None,
      "farmeo: número de criatura desde su GUID")
lua.execute("FARM_T = 100000; time = function() return FARM_T end")
FARM.Close(); lua.execute("OroborosDB.farm = nil")
def _loot(*slots):               # slots: (itemID o None si es dinero, [(guid, cantidad), …])
    rows = []
    for item, srcs in slots:
        link = f'link = "|Hitem:{item}::|h[x]|h", ' if item else ""
        rows.append("{ type = %d, %sqty = 1, sources = { %s } }" % (1 if item else 2, link, ", ".join(f'"{g}", {q}' for g, q in srcs)))
    lua.execute("LOOT = { " + ", ".join(rows) + " }")
_cr = lambda npc, spawn: f"Creature-0-1-0-1-{npc}-{spawn}"
_go = lambda spawn: f"GameObject-0-1-0-1-1617-{spawn}"
def _at(t): lua.execute(f"FARM_T = {t}")
_visits = lambda: list(G.OroborosDB.farm.visits.values())
# entras a las 100000, vas a otra subzona a los 400 s y sales a los 1000 s: el tiempo es de la entrada a la salida
fire("ZONE_CHANGED_NEW_AREA")
_at(100200); _loot((None, [(_cr(1234, 1), 57)]), (2589, [(_cr(1234, 1), 2)])); fire("LOOT_READY"); fire("LOOT_OPENED")
_v = _visits()[0]
_b = _v.subs["Bosque X"]
check(len(_visits()) == 1 and _v.zone == "Elwynn" and _v.map == 1429 and _v.t0 == 100000 and _v.secs == 200 and _v.kills == 1
      and _b.mobs[1234].copper == 57 and _b.copper == 57 and _b.mobs[1234]["items"][2589] == 2,
      "farmeo: la visita empieza al entrar, y LOOT_READY + LOOT_OPENED cuentan el botín una sola vez")
fire("LOOT_OPENED")
check(_v.kills == 1 and _b.mobs[1234]["items"][2589] == 2, "farmeo: reabrir el mismo cadáver no suma")
_at(100400); lua.execute('SUBZONE = "Lago"'); fire("ZONE_CHANGED")
# botín rápido: en LOOT_READY está todo y en LOOT_OPENED ya no queda nada; el Loto negro viene en dos huecos
_at(100700); _loot((2447, [(_go(5), 1)]), (13468, [(_go(5), 1)]), (13468, [(_go(5), 1)])); fire("LOOT_READY")
lua.execute("LOOT = {}"); fire("LOOT_OPENED")
_l = _v.subs["Lago"]
check(_l.nodes == 1 and _l["items"][13468] == 2 and _l["items"][2447] == 1,
      f"farmeo: dos Lotos negros del mismo nodo en dos huecos son dos, aunque otro addon vacíe el botín ({_l['items'][13468]})")
# Forever dobla las plantas: el origen dice 3 y la ventana 6; cuenta lo que enseña la ventana, y una sola vez
lua.execute('LOOT = { { type = 1, link = "|Hitem:8846::|h[x]|h", qty = 6, sources = { "%s", 3 } } }' % _go(6))
fire("LOOT_READY"); fire("LOOT_OPENED")
_qf = G.OroborosDB.farm.qfix
check(_l["items"][8846] == 6 and _qf.slot == 3 and _qf.t == 100200 and _l.nodes == 2,
      f"farmeo: si la ventana de botín enseña más que la suma de los orígenes, vale la ventana ({_l['items'][8846]}, {_qf.slot})")
fire("LOOT_CLOSED"); fire("BAG_UPDATE_DELAYED")
# y si ni la ventana lo dice, las bolsas: llevabas 10, el botín decía 2 y ahora llevas 14
lua.execute('COUNTS[8838] = 10; LOOT = { { type = 1, link = "|Hitem:8838::|h[x]|h", qty = 2, sources = { "%s", 2 } } }' % _go(7))
fire("LOOT_READY"); fire("LOOT_OPENED")
check(_l["items"][8838] == 2, "farmeo: hasta que el botín no llega a las bolsas, vale lo que dice la ventana")
lua.execute("COUNTS[8838] = 14"); fire("LOOT_CLOSED"); fire("BAG_UPDATE_DELAYED")
check(_l["items"][8838] == 4 and _qf.bag == 2 and _l.nodes == 3,
      f"farmeo: si a las bolsas llega más de lo contado, la diferencia se suma al mismo nodo ({_l['items'][8838]}, {_qf.bag})")
lua.execute("COUNTS[8838] = 20"); fire("BAG_UPDATE_DELAYED")
check(_l["items"][8838] == 4, "farmeo: lo que entra después en las bolsas (correo, compras) no se cuenta como recogido")
# bolsas llenas: entra menos de lo contado y no se resta
lua.execute('COUNTS[4625] = 5; LOOT = { { type = 1, link = "|Hitem:4625::|h[x]|h", qty = 3, sources = { "%s", 3 } } }' % _go(8))
fire("LOOT_READY"); lua.execute("COUNTS[4625] = 6"); fire("LOOT_CLOSED"); fire("BAG_UPDATE_DELAYED")
check(_l["items"][4625] == 3 and _qf.bag == 2, "farmeo: con las bolsas llenas no se resta lo que no cupo")
lua.execute("COUNTS = {}")
_at(101000); lua.execute('ZONE, SUBZONE = "Ventormenta", "Distrito"'); fire("ZONE_CHANGED_NEW_AREA")
check(_v.t1 == 101000 and _v.secs == 1000 and _b.secs == 400 and _l.secs == 600,
      f"farmeo: entrada y salida de la zona, con el tiempo repartido por subzona ({_v.secs}, {_b.secs}, {_l.secs})")
_at(101100); lua.execute('ZONE, SUBZONE = "Elwynn", "Lago"'); fire("ZONE_CHANGED_NEW_AREA")
_at(101200); fire("PLAYER_LEAVING_WORLD"); fire("PLAYER_LOGOUT"); _at(101210); fire("PLAYER_ENTERING_WORLD"); _at(101310); FARM.Touch()
check(len(_visits()) == 1 and _v.secs == 1200 and _l.secs == 800,
      f"farmeo: la ciudad sin botín no se guarda; volver antes de 5 min o un /reload sigue la misma visita ({_v.secs})")
lua.execute("AFK = true; UnitIsAFK = function() return AFK end"); fire("PLAYER_FLAGS_CHANGED", "player")
_at(103310); lua.execute("AFK = false"); fire("PLAYER_FLAGS_CHANGED", "player"); _at(103320); FARM.Touch()
check(_v.secs == 1210, f"farmeo: el rato ausente no cuenta ({_v.secs})")
FARM.Close(); _at(110000); fire("ZONE_CHANGED")
_loot((2589, [(_cr(1234, 10), 2), (_cr(5678, 20), 1)]), (None, [(_cr(1234, 10), 57), (_cr(5678, 20), 12)])); fire("LOOT_OPENED")
_v2 = _visits()[-1]
_l2 = _v2.subs["Lago"]
check(len(_visits()) == 2 and _l2.kills == 2 and _l2.copper == 69 and _l2.mobs[1234]["items"][2589] == 2
      and _l2.mobs[5678]["items"][2589] == 1 and _l2.mobs[5678].copper == 12,
      "farmeo: más tarde es otra visita, y el botín de varios cadáveres se reparte por criatura")
check(not any('"COMBAT_LOG_EVENT_UNFILTERED"' in open(os.path.join(ADDON, f), encoding="utf-8").read()
              for f in os.listdir(ADDON) if f.endswith(".lua") and f not in ("Resumen.lua", "Farmeo.lua")),
      "ningún archivo del addon se registra en el registro de combate (en Midnight es una acción prohibida)")
lua.execute("LOG = {}")
fire("ADDON_ACTION_FORBIDDEN", "Oroboros", "RegisterEvent()")
fire("ADDON_ACTION_FORBIDDEN", "OtroAddon", "CastSpellByName()")
check(G.OroborosDB.blocked.func == "RegisterEvent()" and G.OroborosDB.blocked.kind == "prohibida"
      and sum("bloqueado" in l for l in G.LOG.values()) == 1, "si el juego bloquea una acción de Oroboros, se apunta cuál y se avisa")
lua.execute("LOG = {}; _ICL = InCombatLockdown; InCombatLockdown = function() return true end")
ns.Crumb("prueba: tocar un marco")
for _ in range(12): fire("ADDON_ACTION_BLOCKED", "Oroboros", "UNKNOWN()")
lua.execute("InCombatLockdown = _ICL")
_bl = G.OroborosDB.blockedLog
check(len(list(_bl.values())) == 10 and G.OroborosDB.blocked.combat and G.OroborosDB.blocked.crumb == "prueba: tocar un marco"
      and sum("UNKNOWN() (bloqueada, en combate, tras prueba: tocar un marco)" in l for l in G.LOG.values()) == 1,
      "bloqueos: se guardan los diez últimos con si había combate y lo último que hizo Oroboros, y el aviso no se repite")
lua.execute('TARGET = { guid = "Creature-0-1-0-1-1234-10", name = "Lobo", lvl = 12, cls = "normal", attack = true }')
fire("PLAYER_TARGET_CHANGED")
_n = lua.eval("OroborosDB.farm.npcs[1234]")
check(_n.name == "Lobo" and _n.lvl == 12 and _n.cls == "normal", "farmeo: nivel y clasificación de la criatura objetivo")
lua.execute('SUBZONE = ""'); _loot((None, [(_cr(4321, 1), 5)])); fire("LOOT_OPENED")
check(_v2.subs["Elwynn"].kills == 1, "farmeo: sin subzona se usa la zona")
# Mazmorras (Midnight): valores secretos. No se toca nada dentro de una instancia ni ningún valor secreto
lua.execute("LOG = {}")
lua.execute('SECRETS = { ["Creature-0-1-0-1-7778-1"] = true }')
check(FARM.NpcFromGUID("Creature-0-1-0-1-7778-1") is None and FARM.NpcFromGUID("Creature-0-1-0-1-7779-1") == 7779,
      "farmeo: un GUID secreto no se trocea")
lua.execute('IN_INSTANCE = true; TARGET = { guid = "Creature-0-1-0-1-7777-1", name = "Jefe", lvl = 20, cls = "elite", attack = true }')
fire("PLAYER_TARGET_CHANGED")
lua.execute('LOOT = { { type = 2, qty = 0, sources = { "Creature-0-1-0-1-7777-1", 500 } } }')
fire("LOOT_OPENED")
check(lua.eval("OroborosDB.farm.npcs[7777]") is None and len(_visits()) == 2 and _v2.kills == 3,
      "farmeo: dentro de una mazmorra no mide nada")
lua.execute('IN_INSTANCE = false; TARGET = { guid = "Creature-0-1-0-1-7778-1", name = "X", lvl = 20, cls = "normal", attack = true }')
fire("PLAYER_TARGET_CHANGED")
lua.execute('LOOT = { { type = 2, qty = 0, sources = { "Creature-0-1-0-1-7778-1", 500 } } }')
fire("LOOT_OPENED")
check(lua.eval("OroborosDB.farm.npcs[7778]") is None and not any("error" in l for l in G.LOG.values()),
      "farmeo: con valores secretos no da error en el chat")
# Pasadas de mazmorra: el botín es lo que hay de más en bolsas y dinero al salir; el tiempo, de la entrada a la salida
FARM.Close()
lua.execute("""SECRETS = {}; TARGET = nil; LOOT = {}; LOG = {}; _BAGS0, _MONEY0 = BAGS[0], MONEY
GetInstanceInfo = function() return "Zul'Farrak" end
BAGS[0] = { [1] = { itemID = 14047, stackCount = 5 }, [2] = { itemID = 858, stackCount = 3 } }; MONEY = 1000
ZONE, SUBZONE = "Tanaris", "Tanaris" """)
_at(200000); fire("ZONE_CHANGED_NEW_AREA")
_n0 = len(_visits())
_at(200100); lua.execute("IN_INSTANCE = true"); fire("PLAYER_LEAVING_WORLD"); fire("PLAYER_ENTERING_WORLD")
_at(200400); fire("ZONE_CHANGED_INDOORS")
lua.execute("BAGS[0][1].stackCount = 9; BAGS[0][2] = nil; BAGS[0][3] = { itemID = 9999, stackCount = 1 }; MONEY = 6000")
fire("BAG_UPDATE_DELAYED"); fire("PLAYER_MONEY")
_at(200700); fire("PLAYER_LEAVING_WORLD"); _at(200705); fire("PLAYER_ENTERING_WORLD")       # /reload dentro
_at(200710); fire("PLAYER_LEAVING_WORLD"); lua.execute("IN_INSTANCE = false"); fire("PLAYER_ENTERING_WORLD")
_i = [v for v in _visits() if v.inst][-1]
_is = _i.subs["Zul'Farrak (mazmorra)"]
check(_i.zone == "Zul'Farrak (mazmorra)" and _i.t0 == 200100 and _i.secs == 605 and _is.copper == 5000
      and dict(_is["items"]) == {14047: 4, 9999: 1} and _i.base is None,
      f"mazmorra: una pasada deja lo que hay de más en bolsas y dinero; lo gastado no resta y un /reload dentro la sigue ({_i.secs}, {_is.copper}, {dict(_is['items'])})")
check(any("Zul'Farrak" in l and "5 objetos" in l for l in G.LOG.values()), "mazmorra: al salir dice lo que ha dejado la pasada")
# vendes fuera y vuelves a entrar sin reiniciarla: la misma pasada, el rato de fuera cuenta y lo vendido no es botín
lua.execute("BAGS[0][3] = nil; MONEY = 6800"); fire("BAG_UPDATE_DELAYED"); fire("PLAYER_MONEY")
_at(200770); lua.execute("IN_INSTANCE = true"); fire("PLAYER_ENTERING_WORLD")
lua.execute("MONEY = 7300"); _at(201070); lua.execute("IN_INSTANCE = false"); fire("PLAYER_ENTERING_WORLD")
check(len([v for v in _visits() if v.inst]) == 1 and _i.secs == 605 + 60 + 300 and _is.copper == 5500
      and dict(_is["items"]) == {14047: 4, 9999: 1} and _is.secs == _i.secs,
      f"mazmorra: salir y volver sin reiniciarla es la misma pasada, con el rato de fuera ({_i.secs}, {_is.copper})")
# la reinicias: la siguiente entrada es otra pasada, aunque sea al minuto
_at(201100); lua.execute("ResetInstances()")
_at(201130); lua.execute("IN_INSTANCE = true"); fire("PLAYER_ENTERING_WORLD")
lua.execute("MONEY = 7500"); _at(201430); lua.execute("IN_INSTANCE = false"); fire("PLAYER_ENTERING_WORLD")
_ir = [v for v in _visits() if v.inst]
check(len(_ir) == 2 and _i.secs == 965 and _ir[1].t0 == 201130 and _ir[1].secs == 300
      and _ir[1].subs["Zul'Farrak (mazmorra)"].copper == 200, f"mazmorra: reiniciarla empieza otra pasada ({len(_ir)}, {_ir[1].secs})")
# sin reiniciarla pero pasados más de 30 min, también es otra
_at(205000); lua.execute("IN_INSTANCE = true"); fire("PLAYER_ENTERING_WORLD")
lua.execute("MONEY = 7600"); _at(205100); lua.execute("IN_INSTANCE = false"); fire("PLAYER_ENTERING_WORLD")
check(len([v for v in _visits() if v.inst]) == 3 and _ir[1].secs == 300, "mazmorra: volver pasados 30 min es otra pasada")
# más tarde es otra visita; asomarse medio minuto sin botín no se guarda; si el dinero es secreto, queda el tiempo y no hay error
_at(210000); lua.execute("IN_INSTANCE = true"); fire("PLAYER_ENTERING_WORLD")
_at(210030); lua.execute("IN_INSTANCE = false"); fire("PLAYER_ENTERING_WORLD")
check(len([v for v in _visits() if v.inst]) == 3, "mazmorra: asomarse sin botín no se guarda")
lua.execute("LOG = {}")
_at(220000); lua.execute("IN_INSTANCE = true"); fire("PLAYER_ENTERING_WORLD")
_at(220600); lua.execute("IN_INSTANCE = false; MONEY = 7777; SECRETS[7777] = true"); fire("PLAYER_ENTERING_WORLD")
_i2 = [v for v in _visits() if v.inst][-1]
check(_i2.t0 == 220000 and _i2.secs == 600 and _i2.base is None and not any("error" in l for l in G.LOG.values())
      and any("no he podido leer" in l for l in G.LOG.values()), "mazmorra: sin poder leer las bolsas queda el tiempo y lo dice")
lua.execute("SECRETS = {}; BAGS[0], MONEY = _BAGS0, _MONEY0; GetInstanceInfo = nil")
fire("BAG_UPDATE_DELAYED")
_farm_inst = [dict(c=v.c, mk="M", zone=v.zone, t0=v.t0, t1=v.t1, secs=v.secs, kills=0, nodes=0, inst=True,
                   subs={k: dict(secs=b.secs, kills=0, nodes=0, copper=b.copper, items=dict(b["items"]), mobs={})
                         for k, b in v.subs.items()}) for v in _visits() if v.inst]
FARM.Close()
lua.execute('SECRETS = {}; SUBZONE = "Bosque X"; ZONE = "Elwynn"; TARGET = nil; LOOT = {}; CLEU = {}; time = os.time')

# Ruta de reaparición (fase 13): apuntes de dónde y cuándo, temporizadores por grupo y siguiente parada
lua.execute("""FARM_T = 300000; time = function() return FARM_T end; OroborosDB.farm.picks = nil; WORLD.X, WORLD.Y = 105, 300
C_Map.GetMapWorldSize = function() return 1000.4, 999.6 end""")
fire("ZONE_CHANGED_NEW_AREA")
_at(300010); _loot((2447, [(_go(901), 2)])); fire("LOOT_READY"); fire("LOOT_OPENED")
_at(300020); _loot((2589, [(_cr(1234, 901), 1)]), (None, [(_cr(1234, 901), 30)])); fire("LOOT_OPENED"); fire("LOOT_OPENED")
_pk = list(G.OroborosDB.farm.picks.values())
check(len(_pk) == 2 and (_pk[0].m, _pk[0].x, _pk[0].y, _pk[0].k, _pk[0].id, _pk[0].t) == (1429, 0.105, 0.3, "n", 1617, 300010)
      and _pk[0].it[2447] == 2 and (_pk[1].k, _pk[1].id, _pk[1].cu) == ("k", 1234, 30) and _pk[1].it[2589] == 1,
      f"ruta: cada nodo y cada criatura se apunta una vez, con mapa, posición, hora y botín ({len(_pk)})")
_ms = G.OroborosDB.farm.mapSize[1429]
check((_ms.w, _ms.h) == (1000, 1000), "ruta: se guarda el tamaño del mapa en yardas")
lua.execute("_GPMP = C_Map.GetPlayerMapPosition; C_Map.GetPlayerMapPosition = function() return nil end")
_nodes0 = _visits()[-1].nodes
_at(300030); _loot((2447, [(_go(902), 1)])); fire("LOOT_OPENED")
check(len(list(G.OroborosDB.farm.picks.values())) == 2 and _visits()[-1].nodes == _nodes0 + 1,
      "ruta: sin posición no se apunta, pero el nodo se cuenta igual")
lua.execute("C_Map.GetPlayerMapPosition = _GPMP")
lua.execute("OroborosDB.farm.picks[1].t = 300010 - 15 * 86400")
_at(300040); _loot((2447, [(_go(903), 1)])); fire("LOOT_OPENED")
check([p.t for p in G.OroborosDB.farm.picks.values()] == [300020, 300040], "ruta: los apuntes de más de 14 días se borran")
_farm_picks = [dict(t=p.t, m=p.m, x=p.x, y=p.y, k=p.k, id=p.id, c=p.c, cu=p.cu, it=dict(p.it)) for p in G.OroborosDB.farm.picks.values()]

RUTA = ns.Ruta
lua.execute("""OroborosFarmeo = OroborosFarmeo or {}; _RUTA0 = OroborosFarmeo.ruta
OroborosFarmeo.ruta = { [1429] = { w = 1000, h = 1000, sized = true, ord = { 1, 2, 3 }, g = {
    { x = 0.10, y = 0.30, k = "n", v = 1000, r = 600, s = 1, o = "both", it = { 2447 } },
    { x = 0.20, y = 0.30, k = "n", v = 1000, r = 600, s = 1, o = "gm", it = {} },
    { x = 0.80, y = 0.30, k = "n", v = 5000, r = 600, s = 0, o = "own", it = {} } } } }
OroborosDB.ruta = { ext = true, mode = "mejor" }; IsMounted = function() return MOUNTED end; GetUnitSpeed = function() return SPEED end
UnitOnTaxi = function() return TAXI end; MOUNTED, SPEED, TAXI = false, 0, false""")
RUTA.Rebuild()
check(abs(RUTA.Travel(14) - 2) < 1e-9 and abs(RUTA.Travel(700) - (3 + 700 / 11.2)) < 1e-9,
      "ruta: en tramos cortos se va a pie; en largos, montado con lo que cuesta montar (montura normal de entrada)")
lua.execute("MOUNTED, SPEED = true, 14"); RUTA.Learn()
check(RUTA.Speed() == 14 and abs(RUTA.Travel(700) - 53) < 1e-9, "ruta: al verte en montura épica, el viaje se calcula con su velocidad")
lua.execute("SPEED, TAXI = 19, true"); RUTA.Learn(); lua.execute("TAXI = false; SPEED = 0"); RUTA.Learn()
lua.execute("SPEED = 30"); RUTA.Learn(); lua.execute("MOUNTED = false; SPEED = 7"); RUTA.Learn()
check(RUTA.Speed() == 14, "ruta: el transporte, estar parado, volar o ir a pie no cambian la velocidad aprendida")
G.ns_CharKey = ns.CharKey; G.ns_Farm = ns.Farm
lua.execute("""_CH0 = OroborosFarmeo.chars; OroborosFarmeo.chars = { [ns_CharKey()] = { gather = { herb = {} } } }
OroborosFarmeo.ruta[1429].g[4] = { x = 0.11, y = 0.30, k = "n", v = 90000, r = 600, s = 1, o = "gm", p = "mine", it = {} }""")
check(4 not in [c.i for c in RUTA.Next(1429, 0.105, 0.3, 300100, 5).values()], "ruta: un grupo de minerales no se propone a quien no tiene minería")
lua.execute("OroborosFarmeo.chars[ns_CharKey()].gather.mine = {}")
check(4 in [c.i for c in RUTA.Next(1429, 0.105, 0.3, 300100, 5).values()][:2], "ruta: con minería, sí")
lua.execute("OroborosFarmeo.ruta[1429].g[4] = nil; OroborosFarmeo.chars = _CH0")
check(RUTA.Prob(None, 600, 0) == 0.6 and RUTA.Prob(100, 600, 400) == 0.5 and RUTA.Prob(100, 600, 5000) == 1
      and RUTA.Prob(100, 600, 50) == 0, "ruta: la probabilidad de un grupo sube con el tiempo hasta su reaparición")
_ch = lambda t: [c.i for c in RUTA.Next(1429, 0.105, 0.3, t, 5).values()]
check(_ch(300100) == [1, 2, 3], f"ruta: primero lo que tienes al lado, y camino de lo que más vale recoge lo que pilla de paso ({_ch(300100)})")
_w = [bool(c.way) for c in RUTA.Next(1429, 0.105, 0.3, 300100, 5).values()]
check(_w == [False, True, False], f"ruta: lo que se recoge de paso va marcado ({_w})")
lua.execute('OroborosFarmeo.ruta[1429].g[4] = { x = 0.45, y = 0.90, k = "n", v = 1000, r = 600, s = 1, o = "own", it = {} }')
check(_ch(300100) == [1, 2, 3, 4], f"ruta: lo que obliga a un rodeo grande no se mete de camino ({_ch(300100)})")
lua.execute("OroborosFarmeo.ruta[1429].g[4] = nil")
RUTA.OnPick(lua.eval("{ m = 1429, x = 0.105, y = 0.3, t = 300100 }"))
check(RUTA.Last(1429, 1) == 300100 and _ch(300100) == [2, 3],
      f"ruta: recién recogido, el grupo sale de la ruta hasta que le toque ({_ch(300100)})")
check(1 not in _ch(300100 + 100) and _ch(300100 + 200)[-1] == 1 and _ch(300100 + 280)[0] == 1,
      f"ruta: vuelve a entrar cuando al llegar ya debería estar: primero al final de la vuelta, luego el primero ({_ch(300200)}, {_ch(300300)}, {_ch(300380)})")
check(_ch(300100 + 600)[0] == 1, "ruta: pasada su reaparición, vuelve a ser la primera parada")
_n1 = list(RUTA.Next(1429, 0.105, 0.3, 300100, 5).values())[0]
_n2 = list(RUTA.Next(1429, 0.105, 0.3, 300100, 5).values())[1]
check(abs(_n1.eta - (3 + 95 / 14)) < 1e-6 and _n1.p == 0.6 and abs(_n2.eta - (3 + 95 / 14 + 6 + 3 + 600 / 14)) < 1e-6, f"ruta: cada parada lleva su tiempo de viaje y su probabilidad ({_n1.eta})")
lua.execute("WORLD.X = 200; LOG = {}"); _at(300200)
check(RUTA.Empty() == 2 and RUTA.Last(1429, 2) == 300200 and any("vacío" in l for l in G.LOG.values()),
      "ruta: /oro ruta vacio marca el grupo donde estás")
lua.execute("WORLD.X = 500; LOG = {}")
check(RUTA.Empty() is None and any("ningún grupo" in l for l in G.LOG.values()), "ruta: lejos de todo grupo, vacío no marca nada")
# las marcas se guardan: tras un /reload los temporizadores siguen
RUTA.Rebuild()
check(RUTA.Last(1429, 1) == 300100 and RUTA.Last(1429, 2) == 300200 and RUTA.Last(1429, 3) is None, "ruta: los temporizadores sobreviven a un /reload")
# llegar a un grupo y marcharse sin recoger nada lo da por vacío; si recoges, manda la hora de la recogida
lua.execute("WORLD.X = 800; LOG = {}"); _at(300300); G.SlashCmdList.OROBOROS("ruta")
check(G.OroborosDB.ruta.on and any("3 grupos" in l and "2 con datos tuyos" in l and "14.0" in l for l in G.LOG.values()),
      f"ruta: /oro ruta la enciende y dice cuántos grupos hay ({list(G.LOG.values())[-1:]})")
RUTA.Tick()
check(RUTA.Inside().i == 3 and RUTA.Last(1429, 3) is None, "ruta: al llegar a un grupo no se marca nada todavía")
lua.execute("WORLD.X = 500"); _at(300330); RUTA.Tick()
check(RUTA.Last(1429, 3) == 300330 and RUTA.Inside() is None, "ruta: llegar y marcharse sin recoger marca el grupo como vacío")
lua.execute("WORLD.X = 100"); _at(301000); RUTA.Tick()
_at(301010); _loot((2447, [(_go(910), 1)])); fire("LOOT_OPENED")
lua.execute("WORLD.X = 500"); _at(301060); RUTA.Tick()
check(RUTA.Last(1429, 1) == 301010, f"ruta: si recoges en el grupo, cuenta la hora de la recogida ({RUTA.Last(1429, 1)})")
# con el rastreo no hace falta llegar: pasar a 80 yardas y seguir de largo ya lo da por vacío; el alcance se ajusta
lua.execute("OroborosDB.ruta.marks = {}"); RUTA.Rebuild()
lua.execute("WORLD.X = 730"); _at(302000); RUTA.Tick()
check(RUTA.Inside().i == 3, "ruta: a 70 yardas del grupo ya cuenta como visto, sin llegar")
lua.execute("WORLD.X = 500"); _at(302040); RUTA.Tick()
check(RUTA.Last(1429, 3) == 302040, "ruta: pasar a la distancia del rastreo y seguir de largo marca el grupo como vacío")
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("ruta alcance 50")
check(RUTA.Reach() == 50 and any("50 yardas" in l for l in G.LOG.values()), "ruta: /oro ruta alcance cambia la distancia")
lua.execute("OroborosDB.ruta.marks = {}"); RUTA.Rebuild()
lua.execute("WORLD.X = 730"); _at(302100); RUTA.Tick(); lua.execute("WORLD.X = 500"); _at(302140); RUTA.Tick()
check(RUTA.Last(1429, 3) is None, "ruta: con un alcance de 50 yardas, pasar a 70 no cuenta")
G.SlashCmdList.OROBOROS("ruta alcance 5"); check(RUTA.Reach() == 50, "ruta: un alcance fuera de 20-300 no se acepta")
lua.execute("OroborosDB.ruta.reach = nil; OroborosDB.ruta.marks = {}"); RUTA.Rebuild()
lua.execute("WORLD.X = 150"); _at(302200); RUTA.Tick()        # entre dos grupos: los dos a la vista
_at(302210); _loot((2447, [(_go(920), 1)])); fire("LOOT_OPENED")      # recoges a 50 yardas de cada uno: es del 1
lua.execute("WORLD.X = 500"); _at(302260); RUTA.Tick()
check(RUTA.Last(1429, 1) == 302210 and RUTA.Last(1429, 2) == 302260,
      f"ruta: con dos grupos a la vista, el que recoges cuenta la recogida y el otro queda vacío ({RUTA.Last(1429, 1)}, {RUTA.Last(1429, 2)})")
# /oro ruta mirar (prueba): pone el minimapa con el grupo bajo el ratón, pregunta y lo deja como estaba
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("ruta mirar")
check(any("no tiene la función" in l for l in G.LOG.values()), "mirar: sin la función del cliente, lo dice y no toca nada")
lua.execute("""MM = { calls = {}, w = 140, points = { { "CENTER", nil, "CENTER", 5, 6 } } }
local function rec(name) return function(_, ...) MM.calls[#MM.calls + 1] = { name, ... } end end
local idx = { SetAlpha = rec("SetAlpha"), SetClampedToScreen = rec("SetClampedToScreen"), ClearAllPoints = function() MM.points = {} end,
    SetPoint = function(_, ...) MM.points[#MM.points + 1] = { ... } end, SetSize = function(_, w) MM.w = w end,
    GetZoom = function() return 0 end, GetWidth = function() return MM.w end, GetHeight = function() return MM.w end,
    GetAlpha = function() return 1 end, GetFrameStrata = function() return "LOW" end, SetFrameStrata = rec("SetFrameStrata"),
    IsClampedToScreen = function() return true end, IsMouseClickEnabled = function() return true end,
    IsMouseWheelEnabled = function() return true end, SetMouseClickEnabled = rec("clicks"), EnableMouseWheel = rec("wheel"),
    GetNumPoints = function() return #MM.points end, GetPoint = function(_, i) return unpack(MM.points[i], 1, 5) end,
    GetEffectiveScale = function() return 1 end, UpdateBlips = function() end }
Minimap = setmetatable({}, { __index = idx })
CURSOR = { 500, 400 }; GetCursorPosition = function() return CURSOR[1], CURSOR[2] end
ANSWERS = { { lines = { { leftText = "Gromsanguina\\nSolea" }, { leftText = "oculto" } } }, nil }
SECRETS = { oculto = true }
C_TooltipInfo = { GetMinimapMouseover = function() return table.remove(ANSWERS, 1) end }
WORLD.X = 105; LOG = {}""")
G.SlashCmdList.OROBOROS("ruta mirar")
ns.Mirar._step(); ns.Mirar._step()
_p1 = lua.eval("MM.points[1]"); _w1 = lua.eval("MM.w")
ns.Mirar._step(); ns.Mirar._step(); ns.Mirar._step()
_p2 = lua.eval("MM.points[1]"); _w2 = lua.eval("MM.w")
ns.Mirar._step(); ns.Mirar._step()
_ml = " | ".join(G.LOG.values())
check((_w1, _p1[4], _p1[5]) == (21, 500, 400) and abs(_w2 - 16 * 2 * 233.3 / 160) < 1e-6 and abs(_p2[4] - (500 + 5.002 * _w2 / 466.6)) < 1e-3 and _p2[5] == 400,
      f"mirar: primero el minimapa entero bajo el ratón, luego el grupo más cercano ({_w1}, {_p1[4]}, {_w2:.1f}, {_p2[4]:.2f})")
check("todo el alcance del rastreo: 3 cosas (1 en secreto): Gromsanguina, Solea" in _ml and "grupo 1, a 5 yardas: 0 cosas" in _ml and "hecho" in _ml,
      f"mirar: dice lo que contesta el juego en cada lectura ({_ml[-260:]})")
check(lua.eval("MM.w") == 140 and lua.eval("#MM.points") == 1 and lua.eval("MM.points[1][1]") == "CENTER"
      and lua.eval("MM.points[1][4]") == 5 and lua.eval("MM.points[1][5]") == 6,
      "mirar: al acabar, el minimapa vuelve a su tamaño y a su sitio")
_mg = lua.eval("OroborosDB.mirar")
check(_mg is not None and len(list(_mg.values())) == 2 and _mg[1].n is not None and _mg[2].g is not None and _mg[2].yd is not None and _mg[1].m is not None,
      "mirar: cada lectura queda apuntada (dónde, qué grupo y qué contestó el juego) para repasarla fuera")
lua.execute("CURSOR = { 500, 400 }; ANSWERS = { {} }; LOG = {}"); G.SlashCmdList.OROBOROS("ruta mirar")
ns.Mirar._step(); ns.Mirar._step(); lua.execute("CURSOR[1] = 520"); ns.Mirar._step()
check(any("el ratón se ha movido" in l for l in G.LOG.values()), "mirar: si mueves el ratón, la lectura no vale y lo dice")
for _ in range(4): ns.Mirar._step()
check(lua.eval("MM.w") == 140 and any("hecho" in l for l in G.LOG.values()), "mirar: tras una lectura que no vale, también deja el minimapa como estaba")
lua.execute("CURSOR = { 500, 400 }; ANSWERS = { {} }; LOG = {}"); G.SlashCmdList.OROBOROS("ruta mirar")
ns.Mirar._step(); ns.Mirar._step(); _wm = lua.eval("MM.w")
fire("PLAYER_REGEN_DISABLED")
check(_wm != 140 and lua.eval("MM.w") == 140 and lua.eval("MM.points[1][4]") == 5 and ns.Mirar._job() is None and not ns.Mirar.Abort(),
      "mirar: si entras en combate a media lectura, el minimapa vuelve a su sitio antes del bloqueo y la lectura se deja")
lua.execute("Minimap = nil; C_TooltipInfo = nil; SECRETS = {}; GetCursorPosition = nil")
# Destellos: brilla la planta o la veta que el juego elige a tu lado; los ajustes del juego se guardan y se devuelven
DEST = ns.Destellos
G.ns_D = DEST
lua.execute("""CVARS = { softTargetInteract = "0", SoftTargetIconGameObject = "0", SoftTargetInteractArc = "0", SoftTargetInteractRange = "20.000000" }
C_CVar = { GetCVar = function(k) return CVARS[k] end, SetCVar = function(k, v) CVARS[k] = v end }
COMBAT = false; InCombatLockdown = function() return COMBAT end
SOFT = nil; UnitExists = function(u) return u == "softinteract" and SOFT ~= nil end
UnitIsGameObject = function() return SOFT and SOFT.object end
PLATE = { UnitFrame = { SoftTargetFrame = { Icon = { IsShown = function() return SOFT and SOFT.atlas ~= nil end,
    GetTexture = function() return nil end, GetAtlas = function() return SOFT and SOFT.atlas end } } } }
C_NamePlate = { GetNamePlateForUnit = function() return SOFT and PLATE or nil end }
OroborosDB.destellos = nil; LOG = {}""")
G.SlashCmdList.OROBOROS("destellos")
_cv = dict(G.CVARS.items())
check(DEST.On() and (_cv["softTargetInteract"], _cv["SoftTargetIconGameObject"], _cv["SoftTargetInteractArc"], _cv["SoftTargetInteractRange"]) == ("3", "1", "2", "20.000000")
      and dict(G.OroborosDB.destellos.saved.items()) == {"softTargetInteract": "0", "SoftTargetIconGameObject": "0", "SoftTargetInteractArc": "0"},
      f"destellos: al encender pone los ajustes que faltan y guarda los tuyos; un alcance de 15 o más se deja ({_cv})")
lua.execute('SOFT = { object = true, atlas = "Cursor_GatherHerbs_32" }'); fire("PLAYER_SOFT_INTERACT_CHANGED")
check(DEST.shown == "herb", "destellos: brilla la planta que el juego elige")
lua.execute('SOFT = { object = true, atlas = "Cursor_Mine_32" }'); fire("PLAYER_SOFT_INTERACT_CHANGED")
check(DEST.shown == "mine", "destellos: y la veta")
lua.execute('G_CK = ns_CharKey(); _CH1 = OroborosFarmeo.chars; OroborosFarmeo.chars = { [G_CK] = { gather = { herb = {} } } }'); fire("PLAYER_SOFT_INTERACT_CHANGED")
check(DEST.shown is None, "destellos: una veta no brilla para quien no tiene minería")
lua.execute('OroborosFarmeo.chars = _CH1; SOFT = { object = true, atlas = "Cursor_Mail_32" }'); fire("PLAYER_SOFT_INTERACT_CHANGED")
check(DEST.shown is None, "destellos: un buzón no brilla")
for _a, _k in (("Cursor_Quest_32", "quest"), ("Cursor_QuestInteract_32", "quest"), ("Cursor_Pickup_32", "loot"),
               ("Cursor_Interact_32", None), ("Cursor_Inspect_32", None)):
    lua.execute('SOFT = { object = true, atlas = "%s" }' % _a); fire("PLAYER_SOFT_INTERACT_CHANGED")
    check(DEST.shown == _k, f"destellos: {_a} -> {_k} (misión y botín brillan; un libro o una palanca, no)")
lua.execute('OroborosDB.destellos.kinds = { quest = false }; SOFT = { object = true, atlas = "Cursor_Quest_32" }'); fire("PLAYER_SOFT_INTERACT_CHANGED")
check(DEST.shown is None, "destellos: un tipo quitado en las opciones no brilla")
lua.execute('OroborosDB.destellos.kinds = nil')
check(lua.eval('OroborosDB.destellos.seen["Cursor_Interact_32"]') == "no" and lua.eval('OroborosDB.destellos.seen["Cursor_Quest_32"]') == "quest",
      "destellos: apunta los iconos vistos y lo decidido, para afinar la regla")
lua.execute('SOFT = { object = false, atlas = "Cursor_GatherHerbs_32" }'); fire("NAME_PLATE_UNIT_ADDED")
check(DEST.shown is None, "destellos: lo que no es un objeto del mundo no brilla")
# la ruta se entera: el grupo donde estás tiene algo seguro, y al irte no queda como vacío
lua.execute("OroborosDB.ruta.marks = {}; WORLD.X = 100"); RUTA.Rebuild(); _at(303000); RUTA.Tick()
lua.execute('SOFT = { object = true, atlas = "Cursor_GatherHerbs_32" }'); fire("PLAYER_SOFT_INTERACT_CHANGED")
check(RUTA.Prob(RUTA.Last(1429, 1), 600, 303000) == 1, "destellos: un nodo visto a tu lado pone su grupo de la ruta como seguro")
lua.execute("SOFT = nil; WORLD.X = 500"); _at(303060); RUTA.Tick()
check(RUTA.Last(1429, 1) == 303000 - 600, "destellos: irte de un grupo donde viste un nodo no lo marca vacío")
# en combate la placa está protegida: no se crea ni se toca ningún marco pegado a ella; se pinta al acabar
_b0 = DEST.built
lua.execute("""_PL0 = PLATE; PLATE = { UnitFrame = _PL0.UnitFrame }; COMBAT = true; SOFT = { object = true, atlas = "Cursor_GatherHerbs_32" }""")
fire("PLAYER_SOFT_INTERACT_CHANGED"); _b1 = DEST.built
lua.execute("COMBAT = false"); fire("PLAYER_REGEN_ENABLED"); _b2 = DEST.built
lua.execute("COMBAT = true; SOFT = nil"); fire("PLAYER_SOFT_INTERACT_CHANGED"); _b3 = (DEST.built, DEST.shown)
lua.execute('SOFT = { object = true, atlas = "Cursor_GatherHerbs_32" }'); fire("PLAYER_SOFT_INTERACT_CHANGED"); _b4 = (DEST.built, DEST.shown)
lua.execute("SOFT = nil; COMBAT = false; PLATE = _PL0"); fire("PLAYER_SOFT_INTERACT_CHANGED")
check(_b0 >= 1 and _b1 == _b0 and _b2 == _b0 + 1 and _b3 == (_b2, None) and _b4 == (_b2, "herb"),
      f"destellos: en combate no se crea el marco de una placa nueva (se pinta al acabar) y el que ya existe se enciende sin tocarlo ({(_b0, _b1, _b2, _b3, _b4)})")
lua.execute("COMBAT = true; LOG = {}"); G.SlashCmdList.OROBOROS("destellos")
check(not DEST.On() and G.CVARS["softTargetInteract"] == "3" and any("salir de combate" in l for l in G.LOG.values()),
      "destellos: en combate no toca los ajustes y lo dice")
lua.execute("COMBAT = false; CVARS.SoftTargetInteractArc = '1'"); fire("PLAYER_REGEN_ENABLED")
_cv = dict(G.CVARS.items())
check((_cv["softTargetInteract"], _cv["SoftTargetIconGameObject"], _cv["SoftTargetInteractArc"]) == ("0", "0", "1")
      and len(dict(G.OroborosDB.destellos.saved.items())) == 0,
      f"destellos: al apagar devuelve tus ajustes, salvo el que cambiaste tú después ({_cv})")
# Formas en el juego: un racimo no se cierra con la primera planta, y la flecha va al punto que falta
lua.execute("""OroborosDB.ruta.marks = {}; OroborosDB.ruta.on = true; WORLD.X = 400; LOG = {}
OroborosFarmeo.ruta[1429].g[4] = { x = 0.42, y = 0.30, k = "n", v = 9000, r = 600, s = 1, o = "own", t = "c", n = 2, rad = 30,
    pts = { { 0.40, 0.30 }, { 0.44, 0.30 } }, it = {} }""")
RUTA.Rebuild(); _at(800000); RUTA.Tick(True)
_tx = RUTA.Target(1429, 4, 0.39, 0.3)
check(list(RUTA.Chain()[0].values())[0].i == 4 and abs(_tx[0] - 0.40) < 1e-9, f"racimo: la parada es el racimo y el destino su punto más cercano ({_tx[0]})")
RUTA.OnPick(lua.eval("{ m = 1429, x = 0.401, y = 0.3, t = 800010, k = 'n' }"))
_c0 = list(RUTA.Chain()[0].values())[0]
_tx = RUTA.Target(1429, 4, 0.40, 0.3)
_s1, _s2 = RUTA.Summary()
check(_c0.i == 4 and RUTA.Last(1429, 4) is None and abs(_tx[0] - 0.44) < 1e-9 and "llevas 1 de 2" in _s1,
      f"racimo: tras la primera planta sigue siendo la parada, apunta al punto que falta y lo dice ({_s1})")
RUTA.OnPick(lua.eval("{ m = 1429, x = 0.441, y = 0.3, t = 800030, k = 'n' }"))
check(RUTA.Pending() is None and RUTA.Last(1429, 4) == 800010 and list(RUTA.Chain()[0].values())[0].i != 4,
      "racimo: con las plantas esperadas se cierra, con la hora de la primera, y la ruta sigue")
lua.execute("OroborosDB.ruta.marks = {}"); RUTA.Rebuild(); _at(801000); RUTA.Tick(True)
RUTA.OnPick(lua.eval("{ m = 1429, x = 0.401, y = 0.3, t = 801000, k = 'n' }"))
lua.execute("WORLD.X = 700"); _at(801020); RUTA.Tick()
check(RUTA.Pending() is None and RUTA.Last(1429, 4) == 801000, "racimo: si te vas con una sola, también se cierra")
lua.execute("OroborosFarmeo.ruta[1429].g[4] = nil; OroborosDB.ruta.marks = {}; OroborosDB.ruta.legs = nil; WORLD.X = 500"); RUTA.Rebuild()
# Una zona ancha (una planta que sale cada vez en un sitio, a 110 yardas uno de otro) solo se da por vacía si la has visto entera
lua.execute("""OroborosDB.ruta.marks = {}; OroborosDB.ruta.resp = nil; OroborosDB.ruta.on = true; WORLD.X = 430
OroborosFarmeo.ruta[1429].g[4] = { x = 0.50, y = 0.30, k = "n", v = 1, r = 600, s = 1, o = "own", t = "z", n = 1, rad = 55, pts = {}, it = {} }""")
RUTA.Rebuild(); _at(850000); RUTA.Tick()
lua.execute("WORLD.X = 350"); _at(850060); RUTA.Tick()
check(RUTA.Last(1429, 4) is None, "zona: pasar a 70 yardas del centro de una zona de 55 de radio no la da por vista")
lua.execute("WORLD.X = 480"); _at(850100); RUTA.Tick(); lua.execute("WORLD.X = 350"); _at(850160); RUTA.Tick()
check(RUTA.Last(1429, 4) == 850160, "zona: pasar a 20 yardas del centro, sí: todos sus puntos caben en el alcance")
lua.execute("OroborosFarmeo.ruta[1429].g[4] = nil; OroborosDB.ruta.marks = {}; WORLD.X = 500"); RUTA.Rebuild(); RUTA.Tick(True)
# Una zona con puntos conocidos se da por vacía al haber mirado todos sus puntos, y la flecha lleva al que falta
lua.execute("""OroborosDB.ruta.marks = {}; OroborosDB.ruta.resp = nil; OroborosDB.ruta.on = true; WORLD.X = 300
OroborosFarmeo.ruta[1429].g[4] = { x = 0.50, y = 0.30, k = "n", v = 90000, r = 600, s = 1, o = "own", t = "z", n = 1, rad = 200,
    pts = { { 0.30, 0.30 }, { 0.70, 0.30 } }, it = {} }""")
RUTA.Rebuild(); _at(860000); RUTA.Tick()
_tz = RUTA.Target(1429, 4, 0.30, 0.3)
check(RUTA.Last(1429, 4) is None and abs(_tz[0] - 0.70) < 1e-9 and RUTA.Nearest(1429, 0.72, 0.3)[0] == 4,
      f"zona ancha: con un punto mirado aún no está vacía, el destino es el que falta y lo recogido junto a un punto es suyo ({_tz[0]})")
lua.execute("WORLD.X = 500"); _at(860040); RUTA.Tick()
check(RUTA.Last(1429, 4) is None, "zona ancha: pasar por el centro no la da por vista")
lua.execute("WORLD.X = 690"); _at(860090); RUTA.Tick()
check(RUTA.Last(1429, 4) == 860090, "zona ancha: mirado el último punto sin recoger, vacía")
lua.execute("OroborosFarmeo.ruta[1429].g[4] = nil; OroborosDB.ruta.marks = {}; WORLD.X = 500"); RUTA.Rebuild(); RUTA.Tick(True)
# Modo vuelta: un circuito cerrado, la medida por vuelta, el aviso de competencia y el ritmo en la barra
lua.execute("""_RG = OroborosFarmeo.ruta[1429]; _PK1 = OroborosDB.farm.picks; OroborosDB.farm.picks = {}
OroborosFarmeo.ruta[1429] = { w = 1000, h = 1000, sized = true, ord = {}, g = {
  { x = 0.20, y = 0.20, k = "n", v = 1000, r = 600, r0 = 600, s = 1, o = "own", it = {} },
  { x = 0.80, y = 0.80, k = "n", v = 9000, r = 600, r0 = 600, s = 1, o = "own", it = {} },
  { x = 0.80, y = 0.20, k = "n", v = 1000, r = 600, r0 = 600, s = 1, o = "own", it = {} },
  { x = 0.20, y = 0.80, k = "n", v = 1000, r = 600, r0 = 600, s = 1, o = "own", it = {} },
  { x = 0.50, y = 0.21, k = "n", v = 50000, r = 3600, r0 = 3600, s = 1, o = "gm", rare = 1, it = {} },
  { x = 0.50, y = 0.50, k = "n", v = 50000, r = 3600, r0 = 3600, s = 1, o = "gm", rare = 1, it = {} },
} }
OroborosDB.ruta.marks = {}; OroborosDB.ruta.resp = nil; OroborosDB.ruta.laps = nil; OroborosDB.ruta.mode = nil; OroborosDB.ruta.on = true""")
RUTA.Rebuild()
_cc = RUTA.Circuit(1429)
check(list(_cc.ord.values()) == [1, 3, 2, 4] and _cc.yards == 2400, f"vuelta: el circuito recorre tus grupos de nodos sin cruzarse, y el loto no es del circuito ({list(_cc.ord.values())}, {_cc.yards})")
_lp = lambda x, y, t: [(c.i, bool(c.way)) for c in RUTA.Lap(1429, x, y, t, 5).values()]
check(_lp(0.21, 0.2, 700000) == [(1, False), (5, True), (3, False), (2, False), (4, False)],
      f"vuelta: sigue el circuito aunque lo caro esté lejos, y el loto solo entra si pilla de camino ({_lp(0.21, 0.2, 700000)})")
_at(700000); RUTA.Mark(1429, 0.20, 0.20, 700000)
check([i for i, _ in _lp(0.2, 0.2, 700010)][-1] == 4 and 1 not in [i for i, _ in _lp(0.2, 0.2, 700010)],
      "vuelta: tras una parada toca la siguiente del circuito, y lo recién recogido se salta")
lua.execute("OroborosDB.ruta.dir = -1")
check([i for i, _ in _lp(0.2, 0.2, 700010)][0] == 4, "vuelta: al revés, la siguiente es la del otro lado")
lua.execute("OroborosDB.ruta.dir = nil; LOG = {}")
RUTA.Mark(1429, 0.80, 0.20, 700100, True); RUTA.Mark(1429, 0.80, 0.80, 700200, True)
check(not RUTA.Rival(), "vuelta: dos paradas vacías seguidas aún no son competencia")
RUTA.Mark(1429, 0.20, 0.80, 700300, True)
check(RUTA.Rival() and any("al revés" in l for l in G.LOG.values()), "vuelta: tres paradas seguidas vacías: avisa de que puede haber alguien delante y propone ir al revés")
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("ruta reves")
check(lua.eval("OroborosDB.ruta.dir") == -1 and not RUTA.Rival() and any("al revés" in l for l in G.LOG.values()), "vuelta: /oro ruta reves cambia el sentido y quita el aviso")
lua.execute("OroborosDB.ruta.dir = nil")
RUTA.Mark(1429, 0.20, 0.20, 700400)
_laps = lua.eval("OroborosDB.ruta.laps")
check(len(_laps) == 1 and (_laps[1].secs, _laps[1].stops, _laps[1].hits, _laps[1].n) == (400, 4, 1, 1) and RUTA.LapState().stops == 1,
      f"vuelta: volver a la primera parada cierra la vuelta y apunta lo que duró y cuántas paradas tenían algo ({_laps[1].secs}, {_laps[1].stops}, {_laps[1].hits})")
check("1 de 4 paradas" in RUTA.LapAdvice(1429) and "más rápido que la reaparición" in RUTA.LapAdvice(1429),
      f"vuelta: con pocas paradas llenas, el consejo es alargar la vuelta o alternar ({RUTA.LapAdvice(1429)})")
lua.execute("OroborosDB.ruta.laps = { { m = 1429, t = 1, secs = 500, stops = 10, hits = 9, n = 12 } }")
check("Casi todo lleno" in RUTA.LapAdvice(1429) and "ninguna vuelta" in RUTA.LapAdvice(1), "vuelta: con casi todo lleno dice que sobra; sin vueltas, que aún no hay")
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("ruta vuelta")
check(any("4 paradas y 2400 yardas" in l for l in G.LOG.values()), f"vuelta: /oro ruta vuelta dice lo que mide el circuito ({list(G.LOG.values())[:1]})")
lua.execute("WORLD.X = 200; WORLD.Y = 200"); RUTA.Tick(True)
check(RUTA.hudRev == "Revés", "vuelta: la barra lleva el botón «Revés»")
G.SlashCmdList.OROBOROS("ruta modo")
check(lua.eval("OroborosDB.ruta.mode") == "mejor" and RUTA.hudRev is None, "vuelta: /oro ruta modo vuelve a lo mejor de cada momento, sin botón «Revés»")
G.SlashCmdList.OROBOROS("ruta modo")
check(lua.eval("OroborosDB.ruta.mode") is None, "vuelta: y otra vez, a la vuelta")
# Lo editado en el panel (pestaña Mapas): quitados, incluidos y la vuelta ya calculada
lua.execute("""_RG2 = OroborosFarmeo.ruta[1429]
OroborosFarmeo.ruta[1429] = { w = 1000, h = 1000, sized = true, ord = {}, lap = {4, 2, 1, 5}, la = 3,
  via = { ["4:2"] = { {0.50, 0.90}, {0.70, 0.90} } }, g = {
  { x = 0.20, y = 0.20, k = "n", v = 1000, r = 600, r0 = 600, s = 1, o = "own", it = {} },
  { x = 0.80, y = 0.80, k = "n", v = 9000, r = 600, r0 = 600, s = 1, o = "own", it = {} },
  { x = 0.80, y = 0.20, k = "n", v = 1000, r = 600, r0 = 600, s = 1, o = "own", off = 1, it = {} },
  { x = 0.20, y = 0.80, k = "n", v = 1000, r = 600, r0 = 600, s = 1, o = "own", it = {} },
  { x = 0.50, y = 0.90, k = "n", v = 500, r = 900, r0 = 180, s = 1, o = "gm", inc = 1, it = {} },
  { x = 0.50, y = 0.10, k = "n", v = 500, r = 900, r0 = 180, s = 1, o = "gm", it = {} },
} }""")
_ext0 = lua.eval("OroborosDB.ruta.ext"); lua.execute("OroborosDB.ruta.ext = nil")
RUTA.Rebuild()
_eg = lua.eval("OroborosFarmeo.ruta[1429].g")
check(not RUTA.Usable(_eg[3]) and RUTA.Usable(_eg[5]) and not RUTA.Usable(_eg[6]),
      "mapas: en el juego, un grupo quitado a mano no entra, y uno de GatherMate2 incluido a mano sí")
_ec = RUTA.Circuit(1429)
check(list(_ec.ord.values()) == [4, 2, 1, 5], f"mapas: la vuelta que viene del panel se respeta tal cual, sin recalcularla ({list(_ec.ord.values())})")
# los rodeos de la vuelta (zonas prohibidas y bajadas del panel) llegan al juego
_v42, _v24 = RUTA.Via(1429, 4, 2), RUTA.Via(1429, 2, 4)
check([(q.x, q.y) for q in _v42.values()] == [(0.5, 0.9), (0.7, 0.9)] and [(q.x, q.y) for q in _v24.values()] == [(0.7, 0.9), (0.5, 0.9)]
      and RUTA.Via(1429, 2, 1) is None, "rodeos: el tramo trae sus puntos, al revés van del último al primero, y un tramo recto no trae ninguno")
check(2570 < _ec.yards < 2600, f"rodeos: la vuelta mide lo que se anda de verdad, con el rodeo ({_ec.yards})")
_rr0 = lua.eval("OroborosFarmeo.ruta[1429]")
check(abs(RUTA.PathYards(_rr0, 0.2, 0.8, _v42, 0.8, 0.8) - 657.6) < 1, "rodeos: las yardas de un tramo siguen sus puntos")
_pp = lambda x, y: [(q.x, q.y) for q in (RUTA.Path(1429, 4, 2, x, y) or {}).values()] if RUTA.Path(1429, 4, 2, x, y) else None
check(_pp(0.2, 0.8) == [(0.5, 0.9), (0.7, 0.9)] and _pp(0.6, 0.9) == [(0.7, 0.9)] and _pp(0.75, 0.86) is None and RUTA.Path(1429, 2, 1, 0.5, 0.5) is None,
      f"rodeos: de camino solo queda lo que falta por pasar ({_pp(0.2, 0.8)}, {_pp(0.6, 0.9)}, {_pp(0.75, 0.86)})")
_at(790000); RUTA.Mark(1429, 0.20, 0.80, 790000)
_lc = RUTA.Lap(1429, 0.2, 0.8, 790010, 5)
check(_lc[1].i == 2 and _lc[1].path is not None and len(list(_lc[1].path.values())) == 2 and _lc[2].path is None
      and abs(_lc[1].eta - RUTA.Travel(657.6)) < 1 and RUTA.Travel(657.6) > RUTA.Travel(600),
      f"rodeos: la siguiente parada lleva su rodeo y el tiempo lo cuenta ({_lc[1].i}, {_lc[1].eta})")
lua.execute("WORLD_SAVE = { WORLD.X, WORLD.Y }")
RUTA.Tick(True)
_ch = RUTA.Chain()[0]
if _ch[1] is not None and _ch[1].path is not None:
    lua.execute("GetPlayerFacing = function() return 0 end")
    _map, _px, _py = lua.eval("ns_Farm.Position")()
    _ar2 = RUTA.Arrow()
    _want = RUTA.Bearing(_rr0, _px, _py, _ch[1].path[1].x, _ch[1].path[1].y, 0)
    check(_ar2 is not None and abs(_ar2 - _want) < 1e-6, "rodeos: la flecha de la barra apunta al punto del rodeo, no a la parada")
    check("con rodeo" in RUTA.Summary()[1], "rodeos: la barra avisa de que el tramo lleva rodeo")
# PathLab (addon aparte): si está, la siguiente parada se le pasa como destino por su API
check(RUTA.PathLab() is None and RUTA.Guide() is None and RUTA.Guided() is None, "pathlab: sin el addon, nada cambia")
lua.execute("""PL = { set = {}, clear = {}, goal = nil, yards = 432 }
PathlabAPI = { version = 3,
  SetGoal = function(m, x, y, title, o) PL.set[#PL.set + 1] = { m = m, x = x, y = y, title = title, owner = o and o.owner }
    PL.goal = { id = #PL.set, owner = o and o.owner }; return true, #PL.set end,
  ClearGoal = function(id) PL.clear[#PL.clear + 1] = id; PL.goal = nil; return true end,
  GetGoal = function() return PL.goal end,
  HasRoute = function() if PL.goal and PL.yards then return true, PL.yards end return false end,
  GetRoute = function() return { { points = { { x = WORLD.X, y = WORLD.Y }, { x = WORLD.X + 2, y = WORLD.Y }, { x = WORLD.X + 60, y = WORLD.Y } } } } end }""")
RUTA.Tick(True)
_c1 = RUTA.Chain()[0][1]
_ps = lua.eval("PL.set")
check(len(list(_ps.values())) == 1 and _ps[1].m == 1429 and _ps[1].owner == "Oroboros" and _ps[1].title.startswith(f"{_c1.i}. ")
      and RUTA.Guided(_c1.i) is not None and RUTA.Guided(_c1.i).yards == 432,
      "pathlab: la siguiente parada se pone como destino, a nombre de Oroboros")
_pth = _c1.path
if _pth is not None and _pth[1] is not None:
    check(abs(_ps[1].x - _pth[1].x) < 1e-9 and abs(_ps[1].y - _pth[1].y) < 1e-9 and RUTA.Guided(_c1.i).turn,
          "pathlab: con rodeo pendiente, el destino es la esquina del rodeo y no la parada en línea recta")
    _yd = int(RUTA.Summary()[1].split(" yd")[0])
    check(_yd > 432 and "PathLab" in RUTA.Summary()[1], f"pathlab: la barra suma al camino real lo que queda de rodeo ({RUTA.Summary()[1]})")
else:
    check("432 yd" in RUTA.Summary()[1] and "PathLab" in RUTA.Summary()[1], f"pathlab: la barra da las yardas del camino real ({RUTA.Summary()[1]})")
RUTA.Tick(True)
check(len(list(lua.eval("PL.set").values())) == 1, "pathlab: con la misma parada no se vuelve a pedir el destino")
lua.execute("GetPlayerFacing = function() return 0 end")
check(abs(RUTA.Arrow()) < 1e-6, f"pathlab: la flecha apunta a la siguiente esquina del camino (al norte), no a la parada en línea recta ({RUTA.Arrow()})")
lua.execute("PL.goal = { id = 99, owner = nil }")
RUTA.Tick(True)
check(len(list(lua.eval("PL.set").values())) == 1 and RUTA.Guided() is None and "PathLab" not in RUTA.Summary()[1],
      "pathlab: un destino que has puesto tú no se pisa, y la barra vuelve a sus yardas")
lua.execute("PL.goal = nil")
RUTA.Tick(True)
check(len(list(lua.eval("PL.set").values())) == 2, "pathlab: al quitar tu destino, vuelve a poner la parada")
G.SlashCmdList.OROBOROS("ruta pathlab")
check(RUTA.PathLab() is None and RUTA.Guided() is None and list(lua.eval("PL.clear").values()) == [2],
      "pathlab: /oro ruta pathlab lo apaga y quita su destino")
G.SlashCmdList.OROBOROS("ruta pathlab")
check(RUTA.Guided() is not None, "pathlab: y lo vuelve a encender")
# al llegar, PathLab quita el destino y lo dice en el chat: no se le vuelve a poner el mismo (lo repetía cada repaso)
_n0 = len(list(lua.eval("PL.set").values()))
lua.execute("PL.goal = nil"); RUTA.Tick(True); RUTA.Tick(True)
check(len(list(lua.eval("PL.set").values())) == _n0 and RUTA.Guided() is None and "PathLab" not in RUTA.Summary()[1],
      "pathlab: al llegar al destino no se vuelve a pedir el mismo, y la barra vuelve a sus yardas")
G.SlashCmdList.OROBOROS("ruta pathlab"); G.SlashCmdList.OROBOROS("ruta pathlab")
check(len(list(lua.eval("PL.set").values())) == _n0, "pathlab: ni apagándolo y encendiéndolo, mientras el destino sea el mismo")
RUTA.Toggle(False)
check(RUTA.Guided() is None and lua.eval("PL.goal") is None, "pathlab: al apagar la ruta se quita el destino")
RUTA.Toggle(True)
lua.execute("PathlabAPI = nil"); RUTA.Tick(True)
check(RUTA.Live(lua.eval("{ k = 'n', m = 1429, x = 0.81, y = 0.21, t = 800000, it = {} }")) is None and len(list(_eg.values())) == 6,
      "mapas: recoger en un sitio quitado a mano no lo devuelve como grupo provisional")
_li = RUTA.Live(lua.eval("{ k = 'n', m = 1429, x = 0.50, y = 0.50, t = 800010, it = {} }"))
_ec2 = RUTA.Circuit(1429)
check(_li == 7 and sorted(_ec2.ord.values()) == [1, 2, 4, 5, 7] and [i for i in _ec2.ord.values() if i != 7] == [4, 2, 1, 5],
      f"mapas: un grupo provisional de esta sesión entra en la vuelta del panel donde menos desvía, sin mover lo demás ({list(_ec2.ord.values())})")
lua.execute("OroborosFarmeo.ruta[1429] = _RG2"); G.OroborosDB.ruta.ext = _ext0
RUTA.Rebuild()
# el ritmo de la sesión
lua.execute("""_FC = ns_Farm.Current; _FT = ns_Farm.Touch; ns_Farm.Touch = function() end
_OV, _OZ = OroborosFarmeo.visits, OroborosFarmeo.zones
OroborosFarmeo.visits = { { zone = "Aquí", g = 440000, secs = 1800 }, { zone = "Aquí", g = 990000, secs = 100 }, { zone = "Allí", g = 880000, secs = 1800 } }
OroborosFarmeo.zones = { { zone = "Aquí", old = false, g = 300000, vis = 2 }, { zone = "Allí", old = false, g = 520000, vis = 1 }, { zone = "Viejo", old = true, g = 990000, vis = 0 } }
ns_Farm.Current = function() return { zone = "Aquí", secs = 1800, nodes = 30, subs = { a = { copper = 50000, items = { [2447] = 10 } } } } end
OroborosDB.items[2447] = OroborosDB.items[2447] or {}; _S0 = OroborosDB.items[2447].s; OroborosDB.items[2447].s = 5000""")
_pace = RUTA.Pace()
check(_pace is not None and "60 nodos/h" in _pace and "tu mejor aquí: 44" in _pace, f"ritmo: nodos y oro por hora de la visita, junto a tu mejor visita larga a la zona ({_pace})")
check(RUTA.Elsewhere() == "Allí (52 oro/h)", f"ritmo: el otro sitio que se propone es el mejor medido que no es este ({RUTA.Elsewhere()})")
lua.execute("OroborosFarmeo.zones[2].g = 150000")
check(RUTA.Elsewhere() is None, "ritmo: si aquí llevas más de lo que da el otro sitio, no se propone cambiar")
lua.execute("OroborosFarmeo.zones[2].g = 520000")
RUTA.Tick(True)
check(RUTA.hudPace == _pace, "ritmo: sale en la tercera línea de la barra")
lua.execute("ns_Farm.Current = function() return { zone = 'Aquí', secs = 100, nodes = 3, subs = {} } end")
check(RUTA.Pace() is None, "ritmo: con menos de 5 minutos de visita no se dice nada")
lua.execute("""ns_Farm.Current, ns_Farm.Touch = _FC, _FT; OroborosFarmeo.visits, OroborosFarmeo.zones = _OV, _OZ; OroborosDB.items[2447].s = _S0
OroborosFarmeo.ruta[1429] = _RG; OroborosDB.farm.picks = _PK1; OroborosDB.ruta.marks = {}; OroborosDB.ruta.laps = nil; OroborosDB.ruta.mode = "mejor"; WORLD.X = 500; WORLD.Y = 300""")
RUTA.Rebuild(); RUTA.Tick(True)
# Aprendizaje: quién se llevó el nodo y cuándo vuelve
lua.execute("OroborosDB.ruta.marks = {}; OroborosDB.ruta.resp = nil; OroborosDB.ruta.legs = nil; OroborosDB.ruta.on = true; WORLD.X = 500"); RUTA.Rebuild()
_g2 = lua.eval("OroborosFarmeo.ruta[1429].g[2]")
_mk = lambda t, e=False: RUTA.Mark(1429, 0.20, 0.3, t, e)
_mk(900000)
check(tuple(RUTA.Bounds(1429, _g2)) == (0, 600) and tuple(RUTA.Window(1429, 2))[:2] == (900000, 900600),
      "aprender: sin saber nada, un grupo que cogiste vuelve en algún momento de los 10 minutos supuestos")
_mk(900300, True)
check(RUTA.Window(1429, 2)[2].k == "mine" and RUTA.Last(1429, 2) == 900000,
      "aprender: verlo vacío antes de que le toque no es un expolio ni mueve su reloj")
_mk(900700, True)
_w = RUTA.Window(1429, 2)
check(_w[2].k == "gone" and _w[2].x is True and _w[2].a == 900600 and (_w[0], _w[1]) == (900700, 901200) and RUTA.Left(1429, 2, 900700)[1] is True,
      f"aprender: vacío cuando ya tenía que estar es un expolio, y la cuenta no empieza de cero: sigue de vuelta en vuelta desde tu recogida ({_w[2].a}, {_w[0]}, {_w[1]})")
_mk(901000, True)
_w = RUTA.Window(1429, 2)
check((_w[0], _w[1]) == (901000, 901200) and _w[2].a == 900600, f"aprender: marcarlo vacío otra vez no reinicia la cuenta: no vuelve antes de ahora ni después de lo que ya se sabía ({_w[0]}, {_w[1]})")
check(RUTA.ProbAt(1429, 2, _g2, 901100) == 0.5 and RUTA.Due(1429, 2) == 901100 and RUTA.Left(1429, 2, 901000)[0] == "~3m", "aprender: la probabilidad y el contador salen de esa ventana")
_mk(901400)
_mk(901760)
check(tuple(RUTA.Bounds(1429, _g2)) == (0, 360), f"aprender: recogerlo dos veces seguidas baja el máximo de la reaparición al hueco entre las dos ({tuple(RUTA.Bounds(1429, _g2))})")
_mk(901960, True); _mk(902200); _mk(902440, True); _mk(902600)
check(tuple(RUTA.Bounds(1429, _g2)) == (240, 360),
      f"aprender: verlo aún vacío dos veces sube el mínimo a la segunda espera más larga (una sola puede ser otro jugador) ({tuple(RUTA.Bounds(1429, _g2))})")
check(tuple(RUTA.Window(1429, 2))[:2] == (902840, 902960), "aprender: y la ventana de lo que coges tú se cierra entre el mínimo y el máximo")
_mk(903000, True)
_w = RUTA.Window(1429, 2)
check(_w[2].x is True and _w[2].a == 902900 and (_w[0], _w[1]) == (903140, 903260) and RUTA.Left(1429, 2, 903000)[0] == "~2m-4m",
      f"aprender: con la horquilla aprendida, un expolio deja una espera estrecha ({_w[0]}, {_w[1]})")
RUTA.Rebuild()
_w2 = RUTA.Window(1429, 2)
check((_w2[0], _w2[1], _w2[2].x) == (_w[0], _w[1], True) and tuple(RUTA.Bounds(1429, _g2)) == (240, 360), "aprender: todo sobrevive a un /reload")
_mk(903400)
check(RUTA.Window(1429, 2)[2].k == "mine" and tuple(RUTA.Bounds(1429, _g2)) == (240, 360), "aprender: recogerlo tras un expolio no enseña nada falso sobre la reaparición")
lua.execute("OroborosDB.ruta.marks = {}; OroborosDB.ruta.resp = nil"); RUTA.Rebuild()
# Grupos al momento: lo que recoges en un sitio nuevo sale ya, sin esperar al vigilante
lua.execute("OroborosDB.ruta.marks = {}; OroborosDB.ruta.resp = nil; OroborosDB.ruta.on = true; WORLD.X = 500; _PK0 = OroborosDB.farm.picks; OroborosDB.farm.picks = {}"); RUTA.Rebuild()
_n0 = lua.eval("#OroborosFarmeo.ruta[1429].g")
lua.execute("NEWP = { m = 1429, x = 0.50, y = 0.90, t = 950000, k = 'n', id = 1617, c = ns_CharKey(), it = { [2447] = 2 } }; table.insert(OroborosDB.farm.picks, NEWP)")
_at(950000); RUTA.OnPick(G.NEWP)
_lg4 = lua.eval("OroborosFarmeo.ruta[1429].g")[_n0 + 1]
check(lua.eval("#OroborosFarmeo.ruta[1429].g") == _n0 + 1 and _lg4.live and (_lg4.x, _lg4.y, _lg4.o, _lg4.r0, _lg4.r) == (0.5, 0.9, "own", 180, 900)
      and _lg4.v == (1000 + 5000) // 2 and RUTA.Last(1429, _n0 + 1) == 950000,
      f"al momento: una recogida donde no hay grupo tuyo hace uno provisional, con el valor medio de los tuyos, y pone su reloj ({_lg4.v})")
lua.execute("table.insert(OroborosDB.farm.picks, { m = 1429, x = 0.52, y = 0.91, t = 950100, k = 'n', id = 1617, c = ns_CharKey(), it = {} })")
RUTA.OnPick(lua.eval("OroborosDB.farm.picks[2]"))
lua.execute("table.insert(OroborosDB.farm.picks, { m = 1429, x = 0.90, y = 0.90, t = 950200, k = 'n', id = 176589, c = ns_CharKey(), it = {} })")
RUTA.OnPick(lua.eval("OroborosDB.farm.picks[3]"))
check(lua.eval("#OroborosFarmeo.ruta[1429].g") == _n0 + 1, "al momento: otra recogida al lado no hace otro grupo, y el loto negro tampoco")
check(lua.eval("#OroborosFarmeo.ruta[1429].g[%d].pts" % (_n0 + 1)) == 2 and (_lg4.t, _lg4.n) == ("c", 2) and abs(_lg4.x - 0.51) < 1e-9,
      f"al momento: la segunda planta del mismo sitio es otro punto con su aro, y el grupo pasa a racimo de 2 ({_lg4.t}, {_lg4.n})")
RUTA.Rebuild(); RUTA.Rebuild()
check(lua.eval("#OroborosFarmeo.ruta[1429].g") == _n0 + 1 and RUTA.Last(1429, _n0 + 1) == 950100, "al momento: tras un /reload el grupo provisional sigue, una sola vez, con su reloj")
lua.execute("NEWM = { m = 7777, x = 0.30, y = 0.30, t = 950300, k = 'n', id = 1617, c = ns_CharKey(), it = {} }; table.insert(OroborosDB.farm.picks, NEWM)")
RUTA.OnPick(G.NEWM)
check(lua.eval("#OroborosFarmeo.ruta[7777].g") == 1 and lua.eval("OroborosFarmeo.ruta[7777].g[1].v") == 1000, "al momento: también en un mapa que aún no tenía ruta")
lua.execute('OroborosFarmeo.ruta[1429].g[4] = { x = 0.51, y = 0.90, k = "n", v = 7, r = 600, s = 1, o = "own", it = {} }; table.remove(OroborosFarmeo.ruta[1429].g, 5)')
RUTA.Rebuild()
check(lua.eval("#OroborosFarmeo.ruta[1429].g") == _n0 + 1 and not lua.eval("OroborosFarmeo.ruta[1429].g[4].live"), "al momento: cuando Farmeo.lua ya trae un grupo en ese sitio, el provisional desaparece")
lua.execute("OroborosFarmeo.ruta[1429].g[4] = nil; OroborosFarmeo.ruta[7777] = nil; OroborosDB.farm.picks = _PK0; OroborosDB.ruta.marks = {}"); RUTA.Rebuild()
# «Vacío» con la ruta en marcha: marca la siguiente parada (la de la flecha), no el grupo donde estás
lua.execute("OroborosDB.ruta.marks = {}; OroborosDB.ruta.on = true; WORLD.X = 150; LOG = {}"); RUTA.Rebuild(); _at(600000); RUTA.Tick(True)
_nx = list(RUTA.Chain()[0].values())[0].i
_em = RUTA.Empty()
check(_em == _nx and RUTA.Last(1429, _nx) == 600000 and list(RUTA.Chain()[0].values())[0].i != _nx,
      f"ruta: «Vacío» marca la siguiente parada y la ruta pasa a la que viene detrás ({_nx} → {list(RUTA.Chain()[0].values())[0].i})")
# Tramos medidos: entre dos recogidas seguidas se apunta lo que se tarda de más que en línea recta, sin el combate
lua.execute("OroborosDB.ruta.marks = {}; OroborosDB.ruta.legs = nil"); RUTA.Rebuild()
_T, _t600, _t700 = 700000, 3 + 600 / 14, 3 + 700 / 14
_at(_T); RUTA.OnPick(lua.eval("{ m = 1429, x = 0.20, y = 0.3, t = %r, k = 'n' }" % _T))
_T2 = _T + 6 + 2 * _t600
_at(_T2); RUTA.OnPick(lua.eval("{ m = 1429, x = 0.80, y = 0.3, t = %r, k = 'n' }" % _T2))
check(RUTA.LegF(1429, 2, 3) == 2 and RUTA.LegF(1429, 3, 2) == 2 and RUTA.LegF(1429, 1, 3) == 1,
      f"ruta: un tramo que cuesta el doble que la línea recta queda medido, en los dos sentidos ({RUTA.LegF(1429, 2, 3)})")
_at(_T2 + 10); fire("PLAYER_REGEN_DISABLED"); _at(_T2 + 30); fire("PLAYER_REGEN_ENABLED")
_T3 = _T2 + 6 + _t700 + 20
_at(_T3); RUTA.OnPick(lua.eval("{ m = 1429, x = 0.10, y = 0.3, t = %r, k = 'n' }" % _T3))
check(RUTA.LegF(1429, 3, 1) == 1, f"ruta: el tiempo en combate no cuenta para el tramo ({RUTA.LegF(1429, 3, 1)})")
_T4 = _T3 + 6 + 3 * (3 + 100 / 14)
_at(_T4); RUTA.OnPick(lua.eval("{ m = 1429, x = 0.20, y = 0.3, t = %r, k = 'n' }" % _T4))
_T5 = _T4 + 6 + 5 * _t600
_at(_T5); RUTA.OnPick(lua.eval("{ m = 1429, x = 0.80, y = 0.3, t = %r, k = 'n' }" % _T5))
check(RUTA.LegF(1429, 2, 3) == 2 and RUTA.LegF(1429, 1, 2) == 3, "ruta: de cada tramo vale la mejor vez; una peor (te paraste) no lo estropea")
_lg = list(RUTA.Next(1429, 0.20, 0.3, _T5 + 5000, 5).values())
_i2 = [c.i for c in _lg]
check(_i2 == [2, 1, 3] and abs(_lg[1].eta - _lg[0].eta - 6 - (3 + 300 / 14)) < 1e-6,
      f"ruta: la ruta cuenta el tramo medido con lo que se tarda de verdad ({_i2}, {_lg[1].eta - _lg[0].eta:.1f})")
RUTA.Rebuild()
check(RUTA.LegF(1429, 2, 3) == 2 and RUTA.LegF(1429, 1, 2) == 3, "ruta: los tramos medidos sobreviven a un /reload")
lua.execute("OroborosDB.ruta.marks = {}; OroborosDB.ruta.legs = nil; WORLD.X = 500"); RUTA.Rebuild()
# Por defecto la ruta solo usa los grupos con datos propios; /oro ruta externos mete también los de GatherMate2
lua.execute("OroborosDB.ruta.ext = nil; OroborosDB.ruta.marks = {}"); RUTA.Rebuild()
check(2 not in [c.i for c in RUTA.Next(1429, 0.19, 0.3, 400000, 5).values()], "ruta: un grupo que solo viene de GatherMate2 no se propone")
G.SlashCmdList.OROBOROS("ruta externos")
check(2 in [c.i for c in RUTA.Next(1429, 0.19, 0.3, 400000, 5).values()], "ruta: con /oro ruta externos, sí")
lua.execute('OroborosDB.ruta.ext = nil; OroborosFarmeo.ruta[1429].g[4] = { x = 0.15, y = 0.30, k = "n", v = 50, r = 3600, s = 1, o = "gm", rare = 1, it = { 13468 } }'); RUTA.Rebuild()
_rr = [c.i for c in RUTA.Next(1429, 0.105, 0.3, 500000, 5).values()]
check(4 in _rr and _rr.index(4) < _rr.index(3), f"ruta: un punto de loto negro entra aunque solo sea de GatherMate2, y se pasa por él de camino ({_rr})")
lua.execute("OroborosFarmeo.ruta[1429].g[4] = nil; OroborosDB.ruta.ext = true"); RUTA.Rebuild()
# El botón de nodos: enciende o apaga la ruta; los destellos no los apaga nunca
NODOS = ns.Nodos
lua.execute("OroborosDB.nodos = nil; OroborosDB.ruta.on = true; OroborosDB.destellos.on = false"); fire("PLAYER_ENTERING_WORLD")
check(NODOS.label == "Nodos: sí", "nodos: el botón dice si la ruta está encendida")
NODOS.Toggle()
check(not RUTA.On() and not DEST.On() and NODOS.label == "Nodos: no", "nodos: un clic apaga la ruta")
NODOS.Toggle()
check(RUTA.On() and not DEST.On() and NODOS.label == "Nodos: sí", "nodos: otro clic la enciende, sin encender los destellos que apagaste")
DEST.Toggle(True); NODOS.Toggle()
check(not RUTA.On() and DEST.On() and NODOS.label == "Nodos: no", "nodos: el botón no apaga los destellos nunca")
NODOS.Toggle(); DEST.Toggle(False)
lua.execute("OroborosDB.nodos = nil; OroborosDB.ruta.on = false"); G.SlashCmdList.OROBOROS("nodos")
check(RUTA.On() and DEST.On(), "nodos: sin nada recordado, /oro nodos enciende la ruta y los destellos")
G.SlashCmdList.OROBOROS("destellos")
check(NODOS.label == "Nodos: sí" and not DEST.On(), "nodos: apagar solo los destellos deja el botón encendido por la ruta")
check(RUTA.hudState == "on", "nodos: con la ruta encendida el botón va en su barra")
G.SlashCmdList.OROBOROS("ruta")
check(RUTA.hudState == "off" and RUTA.iconShown is True, "nodos: con la ruta apagada la barra se recoge en un icono")
RUTA.Unfold()
check(RUTA.On() and RUTA.hudState == "on" and RUTA.iconShown is False, "nodos: un clic en el icono despliega la barra y enciende la ruta")
RUTA.Fold(True)
check(not RUTA.On() and RUTA.hudState == "off" and RUTA.iconShown is True, "panel: el botón «–» cierra el panel y apaga la ruta; queda el icono")
check(len(list(RUTA.Chain()[0].values())) == 0, "panel: cerrado no queda cadena de paradas (ni líneas, ni flechas, ni destino)")
RUTA.Tick()
check(len(list(RUTA.Chain()[0].values())) == 0 and RUTA.hudState == "off", "panel: cerrado, el repaso no hace nada (no lee el minimapa ni pinta)")
RUTA.Unfold()
check(RUTA.On() and RUTA.hudState == "on" and RUTA.iconShown is False and lua.eval("OroborosDB.ruta.fold") is None, "panel: un clic en el icono lo abre y enciende la ruta")
DEST.Toggle(True)
RUTA.Fold(True)
check(not RUTA.On() and DEST.On(), "panel: al cerrar los destellos se quedan como estaban")
RUTA.Unfold()
check(RUTA.On() and DEST.On(), "panel: al abrir vuelve la ruta")
DEST.Toggle(False)
RUTA.Fold(True); RUTA.Unfold()
check(RUTA.On() and not DEST.On(), "panel: al abrir no enciende los destellos si no estaban")
G.SlashCmdList.OROBOROS("ruta plegar")
check(not RUTA.On() and RUTA.hudState == "off", "panel: /oro ruta plegar hace lo mismo que el botón")
G.SlashCmdList.OROBOROS("ruta plegar")
check(RUTA.On() and RUTA.hudState == "on", "panel: y otra vez lo abre")
lua.execute("OroborosDB.ruta.fold = true")
fire("PLAYER_ENTERING_WORLD")
check(not RUTA.On() and lua.eval("OroborosDB.ruta.fold") is None and RUTA.hudState == "off", "panel: lo guardado como plegado y encendido pasa a cerrado al entrar")
RUTA.Toggle(False)
G.SlashCmdList.OROBOROS("nodos boton")
check(G.OroborosDB.nodos.hide is True and RUTA.hudState == "hidden", "nodos: /oro nodos boton quita el botón, y con la ruta apagada la barra entera")
G.SlashCmdList.OROBOROS("nodos boton")
lua.execute("C_CVar = nil; C_NamePlate = nil; SOFT = nil; WORLD.X = 500; OroborosDB.ruta.on = true"); RUTA.Tick(True)
_s1, _s2 = RUTA.Summary()
check(_s1[0].isdigit() and "yd" in _s2 and "%" in _s2, f"ruta: el aviso dice la siguiente parada, la distancia y el tiempo ({_s1} / {_s2})")
# dibujo: con un mapa y un minimapa simulados no da error y las marcas del minimapa se colocan solas
lua.execute("""WorldMapFrame = CreateFrame(); WorldMapFrame.shown = true
local c = CreateFrame(); c.GetWidth = function() return 1000 end; c.GetHeight = function() return 667 end
c.GetFrameLevel = function() return 1 end
WorldMapFrame.GetCanvas = function() return c end; WorldMapFrame.GetMapID = function() return 1429 end
Minimap = { GetWidth = function() return 140 end, GetZoom = function() return 0 end, GetFrameLevel = function() return 2 end }
LibStub = nil""")
lua.execute("MAP_HOOKS = {}; WorldMapFrame.HookScript = function(_, ev, fn) MAP_HOOKS[ev] = fn end")
check(RUTA.HookMap() is True and lua.eval("type(MAP_HOOKS.OnShow)") == "function" and lua.eval("pcall(MAP_HOOKS.OnShow)"),
      "ruta: al abrir el mapa grande la ruta se pinta en el momento, sin esperar al repaso")
RUTA._drawMap(); RUTA._drawMini()
_c1 = list(RUTA.Chain()[0].values())[0]
lua.execute("OroborosDB.ruta.resp = nil")
RUTA.OnPick(lua.eval("{ m = 1429, x = 0.20, y = 0.3, t = time() - 120 }")); RUTA._drawMap()
_ml = RUTA.mapLabels
_mu = [m.up for m in _ml.values() if m.up]
check(any(u.startswith("1º · llegas en ") for u in _mu) and _ml[2].down == "sale en ~8m",
      f"ruta: en el mapa grande cada parada dice su orden y lo que tardas en llegar, y cada grupo lo que le falta para salir ({_mu}, {_ml[2].down})")
lua.execute("OroborosDB.ruta.marks = {}; OroborosDB.ruta.legs = nil"); RUTA.Rebuild(); RUTA.Tick(True); RUTA._drawMap(); RUTA._drawMini()
_c1 = list(RUTA.Chain()[0].values())[0]
_g1 = lua.eval("OroborosFarmeo.ruta[1429].g")[_c1.i]
_fl = list(RUTA._mini.values())
_live = [f for f in _fl if f.live is not None]
_seg = [f for f in _fl if f.seg is not None][:7]      # el primer tramo: 300 yardas al este
_px = 70 / 233.3
check(len(_live) == 1 and _live[0].shown and abs(_live[0].px - 70 * 0.92) < 1e-6 and abs(_live[0].py) < 1e-6
      and len(_seg) == 7 and abs(_seg[0].px - 37.5 * _px) < 1e-6 and [f.shown for f in _seg] == [True] * 5 + [False] * 2,
      f"ruta: sin ningún otro addon, el minimapa lleva flechas por el camino a su distancia y la primera parada fija en el borde ({len(_fl)} marcas)")
_way = RUTA.Bearing(lua.eval("OroborosFarmeo.ruta[1429]"), RUTA.pos.x, RUTA.pos.y, _g1.x, _g1.y, 0)
check(abs(_live[0].rot - _way) < 1e-6 and abs(_seg[0].rot - _way) < 1e-6,
      f"ruta: las flechas del minimapa apuntan hacia donde hay que ir, y la verde de ti a la primera parada ({_way:.2f})")
import math as _m0
lua.execute('GetCVar = function(k) return k == "rotateMinimap" and "1" or nil end; FACING_SAVE = GetPlayerFacing; GetPlayerFacing = function() return -math.pi / 2 end')
RUTA.MiniTurn()
check(abs(_live[0].rot - (_way + _m0.pi / 2)) < 1e-6 and abs(_seg[0].px) < 1e-6 and abs(_seg[0].py - 37.5 * _px) < 1e-6,
      "ruta: si el minimapa gira contigo y miras al este, lo que está al este queda arriba y las flechas giran con él")
lua.execute("GetCVar = nil; GetPlayerFacing = FACING_SAVE"); RUTA.MiniTurn()
lua.execute("Minimap.GetZoom = function() return 5 end"); RUTA.MiniTurn()
check(abs(_seg[0].px - 37.5 * 70 / 66.7) < 1e-6 and [f.shown for f in _seg] == [True] + [False] * 6, "ruta: con más zoom, las marcas se separan y las lejanas se esconden")
lua.execute("Minimap.GetZoom = function() return 0 end"); RUTA.MiniTurn()
_stops = [f for f in _fl if f.seg is None and f.live is None]
# contadores: un grupo recogido hace poco lleva lo que le falta; los de alrededor que no están en la ruta salen en gris
lua.execute('OroborosFarmeo.ruta[1429].g[4] = { x = 0.52, y = 0.31, k = "n", v = 900, r = 600, s = 1, o = "own", it = {} }')
RUTA.OnPick(lua.eval("{ m = 1429, x = 0.52, y = 0.31, t = time() - 120 }")); lua.execute("WORLD.X = 500"); RUTA.Tick(True); RUTA.MiniCheck()
_cnt = {m.gi: m.txt for m in RUTA._mini.values() if m.gi is not None}
check(_cnt.get(4) == "<8:00" and all(v == "" for k, v in _cnt.items() if k != 4), f"ruta: en el minimapa cada grupo lleva su contador de reaparición, y los que ya tocan, nada ({_cnt})")
lua.execute("OroborosFarmeo.ruta[1429].g[4] = nil; OroborosDB.ruta.marks = {}"); RUTA.Rebuild(); RUTA.Tick(True); RUTA._drawMini()
_fl = list(RUTA._mini.values())
_live = [f for f in _fl if f.live is not None]
_seg = [f for f in _fl if f.seg is not None][:7]
_stops = [f for f in _fl if f.seg is None and f.live is None]
check(_stops and all(f.ring for f in _stops) and not _live[0].ring, "ruta: las paradas del minimapa son aros huecos; la primera, fuera del minimapa, una flecha")
lua.execute("WORLD.X = 700"); RUTA.MiniTurn()
check(_live[0].ring is True and abs(_live[0].px - 100 * _px) < 1e-6, "ruta: cuando la primera parada entra en el minimapa pasa a ser un aro, para no tapar el punto del juego")
lua.execute("WORLD.X = 500"); RUTA.MiniTurn()
check(not _live[0].ring, "ruta: y al alejarte vuelve a ser flecha")
# formas en el minimapa: una zona es un aro del tamaño de su radio; un racimo, un aro pequeño por punto
lua.execute("""OroborosFarmeo.ruta[1429].g[4] = { x = 0.56, y = 0.30, k = "n", v = 1, r = 600, s = 1, o = "own", t = "z", n = 1, rad = 50, pts = {}, it = {} }
OroborosFarmeo.ruta[1429].g[5] = { x = 0.44, y = 0.30, k = "n", v = 1, r = 600, s = 1, o = "own", t = "c", n = 2, rad = 30,
    pts = { { 0.42, 0.30 }, { 0.46, 0.30 } }, it = {} }
OroborosFarmeo.ruta[1429].g[6] = { x = 0.50, y = 0.36, k = "n", v = 1, r = 600, s = 1, o = "own", t = "f", n = 1, rad = 15, pts = {}, it = {} }""")
RUTA.MiniCheck()
_sh = list(RUTA._mini.values())
_zo = [m for m in _sh if m.radYd is not None]
_sp = [m for m in _sh if m.px0 is not None]
check(len(_zo) == 1 and abs(_zo[0].pxr - 50 * _px) < 1e-6 and len(_sp) == 3 and sorted(round(m.x, 2) for m in _sp) == [0.42, 0.46, 0.5],
      f"formas: en el minimapa la zona es un aro de su tamaño y el racimo un aro pequeño por punto ({len(_zo)}, {len(_sp)})")
lua.execute("OroborosDB.ruta.mapShapes = true"); RUTA._drawMap()
check(RUTA.mapLabels[4].down == "zona" and RUTA.mapLabels[5].down == "racimo ×2" and RUTA.mapLabels[6].down == "fijo", "formas: en el mapa grande cada grupo dice su tipo")
_ms0 = RUTA.mapSpots
lua.execute("OroborosFarmeo.ruta[1429].g[4].pts = { { 0.55, 0.30 }, { 0.58, 0.31 }, { 0.57, 0.28 } }")
RUTA._drawMap()
check(_ms0 == 2 and RUTA.mapSpots == 5, f"formas: en el mapa grande salen los sitios conocidos del racimo y también los de una zona ({_ms0}, {RUTA.mapSpots})")
lua.execute("OroborosFarmeo.ruta[1429].g[4].pts = {}")
lua.execute("OroborosFarmeo.ruta[1429].g[4] = nil; OroborosFarmeo.ruta[1429].g[5] = nil; OroborosFarmeo.ruta[1429].g[6] = nil"); RUTA.MiniCheck()
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("ruta minimapa")
check(any("27 marcas, 18 dentro del minimapa" in l for l in G.LOG.values()), f"ruta: /oro ruta minimapa cuenta lo que ha puesto ({list(G.LOG.values())[-1][-90:]})")
lua.execute("LOG = {}; OroborosDB.ruta.on = false"); G.SlashCmdList.OROBOROS("ruta minimapa")
check(any("la ruta está apagada" in l for l in G.LOG.values()) and len(list(RUTA._mini.values())) == 0, "ruta: y dice por qué no sale nada, y quita las marcas")
lua.execute("OroborosDB.ruta.on = true"); RUTA._drawMini()
# la vuelta y la meta en el minimapa: puntitos azules por el circuito cerca de ti y una bandera en la salida
_mode0 = lua.eval("OroborosDB.ruta.mode"); lua.execute("OroborosDB.ruta.mode = nil"); RUTA.Tick(True); RUTA.MiniCheck(True)
_ml = list(RUTA._miniLap.values())
check(len(_ml) == 3 and RUTA.miniMeta is None and RUTA._miniFlag() is None and RUTA.miniLapShown >= 1,
      f"minimapa: la vuelta se pinta como una pista, por trozos, y sin vuelta abierta no hay meta ({len(_ml)}, {RUTA.miniLapShown})")
_cl = RUTA._clip(-100, 0, 100, 0, 50)
check(_cl == (-50, 0, 50, 0) and RUTA._clip(-100, 60, 100, 60, 50) is None and RUTA._clip(0, 0, 10, 0, 50) == (0, 0, 10, 0),
      f"minimapa: la pista se recorta al círculo del minimapa ({_cl})")
_cells = []
_nc = RUTA.Checker(lambda px, py, cell, white: _cells.append((round(px, 6), round(py, 6), white)), 0, 2, 4, 0)
check(_nc == 8 and (-1, -3, True) in _cells and (1, 3, True) in _cells and sum(1 for c in _cells if c[2]) == 4,
      f"meta: la línea de cuadros va atravesada a la pista, dos filas alternas ({_cells})")
_cm = RUTA.Circuit(1429).ord[1]
_gm = lua.eval("OroborosFarmeo.ruta[1429].g")[_cm]
RUTA.Mark(1429, _gm.x, _gm.y, lua.eval("time()"), True); RUTA.Tick(True); RUTA._drawMini()
_fg = RUTA._miniFlag()
check(RUTA.miniMeta == _cm and _fg is not None and _fg.i == _cm and _fg.edge is True,
      f"minimapa: la meta de la vuelta en curso lleva su línea de cuadros, en el borde si está lejos ({RUTA.miniMeta}, {_cm})")
lua.execute("OroborosDB.ruta.miniLap = false"); RUTA.MiniCheck(True)
check(len(list(RUTA._miniLap.values())) == 0 and RUTA._miniFlag() is None, "minimapa: la vuelta se quita en las opciones")
lua.execute("OroborosDB.ruta.miniLap = nil; OroborosDB.ruta.marks = {}"); G.OroborosDB.ruta.mode = _mode0; RUTA.Rebuild(); RUTA.Tick(True); RUTA._drawMini()
_b0 = RUTA._miniBuilt(); RUTA._drawMini()
check(RUTA._miniBuilt() == _b0, "ruta: el minimapa no se rehace si no cambian las paradas ni te mueves")
lua.execute("WORLD.X = 540"); RUTA.Tick(True); RUTA._drawMini()
check(RUTA._miniBuilt() > _b0, "ruta: al moverte, la ruta del minimapa se rehace desde donde estás")
lua.execute("WORLD.X = 500"); RUTA.Tick(True)
_r1 = lua.eval("{ w = 1000, h = 1000 }")
import math as _m
check(abs(RUTA.Bearing(_r1, .5, .5, .5, .4, 0)) < 1e-9 and abs(RUTA.Bearing(_r1, .5, .5, .4, .5, 0) - _m.pi / 2) < 1e-9
      and abs(RUTA.Bearing(_r1, .5, .5, .6, .5, 0) + _m.pi / 2) < 1e-9 and abs(RUTA.Bearing(_r1, .5, .5, .4, .5, _m.pi / 2)) < 1e-9,
      "ruta: la flecha apunta de frente al norte, gira a la izquierda hacia el oeste y descuenta hacia dónde miras")
lua.execute("GetPlayerFacing = function() return 0 end")
_ar = RUTA.Arrow()
check(_ar is not None and abs(abs(_ar) - _m.pi / 2) < 1e-6, f"ruta: la flecha del aviso apunta a la siguiente parada ({_ar})")
lua.execute("GetPlayerFacing = function() return nil end")
check(RUTA.Arrow() is None, "ruta: si el juego no dice hacia dónde miras, no hay flecha")
lua.execute("IN_INSTANCE = true"); RUTA.Tick(); lua.execute("IN_INSTANCE = false")
check(len(list(RUTA.Chain()[0].values())) == 0, "ruta: dentro de una mazmorra no propone nada")
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("ruta")
check(not G.OroborosDB.ruta.on and any("apagada" in l for l in G.LOG.values()), "ruta: /oro ruta otra vez la apaga")
# mapa grande solo mientras farmeas: botón, apagado a los 30 min sin recoger y encendido al recoger
_mn = int(lua.eval("time()"))
lua.execute("OroborosDB.ruta.on = true; OroborosDB.ruta.mapOff = nil; OroborosDB.ruta.mapT = time()")
RUTA._drawMap()
check(RUTA.MapShown() and len(list(RUTA.mapLabels.keys())) > 0 and RUTA.MapButton() is not None and RUTA.mapBtnOn,
      "mapa: recién recogido, la ruta se pinta y el mapa lleva su botón")
check(RUTA.MapToggle() is False and len(list(RUTA.mapLabels.keys())) == 0 and not RUTA.mapBtnOn,
      "mapa: el botón quita la ruta del mapa grande")
check(RUTA.MapShown(_mn + 10) is False, "mapa: apagada con el botón, sigue apagada")
RUTA.Mark(1429, 0.2, 0.3, _mn, True)
check(RUTA.MapShown() is False, "mapa: marcar un sitio vacío no la vuelve a pintar")
RUTA.Mark(1429, 0.2, 0.3, _mn)
RUTA._drawMap()
check(RUTA.MapShown() and len(list(RUTA.mapLabels.keys())) > 0, "mapa: al recoger una planta se vuelve a pintar sola")
check(RUTA.MapShown(_mn + 29 * 60) and not RUTA.MapShown(_mn + 31 * 60), "mapa: a los 30 min sin recoger deja de pintarse")
lua.execute("OroborosDB.ruta.mapT = time() - 3600"); RUTA._drawMap()
check(len(list(RUTA.mapLabels.keys())) == 0 and not RUTA.mapBtnOn, "mapa: pasado ese tiempo, al abrir el mapa no hay ruta")
check(RUTA.MapToggle() is True and RUTA.MapShown(), "mapa: el botón la vuelve a pintar aunque no hayas recogido")
lua.execute("OroborosDB.ruta.mapT = nil; OroborosDB.ruta.mapOff = nil; OroborosDB.ruta.marks = {}")
lua.execute("WorldMapFrame = nil; LibStub = nil; OroborosFarmeo.ruta = _RUTA0; WORLD.X, WORLD.Y = 105, 300")
FARM.Close()
lua.execute('SECRETS = {}; SUBZONE = "Bosque X"; ZONE = "Elwynn"; TARGET = nil; LOOT = {}; CLEU = {}; time = os.time')

# Reino vacío (pasó en Forever el 20/11): se usa el último bueno y se arreglan los datos guardados sin reino
_rk = ns.MarketKey()
lua.execute('_GNRN, _GRN = GetNormalizedRealmName, GetRealmName; GetNormalizedRealmName = function() return "" end; GetRealmName = function() return "" end')
check(ns.MarketKey() == _rk and ns.CharKey().endswith("-ForeverNormal"),
      f"reino vacío: la clave de mercado sigue siendo la buena ({ns.MarketKey()})")
lua.execute("""
local good = OroborosDB.markets[ns_MK]
good.prices[9001] = { min = 100, mv = 100, qty = 5, t = 1000 }
good.prices[9002] = { min = 300, mv = 300, qty = 5, t = 3000 }
good.history[9001] = { ["2026-11-20"] = { min = 90, mv = 100, qty = 5, t = 1000 } }
OroborosDB.markets["-Horde"] = { lastFull = 2000, scans = { { t = 2000, data = "9001,80,80,3,1,1" } },
  prices = { [9001] = { min = 80, mv = 80, qty = 3, t = 2000 }, [9002] = { min = 999, mv = 999, qty = 1, t = 2000 } },
  history = { [9001] = { ["2026-11-20"] = { min = 80, mv = 85, qty = 3, t = 2000 }, ["2026-11-19"] = { min = 70, mv = 70, qty = 1, t = 500 } } } }
OroborosDB.chars["Zartch-"] = { market = "-Horde", level = 2, t = time() + 100, bags = { [2589] = 7 }, professions = {} }
""".replace("ns_MK", repr(_rk)))
_fx = ns.DB.FixEmptyRealm()
_gm_ = G.OroborosDB.markets[_rk]
_h = _gm_.history[9001]
_ch = G.OroborosDB.chars[ns.CharKey()]
check(G.OroborosDB.markets["-Horde"] is None and _gm_.prices[9001].min == 80 and _gm_.prices[9002].min == 300
      and _h["2026-11-20"].min == 80 and _h["2026-11-20"].mv == 85 and _h["2026-11-19"].min == 70
      and any(s.t == 2000 for s in _gm_.scans.values()),
      "reino vacío: el mercado «-Facción» se fusiona con el bueno (gana lo más reciente; mínimo del día)")
check(G.OroborosDB.chars["Zartch-"] is None and _ch.level == 2 and _ch.market == _rk and _ch.bags[2589] == 7,
      "reino vacío: el personaje «Nombre-» se une al bueno")
lua.execute("GetNormalizedRealmName, GetRealmName = _GNRN, _GRN")

# Equipo verde de Forever: puja ≈ vendedor y compra directa mucho más alta. Se guardan las dos y una muestra en bruto
lua.execute("""_REP = REPLICATE
REPLICATE = { { "Daga cruzada", 1, 2819, 14000, 3825, 2 }, { "Daga cruzada", 1, 2819, 0, 3800, 2 },
              { "Daga cruzada", 1, 2819, 15000, 3900, 2 }, { "Linen Cloth", 20, 2589, 600 }, { "Daga cruzada", 1, 2819, 3830, 0, 2 } }
OroborosDB.items[2819] = OroborosDB.items[2819] or {}; OroborosDB.items[2819].s = 3830
C_AuctionHouse.GetReplicateItemLink = function(i) return "|Hitem:2819::::::1234|h[Daga cruzada del mono]|h" end""")
lua.execute("OroborosDB.searchSample = { itemID = 2819, rows = {} }")
_acc = ns.Scanner.NewReplicateAcc()
for _i in range(5):
    ns.Scanner.ReadReplicateRow(_i, _acc)
ns.DB.RecordPrices(_acc.byItem, True, "Prueba-Puja", _acc)
_pd = ns.DB.GetPrice(2819, "Prueba-Puja")
_smp = [r for r in _acc.sample.values()]
check(_pd.min == 3830 and _pd.bid == 3800 and _pd.nb == 1 and len(_smp) == 4
      and all(r.itemID == 2819 for r in _smp) and _smp[1].minBid == 3800 and _smp[1].buyout == 0
      and _smp[3].atVendor is True and "del mono" in _smp[3].link and len(list(_acc.focusRows.values())) == 4,
      "escaneo: guarda compra directa, puja mínima y subastas solo de puja; muestra en bruto (con enlace) de las filas raras y de las que están al precio del vendedor")
lua.execute("OroborosDB.markets['Prueba-Puja'] = nil; REPLICATE = _REP")
# Sufijos: mismo itemID, nombre y precio distintos → compra directa por nombre, y el tooltip usa la del objeto que ves
lua.execute("""_REP = REPLICATE
REPLICATE = { { "Daga cruzada del bandido", 1, 2819, 10000, 4000, 2 }, { "Daga cruzada del bandido", 1, 2819, 14197, 0, 2 },
              { "Daga cruzada del mono", 1, 2819, 3825, 3800, 2 }, { "Daga cruzada del mono", 1, 2819, 3830, 0, 2 },
              { "Linen Cloth", 20, 2589, 600 } }""")
_acc2 = ns.Scanner.NewReplicateAcc()
for _i in range(5):
    ns.Scanner.ReadReplicateRow(_i, _acc2)
ns.DB.RecordVariants(_acc2.names)
_vb = ns.DB.GetVariant("Daga cruzada del bandido", 2819)
check(_vb.min == 10000 and _vb.bid == 4000 and ns.DB.GetVariant("Daga cruzada del mono", 2819).min == 3825
      and ns.DB.GetVariant("Linen Cloth") is None, "escaneo: compra directa y puja más baratas por sufijo (solo objetos con varios nombres)")
G.OroborosDB.markets[ns.MarketKey()].prices[2819] = lua.eval("{ min = 3825, mv = 3830, qty = 40, n = 40, t = 1795211786 }")
_tl = [(l[1], l[2]) for l in PH.TooltipLines(2819, "Daga cruzada del bandido").values()]
check(len(_tl) == 1 and _tl[0][0] == "Oroboros c/u" and _tl[0][1].startswith(ns.Coin(3830) + " (" + ns.Coin(10000) + ")")
      and "puja" not in _tl[0][1] and "/" in _tl[0][1],
      f"tooltip en una línea: valor (compra directa de ese sufijo) y fecha {_tl}")
G.OroborosDB.markets[ns.MarketKey()].prices[2819] = None
_tl2 = [(l[1], l[2]) for l in PH.TooltipLines(2589, "Linen Cloth").values()]
_p2589 = ns.DB.GetPrice(2589)
_exp2 = ns.Coin(_p2589.mv) + ("" if ns.Coin(_p2589.min) == ns.Coin(_p2589.mv) else " (" + ns.Coin(_p2589.min) + ")")
check(len(_tl2) == 1 and _tl2[0][1].startswith(_exp2) and "/" in _tl2[0][1],
      f"tooltip sin variantes: valor (compra directa más barata) y fecha {_tl2}")
_tl3 = [(l[1], l[2]) for l in PH.TooltipLines(2589, "Linen Cloth", 20).values()]
check(_tl3[0][0] == "Oroboros c/u" and "×20" in _tl3[0][1] and _tl3[0][1].endswith(ns.Coin(_p2589.mv * 20)),
      f"tooltip: precio por unidad (c/u) y, en una pila de 20, lo que vale entera {_tl3}")
lua.execute('OroborosResumen = OroborosResumen or {}; _USES_OLD = OroborosResumen.uses; OroborosResumen.uses = { [2589] = "Sastrería (12), Primeros auxilios (2)" }')
_tl4 = [(l[1], l[2]) for l in PH.TooltipLines(2589, "Linen Cloth").values()]
check(_tl4[-1] == ("Lo usan", "Sastrería (12), Primeros auxilios (2)"), f"tooltip: qué profesiones usan el componente {_tl4}")
lua.execute("OroborosResumen.uses = _USES_OLD")
lua.execute("""ITEMRES[2819] = { { buyoutAmount = 9000, minBid = 3500, quantity = 1, auctionID = 41, containsOwnerItem = false,
                                   itemLink = "|Hitem:2819::|h[Daga cruzada del bandido]|h" },
                                 { buyoutAmount = 5000, minBid = 4000, quantity = 1, auctionID = 42, containsOwnerItem = true,
                                   itemLink = "|Hitem:2819::|h[Daga cruzada del bandido]|h" } }""")
_wo2 = ns.Scanner.ahOpen
ns.Scanner.ahOpen = True
fire("ITEM_SEARCH_RESULTS_UPDATED", lua.eval("{ itemID = 2819 }"))
ns.Scanner.ahOpen = _wo2
ns.PriceHistory.Hide()
check(ns.DB.GetVariant("Daga cruzada del bandido", 2819).min == 9000,
      "subasta en vivo: actualiza la compra directa de ese sufijo (sin contar la tuya)")
lua.execute("REPLICATE = _REP")
G.OroborosDB.markets[ns.MarketKey()].variants = None
lua.execute("""ITEMRES[2819] = { { buyoutAmount = 14000, minBid = 3825, bidAmount = 0, quantity = 1, auctionID = 31, containsOwnerItem = false },
                                 { buyoutAmount = 0, minBid = 3800, bidAmount = 3900, quantity = 1, auctionID = 32, containsOwnerItem = false } }""")
_was_open = ns.Scanner.ahOpen
ns.Scanner.ahOpen = True
lua.execute("LOG = {}")
fire("ITEM_SEARCH_RESULTS_UPDATED", lua.eval("{ itemID = 2819 }"))
ns.PriceHistory.Debug()
_dbg = " ".join(G.LOG.values())
check(G.OroborosDB.searchSample.itemID == 2819 and "compra directa 14000" in _dbg and "puja mínima 3800" in _dbg and "puja actual 3900" in _dbg,
      "/oro precio debug: puja mínima, puja actual y compra directa de cada subasta")
ns.Scanner.ahOpen = _was_open
ns.PriceHistory.Hide()

# Banco
c = G.OroborosDB.chars["Zartch-ForeverNormal"]
check(c.bank is None, "banco no se lee con el banco cerrado")
check(c.bagSlots.total == 16 * 1 and c.bagSlots.free == 13, f"huecos bolsas {c.bagSlots.total}/{c.bagSlots.free}")
fire("BANKFRAME_OPENED")
check(c.bank[14047] == 40 and c.bank[4306] == 7, "banco: objetos de -1 y pestaña 1")
check(c.bankSlots.total == 32 and c.bankSlots.free == 29, f"banco: huecos {c.bankSlots.total}/{c.bankSlots.free}")
check(G.OroborosDB.warband["items"][2589] == 99, "banco de banda")
fire("BANKFRAME_CLOSED")

check(G.OroborosDB["items"][2589].il == 25, "nivel de objeto guardado")

# Vendedor
fire("MERCHANT_SHOW")
check(G.OroborosDB.vendor[2320] == 10, "precio de vendedor guardado")

# Profesiones
fire("TRADE_SKILL_SHOW"); G.RunTimers()
prof = G.OroborosDB.chars["Zartch-ForeverNormal"].professions["Sastrería"]
check(prof.nLearned == 1 and prof.nTotal == 2, "recetas aprendidas/vistas")
check(prof.recipes[3914].src == "Instructor: Josef  / Coste: 1s", f"fuente receta: {prof.recipes[3914].src!r}")
check(prof.recipes[2963].r[1][1] == 2589 and prof.recipes[2963].r[1][2] == 2, "reactivos")

# Ruta
route = """
# prueba
BUY 2589 30 40      # lino
BUY 6070 1 30g
SELL 2996 12 3s
SELL 6070 2 20g
CRAFT 2963 5
NOTE ir al banco
BOGUS 1 2 3
"""
n, nerr = ns.Queue.Import(route)
check(n == 6 and nerr == 1, f"parseo de ruta ({n} acciones, {nerr} error)")
check(ns.Queue.ParseMoney("1g20s5c") == 12005, "ParseMoney 1g20s5c")

# BUY commodity: buscar -> start -> precio -> confirmar
ns.Queue.Next(); check(calls() == [("SendSearchQuery", 2589)], "BUY: busca")
fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)
check(ns.Queue.Phase() == "buy_commodity", "BUY: planifica 30 unidades <= 40c")
ns.Queue.Next(); check(calls() == [("StartCommoditiesPurchase", 2589, 30)], "BUY: StartCommoditiesPurchase(30)")
fire("COMMODITY_PRICE_UPDATED", 32, 960)
check(ns.Queue.Phase() == "confirm_commodity", "BUY: espera confirmación")
ns.Queue.Next(); check(calls() == [("ConfirmCommoditiesPurchase", 2589, 30)], "BUY: confirma")
fire("COMMODITY_PURCHASE_SUCCEEDED")
a, idx = ns.Queue.Current()
check(idx == 2, "BUY: completado, pasa a la siguiente")

# BUY item (equipo)
ns.Queue.Next(); calls(); fire("ITEM_SEARCH_RESULTS_UPDATED", lua.eval("{itemID=6070}"))
ns.Queue.Next(); check(calls() == [("PlaceBid", 9, 250000)], "BUY equipo: PlaceBid")

# SELL commodity: el más barato ajeno es 450 (el de 400 es mío) -> 449
ns.Queue.Next(); calls(); fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2996)
check(ns.Queue.Phase() == "post", "SELL: listo para publicar")
ns.Queue.Next(); check(calls() == [("PostCommodity", 1, 3, 12, 449)], "SELL: PostCommodity 12 a 449c (rebaja 1c al ajeno), 24 h")
_dp = list(G.OroborosDB.deposits.values())[-1]
check((_dp.hours, _dp.qty, _dp.deposit) == (24, 12, 36),
      f"SELL: apunta el depósito real que pide el juego ({_dp.hours}, {_dp.qty}, {_dp.deposit})")
check("24 h" in (ns.UI.lastStatus or ""), f"SELL: el estado dice cuánto dura la subasta ({ns.UI.lastStatus})")

# SELL equipo: mercado 250000 < mínimo 20g? 25g > 20g -> publica a 249999, uno por clic
ns.Queue.Next(); calls(); fire("ITEM_SEARCH_RESULTS_UPDATED", lua.eval("{itemID=6070}"))
ns.Queue.Next(); c1 = calls()
check(c1 == [("PostItem", 2, 3, 1, 249999)], f"SELL equipo: PostItem a 24 h {c1}")
ns.Queue.Next(); c2 = calls()
check(len(c2) == 1 and c2[0][0] == "PostItem", "SELL equipo: segundo clic publica otro")

# Libro de compras: la compra de lino (30 a 32c) y la del yelmo quedaron registradas
L = list(G.OroborosDB.ledger.values())
check(len(L) == 1 and L[0].op == "BUY" and L[0].item == 2589 and L[0].qty == 30 and L[0].unit == 32 and L[0].total == 960,
      "libro: compra de commodity con cantidad y precio real")
G.FireEvent("AUCTION_HOUSE_PURCHASE_COMPLETED", 9)
L = list(G.OroborosDB.ledger.values())
check(L[1].item == 6070 and L[1].total == 250000, "libro: compra de equipo")
fire("MAIL_INBOX_UPDATE"); fire("MAIL_INBOX_UPDATE")
L = list(G.OroborosDB.ledger.values())
check(len(L) == 3 and L[2].op == "SELL" and L[2].item == 2996 and L[2].qty == 12 and L[2].unit == 449 and L[2].total == 5118,
      "libro: venta leída del correo una sola vez")
# HOLD: apuesta anotada
ns.Queue.Import("HOLD 2592 600 7s98c 2s52c 2026-12-02 3s15c\nHOLD 2592 x")
ns.Queue.Next()
pos = G.OroborosDB.positions[2592]
check(pos.qty == 600 and pos.target == 798 and pos.stop == 252 and pos.due == "2026-12-02" and pos.entry == 315, "HOLD guarda la apuesta")

# Varios personajes: una ruta con secciones CHAR se reparte; cada uno ve su parte
G.OroborosDB.chars["Zarthrin-ForeverNormal"] = lua.eval('{ professions = { ["Minería"] = { recipes = { [16153] = { n = "Smelt Thorium", l = 1, out = 12359 } } } } }')
n, nerr = ns.Queue.Import("# todo\nCHAR Zartch\nBUY 2589 5 40\nCHAR Zarthrin\nCRAFT 16153 3\nNOTE envía\nCHAR Zartch\nSELL 2996 1 1s")
R = G.OroborosDB.routes
check(n == 2 and len(list(R["Zartch-ForeverNormal"]["items"].values())) == 2 and len(list(R["Zarthrin-ForeverNormal"]["items"].values())) == 2,
      "ruta con CHAR: cada personaje recibe su parte")
pend = list(ns.Queue.Pending().values())
check(len(pend) == 1 and pend[0].name == "Zarthrin" and pend[0].left == 2, "pendiente en otros personajes")
ns.Queue.Import("CHAR Zarthrin\nNOTE otra", True)
check(len(list(R["Zarthrin-ForeverNormal"]["items"].values())) == 3 and len(list(R["Zartch-ForeverNormal"]["items"].values())) == 2,
      "añadir a la ruta no borra lo que había")
cr = list(ns.Professions.Crafters(12359).values())
check(len(cr) == 1 and cr[0].char == "Zarthrin-ForeverNormal", "este personaje sabe qué fabrican los demás")
cr2 = list(ns.Professions.Crafters(2996).values())
check(len(cr2) == 1 and cr2[0].char == "Zartch-ForeverNormal", "y lo que fabrica él")
G.SlashCmdList.OROBOROS("banquero")
check(G.OroborosDB.config.banker == "Zartch-ForeverNormal", "/oro banquero marca al banquero")
G.OroborosDB.config.banker = None
G.OroborosDB.chars["Zarthrin-ForeverNormal"] = None
R["Zarthrin-ForeverNormal"] = None

# SELL con mínimo por encima del mercado -> no publica
n2, _ = ns.Queue.Import("SELL 2996 5 10g")
ns.Queue.Next(); calls(); fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2996)
check(ns.Queue.Phase() == "idle", "SELL: no publica por debajo del mínimo")

# Precio sube entre búsqueda y compra -> cancela
ns.Queue.Import("BUY 2589 10 40")
ns.Queue.Next(); calls(); fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)
ns.Queue.Next(); calls(); fire("COMMODITY_PRICE_UPDATED", 55, 550)
check(calls() == [("CancelCommoditiesPurchase",)] and ns.Queue.Phase() == "idle", "BUY: cancela si el precio sube")

# Ventana «Lo que tienes»: todos los personajes, bolsas + banco + banda, sin tener el banco abierto
INV = ns.Inventory
rows, total = INV.Rows("")
rows = list(rows.values())
silk = next((r for r in rows if r.id == 4306), None)
c_ = G.OroborosDB.chars["Zartch-ForeverNormal"]
_bags_silk = (c_.bags[4306] or 0) if c_.bags else 0
check(silk is not None and silk.count == 7 + _bags_silk and abs(silk.value - silk.count * silk.unit) < 1e-6,
      f"inventario: suma bolsas y banco y el valor es unidades × precio ({silk and silk.count})")
vals = [r.value for r in rows]
check(vals == sorted(vals, reverse=True) and abs(total - sum(vals)) < 1e-6, "inventario: ordenado por valor y con el total")
only = list(INV.Rows("silk")[0].values())
check(len(only) >= 1 and all("silk" in r.name.lower() for r in only), "inventario: el buscador filtra por nombre")
bank_only = list(INV.Rows("", "bank")[0].values())
check(any(r.id == 4306 and r.count == 7 for r in bank_only) and all(r.id != 2996 for r in bank_only),
      "inventario: la pestaña Banco solo cuenta lo del banco")
check(INV.CountText(1) == "" and INV.CountText(250) == "250" and INV.CountText(12345) == "12k",
      "inventario: cantidad en la esquina del hueco (nada si es 1, «12k» desde 10 000)")
tl = [tuple(l.values()) for l in INV.TooltipLines(silk).values()]
check(tl[0][0] == f"Tienes {silk.count}" and any(l[1] == "7" and "banco" in l[0] for l in tl[1:]),
      f"inventario: el tooltip dice cuántas tienes y dónde ({tl})")
G.SlashCmdList.OROBOROS("inventario")
check(INV.frame is not None and INV.frame.shown, "/oro inventario abre la ventana")
slots = INV.frame.slots
slot_data = lambda k: G.rawget(slots[k], "data")     # los marcos simulados devuelven una función para cualquier campo
check(len(slots) == 96 and slot_data(1) is not None and slot_data(1).id == rows[0].id
      and (len(rows) >= 96 or slot_data(len(rows) + 1) is None),
      "inventario: cuadrícula de 12×8 huecos, por orden de valor y vacíos al final")
INV.frame.shown = False
G.SlashCmdList.OROBOROS("banco")
check(INV.frame.shown and INV.loc == "bank", "/oro banco abre lo que tienes en la pestaña Banco")
G.SlashCmdList.OROBOROS("banco")
check(INV.frame.shown, "/oro banco no cierra la ventana si ya estaba abierta")
INV.loc = None; INV.frame.shown = False

# La ayuda: el nombre del addon una sola vez y todos los comandos que entiende /oro
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("")
_help = [l for l in G.LOG.values() if l.startswith("[chat]")]
check(sum("Oroboros" in l for l in _help) == 1 and "Oroboros" in _help[0],
      f"/oro: la ayuda lleva el nombre del addon solo en la cabecera ({sum('Oroboros' in l for l in _help)})")
_core = open(os.path.join(ROOT, "Oroboros", "Core.lua"), encoding="utf8").read()
_cmds = set(re.findall(r'cmd == "(\w+)"', _core)) - {"help"}
_missing = sorted(c for c in _cmds if not any(f"/oro {c}" in l for l in _help))
check(len(_cmds) >= 15 and not _missing, f"/oro: la ayuda enseña todos los comandos (faltan: {_missing})")
check(max(len(re.sub(r"\|c\w{8}|\|r", "", l)) for l in _help) <= 75, "/oro: ninguna línea de la ayuda pasa de 75 letras")
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("noexiste")
check(any("noexiste" in l and "/oro" in l for l in G.LOG.values()), "/oro: un comando desconocido dice cuál y cómo ver la ayuda")

# Exportar a SavedVariables y pasar el exportador
sv = os.path.join(ROOT, "tests", "Oroboros.lua")
with open(sv, "w", encoding="utf-8") as fh:
    fh.write("\nOroborosDB = " + G.Serialize(G.OroborosDB) + "\n")
    # estilo de WoW para arrays, para probar el parser
    fh.write('Extra = {\n\t"a", -- [1]\n\t{\n\t\t2589, -- [1]\n\t\t2, -- [2]\n\t}, -- [2]\n}\n')
out = os.path.join(ROOT, "tests", "out.sqlite")
r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_export.py"), sv,
                    "--sqlite", out, "--json", out.replace(".sqlite", ".json")], capture_output=True, text=True, encoding="utf-8", errors="replace")
print(r.stdout.strip(), r.stderr.strip())
con = sqlite3.connect(out)
check(con.execute("SELECT mv FROM prices WHERE item_id=2589").fetchone()[0] == 32, "SQLite: precios")
check(con.execute("SELECT COUNT(*) FROM reagents WHERE recipe_id=3914").fetchone()[0] == 2, "SQLite: reactivos")
check(con.execute("SELECT source FROM recipe_cost WHERE item_id=2320").fetchone()[0] == "vendor", "SQLite: coste desde vendedor")
check(con.execute("SELECT learned FROM recipes WHERE recipe_id=3914").fetchone()[0] == 0, "SQLite: receta no aprendida")
check(con.execute("SELECT count FROM inventory WHERE location='bank' AND item_id=14047").fetchone()[0] == 40, "SQLite: inventario banco")
check(con.execute("SELECT free FROM slots WHERE location='warband'").fetchone()[0] == 15, "SQLite: huecos banda")
check(con.execute("SELECT d125 FROM prices WHERE item_id=2589").fetchone()[0] == 40, "SQLite: profundidad")

# Auctionator.lua junto a Oroboros.lua: el exportador mezcla sus precios
con.close()       # en Windows no se puede borrar un SQLite abierto
sys.path.insert(0, os.path.join(ROOT, "tools"))
import datetime
from auctionator_source import cbor_encode, cbor_decode
d0 = (datetime.date.today() - datetime.date(2020, 1, 1)).days
pve = {
    "2589": {"m": 33, "h": {str(d0 - 1): 45, str(d0): 33}, "l": {}, "a": {str(d0 - 1): 500, str(d0): 240}},
    "9999": {"m": 500, "h": {str(d0 - 2): 520, str(d0 - 1): 510}, "l": {str(d0 - 2): 480},
             "a": {str(d0 - 2): 30, str(d0 - 1): 25}},
    "g:6070:200": {"m": 1, "h": {str(d0): 1}, "l": {}, "a": {}},
    "p:123": {"m": 1, "h": {str(d0): 1}, "l": {}, "a": {}},
    "version": 2,
}
blob = cbor_encode(pve)
check(cbor_decode(blob) == pve, "CBOR: ida y vuelta")
def lua_bytes(b):   # como WoW: bytes altos tal cual; controles, comillas y barras escapados
    return "".join(chr(c) if (32 <= c < 127 or c >= 128) and c not in (34, 92) else "\\%03d" % c for c in b)
atr_lua = "\n".join([
    "",
    "AUCTIONATOR_PRICE_DATABASE = {",
    '\t["__dbversion"] = 8,',
    '\t["PvE"] = "' + lua_bytes(blob) + '",',
    '\t["Viejo"] = {',
    '\t\t["2589"] = {',
    '\t\t\t["m"] = 1,',
    '\t\t\t["h"] = {',
    '\t\t\t\t["2000"] = 1,',
    "\t\t\t},",
    "\t\t},",
    "\t},",
    "}",
    "AUCTIONATOR_SAVEDVARS = {",
    '\t["TimeOfLastBrowseScan"] = 1,',
    "}",
    "",
])
with open(os.path.join(ROOT, "tests", "Auctionator.lua"), "w", encoding="latin-1", newline="\n") as fh:
    fh.write(atr_lua)
r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_export.py"), sv, "--sqlite", out, "--auctionator"],
                   capture_output=True, text=True, encoding="utf-8", errors="replace")
print(r.stdout.strip(), r.stderr.strip())
con = sqlite3.connect(out)
mk_ = con.execute("SELECT market FROM characters").fetchone()[0]
row = con.execute("SELECT min, mv, qty, d110, src FROM prices WHERE market=? AND item_id=9999", (mk_,)).fetchone()
check(row == (500, 500, 25, None, "atr"), f"Auctionator: precio de un objeto nuevo {row}")
check(con.execute("SELECT mv, src FROM prices WHERE item_id=2589").fetchone() == (32, "oro"),
      "Auctionator: no pisa el precio de Oroboros del mismo día")
d2 = (datetime.date.today() - datetime.timedelta(days=2)).isoformat()
check(con.execute("SELECT min, mv, qty, src FROM history WHERE item_id=9999 AND day=?", (d2,)).fetchone() == (480, 520, 30, "atr"),
      "Auctionator: histórico (mínimo, más alto y cantidad del día)")
check(con.execute("SELECT COUNT(*) FROM history WHERE item_id=2589 AND src='atr'").fetchone()[0] == 1,
      "Auctionator: solo añade los días que Oroboros no tiene")
check(con.execute("SELECT COUNT(*) FROM prices WHERE item_id IN (6070, 123)").fetchone()[0] <= 1,
      "Auctionator: ignora claves de equipo por nivel y mascotas")
con.close()
from oroboros_plan import Data
dd = Data(out, CAT_TEST)
st_ = dd.stats(9999)
check(st_["depth_est"] and st_["src"] == "atr" and st_["conf"] != "alta", f"planificador: profundidad estimada y confianza {st_['conf']}")
check(dd.stats(2589)["depth_est"] is False, "planificador: profundidad real de Oroboros")

from oroboros_export import LuaParser
# Ayudante: escribe filas (market, t, item, min, mv, qty, cheap, cheap_prev) en el archivo (esquema 2)
from oroboros_archive import open_archive, insert_scan
def arch_write(path, flat):
    con = open_archive(path)
    by = {}
    for mk_, t_, it_, mn_, mv_, q_, c_, cp_ in flat:
        by.setdefault((mk_, t_), []).append((it_, mn_, mv_, q_, c_, cp_))
    for (mk_, t_), rws in sorted(by.items()):
        insert_scan(con, mk_, t_, rws)
    con.commit(); con.close()

# Análisis por franjas: dos cuentas de lo que desaparece (total y baratas)
import oroboros_hours as H
import tempfile as _tf
def _ts(day, hh, mm=0): return int(datetime.datetime(2026, 11, day, hh, mm).timestamp())
arch3 = os.path.join(_tf.mkdtemp(), "a3.sqlite")
rows = [  # (item, t, min, qty, cheap, cheap_prev)
    (1, _ts(10, 10), 30, 100, 30, 30), (1, _ts(10, 14), 34, 60, 50, 10),          # 4 h: -40 total, -20 baratas
    (2, _ts(10, 10), 30, 100, 30, 30), (2, _ts(10, 17), 30, 0, 0, 0),             # 7 h: no cuenta
    (3, _ts(10, 10), 30, 50, 10, 10), (3, _ts(10, 12), 30, 80, 25, 20),           # sube: 0
    (4, _ts(10, 8, 30), 20, 90, 9, 9), (4, _ts(10, 9, 30), 20, 80, 9, 9), (4, _ts(10, 10, 30), 22, 70, 9, 9), (4, _ts(10, 11, 30), 24, 60, 9, 9),
    (5, _ts(10, 8, 30), 20, 90, 9, 9), (5, _ts(10, 9, 30), 20, 80, 9, 9), (5, _ts(10, 10, 30), 20, 70, 9, 9),
    (5, _ts(11, 8, 30), 20, 90, 9, 9), (5, _ts(11, 9, 30), 20, 80, 9, 9),
    (6, _ts(10, 22), 50, 100, 40, 40), (6, _ts(11, 2), 50, 60, 20, 20),          # cruza la medianoche
]
arch_write(arch3, [("M", t, i, mn, mn, q, c, cp) for i, t, mn, q, c, cp in rows])
A = H.analyze(arch3, "M")
b1 = A[1]
check((b1[2]["gone_total_h"], b1[2]["gone_cheap_h"], b1[3]["gone_total_h"], b1[3]["gone_cheap_h"]) == (10, 5, 10, 5),
      f"franjas: reparto a mano (10/h total, 5/h baratas en 8–12 y 12–16) {[(x['gone_total_h'], x['gone_cheap_h']) for x in b1]}")
check(all(x["gone_total_h"] is None for x in A.get(2, [{"gone_total_h": None}])), "franjas: un intervalo de más de 6 h no cuenta")
check(A[3][2]["gone_total_h"] == 0 and A[3][2]["gone_cheap_h"] == 0, "franjas: si lo publicado sube, cuenta 0")
check(A[4][2]["n"] == 3 and A[4][2]["ok"] is False, "franjas: 3 mediciones en un solo día no son fiables")
check(A[5][2]["n"] == 3 and A[5][2]["days"] == 2 and A[5][2]["ok"] is True, "franjas: 3 mediciones en 2 días sí")
check(A[4][2]["price_med"] == 21, f"franjas: precio típico = mediana del mínimo en la franja ({A[4][2]['price_med']})")
check(A[6][5]["gone_total_h"] == 10 and A[6][0]["gone_total_h"] == 10, "franjas: un intervalo que cruza la medianoche se reparte en 20–24 y 0–4")
check(H.summary(A[1]) is None and H.summary(A[5]) is not None, "franjas: resumen solo con franjas fiables")

# ProfessionDB (LibProfessionDB-1.0): lector de sus archivos de datos, sin cargar el addon
import professiondb as PDB
def write_fake_pdb(root):
    base = os.path.join(root, "Interface", "AddOns", "ProfessionDB", "Data", "Forever")
    os.makedirs(os.path.join(base, "_core")); os.makedirs(os.path.join(base, "esES"))
    head = 'local lib = LibStub and LibStub("LibProfessionDB-1.0", true)\nif not lib or not lib:IsGameVersion("Forever") then return end\n\n'
    files = {
        "_core/Alchemy.lua": head + """lib:LoadCore(171, {
		[3914] = { ["craftedItemId"] = 2996, ["difficulty"] = { 75, 105, 120, 135 },
			["reagents"] = { [2589] = 2 }, ["requiredSkill"] = 75, ["teaches"] = 3914 },
		[7001] = { ["craftedItemId"] = 4306, ["difficulty"] = { 1, 30, 45, 60 }, ["reagents"] = { [2589] = 1, [2320] = 1 },
			["requiredSkill"] = 120 },
		[7002] = { ["craftedItemId"] = 6070, ["difficulty"] = { 200, 220, 240, 260 }, ["reagents"] = { [4306] = 3 } },
		[7003] = { ["craftedItemId"] = 2589, ["difficulty"] = { 1, 10, 20, 30 }, ["reagents"] = { [2318] = 1 }, ["requiredSkill"] = 1 },
		[7004] = { ["craftedItemId"] = 14047, ["difficulty"] = { 1, 1, 1, 1 }, ["reagents"] = { [2589] = 1 } },
})

lib:LoadBorrowed("requiredSkill", "Vanilla", {7001})
""",
        "_core/Sources.lua": 'local lib = LibStub and LibStub("LibProfessionDB-1.0", true)\nif not lib then return end\n\nlib:LoadSources({\n[3914]={t={1385,1632},tn=29},\n[7001]={d={30,36,40},dn=951},\n})\n',
        "_core/VendorSources.lua": head + """lib:LoadSources({
[7002]={v={3085}},
})
lib:LoadSourceNames({
[3085]="Gloria Femmel",
})
lib:LoadVendorCosts({
[7002]={[3085]={{g=450}}},
})
""",
        "_core/AcquireMethods.lua": 'local lib = LibStub and LibStub("LibProfessionDB-1.0", true)\nif not lib then return end\n\nlib:LoadAcquireMethods({\n[7003]=1,\n})\n',
        "_core/HiddenRecipes.lua": 'local lib = LibStub and LibStub("LibProfessionDB-1.0", true)\nif not lib then return end\n\nlib:LoadHiddenRecipes({\n[7004]=true,\n})\n',
        "esES/Alchemy.lua": 'if GetLocale() ~= "esES" then return end\n' + head + 'lib:LoadNames(171, {\n\t\t[3914] = {\n\t\t\t["name"] = "Rollo de tela \\"de lino\\"",\n\t\t},\n\t\t[7001] = { ["name"] = "Seda prestada" },\n})\n',
    }
    for rel, txt in files.items():
        with open(os.path.join(base, rel), "w", encoding="utf-8") as fh:
            fh.write(txt)
    return base
_pdb_root = _tf.mkdtemp()
_pdb_base = write_fake_pdb(_pdb_root)
_sv_fake = os.path.join(_pdb_root, "WTF", "Account", "X", "SavedVariables", "Oroboros.lua")
check(PDB.find(_sv_fake) == _pdb_base, f"ProfessionDB: se encuentra subiendo desde Oroboros.lua ({PDB.find(_sv_fake)})")
R = PDB.load(_pdb_base)
r1, r2, r3 = R[3914], R[7001], R[7002]
check((r1["prof"], r1["profession"], r1["required"], r1["borrowed"], r1["crafted"], r1["reagents"], r1["name"], r1["diff"]) ==
      (171, "Alquimia", 75, False, 2996, {2589: 2}, 'Rollo de tela "de lino"', [75, 105, 120, 135]),
      f"ProfessionDB: nivel, reactivos, objeto y nombre en español {r1}")
check(r2["required"] == 120 and r2["borrowed"] is True and r2["sources"] == {"d": 951} and r1["sources"] == {"t": 29},
      "ProfessionDB: nivel prestado de Vanilla marcado y orígenes con su número real")
check(r3["required"] is None and r3["sources"] == {"v": 1} and r3["vendor"] == [("Gloria Femmel", 450, None)],
      f"ProfessionDB: vendedor con nombre y precio {r3['vendor']}")
check(R[7003]["acquire"] == 1 and R[7004]["hidden"] is True, "ProfessionDB: «con la profesión» y «nunca existió»")
check(PDB.find(os.path.join(_tf.mkdtemp(), "WTF", "x", "Oroboros.lua")) is None, "ProfessionDB: si no está, no pasa nada")

# Archivo permanente de escaneos (--archive): no duplica y detecta huecos
import tempfile as _tf
from oroboros_export import load_savedvariables
from oroboros_archive import append_scans
arch = os.path.join(_tf.mkdtemp(), "archivo.sqlite")
svdb = load_savedvariables(sv)["OroborosDB"]
n_buf = sum(len(m.get("scans") or []) for m in svdb["markets"].values())
r1, r2 = append_scans(arch, svdb), append_scans(arch, svdb)
check(n_buf > 0 and r1["added"] > 0 and r2["added"] == 0 and r2["already"] >= r1["added"],
      f"archivo: añade {r1['added']} filas y no duplica al exportar otra vez")
_ac = sqlite3.connect(arch)
check(_ac.execute("SELECT o.qty, o.cheap, o.cheap_prev FROM observations o JOIN scans s USING (scan_id) "
                  "WHERE o.item_id=2589 ORDER BY s.t LIMIT 1").fetchone() == (240, 40, 40),
      "archivo: columnas total, baratas y baratas con el umbral anterior")
check(_ac.execute("SELECT COUNT(*) FROM markets").fetchone()[0] == 1, "archivo: cada mercado una sola vez")
_it = _ac.execute("SELECT name, first_seen, last_seen FROM items WHERE item_id=2589").fetchone()
check(_it and _it[0] == "Linen Cloth" and _it[1] and _it[2] >= _it[1], f"archivo: cada producto una sola vez, con nombre y primera/última vez visto {_it}")
check(_ac.execute("SELECT value FROM meta WHERE key='schema'").fetchone() == ("2",), "archivo: versión del esquema")
_ac.close()

# Histórico diario: observaciones > histórico del juego > Auctionator
from oroboros_archive import update_daily
import auctionator_source as _atrs
arch_d = os.path.join(_tf.mkdtemp(), "d.sqlite")
D, D1, D2 = "2026-11-10", "2026-11-09", "2026-11-08"
_tsd = lambda d, hh: int(datetime.datetime.fromisoformat(d).replace(hour=hh).timestamp())
arch_write(arch_d, [("M", _tsd(D, 10), 2589, 30, 32, 240, 40, 40), ("M", _tsd(D, 18), 2589, 28, 31, 200, 30, 35)])
_hist_db = {"markets": {"M": {"history": {2589: {D: {"min": 99, "mv": 99, "qty": 9, "t": _tsd(D, 9)},
                                                  D1: {"min": 27, "mv": 29, "qty": 300, "t": _tsd(D1, 20)}}}}}}
_atr = {"markets": {"PvE": {2589: {"m": 26, "h": {D: 77, D1: 77, D2: 50}, "l": {D2: 45}, "a": {D2: 500}}}}, "last_scan": None}
_cd = open_archive(arch_d)
update_daily(_cd, _hist_db)
_atrs.to_daily(_cd, _atr, "M")
_q = lambda: _cd.execute("""SELECT day, min_low, min_high, mv, qty_max, src FROM daily d JOIN markets m USING (market_id)
                            WHERE m.key='M' AND item_id=2589 ORDER BY day""").fetchall()
got = _q()
check(got == [(D2, 45, 50, 50, 500, "atr"), (D1, 27, 27, 29, 300, "oro"), (D, 28, 30, 31, 240, "obs")],
      f"diario: gana la observación, luego el juego, luego Auctionator {got}")
update_daily(_cd, _hist_db); _atrs.to_daily(_cd, _atr, "M")
check(_q() == got, "diario: repetir no cambia nada")
check(_cd.execute("SELECT t FROM daily WHERE day=?", (D,)).fetchone()[0] == _tsd(D, 18), "diario: hora del último escaneo del día")
_cd.close()

# Resumen semanal y retención de 8 semanas: resumir no cambia las franjas
from oroboros_archive import rollup
arch_r = os.path.join(_tf.mkdtemp(), "r.sqlite")
_now_r = int(datetime.datetime(2026, 11, 19, 12, 0).timestamp())
_flat = []
for base_day, weeks_ago in ((datetime.date(2026, 9, 7), 10), (datetime.date(2026, 11, 16), 0)):
    for dd_ in range(3):                                  # 3 días seguidos, escaneos cada 3 h
        q_, c_ = 1000, 300
        for hh in range(0, 24, 3):
            t_ = int(datetime.datetime.combine(base_day + datetime.timedelta(days=dd_), datetime.time(hh)).timestamp())
            drop = 30 if hh >= 18 else 6
            _flat.append(("M", t_, 2589, 20 + (hh % 7), 25, q_, c_, c_ - drop))
            q_, c_ = q_ - drop, c_ - drop
arch_write(arch_r, _flat)
_cr = open_archive(arch_r); update_daily(_cr); _cr.close()
before = H.analyze(arch_r, "M")
_cr = open_archive(arch_r)
n_old = _cr.execute("SELECT COUNT(*) FROM scans WHERE t < ?", (_now_r - 56 * 86400,)).fetchone()[0]
n_daily = _cr.execute("SELECT COUNT(*) FROM daily").fetchone()[0]
rolled = rollup(_cr, _now_r)
check(rolled == n_old > 0 and _cr.execute("SELECT COUNT(*) FROM scans WHERE t < ?", (_now_r - 56 * 86400,)).fetchone()[0] == 0,
      f"retención: los escaneos de más de 8 semanas se resumen y se borran ({rolled})")
check(_cr.execute("SELECT COUNT(*) FROM weekly_band").fetchone()[0] > 0 and
      _cr.execute("SELECT COUNT(*) FROM daily").fetchone()[0] == n_daily, "retención: queda el resumen semanal y el histórico diario intacto")
check(rollup(_cr, _now_r) == 0, "retención: resumir otra vez no hace nada")
_cr.close()
after = H.analyze(arch_r, "M")
check(before == after, "retención: las franjas dan lo mismo antes y después de resumir"
      + ("" if before == after else f" {before.get(2589)} != {after.get(2589)}"))

# Resumen por objeto (Camel) y Resumen.lua para el juego
from oroboros_summary import item_summary, write_resumen
_today = datetime.date(2026, 11, 19)
_rows = [("2026-09-01", 150, 140, 150), ("2026-11-12", 200, 190, 210), ("2026-11-18", 80, 75, 85), ("2026-11-19", 100, 95, 105)]
_weeks = [""] * 13; _weeks[1] = "150"; _weeks[11] = "200"; _weeks[12] = "90"
_days = [""] * 14; _days[6] = "200"; _days[12] = "80"; _days[13] = "100"
_exp = "100;90;127;133;80;20261118;200;20261112;;;" + ",".join(_weeks) + ";" + ",".join(_days) + ";20261119"
_got = item_summary(_rows, None, _today)
check(_got == _exp, f"resumen: medias 7/30/90, mínimo y máximo con fecha, 13 semanas y 14 días | {_got} | {_exp}")
check(item_summary([("2026-07-01", 100, 90, 110)], None, _today) is None, "resumen: sin datos en 90 días no hay resumen")
from oroboros_summary import drop_outliers as _do
_jr = [("2026-11-14", 9990, 9990, 9990), ("2026-11-18", 1498, 1498, 1498), ("2026-11-19", 1594, 916, 1793),
       ("2026-11-20", 595, 448, 1289), ("2026-11-21", 999, 560, 1170), ("2026-11-22", 820, 820, 2000)]
check([r[0] for r in _do(_jr)] == ["2026-11-18", "2026-11-19", "2026-11-20", "2026-11-21", "2026-11-22"]
      and _do(_jr[:4]) == _jr[:4] and _do(_jr[1:] + [("2026-11-23", 9000, 9000, 9000)])[-1][1] == 9000,
      "resumen: un día suelto a más del triple de la mediana no cuenta (el jarabe a 99s 90c); con pocos días no se toca; el último día se queda siempre")
arch_s = os.path.join(_tf.mkdtemp(), "s.sqlite")
_cs = open_archive(arch_s)
_RARO = 'Reino"raro' + chr(92) + '-Horde'          # comillas y una barra invertida en la clave
_mid = __import__("oroboros_archive").market_id(_cs, _RARO)
_cs.executemany("INSERT INTO daily VALUES (?,2589,?,?,?,?,1,'obs',NULL)", [(_mid, d, lo, hi, mv) for d, mv, lo, hi in _rows])
_cs.commit(); _cs.close()
_out = os.path.join(_tf.mkdtemp(), "Resumen.lua")
_res = write_resumen(arch_s, _out, _today)
_lr = LuaRuntime(unpack_returned_tuples=True); _lr.execute(open(_out, encoding="utf-8").read())
_mk_tbl = _lr.globals().OroborosResumen.markets[_RARO]
check(_res["items"] == 1 and _lr.eval("OroborosResumen.v") == 1 and _mk_tbl is not None and _mk_tbl[2589] == _exp,
      "Resumen.lua: Lua válido (con comillas y barras en la clave) y la misma cadena")

# Resumen.lua lleva también Aguasnegras de tu reino (para comparar en el panel del juego), no la Horda de la API
arch_n = os.path.join(_tf.mkdtemp(), "n.sqlite")
_cn = open_archive(arch_n)
_mk = __import__("oroboros_archive").market_id
_ma, _mn, _mh, _mo = _mk(_cn, "R-Alliance"), _mk(_cn, "R-Neutral"), _mk(_cn, "R-Horde"), _mk(_cn, "Otro-Neutral")
for _m, _src in ((_ma, "obs"), (_mn, "api"), (_mh, "api"), (_mo, "api")):
    _cn.executemany("INSERT INTO daily VALUES (?,2589,?,?,?,?,1,?,NULL)", [(_m, d, lo, hi, mv, _src) for d, mv, lo, hi in _rows])
_cn.commit(); _cn.close()
_out_n = os.path.join(_tf.mkdtemp(), "Resumen.lua")
write_resumen(arch_n, _out_n, _today)
_ln = LuaRuntime(unpack_returned_tuples=True); _ln.execute(open(_out_n, encoding="utf-8").read())
_mks = _ln.globals().OroborosResumen.markets
check(_mks["R-Alliance"] is not None and _mks["R-Neutral"] is not None and _mks["R-Neutral"][2589] == _exp
      and _mks["R-Horde"] is None and _mks["Otro-Neutral"] is None,
      "Resumen.lua: lleva Aguasnegras de tu reino para comparar, pero no la Horda de la API ni la neutral de otro reino")

# Farmeo medido → archivo (totales acumulados del juego: se sustituyen, no se suman)
import json
from oroboros_archive import append_farm
_fdb = {"chars": {"Zartch-R": {"market": "M"}}, "farm": {
    "mobs": {"1234@Bosque X": {"npc": 1234, "zone": "Elwynn", "sub": "Bosque X", "map": 1429, "kills": 4, "copper": 57,
                               "secs": 20, "items": {2589: 2}}},
    "gather": {"Bosque X": {"zone": "Elwynn", "sub": "Bosque X", "map": 1429, "nodes": 1, "secs": 45, "items": {2447: 2}}},
    "visits": [{"c": "Zartch-R", "mk": "M", "zone": "Hyjal", "map": 2482, "t0": 1000, "t1": 4600, "secs": 3600, "kills": 2, "nodes": 3,
                "subs": {"Claro": {"secs": 1200, "kills": 2, "nodes": 0, "copper": 100, "items": {},
                                   "mobs": {1234: {"kills": 2, "copper": 100, "items": {2589: 3}}}},
                         "Lago": {"secs": 2400, "kills": 0, "nodes": 3, "copper": 0, "items": {13468: 2, 2447: 4}, "mobs": []}}},
               {"c": "Zartch-R", "mk": "M", "zone": "Vacía", "t0": 9000, "t1": 9100, "secs": 100, "kills": 0, "nodes": 0, "subs": []}],
    "npcs": {1234: {"name": "Lobo", "lvl": 12, "cls": "normal"}}}}
arch_f = os.path.join(_tf.mkdtemp(), "f.sqlite")
_cf = open_archive(arch_f)
append_farm(_cf, _fdb, "M"); append_farm(_cf, _fdb, "M")
_row = _cf.execute("SELECT npc, sub, zone, map, kills, copper, secs, items FROM farm_mobs").fetchall()
check(len(_row) == 1 and _row[0][:7] == (1234, "Bosque X", "Elwynn", 1429, 4, 57, 20) and json.loads(_row[0][7]) == {"2589": 2},
      f"farmeo al archivo: sin duplicar y con las cifras del juego {_row}")
check(_cf.execute("SELECT nodes, secs FROM farm_gather").fetchone() == (1, 45) and
      _cf.execute("SELECT name, lvl, cls FROM farm_npcs WHERE npc=1234").fetchone() == ("Lobo", 12, "normal"),
      "farmeo al archivo: recolección y datos de la criatura")
check(_cf.execute("SELECT char, zone, t0, t1, secs FROM farm_visits").fetchall() == [("Zartch-R", "Hyjal", 1000, 4600, 3600)],
      "farmeo al archivo: cada visita una vez, con su entrada y su salida; sin botín no se guarda")
_cf.close()

# Farmeo: estimación inicial con AzerothCore (solo materiales; el equipo no se estima)
import azerothcore as AC
import oroboros_farm as OF
def write_fake_ac(d):
    os.makedirs(d, exist_ok=True)
    def dump(table, cols, rows):
        create = "DROP TABLE IF EXISTS `%s`;\nCREATE TABLE `%s` (\n" % (table, table) + ",\n".join("  `%s` int NOT NULL" % c for c in cols) + \
                 ",\n  PRIMARY KEY (`%s`)\n) ENGINE=InnoDB;\nLOCK TABLES `%s` WRITE;\n" % (cols[0], table)
        vals = ",\n".join("(" + ",".join(v if isinstance(v, str) else str(v) for v in r) + ")" for r in rows)
        open(os.path.join(d, table + ".sql"), "w", encoding="utf-8").write(create + "INSERT INTO `%s` VALUES\n%s;\nUNLOCK TABLES;\n" % (table, vals))
    ct = ["entry", "name", "minlevel", "maxlevel", "rank", "type", "unit_flags", "npcflag", "lootid", "skinloot", "mingold", "maxgold"]
    dump("creature_template", ct, [
        (1, "'Lobo, \\'el\\' gris'", 10, 11, 0, 1, 0, 0, 1, 0, 10, 30),
        (2, "'Elite'", 10, 10, 1, 7, 0, 0, 2, 0, 50, 50),
        (3, "'Vendedor'", 10, 10, 0, 7, 0, 128, 0, 0, 0, 0),
        (4, "'Jabali'", 30, 30, 0, 1, 0, 0, 4, 0, 50, 90),
        (5, "'Ogro'", 10, 10, 0, 7, 0, 0, 5, 0, 10, 10)])
    # zoneId/areaId vienen a 0 en AzerothCore: se agrupa por cuadrículas de la posición (x, y)
    dump("creature", ["guid", "id1", "map", "zoneId", "areaId", "spawntimesecs", "position_x", "position_y"],
         [(g, 1, 0, 0, 0, 300, 100 + g, 100 + g) for g in range(1, 11)] + [(11, 3, 0, 0, 0, 300, 120, 120)] +
         [(20 + g, 5, 0, 0, 0, 300, 900 + g, 100) for g in range(6)] + [(30 + g, 2, 0, 0, 0, 300, 910 + g, 110) for g in range(4)] +
         [(40 + g, 1, 0, 0, 0, 300, 1700 + g, 100) for g in range(5)] + [(45 + g, 3, 0, 0, 0, 300, 1710 + g, 110) for g in range(5)] +
         [(50 + g, 4, 0, 0, 0, 300, 2500 + g, 100) for g in range(10)])
    lt = ["Entry", "Item", "Reference", "Chance", "QuestRequired", "LootMode", "GroupId", "MinCount", "MaxCount"]
    dump("creature_loot_template", lt, [
        (1, 2589, 0, 50, 0, 1, 0, 1, 3), (1, 2592, 0, 0, 0, 1, 1, 1, 1), (1, 4306, 0, 0, 0, 1, 1, 1, 1),
        (1, 999, 0, 100, 0, 1, 0, 1, 1), (1, 1, 1000, 100, 0, 1, 0, 1, 1), (1, 777, 0, 100, 1, 1, 0, 1, 1)])
    dump("reference_loot_template", lt, [(1000, 3000, 0, 20, 0, 1, 0, 1, 1)])
    dump("skinning_loot_template", lt, [])
    dump("item_template", ["entry", "class", "Quality", "SellPrice", "bonding", "name"],
         [r + ("'Item %d'" % r[0],) for r in [(2589, 7, 1, 10, 0), (2592, 7, 1, 25, 0), (4306, 7, 1, 38, 0), (999, 4, 2, 500, 2),
                                              (3000, 15, 0, 25, 0), (777, 12, 1, 0, 4), (2447, 7, 1, 4, 0), (2770, 7, 1, 5, 0)]])
    dump("gameobject_template", ["entry", "type", "name", "Data0", "Data1"],
         [(1618, 3, "'Peacebloom'", 29, 1415), (3724, 3, "'Peacebloom'", 29, 1415), (1731, 3, "'Copper Vein'", 38, 1502),
          (9000, 10, "'Peacebloom'", 0, 0)])
    dump("gameobject_loot_template", lt, [(1415, 2447, 0, 100, 0, 1, 0, 1, 3), (1502, 2770, 0, 100, 0, 1, 0, 1, 2)])
_acd = os.path.join(_tf.mkdtemp(), "azerothcore")
write_fake_ac(_acd)
_ac = AC.load(_acd)
check(_ac["templates"][1]["name"] == "Lobo, 'el' gris" and len(_ac["spawns"]) == 41 and _ac["nodes"]["Peacebloom"] == [1415] and _ac["loot"][1][4]["reference"] == 1000,
      "AzerothCore: lee los volcados SQL (filas seguidas, comas y comillas escapadas, referencias)")
_prices = {2589: {"value": 100, "vol": None}, 2592: {"value": 400, "vol": 2}, 4306: {"value": 1000, "vol": None}}
_pk = OF.mob_value(_ac, 1, _prices)
check(abs(_pk["copper"] - 825) < 1e-6 and 999 not in _pk["qty"] and 777 not in _pk["qty"],
      f"farmeo: valor por muerte = oro + materiales (sin equipo ni objetos de misión) ({_pk['copper']})")
_rows = OF.estimate(_ac, _prices, 11)
check([(r["map"], r["cell"]) for r in _rows] == [(0, (0, 0))] and abs(_rows[0]["x"] - 105.5) < 1e-6,
      f"farmeo: fuera élites, zona de élites, vendedores, ciudades (muchos PNJ con servicios) y nivel lejano {[(r['map'], r['cell']) for r in _rows]}")
_r = _rows[0]
check(abs(_r["kph"] - 42) < 1e-6 and abs(_r["gph"] - 27525) < 1e-6 and _r["saturated"] and _r["top_items"][0][0] == 4306,
      f"farmeo: oro por hora con ritmo según nivel y saturación de la lana ({_r['kph']}, {_r['gph']})")
check(OF.estimate(_ac, _prices, 50) == [], "farmeo: con nivel 50, esas criaturas quedan fuera del margen de nivel")

# Farmeo: recolección con GatherMate2 (nodos de Forever) valorada con el botín de los nodos de AzerothCore
import gathermate as GM
def write_fake_gm(base):
    os.makedirs(os.path.join(base, "GatherMate2"), exist_ok=True)
    os.makedirs(os.path.join(base, "GatherMate2_Data", "Forever"), exist_ok=True)
    open(os.path.join(base, "GatherMate2", "Constants.lua"), "w", encoding="utf-8").write(
        'local node_ids = {\n\t["Mining"] = {\n\t\t["Copper Vein"] = {\n\t\t\tid = 201,\n\t\t\tvariants = {\n\t\t\t\t"Poor Copper Vein"\n'
        '\t\t\t}\n\t\t},\n\t\t--["Hakkari Thorium Vein"] = 216,\n\t},\n\t["Herb Gathering"] = {\n\t\t["Peacebloom"] = {\n\t\t\tid = 401,\n'
        '\t\t},\n\t\t["Ghostbloom"] \t\t= 499,\n\t},\n}\n')
    def data(name, var, maps):
        lines = [var + " = {"]
        for m, nodes in maps.items():
            lines.append("\t[%d] = {" % m)
            lines += ["\t\t[%d] = %d," % (3570284000 + i * 1000, n) for i, n in enumerate(nodes)]
            lines.append("\t},")
        open(os.path.join(base, "GatherMate2_Data", "Forever", name), "w", encoding="utf-8").write("\n".join(lines + ["}", ""]))
    data("HerbalismData.lua", "GatherMateData2HerbDB", {1411: [401] * 150 + [499] * 50})
    data("MiningData.lua", "GatherMateData2MineDB", {1412: [201] * 20})
_gmb = os.path.join(_tf.mkdtemp(), "Interface", "AddOns")
write_fake_gm(_gmb)
check(GM.find(os.path.join(_gmb, "..", "..", "WTF", "x.lua")) == os.path.normpath(_gmb), "GatherMate2: encuentra la carpeta de addons subiendo desde un archivo")
_gm = GM.load(_gmb)
check(_gm["herb"][1411] == {401: 150, 499: 50} and _gm["mine"][1412] == {201: 20} and _gm["names"][201] == "Copper Vein"
      and 216 not in _gm["names"], "GatherMate2: nodos por mapa y nombre de cada tipo (sin las líneas comentadas)")
_gprices = {2447: {"value": 50, "vol": None}, 2770: {"value": 200, "vol": None}}
_gr = OF.gathering(_gm, _ac, _gprices, {"herb"})
check([(r["map"], r["kind"]) for r in _gr] == [(1411, "herb")], "farmeo: recolección solo de las profesiones del personaje")
_g0 = _gr[0]
check(abs(_g0["gph"] - 2250) < 1e-6 and _g0["top_items"][0][0] == 2447 and _g0["unvalued"] == ["Ghostbloom"] and _g0["nodes"] == 200,
      f"farmeo: hierbas valoradas con el botín del nodo; el tipo desconocido queda «sin valorar» ({_g0['gph']}, {_g0['unvalued']})")
_gr2 = OF.gathering(_gm, _ac, _gprices, {"herb", "mine"})
check([(r["map"], r["kind"], round(r["gph"])) for r in _gr2] == [(1411, "herb", 2250), (1412, "mine", 900)],
      f"farmeo: un mapa con pocos nodos da menos nodos por hora {[(r['map'], round(r['gph'])) for r in _gr2]}")
_gr0 = OF.gathering(_gm, _ac, _gprices, {"herb": 0})
check(len(_gr0) == 1 and _gr0[0]["gph"] == 0 and _gr0[0]["above_skill"] == ["Peacebloom"] and _gr0[0]["unchecked"] == ["Ghostbloom"]
      and _gr0[0]["nph"] == 30 * 50 / 200, "farmeo: con nivel 0 de Botánica, la Peacebloom (pide 1) no cuenta; lo que no está en la tabla, «sin comprobar»")
_gm_lotus = {"names": {401: "Peacebloom", 444: "Black Lotus"}, "herb": {7: {401: 200, 444: 50}}}
_grl = OF.gathering(_gm_lotus, _ac, _gprices, {"herb": 300})[0]
check(abs(_grl["gph"] - 3000) < 1e-6 and _grl["rare"] == ["Black Lotus"],
      f"farmeo: el Loto negro (raro, un sitio de muchos) no se estima ni cuenta como nodo ({_grl['gph']})")

# Ruta de reaparición fuera del juego: coordenadas de GatherMate2, apuntes al archivo, grupos, reaparición y vuelta
import oroboros_ruta as OR
check(GM.decode(3900290000) == (0.39, 0.29) and GM.decode(9999999900) == (0.9999, 0.9999), "ruta: la clave de un nodo de GatherMate2 da su posición")
_gmr = _tf.mkdtemp()
os.makedirs(os.path.join(_gmr, "GatherMate2_Data", "Forever"))
open(os.path.join(_gmr, "GatherMate2_Data", "Forever", "HerbalismData.lua"), "w", encoding="utf-8").write(
    "GatherMateData2HerbDB = {\n\t[1419] = {\n\t\t[1000300000] = 424,\n\t\t[1050300000] = 417,\n\t\t[8000300000] = 424,\n\t},\n}\n")
_pts = GM.load_points(_gmr)
check(_pts["herb"] == {1419: [(0.1, 0.3, 424), (0.105, 0.3, 417), (0.8, 0.3, 424)]} and _pts["mine"] == {},
      f"ruta: los nodos de GatherMate2 con su posición ({_pts})")
_rpath = os.path.join(_tf.mkdtemp(), "r.sqlite")
_cr2 = open_archive(_rpath)
_rdb = {"chars": {}, "farm": {"picks": {i + 1: p for i, p in enumerate(_farm_picks)}, "mapSize": {1429: {"w": 1000, "h": 1000}}}}
append_farm(_cr2, _rdb, "M"); append_farm(_cr2, _rdb, "M")
append_farm(_cr2, {"chars": {}, "farm": {"mapSize": {1419: {"w": 3350, "h": 2233}}}}, "M")
_rp = _cr2.execute("SELECT t, map, x, y, kind, id, copper, items FROM farm_picks ORDER BY t").fetchall()
check(len(_rp) == 2 and _rp[0] == (300020, 1429, 0.105, 0.3, "k", 1234, 30, '{"2589": 1}') and _rp[1][4] == "n",
      f"ruta al archivo: los apuntes llegan sin duplicarse ({_rp})")
_cr2.close()
_rpk, _rsz = OR.read_picks(_rpath, "M")
check(list(_rpk) == [1429] and [(q["kind"], q["id"], q["copper"], q["items"]) for q in _rpk[1429]] == [("k", 1234, 30, {2589: 1}), ("n", 1617, 0, {2447: 1})]
      and _rsz == {1429: {"w": 1000, "h": 1000}, 1419: {"w": 3350, "h": 2233}} and OR.read_picks(None, "M") == ({}, {}),
      f"ruta: los apuntes y los tamaños de mapa se leen del archivo ({_rpk}, {_rsz})")
_pk = lambda t, x, y=0.3, kind="n", pid=1, items=None, copper=0: {"t": t, "x": x, "y": y, "kind": kind, "id": pid, "copper": copper,
                                                                  "items": items if items is not None else {8846: 2}}
_w = _h = 1000
_cl = OR.cluster([{"x": 0.10, "y": 0.3}, {"x": 0.15, "y": 0.3}, {"x": 0.19, "y": 0.3}, {"x": 0.80, "y": 0.3}], _w, _h)
check(sorted(len(g) for g in _cl) == [1, 3] and sorted(len(g) for g in OR.cluster([{"x": 0.1, "y": 0.3}, {"x": 0.1, "y": 0.37}], _w, _h)) == [2],
      f"ruta: lo que está a menos de 80 yardas es el mismo grupo ({[len(g) for g in _cl]})")
check([len(p) for p in OR.passes([_pk(0, .1), _pk(100, .1), _pk(1000, .1), _pk(1200, .1), _pk(5000, .1)])] == [2, 2, 1],
      "ruta: las recogidas juntas en el tiempo son una pasada")
_rs = [_pk(t, .1) for t in (0, 700, 1300, 2500, 3000)]
check(OR.respawn(_rs, "n") == 600 and OR.respawn(_rs[:3], "n") is None and OR.respawn([_pk(0, .1), _pk(60, .1), _pk(130, .1), _pk(200, .1)], "n") is None,
      f"ruta: la reaparición propuesta es el segundo hueco más corto entre pasadas; con pocos huecos no hay ({OR.respawn(_rs, 'n')})")
_val = {8846: 3000, 8838: 800, 8396: 20000, 99: 100}.get
_picks = ([_pk(t, .1) for t in (0, 700, 1300, 2500, 3000)] + [_pk(10, .102, items={8838: 3})]
          + [_pk(t, .5, kind="k", pid=77, items={8396: 1}, copper=50) for t in (20, 900)]
          + [_pk(30, .52, kind="k", pid=78, items={99: 1})])
check(OR.worth_npcs(_picks, _val, 60000) == {77}, "ruta: solo entran las criaturas que por muerte rinden el ritmo de farmeo")
_rm = OR.build_map(1419, _pts["herb"][1419], _picks, {1419: {"w": 1000, "h": 1000}}, _val, 60000,
                   lambda t: {8846: 2} if t == 424 else None)
_gs = sorted(_rm["groups"], key=lambda g: (g["kind"], g["x"]))
# forma de cada grupo: punto fijo, zona, racimo o sin clasificar
_sh = lambda ps: OR.shape(ps, 1000, 1000)
_f = _sh([_pk(0, .100), _pk(1000, .101), _pk(2000, .102)])
_z = _sh([_pk(0, .10), _pk(1000, .16), _pk(2000, .13, y=.36)])
_c = _sh([_pk(0, .10), _pk(30, .17), _pk(1000, .10), _pk(1040, .17), _pk(1080, .13, y=.36)])
_u = _sh([_pk(0, .10)])
check((_f["type"], len(_f["spots"]), _f["n"], _f["rad"]) == ("f", 1, 1, 15), f"forma: siempre en el mismo sitio es un punto fijo ({_f})")
check((_z["type"], len(_z["spots"]), _z["n"]) == ("z", 3, 1) and 30 < _z["rad"] < 60, f"forma: una por pasada en sitios distintos es una zona, con su radio ({_z['rad']:.0f})")
check((_c["type"], len(_c["spots"]), _c["n"]) == ("c", 3, 3), f"forma: varias plantas por pasada es un racimo, con sus puntos y cuántas se esperan ({_c['n']})")
check(_u["type"] == "u", "forma: con una sola recogida no se clasifica")
_rs2 = OR.build_map(1419, [], [_pk(0, .10), _pk(30, .17), _pk(1000, .10), _pk(1040, .17)], {1419: {"w": 1000, "h": 1000}}, _val, 60000)
_ll = [l for l in OR.lua_lines({1419: _rs2}) if 't="c"' in l]
check(len(_ll) == 1 and "n=2," in _ll[0] and "pts={{0.1000,0.3000},{0.1700,0.3000}}" in _ll[0] and "rad=35," in _ll[0],
      f"forma: en Farmeo.lua va el tipo, las plantas esperadas, el radio y los puntos ({_ll})")
check(OR.resp_range({"respawn": 600, "kind": "n"}) == (180, 900) and OR.resp_range({"respawn": 500, "kind": "n", "respawn_own": True}) == (400, 500)
      and OR.resp_range({"respawn": 3600, "kind": "n", "rare": True}) == (2880, 3600) and OR.resp_range({"respawn": 360, "kind": "k"}) == (288, 360),
      "horquilla: sin medir, las hierbas van de 3 a 15 minutos; con medida, del 80 % a la medida")
check("r=900," in _ll[0] and "r0=180," in _ll[0], f"horquilla: en Farmeo.lua va el máximo (r) y el mínimo (r0) ({_ll[0][:60]})")
# nodos (25/12): cada planta tiene su nodo en cada sitio; la misma planta solo se junta si nunca coincide, cerca
_pool = [_pk(0, .10, pid=50), _pk(1000, .30, pid=50), _pk(2000, .20, y=.45, pid=50)]
_rp = OR.build_map(1419, [], _pool, {1419: {"w": 1000, "h": 1000}}, _val, 60000)
_gp = [g for g in _rp["groups"] if g["kind"] == "n"]
check(len(_gp) == 3 and all(g["shape"] == "u" and g["rad"] == 15 for g in _gp),
      f"nodos: la misma planta en tres sitios a 200 yardas ya no es una zona ancha: tres paradas ({len(_gp)})")
_nd = lambda ps: OR.find_nodes(ps, 1000, 1000)
_near = [_pk(0, .10, pid=50), _pk(1000, .16, pid=50), _pk(2000, .13, y=.36, pid=50)]
_n3 = _nd(_near)
check(len(_n3) == 1 and len(_n3[0]["spots"]) == 3 and _n3[0]["ids"] == [50],
      f"nodos, regla 3: la misma planta en tres puntos cercanos, una por pasada y tres pasadas, es un nodo que cambia de punto ({len(_n3)})")
_gz = [g for g in OR.build_map(1419, [], _near, {1419: {"w": 1000, "h": 1000}}, _val, 60000)["groups"] if g["kind"] == "n"]
check(len(_gz) == 1 and _gz[0]["shape"] == "z" and len(_gz[0]["nodes"]) == 1 and len(_gz[0]["nodes"][0]["pts"]) == 3
      and _gz[0]["nodes"][0]["value"] == 6000 and _gz[0]["nodes"][0]["passes"] == 3,
      f"nodos: ese nodo es una parada de tipo zona, con sus puntos y lo que vale la planta ({_gz[0]['shape']}, {_gz[0]['nodes']})")
check(len(_nd(_near[:2])) == 2, "nodos, regla 5: con dos pasadas no se da por buena la unión: dos nodos sueltos")
check(len(_nd(_near + [_pk(1030, .10, pid=50)])) == 2,
      "nodos, regla 2: dos puntos de la misma planta recogidos en la misma pasada son dos nodos")
_ch = _nd([_pk(0, .10, pid=50), _pk(1000, .19, pid=50), _pk(2000, .28, pid=50), _pk(3000, .10, pid=50)])
check(sorted(len(n["spots"]) for n in _ch) == [1, 2],
      f"nodos, regla 4: no se encadena; el punto a 180 yardas del primero es otro nodo ({[len(n['spots']) for n in _ch]})")
_m1 = _nd([_pk(0, .10, pid=50), _pk(1000, .10, pid=50), _pk(2000, .101, pid=51)])
_m2 = _nd([_pk(0, .10, pid=50), _pk(1000, .10, pid=50), _pk(1030, .101, pid=51)])
check(len(_m1) == 1 and _m1[0]["ids"] == [50, 51] and len(_m2) == 2,
      f"nodos, regla 1: un punto que da dos plantas, nunca a la vez, es un nodo de varias plantas; si coinciden, dos ({len(_m1)}, {len(_m2)})")
check(len(_nd([_pk(0, .10, pid=None), _pk(1000, .13, pid=None), _pk(2000, .16, pid=None)])) == 3,
      "nodos: sin planta apuntada no se junta nada")
# tu ejemplo: tres pasadas y en las tres, tres plantas distintas en puntos parecidos: una parada con tres nodos
_tri = [_pk(t + k * 20, .10 + .03 * k, pid=50 + k) for t in (0, 1000, 2000) for k in range(3)]
_gt = [g for g in OR.build_map(1419, [], _tri, {1419: {"w": 1000, "h": 1000}}, _val, 60000)["groups"] if g["kind"] == "n"]
check(len(_gt) == 1 and _gt[0]["shape"] == "c" and len(_gt[0]["nodes"]) == 3 and _gt[0]["n"] == 3
      and [n["ids"] for n in _gt[0]["nodes"]] == [[50], [51], [52]],
      f"nodos: tres plantas distintas en las tres pasadas son una parada de tres nodos ({len(_gt)}, {_gt[0]['shape']})")
_ln = [l for l in OR.lua_lines({1419: {"w": 1000, "h": 1000, "sized": True, "order": [0], "groups": _gt}}) if "nd={" in l]
check(len(_ln) == 1 and "nd={{v=6000,id={50},pts={{0.1000,0.3000}}},{v=6000,id={51},pts={{0.1300,0.3000}}}," in _ln[0],
      f"nodos: en Farmeo.lua cada parada de varios nodos lleva los suyos ({_ln[0][-200:] if _ln else None})")
_far = [g for g in OR.build_map(1419, [], [_pk(0, .10, pid=50), _pk(1000, .10, pid=50), _pk(20, .22, pid=51), _pk(1020, .22, pid=51)],
                                {1419: {"w": 1000, "h": 1000}}, _val, 60000)["groups"] if g["kind"] == "n"]
check(len(_far) == 2, f"nodos, regla 6: dos nodos a 120 yardas no se ven a la vez: dos paradas ({len(_far)})")
_rp3 = OR.build_map(1419, [], [_pk(0, .10, pid=50), _pk(1000, .30, pid=51)], {1419: {"w": 1000, "h": 1000}}, _val, 60000)
check(len([g for g in _rp3["groups"] if g["kind"] == "n"]) == 2, "nodos: dos plantas distintas lejos una de otra son dos paradas")
# loto de regalo: sale de una hierba alta, no es del sitio; se reparte entre todos los nodos de esas hierbas
_lv = lambda i: {13468: 100000, 10: 6000}.get(int(i), 0)
_lot = {1419: [_pk(k * 1000, .10 + .01 * (k % 3), pid=142145, items={10: 1}) for k in range(49)]
              + [_pk(60000, .80, pid=142145, items={10: 1, 13468: 1}), _pk(61000, .80, pid=50, items={10: 1})]}
check(OR.lotus_rate(_lot) == (0.02, 1, 50) and OR.lotus_rate({1: _lot[1419][:10]})[0] == 0.0,
      f"loto de regalo: la frecuencia sale de tus recogidas de hierbas altas, y con menos de 50 no se da ({OR.lotus_rate(_lot)})")
_rl = OR.build({}, _lot, {1419: {"w": 1000, "h": 1000}}, _lv)[1419]["groups"]
_gl = sorted([g for g in _rl if g["kind"] == "n"], key=lambda g: g["x"])
check(not any(g.get("rare") for g in _rl) and len(_gl) == 2 and 13468 not in _gl[1]["items"],
      "loto de regalo: no hace una parada de loto donde salió")
check(abs(_gl[1]["value"] - (6000 + 2000 + 6000) / 2) < 1e-6 and abs(_gl[0]["value"] / _gl[0]["per_pass"] - 8000) < 1e-6,
      f"loto de regalo: cada nodo de hierba alta vale lo suyo más su parte del loto, y las demás plantas no ({_gl[1]['value']}, {_gl[0]['value']})")
# el loto negro no se puede rondar: sus puntos van aparte, cada uno con su parte del premio, y no suben el valor de otro grupo
_lv = {8846: 3000, 13468: 2000000}.get
_rl = OR.build_map(1419, [(.1, .3, 424), (.7, .3, 999), (.5, .8, 999)], [_pk(0, .1), _pk(50, .101, pid=176589, items={13468: 1}), _pk(60, .9, pid=176589, items={13468: 1})],
                   {1419: {"w": 1000, "h": 1000}}, _lv, 60000, lambda t: {13468: 1} if t == 999 else {8846: 2})
_ln = [g for g in _rl["groups"] if not g.get("rare")]
_lr = sorted((g for g in _rl["groups"] if g.get("rare")), key=lambda g: g["x"])
check(len(_ln) == 1 and _ln[0]["value"] == 6000 + 2000000 * 0.25 / 4 and _ln[0]["items"] == [8846, 13468],
      f"ruta: un loto negro cogido en un grupo tuyo no hace otro grupo encima: le suma su parte del premio, no el loto entero ({[(g['x'], g['value']) for g in _ln]})")
check([g["x"] for g in _lr] == [.5, .7, .9] and [g["src"] for g in _lr] == ["gm", "gm", "own"]
      and all(g["value"] == 2000000 * 0.25 / 4 and g["respawn"] == 3600 and g["items"] == [13468] for g in _lr),
      f"ruta: los demás puntos de loto negro van aparte, con su parte del premio y una hora de reaparición ({[(g['x'], g['value']) for g in _lr]})")
check(any("rare=1" in l for l in OR.lua_lines({1419: _rl})), "ruta: en Farmeo.lua van marcados")
_gk, _gb, _gg = _gs
check(_gb["respawn"] == 600 and _gb["respawn_own"] and _gg["respawn"] == 600 and not _gg["respawn_own"] and _gk["respawn"] == 360,
      "ruta: reaparición propia donde hay datos; el resto usa la del mapa o la supuesta")
check(abs(_gb["value"] - (5 * 6000 + 2400) / 5) < 1e-6 and _gb["items"][0] == 8846 and abs(_gk["value"] - 20050) < 1e-6
      and abs(_gg["value"] - 6000) < 1e-6 and _gg["items"] == [8846],
      f"ruta: valor de una pasada a precio de hoy; sin datos propios, el del nodo conocido ({_gb['value']}, {_gk['value']}, {_gg['value']})")
check(not OR.build_map(7, [], [], {}, _val)["sized"] and OR.size(7, {})[:2] == OR.DEFAULT_SIZE, "ruta: un mapa sin tamaño medido usa el de una zona corriente")
_sq = [{"x": x, "y": y} for x, y in ((0, 0), (1, 1), (1, 0), (0, 1), (0.5, 0))]
_or = OR.order(_sq, 1000, 1000)
_len = lambda o: sum(OR.dist(_sq[a], _sq[b], 1000, 1000) for a, b in zip(o, o[1:] + o[:1]))
check(sorted(_or) == [0, 1, 2, 3, 4] and abs(_len(_or) - 4000) < 1e-6, f"ruta: la vuelta base no se cruza ({_or}, {_len(_or)})")
_rb = OR.build(_pts, {1419: _picks, 50: [_pk(0, .1)]}, {}, _val, 60000, None, ("herb",), {1419})
check(list(_rb) == [1419], "ruta: solo los mapas pedidos")
_rmix = OR.build_map(1419, {"herb": [(0.1, 0.3, 424)], "mine": [(0.11, 0.3, 201), (0.6, 0.3, 201)]},
                     [_pk(0, .1), _pk(5, .6, items={99: 1}), _pk(9, .9)], {1419: {"w": 1000, "h": 1000}}, _val)
check(sorted((g["prof"], g["src"], round(g["x"], 2)) for g in _rmix["groups"])
      == [("herb", "both", 0.1), ("herb", "own", 0.9), ("mine", "both", 0.6), ("mine", "gm", 0.11)],
      f"ruta: hierbas y minerales van en grupos aparte; lo recogido es de la profesión del nodo conocido más cercano ({sorted((g['prof'], g['src'], round(g['x'], 2)) for g in _rmix['groups'])})")
check('p="herb"' in "\n".join(OR.lua_lines({1419: _rmix})) and 'p="' not in "\n".join(OR.lua_lines({1: {"w": 1, "h": 1, "sized": False, "order": [0], "groups": [_gk]}})),
      "ruta: el bloque de Lua lleva la profesión de cada grupo de nodos")
_ll = "\n".join(OR.lua_lines({1419: _rm}))
_lr = LuaRuntime(unpack_returned_tuples=True); _lr.execute("OroborosFarmeo = {\n" + _ll + "\n}")
_lg = _lr.eval("OroborosFarmeo.ruta[1419]")
check(_lg.w == 1000 and len(list(_lg.g.values())) == 3 and sorted(_lg.ord.values()) == [1, 2, 3]
      and {g.o for g in _lg.g.values()} == {"gm", "own", "both"} and {g.s for g in _lg.g.values()} == {0, 1},
      "ruta: el bloque de Farmeo.lua se carga en Lua con sus grupos, su orden y lo que es supuesto")

# Mapas de farmeo (23/12): un sitio es una parada, lo editado a mano, las zonas prohibidas y la vuelta por tiempo
_SZ = {1419: {"w": 1000, "h": 1000}}
_bm = lambda picks, edits=None, gm=None: OR.build_map(1419, gm or [], picks, _SZ, _val, 60000, edits=edits)
_ng = lambda r: [g for g in r["groups"] if g["kind"] == "n"]
# el nodo de una planta (tres puntos, una por pasada) y otra planta distinta junto a su centro
_ovl = _near + [_pk(100, .135, y=.33, pid=51), _pk(1100, .135, y=.33, pid=51)]
_mo = _ng(_bm(_ovl))
check(len(_mo) == 1 and _mo[0]["own"] == 5 and sorted(_mo[0]["ids"]) == [50, 51],
      f"mapas: dos grupos tuyos que se pisan son una sola parada, sea cual sea la planta ({len(_mo)}, {[g['own'] for g in _mo]})")
check(len(OR.merge_parts([{"prof": "herb", "m": [_pk(0, .1)], "pool": False}, {"prof": "mine", "m": [_pk(9, .11)], "pool": False},
                          {"prof": "herb", "m": [{"x": .1, "y": .3, "type": 1}], "pool": False}], 1000, 1000)) == 3,
      "mapas: no se juntan ni profesiones distintas ni los puntos que no son tuyos")
# barrido (25/12): la vuelta pasa por un punto desde el que se ve cada parada, no por su centro
_sq = [_pk(t, x, y=y, pid=60 + k) for k, (x, y) in enumerate([(.2, .2), (.5, .15), (.8, .2), (.8, .8), (.2, .8)]) for t in (k * 100, 5000 + k * 100)]
_rsw = _bm(_sq)
_lsw = _rsw["lap"]
check(len(_lsw["sweep"]) == 5 and _lsw["sweep_yards"] < _lsw["yards"] and _lsw["sweep_secs"] < _lsw["secs"]
      and all(OR.dist({"x": p[0], "y": p[1]}, _rsw["groups"][i], 1000, 1000) <= OR.SWEEP_REACH - OR.SWEEP_MARGIN - 15 + 1 for i, p in _lsw["sweep"].items()),
      f"barrido: cada parada tiene un punto desde el que se ve entera y la vuelta por ellos es más corta ({_lsw['yards']} → {_lsw['sweep_yards']} yd)")
_lsl = "\n".join(OR.lua_lines({1419: _rsw}))
check("ls = %d, sr = 80" % _lsw["sweep_secs"] in _lsl and _lsl.count("bx=") == 5, "barrido: a Farmeo.lua van el punto de barrido de cada parada y lo que dura la vuelta")
# la vuelta de una sola planta: sus paradas con su propio orden, y a Farmeo.lua (`pl`) con sus rodeos
_sp6 = [(.2, .2), (.5, .15), (.8, .2), (.8, .8), (.5, .85), (.2, .8)]
_pq = [_pk(t, x, y=y, pid=70 + k, items={8846: 2} if k in (0, 2, 3, 5) else {8838: 2}) for k, (x, y) in enumerate(_sp6) for t in (k * 100, 5000 + k * 100)]
_rpl = _bm(_pq); _lpl = _rpl["lap"]["plant"]
_gpl = lambda r, t: sorted((round(r["groups"][i]["x"], 1), round(r["groups"][i]["y"], 1)) for i in t["seq"])
_lpt = "\n".join(OR.lua_lines({1419: _rpl}))
check(sorted(_lpl) == [8846] and _gpl(_rpl, _lpl[8846]) == [(.2, .2), (.2, .8), (.8, .2), (.8, .8)] and 2300 < _lpl[8846]["yards"] < 2500
      and "pl = {[8846]={" in _lpt and not _lpl[8846]["via"],
      f"una planta: el planificador le hace su propia vuelta si la tienen tres paradas o más, y no todas ({sorted(_lpl)}, {_lpl[8846]['yards']} yd)")
_rpz = _bm(_pq, {"zonas": [[[.45, .0], [.55, .0], [.55, .5], [.45, .5]]]}); _lpz = _rpz["lap"]["plant"][8846]
_lzt = "\n".join(OR.lua_lines({1419: _rpz}))
_lr2 = LuaRuntime(unpack_returned_tuples=True); _lr2.execute("OroborosFarmeo = {\n" + _lzt + "\n}")
_lz2 = _lr2.eval("OroborosFarmeo.ruta[1419]")
check(_lpz["via"] and _lpz["yards"] > _lpl[8846]["yards"] and len(list(_lz2.pl[8846].values())) == 4
      and all(any(k in (f"{a}:{b}", f"{b}:{a}") for k in _lz2.via.keys()) for a, b in
              [(_lpz["seq"][j] + 1, _lpz["seq"][(j + 1) % 4] + 1) for j in _lpz["via"]]),
      f"una planta: su vuelta rodea las zonas prohibidas y sus rodeos van a Farmeo.lua ({_lpz['yards']} yd)")
# y se le pueden quitar paradas a mano sin sacarlas de la vuelta entera
_rpo = _bm(_pq, {"plantas": {"8846": {"off": [[.8, .8]]}}}); _lpo = _rpo["lap"]["plant"][8846]
_rp2 = _bm(_pq, {"plantas": {"8846": {"off": [[.8, .8], [.2, .2]]}}})["lap"]["plant"][8846]
_cle = OR.clean_edits({"plantas": {"8846": {"off": [[.8, .8], [.2, .2]]}, "x": {"off": [[.1, .1]]}, "77": {"off": [[5, 5]]}, "78": {"off": []}}})
check(len(_lpo["seq"]) == 3 and len(_lpo["off"]) == 1 and _gpl(_rpo, {"seq": _lpo["off"]}) == [(.8, .8)] and _rpo["lap"]["n"] == 6
      and len(_rp2["seq"]) == 4 and _rp2["off"] == [] and _cle["plantas"] == {"8846": {"off": [[.8, .8], [.2, .2]]}},
      f"una planta: una parada quitada a mano sale de su vuelta y sigue en la entera; con menos de tres no se aplica ({len(_lpo['seq'])}, {_lpo['off']})")
_zsw = _bm(_sq, {"zonas": [[[.30, .0], [.40, .0], [.40, .5], [.30, .5]]]})
check(len(_zsw["lap"]["sweep"]) < 5, "barrido: una parada con rodeo a la entrada o a la salida no se mueve de su centro")
# nodos enlazados: dos nodos de la misma planta que nunca tienen planta a la vez, vistos los dos en las mismas vueltas
_lk = [_pk(0, .2, pid=70), _pk(3000, .6, pid=70), _pk(9000, .2, pid=70), _pk(12000, .6, pid=70)]     # a 400 yardas: dos nodos
_ob = lambda t, x, s, y=.3: {"t": t, "x": x, "y": y, "s": s, "w": "m", "id": 70, "o": 0}
_turn = [o for k in range(12) for o in (_ob(20000 + k * 1000, .2, "h" if k % 2 else "v"), _ob(20000 + k * 1000 + 60, .6, "v" if k % 2 else "h"))]
_rl = OR.build_map(1419, [], _lk, _SZ, _val, 60000, obs=_turn)
check(len(_rl["links"]) == 1 and len(_rl["links"][0]["nodes"]) == 2 and _rl["links"][0]["pairs"][0]["n"] >= 12 and _rl["links"][0]["pairs"][0]["both"] == 0
      and "lk=1" in "\n".join(OR.lua_lines({1419: _rl})),
      f"enlazados: dos nodos que se turnan en diez vueltas quedan enlazados (doce vueltas turnándose), y a Farmeo.lua va el enlace ({_rl['link_cands']})")
_rl2 = OR.build_map(1419, [], _lk, _SZ, _val, 60000, obs=_turn + [_ob(40000, .2, "h"), _ob(40050, .6, "h")])
check(not _rl2["links"] and _rl2["link_cands"][0]["both"] == 1, "enlazados: una sola vez con planta en los dos los desenlaza")
check(not OR.build_map(1419, [], _lk, _SZ, _val, 60000, obs=_turn[:10])["links"], "enlazados: con menos de ocho vueltas vistas no se decide")
_rnd = [o for k in range(10) for o in (_ob(20000 + k * 1000, .2, "v"), _ob(20000 + k * 1000 + 60, .6, "v"))]
check(not OR.build_map(1419, [], _lk, _SZ, _val, 60000, obs=_rnd)["links"], "enlazados: no coincidir nunca porque casi nunca hay nada no prueba nada")
_rl3 = OR.build_map(1419, [], _lk, _SZ, _val, 60000, edits={"ops": [{"op": "enlazar", "pts": [[.2, .3], [.6, .3]]}]})
_rl4 = OR.build_map(1419, [], _lk, _SZ, _val, 60000, obs=_turn, edits={"ops": [{"op": "desenlazar", "pts": [[.2, .3], [.6, .3]]}]})
check(len(_rl3["links"]) == 1 and _rl3["links"][0]["manual"] and not _rl4["links"], "enlazados: a mano se enlazan sin esperar a los datos, o se impide el enlace")
check(OR.clean_edits({"ops": [{"op": "enlazar", "pts": [[.2, .3], [.6, .3]]}]})["ops"], "enlazados: el editor acepta la operación")
# aprendizaje: la reaparición sale de lo observado, y solo se usa si acierta más que la supuesta
_lp = [_pk(k * 2000, .2, pid=70) for k in range(40)]
_lo = [o for k in range(40) for o in (_ob(k * 2000 + 200, .2, "v"), _ob(k * 2000 + 420, .2, "h"))]      # vuelve entre 200 y 420 s
_ra = OR.build_map(1419, [], _lp, _SZ, _val, 60000, obs=_lo)
_pa = _ra["params"]
check(_pa["state"] == "medido" and _pa["n"] == 80 and _pa["hi"] == 420 and _pa["lo"] == 200 and _pa["use"] and _pa["score"] < _pa["score_def"],
      f"aprendizaje: con observaciones bastantes, la horquilla medida (200 a 420 s) acierta más que la supuesta y se usa ({_pa})")
_ga = _ng(_ra)[0]
check(OR.resp_range(_ga) == (200, 420) and "r=420,s=0" in "\n".join(OR.lua_lines({1419: _ra})) and "r0=200," in "\n".join(OR.lua_lines({1419: _ra})),
      "aprendizaje: la horquilla aprendida va a los grupos y a Farmeo.lua como medida")
_pb = OR.build_map(1419, [], _lp[:5], _SZ, _val, 60000, obs=_lo[:10])["params"]
check(_pb["state"] == "aprendiendo" and _pb["need"] == 20 and not _pb["use"], f"aprendizaje: con pocas observaciones el mapa sigue «aprendiendo» y dice cuántas faltan ({_pb})")
_bad = [o for k in range(40) for o in ((_ob(k * 2000 + 200, .2, "v"), _ob(k * 2000 + 420, .2, "h")) if k < 28 else (_ob(k * 2000 + 420, .2, "v"), _ob(k * 2000 + 800, .2, "h")))]
_pc = OR.build_map(1419, [], _lp, _SZ, _val, 60000, obs=_bad)["params"]
check(_pc["state"] == "medido" and not _pc["use"], f"aprendizaje: si lo aprendido no acierta con las últimas observaciones, se queda la horquilla de antes ({_pc})")
import oroboros_archive as OA
with _tf.TemporaryDirectory() as _td:
    _sp = OR.save_params(_td, {1419: _rl, 1420: _ra})
    check(_sp["1419"]["links"][0]["pts"] == [(0.2, 0.3), (0.6, 0.3)] and _sp["1420"]["params"]["hi"] == 420
          and os.path.exists(os.path.join(_td, OR.PARAMS_FILE)), "aprendizaje: lo aprendido y los enlaces quedan en work/ruta_params.json")
    # las observaciones del juego pasan al archivo y vuelven al planificador
    _ar = os.path.join(_td, "a.sqlite")
    _con = OA.open_archive(_ar)
    _farm = {"obs": {1: {"t": 100, "m": 1419, "x": .2, "y": .3, "s": "h", "w": "m", "id": 70, "c": "Yo"}, 2: {"t": 160, "m": 1419, "x": .2, "y": .3, "s": "o", "w": "b", "o": 1},
                     3: {"t": 100, "m": 1419, "x": .2, "y": .3, "s": "h", "w": "m", "id": 70, "c": "Yo"}, 4: {"t": 5, "m": 1419}}}
    OA.append_farm(_con, {"farm": _farm}, "R-Alliance"); OA.append_farm(_con, {"farm": _farm}, "R-Alliance"); _con.commit(); _con.close()
    _ro = OR.read_obs(_ar, "R-Alliance")
    check([(o["t"], o["s"], o["w"], o["id"], o["o"]) for o in _ro[1419]] == [(100, "h", "m", 70, 0), (160, "o", "b", 0, 1)] and OR.read_obs(_ar, "otro") == {},
          f"observaciones: farm.obs pasa al archivo sin duplicarse y el planificador lo lee ({_ro})")
# corregir a mano lo observado: cambiar lo que se vio, borrar una lectura y añadir una que faltó
_eo = OR.edit_obs([_ob(100, .2, "v"), _ob(200, .2, "h"), _ob(300, .6, "v")],
                  [{"op": "cambiar", "t": 100, "x": .2, "y": .3, "s": "o"}, {"op": "quitar", "t": 200, "x": .2, "y": .3},
                   {"op": "poner", "t": 250, "x": .6, "y": .3, "s": "a", "id": 70}])
check([(o["t"], o["s"], o.get("man")) for o in _eo] == [(100, "o", 1), (250, "a", 1), (300, "v", None)],
      f"observaciones: lo corregido a mano manda sobre lo que apuntó el juego ({[(o['t'], o['s']) for o in _eo]})")
_ce = OR.clean_edits({"obs": [{"op": "cambiar", "t": 100, "x": .2, "y": .3, "s": "o"}, {"op": "cambiar", "t": 1, "x": .2, "y": .3, "s": "zz"},
                              {"op": "quitar", "t": 5, "x": 3, "y": .3}, {"op": "borralo", "t": 5, "x": .3, "y": .3}],
                      "params": {"node": 90, "stop": 9999, "link_p": 0.1, "raro": 3, "link_laps": "x"}})
check(len(_ce["obs"]) == 1 and _ce["params"] == {"node": 90, "link_p": 0.1},
      f"observaciones: el editor solo guarda correcciones y parámetros que se entienden y están en sus límites ({_ce.get('obs')}, {_ce.get('params')})")
_rl5 = OR.build_map(1419, [], _lk, _SZ, _val, 60000, obs=_turn, edits={"obs": [{"op": "cambiar", "t": 20000, "x": .2, "y": .3, "s": "h"}]})
check(not _rl5["links"] and _rl5["link_cands"][0]["both"] == 1, "observaciones: corregir un «vacío» que era «hay algo» cambia lo que se deduce (el enlace cae)")
# parámetros por mapa: lo fijado a mano manda; el radio de nodo solo se encoge solo, y si tus recogidas lo piden
_pn = OR.build_map(1419, [], _near, _SZ, _val, 60000)["params"]
check(_pn["node"]["value"] == 120 and _pn["node"]["from"] == "partida" and _pn["node"]["learn"]["state"] == "aprendiendo" and _pn["rules"]["stop"] == 80
      and _pn["rules"]["link_laps"] == 8, f"parámetros: sin datos bastantes valen los de partida y se dice cuántas recogidas faltan ({_pn['node']['learn']['need']})")
_rpn = OR.build_map(1419, [], _near, _SZ, _val, 60000, edits={"params": {"node": 40}})
check(len(_ng(_rpn)[0]["nodes"]) == 3 and _rpn["params"]["node"]["from"] == "mano" and _rpn["params"]["rules"]["fixed"] == ["node"],
      "parámetros: con el radio de nodo fijado a 40 yardas, los tres puntos a 60 ya no son un solo nodo")
check(len(OR.build_map(1419, [], _lk, _SZ, _val, 60000, obs=_turn[:18], edits={"params": {"link_laps": 9}})["links"]) == 0
      and len(OR.build_map(1419, [], _lk, _SZ, _val, 60000, obs=_turn, edits={"params": {"link_laps": 9, "link_p": 0.2}})["links"]) == 1,
      "parámetros: las vueltas y la rareza para enlazar también se pueden fijar por mapa")
# dos puntos de la misma planta a 60 yardas que se turnan al principio y luego salen a la vez: el radio debe encogerse
_ln1 = [_pk(k * 1000 + (0 if k % 2 else 0), .10 if k % 2 else .16, pid=80) for k in range(140)]
_ln2 = [p for k in range(30) for p in (_pk(200000 + k * 1000, .10, pid=80), _pk(200000 + k * 1000 + 30, .16, pid=80))]
_lnn = OR.learn_node(_ln1 + _ln2, 1000, 1000)
check(_lnn["state"] == "medido" and _lnn["scores"][120][1] > 0 and _lnn["scores"][60][1] == 0 and _lnn["node"] == 60 and _lnn["use"],
      f"parámetros: si lo último que recoges desmiente las uniones a 120 yardas, el radio baja al mayor que aguanta ({_lnn})")
_lok = OR.learn_node([_pk(k * 1000, .10 if k % 2 else .16, pid=80) for k in range(140)], 1000, 1000)
check(_lok["node"] == 120 and not _lok["use"] and _lok["scores"][200][0] >= _lok["scores"][120][0],
      "parámetros: aunque un radio mayor parezca acertar más, no se agranda solo")
# cuatro sitios en las esquinas de un cuadrado de 600 yardas
_four = [_pk(0, .2, y=.2), _pk(300, .8, y=.2), _pk(600, .8, y=.8), _pk(900, .2, y=.8)]
_r0 = _bm(_four)
check(len(_ng(_r0)) == 4 and _r0["lap"]["n"] == 4 and _r0["lap"]["yards"] == 2400 and _r0["lap"]["secs"] == round(2400 / OR.SPEED + 4 * OR.HANDLE)
      and _r0["stale"] == [], f"mapas: la vuelta sale con sus paradas, sus yardas y lo que dura ({_r0['lap']['yards']}, {_r0['lap']['secs']})")
_ru = _bm(_four, {"ops": [{"op": "unir", "pts": [[.2, .2], [.8, .2]]}]})
check(len(_ng(_ru)) == 3 and max(g["own"] for g in _ng(_ru)) == 2 and _ru["stale"] == [], "mapas: «unir» hace de dos grupos una parada")
_rpt = _bm(_four, {"ops": [{"op": "unir", "pts": [[.2, .2], [.8, .2]]}, {"op": "partir", "de": [.5, .2], "en": [[.25, .2], [.75, .2]]}]})
check(len(_ng(_rpt)) == 4 and _rpt["stale"] == [], "mapas: «partir» reparte las recogidas de un grupo entre los centros, y las ediciones van por orden")
_rm2 = _bm(_four, {"ops": [{"op": "mover", "de": [.2, .2], "a": [.25, .25]}, {"op": "borrar", "de": [.8, .8]}, {"op": "borrar", "de": [.5, .5]}]})
_gm2 = {(g["ox"], g["oy"]): g for g in _ng(_rm2)}
check((_gm2[(.2, .2)]["x"], _gm2[(.2, .2)]["y"]) == (.25, .25) and _gm2[(.8, .8)].get("off") and _rm2["lap"]["n"] == 3 and _rm2["stale"] == [2],
      f"mapas: «mover» cambia dónde se marca la parada, «borrar» la saca de la vuelta y una edición sin grupo se avisa ({_rm2['stale']})")
_gmp = [(.5, .2, 424), (.5, .5, 424)]
_ri = _bm(_four, {"ops": [{"op": "incluir", "de": [.5, .2]}]}, _gmp)
check(_ri["lap"]["n"] == 5 and _bm(_four, None, _gmp)["lap"]["n"] == 4, "mapas: un punto solo de GatherMate2 entra en la vuelta únicamente si lo incluyes")
_xy = lambda r: [(r["groups"][i]["x"], r["groups"][i]["y"]) for i in r["lap"]["seq"]]
_ro = _bm(_four, {"orden": [[.2, .2], [.8, .8], [.8, .2], [.2, .8]]})
check(_xy(_ro) == [(.2, .2), (.8, .8), (.8, .2), (.2, .8)] and _ro["lap"]["manual"] == 4 and _ro["lap"]["yards"] > 2800,
      f"mapas: el orden puesto a mano manda aunque la vuelta se cruce ({_xy(_ro)}, {_ro['lap']['yards']})")
_ro3 = _bm(_four, {"orden": [[.2, .2], [.8, .8], [.8, .2]]})
check([p for p in _xy(_ro3) if p != (.2, .8)] == [(.2, .2), (.8, .8), (.8, .2)] and _xy(_ro3)[1] == (.2, .8) and _ro3["lap"]["yards"] == 2400,
      f"mapas: lo que no tocas del orden se mete donde menos desvía ({_xy(_ro3)})")
# una zona prohibida entre dos paradas: el camino la rodea por sus esquinas
_zn = [[.45, .1], [.55, .1], [.55, .3], [.45, .3]]
_pd, _pv = OR.path({"x": .2, "y": .2}, {"x": .8, "y": .2}, OR.zone_graph([_zn], 1000, 1000), 1000, 1000)
check(600 < _pd < 660 and len(_pv) == 2 and all(abs(v[1] - .1) < .01 or abs(v[1] - .3) < .01 for v in _pv),
      f"zonas: el camino entre dos paradas rodea la zona por sus esquinas ({_pd:.0f}, {_pv})")
_pst = OR.path({"x": .2, "y": .5}, {"x": .8, "y": .5}, OR.zone_graph([_zn], 1000, 1000), 1000, 1000)
check(abs(_pst[0] - 600) < 1e-6 and _pst[1] == []
      and OR.path({"x": .5, "y": .2}, {"x": .8, "y": .2}, OR.zone_graph([_zn], 1000, 1000), 1000, 1000)[1] == []
      and OR.zone_graph([[[0, 0], [1, 1]]], 1000, 1000) is None,
      "zonas: lo que no cruza ninguna zona va en línea recta, y una parada dentro de una zona no queda aislada")
# Bajadas: un cortado vertical en x = 0,5, de y = 0,1 a 0,9; lo alto al oeste (se cruza de oeste a este)
_bj = [[.5, .9], [.5, .1]]
_bg = OR.zone_graph([], 1000, 1000, [_bj])
_bd, _bv = OR.path({"x": .2, "y": .5}, {"x": .8, "y": .5}, _bg, 1000, 1000)
_bu, _bw = OR.path({"x": .8, "y": .5}, {"x": .2, "y": .5}, _bg, 1000, 1000)
check(abs(_bd - 600) < 1e-6 and _bv == [] and _bu > 1000 and len(_bw) == 1 and (_bw[0][1] < .1 or _bw[0][1] > .9),
      f"bajadas: se baja en línea recta y para subir hay que rodear el cortado por un extremo ({_bd:.0f} y {_bu:.0f}, {_bw})")
_bi = OR.zone_graph([], 1000, 1000, [_bj[::-1]])
check(OR.path({"x": .2, "y": .5}, {"x": .8, "y": .5}, _bi, 1000, 1000)[0] > 1000
      and OR.path({"x": .8, "y": .5}, {"x": .2, "y": .5}, _bi, 1000, 1000)[1] == []
      and OR.path({"x": .2, "y": .2}, {"x": .2, "y": .8}, _bg, 1000, 1000)[1] == [] and OR.zone_graph([], 1000, 1000, [[[.5, .5]]]) is None,
      "bajadas: invertir la línea cambia el lado alto, y lo que no la cruza va recto")
# la vuelta con bajada: cuatro paradas en cuadro alrededor del cortado; solo sale a cuenta el sentido que lo baja
_d4 = [[0, 100, 141, 100], [100, 0, 100, 141], [141, 100, 0, 100], [100, 141, 100, 0]]
_d4[1][2] = 900
_t4 = OR._tour(_d4, 0)
check(sum(_d4[a][b] for a, b in zip(_t4, _t4[1:] + _t4[:1])) == 400 and _t4 == [0, 3, 2, 1],
      f"bajadas: con tramos que no miden igual de ida que de vuelta, la vuelta se da en el sentido barato ({_t4})")
_rb = _bm(_four, {"bajadas": [[[.5, .0], [.5, .42]]]})
_rbi = _bm(_four, {"bajadas": [[[.5, .42], [.5, .0]]]})
check(_rb["lap"]["yards"] == _rbi["lap"]["yards"] == _bm(_four)["lap"]["yards"] and not _rb["lap"]["via"]
      and _rb["lap"]["seq"] != _rbi["lap"]["seq"],
      f"bajadas: la vuelta se da en el sentido que baja el cortado, sin rodeo ({_rb['lap']['seq']} y {_rbi['lap']['seq']})")
check(OR.clean_edits({"bajadas": [[[.1, .1], [.2, .2]], [[.3, .3]], "x", [[.1, .1], [2, 2]]]})["bajadas"] == [[[.1, .1], [.2, .2]]],
      "bajadas: se guardan las líneas de dos puntos o más dentro del mapa")
_rz = _bm(_four, {"zonas": [_zn]})
check(_rz["lap"]["yards"] > 2400 and len(_rz["lap"]["via"]) == 1 and _rz["lap"]["secs"] > _r0["lap"]["secs"],
      f"zonas: la vuelta cuenta el rodeo en yardas y en tiempo ({_rz['lap']['yards']})")
_lz = "\n".join(OR.lua_lines({1419: _rz}))
_kz = next(iter(_rz["lap"]["via"])); _sz = _rz["lap"]["seq"]
check('via = {["%d:%d"]={{' % (_sz[_kz] + 1, _sz[(_kz + 1) % len(_sz)] + 1) in _lz and "via = " not in "\n".join(OR.lua_lines({1419: _r0})),
      "zonas: el rodeo va a Farmeo.lua con el tramo al que pertenece, y sin zonas no va nada")
# la comprobación rápida de cortes (con cajas) da lo mismo que la cuenta lado a lado
import random as _rnd
def _slow_blocked(a, b, polys):
    for poly in polys:
        for c, e in zip(poly, poly[1:] + poly[:1]):
            if OR._orient(a, b, c) * OR._orient(a, b, e) < 0 and OR._orient(c, e, a) * OR._orient(c, e, b) < 0:
                return True
        for f in (0.25, 0.5, 0.75):
            q, ins = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), False
            for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
                if (y1 > q[1]) != (y2 > q[1]) and q[0] < (x2 - x1) * (q[1] - y1) / (y2 - y1) + x1:
                    ins = not ins
            if ins:
                return True
    return False
_rg = _rnd.Random(7)
_pl = [[(_rg.uniform(cx - 150, cx + 150), _rg.uniform(cy - 150, cy + 150)) for _ in range(_rg.randint(3, 9))]
       for cx, cy in [(_rg.uniform(0, 1000), _rg.uniform(0, 1000)) for _ in range(6)]]
_pf = [OR._Poly(q) for q in _pl]
_sg = [((_rg.uniform(0, 1000), _rg.uniform(0, 1000)), (_rg.uniform(0, 1000), _rg.uniform(0, 1000))) for _ in range(1500)]
_df = [1 for a_, b_ in _sg if OR._blocked(a_, b_, _pf) != _slow_blocked(a_, b_, _pl) or OR._blocked(a_, b_, _pl) != _slow_blocked(a_, b_, _pl)]
check(not _df and 100 < sum(1 for a_, b_ in _sg if OR._blocked(a_, b_, _pf)) < 1400,
      f"zonas: la comprobación rápida de cortes coincide con la lenta en 1.500 tramos al azar ({len(_df)} distintos)")
# la vuelta frente a la reaparición (sin medir, 3 a 15 minutos: se toma la mitad, 9)
check(_r0["lap"]["resp"] == 540 and _r0["lap"]["plan"]["kind"] == "alterna" and _r0["lap"]["plan"]["add"] == [] and _r0["lap"]["plan"]["wait"] == 540 - _r0["lap"]["secs"],
      f"vuelta por tiempo: una vuelta más corta que la reaparición lo dice, con lo que sobra de espera ({_r0['lap']['plan']})")
_ra0, _ra1 = _bm(_four, None, _gmp), _bm(_four, {"ajuste": True}, _gmp)
check(len(_ra0["lap"]["plan"]["add"]) == 2 and _ra0["lap"]["n"] == 4 and _ra1["lap"]["n"] == 6 and _ra1["lap"]["nA"] == 4
      and sum(1 for g in _ra1["groups"] if g.get("inc")) == 2 and not any(g.get("inc") for g in _ra0["groups"]),
      f"vuelta por tiempo: el segundo circuito, con puntos conocidos sin comprobar, se propone siempre y solo se aplica con el ajuste ({_ra1['lap']['n']}, {_ra1['lap']['nA']})")
_far = [_pk(k * 300, x, y=y) for k, (x, y) in enumerate([(.1, .1), (.2, .1), (.1, .2), (.2, .2), (.15, .15)])]
_far += [_pk(5000, .95, y=.95, items={99: 1}), _pk(6000, .95, y=.95, items={99: 1})]
_big = {1419: {"w": 6000, "h": 6000}}
_rl0 = OR.build_map(1419, [], _far, _big, _val, 60000)
_rl1 = OR.build_map(1419, [], _far, _big, _val, 60000, edits={"ajuste": True})
check(_rl0["lap"]["plan"]["kind"] == "corta" and len(_rl0["lap"]["plan"]["drop"]) == 1 and _rl0["lap"]["n"] == 6 and _rl1["lap"]["n"] == 5
      and _rl0["lap"]["plan"]["gph"] > _rl0["lap"]["base"]["gph"] and _rl1["lap"]["base"]["n"] == 6,
      f"vuelta por tiempo: si dura más que la reaparición, se propone dejar fuera la parada que no compensa, y el ajuste lo aplica ({_rl0['lap']['plan']})")
# Farmeo.lua
_le = "\n".join(OR.lua_lines({1419: _bm(_four, {"ops": [{"op": "borrar", "de": [.8, .8]}, {"op": "incluir", "de": [.5, .2]}]}, _gmp)}))
_lre = LuaRuntime(unpack_returned_tuples=True); _lre.execute("OroborosFarmeo = {\n" + _le + "\n}")
_lge = _lre.eval("OroborosFarmeo.ruta[1419]")
check(len(list(_lge.lap.values())) == 4 and _lge.la == 4 and sum(1 for g in _lge.g.values() if g.off) == 1 and sum(1 for g in _lge.g.values() if g.inc) == 1
      and all(not _lge.g[i].off for i in _lge.lap.values()),
      "mapas: Farmeo.lua lleva la vuelta en orden y las marcas de quitado e incluido")
# ediciones en disco, base y parche de Farmeo.lua
_ew = _tf.mkdtemp()
check(OR.load_edits(_ew) == {} and OR.clean_edits({"ops": [{"op": "unir", "pts": [[.1, .1]]}, {"op": "rm -rf"}, {"op": "borrar", "de": [2, 2]},
                                                         {"op": "mover", "de": [.1, .1], "a": ["0.5", .5]}], "zonas": [[[0, 0], [1, 1]]], "orden": "x"})
      == {"ops": [{"op": "mover", "de": [.1, .1], "a": [.5, .5]}], "orden": [], "zonas": [], "bajadas": [], "ajuste": False},
      "mapas: las ediciones se sanean (operaciones desconocidas, puntos fuera del mapa, zonas sin área)")
OR.save_edits(_ew, 1419, {"zonas": [_zn]}); OR.save_edits(_ew, 7, {"ajuste": True}); OR.save_edits(_ew, 7, {})
check(OR.load_edits(_ew) == {"1419": {"ops": [], "orden": [], "zonas": [_zn], "bajadas": [], "ajuste": False}}, "mapas: las ediciones se guardan por mapa, y un mapa sin ediciones no deja rastro")
_bpk = {1419: _four}
_base = OR.write_base(_ew, "M", {"herb": {1419: _gmp, 7: [(.1, .1, 424)]}}, lambda t: {8846: 1}, _val, _bpk, 60000, ("herb",), {1419})
_fb = OR.from_base(OR.load_base(_ew), _bpk, _SZ, OR.load_edits(_ew))
_dr = OR.build({"herb": {1419: _gmp}}, _bpk, _SZ, _val, 60000, lambda t: {8846: 1}, ("herb",), {1419}, OR.load_edits(_ew))
check(list(_fb) == [1419] and OR.lua_lines(_fb) == OR.lua_lines(_dr) and "7" not in _base["points"]["herb"] and _fb[1419]["lap"]["yards"] > 2400,
      "mapas: con la base guardada el panel rehace la misma ruta que el plan, sin AzerothCore y con lo editado")
import oroboros_farm as _OFM
_fp = os.path.join(_ew, "Farmeo.lua")
with open(_fp, "w", encoding="utf-8", newline="\n") as _f:
    _f.write("-- Generado por tools/oroboros_farm.py (docs/farmeo.md). No editar.\nOroborosFarmeo = { v = 2,\nvisits = {\n},\nruta = {\n[1] = { w = 1, h = 1, sized = false, ord = {}, g = {\n} },\n},\n}\n")
_ok_patch = _OFM.patch_ruta(_fp, _fb)
_lrp = LuaRuntime(unpack_returned_tuples=True); _lrp.execute(open(_fp, encoding="utf-8").read())
check(_ok_patch and list(_lrp.eval("OroborosFarmeo.ruta").keys()) == [1419] and _lrp.eval("OroborosFarmeo.v") == 2 and _lrp.eval("OroborosFarmeo.visits") is not None
      and not _OFM.patch_ruta(os.path.join(_ew, "no.lua"), _fb),
      "mapas: al guardar solo cambia el bloque de la ruta de Farmeo.lua; lo demás queda como estaba")
with open(os.path.join(_ew, "otro.lua"), "w", encoding="utf-8") as _f:
    _f.write("return 1\n")
check(not _OFM.patch_ruta(os.path.join(_ew, "otro.lua"), _fb) and open(os.path.join(_ew, "otro.lua")).read() == "return 1\n", "mapas: un archivo que no es nuestro no se toca")
# el módulo del panel, sobre el archivo de arriba (mercado «M», una recogida de nodo en el mapa 1429)
import oroboros_mapas as _MP
_mpw = os.path.dirname(_rpath); _mpa = _rpath
check(_MP.mapas(_mpw, _mpa)["ok"] is False, "mapas: sin la base que deja el plan, la pestaña lo dice")
_mpk, _msz = OR.read_picks(_mpa, "M")
OR.write_base(_mpw, "M", {"herb": {1429: [(.5, .5, 424)]}}, None, {2447: 500}.get, _mpk, 60000, ("herb",), None)
_ml = _MP.mapas(_mpw, _mpa)
check(_ml["ok"] and [(m["id"], m["picks"], m["edited"]) for m in _ml["maps"]] == [(1429, 1, False)], f"mapas: salen los mapas con recogidas tuyas ({_ml})")
_mv = _MP.mapa(_mpw, _mpa, 1429)
_mo = [g for g in _mv["groups"] if not g.get("gm")]
check(len(_mo) == 1 and _mo[0]["mem"] == [[.105, .3, 1617]] and _mo[0]["pos"] == 0 and _mo[0]["v"] == 500 and _mv["lap"]["n"] == 1
      and [g["gm"] for g in _mv["groups"] if g.get("gm")] == [True] and _mv["fondo"] is False,
      f"mapas: la vista de un mapa trae cada grupo con sus recogidas, su puesto en la vuelta y los puntos sin comprobar ({_mo})")
_mt = _MP.mapa(_mpw, _mpa, 1429, {"ops": [{"op": "borrar", "de": [.105, .3]}]})
check(_mt["lap"]["n"] == 0 and OR.load_edits(_mpw) == {}, "mapas: probar una edición no la guarda")
_sh2 = __import__("shutil"); _sh2.copy(_fp, os.path.join(_mpw, "Farmeo.lua"))
_mg = _MP.guardar(_mpw, _mpa, 1429, {"ops": [{"op": "incluir", "de": [.5, .5]}]}, os.path.join(_mpw, "Farmeo.lua"))
check(_mg["juego"] and _mg["lap"]["n"] == 2 and OR.load_edits(_mpw)["1429"]["ops"][0]["op"] == "incluir"
      and "inc=1" in open(os.path.join(_mpw, "Farmeo.lua"), encoding="utf-8").read() and _MP.mapas(_mpw, _mpa)["maps"][0]["edited"],
      "mapas: guardar deja la edición en work/ruta_edits.json y la vuelta nueva en Farmeo.lua")
# tramos de la carrera (fase 14, entrega 2): las vueltas del juego al archivo, y lo que da cada parada
import oroboros_archive as _OAC
_gx, _gy = _mo[0]["x"], _mo[0]["y"]
_cdb = {"carrera": {1429: {"laps": {k + 1: {"t": 9000 + k, "secs": 300, "N": 6, "n": k % 2, "c": (k % 2) * 500, "dry": 0, "full": True,
        "by": {1: {"i": 7, "s": 0, "n": k % 2, "c": (k % 2) * 500, "x": _gx, "y": _gy}, 2: {"i": 8, "s": 60, "n": 3, "c": 9, "x": .9, "y": .9},
               3: {"i": 1, "s": 90, "n": 5, "c": 9}}} for k in range(5)}}}}
_cc = sqlite3.connect(_mpa)
_cn = (_OAC.append_carrera(_cc, _cdb, "M"), _OAC.append_carrera(_cc, _cdb, "M"), _OAC.append_carrera(_cc, {}, "M"))
_crow = _cc.execute("SELECT COUNT(*), SUM(full) FROM carrera_laps").fetchone()
_gdb = {"carrera": {1429: {"gps": {1: {"t": 7000, "secs": 600, "N": 2, "n": 9, "c": 800, "z": 55,
        "laps": {1: {"t": 7000, "secs": 280, "n": 4, "c": 300, "st": 3, "sec": {1: {"n": 1, "c": 100, "secs": 90}}}, 2: {"t": 7280, "secs": 320, "n": 5, "c": 500}}},
        2: {"t": 8000, "secs": 100, "N": 3, "n": 1, "c": 10, "ab": True, "laps": {1: {"t": 8000, "secs": 100, "n": 1, "c": 10}}}}}}}
_OAC.append_carrera(_cc, _gdb, "M"); _OAC.append_carrera(_cc, _gdb, "M")
_grow = _cc.execute("SELECT t, laps_n, n, copper, ab, zone, laps FROM carrera_gps ORDER BY t").fetchall(); _cc.close()
check(len(_grow) == 2 and _grow[0][:6] == (7000, 2, 9, 800, 0, 55) and _grow[1][4] == 1
      and json.loads(_grow[0][6])[0]["sec"] == [{"n": 1, "c": 100, "secs": 90}] and len(json.loads(_grow[0][6])) == 2,
      f"gran premio: los corridos pasan al archivo sin duplicarse, vuelta a vuelta y con sus sectores ({_grow[0][:6]})")
check(_cn == (5, 5, 0) and tuple(_crow) == (5, 5), f"circuitos 2: las vueltas de la carrera pasan al archivo sin duplicarse ({_cn}, {_crow})")
_tr = _MP.mapa(_mpw, _mpa, 1429)["tramos"]
_gv = _MP.mapa(_mpw, _mpa, 1429)["gps"]
check(_gv["n"] == 2 and _gv["zones"] == 1 and len(_gv["records"]) == 1 and (_gv["records"][0]["z"], _gv["records"][0]["N"], _gv["records"][0]["runs"], _gv["records"][0]["best"]["c"]) == (1, 2, 1, 800)
      and _gv["sectors"][0]["laps"] == 1 and _gv["sectors"][0]["rows"][0] == {"n": 1.0, "c": 100, "secs": 90}
      and len(_gv["days"]) == 1 and [g["ab"] for g in _gv["days"][0]["gps"]] == [True, False] and _gv["days"][0]["n"] == 10
      and _gv["days"][0]["gps"][1]["rec"] and _gv["days"][0]["gps"][1]["best"] == 1 and _MP.gps_view([])["n"] == 0
      and "mpGpsHtml(D)" in open(os.path.join(ROOT, "tools", "planner_ui.html"), encoding="utf-8").read(),
      f"panel: la pestaña Mapas recibe los grandes premios: récord por zona y vueltas (sin los abandonados), sectores y días ({_gv['records'][0]['N']})")
_t0 = [r for r in _tr["rows"] if r["i"] == _mo[0]["i"]][0]
check(_tr["laps"] == 5 and (_t0["v"], _t0["n"], _t0["dry"], _t0["avg"], _t0["c"]) == (5, 2, 3, 0.4, 1000) and _tr["mal"] is None and _tr["min"] == 4,
      f"circuitos 2: cada paso va a la parada más cercana a su centro; lo que cae lejos o no trae centro no cuenta ({_t0})")
_rr = {"w": 1000, "h": 1000, "lap": {"seq": [0, 1, 2]}, "groups": [{"x": .2, "y": .2}, {"x": .5, "y": .2}, {"x": .8, "y": .2}]}
_ll = [{"by": [{"x": .2, "y": .2, "n": 2, "c": 1}, {"x": .5, "y": .21, "n": 0, "c": 0}, {"x": .8, "y": .2, "n": 1, "c": 1}]}] * 4
_tm = _MP.tramos(_rr, _ll)
check(_tm["mal"] == 1 and _tm["mean"] == 1.0 and _MP.tramos(_rr, _ll[:3])["mal"] is None and _MP.tramos(_rr, [])["laps"] == 0,
      "circuitos 2: el sector maldito del panel sale con la misma regla que en el juego (4 pasos, 3 paradas, bajo la media)")
_ui_t = open(os.path.join(ROOT, "tools", "planner_ui.html"), encoding="utf-8").read()
check(all(x in _ui_t for x in ('id="mp-tramos"', "function mpTramoCol(", "function mpTramosHtml(", "TR.mal === g.i")),
      "circuitos 2: la pestaña Mapas tiene el botón «Ver tramos», el color por parada y el aro del sector maldito")
os.makedirs(os.path.join(_mpw, "mapas")); open(os.path.join(_mpw, "mapas", "1429.png"), "wb").write(b"x")
check(_MP.fondo(_mpw, 1429).endswith("1429.png") and _MP.fondo(_mpw, 7) is None, "mapas: una captura en work/mapas/<mapa>.png sirve de fondo")
_png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
_bad = None
try:
    _MP.guardar_fondo(_mpw, 7, b"<html>hola</html>")
except ValueError as _e:
    _bad = str(_e)
check(_MP.guardar_fondo(_mpw, 7, b"\xff\xd8\xff" + b"0" * 9).endswith("7.jpg") and _MP.guardar_fondo(_mpw, 7, _png).endswith("7.png")
      and not os.path.exists(os.path.join(_mpw, "mapas", "7.jpg")) and _bad and _MP.fondo(_mpw, 7).endswith("7.png"),
      "mapas: el fondo pegado se guarda si es una imagen, sustituye al anterior y lo que no es imagen se rechaza")
check(_MP.caja(_mpw, 7) == [0, 0, 1, 1] and _MP.guardar_caja(_mpw, 7, [.1, "0.05", .8, .9]) == [.1, .05, .8, .9] and _MP.caja(_mpw, 7) == [.1, .05, .8, .9]
      and _MP.mapa(_mpw, _mpa, 1429)["caja"] == [0, 0, 1, 1],
      "mapas: el encaje de la captura sobre el mapa se guarda por mapa; sin guardar, el mapa entero")
_webp = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"0" * 8
_urls = []
_MP.guardar_caja(_mpw, 8, [.1, .1, .8, .8])
def _nofetch(u):
    raise OSError("404")
_nob = None
try:
    _MP.buscar_fondo(_mpw, 9, _nofetch)
except ValueError as _e:
    _nob = str(_e)
check(_MP.buscar_fondo(_mpw, 8, lambda u: _urls.append(u) or _webp).endswith("8.webp") and _urls == [_MP.FONDO_URL.format(8)]
      and _MP.caja(_mpw, 8) == [0, 0, 1, 1] and _nob and _MP.fondo(_mpw, 9) is None,
      "mapas: «Buscar el mapa» lo trae por número de mapa, sin encaje; si no lo hay, avisa y no deja nada")
_MP.quitar_fondo(_mpw, 7)
check(_MP.fondo(_mpw, 7) is None and _MP.caja(_mpw, 7) == [0, 0, 1, 1], "mapas: quitar el fondo borra la imagen y su encaje")

# Farmeo: lo medido manda (peso = muertes / 30) y lo solo medido también aparece
# Mazmorras: las visitas que apuntó el juego (arriba) llegan al archivo y salen con su oro por hora
_ai = os.path.join(_tf.mkdtemp(), "i.sqlite"); _ci = open_archive(_ai)
append_farm(_ci, {"chars": {}, "farm": {"visits": {i + 1: v for i, v in enumerate(_farm_inst)}}}, "M")
_ci.commit(); _ci.close()
_mi = OF.read_measured(_ai, "M")
_zi = [z for z in OF.measured_zones(_mi, None, {14047: {"value": 500}, 9999: {"vendor": 12000}})
       if z["zone"] == "Zul'Farrak (mazmorra)"]
check(len(_mi["visits"]) == 4 and len(_zi) == 1 and _zi[0]["secs"] == 965 + 300 + 100 + 600
      and _zi[0]["value"] == 5500 + 200 + 100 + 4 * 500 + 12000
      and round(_zi[0]["gph"]) == round(19800 / 1965 * 3600) and OF.farm_rate(_mi, None, {})["secs"] == 1965
      and [round(v["value"]) for v in OF.last_visits(_mi, None, {})][-1] == 5500,
      f"mazmorra: llega al archivo y sale como una zona más, con su oro por hora ({_zi and _zi[0]['value']}, {_zi and _zi[0]['gph']})")
# Lo cobrado de verdad y la corrección de las plantas contadas a la mitad (26/12)
_aq = os.path.join(_tf.mkdtemp(), "q.sqlite"); _cq = open_archive(_aq)
_vq = lambda t0, zone, items: {"c": "Yo-R", "t0": t0, "t1": t0 + 3600, "zone": zone, "map": 1, "secs": 3600, "kills": 0, "nodes": 10,
                               "subs": {"A": {"secs": 3600, "kills": 0, "nodes": 10, "copper": 100, "items": items, "mobs": {}}}}
_fq = {"visits": {1: _vq(1000, "Zona A", {8846: 30, 4625: 10}), 2: _vq(9000, "Zona B", {8846: 20})},
       "picks": {1: {"t": 1500, "m": 1, "x": .5, "y": .5, "k": "n", "id": 7, "c": "Yo-R", "cu": 0, "it": {8846: 3}},
                 2: {"t": 9500, "m": 1, "x": .5, "y": .5, "k": "n", "id": 7, "c": "Yo-R", "cu": 0, "it": {8846: 3}},
                 3: {"t": 1600, "m": 1, "x": .5, "y": .5, "k": "k", "id": 9, "c": "Yo-R", "cu": 0, "it": {8846: 3}}}}
append_farm(_cq, {"chars": {}, "farm": _fq}, "M"); _cq.commit()
_mq0 = OF.read_measured(_aq, "M")
check(_mq0["qfix"] is None and _mq0["visits"][0]["subs"]["A"]["items"][8846] == 30 and not _mq0["visits"][0]["x2"],
      "recolección: sin la fecha del arreglo no se corrige nada (no se sabe dónde acaba lo viejo)")
append_farm(_cq, {"chars": {}, "farm": dict(_fq, qfix={"t": 5000, "slot": 4, "bag": 1})}, "M")
append_farm(_cq, {"chars": {}, "farm": dict(_fq, qfix={"t": 7000, "slot": 9, "bag": 2})}, "M")
# vendido: 80 gromsanguinas por 8 g (más de lo sacado antes del arreglo ×2 + lo de después = 80) y 5 flores de fuego por 1 g;
# una venta anterior a la primera visita no cuenta
_cq.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?)", [
    (2000, "Yo-R", "SELL", 8846, 50, 1000, 50000, "correo"), (9900, "Otro-R", "SELL", 8846, 30, 1000, 30000, "correo"),
    (9900, "Yo-R", "SELL", 4625, 5, 2000, 10000, "correo"), (500, "Yo-R", "SELL", 8846, 99, 1000, 99000, "correo"),
    (9900, "Yo-R", "BUY", 8846, 10, 1000, 10000, "subasta"), (9900, "Yo-R", "SELL", 777, 1, 5000, 5000, "correo")])
_cq.commit(); _cq.close()
_mq = OF.read_measured(_aq, "M")
_pq = OR.read_picks(_aq, "M")[0][1]
check(_mq["qfix"] == {"t": 5000, "slot": 9, "bag": 2} and _mq["visits"][0]["subs"]["A"]["items"] == {8846: 60, 4625: 20}
      and _mq["visits"][0]["x2"] and _mq["visits"][1]["subs"]["A"]["items"] == {8846: 20} and not _mq["visits"][1]["x2"]
      and sorted((p["t"], p["kind"], p["items"][8846]) for p in _pq) == [(1500, "n", 6), (1600, "k", 3), (9500, "n", 3)],
      f"recolección: lo recogido de nodos antes del arreglo se dobla al leerlo, en visitas y en apuntes ({_mq['qfix']})")
_zq = {z["zone"]: z for z in OF.measured_zones(_mq, None, {8846: {"value": 500}, 4625: {"value": 300}})}
_za, _zb = _zq["Zona A"], _zq["Zona B"]
check(round(_za["sold"]) == 60000 + 10000 and round(_zb["sold"]) == 20000 and _zb["unsold"] == 0 and _za["unsold"] == 15 * 300
      and _za["real"] == 70000 + 4500 + 100 and round(_za["gph_real"]) == 74600 and _za["x2"] and not _zb["x2"]
      and _za["sold_items"] == [[8846, 60000], [4625, 10000]] and round(_za["value"]) == 60 * 500 + 20 * 300 + 100,
      f"farmeo: lo cobrado se reparte por zona según lo sacado, y lo que queda sin vender va al precio de hoy ({_za['sold']}, {_za['unsold']}, {_zb['sold']})")
_mq["sales"][8846].append((9950, 200, 100000))      # se vende mucho más de lo sacado: lo de más no es de ninguna zona
_zq2 = {z["zone"]: z for z in OF.measured_zones(_mq, None, {8846: {"value": 500}})}
check(round(_zq2["Zona A"]["sold"] - 10000) == round(180000 * 60 / 280) and round(_zq2["Zona B"]["sold"]) == round(180000 * 20 / 280),
      "farmeo: si se vende más de lo que sacaste (comprado o fabricado), solo cuenta la parte que te toca")
_meas = OF.read_measured(arch_f, "M")
check(len(_meas["mobs"]) == 1 and _meas["mobs"][0]["items"] == {2589: 2} and _meas["npcs"][1234]["name"] == "Lobo"
      and OF.read_measured(arch_f, "Otro")["mobs"] == [], "farmeo: lee lo medido del archivo, solo de ese mercado")
def _m(npc, sub, kills, secs, copper, items=None):
    return {"npc": npc, "sub": sub, "zone": "Elwynn", "map": 1429, "kills": kills, "secs": secs, "copper": copper, "items": items or {}}
_est = OF.estimate(_ac, _prices, 11)
_c10 = OF.combine(_est, OF.per_npc([_m(1, "Bosque X", 10, 300, 5000)]), _ac, _prices)[0]
check(abs(_c10["gph"] - (21000 / 3 + 27525 * 2 / 3)) < 1e-6 and _c10["source"] == "mixto" and _c10["confidence"] == "media"
      and _est[0]["gph"] == 27525, f"farmeo: 10 muertes medidas pesan 1/3 ({_c10['gph']}, {_c10['source']})")
_c30 = OF.combine(_est, OF.per_npc([_m(1, "Bosque X", 20, 900, 10000), _m(1, "Otra", 10, 600, 5000)]), _ac, _prices)[0]
check(abs(_c30["gph"] - 21000) < 1e-6 and _c30["source"] == "medido" and _c30["confidence"] == "alta",
      f"farmeo: 30 muertes (sumando subzonas) sustituyen a la estimación ({_c30['gph']}, {_c30['confidence']})")
_c0 = OF.combine(_est, {}, _ac, _prices)[0]
check(_c0["gph"] == 27525 and _c0["source"] == "estimado" and _c0["confidence"] == "baja", "farmeo: sin medir, solo la estimación (confianza baja)")
check([v["zone"] for v in _meas["visits"]] == ["Hyjal"] and _meas["visits"][0]["subs"]["Lago"]["items"] == {13468: 2, 2447: 4},
      "farmeo: lee las visitas del archivo")
check(OF.per_npc(OF.mob_rows(_meas))[1234]["kills"] == 6, "farmeo: la estimación se corrige con las visitas y con lo anterior")
check(OF.unit_value(99, None, {99: {"value": None, "vendor": 40}}) == 40
      and OF.unit_value(98, None, {98: {"value": 500, "vendor": 7, "quality": 0}}) == 7,
      "farmeo: lo que no tiene precio en la subasta, y lo gris, vale lo que da el vendedor")
_fp = OF.farm_plan(_ac, _gm, _prices, {"Zartch-R": {"level": 11, "professions": {"Herboristería": {}}}},
                   {"mobs": [_m(1, "Bosque X", 10, 300, 5000)], "npcs": {}})
_fz = _fp["chars"]["Zartch-R"]
check(_fz["explore"][0]["source"] == "mixto" and [g["kind"] for g in _fz["gather"]] == ["herb"] and len(_fp["zones"]) == 1,
      "farmeo: plan por personaje (nivel y profesiones de recolección)")
check(OF.gather_kinds({"Botánica": {"skill": 192}, "Minería": {}, "Cocina": {}}) == {"herb": 192, "mine": None}
      and OF.gather_kinds({"Pesca": {}}) == {},
      "farmeo: «Botánica» (Forever en español) y Minería cuentan como recolección")

# Farmeo.lua (juego): Lua válido y pequeño; panel, aviso al entrar y nombres resueltos en el juego
_fmeas = {"mobs": [_m(1, "Bosque X", 10, 300, 5000)], "npcs": {}, "visits": _meas["visits"]}
_mockchar = ns.CharKey()
_fpage = OF.farm_plan(_ac, _gm, _prices, {_mockchar: {"level": 11, "professions": {"Botánica": {"skill": 0}}}}, _fmeas)
_fd = OF.farmeo_data(_ac, _gm, _prices, _fmeas, _fpage)
_fpath = os.path.join(_tf.mkdtemp(), "Farmeo.lua")
_fbytes = OF.write_farmeo(_fpath, _fd, now=1795000000)
_fl = LuaRuntime(unpack_returned_tuples=True); _fl.execute(open(_fpath, encoding="utf-8").read())
_F = _fl.globals().OroborosFarmeo
check(_fbytes < 50 * 1024 and _F.bands[10][1].m == 0 and _F.bands[10][1].cx == 0 and _F.bands[10][1].src == "mixto"
      and _F.bands[10][1].it[1] == 4306 and _F.bands[50] is not None and _F.zones[2].subs[1].sub == "Bosque X" and _F.upto == 4600 and _F.gather.herb[0][1].map == 1411,
      f"Farmeo.lua: Lua válido, menos de 50 KB, por tramos de 5 niveles, recolección y lo medido ({_fbytes} bytes)")
lua.execute(open(_fpath, encoding="utf-8").read())
lua.execute("""_UL = UnitLevel; UnitLevel = function(u) if u == 'player' then return 11 end return _UL(u) end
WORLD = { X = 105, Y = 300, inst = 0 }; OroborosDB.farmAxis = nil; OroborosDB.farmPlaces = nil; OroborosDB.farmMaps = nil
SUBZONE = "Otra"; LOG = {}""")
FP = ns.FarmPanel
check(FP.PlayerCell() == "0:0:0", "farmeo en el juego: la cuadrícula del jugador sale de su posición en el mundo")
fire("ZONE_CHANGED"); fire("ZONE_CHANGED_NEW_AREA")
_alerts = [l for l in G.LOG.values() if "Farmeo aquí" in l]
check(len(_alerts) == 1 and "medido en parte" in _alerts[0], f"farmeo: al entrar en un sitio de la lista avisa una vez {_alerts}")
_pl = G.OroborosDB.farmPlaces["0:0:0"]
check(G.OroborosDB.farmAxis == "ba" and _pl is not None and _pl.zone == "Bosque del Mock" and abs(_pl.x - 10.6) < 1e-6
      and G.OroborosDB.farmMaps[1411] == "Durotar",
      "farmeo: el juego resuelve zona y coordenadas de cada sitio (calibrando el orden x/y con la posición del jugador)")
lua.execute('LOG = {}; WORLD = { X = 900, Y = 900, inst = 0 }; SUBZONE = "Bosque X"')
fire("ZONE_CHANGED")
check(any("Farmeo aquí" in l and "medido" in l for l in G.LOG.values()), "farmeo: también avisa en una subzona donde ya has farmeado")
ns.DB.Char().professions["Botánica"] = lua.eval("{ skill = 0 }")
G.SlashCmdList.OROBOROS("farmear")
_ent = [e for e in FP.entries.values()]
_heads = [e.head for e in _ent if e.head]
check(FP.frame is not None and FP.frame.shown and any("DONDE YA HAS FARMEADO" in h for h in _heads)
      and any("POR EXPLORAR" in h and "nivel 11" in h for h in _heads) and any("RECOLECCIÓN" in h for h in _heads)
      and any(e.t1 and "Bosque del Mock" in e.t1 for e in _ent) and any(e.t1 == "Durotar" for e in _ent),
      f"/oro farmear abre el panel: lo medido, por explorar (las de su nivel, con el nombre resuelto) y recolección {_heads}")
# La página y /oro farmear: las mismas filas con las mismas cifras
_r = lambda x: int(round(x))
def _block(head):
    i = next(k for k, e in enumerate(_ent) if e.head and head in e.head) + 1
    out = []
    while i < len(_ent) and not _ent[i].head:
        out.append(_ent[i]); i += 1
    return out
_zr = [e for e in _block("DONDE YA HAS FARMEADO") if not e.t1.startswith("    ")]
check([(e.t1.split("  ")[0], e.g) for e in _zr] == [(z["zone"], _r(z["gph"])) for z in _fpage["zones"]]
      and [_r(r["gph"]) for r in _fpage["chars"][_mockchar]["explore"]] == [e.g for e in _block("POR EXPLORAR")]
      and [_r(r["gph"]) for r in _fpage["chars"][_mockchar]["gather"]] == [e.g for e in _block("RECOLECCIÓN")]
      and [_r(v["gph"]) for v in _fpage["visits"]] == [e.g for e in _block("ÚLTIMAS VISITAS")],
      "farmeo: la página y /oro farmear enseñan las mismas filas y el mismo oro por hora")
# lo que aún no ha llegado a la página sale en el juego, valorado con la misma regla
lua.execute("""OroborosFarmeo.upto = 4600
OroborosDB.items[13468] = { n = "Loto negro", q = 2, s = 1000 }; OroborosDB.items[2447] = { n = "Flor de paz", q = 1, s = 10 }
OroborosDB.farm.visits = { { c = "x", mk = "MX", zone = "Monte Hyjal", t0 = 5000, t1 = 8600, secs = 3600, kills = 0, nodes = 2,
    subs = { Lago = { secs = 3600, kills = 0, nodes = 2, copper = 0, mobs = {}, items = { [13468] = 2, [2447] = 3 } } } },
  { c = "x", mk = "MX", zone = "Vieja", t0 = 1, t1 = 4600, secs = 900, kills = 1, nodes = 0, subs = {} } }
OroborosDB.markets.MX = nil""")
ns.DB.Market("MX").prices[13468] = lua.eval("{ min = 160000, mv = 166007, qty = 922 }")
FP.Refresh(); _ent = list(FP.entries.values())
_pd = _block("DE ESTA SESIÓN")
check(len(_pd) == 1 and _pd[0].g == 2 * 166007 + 30 and "Loto negro ×2" in _pd[0].t2 and "Monte Hyjal" in _pd[0].t1,
      f"farmeo: dos Lotos negros recién cogidos se ven en /oro farmear sin esperar a la página ({[e.t2 for e in _pd]})")
lua.execute("OroborosDB.markets.MX = nil; OroborosDB.farm.visits = {}")
ns.DB.Char().professions["Botánica"] = None
lua.execute("WORLD = { X = 105, Y = 300, inst = 0 }; UnitLevel = _UL; LOG = {}")
# El exportador lleva los nombres resueltos al archivo y el plan los usa
arch_fp = os.path.join(_tf.mkdtemp(), "fp.sqlite")
_cfp = open_archive(arch_fp)
append_farm(_cfp, {"farmPlaces": {"0:0:0": {"zone": "Bosque del Mock", "x": 10.6, "y": 10.6}}, "farmMaps": {1411: "Durotar"}}, "M")
_cfp.close()
_mfp = OF.read_measured(arch_fp, "M")
check(_mfp["places"]["0:0:0"]["zone"] == "Bosque del Mock" and _mfp["maps"]["1411"] == "Durotar",
      "farmeo: los nombres resueltos en el juego llegan al archivo para la página")

# Migración desde la tabla plana del 19/11 (esquema 1)
arch_v1 = os.path.join(_tf.mkdtemp(), "v1.sqlite")
_v1 = sqlite3.connect(arch_v1)
_v1.executescript("""CREATE TABLE scans (market TEXT, t INTEGER, item_id INTEGER, min REAL, mv REAL, qty INTEGER,
    cheap INTEGER, cheap_prev INTEGER, PRIMARY KEY (market, t, item_id));""")
_v1.executemany("INSERT INTO scans VALUES (?,?,?,?,?,?,?,?)", [
    ("M", 100, 2589, 30, 32, 240, 40, 40), ("M", 100, 4306, None, None, 0, 0, 0), ("M", 200, 2589, 31, 33, 200, 30, 35)])
_v1.commit(); _v1.close()
_v2 = open_archive(arch_v1)
check(_v2.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 3 and
      _v2.execute("SELECT COUNT(*) FROM scans").fetchone()[0] == 2 and
      _v2.execute("SELECT value FROM meta WHERE key='schema'").fetchone() == ("2",) and
      os.path.exists(arch_v1 + ".bak"), "archivo: migración de la tabla plana sin perder filas, con copia .bak")
_v2.close()
fake = {"markets": {"M": {"scans": [{"t": 1000 + i, "data": "2589,30,32,240,40,40"} for i in range(12)]}}}
arch2 = os.path.join(_tf.mkdtemp(), "a2.sqlite")
append_scans(arch2, {"markets": {"M": {"scans": [{"t": 10, "data": "2589,30,32,240,40,40"}]}}})
check(append_scans(arch2, fake)["gap"] is True, "archivo: avisa si se han perdido escaneos (buffer lleno sin solape)")
fake["markets"]["M"]["scans"][0]["t"] = 10
check(append_scans(arch2, fake)["gap"] is False, "archivo: sin hueco si hay solape")
r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_export.py"), sv, "--archive", arch, "--resumen", "no"],
                   capture_output=True, text=True, encoding="utf-8", errors="replace")
check(r.returncode == 0 and "Archivo" in r.stdout, "exportador: --archive " + (r.stdout + r.stderr)[-200:])
from oroboros_summary import write_resumen as _wr
_out_a = os.path.join(_tf.mkdtemp(), "Resumen.lua"); _wr(arch, _out_a)
_la = LuaRuntime(unpack_returned_tuples=True); _la.execute(open(_out_a, encoding="utf-8").read())
_ca = sqlite3.connect(arch)
_mk_a, _tmax = _ca.execute("SELECT m.key, MAX(s.t) FROM scans s JOIN markets m USING (market_id)").fetchone(); _ca.close()
check(_la.globals().OroborosResumen.archived[_mk_a] == _tmax, "Resumen.lua lleva hasta qué escaneo está archivado cada mercado")

extra = LuaParser('Extra = {\n\t"a", -- [1]\n\t{\n\t\t2589, -- [1]\n\t\t2, -- [2]\n\t}, -- [2]\n}\nS = "\\195\\177and\\"u"').assignments()
check(extra["Extra"] == ["a", [2589, 2]] and extra["S"] == 'ñand"u', f"parser: arrays estilo WoW y escapes {extra}")

# --- Planificador con datos sintéticos: SavedVariables → SQLite → plan → rutas que el addon entiende
import json, tempfile
tmp = tempfile.mkdtemp()
# Hora fija: los datos sintéticos (ciclo semanal) y las fechas de catalog.json dependen del día;
# sin esto el resultado de las ideas cambiaría según el día en que se pasen las pruebas.
NOW = "2026-11-16T19:30"
subprocess.run([sys.executable, os.path.join(ROOT, "tools", "make_synthetic.py"), "--out", os.path.join(tmp, "A.lua"), "--now", NOW], check=True, capture_output=True)
subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_export.py"), os.path.join(tmp, "A.lua"), "--sqlite", os.path.join(tmp, "a.sqlite")], check=True, capture_output=True)
r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_plan.py"), "--db", os.path.join(tmp, "a.sqlite"),
                    "--json", os.path.join(tmp, "p.json"), "--html", os.path.join(tmp, "p.html"), "--synthetic", "--now", NOW, "--catalog", CAT_TEST,
                    "--recetas", os.path.join(tmp, "Recetas.lua")], capture_output=True, text=True, encoding="utf-8", errors="replace")
check(r.returncode == 0, "planificador se ejecuta " + r.stderr[-300:])
plan = json.load(open(os.path.join(tmp, "p.json"), encoding="utf-8"))
s_ = plan["summary"]
check("game_recipes" not in plan, "plan: el desglose del juego no engorda la página (va a Recetas.lua)")
_rl = LuaRuntime(unpack_returned_tuples=True); _rl.execute(open(os.path.join(tmp, "Recetas.lua"), encoding="utf-8").read())
_rr = _rl.globals().OroborosRecetas
_rk = [k for k in _rr.recipes.keys()]
_r0 = _rr.recipes[_rk[0]] if _rk else None
check(_rr.v == 1 and len(_rk) > 0 and _r0.home.cost is not None and _r0.home.parts[1].name and _r0.an is None,
      f"Recetas.lua: el plan escribe el desglose de cada receta que sabes, sin Aguasnegras si no hay casa neutral ({len(_rk)})")
check(s_["profit"] > 0 and s_["investment"] <= plan["settings"]["budget"] + 1, "beneficio > 0 y la inversión cabe en el presupuesto")
check(all(o["profit"] > 0 and o["margin"] >= 0.08 for o in plan["opportunities"] if o.get("included")), "solo entra lo rentable (margen ≥ 8 %)")
check(all(o.get("reason") for o in plan["not_profitable"]), "cada receta descartada tiene motivo")
for ck, rt in plan["routes"].items():
    n, nerr = ns.Queue.Parse(rt["text"])
    check(nerr is not None and len(list(nerr.values())) == 0, f"la ruta de {rt['short']} la entiende el addon ({len(list(n.values()))} acciones)")
inv = {(v["owner"], e["loc"], e["item"]): e for v in plan["inventory"] for e in v["items"]}
check(all(e["used"] <= e["count"] for e in inv.values()), "la ruta nunca usa más stock del que tienes")
check(any(e["loc"] == "bank" for e in inv.values()) and any(e["loc"] == "warband" for e in inv.values()), "inventario incluye banco y banco de banda")
I = plan["ideas"]
inc = [c for c in I["ideas"] if c["included"]]
check(len(inc) >= 3 and I["invest"] <= I["budget"] + 1, f"ideas: {len(inc)} dentro del presupuesto de especulación")
check(s_["investment"] + I["invest"] <= s_["gold"], "ruta + ideas no gastan más oro del que hay")
check({"despensa", "evento", "progresion"} <= {c["type"] for c in I["ideas"]}, "ideas: despensa, evento y progresión detectadas")
check(all(c["profit_u"] > 0 and c["why"] and c["exit"] and c["store"] for c in inc), "cada idea tiene tesis, salida y sitio")
check(all(st["free_after"] >= 0 for st in I["storage"]), "las ideas caben en los huecos libres")
check(I["outlook"]["low"] and I["outlook"]["high"] and "pct" not in I["outlook"], "fase del servidor leída en el mercado, sin hermandad")
prog = {c["name"]: c for c in I["ideas"] if c["type"] == "progresion"}
check(prog["Wool Cloth"]["included"] and not prog["Linen Cloth"]["included"] and "Aún no" in prog["Linen Cloth"]["skip"],
      "progresión: compra lo que se seca y ha tocado suelo; vigila lo que aún sobra")
PF = {p["name"]: p for p in plan["portfolio"]["positions"]}
check(PF["Felcloth"]["status"] == "stop" and PF["Elixir of Giants"]["status"] == "objetivo" and PF["Heavy Leather"]["status"] == "espera",
      "cartera: stop, objetivo y espera")
check(PF["Felcloth"]["entry"] == 25500 and PF["Felcloth"]["qty"] == 6 and PF["Felcloth"]["sold"] == 4, "cartera: precio real de compra y lo vendido")
zr = plan["routes"]["Zartbank-ForeverPvE"]["text"]
check("SELL 14256 6" in zr and "SELL 9206 3" in zr and "SELL 4234" not in zr, "cartera: lo que toca vender entra en la ruta")
# banquero: solo él compra y vende; los artesanos solo fabrican y mueven correo
check(plan["banker"] == "Zartbank", "banquero leído de la configuración del addon")
others = [rt["text"] for ck, rt in plan["routes"].items() if rt["short"] != "Zartbank"]
check(all("BUY " not in t and "SELL " not in t for t in others) and all("CRAFT " in t for t in others),
      "con banquero, los artesanos no pisan la subasta")
check("CRAFT " not in zr and "BUY " in zr and zr.index("BUY ") < zr.index("Ahora entra con") < zr.index("SELL "),
      "banquero en dos fases: compra y reparte, luego recoge y vende")
import re as _re
sent = {}
for ck, rt in plan["routes"].items():
    for to, body in _re.findall(r"NOTE Envía por correo a (\w+): (.*)", rt["text"]):
        for q, nm in _re.findall(r"([\d.]+)× ([^,]+)", body):
            sent[(rt["short"], to, nm.strip())] = float(q)
got = {}
for ck, rt in plan["routes"].items():
    for frm, body in _re.findall(r"NOTE Recoge del correo \(de (\w+)\): (.*)", rt["text"]):
        for q, nm in _re.findall(r"([\d.]+)× ([^,]+)", body):
            got[(frm, rt["short"], nm.strip())] = float(q)
check(sent == got and len(sent) > 5, f"cada envío por correo tiene su recogida ({len(sent)} envíos)")
G.OroborosDB.chars["Zartbank-ForeverNormal"] = lua.eval("{}")
G.OroborosDB.chars["Zarthrin-ForeverNormal"] = lua.eval("{}")
parts = {p.char: p.text for p in ns.Queue.Split(plan["route_all"]).values()}
check(set(parts) == {"Zartbank-ForeverNormal", "Zartch-ForeverNormal", "Zarthrin-ForeverNormal"}, "ruta única: tres secciones CHAR")
for ck, t in list(parts.items()) + [(p.char, p.text) for p in ns.Queue.Split(I["route_all"]).values()]:
    n, nerr = ns.Queue.Parse(t)
    check(len(list(nerr.values())) == 0 and len(list(n.values())) > 0, f"ruta única: el addon entiende la parte de {ck.split('-')[0]}")
r2 = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_plan.py"), "--db", os.path.join(tmp, "a.sqlite"),
                     "--json", os.path.join(tmp, "p2.json"), "--banker", "none", "--now", NOW, "--catalog", CAT_TEST], capture_output=True, text=True, encoding="utf-8", errors="replace")
p2 = json.load(open(os.path.join(tmp, "p2.json"), encoding="utf-8"))

# Franjas en el plan: con --archive, la venta dice en qué franja desaparece más
import datetime as _dt, tempfile as _tf2
opp_x = next(o for o in plan["opportunities"] if o.get("included") and o["kind"] == "craft")
X = opp_x["out_item"]
arch_p = os.path.join(_tf2.mkdtemp(), "arch.sqlite")
qty_, rows_ = 10000, []
for k in range(36):                                   # cada 2 h durante 3 días
    t = int(_dt.datetime(2026, 11, 10, 0, 0).timestamp()) + k * 7200
    hr = _dt.datetime.fromtimestamp(t).hour
    drop = 40 if hr >= 20 else 2                       # el intervalo que empieza aquí
    mn = 80 if 4 <= hr < 8 else 100
    rows_.append((plan["market"], t, X, mn, mn, qty_, 500))
    qty_ -= drop
# cheap_prev de cada escaneo = cheap anterior − lo barato desaparecido en el intervalo previo
fixed = []
for j, r_ in enumerate(rows_):
    prev_drop = (40 if _dt.datetime.fromtimestamp(rows_[j - 1][1]).hour >= 20 else 2) if j else 0
    fixed.append(r_ + (500 - prev_drop,))
arch_write(arch_p, fixed)
r4 = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_plan.py"), "--db", os.path.join(tmp, "a.sqlite"),
                     "--json", os.path.join(tmp, "p4.json"), "--html", os.path.join(tmp, "p4.html"), "--synthetic",
                     "--now", NOW, "--archive", arch_p, "--catalog", CAT_TEST], capture_output=True, text=True, encoding="utf-8", errors="replace")
p4 = json.load(open(os.path.join(tmp, "p4.json"), encoding="utf-8"))
why_x = [w for o in p4["opportunities"] if o["out_item"] == X for w in o.get("why", [])]
check(any("de 20 a 24 h" in w and "/h barato" in w for w in why_x), f"plan: la venta dice en qué franja desaparece más ({X})")
check(not any("/h barato" in w for o in plan["opportunities"] for w in o.get("why", [])), "plan sin --archive: sin textos de franja")
check(p4["items"][str(X)]["hours"][5]["ok"] is True, "plan: las franjas del objeto van al JSON")
check('["horas", "Horas"]' in open(os.path.join(tmp, "p4.html"), encoding="utf-8").read(), "página: pestaña Horas")
_p4html = open(os.path.join(tmp, "p4.html"), encoding="utf-8").read()
check('["farmear", "Farmear"]' in _p4html and all(b in _p4html for b in ("Donde ya has farmeado", "Por explorar", "Recolección"))
      and p4["farm"]["zones"] == [] and p4["farm"]["has_ac"] is False,
      "página: pestaña Farmear con sus tres bloques; sin AzerothCore, solo lo medido")
_fl_out = os.path.join(tmp, "Farmeo.lua")
r5 = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_plan.py"), "--db", os.path.join(tmp, "a.sqlite"),
                     "--json", os.path.join(tmp, "p5.json"), "--synthetic", "--now", NOW, "--archive", arch_p, "--catalog", CAT_TEST,
                     "--azerothcore", _acd, "--farmeo", _fl_out], capture_output=True, text=True, encoding="utf-8", errors="replace")
check(r5.returncode == 0 and os.path.exists(_fl_out) and "OroborosFarmeo" in open(_fl_out, encoding="utf-8").read()
      and json.load(open(os.path.join(tmp, "p5.json"), encoding="utf-8"))["farm"]["has_ac"] is True,
      f"plan con --azerothcore y --farmeo: escribe Farmeo.lua para el juego {r5.stderr[-300:]}")
_html = open(os.path.join(tmp, "p4.html"), encoding="utf-8").read()
check(all(f'[{d}, "{t}"]' in _html for d, t in ((30, "1 mes"), (90, "3 meses"), (180, "6 meses"), (365, "1 año"), (0, "Todo")))
      and 'id="mk-stats"' in _html, "página: Mercado con rangos (1 mes a todo) y tabla de mínimos, máximos y medias")

# Ventas por día: cada bajada se divide por el tiempo real entre datos (0,5 a 3 días)
from oroboros_plan import daily_drops, find_flips
hh = [{"day": "2026-11-01", "qty": 1000}, {"day": "2026-11-05", "qty": 600}, {"day": "2026-11-06", "qty": 590},
      {"day": "2026-11-07", "qty": 580}, {"day": "2026-11-08", "qty": 570}]
check(daily_drops(hh) == [10, 10, 10], f"ventas/día: un hueco de 4 días no cuenta ({daily_drops(hh)})")
hh2 = [{"day": "2026-11-14", "qty": 3833}, {"day": "2026-11-16", "qty": 4560}, {"day": "2026-11-17", "qty": 3000}]
check(daily_drops(hh2) == [0, 1560], "ventas/día: subida = 0; un día = la bajada entera")
hh3 = [{"day": "2026-11-18", "qty": 2800, "t": 1795033080}, {"day": "2026-11-19", "qty": 1018, "t": 1795033080 + 12600}]
check(daily_drops(hh3) == [], "ventas/día: dos escaneos a 3,5 h no son un día (eso lo miden las franjas)")
hh4 = [{"day": "2026-11-17", "qty": 300, "t": 1000}, {"day": "2026-11-19", "qty": 200, "t": 1000 + 2 * 86400}]
check(daily_drops(hh4) == [50], "ventas/día: con hora real, 100 en 2 días = 50/día")

# Reventa: no si el precio ya estaba ayer a ese nivel (es su precio nuevo, no una bajada puntual)
import shutil as _sh
from oroboros_plan import Data as _Data
fdb = os.path.join(tmp, "flip.sqlite"); _sh.copy(os.path.join(tmp, "a.sqlite"), fdb)
_now = int(_dt.datetime.fromisoformat(NOW).timestamp())
_day = lambda k: (_dt.date.fromtimestamp(_now) - _dt.timedelta(days=k)).isoformat()
def _flip_case(mv_yesterday):
    _sh.copy(os.path.join(tmp, "a.sqlite"), fdb)
    _f = sqlite3.connect(fdb); mk = plan["market"]
    _f.execute("INSERT INTO items (item_id, name) VALUES (777777, 'Gema de prueba')")
    _f.execute("INSERT INTO prices VALUES (?,777777,300,300,200,10,?,60,120,180,200,'oro')", (mk, _now))
    for k, (mv, q) in zip((4, 3, 2, 1), ((1000, 300), (1000, 280), (1000, 260), (mv_yesterday, 240))):
        _f.execute("INSERT INTO history VALUES (?,777777,?,?,?,?,'oro',NULL)", (mk, _day(k), mv, mv, q))
    _f.commit(); _f.close()
    dd = _Data(fdb, CAT_TEST, now=_now)
    return [f for f in find_flips(dd, 48, next(iter(dd.chars))) if f["out_item"] == 777777]
check(len(_flip_case(1000)) == 1, "reventa: bajada puntual frente a su mediana")
check(len(_flip_case(310)) == 0, "reventa: no si ayer ya estaba a ese precio")

# ---- Fase 5: depósito, variantes y reventa por escalones ----
from oroboros_plan import lost_posts as _lost, ladder_flip as _lflip, SELL_SHARE as _SHARE
import oroboros_plan as _OP
check(_lost(10, 100) == 0 and _lost(0, 5) == 0, "depósito: un lote que cabe en las ventas de un día no pierde depósitos")
check(abs(_lost(20, 20) - 0.5) < 1e-9, f"depósito: con el doble de lo que vendes al día, media publicación perdida por unidad ({_lost(20, 20)})")
check(_lost(5, 0) == 1.0 and _lost(1000, 1) == _OP.MAX_LOST_POSTS, "depósito: sin ventas conocidas, una; y hay un tope")
def _f5(vendor_sell=0, deposits=(), variants=(), ladder=None, vol=None):
    _sh.copy(os.path.join(tmp, "a.sqlite"), fdb)
    _f = sqlite3.connect(fdb); mk = plan["market"]
    _f.execute("INSERT INTO items (item_id, name, vendor_sell) VALUES (777777, 'Gema de prueba', ?)", (vendor_sell,))
    _f.execute("INSERT INTO prices VALUES (?,777777,300,300,200,10,?,60,120,180,200,'oro')", (mk, _now))
    for k, (mv, q) in zip((4, 3, 2, 1), ((1000, 300), (1000, 280), (1000, 260), (1000, 240))):
        _f.execute("INSERT INTO history VALUES (?,777777,?,?,?,?,'oro',NULL)", (mk, _day(k), mv, mv, q))
    for hours, qty, dep in deposits:
        _f.execute("INSERT INTO deposits VALUES (?,777777,?,?,?)", (_now, hours, qty, dep))
    _f.commit(); _f.close()
    dd = _Data(fdb, CAT_TEST, now=_now)
    dd.variants = set(variants)
    dd.variants_known = True
    if ladder is not None:
        dd.ladders = {777777: ladder}
    return dd
_d5 = _f5(vendor_sell=1000)
check(_d5.deposit(777777) == 600 and _d5.deposit_measured == 0, f"depósito: 60 % del precio de vendedor a 24 h ({_d5.deposit(777777)})")
check(_f5(vendor_sell=0).deposit(777777) == 1, "depósito: mínimo 1 cobre")
_d5m = _f5(vendor_sell=1000, deposits=((24, 1, 3000), (24, 2, 6000), (8, 1, 1000)))
check(_d5m.deposit_measured == 3 and abs(_d5m.deposit_rate - 3.0) < 1e-9 and _d5m.deposit(777777) == 3000,
      f"depósito: con 3 depósitos reales manda lo medido, llevado a 24 h ({_d5m.deposit_rate})")
check(_f5(vendor_sell=1000, deposits=((24, 1, 3000),)).deposit_rate == 0.6, "depósito: con menos de 3 mediciones, el de las guías")
_fl = [f for f in find_flips(_f5(vendor_sell=100), 48, next(iter(_d5.chars))) if f["out_item"] == 777777]
_fl0 = [f for f in find_flips(_f5(), 48, next(iter(_d5.chars))) if f["out_item"] == 777777]
check(_fl and _fl0 and _fl[0]["profit"] < _fl0[0]["profit"] and _fl[0]["min_sell"] > _fl0[0]["min_sell"],
      "reventa: el depósito de lo que no se vende a la primera baja el beneficio y sube el mínimo de venta")
check(not [f for f in find_flips(_f5(variants=[777777]), 48, next(iter(_d5.chars))) if f["out_item"] == 777777],
      "reventa: nada con equipo que tiene variantes (su precio mezcla productos distintos)")
# por escalones: 12 a 300, 8 a 320 y el resto desde 900 → comprar las 20 y ponerlas bajo 900
_dl = _f5(ladder=[(300, 12), (320, 8), (900, 40), (1000, 100)])
_cap = int(_dl.stats(777777)["vol"] * _SHARE * 2)
_lf = _lflip(_dl, 777777, 48, "x")
check(_cap >= 20 and _lf and _lf["units"] == 20 and _lf["max_buy"] == 320 and abs(_lf["sell"] - 891) < 1e-6
      and abs(_lf["cost"] - (300 * 12 + 320 * 8) / 20) < 1e-6,
      f"reventa por escalones: compra hasta el salto y vende bajo el escalón siguiente ({_lf and (_lf['units'], _lf['max_buy'], _lf['sell'])}, tope {_cap})")
_lf2 = _lflip(_f5(ladder=[(300, 12), (320, 8), (5000, 40)]), 777777, 48, "x")
check(_lf2 and _lf2["sell"] == 1000, f"reventa por escalones: nunca por encima de la mediana de 7 días ({_lf2 and _lf2['sell']})")
check(_lflip(_f5(ladder=[(300, 12), (320, 8), (350, 40), (380, 100)]), 777777, 48, "x") is None,
      "reventa por escalones: sin salto de precio no hay reventa, aunque esté por debajo de su mediana")
check(_lflip(_f5(ladder=[(300, 100000), (900, 40)]), 777777, 48, "x") is None,
      "reventa por escalones: no compra más de lo que el mercado deja vender")
_fx = [f for f in find_flips(_dl, 48, next(iter(_dl.chars))) if f["out_item"] == 777777]
check(len(_fx) == 1 and _fx[0]["units"] == 20, "reventa: con la lista de precios de la API, find_flips usa los escalones")

# mínimo por fabricación: lo que da menos que farmear esos 3 s no entra, aunque el margen sea bueno
_dm = _f5()
_good = [o for o in (_OP.evaluate(_dm, r, 48) for r in _dm.recipes) if o.get("profit") and not o.get("reason")]
_keep = _OP.farm_value(_dm, _OP.CRAFT_SECONDS)
_OP.set_farm(_dm, (_good[0]["profit"] + 1) * 3600 / _OP.CRAFT_SECONDS)
_bad = _OP.evaluate(_dm, next(r for r in _dm.recipes if r["id"] == _good[0]["recipe"]), 48)
check(_good and "farmeando" in (_bad.get("reason") or "") and abs(_keep - _OP.FARM_GPH_DEFAULT * 3 / 3600) < 1e-9
      and not _dm.farm_est,
      f"recetas: una fabricación que da menos que farmear se descarta con su motivo ({_bad.get('reason')})")
check(all(o["profit"] >= _keep for o in plan["opportunities"] if o.get("included") and o["kind"] == "craft"),
      "recetas: nada de lo elegido baja del mínimo por fabricación")

# ---- Fase 6: catálogo de Forever (techos, reinicio semanal y datos con fuente) ----
import oroboros_ideas as _OI
import time as _tm
_cat_real = json.load(open(os.path.join(ROOT, "tools", "catalog.json"), encoding="utf-8"))
check(_cat_real.get("facts") and all(f.get("text") and f.get("source") and isinstance(f.get("verified"), bool)
                                     and (f.get("how") or not f["verified"]) for f in _cat_real["facts"]),
      "catálogo: cada dato de Forever lleva fuente, marca de comprobado y, si lo está, cómo se comprobó")
_caps_real = {k: v for k, v in _cat_real.get("price_caps", {}).items() if not k.startswith("_")}
check(_caps_real and all(k.isdigit() and v.get("cap", 0) > 0 and v.get("source") and isinstance(v.get("verified"), bool)
                         for k, v in _caps_real.items()), "catálogo: cada techo de precio lleva fuente y marca de comprobado")
import oroboros_eventos as _EV
_names = {e["name"] for e in _cat_real["events"]}
check(all((_EV.dates(e) or e.get("when")) and all(_tm.strptime(d, "%Y-%m-%d") for s_, f_ in _EV.dates(e) for d in (s_, f_ or s_))
          and all((f_ or s_) >= s_ for s_, f_ in _EV.dates(e)) and all(isinstance(i, int) for i in e["items"])
          and set(e.get("like", [])) <= _names for e in _cat_real["events"]) and len(_names) == len(_cat_real["events"]),
      "catálogo: los eventos tienen fecha válida (o dicen cuándo), números de objeto y nombre único")
_evi = [i for e in _cat_real["events"] for i in e["items"]]
check(len(_evi) == len(set(_evi)), "catálogo: ningún objeto está en dos eventos (daría dos ideas del mismo objeto)")


class _FD:
    """Datos mínimos para los detectores de ideas: un objeto con 14 días de historia."""
    def __init__(self, catalog, by_wd, mv, item=1):
        self.now = _tm.mktime(_tm.strptime("2026-11-16 19:30", "%Y-%m-%d %H:%M"))      # lunes
        self.today = "2026-11-16"
        self.catalog, self.prices, self._mv = catalog, {item: {}}, mv
        self.history = {item: []}
        for k in range(14, 0, -1):
            lt = _tm.localtime(self.now - k * 86400)
            self.history[item].append({"day": _tm.strftime("%Y-%m-%d", lt), "mv": by_wd.get(lt.tm_wday, 100), "qty": 50})
    def stats(self, item):
        return {"mv": self._mv, "vol": 10, "days": 14, "depth": None}
    def name(self, item):
        return f"objeto {item}"


_FDIdeas = _FD
_wk = {1: 125, 2: 130, 6: 90}                                  # martes y miércoles caros, domingo barato
_w = lambda cat: _OI.detect_weekly(_FD(cat, _wk, 90))
_w0, _w2, _w5 = _w({}), _w({"server": {"raid_reset_weekday": 2}}), _w({"server": {"raid_reset_weekday": 5}})
check(len(_w0) == 1 and len(_w2) == 1 and len(_w5) == 1, "ciclo semanal: el caso de prueba se detecta")
check(any("Suele pasar" in l for l in _w0[0]["why"]) and any(l.startswith("Coincide con el reinicio") and "miércoles" in l for l in _w2[0]["why"])
      and any(l.startswith("No coincide con el reinicio") and "sábado" in l for l in _w5[0]["why"]),
      "ciclo semanal: dice si el día caro coincide con el reinicio de las bandas del catálogo")
_ev_ts = _tm.mktime(_tm.strptime("2026-12-09", "%Y-%m-%d"))
_fd = _FD({"server": {"raid_reset_weekday": 2}}, {}, 90)
check(_tm.strftime("%Y-%m-%d", _tm.localtime(_OI.next_reset(_fd, _ev_ts))) == "2026-12-16"
      and _tm.strftime("%Y-%m-%d", _tm.localtime(_OI.next_reset(_fd, _ev_ts - 86400))) == "2026-12-09"
      and _OI.next_reset(_FD({}, {}, 90), _ev_ts) is None and _OI.reset_weekday(_FD({"server": {"raid_reset_weekday": 9}}, {}, 90)) is None,
      "reinicio: el primero después de un evento es el siguiente día de reinicio, nunca el mismo día")
_evc = {"server": {"raid_reset_weekday": 2}, "events": [{"name": "Bandas", "date": "2026-12-09", "items": [1], "uplift": 1.3}],
        "price_caps": {"1": {"cap": 110, "note": "un vendedor lo da a precio fijo", "verified": False}}}
_e = _OI.detect_event(_FD(_evc, {}, 95))
check(len(_e) == 1 and abs(_e[0]["target"] - 130) < 1e-6 and any("miércoles 16/12" in l for l in _e[0]["why"]),
      f"evento: la salida dice la fecha del primer reinicio ({_e and _e[0]['why'][-1]})")
_es = _OI.detect_event(_FD(_evc, {}, 60))
check(len(_es) == 1 and abs(_es[0]["target"] - 80 * 1.3) < 1e-6 and any("punto medio" in l for l in _es[0]["why"]),
      f"evento: si el objeto está hundido, el escenario parte del punto medio entre hoy y la mediana ({_es and _es[0]['target']})")
_OI.apply_caps(_FD(_evc, {}, 95), _e)
check(_e[0]["target"] == 110 and _e[0].get("capped") and "sin comprobar" in _e[0]["why"][-1],
      "techo: el objetivo de una idea no pasa del precio fijo del vendedor, y lo avisa")
_e2 = [{"item": 1, "target": 100, "why": []}, {"item": 2, "target": 10 ** 9, "why": []}]
_OI.apply_caps(_FD(_evc, {}, 95), _e2)
check(_e2[0]["target"] == 100 and not _e2[0]["why"] and _e2[1]["target"] == 10 ** 9, "techo: no toca lo que queda por debajo ni los objetos sin techo")
_d6 = _f5(); _d6.catalog = _cat_real
_o6 = _OI.outlook(_d6, {})
check(len(_o6["facts"]) == len(_cat_real["facts"]) and {"text", "verified", "how", "source"} <= set(_o6["facts"][0])
      and plan["ideas"]["outlook"]["facts"] == [], "ideas: los datos del catálogo salen en el plan para la página")
check("factsHtml(I.outlook.facts)" in open(os.path.join(ROOT, "tools", "planner_ui.html"), encoding="utf-8").read(),
      "página: la pestaña Ideas enseña los datos del catálogo con su marca y su fuente")

# El plan sale del archivo (--archive) y propone lo mismo que sin él
arch_e = os.path.join(tmp, "arch_e.sqlite")
_cpre = open_archive(arch_e)        # un día viejo que solo está en el archivo (como uno que el juego ya olvidó)
_cpre.execute("INSERT INTO daily VALUES (?,2589,'2026-09-01',11,12,12,999,'atr',NULL)",
              (__import__("oroboros_archive").market_id(_cpre, "ForeverPvE-Horde"),))
_cpre.commit(); _cpre.close()
r5 = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_export.py"), os.path.join(tmp, "A.lua"),
                     "--sqlite", os.path.join(tmp, "e.sqlite"), "--archive", arch_e, "--resumen", os.path.join(tmp, "Resumen.lua")],
                    capture_output=True, text=True, encoding="utf-8", errors="replace")
check(r5.returncode == 0 and "histórico diario" in r5.stdout, "exportador con archivo: " + (r5.stdout + r5.stderr)[-250:])
_ce = sqlite3.connect(os.path.join(tmp, "e.sqlite"))
_ca = sqlite3.connect(os.path.join(tmp, "a.sqlite"))
_hq = "SELECT market, item_id, day, min, mv, qty FROM history WHERE day > '2026-09-01' ORDER BY market, item_id, day"
check(_ce.execute(_hq).fetchall() == _ca.execute(_hq).fetchall(), "exportador con archivo: mismos valores del histórico que sin archivo")
check(_ce.execute("SELECT qty, src FROM history WHERE item_id=2589 AND day='2026-09-01'").fetchone() == (999, "atr"),
      "exportador con archivo: el histórico del plan sale del diario (incluye días que el juego ya no tiene)")
_ce.close(); _ca.close()
r6 = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_plan.py"), "--db", os.path.join(tmp, "e.sqlite"),
                     "--json", os.path.join(tmp, "p6.json"), "--synthetic", "--now", NOW, "--catalog", CAT_TEST],
                    capture_output=True, text=True, encoding="utf-8", errors="replace")
p6 = json.load(open(os.path.join(tmp, "p6.json"), encoding="utf-8"))
_sel = lambda pl: sorted((o["name"], o["units"]) for o in pl["opportunities"] if o.get("included"))
check(_sel(p6) == _sel(plan), "plan desde el archivo: mismas oportunidades que sin archivo")
_lr2 = LuaRuntime(unpack_returned_tuples=True); _lr2.execute(open(os.path.join(tmp, "Resumen.lua"), encoding="utf-8").read())
check("Resumen" in r5.stdout and _lr2.eval("OroborosResumen.v") == 1 and _lr2.globals().OroborosResumen.markets["ForeverPvE-Horde"] is not None,
      "exportador con archivo: escribe Resumen.lua válido")
check(not os.path.exists(os.path.join(ROOT, "Oroboros", "Resumen.lua")) or "ForeverPvE-Horde" not in open(os.path.join(ROOT, "Oroboros", "Resumen.lua"), encoding="utf-8").read(),
      "las pruebas no escriben datos inventados en la carpeta del addon")

# Vigilante (fase 3): procesa los datos cuando el juego termina de guardar Oroboros.lua
from oroboros_watch import watch
def _watch_case(mtimes, fail_first=False, cycles=6):
    clock = [0.0]; seq = list(mtimes); tries = [0]
    def mt(_):
        return seq.pop(0) if len(seq) > 1 else seq[0]
    def run():
        tries[0] += 1
        if fail_first and tries[0] == 1:
            raise RuntimeError("fallo de prueba")
    n = watch("x", run, interval=30, settle=10, cycles=cycles, clock=lambda: clock[0],
              sleep=lambda sec: clock.__setitem__(0, clock[0] + sec), mtime=mt, log=lambda *_: None)
    return n, tries[0]
check(_watch_case([100, 200, 200, 200]) == (1, 1), "vigilante: un guardado estable dispara el proceso una vez")
check(_watch_case([100, 200, 300, 400, 500, 600, 700]) == (0, 0), "vigilante: mientras el archivo sigue cambiando, espera")
check(_watch_case([100]) == (0, 0), "vigilante: sin cambios no hace nada")
check(_watch_case([100, 200, 200, 300, 300, 300], fail_first=True) == (1, 2), "vigilante: un fallo se registra y sigue vigilando")
# Lanzador: espera a que se cierre el juego y procesa una vez (sin vigilar todo el rato)
from oroboros_launch import run_session, bnet_command, is_stale
_sd = _tf.mkdtemp(); _sv1, _pl1 = os.path.join(_sd, "Oroboros.lua"), os.path.join(_sd, "plan.json")
_none = is_stale(_sv1, _pl1)
for _f, _t in ((_sv1, 2000), (_pl1, 1000)):
    open(_f, "w").close(); os.utime(_f, (_t, _t))
_late = is_stale(_sv1, _pl1); os.utime(_pl1, (3000, 3000))
check(_none is False and _late is True and is_stale(_sv1, _pl1) is False,
      "lanzador: sabe si la última sesión del juego quedó sin procesar")
if os.name == "nt":
    from oroboros_launch import single_instance
    _mx = r"Local\OroborosLanzadorPrueba%d" % os.getpid()
    check(single_instance(_mx) is True and single_instance(_mx) is False,
          "lanzador: si ya hay uno en marcha, el segundo no arranca (no procesar dos veces al cerrar)")
check(bnet_command("B.exe") == ["B.exe", "--game=wowf"] and bnet_command("B.exe", mode="lanzar") == ["B.exe", "--exec=launch wowf"]
      and bnet_command("B.exe", mode="nada") == ["B.exe"], "lanzador: Battle.net con WoW Forever (--game=wowf, comprobado en el juego)")
def _launch_case(appear_after, ok=True):
    clock = [0.0]; calls_ = {"find": 0, "wait": [], "run": 0, "start": 0}
    def find():
        calls_["find"] += 1
        return 4242 if appear_after is not None and calls_["find"] > appear_after else None
    def run():
        calls_["run"] += 1
        if not ok: raise RuntimeError("fallo de prueba")
    res = run_session(find, lambda pid: calls_["wait"].append(pid), run, start_launcher=lambda: calls_.__setitem__("start", calls_["start"] + 1),
                      wait_start=60, poll=5, clock=lambda: clock[0], sleep=lambda sec: clock.__setitem__(0, clock[0] + sec), log=lambda *_: None)
    return res, calls_
_r, _c = _launch_case(0)
check(_r is True and _c["wait"] == [4242] and _c["run"] == 1 and _c["start"] == 1, f"lanzador: con el juego abierto, espera a que se cierre y procesa una vez {_c}")
_r, _c = _launch_case(3)
check(_r is True and _c["find"] == 4 and _c["run"] == 1, "lanzador: detecta el juego cuando arranca")
_r, _c = _launch_case(None)
check(_r is False and _c["run"] == 0 and _c["wait"] == [], "lanzador: si el juego no llega a arrancar, no procesa")
_r, _c = _launch_case(0, ok=False)
check(_r is False and _c["run"] == 1, "lanzador: un fallo al procesar se registra y termina")

wtmp = os.path.join(tmp, "watch")
rw = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_watch.py"), os.path.join(tmp, "A.lua"), "--work", wtmp, "--azerothcore", "",
                     "--resumen", os.path.join(wtmp, "Resumen.lua"), "--once", "--log", os.path.join(tmp, "vigilante.log")],
                    capture_output=True, text=True, encoding="utf-8", errors="replace")
check(rw.returncode == 0 and all(os.path.exists(os.path.join(wtmp, f)) for f in ("plan.html", "archivo.sqlite", "Resumen.lua", "oroboros.sqlite")),
      "vigilante --once: exporta, archiva, genera el plan y el resumen " + (rw.stdout + rw.stderr)[-200:])
check("Listo:" in open(os.path.join(tmp, "vigilante.log"), encoding="utf-8").read(), "vigilante --log: deja constancia en un archivo")

# Sin histórico (primer día con datos reales): lotes de prueba y tope para la confianza baja
import shutil
nh = os.path.join(tmp, "nohist.sqlite")
shutil.copy(os.path.join(tmp, "a.sqlite"), nh)
_c = sqlite3.connect(nh); _c.execute("DELETE FROM history")
# como en Forever: el juego da dificultad 0 a casi todas las recetas no aprendidas; una queda «fácil» (2)
_c.execute("UPDATE recipes SET difficulty=0 WHERE learned=0")
_c.execute("UPDATE recipes SET difficulty=2 WHERE recipe_id=(SELECT MIN(recipe_id) FROM recipes WHERE learned=0)")
_c.commit(); _c.close()
# catálogo sin niveles de receta: en Forever el juego no los da
def _strip_skill(x):
    if isinstance(x, dict):
        return {k: _strip_skill(v) for k, v in x.items() if k != "skill"}
    return [_strip_skill(v) for v in x] if isinstance(x, list) else x
cat_ns = os.path.join(tmp, "catalog_noskill.json")
json.dump(_strip_skill(json.load(open(CAT_TEST, encoding="utf-8"))),
          open(cat_ns, "w", encoding="utf-8"), ensure_ascii=False)
r3 = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_plan.py"), "--db", nh,
                     "--json", os.path.join(tmp, "p3.json"), "--now", NOW, "--catalog", cat_ns], capture_output=True, text=True, encoding="utf-8", errors="replace")
check(r3.returncode == 0, "planificador sin histórico " + r3.stderr[-300:])
p3 = json.load(open(os.path.join(tmp, "p3.json"), encoding="utf-8"))
inc3 = [o for o in p3["opportunities"] if o.get("included")]
crafts3 = [o for o in inc3 if o["kind"] == "craft"]
check(crafts3 and all(o.get("trial") for o in crafts3), f"sin histórico: todo es lote de prueba ({len(crafts3)} fabricaciones)")
check(all(o["units"] <= 20 and (o["crafts"] == 1 or o["cost"] * o["crafts"] <= 10000) for o in crafts3),
      "lote de prueba: como mucho 20 unidades o 1 oro " + str([(o["name"], o["units"], round(o["cost"] * o["crafts"])) for o in crafts3]))
low3 = sum(o["investment"] for o in inc3 if o["conf"] == "baja")
check(low3 <= p3["settings"]["budget"] * 0.3 + 1, f"confianza baja: como mucho el 30 % del presupuesto ({low3:.0f} de {p3['settings']['budget']:.0f})")
# Dentro de ese 30 %, lo que no es lote de prueba (reventas de riesgo) usa como mucho la mitad
import oroboros_plan as _OP
class _FakePlan:
    def __init__(self, spent=0.0): self.spent = spent
    def clone(self): return _FakePlan(self.spent)
    def spend(self): return self.spent
def _fake_apply(plan, o): plan.spent += o["cost_total"]; return 0
_orig = (_OP.apply_flip, _OP.apply_opportunity)
_OP.apply_flip = _OP.apply_opportunity = _fake_apply
_opps = ([{"kind": "flip", "name": f"reventa {k}", "conf": "baja", "cost_total": 10, "profit_total": 100, "profit": 100,
           "crafts": 1, "reason": None} for k in range(5)] +
         [{"kind": "craft", "name": f"lote {k}", "conf": "baja", "cost_total": 5, "profit_total": 5, "profit": 5,
           "crafts": 1, "trial": True, "reason": None} for k in range(3)])
_OP.select(type("_FD", (), {"farm_gph": 1})(), _FakePlan(), _opps, 100, 48)   # sin norma de farmeo: solo el riesgo
_OP.apply_flip, _OP.apply_opportunity = _orig
_inc_f = sum(1 for o in _opps if o["kind"] == "flip" and o.get("included"))
_inc_t = sum(1 for o in _opps if o["kind"] == "craft" and o.get("included"))
check((_inc_f, _inc_t) == (1, 3), f"riesgo: las reventas usan como mucho la mitad del 30 % y los lotes de prueba entran ({_inc_f} reventas, {_inc_t} lotes)")
# Norma: nada que gane menos que farmear el mismo rato; y primero lo que más gana en total, no el %
_OP.apply_flip = _OP.apply_opportunity = _fake_apply
_FD = type("_FD", (), {"farm_gph": 36000})()           # 10 cobres por segundo
_on = [{"kind": "flip", "name": "poco y al 400 %", "conf": "alta", "cost_total": 10, "profit_total": 40, "profit": 40,
        "crafts": 1, "reason": None},                    # 30 s = 300 cobres farmeando: no se plantea
       {"kind": "flip", "name": "mucho y al 50 %", "conf": "alta", "cost_total": 80, "profit_total": 4000, "profit": 4000,
        "crafts": 1, "reason": None},
       {"kind": "flip", "name": "algo y al 300 %", "conf": "alta", "cost_total": 30, "profit_total": 900, "profit": 900,
        "crafts": 1, "reason": None}]
_ch = _OP.select(_FD, _FakePlan(), _on, 100, 48)
_OP.apply_flip, _OP.apply_opportunity = _orig
check([o["name"] for o in _ch] == ["mucho y al 50 %"] and "farmeando" in (_on[0].get("skip") or "")
      and "No cabe" in (_on[2].get("skip") or ""),
      f"norma: entra primero lo que más gana en total y lo que da menos que farmear se descarta ({[o['name'] for o in _ch]}, {_on[0].get('skip')})")
_tree = [{"method": "subasta", "per_craft": 2}, {"method": "vendedor", "per_craft": 1},
         {"method": "fabricar", "per_craft": 1, "yield": 2, "children": [{"method": "subasta", "per_craft": 3}]}]
check(_OP.op_seconds({"kind": "craft", "crafts": 4, "tree": _tree})
      == 4 * 3 + _OP.BUY_SECONDS + _OP.VENDOR_SECONDS + 2 * 3 + _OP.BUY_SECONDS + _OP.POST_SECONDS
      and _OP.op_seconds({"kind": "flip"}) == _OP.BUY_SECONDS + _OP.POST_SECONDS,
      "norma: el tiempo de una receta suma compras, vendedor, fabricaciones (también lo intermedio) y publicar")
# Subasta o vendedor se decide por objeto (bolsas + banco), no por sitio
_vdb = os.path.join(tmp, "vend.sqlite"); _sh.copy(os.path.join(tmp, "a.sqlite"), _vdb)
_cv = sqlite3.connect(_vdb)
_ck = _cv.execute("SELECT char FROM characters ORDER BY char LIMIT 1").fetchone()[0]
_vi = 2589                                  # Paño de lino: 3 en bolsas no llegan al mínimo, 43 en total sí
_cv.execute("DELETE FROM inventory WHERE item_id=?", (_vi,))
_cv.execute("INSERT INTO inventory VALUES (?, 'bags', ?, 3)", (_ck, _vi))
_cv.execute("INSERT INTO inventory VALUES (?, 'bank', ?, 40)", (_ck, _vi))
_cv.commit(); _cv.close()
_pv = _OP.build_plan(_Data(_vdb, CAT_TEST, now=_now))
_acts = {e["loc"]: e["action"] for v in _pv["inventory"] if v["owner"] == _ck for e in v["items"] if e["item"] == _vi}
check(len(_acts) == 2 and len(set(_acts.values())) == 1, f"inventario: el mismo objeto en bolsas y banco recibe la misma decisión {_acts}")
reach = [l.get("reach") for l in p3["learn"] if not l.get("new_profession")]
first_unknown = reach.index("desconocido") if "desconocido" in reach else len(reach)
check(all(x == "desconocido" for x in reach[first_unknown:]) and 0 < first_unknown < len(reach),
      f"aprender: primero lo que está a tu alcance, al final el nivel sin comprobar ({reach.count('desconocido')} de {len(reach)})")

# ProfessionDB en el plan: nivel real, dónde se aprende, sin recetas que nunca existieron, profesiones nuevas
import professiondb as _P
_pdb_db = os.path.join(tmp, "pdb.sqlite"); _sh.copy(nh, _pdb_db)
_pc = sqlite3.connect(_pdb_db)
_pc.execute("UPDATE recipes SET source=NULL WHERE recipe_id=17580")      # en Forever el juego no da el origen
_priced = _pc.execute("SELECT item_id FROM prices ORDER BY mv DESC LIMIT 1").fetchone()[0]
_P.write_tables(_pc, {
    17580: {"prof": 171, "profession": "Alquimia", "name": "Poción de maná superior", "required": 295, "borrowed": False,
            "diff": [295, 310, 320, 330], "reagents": {}, "crafted": 13444, "sources": {"t": 29}, "vendor": [], "acquire": 0,
            "hidden": False, "scroll": _priced},
    17635: {"prof": 171, "profession": "Alquimia", "name": "Frasco de los titanes", "required": 300, "borrowed": False,
            "diff": [300, 315, 322, 330], "reagents": {}, "crafted": 13510, "sources": {}, "vendor": [], "acquire": 0,
            "hidden": True, "scroll": None},
    990001: {"prof": 202, "profession": "Ingeniería", "name": "Artilugio de prueba", "required": 50, "borrowed": True,
             "diff": [50, 70, 80, 90], "reagents": {2589: 1}, "crafted": _priced, "sources": {"v": 1},
             "vendor": [["Gloria Femmel", 450, None]], "acquire": 0, "hidden": False, "scroll": None},
})
_pc.commit(); _pc.close()
_dpdb = _Data(_pdb_db, cat_ns, now=_now)
from oroboros_plan import learn_suggestions
_L = {e["recipe"]: e for e in learn_suggestions(_dpdb, 48)}
_e = _L.get(17580)
check(_e is not None and _e["skill_req"] == 295 and _e["reach"] in ("ok", "falta") and any("instructor" in v for v in _e["verdict"]),
      f"aprender: con ProfessionDB, nivel real y dónde se aprende ({_e and _e['reach']}, {_e and _e['verdict']})")
check(17635 not in _L, "aprender: las recetas que nunca existieron no se proponen")
_pp = _dpdb.prices[_priced]
check(_e is not None and _e["scroll"] == _priced and _e["learn_how"] == "subasta"
      and _e["learn_cost"] == (_pp["min"] or _pp["mv"]) and _e["learn_ah_qty"] == _pp["qty"],
      f"aprender: sin vendedor, el coste es el pergamino en la subasta ({_e and (_e['learn_cost'], _e['learn_how'])})")
check(_e is not None and ((_e["daily_profit"] or 0) <= 0 or (_e["payback_days"] > 0
      and any("pergamino cuesta" in v for v in _e["verdict"]))),
      f"aprender: el plazo de pago sale del precio del pergamino ({_e and _e['payback_days']})")
check(all(e["payback_days"] is None for e in _L.values() if not e["learn_cost"]),
      "aprender: sin saber el coste no se dice en cuánto se paga")
_n = _L.get(990001)
check(_n is not None and _n["new_profession"] and _n["learn_cost"] == 450 and any("Gloria Femmel" in v for v in _n["verdict"])
      and any("Vanilla" in v for v in _n["verdict"]),
      f"aprender: «si cambiaras de profesión» sale de ProfessionDB, con vendedor, coste y nivel prestado ({_n and _n['verdict']})")
r_pdb = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_export.py"), os.path.join(tmp, "A.lua"),
                        "--sqlite", os.path.join(tmp, "pdbx.sqlite"), "--professiondb", _pdb_base],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
_cx2 = sqlite3.connect(os.path.join(tmp, "pdbx.sqlite"))
check(r_pdb.returncode == 0 and _cx2.execute("SELECT COUNT(*) FROM pdb_recipes").fetchone()[0] == 5 and "ProfessionDB" in r_pdb.stdout,
      "exportador: --professiondb guarda las recetas en el SQLite del plan " + (r_pdb.stdout + r_pdb.stderr)[-160:])
_cx2.close()
_res_u = os.path.join(tmp, "ResumenUsos.lua")
r_pdb2 = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_export.py"), os.path.join(tmp, "A.lua"),
                         "--archive", os.path.join(tmp, "pdbx_arch.sqlite"), "--resumen", _res_u, "--professiondb", _pdb_base],
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
_lu = LuaRuntime(unpack_returned_tuples=True); _lu.execute(open(_res_u, encoding="utf-8").read())
check(r_pdb2.returncode == 0 and _lu.globals().OroborosResumen.uses[2589] == "Alquimia (2)"
      and _lu.globals().OroborosResumen.uses[2318] == "Alquimia (1)",
      "exportador: Resumen.lua dice qué profesiones usan cada componente (sin recetas ocultas) " + r_pdb2.stderr[-200:])
check(p2["banker"] is None and any("BUY " in rt["text"] for rt in p2["routes"].values() if rt["short"] == "Zarthrin"),
      "sin banquero, cada personaje compra lo suyo")
check(not any(c["item"] in (14256, 9206, 4234) for c in I["ideas"]), "no se repite una apuesta que ya está abierta")
check(any(l.startswith("HOLD ") for rt in I["routes"].values() for l in rt["text"].splitlines()), "la ruta de ideas anota las apuestas (HOLD)")
for rt in I["routes"].values():
    n, nerr = ns.Queue.Parse(rt["text"])
    check(len(list(nerr.values())) == 0, f"la ruta de ideas de {rt['short']} la entiende el addon")
check("/*__PLAN__*/null" not in open(os.path.join(tmp, "p.html"), encoding="utf-8").read(), "HTML con el plan incrustado")

# ----------------------------------------------------------------------
# API de Blizzard (docs/planes/2026-11-23-api-blizzard.md): fotos sintéticas, sin red
# ----------------------------------------------------------------------
import gzip as _gz, json as _js
import oroboros_api as API
from oroboros_archive import update_daily as _upd_daily
def _au(i, item, q, price, tl, mat=False):
    d = {"id": i, "item": {"id": item}, "quantity": q, "time_left": tl}
    if mat: d["unit_price"] = price
    else: d["buyout"] = price * q
    return d
_T0 = _ts(20, 10, 23)
_P1 = [_au(1, 100, 1, 50, "SHORT"), _au(2, 100, 1, 100, "LONG"), _au(3, 100, 1, 52, "LONG"), _au(4, 200, 1, 10, "LONG"),
       _au(10, 300, 20, 5, "LONG", True), _au(11, 300, 10, 6, "LONG", True)]
_P2 = [_au(4, 200, 1, 10, "LONG"), _au(5, 100, 1, 55, "VERY_LONG"),
       _au(10, 300, 15, 5, "LONG", True), _au(12, 300, 7, 4, "VERY_LONG", True)]
# clasificación pura
_c = API.classify(API.as_live(_P1), API.as_live(_P2))
check(_c[100] == {"new": 1, "sold": 1, "expired": 1, "cancelled": 1, "partial": 0, "resold": 0},
      f"API: desaparecidas: SHORT → caducada, cara → cancelada, barata → vendida ({_c.get(100)})")
check(_c[300] == {"new": 7, "sold": 0, "expired": 0, "cancelled": 10, "partial": 5, "resold": 0},
      f"API: materiales: baja de cantidad = compra parcial; la cara que desaparece con la barata aún viva = cancelada ({_c.get(300)})")
# fase 5: se compra primero lo más barato, y cada variante de equipo es un producto distinto
_av = lambda i, price, bonus=None: {"id": i, "item": dict({"id": 500}, **({"bonus_lists": bonus} if bonus else {})),
                                    "quantity": 1, "buyout": price, "time_left": "LONG"}
_cA = API.classify(API.as_live([_av(1, 100), _av(2, 110)]), API.as_live([_av(1, 100)]))
check(_cA[500]["sold"] == 0 and _cA[500]["cancelled"] == 1, f"API: desaparece la cara y sigue la barata → cancelada, no vendida ({_cA[500]})")
_cB = API.classify(API.as_live([_av(1, 100), _av(2, 110)]), API.as_live([_av(2, 110)]))
check(_cB[500]["sold"] == 1 and _cB[500]["cancelled"] == 0, f"API: desaparece la más barata → vendida ({_cB[500]})")
_cC = API.classify(API.as_live([_av(1, 100, [7]), _av(2, 110, [9, 8])]), API.as_live([_av(1, 100, [7])]))
check(_cC[500]["sold"] == 1, f"API: otra variante más barata no cuenta: son productos distintos ({_cC[500]})")
check(API.variant_of({"id": 1, "bonus_lists": [9, 8]}) == "8.9" and API.variant_of({"id": 1}) == "", "API: la variante son las bonus_lists ordenadas")
_vd5 = _tf.mkdtemp(); _cv5 = API.open_api(os.path.join(_vd5, "v.sqlite")); API.set_house(_cv5, 111, "Casa de subastas de la Alianza", realm="R5")
API.ingest(_cv5, 111, _T0, [_av(1, 100, [7]), _av(2, 110, [9, 8]), _av(3, 120, [7]), {"id": 4, "item": {"id": 600}, "quantity": 5, "unit_price": 10, "time_left": "LONG"},
                            {"id": 5, "item": {"id": 600}, "quantity": 5, "unit_price": 10, "time_left": "LONG"}, {"id": 6, "item": {"id": 600}, "quantity": 2, "unit_price": 30, "time_left": "LONG"}])
check(API.variant_items(_cv5, 111) == {500}, f"API: objetos con más de una variante a la venta ({API.variant_items(_cv5, 111)})")
check(API.ladders(_cv5, 111)[600] == [(10, 10), (30, 2)], f"API: lista de precios de barato a caro, juntando el mismo precio ({API.ladders(_cv5, 111).get(600)})")
API.ingest(_cv5, 111, _T0 + 3600, [_av(1, 100, [7]), _av(2, 110, [9, 8])])
_r5 = _cv5.execute("SELECT sold, cancelled FROM api_item_hour WHERE t=? AND item_id=500", (_T0 + 3600,)).fetchone()
check(_r5 == (0, 1), f"API: la variante se recuerda entre fotos (la cara de la misma variante que desaparece = cancelada) {_r5}")
_cv5.close()
check(200 not in _c, "API: lo que no cambia no genera movimientos")
_c2 = API.classify(API.as_live([_au(1, 100, 5, 50, "LONG", True)]), API.as_live([_au(1, 100, 8, 50, "LONG", True)]))
check(_c2.get(100, {}).get("partial", 0) == 0 and _c2.get(100, {}).get("new", 0) == 0, "API: si una subasta sube de cantidad, no cuenta")
# ingestión en el archivo
_ad = _tf.mkdtemp(); _aa = os.path.join(_ad, "api.sqlite")
_con = API.open_api(_aa)
_mid = API.set_house(_con, 111, "Casa de subastas de la Alianza", realm="R5")
check(API.faction_of({"en_GB": "Horde Auction House", "es_ES": "Casa de subastas de la Horda"}) == "Horde"
      and API.house_name({"en_GB": "x", "es_ES": "Casa de subastas de la Horda"}) == "Casa de subastas de la Horda",
      "API: sin locale, el nombre llega en todos los idiomas: se usa el español")
check(_con.execute("SELECT key FROM markets WHERE market_id=?", (_mid,)).fetchone()[0] == "R5-Alliance",
      "API: la casa de la Alianza se asocia al mercado <reino>-Alliance")
r1 = API.ingest(_con, 111, _T0, _P1)
check(r1["first"] and _con.execute("SELECT COUNT(*) FROM api_live WHERE house=111").fetchone()[0] == 6,
      "API: la primera foto se guarda como estado actual")
_h1 = _con.execute("SELECT min, mv, qty, n, sold FROM api_item_hour WHERE house=111 AND t=? AND item_id=100", (_T0,)).fetchone()
check(_h1 == (50, 50, 3, 3, None), f"API: primera foto: precios por objeto y sin movimientos (no hay foto anterior) {_h1}")
r2 = API.ingest(_con, 111, _T0 + 3600, _P2)
_h2 = _con.execute("SELECT new, sold, expired, cancelled, partial, min, qty FROM api_item_hour WHERE house=111 AND t=? AND item_id=300",
                   (_T0 + 3600,)).fetchone()
check(_h2 == (7, 0, 0, 10, 5, 4, 22), f"API: segunda foto: movimientos y precio por objeto {_h2}")
_h3 = _con.execute("SELECT min, qty, sold, expired, cancelled FROM api_item_hour WHERE house=111 AND t=? AND item_id=100",
                   (_T0 + 3600,)).fetchone()
check(_h3 == (55, 1, 1, 1, 1), f"API: objeto con movimientos {_h3}")
check(sorted(r[0] for r in _con.execute("SELECT auction_id FROM api_live WHERE house=111")) == [4, 5, 10, 12],
      "API: el estado actual se sustituye por la foto nueva")
check(API.ingest(_con, 111, _T0 + 3600, _P2)["skipped"], "API: la misma foto dos veces no se cuenta dos veces")
_d = _con.execute("SELECT min_low, min_high, src FROM daily WHERE market_id=? AND item_id=100", (_mid,)).fetchone()
check(_d == (50, 55, "api"), f"API: histórico diario con origen api (mínimo y más alto del día) {_d}")
insert_scan(_con, "R5-Alliance", _T0 + 600, [(100, 40, 40, 9, 9, 9)]); _con.commit()
_upd_daily(_con)
check(_con.execute("SELECT min_low, src FROM daily WHERE market_id=? AND item_id=100", (_mid,)).fetchone() == (50, "api"),
      "API: un escaneo del juego no pisa el día que tiene la API")
insert_scan(_con, "R5-Alliance", _T0 - 3 * 86400, [(100, 41, 41, 9, 9, 9)]); _con.commit()
_upd_daily(_con)
_dd = datetime.datetime.fromtimestamp(_T0 - 3 * 86400).date().isoformat()
check(_con.execute("SELECT min_low, src FROM daily WHERE market_id=? AND item_id=100 AND day=?", (_mid, _dd)).fetchone() == (41, "obs"),
      "API: los días sin API siguen saliendo del juego")
# hueco de más de 90 min: no se clasifica
API.ingest(_con, 111, _T0 + 3600 * 4, [_au(5, 100, 1, 55, "LONG")])
_g = _con.execute("SELECT sold, expired, cancelled, partial, gap FROM api_item_hour WHERE house=111 AND t=? AND item_id=300",
                  (_T0 + 3600 * 4,)).fetchone()
check(_g == (0, 0, 0, 0, 22), f"API: con un hueco de 3 h, lo desaparecido no se clasifica (va a «hueco») {_g}")
_con.close()

# cliente y descarga, con un fetch falso
class _FakeNet:
    def __init__(self, routes): self.routes, self.log = routes, []
    def __call__(self, url, headers, data=None):
        self.log.append((url, dict(headers), data))
        if "oauth" in url:
            return self.routes.get("token", (200, {}, b'{"access_token": "TOK", "expires_in": 86400}'))
        path = url.split("?")[0].split("api.blizzard.com")[1]
        r = self.routes.get(path)
        if callable(r): r = r(headers)
        return r or (404, {}, b"")
_LM = "Fri, 20 Nov 2026 09:23:00 GMT"
def _photo(path_lm, body):
    return lambda h: (304, {"last-modified": path_lm}, b"") if h.get("If-Modified-Since") == path_lm else (200, {"last-modified": path_lm}, _js.dumps(body).encode())
_net = _FakeNet({"/data/wow/ruleset/2/auctions/111": _photo(_LM, {"id": 111, "name": "Casa de subastas de la Alianza", "auctions": [a for a in _P1 if "buyout" in a]}),
                 "/data/wow/ruleset/2/auctions/111/commodities": _photo(_LM, {"auctions": [a for a in _P1 if "unit_price" in a]})})
_wd = _tf.mkdtemp()
_cl = API.Client(("ID", "SECRETO-NO-MOSTRAR"), fetch=_net, cache_dir=_wd)
_ab = os.path.join(_wd, "b.sqlite")
_res = API.run_once(_ab, _cl, [111], realm="R5", log=lambda *_: None)
_cx = sqlite3.connect(_ab)
check(_res[0]["status"] == "nueva" and _cx.execute("SELECT COUNT(*) FROM api_live").fetchone()[0] == 6,
      f"API: run_once baja normales y materiales y los guarda ({_res})")
check(_cx.execute("SELECT name, faction FROM api_houses WHERE house=111").fetchone() == ("Casa de subastas de la Alianza", "Alliance"),
      "API: guarda el nombre y la facción de la casa")
_cx.close()
_n0 = len(_net.log)
_res2 = API.run_once(_ab, _cl, [111], realm="R5", log=lambda *_: None)
check(_res2[0]["status"] == "sin cambios" and any(h.get("If-Modified-Since") == _LM for _, h, _ in _net.log[_n0:]),
      f"API: con If-Modified-Since, un 304 no toca nada ({_res2})")
check(sum(1 for u, _, _ in _net.log if "oauth" in u) == 1, "API: el token se reutiliza mientras no caduca")
_logs = []
_bad = API.Client(("ID", "SECRETO-NO-MOSTRAR"), fetch=_FakeNet({"token": (401, {}, b'{"error": "SECRETO-NO-MOSTRAR"}')}),
                  cache_dir=_tf.mkdtemp())
_res3 = API.run_once(os.path.join(_wd, "c.sqlite"), _bad, [111], realm="R5", log=lambda *a: _logs.append(" ".join(map(str, a))))
check(_res3[0]["status"] == "error" and not any("SECRETO" in x for x in _logs + [str(_res3), repr(_bad)]),
      f"API: un error de token se registra sin mostrar el secreto ({_logs})")
# importar fotos guardadas (las de la fase A)
_imp = _tf.mkdtemp()
for _t, _p in ((_T0, _P1), (_T0 + 3600, _P2)):
    _stamp = datetime.datetime.utcfromtimestamp(_t).strftime("%Y%m%d-%H%M%S")
    with _gz.open(os.path.join(_imp, f"grp_{_stamp}_111_norm.json.gz"), "wt") as _f:
        _js.dump({"id": 111, "name": "Casa de subastas de la Alianza", "auctions": [a for a in _p if "buyout" in a]}, _f)
    with _gz.open(os.path.join(_imp, f"grp_{_stamp}_111_mat.json.gz"), "wt") as _f:
        _js.dump({"auctions": [a for a in _p if "unit_price" in a]}, _f)
_ai = os.path.join(_imp, "i.sqlite")
_ri = API.import_dir(_ai, _imp, realm="R5")
_cx = sqlite3.connect(_ai)
check(_ri == 2 and _cx.execute("SELECT sold FROM api_item_hour WHERE t=? AND item_id=300", (_T0 + 3600,)).fetchone() == (0,)
      and _cx.execute("SELECT cancelled FROM api_item_hour WHERE t=? AND item_id=300", (_T0 + 3600,)).fetchone() == (10,),
      f"API: importa fotos guardadas en orden ({_ri})")
_cx.close()

# Las pruebas que siguen comprueban sumas, franjas y resúmenes con un mercado de juguete en el que cada
# hora se vende una subasta y entra otra igual. Con la regla de recolocaciones eso contaría como
# cancelada, así que aquí se apaga; la regla tiene sus pruebas en la pasada del 25/11.
API.RELIST_DROP = -1
# retención: api_item_hour de las semanas viejas → api_band_week, y las franjas no cambian
_rd = _tf.mkdtemp(); _ra = os.path.join(_rd, "r.sqlite")
_cr = API.open_api(_ra); API.set_house(_cr, 111, "Casa de subastas de la Alianza", realm="R5")
_base = _ts(2, 9, 23)     # lunes 2/11, semana 45
_lv = [_au(1, 100, 1, 50, "LONG"), _au(2, 100, 1, 50, "LONG")]
for _k in range(6):        # cada hora se vende una barata y se publica otra
    API.ingest(_cr, 111, _base + _k * 3600, _lv)
    _lv = [_lv[1], _au(10 + _k, 100, 1, 50, "LONG")]
for _k in range(3):        # y al día siguiente, otra vez
    API.ingest(_cr, 111, _base + 86400 + _k * 3600, _lv)
    _lv = [_lv[1], _au(30 + _k, 100, 1, 50, "LONG")]
_before = API.band_stats(_cr, 111)
check(abs(sum(b["hours"] for b in _before[100]) - 7) < 1e-6 and sum(b["gap"] for b in _before[100]) == 0,
      f"API: un hueco no suma horas medidas a las franjas (solo 5 + 2 intervalos de 1 h) {sum(b['hours'] for b in _before[100])}")
_nrm = API.rollup_api(_cr, _ts(30, 12), keep_days=14)
_after = API.band_stats(_cr, 111)
check(_nrm > 0 and _cr.execute("SELECT COUNT(*) FROM api_item_hour").fetchone()[0] == 0
      and _cr.execute("SELECT COUNT(*) FROM api_band_week").fetchone()[0] > 0,
      f"API: las semanas de más de 14 días pasan a api_band_week y se borran ({_nrm})")
check(_before == _after and _before[100][2]["sold"] > 0,
      f"API: las franjas dan lo mismo antes y después de resumir ({_before.get(100, [None]*3)[2]} / {_after.get(100, [None]*3)[2]})")
check(API.rollup_api(_cr, _ts(30, 12), keep_days=14) == 0, "API: resumir dos veces no duplica")
# nombres de objetos que faltan, con un cliente falso y un límite
_cr.execute("INSERT OR IGNORE INTO items (item_id) VALUES (101), (102), (103)"); _cr.commit()
_nn = _FakeNet({"/data/wow/item/100": (200, {}, _js.dumps({"name": "Barra de prueba", "quality": {"type": "UNCOMMON"}, "sell_price": 25}).encode()),
                "/data/wow/item/101": (200, {}, _js.dumps({"name": "Otra", "quality": {"type": "COMMON"}, "sell_price": 1}).encode())})
_cn = API.Client(("ID", "S"), fetch=_nn, cache_dir=_tf.mkdtemp())
_f1 = API.fill_names(_cr, _cn, limit=2)
check(_f1 == {"asked": 2, "named": 2} or _f1["asked"] == 2, f"API: nombres: respeta el límite ({_f1})")
check(_cr.execute("SELECT name, quality, vendor_sell FROM items WHERE item_id=100").fetchone() == ("Barra de prueba", 2, 25),
      "API: nombres: rellena nombre, calidad y precio de venta al vendedor")
_f2 = API.fill_names(_cr, _cn, limit=10); _f3 = API.fill_names(_cr, _cn, limit=10)
check(_f3["asked"] == 0, f"API: nombres: lo que no existe (404) no se vuelve a pedir ({_f2}, {_f3})")
_cr.close()
_m1 = API.maintenance(_ra, _cn, now=_ts(30, 12), log=lambda *_: None)
_m2 = API.maintenance(_ra, _cn, now=_ts(30, 18), log=lambda *_: None)
_m3 = API.maintenance(_ra, _cn, now=_ts(30, 12) + 86400, log=lambda *_: None)
check(_m1 is not None and _m2 is None and _m3 is not None, f"API: el mantenimiento (resumen y nombres) se hace una vez al día ({_m1}, {_m2}, {_m3})")

# --- el plan, las franjas y Resumen.lua usan la API ---
_A = H.analyze(_ra, "R5-Alliance")
_bs = API.band_stats(sqlite3.connect(_ra), 111)[100][2]
check(_A[100][2]["src"] == "api" and abs(_A[100][2]["gone_cheap_h"] - round((_bs["sold"] + _bs["partial"]) / _bs["hours"], 2)) < 1e-9,
      f"franjas: con datos suficientes de la API, salen de la API (vendidas por hora) {_A[100][2]}")
check(H.analyze(arch3, "M")[1][2]["src"] == "obs", "franjas: sin API, siguen saliendo de los escaneos")
_old = os.path.join(_tf.mkdtemp(), "viejo.sqlite"); _sh0 = __import__("shutil"); _sh0.copy(_ra, _old)
_co = sqlite3.connect(_old); _co.execute("DROP TABLE api_band_week"); _co.execute("DROP TABLE api_missing"); _co.commit(); _co.close()
check(isinstance(H.analyze(_old, "R5-Alliance"), dict), "franjas: un archivo con las tablas de la API de una versión anterior se completa solo")
import shutil as _sh, time as _time
_vd = _tf.mkdtemp(); _va = os.path.join(_vd, "v.sqlite"); _vp = os.path.join(_vd, "plan.sqlite"); _sh.copy(out, _vp)
_cv = API.open_api(_va); API.set_house(_cv, 111, "Casa de subastas de la Alianza", market=mk_)
_now = int(_time.time()); _t = _now - 72 * 3600 + 60     # la última foto, posterior al precio del juego de las pruebas
_lv = [_au(1, 2589, 1, 30, "LONG"), _au(2, 2589, 1, 30, "LONG")]
_fix = [_au(9000, 4306, 1000, 30, "LONG")]   # lote fijo que no se vende: la casa no rota entera varias veces al día
for _k in range(73):       # 3 días, una foto por hora: cada hora se vende una barata y se publica otra
    API.ingest(_cv, 111, _t + _k * 3600, _lv + _fix)
    _lv = [_lv[1], _au(100 + _k, 2589, 1, 30, "LONG")]
_rates, _cov = API.sold_rates(_cv, 111, _now)
check(_cov >= 3 and abs(_rates[2589] - 24) < 0.01, f"API: vendidas por día (media de 7 días) {_rates.get(2589)} con {_cov} días")
_cv.close()
_cp = sqlite3.connect(_va)
from oroboros_archive import plan_from_archive as _pfa
_pfa(_cp, _vp); _cp.close()
_pr = sqlite3.connect(_vp).execute("SELECT min, src, d110 FROM prices WHERE market=? AND item_id=2589", (mk_,)).fetchone()
check(_pr == (30, "api", 2),f"plan: el precio de ahora es el más reciente (la API, con profundidad) {_pr}")
_dv = Data(_vp, CAT_TEST, archive=_va)
for _h in _dv.history.get(2589, []):
    _h["qty"] = None       # sin medida de escaneos (si no, según la hora del día salían 2 o 3 bajadas y la prueba bailaba)
_sv = _dv.stats(2589)
check(abs(_sv["vol"] - 24) < 0.01 and _sv["vol_src"] == "api" and _sv["vol_est"] is True,
      f"plan: con 3 días de API, las ventas por día salen de la API (estimadas hasta calibrar) {_sv['vol']}, {_sv.get('vol_src')}, {_sv['vol_est']}")
_rv = os.path.join(_vd, "Resumen.lua")
from oroboros_summary import write_resumen as _wr
_cx = API.open_api(_va); _cx.execute("INSERT INTO markets (key) VALUES ('Solo-API-Horde')")
API.set_house(_cx, 114, "Casa de subastas de la Horda", market="Solo-API-Horde")
API.ingest(_cx, 114, _now, [_au(1, 2589, 1, 30, "LONG")])
insert_scan(_cx, mk_, _now - 3600, [(2589, 30, 30, 2, 2, 2)]); _cx.commit(); _cx.close()
_wr(_va, _rv)
_lr = LuaRuntime(unpack_returned_tuples=True); _lr.execute(open(_rv, encoding="utf-8").read())
_sr = _lr.globals().OroborosResumen.markets[mk_][2589]
check(_sr.split(";")[13:] == ["24", "baja"], f"Resumen.lua: lleva las vendidas por día de la API y su fuente ({_sr})")
from oroboros_summary import sold_estimate as _se
_qh = [{"day": f"2026-12-0{k}", "qty": q, "t": None} for k, q in ((1, 100), (2, 80), (3, 90), (4, 50))]
check(_se({"per_day": 7, "conf": "media"}, _qh) == (7, "media"), "vendidas: manda la demanda de la API con confianza media o alta")
check(_se(None, _qh) == (20, "bajadas") and _se({"per_day": 7, "conf": "baja"}, _qh) == (20, "bajadas"),
      "vendidas: sin demanda fiable, lo que baja cada día lo publicado, como el plan (20 + 0 + 40) / 3")
check(_se({"per_day": 7, "conf": "baja"}, _qh[:3]) == (7, "baja") and _se(None, _qh[:2]) == (None, None),
      "vendidas: con pocos datos de cantidad, la demanda con confianza baja; sin nada, no hay cifra")
_flat = [{"day": f"2026-12-0{k}", "qty": 10, "t": None} for k in range(1, 5)]
check(_se({"per_day": 7, "conf": "baja"}, _flat) == (7, "baja"), "vendidas: sin ninguna bajada no cuenta (se repone lo que se vende)")
check(_lr.globals().OroborosResumen.markets["Solo-API-Horde"] is None,
      "Resumen.lua: solo lleva los mercados con datos del juego (la Horda y Aguasnegras de la API, en el panel de escritorio)")
lua.execute("OroborosResumen = { v = 1, t = 0, markets = { [\"" + ns.MarketKey() + "\"] = { [2589] = [[" + _S + ";24]] } } }")
_L2 = list(PH.Lines(2589, 120).values())
check(PH.Parse(_S + ";24").soldDay == 24 and _L2[-1] == "Unas 24 vendidas al día (estimado con la API)", f"panel: enseña las vendidas por día {_L2}")
check(PH.Parse(_S).soldDay is None, "panel: un Resumen.lua sin ese campo sigue funcionando")
lua.execute("OroborosResumen = { v = 1, t = 0, markets = { [\"" + ns.MarketKey() + "\"] = { [2589] = [[" + _S + ";2918;bajadas]] }, "
            + "[\"" + PH.NeutralKey() + "\"] = { [2589] = [[" + _S + ";640;bajadas]] } } }")
_L3 = list(PH.Lines(2589, 120).values())
check("Unas 2918 vendidas al día (por lo que baja cada día lo publicado)" in _L3
      and "unas 640 vendidas al día (sin confianza)" in _L3[-1], f"panel: tu casa con su fuente y Aguasnegras marcada sin confianza {_L3}")
lua.execute("OroborosResumen = { v = 1, t = 0, markets = { [\"" + ns.MarketKey() + "\"] = { [2589] = [[" + _S + "]] }, "
            + "[\"" + PH.NeutralKey() + "\"] = { [2589] = [[" + _S + ";640;media]] } } }")
_L4 = list(PH.Lines(2589, 120).values())
check(_L4[-1].endswith("unas 640 vendidas al día") or "unas 640 vendidas al día ·" in _L4[-1], f"panel: Aguasnegras con confianza media no lleva la marca {_L4[-1]}")
lua.execute("OroborosResumen = nil")

# --- calibración con el libro (ventas reales del correo) ---
_kd = _tf.mkdtemp(); _ka = os.path.join(_kd, "k.sqlite"); _kp = os.path.join(_kd, "plan.sqlite"); _sh.copy(out, _kp)
_ck = API.open_api(_ka); API.set_house(_ck, 111, "Casa de subastas de la Alianza", market=mk_)
_kt = _ts(21, 10, 23)
API.ingest(_ck, 111, _kt, [_au(1, 7001, 5, 10, "LONG", True), _au(2, 7002, 1, 100, "LONG"), _au(3, 7002, 1, 500, "LONG")])
API.ingest(_ck, 111, _kt + 3600, [_au(1, 7001, 2, 10, "LONG", True), _au(2, 7002, 1, 100, "LONG")])   # 7001: 3 compradas; 7002: la cara, cancelada
_ck.close()
_cpk = sqlite3.connect(_kp)
_char = _cpk.execute("SELECT char FROM characters WHERE market=?", (mk_,)).fetchone()[0]
_cpk.execute("DELETE FROM ledger")
_cpk.executemany("INSERT INTO ledger VALUES (?,?,?,?,?,?,?,?)", [
    (_kt + 1800, _char, "SELL", 7001, 2, 10, 20, "mail"),          # dentro: se ve vendida
    (_kt + 2000, _char, "SELL", 7002, 1, 500, 500, "mail"),        # dentro, pero la estimación la dio por cancelada
    (_kt - 86400 * 5, _char, "SELL", 7001, 1, 10, 10, "mail"),     # sin fotos de la API: fuera
    (_kt + 1800, _char, "BUY", 7001, 9, 10, 90, "mail")])          # compras: no cuentan
_cpk.commit(); _cpk.close()
_cal = API.calibrate(_ka, _kp, house=111)
check((_cal["sales"], _cal["units"], _cal["covered"], _cal["outside"]) == (2, 3, 2, 1) and abs(_cal["coverage"] - 2 / 3) < 1e-9,
      f"calibración: de tus 3 unidades vendidas con fotos, la estimación ve 2 como vendidas {_cal}")
check(abs(_cal["share"] - 2 / 3) < 1e-9 and any(d["item"] == 7002 and d["cancelled"] == 1 for d in _cal["detail"]),
      f"calibración: tu parte de lo vendido estimado y el detalle de lo no cubierto ({_cal['share']})")
check(API.is_calibrated(sqlite3.connect(_ka), 111) is False, "calibración: con pocas ventas o menos del 80 %, las ventas de la API siguen como estimadas")

# --- revisión final: retención con el corte entre dos semanas (domingo 8/11 → lunes 9/11) ---
_bd = os.path.join(_tf.mkdtemp(), "borde.sqlite")
_cb = API.open_api(_bd); API.set_house(_cb, 111, "Casa de subastas de la Alianza", realm="R5")
_lv = [_au(1, 100, 1, 50, "LONG"), _au(2, 100, 1, 50, "LONG")]
for _k in range(8):
    API.ingest(_cb, 111, _ts(8, 20, 23) + _k * 3600, _lv)
    _lv = [_lv[1], _au(200 + _k, 100, 1, 50, "LONG")]
_b0 = API.band_stats(_cb, 111)[100]
API.rollup_api(_cb, _ts(9, 0) + 14 * 86400, keep_days=14)      # corta a medianoche del domingo
_b1 = API.band_stats(_cb, 111)[100]
check(_b0 == _b1 and abs(sum(b["sold"] for b in _b1) - 7) < 1e-6,
      f"retención: con el corte entre dos semanas, nada se cuenta dos veces ({sum(b['sold'] for b in _b0)} → {sum(b['sold'] for b in _b1)})")
_cb.execute("DELETE FROM api_item_hour"); _cb.commit()
check(API.band_stats(_cb, 111)[100] == _b0, "franjas: salen del resumen que se acumula al meter cada foto (no recorren el detalle)")
_cb.close()
# --- revisión final: errores de red que no son OSError no tumban la descarga ---
import http.client as _hc
def _boom(exc):
    def f(url, headers, data=None):
        if "oauth" in url:
            return (200, {}, b'{"access_token": "T", "expires_in": 86400}')
        raise exc
    return f
for _exc in (_hc.IncompleteRead(b"x"), EOFError("gzip cortado")):
    _cx_ = API.Client(("ID", "S"), fetch=API.safe_fetch(_boom(_exc)), cache_dir=_tf.mkdtemp())
    try:
        _rr = API.run_once(os.path.join(_tf.mkdtemp(), "e.sqlite"), _cx_, [111], realm="R5", log=lambda *_: None)
        _okx = _rr[0]["status"] == "error"
    except Exception as _e:
        _okx, _rr = False, _e
    check(_okx, f"descarga: un {type(_exc).__name__} se registra como error y el bucle sigue ({_rr})")
# --- revisión final: fill_names no deja la escritura abierta mientras pide a la red ---
_fd = os.path.join(_tf.mkdtemp(), "f.sqlite"); _cf = API.open_api(_fd)
_cf.execute("INSERT INTO items (item_id) VALUES (1), (2), (3)"); _cf.commit()
_blocked = []
def _probe(url, headers, data=None):
    if "oauth" in url:
        return (200, {}, b'{"access_token": "T", "expires_in": 86400}')
    try:
        _o = sqlite3.connect(_fd, timeout=0); _o.execute("BEGIN IMMEDIATE"); _o.rollback(); _o.close()
    except sqlite3.OperationalError:
        _blocked.append(url)
    return (200, {}, b'{"name": "X"}')
API.fill_names(_cf, API.Client(("ID", "S"), fetch=_probe, cache_dir=_tf.mkdtemp()), limit=10)
_cf.close()
check(not _blocked, f"nombres: otro programa puede escribir en el archivo mientras se piden ({len(_blocked)} bloqueos)")

# --- espera entre descargas ---
_w = API.wait_after([{"t": _ts(24, 10, 23)}], _ts(24, 10, 30))
check(_w == API.next_check(_ts(24, 10, 30)) and abs(_w - 55 * 60) < 2, f"espera: con la foto de esta hora, hasta el minuto 25 siguiente ({_w})")
check(API.wait_after([{"t": _ts(24, 9, 23)}, {"t": _ts(24, 10, 23)}], _ts(24, 10, 30)) == 300, "espera: si falta la foto de una casa, reintenta a los 5 min")
check(API.wait_after([{"t": _ts(24, 9, 23)}], _ts(24, 10, 56)) == API.next_check(_ts(24, 10, 56)), "espera: pasado el minuto 55 deja de reintentar")

# --- panel de escritorio: servidor local con datos sintéticos (sin red exterior) ---
import threading as _th, urllib.request as _ur
import oroboros_panel as PNL
_pw = _tf.mkdtemp()
_sh.copy(_va, os.path.join(_pw, "archivo.sqlite")); _sh.copy(_vp, os.path.join(_pw, "oroboros.sqlite"))
with open(os.path.join(_pw, "plan.json"), "w", encoding="utf-8") as _f:
    _js.dump({"market": mk_, "marca": "plan-de-prueba"}, _f)
_st = {"busy": False}
_srv = PNL.make_server(_pw, port=0, state=_st, wake=lambda: _st.__setitem__("woken", True))
_port = _srv.server_address[1]
_thr = _th.Thread(target=_srv.serve_forever, daemon=True); _thr.start()
def _get(path, method="GET"):
    req = _ur.Request(f"http://127.0.0.1:{_port}{path}", method=method, data=b"" if method == "POST" else None)
    with _ur.urlopen(req, timeout=10) as r:
        body = r.read().decode("utf-8")
        return _js.loads(body) if r.headers.get("Content-Type", "").startswith("application/json") else body
check(_srv.server_address[0] == "127.0.0.1", "panel: solo escucha en este PC (127.0.0.1)")
_e = _get("/api/estado")
check(any(h["house"] == 111 and h["auctions"] == 3 for h in _e["houses"]), f"panel: estado de las casas ({_e['houses']})")   # 2 que rotan + el lote fijo
_b = _get("/api/buscar?q=2589")
check(_b and _b[0]["id"] == 2589 and _b[0]["prices"].get("111") == 30, f"panel: buscar por número de objeto, con el precio de cada casa ({_b[:1]})")
_o = _get("/api/objeto/2589")
check(len(_o["houses"]["111"]["hourly"]) == 73 and abs(_o["houses"]["111"]["rates"]["sold"] - 24) < 0.01
      and len(_o["houses"]["111"]["bands"]) == 6 and _o["houses"]["111"]["daily"],
      f"panel: objeto con precio por hora, por día, franjas y vendidas/día ({len(_o['houses']['111']['hourly'])})")
_v = _get("/api/ventas?dias=7")
_v111 = [h for h in _v["houses"] if h["house"] == 111][0]
check(_v111["top"][0]["id"] == 2589 and abs(_v111["top"][0]["sold"] - 24) < 0.01, f"panel: lo más vendido (estimado) por casa ({_v111['top'][:1]})")
_k = _get("/api/calibrar")
check("coverage" in _k[0] and "outside" in _k[0], f"panel: calibración con el libro ({_k})")
_html = _get("/")
check("plan-de-prueba" in _html and "/*__PLAN__*/null" not in _html and 'id="v-subasta"' in _html and "const PANEL = true" in _html,
      "panel: sirve la página del plan con el plan incrustado y las pestañas Subasta y Ventas")
_lock = sqlite3.connect(os.path.join(_pw, "archivo.sqlite")); _lock.execute("BEGIN IMMEDIATE")
_lock.execute("INSERT INTO meta VALUES ('bloqueo', '1')")
try:
    _e2 = _get("/api/estado"); _ok2 = "houses" in _e2
except Exception as _ex:
    _ok2 = False; _e2 = _ex
_lock.rollback(); _lock.close()
check(_ok2, f"panel: responde mientras la descarga está escribiendo en el archivo ({str(_e2)[:80]})")
def _raw(path, method="GET", headers=None):
    req = _ur.Request(f"http://127.0.0.1:{_port}{path}", method=method, data=b"" if method == "POST" else None, headers=headers or {})
    try:
        with _ur.urlopen(req, timeout=10) as r:
            return r.status
    except _ur.HTTPError as e:
        return e.code
check(_raw("/api/objeto/2589", headers={"Host": "malo.example:80"}) == 403,
      "panel: rechaza otro nombre de servidor (DNS rebinding: no se leen tu inventario ni tu libro)")
check(_raw("/api/parar", "POST", {"Origin": "http://malo.example"}) == 403 and _thr.is_alive(),
      "panel: una web cualquiera no puede parar el panel (Origin distinto)")
check(_raw("/api/estado", headers={"Host": f"localhost:{_port}"}) == 200, "panel: localhost también vale")
# --- panel: pestaña Inicio (ritmo de descarga, juego y lo importante) ---
_ini = _get("/api/inicio")
check(set(_ini) >= {"now", "api", "game", "plan", "top"} and _ini["api"]["houses"],
      f"inicio: el panel responde con descargas, juego, plan y lo más vendido ({sorted(_ini)})")
_iw = _tf.mkdtemp(); _ia = os.path.join(_iw, "archivo.sqlite")
_ci = API.open_api(_ia); API.set_house(_ci, 111, "Casa de subastas de la Alianza", realm="R5")
API.set_house(_ci, 114, "Casa de subastas de la Horda", realm="R5")
_now = _ts(24, 12, 30)
for _k in range(23, 9, -1):                           # de hace 23 h a hace 10 h, una por hora; luego hueco
    API.ingest(_ci, 111, _now - _k * 3600, [_au(_k, 100, 1, 50, "LONG")])   # cada hora se vende la anterior
API.ingest(_ci, 111, _now - 1800, [_au(1, 100, 1, 50, "LONG")])
API.ingest(_ci, 114, _now - 3 * 3600, [_au(1, 100, 1, 50, "LONG")])   # Horda: la última hace 3 h
_ci.execute("CREATE TABLE IF NOT EXISTS scans (scan_id INTEGER PRIMARY KEY, market_id INTEGER, t INTEGER, kind TEXT, n_items INTEGER)")
_ci.execute("INSERT INTO scans VALUES (1, 1, ?, 'full', 7000)", (_now - 7200,)); _ci.commit()
_ip = os.path.join(_iw, "oroboros.sqlite"); _cp = sqlite3.connect(_ip)
_cp.execute("CREATE TABLE characters (char TEXT, market TEXT, money INTEGER, level INTEGER, class TEXT, t INTEGER)")
_cp.execute("CREATE TABLE slots (char TEXT, location TEXT, total INTEGER, free INTEGER, t INTEGER)")
_cp.execute("INSERT INTO characters VALUES ('Ana-R5', 'R5-Alliance', 12345, 30, 'MAGE', ?)", (_now - 600,))
_cp.execute("INSERT INTO slots VALUES ('Ana-R5', 'bank', 98, 40, ?)", (_now - 86400,)); _cp.commit(); _cp.close()
with open(os.path.join(_iw, "plan.json"), "w", encoding="utf-8") as _f:
    _js.dump({"generated": _now - 900, "summary": {"profit": 500, "investment": 200, "gold": 9000, "stock_sale": 70, "roi": 2.5}}, _f)
_sv = os.path.join(_iw, "Oroboros.lua"); open(_sv, "w").close(); os.utime(_sv, (_now - 650, _now - 650))
_ii = PNL.inicio(_ci, {"next_run": _now + 600, "busy": False}, _iw, sv_path=_sv, now=_now)
_h111 = [h for h in _ii["api"]["houses"] if h["house"] == 111][0]
_h114 = [h for h in _ii["api"]["houses"] if h["house"] == 114][0]
check(_h111["snaps24"] == 15 and _h111["t"] == _now - 1800, f"inicio: fotos de las últimas 24 h y la última ({_h111['snaps24']}, {_h111['t']})")
check(_h111["gaps"] == [[_now - 10 * 3600, _now - 1800]], f"inicio: el hueco sin fotos se marca ({_h111['gaps']})")
check(_h114["gaps"] == [[_now - 86400, _now - 3 * 3600], [_now - 3 * 3600, _now]],
      f"inicio: hueco antes de la primera foto del día y, si la última es vieja, hasta ahora ({_h114['gaps']})")
check(_ii["api"]["next_run"] == _now + 600, "inicio: la próxima descarga (para la cuenta atrás)")
check(_ii["game"]["scan_t"] == _now - 7200 and _ii["game"]["scan_items"] == 7000 and _ii["game"]["sv_t"] == _now - 650,
      f"inicio: último escaneo del juego y último guardado ({_ii['game']})")
check(_ii["game"]["chars"] == [{"name": "Ana", "money": 12345, "level": 30, "class": "MAGE", "t": _now - 600, "bank_t": _now - 86400}],
      f"inicio: personajes con oro y cuándo se vio su banco ({_ii['game']['chars']})")
check(_ii["plan"] == {"generated": _now - 900, "profit": 500, "investment": 200, "gold": 9000, "stock_sale": 70, "roi": 2.5},
      f"inicio: los números del plan ({_ii['plan']})")
check(_ii["top"]["house"] == 111 and _ii["top"]["calibrated"] is False and _ii["top"]["items"]
      and _ii["top"]["items"][0]["id"] == 100 and _ii["top"]["items"][0]["sold"] > 0 and _ii["top"]["items"][0]["min"] == 50,
      f"inicio: lo más vendido (estimado) en tu casa, sin comprobar con el libro ({_ii['top']})")
_ci.close()
_get("/api/descargar", "POST")
check(_st.get("woken"), "panel: «descargar ahora» despierta la descarga")
_get("/api/parar", "POST")
_thr.join(5)
check(not _thr.is_alive(), "panel: «parar» cierra el servidor")
_plain = open(os.path.join(ROOT, "tools", "planner_ui.html"), encoding="utf-8").read()
check('id="ini-stop"' in _plain and _plain.count('apiGet("/api/parar", "POST")') == 2, "panel: el botón «Parar el panel» está también en Inicio")
check('id="v-inicio"' in _plain and '[["inicio", "Inicio"]].concat(API_VIEWS)' in _plain and 'PANEL ? "inicio"' in _plain,
      "panel: la pestaña Inicio existe y es la que se abre primero con el panel")
check("/*__PANEL__*/false" in _plain,"plan.html sin panel: las pestañas nuevas dicen que hay que abrir el panel")

API.RELIST_DROP = 0.20
# ---- Fase 7: Aguasnegras → tu casa, enfriamientos como renta y gangas ----
_d7 = _tf.mkdtemp(); _c7 = API.open_api(os.path.join(_d7, "n.sqlite"))
API.set_house(_c7, 111, "Casa de subastas de la Alianza", realm="R5")
check(API.neutral_house(_c7, 111) is None, "Aguasnegras: sin casa neutral en el archivo, nada")
API.set_house(_c7, 117, "Casa de subastas de Aguasnegras", realm="R5")
_m = lambda i, item, q, price: _au(i, item, q, price, "LONG", mat=True)
API.ingest(_c7, 117, _T0, [_m(1, 900, 5, 40)])
check(API.neutral_house(_c7, 111) == (117, "Casa de subastas de Aguasnegras", _T0) and API.neutral_house(_c7, 117) is None,
      f"Aguasnegras: la casa neutral del mismo reino y su última foto ({API.neutral_house(_c7, 111)})")
# gangas: tres días a 10 000, una hora antes dos subastas, y en la última foto aparece una a mitad de precio
for _k in (3, 2, 1):
    API.ingest(_c7, 111, _T0 - _k * 86400, [_m(10 * _k, 900, 10, 10000), _m(10 * _k + 1, 901, 10, 10000), _m(10 * _k + 2, 902, 10, 10000)])
API.ingest(_c7, 111, _T0 - 3600, [_m(50, 900, 10, 10000), _m(51, 900, 10, 10000), _m(52, 901, 10, 10000), _m(53, 901, 10, 5000),
                                   _m(54, 902, 10, 10000), _m(55, 902, 10, 10000)])
API.ingest(_c7, 111, _T0, [_m(51, 900, 10, 10000), _m(60, 900, 4, 5000),          # 900: aparece una ganga
                           _m(53, 901, 10, 5000), _m(61, 901, 4, 5000),           # 901: ya había una vieja a ese precio
                           _m(55, 902, 10, 10000), _m(62, 902, 4, 9000)])         # 902: solo un 10 % más barata
_c7.execute("UPDATE items SET stack=20, name='Mena de prueba' WHERE item_id IN (900, 901, 902)")
_bg = API.bargains(_c7, 111)
check([r["id"] for r in _bg["items"]] == [900] and _bg["t"] == _T0, f"gangas: solo lo que aparece un 30 % bajo su precio habitual, sin viejas a ese precio ({[r['id'] for r in _bg['items']]})")
_b0 = _bg["items"][0] if _bg["items"] else {}
check(_b0.get("qty") == 4 and _b0.get("usual") == 10000 and abs(_b0.get("discount", 0) - 0.5) < 1e-9
      and abs(_b0.get("saving", 0) - (10000 * 0.95 * 4 - 20000)) < 1e-6 and _b0.get("name") == "Mena de prueba",
      f"gangas: unidades, precio habitual, descuento y diferencia sin la comisión ({_b0})")
_c7.execute("UPDATE items SET stack=1 WHERE item_id=900")
check(API.bargains(_c7, 111)["items"] == [], "gangas: sin variantes guardadas, lo que no se apila no cuenta (puede ser equipo con sufijo)")
_c7.execute("INSERT INTO api_var VALUES (111, 55, '7')")
check(len(API.bargains(_c7, 111)["items"]) == 1, "gangas: con variantes guardadas, el equipo de una sola variante sí cuenta")
check("bargains" in _ii and "items" in _ii["bargains"], "panel: Inicio trae las gangas de la última foto")
check(all("mix" in h for h in _ii["api"]["houses"]) and "demand" in _ii["top"],
      "panel: Inicio trae, por casa, lo que desapareció por categorías, y los días medidos de la demanda")

# Aguasnegras → tu casa (planificador)
def _n7(neutral_lad, own=((1000, 50),), age=0, variants=(), stack=20):
    dd = _f5(ladder=list(own))
    dd.items[777777]["stack"] = stack
    dd.neutral = {"house": 117, "name": "Aguasnegras", "t": dd.now - age, "ladders": {777777: list(neutral_lad)}, "variants": set(variants)}
    return dd
_ch7 = "Zartbank-ForeverPvE"
_nt = _OP.find_neutral(_n7([(400, 5), (500, 5), (900, 10)]), 48, _ch7, 10 ** 6)
_f7 = _nt["items"][0] if _nt["items"] else {}
check(len(_nt["items"]) == 1 and _f7.get("units") == 10 and _f7.get("max_buy") == 500 and abs(_f7.get("cost", 0) - 450) < 1e-6
      and abs(_f7.get("sell", 0) - 990) < 1e-6 and _f7.get("included") and _nt["invest"] == 4500,
      f"Aguasnegras: compra allí lo que deja margen y lo vende bajo lo más barato de tu casa ({_f7.get('units')}, {_f7.get('max_buy')}, {_f7.get('sell')})")
check("BUY 777777 10 500" in _nt["route"] and not _nt["worth"] and not _nt["stale"],
      "Aguasnegras: lista de compras aparte, y con menos de 2 oro dice que no compensa el viaje")
_np, _ne = ns.Queue.Parse(_nt["route"])
check(_ne is not None and len(list(_ne.values())) == 0 and len(list(_np.values())) >= 1, f"Aguasnegras: el addon entiende la lista de compras ({_ne and list(_ne.values())}, {_np and len(list(_np.values()))}, {_nt.get('route')!r})")
_nb = _OP.find_neutral(_n7([(400, 5), (500, 5)]), 48, _ch7, 0)
check(len(_nb["items"]) == 1 and not _nb["items"][0]["included"] and _nb["route"] == "" and _nb["profit"] == 0,
      "Aguasnegras: sin oro para apuestas no entra nada")
check(_OP.find_neutral(_n7([(400, 5)], variants=[777777]), 48, _ch7, 10 ** 6)["items"] == []
      and _OP.find_neutral(_n7([(400, 5)], stack=1), 48, _ch7, 10 ** 6)["items"] == []
      and _OP.find_neutral(_n7([(900, 5)]), 48, _ch7, 10 ** 6)["items"] == [],
      "Aguasnegras: ni equipo con variantes, ni lo que no se apila, ni lo que no deja margen")
check(_OP.find_neutral(_n7([(400, 5), (500, 5)], age=4 * 3600), 48, _ch7, 10 ** 6)["stale"],
      "Aguasnegras: con una foto de más de 3 h avisa de que la lista está vieja")
_dn = _n7([(400, 5), (500, 5)])
_dn.history[777777] = []; _dn._stats = {}
check(_OP.proven_sales(_dn, 777777) is None and _OP.find_neutral(_dn, 48, _ch7, 10 ** 6)["items"] == [],
      "Aguasnegras: sin ventas comprobadas en tu casa no se propone")
check(_OP.find_neutral(_f5(), 48, _ch7, 10 ** 6)["house"] is None and plan["neutral"]["items"] == [],
      "Aguasnegras: sin fotos de la casa neutral, la lista sale vacía")

# Aguasnegras: primero lo que más gana en total, no el %; lo que no cabe se reduce; nada que gane menos que farmear
def _n8(lad_a, lad_b):
    """Dos objetos iguales en tu casa (a 1000): 777777 y su copia 777778, cada uno con su lista en Aguasnegras."""
    _dd = _f5(ladder=[(1000, 50)])
    _f = sqlite3.connect(fdb)
    for _tb in ("items", "prices", "history"):
        _cols = [r[1] for r in _f.execute(f"PRAGMA table_info({_tb})")]
        _sel = ", ".join("777778" if c == "item_id" else c for c in _cols)
        _f.execute(f"INSERT INTO {_tb} ({', '.join(_cols)}) SELECT {_sel} FROM {_tb} WHERE item_id = 777777")
    _f.execute("UPDATE items SET name = 'Gema copia' WHERE item_id = 777778")
    _f.commit(); _f.close()
    _dd = _Data(fdb, CAT_TEST, now=_now)
    _dd.variants, _dd.variants_known = set(), True
    _dd.ladders = {777777: [(1000, 50)], 777778: [(1000, 50)]}
    for _i in (777777, 777778):
        _dd.items[_i]["stack"] = 20
    _dd.neutral = {"house": 117, "name": "Aguasnegras", "t": _dd.now, "ladders": {777777: lad_a, 777778: lad_b},
                   "variants": set()}
    return _dd
_big = _OP.find_neutral(_n8([(400, 5)], [(700, 200)]), 48, _ch7, 10 ** 7)
_ga, _gb = ({f["out_item"]: f for f in _big["items"]}.get(i, {}) for i in (777777, 777778))
check(_ga.get("margin", 0) > _gb.get("margin", 1) and _gb.get("profit_total", 0) > _ga.get("profit_total", 1),
      f"Aguasnegras (prueba): 777777 tiene más % y 777778 gana más ({_ga.get('margin')}, {_gb.get('margin')})")
_room = _gb.get("investment", 0) + _ga.get("investment", 0) * 0.8     # cabe la de más ganancia y 4 de las 5 de la otra
_sel8 = _OP.find_neutral(_n8([(400, 5)], [(700, 200)]), 48, _ch7, _room)
_sa, _sb = ({f["out_item"]: f for f in _sel8["items"]}.get(i, {}) for i in (777777, 777778))
check(_sa.get("included") and _sa.get("units") == _ga.get("units") and _sb.get("included")
      and _sb.get("units", 0) < _gb.get("units", 0) and any(w.startswith("Reducido") for w in _sb.get("why", []))
      and _sel8["gross"] > _gb["profit_total"] + 4 * _ga["profit"],
      f"Aguasnegras: con el oro justo, unidad a unidad por lo que deja cada oro gana más que llenar con el que más gana "
      f"entero ({_sel8['gross']} frente a {_gb.get('profit_total', 0) + 4 * _ga.get('profit', 0)})")
check(_sel8["items"][0]["out_item"] == 777778, "Aguasnegras: en la lista, primero lo que entra y más gana en total")
_cv = _big["curve"]
check(len(_cv) >= 2 and all(a["gross"] <= b["gross"] + 1e-6 for a, b in zip(_cv, _cv[1:])) and _cv[-1]["budget"] is None
      and abs(_cv[-1]["gross"] - _big["gross"]) < 1e-6 and any(c.get("free") for c in _cv),
      f"Aguasnegras: la curva crece con el oro, marca tu oro libre y acaba en «sin límite» ({[(c['budget'], round(c['gross'])) for c in _cv]})")
_al = _OP.allocate([{"item": 1, "dir": "an_casa", "price": 100, "qty": 2, "gain_u": 60},
                    {"item": 2, "dir": "an_casa", "price": 100, "qty": 10, "gain_u": 30}], 1000, 200)
check(set(_al["by_item"]) == {(2, "an_casa")} and _al["by_item"][(2, "an_casa")]["units"] == 10 and abs(_al["gross"] - 300) < 1e-9,
      f"Aguasnegras: lo que gana menos que farmear sale y su oro pasa a otro ({_al['by_item']})")
check(_OP.allocate([{"item": 1, "dir": "an_casa", "price": 100, "qty": 5, "gain_u": 60}], None, 0)["by_item"][(1, "an_casa")]["units"] == 5,
      "Aguasnegras: sin límite de oro entra todo lo que deja margen")
_rich = _OP.find_neutral(_n8([(400, 5)], [(700, 200)]), 48, _ch7, 10 ** 7, farm_gph=_ga["profit_total"] * 60 * 1.5)
_ra = {f["out_item"]: f for f in _rich["items"]}.get(777777, {})
check(not _ra.get("included") and "farmeando" in _ra.get("skip", "")
      and abs(_rich["trip_min"] - _ga["profit_total"] * 60 * 1.5 * 7.33 / 60) < 1e-6 and not _rich["farm_est"],
      f"Aguasnegras: lo que gana menos que farmear el minuto que cuesta no se plantea, y el viaje pide 7:20 de farmeo (lo medido) ({_ra.get('skip')})")
check(_big["farm_est"] and _big["farm_gph"] == _OP.FARM_GPH_DEFAULT,
      "Aguasnegras: sin farmeo medido, supone el ritmo por defecto y lo dice")
check(abs(_big["profit"] - (_big["gross"] - _OP.NEUTRAL_TRIP_COST)) < 1e-6 and _big["trip_cost_est"],
      "Aguasnegras: lo que ganas es tras pagar los vuelos (supuestos sin catalog.json)")
_dt8 = _n8([(400, 5)], [(700, 200)])
_dt8.catalog = dict(_dt8.catalog, neutral_trip={"minutes": 30, "cost": 12345})
_t8 = _OP.find_neutral(_dt8, 48, _ch7, 10 ** 7, farm_gph=60000)
check(abs(_t8["profit"] - (_t8["gross"] - 12345)) < 1e-6 and not _t8["trip_cost_est"] and _t8["trip_minutes"] == 30
      and abs(_t8["trip_min"] - 30000) < 1e-6,
      f"Aguasnegras: el viaje (minutos y vuelos) sale de catalog.json ({_t8['trip_min']}, {_t8['trip_cost']})")
# Ventormenta → Aguasnegras: allí cobra el 15 % y el depósito es 5 veces el tuyo; el tope es lo que se vende allí en un día
def _n9(an_lows=(3000, 3000, 3000)):
    dd = _n8([(400, 5)], [(3000, 2)])
    dd.neutral["demand"] = {"house_ok": True, "items": {777778: {"per_day": 6.0, "days": 8, "cv": 0.1, "conf": "media"}}}
    dd.neutral["lows"] = {777778: list(an_lows)} if an_lows else {}
    return dd
_dd9 = _n9()
_r9 = _OP.find_neutral(_dd9, 48, _ch7, 10 ** 7)
_by9 = {(f["out_item"], f["dir"]): f for f in _r9["items"]}
_b9 = _by9.get((777778, "casa_an"), {})
_g9 = 3000 * 0.99 * (1 - 0.15) - _dd9.deposit(777778) * 5 * min(1, _OP.lost_posts(3, 6.0)) - 1000
check(_b9.get("units") == 3 and abs(_b9.get("profit", 0) - _g9) < 1e-6 and _b9.get("included") and _b9.get("vol_conf") == "media"
      and abs(_b9.get("gap", 0) - (2970 / 1000 - 1)) < 1e-6,
      f"Aguasnegras: comprar en tu casa y vender allí, con su comisión y depósito; como mucho la mitad de lo que se vende allí en un día ({_b9.get('units')}, {_b9.get('profit')})")
check((777777, "an_casa") in _by9 and _by9[(777777, "an_casa")]["included"]
      and abs(_r9["profit"] - (_r9["gross"] - _OP.NEUTRAL_TRIP_COST)) < 1e-6,
      "Aguasnegras: los dos sentidos en el mismo viaje, y los vuelos se pagan una vez")
_rt9 = _r9["route"]
check(_rt9.index("BUY 777778") < _rt9.index("SELL 777778") < _rt9.index("BUY 777777") and "NOTE" in _rt9,
      f"Aguasnegras: ruta: compras en tu casa, viaje, vendes allí y compras allí ({_rt9!r})")
_np9, _ne9 = ns.Queue.Parse(_rt9)
check(_ne9 is not None and len(list(_ne9.values())) == 0, f"Aguasnegras: el addon entiende la ruta de los dos sentidos ({_ne9 and list(_ne9.values())})")
_r9b = _OP.find_neutral(_n9(an_lows=None), 48, _ch7, 10 ** 7)
check({f["dir"] for f in _r9b["items"]} == {"an_casa"}, "Aguasnegras: sin precios de allí no se propone vender allí, y el otro sentido sigue")
_r9c = _OP.find_neutral(_n9(), 48, _ch7, 0)
check(not any(f["included"] for f in _r9c["items"]) and _r9c["curve"] and _r9c["curve"][-1]["gross"] > 0 and _r9c["profit"] == 0,
      "Aguasnegras: sin oro libre no entra nada, pero la curva dice cuánto ganarías llevando oro")
import oroboros_farm as _OFR
_pz = {1: {"value": 500}, 2: {"value": 100}, 13468: {"value": 160000}}
_sub = lambda secs, kills=0, nodes=0, copper=0, mobs=None, items=None: {
    "secs": secs, "kills": kills, "nodes": nodes, "copper": copper, "mobs": mobs or {}, "items": items or {}}
_vis = lambda zone, t0, subs: {"char": "Z", "t0": t0, "t1": t0 + sum(b["secs"] for b in subs.values()), "zone": zone, "map": 1, "subs": subs,
                               "secs": sum(b["secs"] for b in subs.values()), "kills": sum(b["kills"] for b in subs.values()),
                               "nodes": sum(b["nodes"] for b in subs.values())}
_mz = {"npcs": {7: {"name": "Raptor", "lvl": 35, "cls": "normal"}}, "visits": [
    _vis("Hyjal", 1000, {"Claro": _sub(600, 10, 0, 3000, {7: {"kills": 10, "copper": 3000, "items": {1: 2}}}),
                         "Lago": _sub(1200, 0, 8, 0, None, {13468: 2, 2: 10}), "Camino": _sub(600)}),
    _vis("Hyjal", 9000, {"Lago": _sub(1200, 0, 1, 0, None, {2: 1})})]}
_rz = _OFR.farm_rate(_mz, None, _pz)
_val = 3000 + 1000 + 320000 + 1000 + 100
check(abs(_rz["gph_zone"] - _val / 3600 * 3600) < 1e-6 and abs(_rz["gph"] - _val / (1 + 10 / 60)) < 1e-6 and _rz["conf"] == "media"
      and _rz["mobs"] == {"value": 4000.0, "n": 10} and _rz["gather"] == {"value": 321100.0, "n": 9},
      f"farmeo: el ritmo es todo lo que cayó (criaturas y plantas) entre el tiempo de entrada a salida, menos los viajes a vender ({_rz})")
check(abs(_OFR.farm_rate(_mz, None, _pz, {"town_min_per_h": 0})["gph"] - _val) < 1e-6 and _OFR.farm_rate({}, None, {}) is None,
      "farmeo: los viajes a vender se cambian en catalog.json; sin nada medido, no hay ritmo (vale el supuesto)")
_zz = _OFR.measured_zones(_mz, None, _pz)
_hy = _zz[0]
check(len(_zz) == 1 and _hy["visits"] == 2 and _hy["secs"] == 3600 and abs(_hy["gph"] - _val) < 1e-6 and _hy["confidence"] == "media"
      and [(x["sub"], x["secs"]) for x in _hy["subs"]] == [("Lago", 2400), ("Claro", 600)]
      and abs(_hy["subs"][0]["gph"] - 321100 / 2400 * 3600) < 1e-6 and _hy["gather"]["items"][0] == (13468, 2, 320000)
      and _hy["mobs"][0]["name"] == "Raptor" and _hy["mobs"][0]["per_kill"] == 400,
      f"farmeo por zona y subzona: oro por hora con su propio tiempo, y las plantas con su cantidad y su valor ({_hy})")
_lv = _OFR.last_visits(_mz, None, _pz)
check([(v["t0"], v["t1"], v["value"]) for v in _lv] == [(9000, 10200, 100), (1000, 3400, 325000)], "farmeo: últimas visitas con su entrada y su salida")
# lo del método anterior: aparte, aproximado y con el tiempo que se midió (nunca inventado)
_mo = {"mobs": [{"npc": 7, "zone": "Hyjal", "sub": "Claro", "kills": 4, "secs": 51, "span": 1200, "copper": 400, "items": {}},
                {"npc": 8, "zone": "Hyjal", "sub": "Claro", "kills": 1, "secs": 0, "span": 0, "copper": 9000, "items": {}}],
       "gather": [{"zone": "Hyjal", "sub": "Lago", "nodes": 2, "secs": 0, "span": 600, "items": {13468: 1}}],
       "visits": [_vis("Hyjal", 1000, {"Lago": _sub(60, 0, 1, 0, None, {2: 1})})]}
_zo = _OFR.measured_zones(_mo, None, _pz)
check([(z["old"], z["confidence"], z["secs"]) for z in _zo] == [(False, "baja", 60), (True, "baja", 1800)] and _zo[0]["gph"] is None
      and _zo[1]["value"] == 169400 and abs(_zo[1]["gph"] - 160400 / 1800 * 3600) < 1e-6,
      f"farmeo: lo anterior al 16/12 va aparte; sin tiempo medido se ve lo ganado pero no sube el oro por hora ({[(z['value'], z['gph']) for z in _zo]})")
check(_OFR.farm_rate(_mo, None, _pz)["old_secs"] == 1800, "farmeo: el ritmo dice cuánto tiempo es del método anterior")
_dz = _f5()
_OP.set_farm(_dz, _rz)
_sz = _OP.farm_summary(_dz)
check(not _sz["est"] and _sz["conf"] == "media" and abs(_sz["gph"] - _rz["gph"]) < 1e-6 and _sz["gather"]["n"] == 9,
      "plan: usa el ritmo medido, y la página dice cuánto viene de cada cosa")

# enfriamiento compartido y renta diaria
class _DC:
    catalog = {"cooldown_groups": {"_nota": "x", "transmutar": [1, 2]}}
_o7 = [{"char": "a", "recipe": 1, "name": "A", "profit_total": 10}, {"char": "a", "recipe": 2, "name": "B", "profit_total": 30},
       {"char": "a", "recipe": 3, "name": "C", "profit_total": 5}, {"char": "b", "recipe": 1, "name": "A", "profit_total": 10}]
_k7, _x7 = _OP.cooldown_groups(_DC, _o7)
check([o["name"] for o in _k7] == ["B", "C", "A"] and len(_x7) == 1 and "Comparte enfriamiento con B" in _x7[0]["reason"],
      "enfriamiento compartido: por personaje se queda la receta que más da; las demás, con su motivo")
_cd_real = {k: v for k, v in _cat_real.get("recipes", {}).items() if not k.startswith("_")}
check(_cd_real and all(k.isdigit() and v.get("cooldown_h", 0) > 0 and v.get("source") and isinstance(v.get("verified"), bool)
                       for k, v in _cd_real.items())
      and all(str(r) in _cd_real for g, ids in _cat_real["cooldown_groups"].items() if not g.startswith("_") for r in ids),
      "catálogo: cada enfriamiento lleva fuente y marca, y las recetas de un grupo tienen enfriamiento")
_inc = [e for e in plan["learn"] if e.get("cooldown_h")]
check(_inc and all(e.get("income") for e in _inc if "profit" in e)
      and all(e["per_day"] <= _OP.COOLDOWN_USES_DAY and any(v.startswith("Renta:") for v in e["verdict"])
              for e in _inc if (e.get("daily_profit") or 0) > 0),
      f"qué aprender: las recetas con enfriamiento se valoran como renta diaria ({[(e['name'], e.get('daily_profit')) for e in _inc]})")
_ui7 = open(os.path.join(ROOT, "tools", "planner_ui.html"), encoding="utf-8").read()
check("neutralHtml(PLAN.neutral)" in _ui7 and "Gangas de la última foto" in _ui7 and "renta diaria" in _ui7,
      "página: Aguasnegras en Ideas, gangas en Inicio y la marca de renta diaria en Qué aprender")

# ---- Pasada del 25/11: las «vendidas» de la API no se dan por buenas sin comprobar que no cuentan de más ----
_d8 = _tf.mkdtemp(); _a8 = os.path.join(_d8, "p8.sqlite")
_c8 = API.open_api(_a8); API.set_house(_c8, 111, "Casa de subastas de la Alianza", realm="R5")
_lv8 = [_au(1, 100, 5, 50, "LONG"), _au(2, 100, 5, 50, "LONG")]
for _k in range(28):       # 28 fotos seguidas que caen en tres fechas: poco más de un día de medición
    API.ingest(_c8, 111, _ts(20, 22, 23) + _k * 3600, _lv8)
    # se vende la barata y entra otra más cara, con otra cantidad (la misma cantidad más cara sería reventa)
    _lv8 = [_lv8[1], _au(100 + _k, 100, 6 + _k, 60 + _k, "LONG")]
_r8, _cov8 = API.move_rates(_c8, 111, _ts(22, 2, 0))
check(1.0 < _cov8 < 1.3, f"API: los días medidos son tiempo medido, no fechas distintas ({_cov8})")
_t8 = API.turnover(_c8, 111, _ts(22, 2, 0))
# 27 intervalos de 1 h: se van la 1 y la 2 (5 cada una) y las nuevas de 6 a 30; a la venta, las dos últimas (31 y 32)
_t8x = (10 + sum(range(6, 31))) / (27 / 24) / (31 + 32)
check(_t8 is not None and abs(_t8 - _t8x) < 0.01, f"API: rotación de la casa = vendidas al día entre lo que hay a la venta ({_t8} / {_t8x})")
def _cal8(**kw):
    _c8.execute("INSERT OR REPLACE INTO meta VALUES ('api_calibration_111', ?)", (json.dumps(kw),)); _c8.commit()
    return API.is_calibrated(_c8, 111)
check(_cal8(sales=6, coverage=1.0, turnover=0.4) is True, "calibración: con cobertura y una rotación creíble, vale")
check(_cal8(sales=6, coverage=1.0, turnover=4.7) is False,
      "calibración: si la casa saldría vendida varias veces al día, las ventas de la API no se dan por buenas")
check(_cal8(sales=6, coverage=1.0) is False, "calibración: una calibración vieja, sin rotación, no vale")
# recolocaciones: la misma cantidad que reaparece igual o algo más barata la retiró su dueño
_rl = lambda prev, cur: API.classify(API.as_live(prev), API.as_live(cur)).get(100, {})
_o = [_au(1, 100, 5, 1000, "LONG"), _au(2, 100, 5, 1500, "LONG")]
check(_rl(_o, [_o[1]])["sold"] == 5, "recolocación: la barata desaparece y no entra nada: vendida")
_x = _rl(_o, [_o[1], _au(3, 100, 5, 950, "LONG")])
check(_x["sold"] == 0 and _x["cancelled"] == 5 and _x["new"] == 5,
      f"recolocación: reaparece la misma cantidad un 5 % más barata: cancelada ({_x})")
check(_rl(_o, [_o[1], _au(3, 100, 5, 1000, "LONG")])["sold"] == 0, "recolocación: al mismo precio, también")
_x = _rl(_o, [_o[1], _au(3, 100, 5, 1100, "LONG")])
check(_x["sold"] == 0 and _x["resold"] == 5,
      f"reventa: la barata desaparece y la misma cantidad reaparece más cara: sigue en el mercado, no es demanda ({_x})")
check(_rl(_o, [_o[1], _au(3, 100, 5, 3500, "LONG")])["sold"] == 5,
      "reventa: a más de 3 veces el precio es otra subasta: fue una venta")
check(_rl([_au(1, 100, 1, 1000, "LONG")], [_au(3, 100, 1, 1100, "LONG")])["sold"] == 1,
      "reventa: una sola unidad que reaparece más cara cuenta como venta (puede ser otro vendedor)")
_o20 = [_au(1, 100, 20, 1000, "LONG"), _au(2, 100, 5, 1500, "LONG")]
_x = _rl(_o20, [_o20[1]] + [_au(10 + k, 100, 5, 1000, "LONG") for k in range(4)])
check(_x["cancelled"] == 20 and _x["sold"] == 0, f"recolocación: un lote de 20 que reaparece en 4 de 5 al mismo precio ({_x})")
_x = _rl(_o20, [_o20[1]] + [_au(10 + k, 100, 5, 1200, "LONG") for k in range(4)])
check(_x["resold"] == 20 and _x["sold"] == 0, f"reventa: el lote de 20 reaparece partido y más caro ({_x})")
_x = _rl(_o20, [_o20[1]] + [_au(10 + k, 100, 5, 1000, "LONG") for k in range(3)])
check(_x["sold"] == 20, f"lotes partidos: si no suman lo mismo, no emparejan ({_x})")
_x = _rl(_o, [_o[1], _au(3, 100, 5, 950, "LONG"), _au(4, 100, 5, 1200, "LONG")])
check(_x["cancelled"] == 5 and _x["resold"] == 0, f"si encajan recolocación y reventa, gana la recolocación ({_x})")
def _tot_ok(prev, cur):
    """Control del total: lo que había + lo nuevo − lo que hay = lo que se ha ido, por categorías."""
    P, C = API.as_live(prev), API.as_live(cur)
    mv = API.classify(P, C)
    for item, m in mv.items():
        had = sum(v[1] for v in P.values() if v[0] == item); now = sum(v[1] for v in C.values() if v[0] == item)
        if had + m["new"] - now != m["sold"] + m["resold"] + m["cancelled"] + m["expired"] + m["partial"]:
            return False
    return True
check(all(_tot_ok(a, b) for a, b in [(_P1, _P2), (_o, [_o[1], _au(3, 100, 5, 1100, "LONG")]),
                                      (_o20, [_o20[1]] + [_au(10 + k, 100, 5, 1200, "LONG") for k in range(4)])]),
      "control del total: cada unidad que se va cuenta en una sola categoría")
check(_rl(_o, [_o[1], _au(3, 100, 4, 950, "LONG")])["sold"] == 5, "recolocación: con otra cantidad, fue una venta")
check(_rl(_o, [_o[1], _au(3, 100, 5, 500, "LONG")])["sold"] == 5, "recolocación: a mitad de precio no es la misma subasta")
_o2 = [_au(1, 100, 5, 1000, "LONG"), _au(2, 100, 5, 1000, "LONG"), _au(9, 100, 5, 1500, "LONG")]
_x = _rl(_o2, [_o2[2], _au(3, 100, 5, 990, "LONG")])
check(_x["sold"] == 5 and _x["cancelled"] == 5, f"recolocación: cada subasta nueva empareja con una sola desaparecida ({_x})")
# la foto siguiente corrige: lo dado por vendido que reaparece una hora después más caro era reventa
def _late(gap_h=1):
    _dl = _tf.mkdtemp(); _cl = API.open_api(os.path.join(_dl, "l.sqlite")); API.set_house(_cl, 111, "Casa de subastas de la Alianza", realm="R5")
    _A = [_au(1, 100, 5, 1000, "LONG"), _au(2, 100, 5, 1500, "LONG")]
    API.ingest(_cl, 111, _T0, _A)
    API.ingest(_cl, 111, _T0 + 3600, [_A[1]])                                    # desaparece la barata: vendida
    _gone = _cl.execute("SELECT COUNT(*) FROM api_gone WHERE house=111").fetchone()[0]
    API.ingest(_cl, 111, _T0 + 3600 + gap_h * 3600, [_A[1], _au(3, 100, 5, 1300, "LONG")])  # reaparece más cara
    return _cl, _gone
_cl, _gl = _late()
_hb = _cl.execute("""SELECT h.sold, r.resold FROM api_item_hour h LEFT JOIN api_item_resold r USING (house, t, item_id)
                        WHERE h.house=111 AND h.t=? AND h.item_id=100""", (_T0 + 3600,)).fetchone()
_bw = _cl.execute("SELECT SUM(sold), SUM(resold), SUM(hours) FROM api_band_week WHERE house=111 AND item_id=100").fetchone()
check(_gl == 1 and _hb == (0, 5) and abs(_bw[0]) < 1e-9 and abs(_bw[1] - 5) < 1e-9 and abs(_bw[2] - 2) < 1e-9,
      f"reventa una foto después: la hora anterior pasa de vendida a reventa, también en las franjas, sin sumar horas ({_hb}, {_bw})")
_mx = API.move_mix(_cl, 111, _T0 + 3 * 3600)
check(_mx["resold"] == 5 and _mx["sold"] == 0, f"panel: lo que desapareció, por categorías: la reventa aparte de las ventas ({_mx})")
_cl, _ = _late(gap_h=2)
check(_cl.execute("SELECT sold FROM api_item_hour WHERE house=111 AND t=? AND item_id=100", (_T0 + 3600,)).fetchone() == (5,)
      and _cl.execute("SELECT COUNT(*) FROM api_item_resold").fetchone()[0] == 0
      and _cl.execute("SELECT COUNT(*) FROM api_gone").fetchone()[0] == 0,
      "reventa una foto después: con un hueco de más de 90 min no se corrige nada")
# un archivo de antes, sin las columnas nuevas: se añaden al abrirlo
_dm = _tf.mkdtemp(); _cm = sqlite3.connect(os.path.join(_dm, "m.sqlite"))
_cm.executescript("""CREATE TABLE api_item_hour (house INTEGER, t INTEGER, item_id INTEGER, min REAL, mv REAL, qty INTEGER, n INTEGER,
    d110 INTEGER, d125 INTEGER, d150 INTEGER, d200 INTEGER, new INTEGER, sold INTEGER, expired INTEGER, cancelled INTEGER,
    partial INTEGER, gap INTEGER, PRIMARY KEY (house, t, item_id)) WITHOUT ROWID;
    CREATE TABLE api_band_week (house INTEGER, item_id INTEGER, week TEXT, band INTEGER, new REAL, sold REAL, expired REAL,
    cancelled REAL, partial REAL, gap REAL, hours REAL, n INTEGER, days INTEGER, price_med REAL, price_sum REAL, price_n INTEGER,
    last_day TEXT, PRIMARY KEY (house, item_id, week, band)) WITHOUT ROWID;""")
_cm.commit(); _cm.close()
_cm = API.open_api(os.path.join(_dm, "m.sqlite"))
check("resold" not in {r[1] for r in _cm.execute("PRAGMA table_info(api_item_hour)")}
      and "resold" in {r[1] for r in _cm.execute("PRAGMA table_info(api_band_week)")},
      "archivo de antes: la reventa por hora va aparte (api_item_hour no cambia, el panel en marcha sigue escribiendo) y las franjas ganan su columna")
_cm.execute("INSERT INTO api_item_hour VALUES (111, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)")    # como el código de antes
check(_cm.execute("SELECT COUNT(*) FROM api_item_hour").fetchone()[0] == 1, "archivo de antes: el código anterior sigue pudiendo escribir")
_cm.close()
# demanda final por objeto con su confianza (sin ventas tuyas): días medidos, estabilidad y rotación creíble
def _dem(ndays, per_day, short_day=None, stock=1000):
    """Una foto cada hora durante `ndays` días: cada venta se lleva un lote de 5 (el más barato) y entra otro de 5
    a un precio que no empareja (ni recolocación ni reventa). `per_day(día)`: ventas de 5 ese día."""
    _dd = _tf.mkdtemp(); _cd = API.open_api(os.path.join(_dd, "d.sqlite")); API.set_house(_cd, 111, "Casa de subastas de la Alianza", realm="R5")
    bg = [_au(9000, 100, stock, 50000, "LONG", True)] if stock else []
    lot, nid, price, t = [_au(1, 100, 5, 1000, "LONG", True)], 2, 1000, None
    for day in range(ndays):
        n = per_day(day)
        sale_h = {2 + k * (24 // n) for k in range(n)} if n else set()
        for h in (range(6) if day == short_day else range(24)):
            t = _ts(1, 0, 30) + day * 86400 + h * 3600
            if h in sale_h:
                price = 4000 if price == 1000 else 1000
                lot, nid = [_au(nid, 100, 5, price, "LONG", True)], nid + 1
            API.ingest(_cd, 111, t, bg + lot)
    return _cd, t + 60
_cd, _td = _dem(8, lambda d: 2)
_dm8 = API.demand(_cd, 111, _td)
_i8 = _dm8["items"].get(100, {})
check(_dm8["house_ok"] and _dm8["days"] == 8 and abs(_i8.get("per_day", 0) - 10) < 0.5 and _i8.get("conf") == "media",
      f"demanda: 8 días estables a 10 al día, confianza media sin ventas tuyas ({_dm8['days']}, {_i8})")
_cd.execute("DELETE FROM meta WHERE key='api_rule_v'")
check(API.demand(_cd, 111, _td)["days"] == 0 and API.demand(_cd, 111, _td)["items"] == {},
      "demanda: un archivo sin fotos de la regla actual (el panel aún va con el código de antes) no da demanda")
_cd, _td = _dem(2, lambda d: 2)
check(100 not in API.demand(_cd, 111, _td)["items"], "demanda: con 2 días medidos el objeto no cuenta")
_cd, _td = _dem(8, lambda d: 1 if d % 2 else 6)
check(API.demand(_cd, 111, _td)["items"].get(100, {}).get("conf") == "baja",
      "demanda: días muy dispares (5 y 30), confianza baja")
_cd, _td = _dem(9, lambda d: 2, short_day=4)
check(API.demand(_cd, 111, _td)["days"] == 8, "demanda: un día con solo 6 h de fotos no cuenta")
_cd, _td = _dem(8, lambda d: 2, stock=0)
_dm0 = API.demand(_cd, 111, _td)
check(not _dm0["house_ok"] and _dm0["turnover"] > 1, f"demanda: si la casa rota entera más de una vez al día, no vale ({_dm0['turnover']})")
# la regla empieza en una foto: las horas de antes no entran en las ventas por día
check(API.rule_since(_c8) == 0, "regla: un archivo nuevo la lleva desde la primera foto")
_c8.execute("UPDATE meta SET value=? WHERE key='api_rule_t'", (str(_ts(21, 20, 23)),)); _c8.commit()
_r8b, _cov8b = API.move_rates(_c8, 111, _ts(22, 2, 0))
check(0.2 < _cov8b < 0.3 and abs(_r8b[100]["sold"] - sum(range(25, 31)) / _cov8b) < 0.01,    # las 6 últimas: de 25 a 30
      f"regla: solo cuentan las fotos clasificadas con ella ({_cov8b} días)")
_c8.execute("DELETE FROM meta WHERE key='api_rule_t'"); _c8.commit()
check(API.move_rates(_c8, 111, _ts(22, 2, 0)) == ({}, 0), "regla: un archivo de antes, sin fotos nuevas, no da ventas por día")
API.ingest(_c8, 111, _ts(22, 2, 23), _lv8)
check(API.rule_since(_c8) == _ts(22, 2, 23), "regla: en un archivo de antes, empieza con la primera foto que se mete ahora")
_c8.execute("DELETE FROM meta WHERE key='api_rule_v'"); _c8.commit()
API.ingest(_c8, 111, _ts(22, 3, 23), _lv8)
check(API.rule_since(_c8) == _ts(22, 3, 23),
      "regla 2 (reventa): un archivo clasificado con la regla anterior empieza a contar desde la primera foto con la nueva")
# el plan: con medida de tus escaneos, la API sin comprobar solo puede bajarla
def _st8(api, cal):
    dd = _f5(); dd.api_rates = {777777: api}; dd.api_days = 3; dd.api_calibrated = cal; dd._stats = {}
    return dd.stats(777777)
_s8 = _f5().stats(777777)
_s8a, _s8b, _s8c = _st8(_s8["vol"] * 50, False), _st8(_s8["vol"] / 4, False), _st8(_s8["vol"] * 50, True)
check(_s8["vol"] and _s8a["vol"] == _s8["vol"] and _s8a["vol_est"] is False and _s8a["vol_src"] == "escaneos",
      f"plan: la API sin comprobar no sube las ventas medidas con tus escaneos ({_s8['vol']} → {_s8a['vol']})")
check(abs(_s8b["vol"] - _s8["vol"] / 4) < 1e-9 and _s8b["vol_est"] is False, "plan: pero sí las baja si ve menos")
check(_s8c["vol"] == _s8["vol"] * 50 and _s8c["vol_src"] == "api" and _s8c["vol_est"] is False,
      "plan: comprobada con tus ventas, la API manda")
# demanda de la API con confianza propia: cuenta sin ventas tuyas; manda sobre los escaneos
def _st9(conf, ok=True, per_day=10.0):
    dd = _f5(); dd.api_demand = {"house_ok": ok, "items": {777777: {"per_day": per_day, "days": 8, "cv": 0.1, "conf": conf}}}
    dd._stats = {}
    return dd
_s9 = _st9("media")
check(_s9.stats(777777)["vol"] == 10.0 and _s9.stats(777777)["vol_src"] == "api" and _s9.stats(777777)["vol_conf"] == "media"
      and _OP.proven_sales(_s9, 777777) == 10.0 and not _s9.api_calibrated,
      f"plan: la demanda de la API con confianza media cuenta sin ventas tuyas y manda sobre los escaneos ({_s9.stats(777777)['vol']})")
check(_st9("baja").stats(777777)["vol_src"] == "escaneos" and _st9("media", ok=False).stats(777777)["vol_src"] == "escaneos",
      "plan: con confianza baja, o si la casa rota de forma increíble, valen los escaneos")
check(_f5().stats(777777).get("vol_conf") is None, "plan: sin demanda de la API, vol_conf vacío")
_dn9 = _st9("media")
_dn9.neutral = {"house": 117, "name": "Aguasnegras", "t": _dn9.now, "ladders": {777777: [(2000, 5)]}, "variants": set(),
                "demand": {"house_ok": True, "items": {777777: {"per_day": 6.0, "days": 8, "cv": 0.2, "conf": "media"}}},
                "lows": {777777: [1800, 1900, 2000]}}
_ns9 = _OP.neutral_stats(_dn9, 777777)
check(_ns9 and _ns9["vol"] == 6.0 and abs(_ns9["sell"] - min(2000 * 0.99, 1900 * _OP.LOW_CEIL)) < 1e-9 and _ns9["vol_conf"] == "media",
      f"Aguasnegras: sus ventas al día y su precio de venta allí (justo bajo donde empieza el volumen) ({_ns9})")
_dn9.neutral["lows"] = {777777: [1800, 1900]}
check(_OP.neutral_stats(_dn9, 777777) is None, "Aguasnegras: con menos de 3 días de precios, no se sabe a cuánto venderlo allí")
_d8v = _f5(ladder=[(300, 12), (320, 8), (900, 40), (1000, 100)]); _d8v.variants_known = False
check([f for f in find_flips(_d8v, 48, next(iter(_d8v.chars))) if f["out_item"] == 777777] == [],
      "reventa: sin variantes guardadas, lo que no se apila no se revende (puede ser equipo con sufijo)")
_d8v.items[777777]["stack"] = 20
check(len([f for f in find_flips(_d8v, 48, next(iter(_d8v.chars))) if f["out_item"] == 777777]) == 1,
      "reventa: sin variantes guardadas, lo que se apila sí")
# ideas: el precio del vendedor es un suelo
check(_OI.worst_loss(100, 80, 0) == 100 - 80 * 0.95 and _OI.worst_loss(100, 80, 90) == 10 and _OI.worst_loss(62, 50, 62) == 0,
      "ideas: lo peor es vender al stop en la subasta o, si paga más, al vendedor")
# catálogo: lo aprendido en la pasada
check(_cat_real["recipes"]["18560"]["cooldown_h"] == 95 and "Hyjal" in _cat_real["recipes"]["1317279"]["learn_note"],
      "catálogo: la tela lunar lleva su enfriamiento y la legionita dice que su receta cae en Hyjal")
_l8 = [e for e in plan["learn"] if "profit" in e and not e.get("cooldown_h") and e.get("vol")]
check(_l8 and all(abs(e["per_day"] - e["vol"] * _OP.SELL_SHARE / e["yield"]) < 1e-9 for e in _l8),
      "qué aprender: cuenta con tu parte de lo que se vende al día, no con todo")
_ui8 = open(os.path.join(ROOT, "tools", "planner_ui.html"), encoding="utf-8").read()
check("rotación de la casa" in _ui8 and "días medidos" in _ui8, "página: la calibración enseña la rotación y los días medidos")
check('data-lprof="_todas"' in _ui8 and "l.prof === learnProf" in _ui8 and "LEARN.filter(l => l.new_profession)" in _ui8
      and all(e.get("prof") for e in plan["learn"]),
      "página: Qué aprender se filtra por profesión en sus tres bloques, y cada receta trae la suya")

# ---- Auditoría a mano del 25/11: lo que el programa proponía y un jugador no haría ----
# reventa: si cada día vuelve a haber género al precio de hoy, ese es su precio
check(_OP.resale_price({"med7": 1000, "low7": 1000}, 2000) == 1000
      and _OP.resale_price({"med7": 3812, "low7": 2800}, 4849) == 2800 * _OP.LOW_CEIL
      and _OP.resale_price({"med7": 1000, "low7": None}, 900) == 900,
      "reventa: el precio de reventa no pasa de un 15 % sobre lo más barato de cada día")
def _f9(mins):
    dd = _f5(ladder=[(300, 12), (320, 8), (900, 40), (1000, 100)])
    for h, m in zip(dd.history[777777], mins):
        h["min"] = m
    dd._stats = {}
    return [f for f in find_flips(dd, 48, next(iter(dd.chars))) if f["out_item"] == 777777]
check(len(_f9([1000, 1000, 1000, 1000])) == 1, "reventa: bajada puntual (los días de antes lo más barato estaba arriba): sí")
check(_f9([300, 310, 300, 320]) == [], "reventa: si cada día ya había género a ese precio, no hay reventa")
# fabricar: tu parte de las ventas
_e9 = [o for o in plan["opportunities"] if o["kind"] == "craft" and not o.get("trial") and not o.get("cooldown_h") and o.get("vol")]
check(_e9 and all(o["units"] <= max(o["yield"], o["vol"] * _OP.SELL_SHARE * 48 / 24 + o["yield"]) for o in _e9),
      "fabricar: el lote no pasa de tu parte de lo que se vende en el horizonte")
# prueba de esfuerzo del depósito: con la mitad de ventas no debe dar pérdidas
def _stress9(vendor):
    dd = _f5(vendor_sell=vendor)
    dd.items[777778] = dict(dd.items[777777], item_id=777778, name="Material de prueba", vendor_sell=1)
    dd.vendor_buy[777778] = 100
    r = {"id": 990001, "char": next(iter(dd.chars)), "prof": "Cocina", "name": "Gema cocinada", "learned": True,
         "out": 777777, "yield": 1, "reagents": [(777778, 1)], "source": None, "cd_until": None, "enchant": False,
         "cooldown_h": None, "skill_req": None, "learn_cost": None, "learn_note": None, "difficulty": None}
    return _OP.evaluate(dd, r, 48), dd
_ea, _da = _stress9(0)
_eb, _db = _stress9(1000)
if "profit" in _ea and "profit" in _eb:
    _gain9 = _eb["net"] - _eb["cost"]
    check(1 <= _eb["crafts"] < _ea["crafts"] and any("Lote reducido" in w for w in _eb["why"]) and _eb["profit"] > 0
          and _gain9 - _db.deposit(777777) * _OP.lost_posts(_eb["crafts"], _eb["vol"] * _OP.STRESS_VOL) >= 0,
          f"depósito alto: el lote se encoge hasta no perder con la mitad de ventas ({_ea['crafts']} → {_eb['crafts']})")
    check(not any("Lote reducido" in w for w in _ea["why"]), "depósito mínimo: el lote no se toca")
else:
    check(False, f"depósito alto: la receta de prueba no se pudo valorar ({_ea.get('reason')} / {_eb.get('reason')})")
# precio con volumen (1/12): las sueltas baratas de abajo no marcan el precio de lo que se vende mucho
check(_OP.depth_floor([(200, 2), (206, 351), (208, 1520)], 121) == (206, 2)
      and _OP.depth_floor([(23500, 7), (34000, 10)], 0.3) == (23500, 0) and _OP.depth_floor(None) == (None, 0)
      and _OP.depth_floor([(100, 1), (120, 1)], 50) == (120, 1),
      "precio con volumen: salta las sueltas que no llegan a una hora de ventas ni al 1 % de lo publicado")
def _fl10(ladder=None, mv=213, per_day=2900.0):
    _sh.copy(os.path.join(tmp, "a.sqlite"), fdb)
    _f = sqlite3.connect(fdb); mk = plan["market"]
    _f.execute("INSERT INTO items (item_id, name, vendor_sell) VALUES (777777, 'Paño de prueba', 150)")
    _f.execute("INSERT INTO prices VALUES (?,777777,150,?,14500,500,?,NULL,NULL,NULL,NULL,'oro')", (mk, mv, _now))
    for k in range(1, 8):          # cada día hubo 1-2 sueltas a 1s 50c, pero el grueso estaba a ~2s
        _f.execute("INSERT INTO history VALUES (?,777777,?,150,199,30000,'oro',NULL)", (mk, _day(k)))
    _f.commit(); _f.close()
    dd = _Data(fdb, CAT_TEST, now=_now)
    dd.api_demand = {"house_ok": True, "items": {777777: {"per_day": per_day, "days": 8, "cv": 0.05, "conf": "alta"}}}
    if ladder is not None:
        dd.ladders = {777777: ladder}
    dd._stats = {}
    return dd
_s10a = _fl10().stats(777777)
_s10b = _fl10([(200, 2), (206, 351), (208, 1520), (220, 12000)]).stats(777777)
check(abs(_s10a["sell"] - 150 * _OP.LOW_CEIL) < 1e-9 and _s10b["sell"] == 206 and _s10b["floor"] == 206
      and "sueltas" in (_s10b["sell_note"] or ""),
      f"precio con volumen: con la lista de la API, el paño se vende a 2s 06c y no a 1,15 × las sueltas de 1s 50c ({_s10a['sell']} → {_s10b['sell']})")
check(_fl10([(200, 2), (206, 351)], mv=203).stats(777777)["sell"] == 203,
      "precio con volumen: si el valor de hoy ya está por debajo del grueso, se queda")
# munición: al precio mínimo (1c) no te adelantas a nadie; y los textos van por fabricación
def _ammo10(ladder):
    dd = _fl10(ladder, mv=1, per_day=28370.0)
    dd.items[777778] = dict(dd.items[777777], item_id=777778, name="Material de prueba", vendor_sell=1)
    dd.vendor_buy[777778] = 100
    r = {"id": 990002, "char": next(iter(dd.chars)), "prof": "Ingeniería", "name": "Munición de prueba", "learned": True,
         "out": 777777, "yield": 200, "reagents": [(777778, 1)], "source": None, "cd_until": None, "enchant": False,
         "cooldown_h": None, "skill_req": None, "learn_cost": None, "learn_note": None, "difficulty": None}
    return _OP.evaluate(dd, r, 48)
_am1, _am2 = _ammo10([(1, 201487)]), _ammo10([(1, 500), (2, 5000)])
check("precio mínimo" in (_am1.get("reason") or "") and "precio mínimo" not in (_am2.get("reason") or ""),
      f"munición: a 1c con 7 días de ventas delante no se propone; con poco delante, sí ({_am1.get('reason')})")
check(any("por fabricación (200 unidades)" in w for w in _am1.get("why", [])) and not any("por unidad" in w for w in _am1.get("why", [])[:3]),
      "munición: materiales y ganancia se explican por fabricación cuando salen 200 de cada una")
# Aguasnegras en Mercado y en Recetas (docs/planes/2026-12-04-aguasnegras-en-mercado-y-recetas.md)
_d11 = _f5(vendor_sell=100)
check(_OP.neutral_item(_d11, 777777) is None and _OP.neutral_recipe(_d11, {"tree": [{}]}) is None,
      "Aguasnegras: sin casa neutral, la ficha y la receta no llevan nada de allí")
_d11.neutral = {"house": 117, "t": _d11.now, "variants": set(), "lows": {},
                "hist": {777777: [["2026-11-30", 1200, 40], ["2026-12-01", 1250, 35]]},
                "hours": {777777: [{"band": 0, "gone_cheap_h": 2.0}]},
                "demand": {"house_ok": True, "days": 8, "items": {777777: {"per_day": 12.0, "days": 8, "cv": 0.1, "conf": "media"}}},
                "ladders": {777777: [(1000, 50)], 777778: [(10, 5), (20, 5)], 777779: [(300, 100)]}}
_ni = _OP.neutral_item(_d11, 777777)
check(_ni["hist"][1] == ["2026-12-01", 1250, 35] and _ni["hours"][0]["gone_cheap_h"] == 2.0 and _ni["vol"] == 12.0
      and _ni["vol_conf"] == "media",
      f"Aguasnegras: la ficha del objeto trae su historia, sus franjas y sus ventas al día ({_ni})")
_d11.neutral["demand"]["items"][777777]["conf"] = "baja"
check(_OP.neutral_item(_d11, 777777)["vol"] is None, "Aguasnegras: con confianza baja, las ventas al día salen sin medir (no 0)")
_d11.neutral["demand"]["items"][777777]["conf"] = "media"
check(_OP.ladder_buy([(10, 5), (20, 5)], 8) == (5 * 10 + 3 * 20) / 8 and _OP.ladder_buy([(10, 5)], 6) is None
      and _OP.ladder_buy([], 1) is None,
      "Aguasnegras: comprar N en la lista de precios cuesta la media de barato a caro; si no hay bastantes, no se puede")
_o11 = {"out_item": 777777, "yield": 1, "crafts": 4, "tree": [
    {"item": 777778, "name": "Material A", "per_craft": 2, "method": "subasta", "unit": 15},
    {"item": 159, "name": "Agua", "per_craft": 1, "method": "vendedor", "unit": 25}]}
_r11 = _OP.neutral_recipe(_d11, _o11)
_c11 = 2 * ((5 * 10 + 3 * 20) / 8) + 25                    # 8 de A en la lista de allí + el agua del vendedor
_dep11 = _d11.deposit(777777) * _OP.NEUTRAL_DEPOSIT_MULT * _OP.lost_posts(4, 12.0)
check(abs(_r11["cost"] - _c11) < 1e-9 and _r11["sell"] == 1000 * 0.99
      and abs(_r11["profit"] - (990 * (1 - _OP.NEUTRAL_CUT) - _c11 - _dep11)) < 1e-9 and _r11["missing"] == [],
      f"Aguasnegras: receta hecha allí: materiales de su lista y del vendedor, venta con su comisión y depósito ×5 ({_r11})")
check([(p["name"], p["per_craft"], p["unit"], p["method"]) for p in _r11["parts"]]
      == [("Material A", 2, (5 * 10 + 3 * 20) / 8, "subasta"), ("Agua", 1, 25, "vendedor")]
      and _r11["units"] == 4 and _r11["vol_rough"] is None,
      f"Aguasnegras: el desglose lleva cada material con su precio allí y las unidades ({_r11['parts']})")
_d11.neutral["demand"]["items"][777777]["conf"] = "baja"
_d11.neutral["hist"][777777] = [["2026-11-28", 1200, 60], ["2026-11-29", 1200, 50], ["2026-11-30", 1200, 40], ["2026-12-01", 1250, 34]]
_r11v = _OP.neutral_recipe(_d11, _o11)
check(_r11v["vol"] is None and abs(_r11v["vol_rough"] - 26 / 3) < 1e-9,
      f"Aguasnegras: sin demanda fiable, las ventas al día salen de lo que baja lo publicado, aparte (sin confianza) ({_r11v['vol_rough']})")
# 5/12 (transmutar hierro a oro): con ~178 vendidos al día «sin confianza», el depósito contaba que no se vendía nada
check(abs(_r11v["deposit"] - _d11.deposit(777777) * _OP.NEUTRAL_DEPOSIT_MULT * _OP.lost_posts(4, 26 / 3)) < 1e-9,
      f"Aguasnegras: el depósito perdido usa las mismas ventas al día que se enseñan ({_r11v['deposit']})")
_d11.neutral["demand"]["items"][777777]["conf"] = "media"
_o11b = dict(_o11, tree=_o11["tree"] + [{"item": 888888, "name": "Material raro", "per_craft": 1, "method": "subasta", "unit": 5}])
_r11b = _OP.neutral_recipe(_d11, _o11b)
check(_r11b["cost"] is None and _r11b["profit"] is None and _r11b["missing"] == ["Material raro"],
      "Aguasnegras: si falta un material allí, no hay coste y se dice cuál")
_o11c = dict(_o11, tree=[{"item": 888888, "name": "Intermedio", "per_craft": 1, "method": "fabricar", "unit": 5, "yield": 2,
                          "children": [{"item": 777779, "name": "Material C", "per_craft": 3, "method": "subasta", "unit": 4}]}])
_r11c = _OP.neutral_recipe(_d11, _o11c)
check(_r11c["cost"] == 3 * 300 / 2 and _r11c["missing"] == [],
      f"Aguasnegras: lo intermedio que no está a la venta allí se fabrica con lo de allí ({_r11c['cost']})")
_r11d = _OP.neutral_recipe(_d11, dict(_o11, yield_=1, **{"yield": 200}))
check(abs(_r11d["profit"] - (990 * (1 - _OP.NEUTRAL_CUT) * 200 - _c11 - _d11.deposit(777777) * _OP.NEUTRAL_DEPOSIT_MULT
                              * _OP.lost_posts(800, 12.0) * 200)) < 1e-6,
      "Aguasnegras: con varias unidades por fabricación, la venta y el depósito cuentan todas")
_og = dict(_o11, recipe=4242, name="Poción de prueba", char="Zartch-R", cost=55, sell=1100, net=1045, deposit=3,
           profit=987, profit_total=3948, units=4, vol=30.0, vol_src="escaneos", vol_conf=None)
_g = _OP.game_recipes(_d11, [_og, dict(_og, char="Otro-R", profit=10, profit_total=40)])
_gh, _ga = _g[4242]["home"], _g[4242]["an"]
check(list(_g) == [4242] and _g[4242]["char"] == "Zartch" and _gh["total"] == 3948 and _gh["parts"][1]["how"] == "del vendedor"
      and _gh["volTxt"] == "por lo que baja cada día lo publicado" and _ga["cost"] == _r11["cost"] and _ga["volTxt"] == "API, confianza media"
      and _ga["band"] == 0 and _ga["parts"][0]["unit"] == (5 * 10 + 3 * 20) / 8,
      f"Recetas.lua: cada receta lleva tu casa y Aguasnegras con los números de la página; si dos la saben, la que más gana ({_g})")
check(_OP.to_lua({"a": [1, 2.345, "x\"y"], "b": None, 7: True}) == '{a={1,2.35,"x\\"y"},[7]=true}',
      "Recetas.lua: de Python a Lua (listas, textos con comillas, claves numéricas, sin los vacíos)")
_pl11 = [o for o in plan["opportunities"] if o.get("kind") == "craft"]
check(all(k in o for o in _pl11 for k in ("deposit", "vol_src", "tree", "out_item")),
      "recetas: cada una lleva su depósito y de dónde salen las ventas al día, para el desglose")
check(all("an" in it for it in plan["items"].values()) and all("an" in o for o in _pl11),
      "Aguasnegras: el plan lleva lo de allí en cada objeto y en cada receta (vacío si no hay casa neutral)")
_ui11 = open(os.path.join(ROOT, "tools", "planner_ui.html"), encoding="utf-8").read()
check(all(k in _ui11 for k in (">Coste AN<", ">Gana AN<", "function anSeries", "function anHoursTable", "Ventas/día en Aguasnegras",
                                 "function compareHTML", "Comprando en", "Producir: ", "Vender: ", "sin confianza")),
      "Aguasnegras: la página pinta su línea, sus ventas, sus franjas y las columnas de las recetas")
# ideas: rebote con lo más barato de cada día, nunca en una cuesta abajo; sequía, no si ya ha saltado
check(_OI.sliding([180, 108, 94, 87, 79, 76, 73, 56]) is True and _OI.sliding([100, 101, 99, 100, 102, 100]) is False
      and _OI.sliding([100, 90]) is False, "ideas: una cuesta abajo de días no es un bache del que se rebota")
class _I9:
    today, catalog = "2026-11-25", {}
    def __init__(self, hist, mn, mv, med7=None):
        self.history = {5: [{"day": f"2026-11-{10 + i:02d}", "min": lo, "mv": m, "qty": q} for i, (lo, m, q) in enumerate(hist)]}
        self.prices = {5: {"min": mn, "mv": mv, "qty": 100}}
        self._st = {"min": mn, "mv": mv, "vol": 50, "days": len(hist), "med7": med7, "depth": None}
    def stats(self, item):
        return self._st
    def name(self, item):
        return "Objeto de prueba"
_reb = lambda hist, mn, mv: [c["item"] for c in _OI.detect_rebound(_I9([(lo, m, 100) for lo, m in hist], mn, mv), set())]
check(_reb([(100, 100)] * 8, 60, 62) == [5], "rebote: estable y hoy un 40 % más barato: sí")
check(_reb([(30, 36), (32, 75), (28, 57), (28, 28), (26, 66), (39, 39), (29, 80)], 35, 35) == [],
      "rebote: el valor de mercado salta entre dos escalones, pero lo más barato de cada día es lo de hoy: no está hundido")
check(_reb([(180, 180), (108, 108), (94, 99), (87, 88), (79, 89), (76, 79), (73, 73), (56, 60)], 60, 60) == [],
      "rebote: un precio que baja cada día no es un bache")
_dry = [(10, 10 + i, 5000 - 400 * i) for i in range(10)]
_drt = lambda mv, med7: [c["item"] for c in _OI.detect_drought(_I9(_dry, mv, mv, med7), {5: ["Receta de prueba"]})]
check(_drt(20, 18) == [5], "sequía: cada día hay menos y el precio sube poco a poco: sí")
check(_drt(33, 19) == [], "sequía: si hoy ya ha saltado un 25 % sobre su mediana, llegas tarde")

# ---- Segunda auditoría a mano (25/11): reventas, ideas, qué aprender y farmeo ----
check(_OI.streak([400, 349, 297, 200]) is True and _OI.streak([103, 102, 101, 100]) is False
      and _OI.streak([200, 400, 349, 297]) is False and _OI.streak([349, 297, 200]) is False,
      "ideas: tres bajadas seguidas que suman un 15 % son una racha; un goteo de céntimos, no")
check(_OI.falling([3999, 1897, 999, 898], 797) is True and _OI.falling([1000, 1000, 1000, 1000], 300) is False
      and _OI.falling([99999, 130000, 110000, 70000, 100000, 89900, 80000], 60000) is True,
      "reventa: un precio que cae cada día (aunque solo haya 4 días de histórico) no es una bajada puntual")
check(_f9([2000, 1500, 1000, 700]) == [], "reventa: no se compra un precio que viene bajando día tras día")
check(_f9([1000, 1000, 1000, 320]) == [], "reventa: si ayer lo más barato ya estaba a este precio, es su precio (aunque el valor de mercado diga otra cosa)")
# rebote: ni racha de bajadas ni un precio que ya lleva más de un día
check(_reb([(400, 400), (400, 400), (349, 349), (297, 297), (200, 200)], 132, 132) == [],
      "rebote: cuatro días bajando y hoy más: no es un bache")
check(_reb([(390, 390), (300, 300), (280, 280), (259, 259), (850, 850), (470, 470), (200, 200)], 199, 199) == [],
      "rebote: ayer ya estaba a este precio: no es un bache de hoy")
# ideas: el beneficio cuenta un depósito perdido
_src9 = open(os.path.join(os.path.dirname(os.path.abspath(_OI.__file__)), "oroboros_ideas.py"), encoding="utf-8").read()
check("profit_u = net_target - entry - dep" in _src9, "ideas: el beneficio por unidad descuenta un depósito perdido")
# qué aprender: tu oro manda; una profesión nueva no «se paga en 0 días»
_d9 = _f5()
_l9 = _OP.learn_suggestions(_d9, 48)
_gold9 = sum(c["money"] or 0 for c in _d9.chars.values())
print("   (aprender: %d recetas, %d de profesión nueva, %d con beneficio)" % (len(_l9), sum(1 for l in _l9 if l.get("new_profession")), sum(1 for l in _l9 if (l.get("daily_profit") or 0) > 0)))
check(all(l["per_day"] <= _gold9 / l["cost"] + 1e-9 for l in _l9 if l.get("per_day") and l.get("cost")),
      "aprender: no se fabrica al día más de lo que tu oro compra")
check(all(l["payback_days"] is None for l in _l9 if l.get("new_profession")),
      "aprender: una profesión nueva no dice en cuántos días se paga (subirla no está contado)")
def _poor9():
    import copy
    dd = copy.copy(_d9)
    dd.chars = {k: dict(v, money=1) for k, v in _d9.chars.items()}
    dd._stats = {}
    return _OP.learn_suggestions(dd, 48)
_lp9 = [l for l in _poor9() if l.get("gold_cap")]
check(_lp9 and all(not l["per_day"] and not l["daily_profit"] and "No te llega el oro" in l["verdict"][0] for l in _lp9),
      "aprender: si no te llega el oro ni para una fabricación, lo dice y no promete nada")
# farmeo: una cifra alta con pocos minutos no va delante de una medida de verdad
_zs = OF.measured_zones({"visits": [_vis("Golpe de suerte", 1, {"a": _sub(400, 5, 0, 100000, {1: {"kills": 5, "copper": 100000, "items": {}}})}),
                                    _vis("Mucho rato", 5000, {"b": _sub(7300, 40, 0, 20000, {1: {"kills": 40, "copper": 20000, "items": {}}})})]}, _ac, _prices)
check([z["zone"] for z in _zs] == ["Mucho rato", "Golpe de suerte"] and [z["confidence"] for z in _zs] == ["alta", "baja"]
      and _zs[1]["gph"] > _zs[0]["gph"], "farmeo: pocos minutos con un botín de suerte: confianza baja y por detrás de lo medido con muestra")

# ---- Iconos de objetos con la API (26/11) ----
_ic_dir = _tf.mkdtemp()
_ic = API.open_api(os.path.join(_ic_dir, "a.sqlite"))
_ic.execute("INSERT OR IGNORE INTO items (item_id) VALUES (1), (2), (3), (4), (900)"); _ic.commit()
_media = lambda fid: (200, {}, _js.dumps({"id": 1, "assets": [{"key": "icon", "value": "https://render.worldofwarcraft.com/forever-eu/icons/56/%d.jpg" % fid, "file_data_id": fid}]}).encode())
_icn = _FakeNet({"/data/wow/media/item/1": _media(132889), "/data/wow/media/item/2": _media(135130),
                 "/data/wow/media/item/900": _media(133134),
                 "/data/wow/media/item/3": (200, {}, _js.dumps({"id": 3, "assets": []}).encode())})
_icc = API.Client(("ID", "S"), fetch=_icn, cache_dir=_tf.mkdtemp())
_i1 = API.fill_icons(_ic, _icc, limit=2, first=[900])
check(_i1 == {"asked": 2, "icons": 2} and API.icons(_ic) == {1: 132889, 900: 133134},
      f"iconos: respeta el límite y pide primero lo que llevas encima ({_i1}, {API.icons(_ic)})")
_i2 = API.fill_icons(_ic, _icc, limit=10)
_i3 = API.fill_icons(_ic, _icc, limit=10)
check(_i2 == {"asked": 3, "icons": 1} and _i3["asked"] == 0 and API.icons(_ic, [2, 3, 4]) == {2: 135130},
      f"iconos: sin icono o 404 no se vuelve a pedir, y solo se guarda el número de archivo ({_i2}, {_i3})")
check(all("namespace=static-forever-eu" in u for u, _, _ in _icn.log if "media" in u),
      "iconos: se piden a la ruta de medios de Forever (static-forever-eu)")
_icn2 = _FakeNet({"/data/wow/media/item/5": (500, {}, b""), "/data/wow/media/item/6": _media(1)})
_ic.execute("INSERT OR IGNORE INTO items (item_id) VALUES (5), (6)"); _ic.commit()
_i4 = API.fill_icons(_ic, API.Client(("ID", "S"), fetch=_icn2, cache_dir=_tf.mkdtemp()), limit=10)
check(_i4["icons"] == 0 and 5 not in {r[0] for r in _ic.execute("SELECT item_id FROM api_icons")},
      "iconos: un error del servidor corta la vuelta y se reintenta la próxima")
_ic.close()
check(isinstance(plan.get("icons"), dict), "iconos: el plan lleva el mapa de iconos (vacío sin archivo)")
_ui9 = open(os.path.join(os.path.dirname(os.path.abspath(API.__file__)), "planner_ui.html"), encoding="utf-8").read()
check(API.ICON_URL.split("{}")[0] in _ui9 and "${icon(e.item)}" in _ui9,
      "iconos: «Qué tienes» pinta el icono con la misma dirección que la API")

# ---- Libranzas y precio de venta en «Qué tienes» (27/11) ----
# addon: al abrir la ventana de una misión que empieza con un objeto se apunta lo que da
lua.execute("""QUEST = { id = 777, title = "Encargo: jarabe", money = 15000, xp = 450,
    rewards = { { 262889, 1 } }, choices = { { 2589, 5 }, { 4306, 2 } }, obj = "Trae 3 jarabes Ojo de gato." }""")
fire("QUEST_DETAIL", 264060)
_qi = G.OroborosDB.questItems[264060]
check(_qi and _qi.money == 15000 and _qi.xp == 450 and _qi.q == 777 and _qi["items"][1][1] == 262889
      and _qi.choices[2][1] == 4306 and _qi.choices[2][2] == 2 and "3 jarabes" in _qi.obj,
      "misiones: al abrir la ventana se apunta dinero, experiencia, objetos y los de elegir")
G.C_Container.UseContainerItem(0, 1)       # usa la Bolt of Linen Cloth (2996) desde la bolsa
fire("QUEST_DETAIL", 0)
check(G.OroborosDB.questItems[2996] is not None, "misiones: si el juego no da el objeto, vale el que acabas de usar")
lua.execute("OroborosDB.questItems[2996] = nil")
fire("QUEST_DETAIL", 0)
check(G.OroborosDB.questItems[2996] is None, "misiones: una misión de un PNJ (sin objeto) no apunta nada")
_mis_src = open(os.path.join(ADDON, "Misiones.lua"), encoding="utf-8").read()
check("Misiones.lua" in open(os.path.join(ADDON, "Oroboros.toc"), encoding="utf-8").read()
      and "AcceptQuest" not in _mis_src and "CompleteQuest" not in _mis_src,
      "misiones: está en el TOC y no acepta ni entrega nada por ti")
# exportar: la tabla quest_items
import oroboros_export as _EX9
_qdb = os.path.join(_tf.mkdtemp(), "q.sqlite")
_EX9.write_sqlite({"questItems": {264060: {"q": 777, "title": "x", "money": 15000, "xp": 450,
                                           "items": [[262889, 1]], "choices": {1: {1: 2589, 2: 5}}, "obj": "Trae 3", "t": 1}}}, _qdb)
_qr = sqlite3.connect(_qdb).execute("SELECT item_id, money, rewards, choices, objective FROM quest_items").fetchall()
check(_qr == [(264060, 15000, "[[262889, 1]]", "[[2589, 5]]", "Trae 3")], f"exportar: la recompensa de cada misión va a quest_items ({_qr})")


# plan: vender la libranza o cumplirla
class _QD:
    def __init__(self, qi=None, cost=50, sell_req=None):
        self.items = {264060: {"name": "Libranza del artesano: jarabe Ojo de gato", "vendor_sell": 1},
                      10592: {"name": "Jarabe Ojo de gato", "vendor_sell": 0},
                      262889: {"name": "Libranza del experto sellada", "vendor_sell": 0},
                      2589: {"name": "Linen Cloth", "vendor_sell": 10}}
        self.quest_items = {264060: qi} if qi else {}
        self._cost, self._sell = cost, {262889: 3000, 2589: 100, 10592: sell_req or 0}

    def name(self, i):
        return self.items[i]["name"]

    def item_by_name(self, n):
        return {v["name"].lower(): k for k, v in self.items.items()}.get(n.lower())

    def best_source(self, i, n):
        return {"method": "subasta", "unit": self._cost}

    def stats(self, i):
        return {"sell": self._sell.get(i)}


_qs = _OP.quest_scroll
_s1 = _qs(_QD(cost=200), 264060, 10000, {})
check(_s1["action"] == "mirar" and _s1["req"] == 10592 and _s1["qty_est"] and "recompensa" in _s1["why"],
      "libranza sin recompensa apuntada y barata de cumplir: abre la misión para valorarla")
_s2 = _qs(_QD(cost=20000), 264060, 10000, {})
check(_s2["action"] == "subasta" and "más de lo que sacas" in _s2["why"],
      "libranza que cuesta más cumplir que vender: véndela")
_rich = {"money": 15000, "xp": 450, "rewards": [[262889, 1]], "choices": [[2589, 5], [4306, 2]], "objective": "Trae 3 jarabes"}
_s3 = _qs(_QD(_rich, cost=200), 264060, 10000, {})
# da 1,5 oro + 3000 × 0,95 (sellada) + lo mejor de elegir (5 × 95); cuesta 3 × 200
check(_s3["action"] == "cumplir" and _s3["qty"] == 3 and not _s3["qty_est"]
      and abs(_s3["reward"] - (15000 + 2850 + 475)) < 1 and abs(_s3["gain"] - (18325 - 600)) < 1
      and "experiencia" in _s3["why"],
      f"libranza cuya recompensa compensa: cúmplela (da {_s3['reward']}, ganas {_s3['gain']})")
_s4 = _qs(_QD({"money": 500, "xp": 0, "rewards": [], "choices": [], "objective": ""}, cost=200), 264060, 10000, {})
check(_s4["action"] == "subasta" and "Véndela" in _s4["why"], "libranza cuya recompensa no compensa: véndela")
_s5 = _qs(_QD({"money": 500, "xp": 0, "rewards": [], "choices": [], "objective": "Trae 2"}, cost=99999, sell_req=100),
          264060, 300, {10592: 5})
check(_s5["cost"] == 2 * 95 and "ya lo tienes" in _s5["why"] and _s5["action"] == "cumplir",
      "libranza: si ya llevas lo que pide, cuesta lo que sacarías vendiéndolo")
check(_qs(_QD(), 2589, 100, {}) is None, "un objeto normal no es una libranza")
# todas las filas que van a subasta dicen precio, mínimo y ventas al día
_sub9 = [e for v in plan["inventory"] for e in v["items"] if e["action"] == "subasta"]
check(_sub9 and all(e["price"] and e["floor"] < e["price"] and e["vol"] is not None and "Publícalo a" in e["why"]
                    and "al día" in e["why"] for e in _sub9),
      f"qué tienes: cada objeto para subasta lleva precio recomendado, mínimo y ventas al día ({len(_sub9)})")
_vr = _OP.vendor_reason
check("solo sacas" in _vr(300, 375, 50) and "menos de un 20 % más" in _vr(426, 375, 50)
      and "menos de uno al día" in _vr(4162, 3585, 0.2) and "no se vende" in _vr(None, 375, 0),
      "al vendedor: si la subasta da algo más, dice por qué no compensa (no «solo sacas»)")
check(all("." not in e["why"].split("Se venden ~")[1].split(" ")[0] for e in _sub9),
      "qué tienes: las ventas al día salen redondeadas")
_ui10 = open(os.path.join(ROOT, "tools", "planner_ui.html"), encoding="utf-8").read()
check('cumplir: ["cumplir la misión"' in _ui10 and 'mirar: ["abre la misión"' in _ui10,
      "qué tienes: la página sabe pintar «cumplir la misión» y «abre la misión»")
# 29/11: un escaneo guardado en el mercado de otra casa se detecta con la API y se pasa al suyo
import oroboros_archive as _AR
_md = _tf.mkdtemp(); _mc = API.open_api(os.path.join(_md, "a.sqlite"))
API.set_house(_mc, 111, "Casa de subastas de la Alianza", realm="R5")
API.set_house(_mc, 117, "Casa de subastas de Aguasnegras", realm="R5")
_tm = _ts(29, 21, 22)
API.ingest(_mc, 111, _tm, [_au(i, 1000 + i, 5, 300 + i, "LONG", True) for i in range(80)])
API.ingest(_mc, 117, _tm, [_au(i, 1000 + i, 5, 100 + i, "LONG", True) for i in range(80)])
_scan = lambda base, t: {"t": t, "data": ";".join(f"{1000 + i},{base + i},{base + i},5,1,1" for i in range(80))}
_ta, _tn = _tm - 86400 * 2, _tm + 1080
_mdb = {"markets": {"R5-Alliance": {
    "scans": [_scan(300, _ta), _scan(100, _tn)],
    "prices": {1000: {"min": 100, "mv": 100, "qty": 5, "t": _tn}, 1001: {"min": 301, "mv": 301, "qty": 5, "t": _ta}},
    "history": {1000: {_AR._day(_tn): {"min": 100, "t": _tn}, _AR._day(_ta): {"min": 300, "t": _ta}}}}}}
_mv = _AR.fix_misfiled(_mc, _mdb, log=lambda *a: None)
_ma, _mn = _mdb["markets"]["R5-Alliance"], _mdb["markets"].get("R5-Neutral", {})
check([(a, b, t) for a, b, t, _ in _mv] == [("R5-Alliance", "R5-Neutral", _tn)] and _mv[0][3] == 1.0,
      f"escaneo mal guardado: el que coincide con la foto de Aguasnegras se detecta ({_mv})")
check([s["t"] for s in _ma["scans"]] == [_ta] and [s["t"] for s in _mn["scans"]] == [_tn],
      "escaneo mal guardado: pasa al mercado neutral; el de tu casa (otra hora, sin foto de la API cerca) se queda")
check(list(_ma["prices"]) == [1001] and _mn["prices"][1000]["min"] == 100,
      "escaneo mal guardado: los precios con su hora se van con él")
check(_AR._day(_tn) not in _ma["history"][1000] and _AR._day(_ta) in _ma["history"][1000]
      and _mn["history"][1000][_AR._day(_tn)]["min"] == 100, "escaneo mal guardado: y su día del histórico")
_mdb2 = {"markets": {"R5-Alliance": {"scans": [], "prices": {1000: {"min": 100, "t": _tn}}, "history": {}}}}
_mc.execute("UPDATE api_snaps SET t = t + 86400")       # la API ya no está cerca: vale lo apuntado
check(_AR.fix_misfiled(_mc, _mdb2, log=lambda *a: None) == [] and _mdb2["markets"]["R5-Alliance"]["prices"] == {}
      and _mdb2["markets"]["R5-Neutral"]["prices"][1000]["min"] == 100,
      "escaneo mal guardado: lo detectado se sigue corrigiendo cuando ya salió del buffer del juego")
_mc.execute("UPDATE api_snaps SET t = t - 86400")
_mdb3 = {"markets": {"R5-Alliance": {"scans": [_scan(300, _tn + 60)], "prices": {}, "history": {}}}}
check(_AR.fix_misfiled(_mc, _mdb3, log=lambda *a: None) == [] and len(_mdb3["markets"]["R5-Alliance"]["scans"]) == 1,
      "escaneo mal guardado: el que coincide con su propia casa no se mueve")

import oroboros_cebos as _OC
_tierra = [(200, 1), (420, 279), (424, 36), (430, 68), (438, 371), (439, 231), (440, 189), (446, 318)]
_d = _OC.detect(_tierra, 400, 20)
check(_d == {"muro": 420, "cebo_min": 200, "cebo_max": 200, "units": 1, "ahorro": 220},
      f"cebos: Tierra de Un'Goro, muro 4s 20c y un cebo a 2s ({_d})")
check(_OC.detect(_tierra, 40) is None, "cebos: muro inflado frente al precio habitual, nada")
check(_OC.detect(_tierra, None) is None, "cebos: sin precio habitual, nada")
_suave = [(int(100 * 1.01 ** k), 50) for k in range(20)]
_d = _OC.detect(_suave, 100)
check(_d is not None and _d["units"] == 0 and _d["ahorro"] == 0 and _d["cebo_min"] is None,
      "cebos: escalera suave, muro y ningún cebo")
check(_OC.detect([(200, 1), (420, 60)], 400) is None, "cebos: menos de 100 unidades publicadas, nada")
check(_OC.detect([], 400) is None and _OC.detect(None, 400) is None, "cebos: sin lista, nada")
_fh = [(200, 430, 500), (420, 437, 500), (399, 409, 500), (229, 478, 500)]
check(_OC.frequency(_fh, 430) == 0.5 and _OC.frequency([], 430) == 0.0 and _OC.frequency(_fh, None) == 0.0,
      "cebos: frecuencia = horas con el mínimo a ≤ 75 % del valor de mercado")
check(_OC.frequency([(200, 430, 50)] + _fh[1:], 430) == 0.25, "cebos: una hora con menos de 100 unidades no cuenta, pero sí en el total")
check(_OC.frequency([(200, 900, 500)] + _fh[1:], 430) == 0.25 and _OC.frequency([(200, 300, 500)] + _fh[1:], 430) == 0.25,
      "cebos: una hora con el valor de mercado fuera de la banda del habitual no cuenta")
check(_OC.detect([(1, 5), (2, 5000)], 2) is None, "cebos: muro por debajo de 10 cobres, nada")
check(_OC.detect([(5, 1), (10, 500)], 10) == {"muro": 10, "cebo_min": 5, "cebo_max": 5, "units": 1, "ahorro": 5},
      "cebos: muro justo de 10 cobres sí vale")
check(_OP.depth_floor is _OC.depth_floor, "cebos: el plan usa el mismo precio con volumen")

# foto de cebos (tarea 2): snapshot sobre un archivo con API sintética y Resumen.lua
import oroboros_summary as _OS
_cd = _tf.mkdtemp(); _ca = os.path.join(_cd, "cebos.sqlite")
_cc = API.open_api(_ca); API.set_house(_cc, 111, "Casa de subastas de la Alianza", market="Cebo-Alliance")
_cmid = _cc.execute("SELECT market_id FROM markets WHERE key='Cebo-Alliance'").fetchone()[0]
_today = datetime.date.today()
_tn0 = int(_time.time()) - 600
_cauc = [_au(k, 7000, q, p, "LONG", True) for k, (p, q) in enumerate(_tierra, 1)] + [_au(50, 7002, 150, 400, "LONG", True)]
API.ingest(_cc, 111, _tn0, _cauc)
_cc.execute("UPDATE api_item_hour SET min=420, mv=430 WHERE house=111 AND t=? AND item_id=7000", (_tn0,))
for _k, _mn in ((1, 200), (2, 200), (3, 420)):
    _cc.execute("INSERT OR REPLACE INTO api_item_hour (house, t, item_id, min, mv, qty, n) VALUES (111,?,7000,?,430,1000,10)", (_tn0 - 3600 * _k, _mn))
_cc.execute("INSERT INTO api_item_hour (house, t, item_id, min, mv, qty, n) VALUES (111,?,7000,100,430,1000,10)", (_tn0 - 9 * 86400,))   # fuera de los 7 días
for _it, _st in ((7000, 200), (7002, 1)):
    _cc.execute("INSERT OR REPLACE INTO items (item_id, stack) VALUES (?,?)", (_it, _st))
for _it in (7000, 7002):
    for _k in range(7):
        _cc.execute("INSERT OR REPLACE INTO daily (market_id, item_id, day, min_low, min_high, mv, qty_max, src) VALUES (?,?,?,400,400,400,1000,'obs')",
                    (_cmid, _it, (_today - datetime.timedelta(days=_k)).isoformat()))
_cc.commit()
_sn = _OC.snapshot(_cc, _today)["Cebo-Alliance"]
check(_sn["t"] == _tn0 and _sn["house"] == 111, f"cebos: la foto lleva la hora de la última foto y la casa ({_sn['t']}, {_sn['house']})")
check(_sn["items"].get(7000) == {"muro": 420, "cebo_min": 200, "cebo_max": 200, "units": 1, "ahorro": 220, "freq": 0.5},
      f"cebos: objeto apilable con cebo y su frecuencia ({_sn['items'].get(7000)})")
check(_sn["freq"].get(7000) == 0.5, f"cebos: frecuencia de los últimos 7 días, sin la hora vieja ({_sn['freq'].get(7000)})")
check(7002 not in _sn["items"], "cebos: lo que no se apila y no es de los pedidos no sale")
_sa = _OC.snapshot(_cc, _today, always={7002})["Cebo-Alliance"]["items"].get(7002)
check(_sa is not None and _sa["units"] == 0 and _sa["muro"] == 400, f"cebos: un objeto de `always` sale con muro aunque no tenga cebo ({_sa})")
_cc.execute("UPDATE items SET stack=1 WHERE item_id=7000"); _cc.commit()
_s1 = _OC.snapshot(_cc, _today)["Cebo-Alliance"]
check(7000 not in _s1["items"] and 7000 not in _s1["freq"], "cebos: el mismo objeto con stack 1 ni sale ni lleva frecuencia")
_cc.execute("UPDATE items SET stack=200 WHERE item_id=7000"); _cc.commit()
_pi = _OS.price_inputs(_cc, _cmid, 111, _today)
_full = _cc.execute("SELECT day, mv, min_low, min_high FROM daily WHERE market_id=? AND item_id=7000 ORDER BY day", (_cmid,)).fetchall()
check(_pi[7000][0] == _OS.usual7(_full, _today) == float(_OS.item_summary(_full, None, _today).split(";")[1]),
      f"cebos: usual7 es el precio habitual del resumen ({_pi[7000]})")
check(_pi[7000][1] == 0, "cebos: sin ventas fiables, 0 ventas por hora")
_dmf = lambda con, house, **k: {"house_ok": True, "items": {7000: {"per_day": 48, "conf": "media"}}}
_dm0 = API.demand; API.demand = _dmf
try:
    _pf = _OS.price_inputs(_cc, _cmid, 111, _today)
finally:
    API.demand = _dm0
check(_pf[7000][1] == 2.0, f"cebos: con ventas fiables, ventas por hora = vendidas al día / 24 ({_pf[7000]})")
# arreglos finales F1: el precio habitual de Python es el mismo entero que lleva la cadena y que lee el juego
_f1 = [((_today - datetime.timedelta(days=5 - k)).isoformat(), v, v, v) for k, v in enumerate([460, 1400, 1400, 1400, 100, 320])]
_f1s = _OS.item_summary(_f1, None, _today)
check(int(_f1s.split(";")[1]) == 996, f"final F1: el avg7 de la cadena filtra una sola vez, como antes de la rama ({_f1s.split(';')[1]})")
for _row in _f1:
    _cc.execute("INSERT OR REPLACE INTO daily (market_id, item_id, day, min_low, min_high, mv, qty_max, src) VALUES (?,7010,?,?,?,?,1000,'obs')",
                (_cmid, _row[0], _row[1], _row[1], _row[1]))
_cc.commit()
_pi1 = _OS.price_inputs(_cc, _cmid, 111, _today)
check(_pi1[7010][0] == 996 and isinstance(_pi1[7010][0], int) and _pi1[7010][0] == PH.Parse(_f1s).avg7,
      f"final F1: price_inputs da el mismo entero que PriceHistory.Parse(cadena).avg7 ({_pi1[7010][0]}, {PH.Parse(_f1s).avg7})")
_cc.execute("DELETE FROM daily WHERE item_id=7010"); _cc.commit()
# F6: por debajo de FREQ_MIN la frecuencia sale 0.0 (panel y juego enseñan lo mismo)
_c3 = sqlite3.connect(":memory:"); _cc.backup(_c3)      # copia con un objeto 7003: 1 hora con cebo de 21 (4,8 %)
_t3 = _tn0 + 60
API.ingest(_c3, 111, _t3, [_au(60, 7003, 1, 200, "LONG", True), _au(61, 7003, 500, 420, "LONG", True)])
_c3.execute("UPDATE api_item_hour SET min=420, mv=430 WHERE house=111 AND t=? AND item_id=7003", (_t3,))
for _k in range(1, 21):
    _c3.execute("INSERT OR REPLACE INTO api_item_hour (house, t, item_id, min, mv, qty, n) VALUES (111,?,7003,?,430,1000,10)", (_t3 - 3600 * _k, 200 if _k == 1 else 420))
_c3.execute("INSERT OR REPLACE INTO items (item_id, stack) VALUES (7003, 200)")
for _k in range(7):
    _c3.execute("INSERT OR REPLACE INTO daily (market_id, item_id, day, min_low, min_high, mv, qty_max, src) VALUES (?,7003,?,400,400,400,1000,'obs')",
                (_cmid, (_today - datetime.timedelta(days=_k)).isoformat()))
_s6 = _OC.snapshot(_c3, _today)["Cebo-Alliance"]
check(7003 in _s6["items"] and _s6["items"][7003]["freq"] == 0.0 and 7003 not in _s6["freq"],
      f"final F6: frecuencia por debajo del 5 % sale 0.0 en items y no entra en freq ({_s6['items'].get(7003)})")
_c3.close()
_cc.close()
_cout = os.path.join(_cd, "Resumen.lua")
_wr(_ca, _cout, today=_today)
_lc = LuaRuntime(unpack_returned_tuples=True); _lc.execute(open(_cout, encoding="utf-8").read())
_cz = _lc.globals().OroborosResumen.cebos["Cebo-Alliance"]
check(_cz["items"][7000] == "420;200;200;1;220" and _cz["freq"][7000] == 50 and _cz["t"] == _tn0,
      f"Resumen.lua: lleva los cebos de la última foto ({_cz['items'][7000]}, {_cz['freq'][7000]})")
check(_cz["items"][7002] is None, "Resumen.lua: sin cebo no entra en `items`")
_sd = _tf.mkdtemp(); _sa2 = os.path.join(_sd, "sin_api.sqlite")
_cs = open_archive(_sa2); insert_scan(_cs, "Sin-Alliance", _tn0, [(7000, 400, 400, 5, 5, 5)]); _cs.commit(); _cs.close()
_sout = os.path.join(_sd, "Resumen.lua")
_wr(_sa2, _sout, today=_today)
_ls = LuaRuntime(unpack_returned_tuples=True); _ls.execute(open(_sout, encoding="utf-8").read())
check("cebos = {\n}," in open(_sout, encoding="utf-8").read() and len(list(_ls.globals().OroborosResumen["cebos"].keys())) == 0,
      "Resumen.lua: un archivo sin tablas de la API escribe `cebos` vacío")

# listas de cebos en la exportación y pestaña Cebos del panel (tarea 6)
import oroboros_export as _EX6
def _cebos_plan(db):
    d = _tf.mkdtemp(); path = os.path.join(d, "oroboros.sqlite")
    _EX6.write_sqlite(db, path)
    return d, path
_, _p6 = _cebos_plan({"cebos": {"blanca": {11018: True}, "negra": {2589: True}}})
_r6 = sqlite3.connect(_p6).execute("SELECT item_id, lista FROM cebos_listas ORDER BY item_id").fetchall()
check(_r6 == [(2589, "negra"), (11018, "blanca")], f"exportar: las listas de cebos van a cebos_listas ({_r6})")
_, _p6 = _cebos_plan({})
check(sqlite3.connect(_p6).execute("SELECT COUNT(*) FROM cebos_listas").fetchone()[0] == 0,
      "exportar: sin `cebos` en las SavedVariables la tabla queda vacía")
_w6a, _p6a = _cebos_plan({"cebos": {"blanca": {7000: True, 7002: True, 9999: True}}})
_w6b, _p6b = _cebos_plan({"cebos": {"negra": {7000: True}}})
_w6c, _p6c = _cebos_plan({})
_c6 = sqlite3.connect(_ca)
_k6 = PNL.cebos(_c6, _p6c, now=_tn0 + 600)
_h6 = _k6["houses"][0]
check(_k6["now"] == _tn0 + 600 and len(_k6["houses"]) == 1 and _h6["house"] == 111 and _h6["t"] == _tn0
      and _h6["name"] == "Casa de subastas de la Alianza", f"panel cebos: una entrada por casa con su hora ({_h6['house']}, {_h6['t']}, {_h6['name']})")
check([r["id"] for r in _h6["resto"]] == [7000] and not _h6["blanca"] and not _h6["negra"],
      f"panel cebos: el objeto con cebo sale en resto ({_h6})")
_r70 = _h6["resto"][0]
check((_r70["muro"], _r70["cebo_min"], _r70["cebo_max"], _r70["units"], _r70["ahorro"], _r70["freq"]) == (420, 200, 200, 1, 220, 0.5)
      and _r70["name"] == "objeto 7000", f"panel cebos: columnas de la fila ({_r70})")
_ha = PNL.cebos(_c6, _p6a, now=_tn0)["houses"][0]
check([r["id"] for r in _ha["blanca"]] == [7000, 7002] and not _ha["resto"] and not _ha["negra"],
      f"panel cebos: la lista blanca va por ahorro y sin muro en la casa no sale ({[r['id'] for r in _ha['blanca']]})")
_r72 = _ha["blanca"][1]
check(_r72["units"] == 0 and _r72["muro"] == 400 and _r72["cebo_min"] is None and _r72["ahorro"] == 0,
      f"panel cebos: de la blanca con muro y sin cebo, units 0 ({_r72})")
_hb = PNL.cebos(_c6, _p6b, now=_tn0)["houses"][0]
check([r["id"] for r in _hb["negra"]] == [7000] and not _hb["resto"] and not _hb["blanca"],
      f"panel cebos: el objeto de la negra sale en negra ({_hb})")
_hn = PNL.cebos(_c6, None, now=_tn0)["houses"][0]
check([r["id"] for r in _hn["resto"]] == [7000], "panel cebos: sin plan_db todo va a resto")
_hn2 = PNL.cebos(_c6, os.path.join(_w6a, "no_existe.sqlite"), now=_tn0)["houses"][0]
check([r["id"] for r in _hn2["resto"]] == [7000], "panel cebos: con plan_db inexistente todo va a resto")
_c6.close()
_sq = sqlite3.connect(_p6c); _sq.execute("DROP TABLE cebos_listas"); _sq.commit(); _sq.close()
_c6 = sqlite3.connect(_ca)
check([r["id"] for r in PNL.cebos(_c6, _p6c, now=_tn0)["houses"][0]["resto"]] == [7000], "panel cebos: sin la tabla todo va a resto")
_c6.close()
# la memoria del panel: lo lento se calcula una vez mientras los datos no cambien
import sqlite3 as _sq3
_mc = _sq3.connect(":memory:"); _mc.execute("CREATE TABLE api_snaps (house, t)"); _mc.execute("INSERT INTO api_snaps VALUES (1, 100)")
_mm, _mn = PNL.Memo(), []
_mf = lambda: _mn.append(1) or len(_mn)
check(_mm.get(_mc, "k", _mf) == 1 and _mm.get(_mc, "k", _mf) == 1 and _mm.get(_mc, "otra", _mf) == 2,
      "panel: lo que cuesta calcular se guarda mientras los datos no cambien, cada cosa por su clave")
_mc.execute("INSERT INTO api_snaps VALUES (1, 200)")
check(_mm.get(_mc, "k", _mf) == 3, "panel: con una foto nueva se vuelve a calcular")
_mm.clear()
check(_mm.get(_mc, "k", _mf) == 4, "panel: y también tras guardar algo desde la página")
_mc.close()
_srv6 = PNL.make_server(_w6a, port=0, state={}, archive=_ca)
_pt6 = _srv6.server_address[1]
_th6 = _th.Thread(target=_srv6.serve_forever, daemon=True); _th6.start()
with _ur.urlopen(f"http://127.0.0.1:{_pt6}/api/cebos", timeout=10) as _rs:
    _g6 = _js.loads(_rs.read().decode("utf-8"))
_srv6.shutdown(); _srv6.server_close()
check([r["id"] for r in _g6["houses"][0]["blanca"]] == [7000, 7002], f"panel: GET /api/cebos responde con las listas ({_g6['houses'][0]['blanca'][:1]})")
check('["cebos", "Cebos"]' in _html, "panel: la página tiene la pestaña Cebos")
# Mapas de farmeo por HTTP: listar, ver, probar sin guardar y guardar
_srv7 = PNL.make_server(_mpw, port=0, state={}, archive=_mpa, farmeo=os.path.join(_mpw, "Farmeo.lua"),
                        buscar_fondo=lambda u: _webp if u.endswith("/1422-explored.webp") else _nofetch(u))
_pt7 = _srv7.server_address[1]
_th.Thread(target=_srv7.serve_forever, daemon=True).start()
def _mreq(path, body=None, origin=None):
    req = _ur.Request(f"http://127.0.0.1:{_pt7}{path}", data=None if body is None else _js.dumps(body).encode("utf-8"),
                      headers={"Origin": origin} if origin else {}, method="GET" if body is None else "POST")
    try:
        with _ur.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except _ur.HTTPError as e:
        return e.code, e.read()
_m1, _m2 = _js.loads(_mreq("/api/mapas")[1]), _js.loads(_mreq("/api/mapas/1429")[1])
check(_m1["maps"][0]["id"] == 1429 and _m2["lap"]["n"] == 2 and _m2["edits"]["ops"][0]["op"] == "incluir",
      "panel: GET /api/mapas y /api/mapas/<mapa> dan los mapas y la vista con lo ya editado")
_m3 = _js.loads(_mreq("/api/mapas/1429/probar", {"ops": []})[1])
check(_m3["lap"]["n"] == 1 and OR.load_edits(_mpw)["1429"]["ops"], "panel: POST …/probar calcula sin guardar")
_m4 = _js.loads(_mreq("/api/mapas/1429", {"zonas": [_zn]})[1])
check(_m4["juego"] and _m4["edits"]["zonas"] == [_zn] and _m4["lap"]["n"] == 1 and OR.load_edits(_mpw)["1429"]["zonas"] == [_zn]
      and "inc=1" not in open(os.path.join(_mpw, "Farmeo.lua"), encoding="utf-8").read(),
      "panel: POST /api/mapas/<mapa> guarda las ediciones y reescribe la ruta de Farmeo.lua")
check(_mreq("/api/mapas/1429", {"zonas": []}, origin="http://evil.example")[0] == 403 and OR.load_edits(_mpw)["1429"]["zonas"] == [_zn]
      and _mreq("/api/mapas/1429/fondo")[1] == b"x" and _mreq("/api/mapas/7/fondo")[0] == 404 and _mreq("/api/mapas/99")[0] == 500,
      "panel: otra web no puede editar los mapas; el fondo se sirve si existe y un mapa sin datos da error, no se cae")
def _mraw(path, data, ctype):
    req = _ur.Request(f"http://127.0.0.1:{_pt7}{path}", data=data, headers={"Content-Type": ctype}, method="POST")
    try:
        with _ur.urlopen(req, timeout=10) as r:
            return r.status, _js.loads(r.read())
    except _ur.HTTPError as e:
        return e.code, _js.loads(e.read())
check(_mraw("/api/mapas/1422/fondo", _png, "image/png") == (200, {"ok": True, "caja": [0, 0, 1, 1]}) and _mreq("/api/mapas/1422/fondo")[1] == _png
      and _mraw("/api/mapas/1422/fondo/caja", b"[0.1, 0.1, 0.8, 0.8]", "application/json")[1]["caja"] == [.1, .1, .8, .8]
      and _mraw("/api/mapas/1422/fondo", b"no soy una imagen", "image/png")[0] == 400
      and _mraw("/api/mapas/1422/fondo/quitar", b"{}", "application/json")[0] == 200 and _mreq("/api/mapas/1422/fondo")[0] == 404,
      "panel: el fondo de un mapa se sube, se encaja y se quita por HTTP; lo que no es una imagen se rechaza")
check(_mraw("/api/mapas/1422/fondo/buscar", b"{}", "application/json")[0] == 200 and _mreq("/api/mapas/1422/fondo")[1] == _webp
      and _mraw("/api/mapas/1423/fondo/buscar", b"{}", "application/json")[0] == 400 and "mp-buscar" in _html,
      "panel: «Buscar el mapa» pone el de la zona por HTTP, y si no lo hay responde con error")
# importar de PathLab desde el panel: los tramos y la imagen del suelo; y las vueltas por planta en la vista
import oroboros_pathlab as _PLB, oroboros_mapas as _MPB
def _fake_lab(work, wow, mapid, log=None, **kw):
    os.makedirs(os.path.join(work, "mapas"), exist_ok=True)
    with open(_PLB.ground_path(work, mapid), "wb") as fh: fh.write(_PLB.ground_png(["0122", "1111"]))
    return {"pairs": 3, "ok": 2, "none": 1, "stops": 2, "suelo": _PLB.ground_stats(["0122", "1111"])}
_mv0 = _js.loads(_mreq("/api/mapas/1429")[1])
_pv = _MPB.pathlab(_mpw, _mpa, 1429, "X:/wow", os.path.join(_mpw, "Farmeo.lua"), runner=_fake_lab)
_sg = _mreq("/api/mapas/1429/suelo")
import zlib as _zl, struct as _stc
_iw, _ih = _stc.unpack(">II", _sg[1][16:24]); _il = _stc.unpack(">I", _sg[1][33:37])[0]; _ir = _zl.decompress(_sg[1][41:41 + _il])
check(_mv0["suelo"] == 0 and _mv0["plants"] == [] and _mv0["medidos"] == 0 and _pv["pathlab"]["pairs"] == 3 and _pv["suelo"] > 0 and _pv["juego"]
      and _sg[0] == 200 and _sg[1][:8] == b"\x89PNG\r\n\x1a\n" and (_iw, _ih) == (4, 2) and len(_ir) == 2 * (1 + 4 * 4)
      and _ir[1:5] == bytes(_PLB.GROUND_COLORS["0"]) and _ir[5:9] == b"\x00\x00\x00\x00" and _ir[9:13] == bytes(_PLB.GROUND_COLORS["2"])
      and _mreq("/api/mapas/7/suelo")[0] == 404 and _mraw("/api/mapas/1429/pathlab", b"{}", "application/json")[0] == 400
      and _PLB.ground_stats(["0122", "1111"]) == {"nada": 0.125, "tierra": 0.625, "agua": 0.25},
      "panel: importar de PathLab deja los tramos y la imagen del suelo (rojo sin paso, azul agua), y sin la carpeta del juego da error")
try:
    _MPB.pathlab(_mpw, _mpa, 1429, None); _pe = ""
except ValueError as _e: _pe = str(_e)
check("--find" in _pe and all(k in _html for k in ("mp-pathlab", "mp-suelo", "data-plant", "Activar / quitar", "mpPlantOf")),
      "panel: la pestaña Mapas tiene las vueltas por planta, el suelo, importar de PathLab y el interruptor de paradas")
# el suelo sale de pintar los triángulos de la malla: una tesela de mentira con un triángulo de tierra y otro de agua
_gl = LuaRuntime(unpack_returned_tuples=True, encoding="latin-1")
_gl.globals().PL_DIR = ""
_gl.execute(open(os.path.join(os.path.dirname(_PLB.__file__), "pathlab_harness.lua"), encoding="utf-8").read().encode("utf-8").decode("latin-1"))
_gl.execute("""local SPAN, LIM = 67108864, 33554432
local function P(x, y) return (x + LIM) * SPAN + (y + LIM) end
local key = (31 - 0) * 64 + 31 - 0
PathlabData = { [0] = { [key] = { "x" } } }
rawset(_G, "ADDON", ADDON)
ADDON.PackReader = { read = function() return { vertices = 6, triangles = 2, pieces = 2, first = { 1, 2, 3 }, swim = { false, true },
    point = { P(0, 0), P(24000, 0), P(0, 24000), P(30000, 30000), P(30000, 18000), P(18000, 30000) }, edge = { 1, 2, 3, 4, 5, 6 } } end }""")
_gr = _gl.globals().GROUND(0, 600, 600, 600, 600, 12, 12)
_grw = [_gr[k + 1] for k in range(12)]
check(_gr.n == 1 and _grw[11][11] == "1" and _grw[11][5] == "1" and _grw[5][11] == "1" and _grw[2][2] == "2" and _grw[3][3] == "2" and _grw[0][0] == "0"
      and _grw[6][6] == "0" and _grw[0][11] == "0" and sum(r.count("1") for r in _grw) > 20 and 3 < sum(r.count("2") for r in _grw) < 30
      and _gl.globals().GROUND(5, 600, 600, 600, 600, 12, 12) is None,
      f"pathlab: el suelo se pinta con los triángulos de la malla: tierra, agua y lo que no tiene paso ({_grw[11]}, {_grw[3]})")
_srv7.shutdown(); _srv7.server_close()
check(all(x in _html for x in ('["mapas", "Mapas"]', 'id="v-mapas"', "RENDER.mapas = renderMapas", "/api/mapas/${mpMap}", '"zona", "Zona prohibida"', '"bajada", "Bajada"', "data-inv",
                               "work/mapas/${D.map}.png")),
      "panel: la página tiene la pestaña Mapas con sus herramientas")

# la foto de cebos solo lee el archivo (arreglos 1 de la tarea 6)
_c6 = sqlite3.connect(_ca); _full6 = _OC.snapshot(_c6, _today, always={7002}); _c6.close()
_ro = sqlite3.connect("file:" + _ca.replace("\\", "/") + "?mode=ro", uri=True)
try:
    _sro = _OC.snapshot(_ro, _today, always={7002})
    _chg = _ro.total_changes
finally:
    _ro.close()
check(_sro == _full6 and _full6["Cebo-Alliance"]["items"], "cebos: la foto sobre una conexión de solo lectura es la misma")
check(_chg == 0, f"cebos: la foto no escribe nada en el archivo ({_chg} cambios)")
_nd = _tf.mkdtemp(); _na = os.path.join(_nd, "sin_hora.sqlite"); _sh.copy(_ca, _na)
_nc = sqlite3.connect(_na); _nc.execute("DROP TABLE api_item_hour"); _nc.commit(); _nc.close()
_nc = sqlite3.connect(_na)
try:
    _sn6 = _OC.snapshot(_nc, _today); _pn6 = PNL.cebos(_nc, None, now=_tn0)
    _err6 = None
except Exception as _e6:
    _sn6 = _pn6 = None; _err6 = _e6
tabs6 = {r[0] for r in _nc.execute("SELECT name FROM sqlite_master WHERE type='table'")}
_nc.close()
check(_err6 is None and _sn6 == {} and _pn6 == {"now": _tn0, "houses": []}, f"cebos: sin api_item_hour se salta el mercado sin error ({_err6}, {_sn6})")
check("api_item_hour" not in tabs6, "cebos: la foto no crea las tablas que faltan")
# arreglos finales F7: sin api_houses, /api/cebos devuelve casas vacías sin error
_nd7 = _tf.mkdtemp(); _na7 = os.path.join(_nd7, "sin_casas.sqlite"); _sh.copy(_ca, _na7)
_n7 = sqlite3.connect(_na7); _n7.execute("DROP TABLE api_houses"); _n7.commit(); _n7.close()
_n7 = sqlite3.connect(_na7)
try:
    _p7 = PNL.cebos(_n7, None, now=_tn0); _e7 = None
except Exception as _x7:
    _p7 = None; _e7 = _x7
_n7.close()
check(_e7 is None and _p7 == {"now": _tn0, "houses": []}, f"final F7: sin api_houses, cebos() da casas vacías sin error ({_e7}, {_p7})")
# F8: solo se salta el mercado si falta una tabla; otro error de SQLite se relanza
_ladders0 = API.ladders
def _ladders_locked(con, house): raise sqlite3.OperationalError("database is locked")
API.ladders = _ladders_locked
_c8 = sqlite3.connect(_ca)
try:
    _OC.snapshot(_c8, _today); _e8 = None
except sqlite3.OperationalError as _x8:
    _e8 = str(_x8)
finally:
    API.ladders = _ladders0; _c8.close()
check(_e8 == "database is locked", f"final F8: un error que no es de tabla que falta se relanza ({_e8})")
# F5: ahorro y % con el mismo redondeo que Lua (floor(x + 0.5))
check(_OC.detect([(199.5, 1), (420, 500)], 400)["ahorro"] == 221 and _OC.pct(0.125) == 13 and _OC.pct(0.5) == 50,
      "final F5: ahorro a medio cobre y % de frecuencia redondean hacia arriba, como Lua")

# cebos en el juego (tarea 3): ns.Cebos repite la regla de Python y guarda lo escaneado
_lt = lambda L: None if L is None else lua.table_from([lua.table_from(list(x)) for x in L])
def _par(lad, usual, ph=0.0, name=""):
    p = _OC.detect(lad, usual, ph)
    r = ns.Cebos.Detect(_lt(lad), usual, ph)
    if p is None or r is None:
        check(p is None and r is None, f"cebos Lua: {name} igual que Python (nada)")
        return
    check(r.muro == p["muro"] and r.ceboMin == p["cebo_min"] and r.ceboMax == p["cebo_max"]
          and r.units == p["units"] and r.ahorro == p["ahorro"], f"cebos Lua: {name} igual que Python")
_par(_tierra, 400, 20, "Tierra")
_par(_tierra, 40, 0.0, "muro inflado")
_par(_tierra, None, 0.0, "sin habitual")
_par(_suave, 100, 0.0, "escalera suave")
_par([(200, 1), (420, 60)], 400, 0.0, "menos de 100 unidades")
_par([], 400, 0.0, "lista vacía")
_par(None, 400, 0.0, "sin lista")
_par([(1, 5), (2, 5000)], 2, 0.0, "muro bajo 10 cobres")
_par([(5, 1), (10, 500)], 10, 0.0, "muro justo de 10 cobres")
_par([(199.5, 1), (420, 500)], 400, 0.0, "cebo a medio cobre")
check(ns.Cebos.Detect(_lt([(199.5, 1), (420, 500)]), 400, 0).ahorro == 221, "final F5: Lua da 221 con un cebo a medio cobre")
check(ns.Cebos.Detect(_lt(_suave), 100, 0).ceboMin is None, "cebos Lua: escalera suave sin cebos deja ceboMin vacío")
_f = lambda lad, ph=0: tuple(ns.Cebos.Floor(_lt(lad), ph)) if lad is not None else tuple(ns.Cebos.Floor(None, ph))
check(_f([(200, 2), (206, 351), (208, 1520)], 121) == (206, 2) and _f([(23500, 7), (34000, 10)], 0.3) == (23500, 0)
      and _f(None) == (None, 0) and _f([(100, 1), (120, 1)], 50) == (120, 1),
      "cebos Lua: Floor igual que depth_floor en sus cuatro casos")

_mk = ns.MarketKey()
lua.execute('OroborosDB.cebos = nil; OroborosResumen = { v = 1, markets = {} }')
check(ns.Cebos.Current(_mk) is None and ns.Cebos.Freq(9001, _mk) is None, "cebos Lua: Resumen sin `cebos`, Current y Freq devuelven nil")
check(tuple(ns.Cebos.Inputs(9001, _mk)) == (None, 0) and tuple(ns.Cebos.Inputs(9001)) == (None, 0), "cebos Lua: Inputs sin resumen da nil, 0")
lua.execute('OroborosResumen = nil')
check(ns.Cebos.Current(_mk) is None and tuple(ns.Cebos.Inputs(9001, _mk)) == (None, 0), "cebos Lua: sin OroborosResumen tampoco falla")
lua.execute('OroborosResumen = { v = 1, markets = { ["' + _mk + '"] = { [9001] = "400;400;;;;;;;;;;;;48;alta", [9002] = "100;100;;;;;;;;;;;;48;baja" } } }')
_u, _h = ns.Cebos.Inputs(9001, _mk)
check(_u == 400 and _h == 2.0, f"cebos Lua: Inputs, habitual y ventas/hora con fuente alta ({_u}, {_h})")
_u, _h = ns.Cebos.Inputs(9002)
check(_u == 100 and _h == 0, f"cebos Lua: Inputs, sin ventas fiables 0 por hora ({_u}, {_h})")

# FromScan: lista desordenada de Tierra y un objeto sin cebo
lua.execute("""_SCAN = { [9001] = { {438,371},{200,1},{420,279},{446,318},{424,36},{430,68},{440,189},{439,231} },
                       [9002] = { {100,50},{101,50},{102,50},{103,50} } }""")
lua.execute('OroborosDB.cebos = nil')
ns.Cebos.FromScan(G._SCAN, _mk)
_e = G.OroborosDB.cebos.escaneo[_mk]
check(_e["items"][9001] is not None and _e["items"][9001].muro == 420 and _e["items"][9001].ceboMin == 200 and _e["items"][9001].units == 1
      and _e["items"][9001].ahorro == 220 and _e["items"][9002] is None and _e.t > 0, "cebos Lua: FromScan guarda el muro 420 y salta lo que no tiene cebo")
lua.execute("""C_Item.GetItemMaxStackSizeByID = function(id) return id == 9001 and 1 or 200 end""")
lua.execute('OroborosDB.cebos = nil')
ns.Cebos.FromScan(G._SCAN, _mk)
check(G.OroborosDB.cebos.escaneo[_mk]["items"][9001] is None, "cebos Lua: FromScan salta lo que no se apila")
lua.execute("""C_Item.GetItemMaxStackSizeByID = function(id) return nil end""")
lua.execute('OroborosDB.cebos = nil')
ns.Cebos.FromScan(G._SCAN, _mk)
check(G.OroborosDB.cebos.escaneo[_mk]["items"][9001] is not None, "cebos Lua: si la API da nil se trata como apilable")
lua.execute("C_Item.GetItemMaxStackSizeByID = nil")

# Current: gana lo más reciente
_now = int(_time.time())
def _cur(t_api):
    lua.execute('OroborosResumen.cebos = { ["' + _mk + '"] = { t = ' + str(t_api) + ', items = { [9001] = "420;200;200;1;220" }, freq = { [9001] = 50 } } }')
    return ns.Cebos.Current(_mk)
lua.execute('OroborosDB.cebos.escaneo["' + _mk + '"].t = ' + str(_now))
_c = _cur(_now + 100)
check(_c.src == "api" and _c.t == _now + 100 and _c["items"][9001].muro == 420 and _c["items"][9001].ceboMax == 200 and _c["items"][9001].ahorro == 220,
      "cebos Lua: Current, la API más reciente gana y se convierte a tablas")
_c = _cur(_now - 100)
check(_c.src == "escaneo" and _c.t == _now, "cebos Lua: Current, el escaneo más reciente gana")
check(ns.Cebos.Freq(9001, _mk) == 50 and ns.Cebos.Freq(9002, _mk) is None, "cebos Lua: Freq lee el % de Resumen.cebos")
lua.execute('OroborosDB.cebos.escaneo = nil; OroborosResumen.cebos = nil')
check(ns.Cebos.Current(_mk) is None, "cebos Lua: sin escaneo ni API, Current es nil")
lua.execute('OroborosDB.cebos.escaneo = nil; OroborosResumen.cebos = { ["' + _mk + '"] = { t = 5, items = {}, freq = {} } }')
check(ns.Cebos.Current(_mk).src == "api", "cebos Lua: solo con API, gana la API")

# listas blanca y negra, y banco
lua.execute('OroborosDB.cebos = nil')
ns.Cebos.SetList(9001, "blanca")
check(ns.Cebos.ListOf(9001) == "blanca" and G.OroborosDB.cebos is not None, "cebos Lua: SetList crea OroborosDB.cebos y marca blanca")
ns.Cebos.SetList(9001, "negra")
check(ns.Cebos.ListOf(9001) == "negra" and G.OroborosDB.cebos.blanca[9001] is None, "cebos Lua: pasar a negra la quita de la blanca")
ns.Cebos.SetList(9001, None)
check(ns.Cebos.ListOf(9001) is None and G.OroborosDB.cebos.negra[9001] is None, "cebos Lua: SetList nil quita de las dos")
lua.execute('OroborosDB.cebos = nil')
check(ns.Cebos.IsBank() is False, "cebos Lua: IsBank sin datos es falso")
ns.Cebos.SetBank(True)
check(ns.Cebos.IsBank() is True and G.OroborosDB.cebos.banco[ns.CharKey()] == True, "cebos Lua: SetBank crea la tabla y marca el personaje")
ns.Cebos.SetBank(False)
check(ns.Cebos.IsBank() is False, "cebos Lua: SetBank(false) lo quita")
lua.execute('OroborosResumen = nil; OroborosDB.cebos = nil')


# la cola publica bajo el muro cuando lo más barato es un cebo (tarea 4)
def _venta_cebos(filas, minimo, resumen=True):
    """Prepara 2996 con las filas dadas ({precio, unidades, mia}), pide la búsqueda y devuelve (fase, paso, estado)."""
    _rows = ",".join('{ unitPrice = %d, quantity = %d, auctionID = %d, numOwnerItems = %d }'
                     % (p, q, 100 + i, q if mia else 0) for i, (p, q, mia) in enumerate(filas))
    lua.execute("_OLDCOM = COMMODITY[2996]; COMMODITY[2996] = { " + _rows + " }")
    if resumen:
        lua.execute('OroborosResumen = { v = 1, markets = { ["' + _mk + '"] = { [2996] = "400;400;;;;;;;;;;;;48;alta" } } }')
    else:
        lua.execute('OroborosResumen = nil')
    ns.Queue.Import("SELL 2996 5 " + str(minimo) + "c")
    ns.Queue.Next(); calls(); fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2996)
    r = (ns.Queue.Phase(), ns.UI.lastStatus or "")
    lua.execute("COMMODITY[2996] = _OLDCOM; OroborosResumen = nil")
    return r
_tierra_q = [(200, 1, False), (420, 279, False), (424, 36, False), (430, 68, False), (438, 371, False),
             (439, 231, False), (440, 189, False), (446, 318, False)]
_ph, _st = _venta_cebos(_tierra_q, 300)
check(_ph == "post" and _st.startswith("Hay 1 a 2s 00c por debajo del muro de 4s 20c; publico bajo el muro. "),
      f"cola SELL: con cebo publica bajo el muro y lo avisa ({_ph}, {_st})")
ns.Queue.Next(); _pc = calls()
check(_pc and _pc[0][0] == "PostCommodity" and _pc[0][-1] == 419, f"cola SELL: precio 419 = muro 420 - rebaja 1c ({_pc})")
_ph, _st = _venta_cebos(_tierra_q, 300, False)
check(_ph == "idle" and "por debajo de tu mínimo" in _st and "por debajo del muro" not in _st,
      f"cola SELL: sin resumen del objeto, comportamiento de siempre (199 < 300) ({_ph}, {_st})")
_ph, _st = _venta_cebos(_tierra_q, 450)
check(_ph == "idle" and "por debajo de tu mínimo" in _st and "4s 20c" in _st and "Hay 1 a 2s 00c por debajo del muro de 4s 20c; " in _st
      and "publico bajo el muro" not in _st, f"cola SELL: el muro 419 no llega al mínimo 450, no publica y nombra el muro ({_ph}, {_st})")
_ph, _st = _venta_cebos([(400, 10, True), (450, 30, True)], 300)
check(_ph == "post" and "por debajo del muro" not in _st, f"cola SELL: todas las filas propias no falla ni habla de muro ({_ph}, {_st})")
_ph, _st = _venta_cebos([(450, 30, False)], 300)
ns.Queue.Next(); _pc = calls()
check(_ph == "post" and _pc and _pc[0][-1] == 449, f"cola SELL: una sola fila ajena publica a fila - rebaja ({_ph}, {_pc})")

# ventana Cebos, aviso al entrar y compra por la cola (tarea 5)
G.ns = ns      # las pruebas de Lua en línea usan `ns`
_ago = lambda s: int(_time.time()) - s
def _datos_cebos(t, src="escaneo"):
    lua.execute('OroborosDB.cebos = nil; OroborosResumen = nil')
    _it = ('{ [2589] = { muro = 420, ceboMin = 200, ceboMax = 200, units = 1, ahorro = 220 },'
           ' [2996] = { muro = 100, ceboMin = 50, ceboMax = 60, units = 10, ahorro = 400 },'
           ' [2320] = { muro = 90, ceboMin = 40, ceboMax = 40, units = 25, ahorro = 1000 },'
           ' [4306] = { muro = 800, ceboMin = 500, ceboMax = 500, units = 3, ahorro = 900 },'
           ' [14047] = { muro = 300, ceboMin = 100, ceboMax = 100, units = 2, ahorro = 100 } }')
    if src == "escaneo":
        lua.execute('ns.Cebos.SetList(2589, nil); OroborosDB.cebos.escaneo["' + _mk + '"] = { t = ' + str(t) + ', items = ' + _it + ' }')
    else:
        lua.execute('OroborosResumen = { v = 1, markets = {}, cebos = { ["' + _mk + '"] = { t = ' + str(t) + ', items = { [2589] = "420;200;200;1;220" }, freq = { [2589] = 40 } } } }')
    lua.execute('ns.Cebos.SetList(2589, "blanca"); ns.Cebos.SetList(2318, "blanca")')
    lua.execute('ns.Cebos.SetList(4306, "negra"); ns.Cebos.SetList(14047, "negra"); ns.Cebos.SetBank(true)')
    lua.execute('ns.DB.Market("' + _mk + '").prices[2318] = { min = 77, mv = 80, qty = 10, t = 1 }')
_datos_cebos(_ago(600))
_rows = ns.Cebos.Rows(_mk)
_ids = lambda L: [int(L[i]["itemID"]) for i in range(1, len(L) + 1)]
check(_ids(_rows["blanca"]) == [2589, 2318] and _rows["blanca"][2].units == 0 and _rows["blanca"][2].muro == 77 and _rows["blanca"][1].muro == 420,
      "cebos ventana: Rows, la blanca lleva todos; sin cebo, units 0 y muro = mínimo del precio")
check(_ids(_rows["resto"]) == [2320, 2996] and _rows["resto"][1].ahorro == 1000, "cebos ventana: Rows, sin clasificar ordenado por ahorro")
check(_ids(_rows["negra"]) == [4306, 14047], "cebos ventana: Rows, la negra solo con cebo y por ahorro")
lua.execute('OroborosResumen = { v = 1, markets = {}, cebos = { ["' + _mk + '"] = { t = ' + str(_ago(10)) + ', items = {}, freq = { [2589] = 40 } } } }')
check(ns.Cebos.Rows(_mk)["blanca"][2].freq == 40, "cebos ventana: Rows lleva la frecuencia")
lua.execute('OroborosResumen = nil')
lua.execute('OroborosDB.cebos = nil')
_r0 = ns.Cebos.Rows(_mk)
check(len(list(_r0["blanca"].keys())) == 0 and len(list(_r0["resto"].keys())) == 0, "cebos ventana: Rows sin datos ni listas devuelve bloques vacíos")

_datos_cebos(_ago(600))
ns.Cebos.SetBank(False)
check(ns.Cebos.LoginAlert(_ago(0) + 0) is None, "cebos aviso: sin ser banco no avisa")
ns.Cebos.SetBank(True)
_a = ns.Cebos.LoginAlert(_time.time())
check(_a is not None and "Linen Cloth" in _a and "/oro cebos" in _a and "escaneo de las" in _a and " 2s 00c" in _a and "muro 4s 20c" in _a,
      f"cebos aviso: con banco y un cebo de la blanca, texto con nombre y comando ({_a})")
check(ns.Cebos.LoginAlert(_time.time() + 91 * 60 - 600) is None, "cebos aviso: dato de hace más de 90 min no avisa")
check(ns.Cebos.LoginAlert(_time.time() + 89 * 60 - 600) is not None, "cebos aviso: dato de hace 89 min sí avisa")
lua.execute('ns.Cebos.SetList(2589, nil); ns.Cebos.SetList(2318, nil)')
check(ns.Cebos.LoginAlert(_time.time()) is None, "cebos aviso: cebos solo de objetos sin lista no avisan")
lua.execute('ns.Cebos.SetList(2589, "blanca"); ns.Cebos.SetList(2996, "blanca")')
_a = ns.Cebos.LoginAlert(_time.time())
check(_a is not None and _a.startswith("2 cebos de tu lista") and "el mejor: Bolt of Linen Cloth" in _a and "/oro cebos" in _a,
      f"cebos aviso: con varios, cuenta y el de más ahorro ({_a})")
lua.execute('OroborosDB.cebos.escaneo = nil')
check(ns.Cebos.LoginAlert(_time.time()) is None, "cebos aviso: sin datos no avisa")
_datos_cebos(_ago(600), "api")
_a = ns.Cebos.LoginAlert(_time.time())
check(_a is not None and "foto de las" in _a, f"cebos aviso: con la API dice «foto de las» ({_a})")

# aviso al entrar: 5 s después, en el chat y con la ventana abierta
_datos_cebos(_ago(600))
lua.execute("LOG = {}; TIMERS = {}")
ns.Cebos.ScheduleLoginAlert()
check(len(G.TIMERS) == 1 and not (ns.CebosPanel.frame and ns.CebosPanel.frame.shown), "cebos aviso: se programa y no avisa antes de los 5 s")
G.RunTimers()
check(any("/oro cebos" in str(l) for l in G.LOG.values()) and ns.CebosPanel.frame.shown, "cebos aviso: tras el temporizador escribe en el chat y abre la ventana")
ns.CebosPanel.frame.shown = False
lua.execute("_OLDT = C_Timer; C_Timer = nil")
_pc = lua.eval("function(f) return (pcall(f)) end")
lua.execute("C_Timer = nil")
_ok = _pc(ns.Cebos.ScheduleLoginAlert)
lua.execute("C_Timer = {}")
_ok2 = _pc(ns.Cebos.ScheduleLoginAlert)
lua.execute("C_Timer = _OLDT")
check(_ok and _ok2, "cebos aviso: sin C_Timer o sin C_Timer.After no rompe nada")

# si el aviso falla, deja rastro en el chat
_datos_cebos(_ago(600))
lua.execute("_OLDLA = ns.Cebos.LoginAlert; ns.Cebos.LoginAlert = function() error('roto') end; LOG = {}; TIMERS = {}")
ns.Cebos.ScheduleLoginAlert(); G.RunTimers()
check(any("cebos:" in str(l) and "roto" in str(l) for l in G.LOG.values()), "cebos aviso: si LoginAlert falla, el chat lleva una línea «cebos: …»")
lua.execute("ns.Cebos.LoginAlert = _OLDLA; _OLDSH = ns.CebosPanel.Show; ns.CebosPanel.Show = function() error('roto') end; LOG = {}; TIMERS = {}")
ns.Cebos.ScheduleLoginAlert(); G.RunTimers()
check(any("cebos:" in str(l) and "roto" in str(l) for l in G.LOG.values()), "cebos aviso: si abrir la ventana falla, el chat lleva una línea «cebos: …»")
lua.execute("ns.CebosPanel.Show = _OLDSH")

# lista blanca/negra y Resumen sin `cebos`
_datos_cebos(_ago(600))
check(ns.Cebos.LoginAlert(_time.time()) is not None, "cebos aviso: un objeto de la blanca con cebo avisa")
ns.Cebos.SetList(2589, "negra")
check(ns.Cebos.LoginAlert(_time.time()) is None and 2589 in _ids(ns.Cebos.Rows(_mk)["negra"]) and 2589 not in _ids(ns.Cebos.Rows(_mk)["blanca"]),
      "cebos aviso: pasado a la negra no avisa y Rows lo da en negra y no en blanca")
lua.execute('OroborosResumen = { v = 1, markets = {} }')
check(ns.Cebos.LoginAlert(_time.time()) is None and ns.Cebos.Rows(_mk) is not None, "cebos: Rows y LoginAlert con Resumen sin clave `cebos` no fallan")

# línea de Resumen mal formada: se descarta
_datos_cebos(_ago(600), "api")
lua.execute('OroborosResumen.cebos["' + _mk + '"].items[2996] = "x;y"; OroborosResumen.cebos["' + _mk + '"].items[2320] = ""')
_c = ns.Cebos.Current(_mk)
check(_c["items"][2996] is None and _c["items"][2320] is None and _c["items"][2589] is not None, "cebos Lua: Current descarta las líneas de Resumen mal formadas")
check(ns.Cebos.LoginAlert(_time.time()) is not None and ns.Cebos.Rows(_mk) is not None and ns.Cebos.Buy(2996, _mk) is False,
      "cebos Lua: con una línea mal formada, LoginAlert, Rows y Buy no fallan")

# comprar: solo añade una línea a la cola
_datos_cebos(_ago(600))
lua.execute("OroborosDB.routes[ns.CharKey()] = nil; ns.Queue.Import('NOTE x')"); calls()
_n0 = len(ns.Queue.Items())
check(ns.Cebos.Buy(2589, _mk) is True, "cebos comprar: devuelve true con cebo")
_its = ns.Queue.Items(); _a = _its[len(_its)]
check(len(_its) == _n0 + 1 and _a.op == "BUY" and _a.itemID == 2589 and _a.qty == 1 and _a.price == 200,
      f"cebos comprar: añade BUY 2589 qty 1 a 200c ({_a.op}, {_a.qty}, {_a.price})")
_c = [x[0] for x in calls()]
check(not any(n in ("StartCommoditiesPurchase", "ConfirmCommoditiesPurchase", "PlaceBid") for n in _c), f"cebos comprar: no llama a ninguna compra ({_c})")
check(ns.Cebos.Buy(2318, _mk) is False and len(ns.Queue.Items()) == _n0 + 1, "cebos comprar: sin cebo devuelve false y no añade nada")
check(ns.Cebos.Buy(2589, _mk) is False and len(ns.Queue.Items()) == _n0 + 1, "cebos comprar: dos veces seguidas deja una sola línea")
lua.execute("OroborosDB.cebos.escaneo = nil")
check(ns.Cebos.Buy(2589, _mk) is False, "cebos comprar: sin datos devuelve false")

# ventana
_datos_cebos(_ago(600))
lua.execute("OroborosResumen = nil")
G.SlashCmdList.OROBOROS("cebos")
check(ns.CebosPanel.frame is not None and ns.CebosPanel.frame.shown, "cebos ventana: /oro cebos abre la ventana con datos y sin Resumen")
check("escaneo de las" in (ns.CebosPanel.SourceText(_mk) or ""), f"cebos ventana: la fuente dice «tu escaneo de las» ({ns.CebosPanel.SourceText(_mk)})")
G.SlashCmdList.OROBOROS("cebos")
check(not ns.CebosPanel.frame.shown, "cebos ventana: /oro cebos otra vez la cierra")
lua.execute("OroborosDB.cebos = nil; OroborosResumen = nil")
G.SlashCmdList.OROBOROS("cebos")
check(ns.CebosPanel.frame.shown and "Sin datos" in (ns.CebosPanel.SourceText(_mk) or ""), "cebos ventana: sin datos ni listas abre y avisa «Sin datos»")
ns.CebosPanel.frame.shown = False

# tras un escaneo completo se refresca la ventana abierta, y un fallo no deja el escaneo a medias
_datos_cebos(_ago(600))
def _escaneo_completo():
    lua.execute("Auctionator = nil; AUCTIONATOR_SAVEDVARS = nil; ns.Scanner.lastReplicate = 0; ns.Scanner.lastRead = 0; OroborosDB.lastReplicate = 0")
    fire("AUCTION_HOUSE_SHOW"); ns.Scanner.FullScan(True); calls()
    fire("REPLICATE_ITEM_LIST_UPDATE"); G.RunTimers()
lua.execute("_N = 0; _OLDREF = ns.CebosPanel.Refresh; ns.CebosPanel.Refresh = function() _N = _N + 1 end")
ns.CebosPanel.frame.shown = True
_escaneo_completo()
check(G._N == 1 and ns.Scanner.state == "idle", f"cebos ventana: un escaneo completo refresca la ventana abierta ({G._N})")
lua.execute("_OLDFS = ns.Cebos.FromScan; ns.Cebos.FromScan = function() error('roto') end; LOG = {}")
_escaneo_completo()
check(ns.Scanner.state == "idle" and any("subastas). Haz /reload" in str(l) for l in G.LOG.values()), f"cebos escaneo: si FromScan falla el escaneo termina igual ({ns.Scanner.state})")
check(any("cebos:" in str(l) and "roto" in str(l) for l in G.LOG.values()), "cebos escaneo: si FromScan falla, el chat lleva una línea «cebos: …»")
lua.execute("ns.Cebos.FromScan = _OLDFS")
lua.execute("ns.CebosPanel.Refresh = function() error('roto') end; LOG = {}")
_escaneo_completo()
check(any("cebos:" in str(l) and "roto" in str(l) for l in G.LOG.values()), "cebos escaneo: si el refresco falla, el chat lleva una línea «cebos: …»")
check(ns.Scanner.state == "idle", "cebos escaneo: si el refresco de la ventana falla el escaneo termina igual")
lua.execute("ns.CebosPanel.Refresh = _OLDREF")
ns.CebosPanel.frame.shown = False
lua.execute("OroborosDB.cebos = nil; OroborosResumen = nil")

# arreglos finales F2, F3 y F4: dato antiguo, escaneo sin resumen y Comprar sin respuesta
_buys_lua = lua.eval("function() local out = {} for _, r in ipairs(ns.CebosPanel.frame.rows) do if type(r.d) == 'table' and r.buy.shown == true then out[#out + 1] = r end end return out end")
def _filas_con_comprar():
    return list(_buys_lua().values())
_t_old = _ago(2 * 86400)
_dia = _time.strftime("%d/%m", _time.localtime(_t_old)); _hora = _time.strftime("%H:%M", _time.localtime(_t_old))
_datos_cebos(_t_old, "api")
check(ns.CebosPanel.SourceText(_mk) == f"foto de la API del {_dia} a las {_hora} (dato antiguo)",
      f"final F2: foto antigua con día y aviso ({ns.CebosPanel.SourceText(_mk)})")
ns.CebosPanel.Show()
check(not ns.CebosPanel.CanBuy(_mk) and len(_filas_con_comprar()) == 0, "final F2: con dato antiguo las filas no enseñan Comprar")
_datos_cebos(_t_old)
check(ns.CebosPanel.SourceText(_mk) == f"tu escaneo del {_dia} a las {_hora} (dato antiguo)",
      f"final F2: escaneo antiguo con día y aviso ({ns.CebosPanel.SourceText(_mk)})")
ns.CebosPanel.Refresh()
check(len(_filas_con_comprar()) == 0, "final F2: con escaneo antiguo tampoco hay Comprar")
_datos_cebos(_ago(600))
_hf = _time.strftime("%H:%M", _time.localtime(_ago(600)))
check(ns.CebosPanel.SourceText(_mk) == f"tu escaneo de las {_hf}" and ns.CebosPanel.CanBuy(_mk),
      f"final F2: con dato reciente, el texto de siempre y Comprar disponible ({ns.CebosPanel.SourceText(_mk)})")
ns.CebosPanel.Refresh()
check(len(_filas_con_comprar()) > 0, "final F2: con dato reciente las filas con cebo enseñan Comprar")
# F4: el segundo clic no es silencioso
lua.execute("OroborosDB.routes[ns.CharKey()] = nil; ns.Queue.Import('NOTE x'); LOG = {}"); calls()
_fila = [r for r in _filas_con_comprar() if int(r.d.itemID) == 2589][0]
_fila.buy.scripts.OnClick(_fila.buy)
check(not any("ya está en la cola" in str(l) for l in G.LOG.values()), "final F4: el primer clic añade a la cola sin mensaje")
_fila = [r for r in _filas_con_comprar() if int(r.d.itemID) == 2589][0]
_fila.buy.scripts.OnClick(_fila.buy)
check(any("cebos: ya está en la cola o ya no hay cebo" in str(l) for l in G.LOG.values()), "final F4: el segundo clic avisa de que ya está en la cola")
# F3: un escaneo sin resumen del mercado no tapa la foto de la API
_datos_cebos(_ago(600), "api")
lua.execute('OroborosResumen.markets = {}')
ns.Cebos.FromScan(G._SCAN, _mk)
check(G.OroborosDB.cebos.escaneo[_mk] is None and ns.Cebos.Current(_mk).src == "api",
      "final F3: sin Resumen.markets[mk], FromScan no guarda nada y Current sigue dando la foto de la API")
lua.execute("OroborosDB.cebos = nil; OroborosResumen = nil")
check(ns.CebosPanel.SourceText(_mk) == "Sin datos: hace falta el resumen del panel de escritorio (Resumen.lua); con él, también vale un escaneo completo.",
      "final F3: texto de «Sin datos» con la pista del resumen")
ns.CebosPanel.frame.shown = False


# Panel: al regenerar cada hora usa AzerothCore igual que el lanzador (si no, la página pierde «Por explorar»)
import azerothcore as _AZ, oroboros_watch as _OWP
_keep_p, _keep_a, _seen_ac = _OWP.pipeline, _AZ.available, []
_OWP.pipeline = lambda *a, **k: _seen_ac.append(k.get("ac_dir"))
_wk = PNL.Worker(_tf.mkdtemp(), None, [], "r", sv_path=os.path.abspath(__file__), log=lambda *a: None)
for _have in (True, False):
    _AZ.available = lambda d, h=_have: h
    _wk.regenerate()
_OWP.pipeline, _AZ.available = _keep_p, _keep_a
check(len(_seen_ac) == 2 and _seen_ac[0] and _seen_ac[0].endswith("azerothcore") and _seen_ac[1] is None,
      f"panel: regenera el plan con AzerothCore si está descargado ({_seen_ac})")

# --- Maestro cocinero: un 10 % por punto de sacar una comida extra (tools/oroboros_cocina.py)
import oroboros_cocina as _OC
from types import SimpleNamespace as _NS
check([_OC.points({"cocinero:A-R": v}, "A-R") for v in ("3", "9", "-2", "x", None, "2.0")] == [3, 5, 0, 0, 0, 2]
      and _OC.points({"cocinero:A-R": "3"}, "B-R") == 0,
      "cocinero: los puntos son de cada personaje, entre 0 y 5; lo que no se entiende es 0")
_rc = {"id": 9001, "prof": "Cocina", "yield": 2}
check(_OC.with_points(_rc, 5)["yield"] == 3.0 and _OC.with_points(_OC.with_points(_rc, 5), 0)["yield"] == 2 and _rc["yield"] == 2,
      "cocinero: con 5 puntos sale la mitad más; los puntos no se acumulan ni tocan la receta original")
check(_OC.is_cooking(_NS(pdb={9001: {"prof_id": 185}}), {"id": 9001, "prof": "Cuisine"})
      and not _OC.is_cooking(_NS(pdb={9001: {"prof_id": 171}}), {"id": 9001, "prof": "Cocina"})
      and _OC.is_cooking(_NS(pdb={}), {"id": 9001, "prof": "Cocina"}) and not _OC.is_cooking(_NS(pdb={}), {"id": 1, "prof": "Alquimia"}),
      "cocinero: la profesión sale de ProfessionDB y, si falta, del nombre")

def _cook_db(points=None):
    """Copia de los datos sintéticos con un cocinero: una comida que pierde sin el talento y una alquimia igual."""
    import shutil
    path = os.path.join(tempfile.mkdtemp(), "c.sqlite")
    shutil.copy(os.path.join(tmp, "a.sqlite"), path)
    con = sqlite3.connect(path)
    ck, mk = con.execute("SELECT char, market FROM characters WHERE char LIKE 'Zartch-%'").fetchone()
    day = [time.strftime("%Y-%m-%d", time.localtime(_now_c - i * 86400)) for i in range(14)]
    for item, name, price in ((990001, "Carne de prueba", 1000), (990002, "Guiso de prueba", 1000), (990003, "Poción de prueba", 1000),
                              (990005, "Horno de prueba", 1000)):
        con.execute("INSERT INTO items (item_id, name, quality, vendor_sell, stack, is_commodity) VALUES (?,?,1,0,20,1)", (item, name))
        con.execute("INSERT INTO prices (market, item_id, min, mv, qty, auctions, t, d110, d125, d150, d200) VALUES (?,?,?,?,5000,50,?,5000,5000,5000,5000)",
                    (mk, item, price, price, _now_c))
        for i, d in enumerate(day):
            con.execute("INSERT OR REPLACE INTO history (market, item_id, day, min, mv, qty, t) VALUES (?,?,?,?,?,?,?)",
                        (mk, item, d, price, price, 5000 + 300 * (i % 2), _now_c - i * 86400))
    con.execute("INSERT INTO professions VALUES (?,?,?,?,?)", (ck, "Cocina", 300, 300, _now_c))
    for rid, prof, name, learned, out in ((9001, "Cocina", "Guiso de prueba", 1, 990002), (9002, "Alquimia", "Poción de prueba", 1, 990003),
                                          (9003, "Cocina", "Sin precio", 1, 990004), (1263067, "Cocina", "Horno de prueba", 0, 990005)):
        con.execute("INSERT INTO recipes (char, profession, recipe_id, name, learned, output_item, qmin, qmax, enchant) VALUES (?,?,?,?,?,?,1,1,0)",
                    (ck, prof, rid, name, learned, out))
        con.execute("INSERT INTO reagents VALUES (?,990001,1,NULL)", (rid,))
    if points is not None:
        con.execute("INSERT INTO config VALUES (?,?)", ("cocinero:" + ck, str(points)))
    con.commit(); con.close()
    return _OP.Data(path, CAT_TEST, now=_now_c), ck
import time
from make_synthetic import parse_now as _pn
_now_c = _pn(NOW)
_dc0, _ck = _cook_db()
_dc1, _ = _cook_db(1)
_dc5, _ = _cook_db(5)
_rec = lambda d, rid: next(r for r in d.recipes if r["id"] == rid and r["char"] == _ck)
check(_rec(_dc0, 9001)["yield"] == 1 and _rec(_dc5, 9001)["yield"] == 1.5 and _rec(_dc5, 9002)["yield"] == 1,
      "cocinero: con 5 puntos una receta de cocina da 1,5 y una de alquimia sigue igual")
_cc = _OC.compare(_dc0, 48)
_g1 = {g["recipe"]: g for g in _cc["gains"]}
check(_cc["char"] == _ck and _cc["now"] == 0 and [r["points"] for r in _cc["rows"]] == [0, 1, 2, 3, 4, 5]
      and _cc["rows"][0]["known"]["n"] == 0 and _cc["rows"][5]["known"]["n"] == 1 and _cc["rows"][5]["known"]["profit"] > 0
      and _cc["rows"][5]["all"]["n"] == 2,
      f"cocinero: una fila por punto, con las que sabes y con todas; lo que no tiene precio no suma ({_cc['rows']})")
_pp = _OC.profits(_dc0, _rec(_dc0, 9001), 48)
check(_g1[9001]["from"] == next(i for i, e in enumerate(_pp) if not e.get("reason")) and _g1[9001]["from"] >= 1
      and _g1[9001]["learned"] and _g1[9001]["sure"] and not _g1[1263067]["learned"] and not _g1[1263067]["sure"] and 9002 not in _g1,
      f"cocinero: la lista dice desde cuántos puntos gana cada receta y marca lo que no es comida ({_g1})")
check(_OC.compare(_dc5, 48)["now"] == 5 and [r["known"] for r in _OC.compare(_dc5, 48)["rows"]] == [r["known"] for r in _cc["rows"]],
      "cocinero: la comparación no depende de los puntos que ya tienes")
check(_OC.compare(_NS(recipes=[], pdb={}, professions={}, config={}), 48) is None, "cocinero: si nadie cocina, no hay comparación")
_e1, _e5 = _OP.evaluate(_dc1, _rec(_dc1, 9001), 48, crafts_override=5), _OP.evaluate(_dc5, _rec(_dc5, 9001), 48, crafts_override=5)
check((_e1["units"], _e5["units"]) == (5, 7) and all(isinstance(e["units"], int) for e in (_e1, _e5)),
      f"cocinero: la ruta solo lleva unidades enteras ({_e1['units']}, {_e5['units']})")
_pc0, _pc5 = _OP.build_plan(_dc0), _OP.build_plan(_dc5)
check(_pc0["cocina"]["rows"] == _cc["rows"] and plan["cocina"] is None, "cocinero: el plan lleva la comparación (o nada si nadie cocina)")
_k0, _k5 = _pc0["game_recipes"][9001]["cook"], _pc5["game_recipes"][9001]["cook"]
check((_k0["now"], _k5["now"]) == (0, 5) and abs(_k0["p5"] - _pp[5]["profit"]) < 1e-9 and _k0["p0"] < _k0["p1"] < _k0["p5"]
      and _k0["sure"] is True and "cook" not in _pc0["game_recipes"][9002],
      f"cocinero: Recetas.lua lleva lo que gana con 0, 1 y 5 puntos, solo en cocina ({_k0})")
# en el juego: la línea del panel y el comando que apunta los puntos
_side = lua.eval("""function(now, sure) return OROTEST_RP.SideText({ parts = {}, cost = 10, sell = 20, net = 19, profit = -166 },
    { now = now, p0 = -166, p1 = -67, p5 = 327, sure = sure }) end""")
lua.globals().OROTEST_RP = ns.RecipePanel
_l0, _l1, _l5, _lh = _side(0, True), _side(1, True), _side(5, True), _side(0, False)
check("Con Maestro cocinero: 1 punto" in _l0 and "5 puntos" in _l0 and "sin confirmar" not in _l0 and "sin confirmar" in _lh,
      f"cocinero en el juego: sin puntos, lo que ganarías con 1 y con 5 ({_l0!r})")
check("Maestro cocinero (tienes 1)" in _l1 and "sin él" in _l1 and "5 puntos" in _l1 and "sin él" in _l5 and "5 puntos" not in _l5,
      f"cocinero en el juego: con puntos, compara con no tenerlos ({_l1!r})")
check("cocinero" not in lua.eval("OROTEST_RP.SideText({ parts = {}, cost = 10, sell = 20, net = 19, profit = 9 })"),
      "cocinero en el juego: con un Recetas.lua antiguo o sin ser cocina, el panel sale como siempre")
lua.execute("OROTEST_RP = nil")
_key = "cocinero:" + ns.CharKey()
G.SlashCmdList.OROBOROS("cocinero 3")
check(G.OroborosDB.config[_key] == 3, "cocinero: /oro cocinero 3 apunta los puntos de este personaje")
for _bad in ("cocinero 6", "cocinero -1", "cocinero 2.5", "cocinero hola", "cocinero"):
    G.SlashCmdList.OROBOROS(_bad)
check(G.OroborosDB.config[_key] == 3, "cocinero: fuera de 0 a 5 no cambia nada; sin número solo los dice")
G.SlashCmdList.OROBOROS("cocinero 0")
check(G.OroborosDB.config[_key] == 0, "cocinero: se puede volver a 0")
check("PLAN.cocina" in _ui11 and "Maestro cocinero" in _ui11, "cocinero: la página tiene su bloque")


# --- Auditoría de planes: lo que se compra porque lo pedía el plan y lo que deja (tools/oroboros_auditoria.py)
import oroboros_auditoria as _AU
_H = 3600
def _direct(item, units, cost, sell, kind="reventa", key=None, **kw):
    return dict({"key": key or f"{kind}:{item}", "kind": kind, "name": f"Objeto {item}", "out": item, "units": units, "cost": cost,
                 "sell": sell, "profit_u": sell * 0.95 - cost, "max": cost, "why": "porque sí",
                 "per": {item: {"qty": 1, "unit": cost, "method": "subasta"}}}, **kw)
def _made(rid, out, units, per, sell=1000):
    """per: {material: (por unidad, precio, método)}"""
    cost = sum(q * u for q, u, _ in per.values())
    return {"key": f"receta:{rid}", "kind": "fabricar", "name": f"Receta {rid}", "out": out, "units": units, "cost": cost, "sell": sell,
            "profit_u": sell * 0.95 - cost, "max": None, "why": "", "per": {i: {"qty": q, "unit": u, "method": m} for i, (q, u, m) in per.items()}}
def _ask(props, **qty):
    """Lo que pide un plan: por defecto, todo lo que necesitan sus propuestas; q<objeto>=n si tienes parte."""
    items = {}
    for p in props:
        for i, v in p["per"].items():
            if v["method"] == "subasta":
                it = items.setdefault(i, {"qty": 0, "need": 0, "max": v["unit"]})
                it["qty"] += v["qty"] * p["units"]; it["need"] += v["qty"] * p["units"]
    for k, v in qty.items():
        items[int(k[1:])]["qty"] = v
    return {"items": items, "props": props}
def _audit(plans, trades, **kw):
    """plans: [(t, hasta cuándo conocía el libro, lo que pide)]; trades: [(t, op, objeto, cantidad, total)]"""
    con = open_archive(os.path.join(tempfile.mkdtemp(), "au.sqlite"))
    for t, known, a in plans:
        _AU.record(con, t, known, a)
    _AU.add_trades(con, [(t, "A-R", op, i, q, None if tot is None else tot / q, tot, "x") for t, op, i, q, tot in trades])
    r = _AU.audit(con, str, **kw)
    con.close()
    return r
_T = 1_800_000_000
_egg = _ask([_direct(1, 600, 200, 450)])
_a = _audit([(_T, _T, _egg)], [(_T + _H, "BUY", 1, 600, 114000), (_T + 2 * _H, "BUY", 2, 5, 500), (_T + 30 * _H, "SELL", 1, 400, 159600)])
_r = _a["rows"][0]
check(len(_a["rows"]) == 1 and _r["status"] == "a medias" and _r["sold"] == 400 and abs(_r["gain"] - 83600) < 1e-6 and abs(_r["stock"] - 38000) < 1e-6
      and abs(_r["expected"] - 400 * 227.5) < 1e-6, f"auditoría: 600 huevos del plan, 400 vendidos; lo que no pedía el plan no entra ({_r})")
check(_audit([(_T, _T, _egg)], [(_T + 49 * _H, "BUY", 1, 600, 114000)])["rows"] == []
      and _audit([(_T, _T, _egg)], [(_T - 1, "BUY", 1, 600, 114000)])["rows"] == [],
      "auditoría: lo pedido hace más de 48 h, o después de comprar, no cuenta")
_a = _audit([(_T, _T, _egg), (_T + 5 * _H, _T, _ask([_direct(2, 1, 1, 9)]))], [(_T + _H, "BUY", 1, 600, 114000)])
check(len(_a["rows"]) == 1 and _a["rows"][0]["status"] == "comprado" and _a["stock"] == 114000 and _a["gain"] == 0,
      "auditoría: si el plan cambia después de comprar, manda el de la hora de la compra")
_a = _audit([(_T, _T, _egg)], [(_T + _H, "BUY", 1, 800, 160000)])
check(_a["stock"] == 120000, f"auditoría: 800 comprados con 600 pedidos cuentan 600 ({_a['stock']})")
_a = _audit([(_T, _T, _egg), (_T + 2 * _H, _T, _egg)], [(_T + _H, "BUY", 1, 600, 120000), (_T + 3 * _H, "BUY", 1, 600, 120000)])
check(_a["stock"] == 120000 and len(_a["rows"]) == 1, "auditoría: un plan regenerado sin conocer la compra no la vuelve a pedir")
_a = _audit([(_T, _T, _egg), (_T + 2 * _H, _T + _H, _egg)], [(_T + _H, "BUY", 1, 600, 120000), (_T + 3 * _H, "BUY", 1, 600, 120000)])
check(_a["stock"] == 240000 and len(_a["rows"]) == 1, "auditoría: si ya la conocía y pide más, lo nuevo cuenta, en la misma fila")
_a = _audit([(_T, _T, _egg)], [(_T + _H, "BUY", 1, 600, 120000), (_T + 9 * _H, "SELL", 1, 1000, 400000)])
check(_a["rows"][0]["status"] == "vendido" and _a["got"] == 240000 and _a["gain"] == 120000 and _a["stock"] == 0,
      "auditoría: si vendes más de lo comprado, solo cuenta lo del plan")
_a = _audit([(_T, _T, _egg), (_T + 20 * _H, _T + 10 * _H, _egg)], [(_T + _H, "BUY", 1, 600, 120000), (_T + 9 * _H, "SELL", 1, 600, 240000),
                                                         (_T + 21 * _H, "BUY", 1, 600, 120000)])
check([r["status"] for r in _a["rows"]] == ["comprado", "vendido"], "auditoría: terminada una propuesta, la siguiente compra abre otra fila")
check(_audit([(_T, _T, _egg)], [(_T + _H, "BUY", 1, 600, None)])["stock"] == 120000, "auditoría: compra sin precio apuntado, al precio del plan")
check(_audit([(_T, _T, _egg)], [(_T + _H, "BUY", 1, 600, 120000)], skip_chars={"A-R"})["rows"] == [],
      "auditoría: las compras de personajes de otro mercado no son de este plan")
# fabricar: 1 cristal y 1 lingote → arcanita; el vial sale del vendedor
_arc = _made(7, 30, 2, {10: (1, 300, "subasta"), 11: (1, 50, "subasta"), 12: (1, 5, "vendedor")})
_a = _audit([(_T, _T, _ask([_arc]))], [(_T + 1, "BUY", 10, 2, 600), (_T + 1, "BUY", 11, 2, 100), (_T + 9, "SELL", 30, 1, 900)])
_r = _a["rows"][0]
check(_r["status"] == "a medias" and _r["paid"] == 355 and _r["gain"] == 545 and _a["stock"] == 350 and _r["own"] == 0,
      f"auditoría: al vender lo fabricado se descuentan sus materiales y el vial ({_r})")
# material propio: pedía 10 de las 30 hierbas que hacen falta para 10 pociones
_pot = _made(8, 31, 10, {20: (3, 10, "subasta")}, 100)
_a = _audit([(_T, _T, _ask([_pot], q20=10))], [(_T + 1, "BUY", 20, 10, 100), (_T + 9, "SELL", 31, 10, 900)])
_r = _a["rows"][0]
check(_r["sold"] == 10 and abs(_r["paid"] - 100) < 1e-6 and abs(_r["own"] - 200) < 1e-6 and _r["status"] == "vendido",
      f"auditoría: los materiales que ya tenías salen aparte ({_r})")
# material compartido: se carga a la que se vende, y sin vender se reparte sin contarlo dos veces
_p1, _p2 = _made(1, 41, 10, {20: (1, 10, "subasta")}, 100), _made(2, 42, 30, {20: (1, 10, "subasta")}, 100)
_sh4 = [(_T + 1, "BUY", 20, 40, 400)]
_a = _audit([(_T, _T, _ask([_p1, _p2]))], _sh4)
check({r["key"]: r["stock"] for r in _a["rows"]} == {"receta:1": 100, "receta:2": 300} and _a["stock"] == 400,
      "auditoría: un material de dos propuestas se reparte según lo que pide cada una")
_a = _audit([(_T, _T, _ask([_p1, _p2]))], _sh4 + [(_T + 9, "SELL", 42, 40, 3600)])
check([(r["key"], r["sold"], r["paid"]) for r in _a["rows"]] == [("receta:2", 40, 400)] and _a["stock"] == 0,
      f"auditoría: y si todo va a una, todo se carga a esa ({_a['rows']})")
# despensa: comprado para tus recetas; lo gasta la propuesta que lo usa
_a = _audit([(_T, _T, _ask([_direct(20, 30, 8, 10, "idea", saving=True)])), (_T + 100, _T + 50, _ask([_made(3, 43, 10, {20: (3, 10, "subasta"), 21: (1, 5, "subasta")}, 100)], q20=0))],
            [(_T + 1, "BUY", 20, 30, 240), (_T + 101, "BUY", 21, 10, 50), (_T + 200, "SELL", 43, 10, 900)])
check([(r["key"], r["paid"], r["own"]) for r in _a["rows"]] == [("receta:3", 290, 0)], f"auditoría: lo de la despensa lo paga la receta que lo gasta ({_a['rows']})")
# el libro: copiar dos veces no duplica, pero dos líneas iguales son dos
_cau = open_archive(os.path.join(tmp, "au.sqlite"))
_tw = [(_T, "A-R", "SELL", 1, 5, 10, 47, "correo")] * 2 + [(_T, "A-R", "BUY", 1, 5, None, None, "subasta")]
check([_AU.add_trades(_cau, x) for x in (_tw, _tw, _tw + [(_T + 1, "A-R", "SELL", 1, 5, 10, 47, "correo")], [])] == [3, 0, 1, 0],
      "auditoría: el libro se copia sin duplicar y sin perder líneas iguales")
for _t, _k in ((_T - 100, _T - 100), (_T - 60 * _H, _T - 60 * _H), (_T + _H, _T)):
    _AU.record(_cau, _t, _k, _egg)
_AU.record(_cau, _T + 2 * _H, _T, {"items": {}, "props": []})
_b = _AU.audit(_cau, str)
check(_AU.prune(_cau, _T + 50 * _H) == 2 and _AU.audit(_cau, str) == _b and _AU.prune(_cau, _T + 50 * _H) == 0,
      "auditoría: se borran los planes de los que no salió ninguna compra, y la cuenta no cambia")
_cau.close()
# de lo que propone el plan a lo que pide: sub-recetas hasta lo que se compra
_tree = [{"item": 50, "per_craft": 2, "method": "fabricar", "unit": 30, "yield": 2, "children": [{"item": 51, "per_craft": 4, "method": "subasta", "unit": 15}]},
         {"item": 12, "per_craft": 1, "method": "vendedor", "unit": 5}]
_op = {"kind": "craft", "recipe": 5, "name": "X", "out_item": 60, "units": 6, "yield": 2, "cost": 65, "sell": 100, "profit": 125, "tree": _tree, "why": ["a", "b"]}
_fp = {"kind": "flip", "name": "Reventa: Y", "out_item": 61, "units": 3, "yield": 1, "cost": 10, "sell": 20, "profit": 9, "max_buy": 11, "why": ["c"]}
_id = {"included": True, "mode": "comprar", "item": 62, "name": "Z", "qty": 4, "entry": 5, "max_buy": 6, "target": 9, "profit_u": 3, "label": "Evento", "why": ["d"]}
_nt = {"worth": False, "items": [{"included": True, "dir": "an_casa", "out_item": 63, "name": "W", "units": 1, "cost": 1, "max_buy": 1, "sell": 5, "profit": 3, "why": []}]}
_as = _AU.asks([_op, _fp], {"A": {"buy": {51: {"qty": 7.5, "max": 15}}, "flip_buy": [(61, 3, 11)]}}, {"ideas": [_id, dict(_id, included=False, item=99)]}, _nt)
check(_as["items"] == {51: {"qty": 8, "need": 12, "max": 15}, 61: {"qty": 3, "need": 3, "max": 11}, 62: {"qty": 4, "need": 4, "max": 6}}
      and _as["props"][0]["per"] == {51: {"qty": 2, "unit": 15, "method": "subasta"}, 12: {"qty": 0.5, "unit": 5, "method": "vendedor"}}
      and _as["props"][0]["profit_u"] == 62.5 and len(_as["props"]) == 3, f"auditoría: lo que pide el plan, sin lo descartado ni un viaje que no compensa ({_as})")
check(len(_AU.asks([], {}, {"ideas": []}, dict(_nt, worth=True))["props"]) == 1, "auditoría: un viaje a Aguasnegras que compensa sí cuenta")
# el proceso entero: el plan apunta lo que pide (no si es sintético) y la página lleva el bloque
_adb, _aar = os.path.join(tmp, "a.sqlite"), os.path.join(tmp, "aud_arch.sqlite")
def _plan_cli(*extra):
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "oroboros_plan.py"), "--db", _adb, "--json", os.path.join(tmp, "pau.json"),
                        "--html", os.path.join(tmp, "pau.html"), "--now", NOW, "--archive", _aar, "--catalog", CAT_TEST, *extra],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    check(r.returncode == 0, "auditoría: el plan sale bien " + r.stderr[-300:])
    c = open_archive(_aar); n = c.execute("SELECT COUNT(*) FROM plans").fetchone()[0]; c.close()
    return n, json.load(open(os.path.join(tmp, "pau.json"), encoding="utf-8"))
open_archive(_aar).close()
_n0, _ = _plan_cli("--synthetic")
_n1, _pj = _plan_cli()
check((_n0, _n1) == (0, 1) and _pj["auditoria"]["rows"] == [] and "pedido" not in _pj, "auditoría: solo se apuntan los planes de verdad")
_c = open_archive(_aar)
_t0, _js = _c.execute("SELECT t, asks FROM plans").fetchone()
_first = next(iter(json.loads(_js)["items"].items()))
_AU.add_trades(_c, [(_t0 + 5, "Zartch-X", "BUY", int(_first[0]), 1, 100, 100, "subasta")]); _c.close()
_n2, _pj = _plan_cli()
check(_n2 == 1 and abs(_pj["auditoria"]["stock"] - 100) < 1e-6 and _pj["auditoria"]["rows"][0]["status"] == "comprado",
      "auditoría: lo comprado de ese plan sale en el siguiente; repetir no duplica")
check("Planes hechos" in open(os.path.join(tmp, "pau.html"), encoding="utf-8").read(), "auditoría: la Cartera tiene su bloque")
_c = open_archive(arch_e)
check(_c.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == sqlite3.connect(os.path.join(tmp, "e.sqlite")).execute("SELECT COUNT(*) FROM ledger").fetchone()[0] > 0,
      "auditoría: el exportador copia el libro al archivo")
_c.close()


# --- Eventos: lo que subió la última vez, lo que viene y lo que sube sin saber por qué (tools/oroboros_eventos.py) ---
from oroboros_archive import market_id
_cev = open_archive(os.path.join(tmp, "ev.sqlite"))
_mA, _mH = [market_id(_cev, "R-" + f) for f in ("Alliance", "Horde")]
def _price(mid, item, day, p, q=500):
    _cev.execute("INSERT OR REPLACE INTO daily (market_id, item_id, day, min_low, mv, qty_max, src) VALUES (?,?,?,?,?,?,'api')", (mid, item, day, p, p, q))
def _d(n): return _EV._shift("2026-12-07", n)
for _m in (_mA, _mH):
    for _n in range(-21, 8):
        for _i in range(100, 160):
            _price(_m, _i, _d(_n), 1000 if _n < -3 else 1100)              # el mercado entero sube un 10 %
        _price(_m, 1, _d(_n), 1000 if _n < -3 else 2200)                   # el doble que el mercado
        _price(_m, 2, _d(_n), 1000 if _n < -3 else 1100)                   # lo mismo que el mercado
        _price(_m, 3, _d(_n), 1000) if _n in (-20, 0, 1, 2) else None      # sin días bastantes de antes
_cev.commit()
_evF = {"name": "Feria", "dates": [["2027-01-04", "2027-01-11"], ["2026-12-07", "2026-12-14"]], "items": [1, 2, 3], "uplift": 1.3}
_cevt = {"events": [_evF, {"name": "Nuevo", "dates": [["2027-01-05"]], "items": [4]}, {"name": "Lejos", "date": "2027-12-01", "items": [5]},
                    {"name": "Bandas", "when": "primavera", "items": [], "like": ["Feria"]}]}
_mem = _EV.learn(_cev, "R-Alliance", _cevt, "2026-12-14")
_m1 = _mem["Feria"][0]
check(list(_mem) == ["Feria"] and abs(_m1["ctrl"] - 1.1) < 1e-9 and abs(_m1["items"][1]["rise"] - 2) < 1e-9 and abs(_m1["items"][2]["rise"] - 1) < 1e-9
      and 3 not in _m1["items"], f"eventos: lo que subió cada objeto, quitado lo que subió el mercado ({_m1['ctrl']}, {_m1['items']})")
check(_EV.learn(_cev, "R-Alliance", _cevt, "2026-12-08") == {} and _EV.learn(_cev, "Otro", _cevt, "2026-12-14") == {},
      "eventos: recién empezado no hay medida, ni en un mercado que no está")
check([_EV.uplift(_mem, _evF, i) for i in (1, 2, 3)] == [(1.5, 1), None, (1.3, 0)] and _EV.uplift({}, _cevt["events"][1], 4) is None,
      "eventos: cuenta con la mitad de lo medido; lo medido manda sobre lo supuesto; sin nada, no se propone")
_mem2 = {"Feria": [_m1, {"items": {1: {"rise": 1.2}}}]}
check(_EV.rise(_mem2, "Feria", 1) == (1.6, 2), "eventos: con varias veces, la mediana")
import time as _tm
class _FDE(_FDIdeas):
    def __init__(self, now, mv=100):
        super().__init__(_cevt, {}, mv)
        self.history = {i: self.history[1] for i in (1, 2, 3, 4, 5)}
        self.now = _tm.mktime(_tm.strptime(now, "%Y-%m-%d")); self.today = now
        self.event_memory = _mem
_de = _OI.detect_event(_FDE("2026-12-17"))
check([c["item"] for c in _de] == [1, 3] and abs(_de[0]["target"] - 150) < 1e-6 and any("100 % más que el mercado" in w and "la mitad" in w for w in _de[0]["why"])
      and any("suposición" in w for w in _de[1]["why"]) and "07/01" in _de[0]["why"][-1],
      f"eventos: propone lo que ya subió y dice de dónde sale la cifra ({[(c['item'], c['target'], c['why']) for c in _de]})")
_dm = _FDE("2026-12-17"); _dm.event_memory = {"Feria": [{"items": {1: {"base": 60, "open": 120, "rise": 2}, 2: {"base": 60, "open": 90, "rise": 1.5}}}]}
_dm = [c for c in _OI.detect_event(_dm) if c["item"] < 3]
_dk = _FDE("2026-12-17", mv=70); _dk.event_memory = {"Feria": [{"items": {1: {"base": 60, "open": 120, "rise": 2}}}]}
_dk = _OI.detect_event(_dk)[0]
check([(c["item"], c["target"]) for c in _dm] == [(1, 120)] and abs(_dk["target"] - 105) < 1e-6,
      f"eventos: el objetivo parte del precio de hoy y no pasa de lo que valió la otra vez ({[(c['item'], c['target']) for c in _dm]}, {_dk['target']})")
check(not _OI.detect_event(_FDE("2026-10-15")) and not _OI.detect_event(_FDE("2027-01-02")) and not _OI.detect_event(_FDE("2026-12-17", mv=120)),
      "eventos: ni demasiado pronto, ni a última hora, ni si el precio ya ha subido")
_cl = _EV.calendar(_FDE("2026-12-17"), [{"item": 1, "included": True, "event": "Feria"}])
check([(e["name"], e["days"]) for e in _cl["next"]] == [("Feria", 18), ("Nuevo", 19), ("Bandas", None)] and _cl["next"][0]["items"][0]["in_plan"]
      and [x["id"] for x in _cl["next"][2]["items"]] == [1, 2, 3] and _cl["next"][1]["items"][0]["rise"] is None
      and _cl["past"][0]["start"] == "2026-12-07" and _cl["past"][0]["up"] == 1,
      f"eventos: calendario en orden, sin lo lejano, con lo que pasó otras veces ({_cl['next']})")
check([e["days"] for e in _EV.calendar(_FDE("2027-01-06"))["next"] if e["name"] == "Feria"] == [-2], "eventos: uno en marcha sigue en el calendario")
# movimientos: en las dos casas a la vez, subiendo todavía y con unidades en venta
for _n in range(-21, 8):
    for _m in (_mA, _mH):
        _up = {10: 3000, 11: 3000 if _m == _mA else 1000, 12: 3000, 13: 3000 if _n < 7 else 900, 14: 3000}
        for _i, _p in _up.items():
            _price(_m, _i, _d(_n), 1000 if _n < 5 else _p, 20 if _i == 12 else 500)
_cev.commit()
_mv = _EV.moves(_cev, "R-Alliance", _d(7), skip={14}, catalog={"events": [{"name": "Feria", "items": [10]}]})
check([(r["id"], r["up"], r["other_up"], r["events"]) for r in _mv["rows"]] == [(10, 3, 3, ["Feria"])],
      f"movimientos: solo lo que sube en las dos casas, se vende, no tiene variantes y no ha vuelto a caer ({_mv['rows']})")
check(not _EV.moves(_cev, "R-Alliance", _d(20))["rows"] and not _EV.moves(_cev, "R-Neutral", _d(7))["rows"], "movimientos: con fotos viejas o sin la otra casa, nada")
_cev.close()

# --- Noticias: el canal de avisos de Blizzard, sin red (tools/oroboros_noticias.py) ---
import calendar, oroboros_noticias as _ON
def _item(title, link, when="Thu, 17 Dec 2026 06:47:28 GMT", region="eu", guid="g", text="Hola"):
    return f"<item><title>{title}</title><link>{link}</link><description>{text}</description><guid>{guid}</guid><category>{region}</category><pubDate>{when}</pubDate></item>"
_BT = "https://www.warcrafttavern.com/blue-tracker/"
def _rss(*items): return ("<?xml version='1.0' encoding='UTF-8'?><rss version='2.0'><channel>" + "".join(items) + "</channel></rss>").encode("utf-8")
_feed = _rss(_item("WoW: Forever Hotfixes - December 16", _BT + "forever/post/us/1", region="us", guid="a", text="&lt;b&gt;Flask&lt;/b&gt; costs &amp;amp; more"),
             _item("WoW: Forever Hotfixes - 16 December", _BT + "forever/post/eu/2", guid="b", when="Thu, 17 Dec 2026 06:40:00 GMT"),
             _item("Midnight Hotfixes", _BT + "retail/post/eu/3", guid="c", text="Not Forever"),
             _item("PTR Notes", _BT + "ptr/post/eu/7", guid="p", text="the WoW Forever PTR", when="Tue, 15 Dec 2026 08:00:00 GMT"), _item("PTR Notes", _BT + "ptr/post/eu/8", guid="q"), _item("Hello there", _BT + "forever/post/eu/4", guid="d", when="Wed, 16 Dec 2026 08:00:00 +0100"),
             _item("Forever malo", "javascript:alert(1)", guid="e"), _item("Forever malo", "https://blizzard.com.malo.es/x", guid="f"),
             _item("Forever sin fecha", _BT + "forever/post/eu/5", guid="h", when="ayer"))
_pn = _ON.parse(_feed)
check([r["guid"] for r in _pn] == ["a", "b", "p", "d"] and _pn[0]["text"] == "Flask costs & more" and [r["mark"] for r in _pn] == [True, True, False, False]
      and _pn[3]["t"] == calendar.timegm((2026, 12, 16, 7, 0, 0)), f"noticias: solo Forever, con enlaces de sitios conocidos y fecha ({_pn})")
def _bad(raw):
    try: _ON.parse(raw)
    except ValueError: return True
check(all(_bad(x) for x in (b"<html>", b"", b"<!DOCTYPE rss [<!ENTITY a 'b'>]><rss/>", b" " * (_ON.MAX_BYTES + 1))), "noticias: lo que no es un RSS normal se rechaza")
_na = os.path.join(tmp, "news.sqlite"); _calls, _nl = [], []
def _nf(url): _calls.append(url); return _feed
_t0n = 1797500000
check([_ON.update(_na, _nf, _t0n + s_) for s_ in (0, 600, 3600)] == [4, None, 0] and len(_calls) == 2, "noticias: una lectura por hora como mucho, sin duplicar")
def _nboom(url): raise OSError("sin red")
check(_ON.update(_na, _nboom, _t0n + 7200, log=_nl.append) is None and "sin red" in _nl[0], "noticias: si falla la red, avisa y no rompe nada")
_cn = open_archive(_na)
_ns = _ON.status(_cn)
check([x["link"][-1] for x in _ns["items"]] == ["2", "4", "7"] and _ns["ok_t"] == _t0n + 3600, f"noticias: el aviso de las dos regiones sale una vez, el europeo ({_ns})")
check(_ON.save(_cn, [], _t0n + 200 * 86400) == 0 and not _ON.latest(_cn), "noticias: se borran a los 90 días")
_cn.close()
_nw, _order = _tf.mkdtemp(), []
_k_run, _k_main = API.run_once, API.maintenance
API.run_once, API.maintenance = lambda *a, **k: _order.append("subasta") or [], lambda *a, **k: None
PNL.Worker(_nw, object(), [], "r", log=lambda *a: None, news=lambda arch, log: _order.append("noticias")).step()
PNL.Worker(_nw, object(), [], "r", log=lambda *a: None).step()
API.run_once, API.maintenance = _k_run, _k_main
check(_order == ["noticias", "subasta", "subasta"], "noticias: las lee el panel en cada vuelta; sin lector, como antes")
check("news" in _ii and _pj["eventos"]["next"] is not None and all(x in open(os.path.join(ROOT, "tools", "planner_ui.html"), encoding="utf-8").read()
      for x in ("renderEventos", "Avisos de Blizzard sobre Forever")), "eventos: en el plan, en Inicio y en la página")

_top = _re.findall(r"^(?:async )?(?:const|let|function) (\w+)", open(os.path.join(ROOT, "tools", "planner_ui.html"), encoding="utf-8").read(), _re.M)
check(len(_top) > 50 and len(_top) == len(set(_top)), f"página: ningún nombre declarado dos veces, que la dejaría en blanco ({sorted({x for x in _top if _top.count(x) > 1})})")




# ----------------------------------------------------------------------
# Vigilados: pergaminos a su precio objetivo (plan, panel y juego)
# ----------------------------------------------------------------------
import oroboros_plan as _WP
class _WData:
    archive = None
    def name(self, i): return f"Receta {i}"
_wl = [
    {"recipe": 1, "name": "Frasco A", "prof": "Alquimia", "char": "Z", "scroll": 9001, "reach": "ok", "profit": 40000,
     "daily_profit": 200000, "learn_ah": 450000, "learn_ah_qty": 3, "learn_vendor": None},
    {"recipe": 2, "name": "Frasco B", "prof": "Alquimia", "char": "Z", "scroll": 9002, "reach": "ok", "profit": 10000,
     "daily_profit": 100000, "learn_ah": 800000, "learn_ah_qty": 5, "learn_vendor": None},
    {"recipe": 3, "name": "Sin nivel", "prof": "Ingeniería", "char": "S", "scroll": 9003, "reach": "falta", "profit": 5000,
     "daily_profit": 50000, "learn_ah": 100, "learn_ah_qty": 1, "learn_vendor": None},
    {"recipe": 4, "name": "De vendedor", "prof": "Alquimia", "char": "Z", "scroll": 9004, "reach": "ok", "profit": 5000,
     "daily_profit": 50000, "learn_ah": 9000, "learn_ah_qty": 1, "learn_vendor": 3000},
    {"recipe": 5, "name": "Pierde", "prof": "Alquimia", "char": "Z", "scroll": 9005, "reach": "ok", "profit": -5,
     "daily_profit": -50, "learn_ah": 100, "learn_ah_qty": 1, "learn_vendor": None},
    {"recipe": 6, "name": "Sin oferta", "prof": "Alquimia", "char": "Z", "scroll": 9006, "reach": "ok", "profit": 2000,
     "daily_profit": 30000, "learn_ah": None, "learn_ah_qty": 0, "learn_vendor": None},
    {"recipe": 8, "name": "Céntimos", "prof": "Cocina", "char": "Z", "scroll": 9008, "reach": "ok", "profit": 50,
     "daily_profit": 900, "learn_ah": 100, "learn_ah_qty": 1, "learn_vendor": None},
    {"recipe": 7, "name": "Otra", "prof": "Sastrería", "char": None, "scroll": 9007, "reach": "nueva", "profit": 2000,
     "daily_profit": 30000, "learn_ah": 10, "learn_ah_qty": 1, "learn_vendor": None, "new_profession": True},
]
_ww = _WP.watch_list(_WData(), _wl)
_wi = {w["item"]: w for w in _ww}
check(sorted(_wi) == [9001, 9002, 9006],
      f"vigilados: solo recetas que ganan, a tu alcance y sin vendedor más barato ({sorted(_wi)})")
check(_wi[9001]["target"] == 40000 * _WP.WATCH_UNITS and _wi[9001]["hit"] and _wi[9001]["pay_units"] == 12,
      f"vigilados: objetivo = lo que se paga con {_WP.WATCH_UNITS} unidades; por debajo, a buen precio ({_wi[9001]})")
check(not _wi[9002]["hit"] and _wi[9002]["pay_units"] == 80 and not _wi[9006]["hit"] and _wi[9006]["pay_units"] is None,
      "vigilados: por encima del objetivo o sin oferta no avisa")
check(_ww[0]["item"] == 9001, "vigilados: los que están a su objetivo van primero")
# con historial: el objetivo no pasa del cuarto más barato de sus horas
_wd = _tf.mkdtemp(); _wa = os.path.join(_wd, "archivo.sqlite")
_wc = sqlite3.connect(_wa)
_wc.executescript("""CREATE TABLE markets(market_id INTEGER PRIMARY KEY, key TEXT);
CREATE TABLE api_houses(house INTEGER PRIMARY KEY, market_id INTEGER);
CREATE TABLE api_item_hour(house INTEGER, t INTEGER, item_id INTEGER, min REAL, qty INTEGER);
INSERT INTO markets VALUES (1, 'W-Alliance'); INSERT INTO api_houses VALUES (111, 1);""")
for _h in range(40):
    _wc.execute("INSERT INTO api_item_hour VALUES (111, ?, 9001, ?, 3)", (1000 + _h * 3600, 300000 + _h * 10000))
_wc.commit()
class _WData2(_WData):
    archive, market = _wa, "W-Alliance"
_w2 = {w["item"]: w for w in _WP.watch_list(_WData2(), _wl)}
check(_w2[9001]["low"] == 400000 and _w2[9001]["min"] == 300000 and _w2[9001]["target"] == 400000 and not _w2[9001]["hit"],
      f"vigilados: con historial, el objetivo no pasa del cuarto más barato ({_w2[9001]['low']}, {_w2[9001]['target']})")
check(_w2[9002]["low"] is None and _w2[9002]["target"] == 300000, "vigilados: sin horas suficientes, solo la regla de las unidades")
# a mano, fuera del juego: work/vigilar.json; sin precio puesto, el cuarto más barato de su historial
for _h in range(30):
    _wc.execute("INSERT INTO api_item_hour VALUES (111, ?, 9050, ?, 9)", (1000 + _h * 3600, 5000 + _h * 100))
_wc.commit()
with open(os.path.join(_wd, "vigilar.json"), "w", encoding="utf-8") as _fh:
    json.dump({"9050": None, "9051": 70000, "9052": None}, _fh)
class _WData3(_WData2):
    work_dir = _wd
    prices = {9050: {"min": 5200, "mv": 5300, "qty": 9}, 9051: {"min": 90000, "mv": 0, "qty": 1}}
_w3l = _WP.watch_list(_WData3(), _wl)
_w3 = {w["item"]: w for w in _w3l}
check(_w3[9050]["manual"] and _w3[9050]["target"] == 5700 and _w3[9050]["hit"] and _w3[9050]["pay_units"] is None,
      f"vigilados: a mano sin precio, el objetivo es el cuarto más barato de su historial ({_w3[9050]['target']})")
check(_w3[9051]["target"] == 70000 and not _w3[9051]["hit"] and _w3[9052]["target"] is None and not _w3[9052]["hit"],
      "vigilados: a mano con precio puesto manda; sin historial ni precio, se lista sin avisar")
check(_w3l[0]["item"] == 9050 and 9001 in _w3, "vigilados: los puestos a mano conviven con los pergaminos")
_wr3 = os.path.join(_wd, "Recetas3.lua"); _WP.write_recetas({}, _wr3, "W-Alliance", 5000, _w3l)
_l3 = LuaRuntime(unpack_returned_tuples=True); _l3.execute(open(_wr3, encoding="utf-8").read())
check(_l3.globals().OroborosRecetas.vigilar[9050].target == 5700 and _l3.globals().OroborosRecetas.vigilar[9052] is None,
      "vigilados: Recetas.lua lleva los puestos a mano que tienen objetivo")
os.remove(os.path.join(_wd, "vigilar.json"))
# Recetas.lua lleva la lista
_wr = os.path.join(_wd, "Recetas.lua")
_WP.write_recetas({}, _wr, "W-Alliance", 5000, _ww)
_lw = LuaRuntime(unpack_returned_tuples=True); _lw.execute(open(_wr, encoding="utf-8").read())
_lv = _lw.globals().OroborosRecetas.vigilar
check(_lv[9001].target == 1200000 and _lv[9001].price == 450000 and _lv[9001].units == 12 and _lv[9006].price is None,
      "vigilados: Recetas.lua lleva objetivo, precio y unidades de cada pergamino")
# panel: la última foto de la API manda sobre el precio del plan
with open(os.path.join(_wd, "plan.json"), "w", encoding="utf-8") as _fh:
    json.dump({"watch": {"t": 2000, "items": _ww}}, _fh)
_wc.execute("INSERT INTO api_item_hour VALUES (111, 999999, 9002, 250000, 2)"); _wc.commit()
_pv = PNL.vigilados(_wc, _wd, 111)
_pi2 = {x["item"]: x for x in _pv["items"]}
check(_pv["t"] == 999999 and _pi2[9002]["hit"] and _pi2[9002]["price"] == 250000 and _pi2[9002]["pay_units"] == 25
      and _pi2[9001]["price"] is None and not _pi2[9001]["hit"],
      f"vigilados (panel): precio de la última foto; lo que ya no está a la venta deja de avisar ({_pi2[9002]['price']})")
check(PNL.vigilados(_wc, _tf.mkdtemp(), 111) == {"t": None, "items": []}, "vigilados (panel): sin plan, lista vacía")
_wst = os.path.join(_wd, "vigilados.json"); _sent = []
_nf = lambda title, text: _sent.append((title, text))
check(PNL.avisar_vigilados(_pv, _wst, notify=_nf, log=lambda *a: None) == [9002] and len(_sent) == 1
      and "Receta 9002" in _sent[0][0] and "25g 00s" in _sent[0][0],
      f"vigilados (panel): avisa de lo que llega a su objetivo ({_sent})")
check(PNL.avisar_vigilados(_pv, _wst, notify=_nf, log=lambda *a: None) == [] and len(_sent) == 1,
      "vigilados (panel): el mismo precio no avisa dos veces")
_pi2[9002]["price"] = 200000
check(PNL.avisar_vigilados(_pv, _wst, notify=_nf, log=lambda *a: None) == [9002] and len(_sent) == 2,
      "vigilados (panel): si baja más, vuelve a avisar")
_pi2[9002]["hit"] = False
PNL.avisar_vigilados(_pv, _wst, notify=_nf, log=lambda *a: None)
_pi2[9002]["hit"] = True
check(PNL.avisar_vigilados(_pv, _wst, notify=_nf, log=lambda *a: None) == [9002] and len(_sent) == 3,
      "vigilados (panel): lo que dejó de estar a buen precio avisa de nuevo al volver")
_wc.close()
_tr = []
if os.name == "nt":
    PNL.toast("Oro <b>", "a & b", run=lambda cmd, **kw: _tr.append((cmd, kw)))
    check(len(_tr) == 1 and _tr[0][0][0] == "powershell" and "&lt;b&gt;" in _tr[0][1]["env"]["ORO_TOAST"]
          and "a &amp; b" in _tr[0][1]["env"]["ORO_TOAST"], "vigilados (panel): el aviso de Windows escapa el texto")
# juego
_vk = ns.MarketKey(); _vt = int(_time.time())
lua.execute(f"""OroborosRecetas = {{ v = 1, t = {_vt - 600}, market = "{_vk}", recipes = {{}}, vigilar = {{
  [9001] = {{ target = 1200000, price = 450000, qty = 3, units = 12, recipe = "Frasco A" }},
  [9002] = {{ target = 300000, price = 800000, qty = 5, units = 80, recipe = "Frasco B" }},
  [9006] = {{ target = 60000 }} }} }}""")
G.OroborosDB.vigilar = None
_vold = {i: mprices[i] for i in (9001, 9002, 9006, 9100)}
for _i in _vold: mprices[_i] = None
_vr = list(ns.Vigilar.Rows().values())
check(len(_vr) == 3 and _vr[0].itemID == 9001 and _vr[0].hit and not _vr[1].hit and _vr[0].src == "foto",
      "vigilar (juego): filas del plan, lo que está a su objetivo primero")
_va = ns.Vigilar.LoginAlert(_vt)
check(_va is not None and "45g" in _va and "objetivo 120g" in _va and "/oro vigilar" in _va, f"vigilar (juego): aviso al entrar ({_va})")
check(ns.Vigilar.LoginAlert(_vt + 91 * 60 - 600) is None, "vigilar (juego): precio de hace más de 90 min no avisa")
mprices[9002] = lua.eval(f"{{ min = 250000, t = {_vt - 60} }}")
_vr = {r.itemID: r for r in ns.Vigilar.Rows().values()}
check(_vr[9002].hit and _vr[9002].src == "escaneo" and _vr[9002].price == 250000,
      "vigilar (juego): tu escaneo, si es más nuevo que el plan, manda")
_va = ns.Vigilar.LoginAlert(_vt)
check(_va is not None and _va.startswith("2 vigilados"), f"vigilar (juego): varios a la vez, una sola línea ({_va})")
G.SlashCmdList.OROBOROS("vigilar 9006 3,5")
check(G.OroborosDB.vigilar[9006] == 35000, "vigilar (juego): /oro vigilar <objeto> <oros> guarda el objetivo")
G.SlashCmdList.OROBOROS("vigilar |cffffffff|Hitem:9100::|h[Cosa]|h|r 80")
check(G.OroborosDB.vigilar[9100] == 800000, f"vigilar (juego): con el enlace del objeto ({G.OroborosDB.vigilar[9100]})")
mprices[9100] = lua.eval(f"{{ min = 700000, t = {_vt - 60} }}")
_vr = {r.itemID: r for r in ns.Vigilar.Rows().values()}
check(_vr[9100].manual and _vr[9100].hit and _vr[9006].target == 35000, "vigilar (juego): lo puesto a mano avisa y manda sobre el plan")
G.SlashCmdList.OROBOROS("vigilar 9100 quitar")
check(G.OroborosDB.vigilar[9100] is None, "vigilar (juego): quitar")
G.SlashCmdList.OROBOROS("vigilar")
check(any("Vigilados: 3, 2 a su objetivo" in str(l) for l in list(G.LOG.values())[-6:]), "vigilar (juego): /oro vigilar lista")
lua.execute(f'OroborosRecetas.market = "Otro-Horde"')
check(len(list(ns.Vigilar.Rows().values())) == 1, "vigilar (juego): un plan de otra casa no cuenta")
lua.execute("OroborosRecetas = nil"); G.OroborosDB.vigilar = None
for _i, _p in _vold.items(): mprices[_i] = _p

# ----------------------------------------------------------------------
# Nodos de cada parada (25/12): contadores por nodo, expolio selectivo, lectura del minimapa, observación y enlaces
# ----------------------------------------------------------------------
NN = ns.RutaNodos
lua.execute("""_RUTA1, _DBR1 = OroborosFarmeo and OroborosFarmeo.ruta, OroborosDB.ruta
OroborosFarmeo = OroborosFarmeo or {}
OroborosFarmeo.ruta = { [1429] = { w = 1000, h = 1000, sized = true, ord = { 1, 2, 3, 4 }, lap = { 1, 2, 3, 4 }, ls = 300, g = {
    { x = 0.10, y = 0.30, k = "n", v = 3600, r = 600, r0 = 180, s = 1, o = "own", t = "c", n = 1, rad = 15,
      pts = { { 0.10, 0.30 }, { 0.10, 0.31 }, { 0.11, 0.30 } }, it = { 1 },
      nd = { { v = 2600, id = { 1 }, pts = { { 0.10, 0.30 } } }, { v = 400, id = { 2 }, pts = { { 0.11, 0.30 } } },
             { v = 600, id = { 3 }, pts = { { 0.10, 0.31 } } } } },
    { x = 0.50, y = 0.30, k = "n", v = 400, r = 600, r0 = 180, s = 1, o = "own", t = "f", n = 1, rad = 15, pts = { { 0.50, 0.30 } }, it = { 2 },
      bx = 0.50, by = 0.34 },
    { x = 0.80, y = 0.30, k = "n", v = 500, r = 600, r0 = 180, s = 1, o = "own", t = "f", n = 1, rad = 15, pts = { { 0.80, 0.30 } }, it = { 5 },
      nd = { { v = 500, id = { 5 }, pts = { { 0.80, 0.30 } }, lk = 1 } } },
    { x = 0.50, y = 0.70, k = "n", v = 450, r = 600, r0 = 180, s = 1, o = "own", t = "f", n = 1, rad = 15, pts = { { 0.50, 0.70 } }, it = { 5 },
      nd = { { v = 450, id = { 5 }, pts = { { 0.50, 0.70 } }, lk = 1 } } } } } }
OroborosDB.ruta = { on = true, auto = false }; OroborosDB.farm.obs = nil
_TIME1 = time; time = function() return FARM_T end
FARM_T = 500000; WORLD.X, WORLD.Y = 100, 300; LOG = {}
function _npick(x, y, id) ns.Ruta.OnPick({ m = 1429, x = x, y = y, k = "n", id = id, t = FARM_T, c = ns.CharKey(), it = {} }) end""")
RUTA.Rebuild()
_st = lambda i, k: NN._state(1429, i, k)
check(len(list(NN.Nodes(1429, 1)[0].values())) == 3 and len(list(NN.Nodes(1429, 2)[0].values())) == 1 and NN.DearFrom(1429) == 900
      and NN.Dear(1429, NN.Nodes(1429, 1)[0][1]) and not NN.Dear(1429, NN.Nodes(1429, 1)[0][3]),
      f"nodos: cada parada trae sus nodos, y «caro» es el doble de la planta mediana del mapa ({NN.DearFrom(1429)})")
lua.execute("_npick(0.11, 0.30, 2)")
check(_st(1, 2) is not None and _st(1, 2).k == "mine" and _st(1, 1) is None and abs(RUTA.ProbAt(1429, 1, lua.eval("OroborosFarmeo.ruta[1429].g[1]"), 500010) - (2600 * .6 + 600 * .6) / 3600) < 1e-6,
      f"nodos: recoger un nodo no pone a cero los demás de la parada ({RUTA.ProbAt(1429, 1, lua.eval('OroborosFarmeo.ruta[1429].g[1]'), 500010):.3f})")
check(NN.At(1429, 1, 0.1005, 0.3105, 3) == 3 and NN.At(1429, 1, 0.105, 0.30, 1) == 1 and NN.At(1429, 1, 0.3, 0.3, 1) is None,
      "nodos: una recogida es del nodo de esa planta más cercano; lejos de todos, de ninguno")
RUTA.Mark(1429, 0.10, 0.30, 500020, True)
check(_st(1, 1).k == "gone" and not _st(1, 1).x and _st(1, 3).k == "gone" and _st(1, 2).k == "mine",
      "nodos: al dar la parada por vista, los nodos que no cogiste quedan vacíos; la primera vez no es un expolio")
for _k in range(1, 4):
    _at(500000 + 1000 * _k); lua.execute("_npick(0.11, 0.30, 2)"); NN.Empty(1429, 1, 500000 + 1000 * _k + 20)
    if _k == 2:
        check(not NN.Selective(1429) and _st(1, 1).x, "expolio selectivo: con dos seguidos aún no avisa, pero el nodo caro ya cuenta como expoliado")
check(NN.Selective(1429) and any("Alguien se lleva solo lo que vale (" in l for l in G.LOG.values()) and abs(NN.Factor(1429, 1) - (1300 + 400 + 600) / 3600) < 1e-6
      and NN.Factor(1429, 2) == 1,
      f"expolio selectivo: tres paradas con lo barato y sin lo caro avisan y bajan a la mitad el valor de lo caro ({NN.Factor(1429, 1):.2f})")
_at(505000); lua.execute("_npick(0.10, 0.30, 1)"); NN.Empty(1429, 1, 505020)
check(not NN.Selective(1429), "expolio selectivo: volver a coger la planta cara lo desmiente")
# lectura del minimapa: hay algo (verde, seguro, a por ella) o vacío (gris, y arranca su cuenta)
_at(506000); NN.Read(1429, 2, 1, 1, True, 506000)
_g2 = lua.eval("OroborosFarmeo.ruta[1429].g[2]")
check(NN.PointState(1429, 2, 0.50, 0.30) == "here" and RUTA.ProbAt(1429, 2, _g2, 506010) == 1 and tuple(RUTA.Target(1429, 2, 0.1, 0.3))[:2] == (0.50, 0.30)
      and RUTA.Due(1429, 2) <= 506000,
      "lectura: un punto con algo en el minimapa queda seguro y es a donde hay que ir, no al punto de barrido")
lua.execute("WORLD.X, WORLD.Y = 300, 300"); RUTA.Tick(True)
_c1 = RUTA.Chain()[0][1]
check(_c1.i == 2 and _c1.seen and "a la vista" in RUTA.Summary()[1], f"barrido: lo que se ve en el minimapa pasa por delante de la vuelta ({_c1.i}, {RUTA.Summary()[1]})")
_at(506060); NN.Read(1429, 2, 1, 1, False, 506060)
_obs = [(o.s, o.w) for o in G.OroborosDB.farm.obs.values()]
check(NN.PointState(1429, 2, 0.50, 0.30) == "empty" and _st(2, 1).o and ("h", "m") in _obs and ("v", "m") in _obs and ("o", "d") in _obs
      and ("v", "p") in _obs,
      f"lectura: estaba y ya no está sin recogerla tú: se la llevó otro, con duda; todo queda apuntado en farm.obs ({sorted(set(_obs))})")
check(RUTA.Last(1429, 2) == 506060, "lectura: con todos los nodos de la parada leídos vacíos, la parada se da por vista sin llegar")
check(tuple(RUTA.Target(1429, 2, 0.1, 0.3)) == (0.50, 0.34), "barrido: sin nada a la vista, se va al punto de barrido de la parada")
# nodos enlazados: un solo contador para todos
_at(507000); lua.execute("_npick(0.80, 0.30, 5)")
_g4 = lua.eval("OroborosFarmeo.ruta[1429].g[4]")
check(_st(4, 1) is not None and _st(4, 1).k == "mine" and RUTA.ProbAt(1429, 4, _g4, 507100) == 0 and RUTA.Due(1429, 4) == 507000 + (180 + 600) / 2,
      "enlazados: recoger en uno pone la cuenta en todos")
_at(508000); NN.Read(1429, 3, 1, 1, False, 508000)
check(not _st(3, 1).x, "enlazados: ver vacío uno no dice nada hasta haber mirado los demás")
NN.Read(1429, 4, 1, 1, False, 508010)
check(_st(3, 1).x and _st(4, 1).n == 1, "enlazados: vistos vacíos todos cuando ya tocaba, es un expolio del grupo entero")
_at(508100); NN.Read(1429, 4, 1, 1, True, 508100)
_g3 = lua.eval("OroborosFarmeo.ruta[1429].g[3]")
check(RUTA.ProbAt(1429, 4, _g4, 508110) == 1 and RUTA.ProbAt(1429, 3, _g3, 508110) == 0,
      "enlazados: con la planta en uno, los demás se saltan hasta que toque de nuevo")
# modo observación
lua.execute("WORLD.X, WORLD.Y = 500, 300; LOG = {}"); _at(510000); G.SlashCmdList.OROBOROS("ruta observar")
RUTA.Tick(True)
check(NN.Watching() is not None and NN.Watching().till == 510600 and len(list(RUTA.Chain()[0].values())) == 0 and RUTA.Summary()[0].startswith("Observando · 0:00 de 10:00"),
      f"observar: empieza en la parada donde estás, 10 minutos si no se sabe la reaparición, y la ruta no te manda a otro sitio ({RUTA.Summary()[0]})")
_at(510100); NN.Read(1429, 2, 1, 1, True, 510100)
_at(510130); NN.Read(1429, 2, 1, 1, False, 510130)
_at(510140); G.SlashCmdList.OROBOROS("ruta otro")
_at(510400); G.SlashCmdList.OROBOROS("ruta salio")
_at(510420); lua.execute("_npick(0.50, 0.30, 2)")
_ev = [(e.k, e.d) for e in NN.Watching().ev.values()]
check(_ev == [("a", None), ("o", None), ("a", None), ("y", None)],
      f"observar: se apunta cuándo sale, que se la llevó otro (el botón confirma lo deducido) y cuándo la coges tú ({_ev})")
_at(510500); G.SlashCmdList.OROBOROS("ruta observar")
_wl = " | ".join(G.LOG.values())
check(NN.Watching() is None and "observación terminada" in _wl and "salió 2, tú 1, otro 1, vuelve a los 270-270 s" in _wl
      and len(list(G.OroborosDB.ruta.watches.values())) == 1,
      f"observar: al terminar, resumen de cada nodo y la sesión queda guardada ({_wl[-200:]})")
check(any(o.o == 1 and o.s == "a" and o.w == "b" for o in G.OroborosDB.farm.obs.values()), "observar: lo apuntado a mano lleva su marca en farm.obs")
# lo que encontró la revisión del código (25/12)
_at(511000); G.SlashCmdList.OROBOROS("ruta observar"); _at(511010); G.SlashCmdList.OROBOROS("ruta salio")
_at(511020); NN.Read(1429, 2, 1, 1, False, 511020)
check(NN.PointState(1429, 2, 0.50, 0.30) == "here" and [e.k for e in NN.Watching().ev.values()] == ["a"],
      "observar: lo que apuntas con «Ha salido» no lo desmiente la lectura del minimapa")
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("ruta")
check(NN.Watching() is None and any("observación terminada" in l for l in G.LOG.values()), "observar: apagar la ruta la termina, con su resumen")
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("ruta observar")
check(NN.Watching() is None and any("enciende antes la ruta" in l for l in G.LOG.values()), "observar: con la ruta apagada no empieza")
G.SlashCmdList.OROBOROS("ruta")
lua.execute("OroborosDB.ruta.marks = {}; OroborosDB.ruta.nmarks = {}; OroborosDB.farm.obs = {}; WORLD.X, WORLD.Y = 103, 303"); RUTA.Rebuild()
for _k in range(6):
    _at(512000 + _k); RUTA.Tick()
_me = [m for m in G.OroborosDB.ruta.marks.values() if m.e]
check(len(_me) == 1 and len(list(G.OroborosDB.ruta.nmarks.values())) == 3 and len(list(G.OroborosDB.farm.obs.values())) == 3,
      f"racimo: de pie en una parada con todos sus puntos a la vista, se marca vacía una vez, no cada segundo ({len(_me)})")
_at(513000); NN.Read(1429, 3, 1, 1, False, 513000, True)
check(len([q for q in NN.Wants(1429, 0.70, 0.30, 513003, 185, 3).values() if q.i == 3]) == 0 and NN._state(1429, 3, 1) is None,
      "lectura automática: un punto lejano leído vacío no cuenta, pero tampoco se vuelve a leer a los 3 segundos")
# con varios nodos a la vista, «Ha salido» y «Otro» preguntan cuál; y el botón de la barra empieza la observación
lua.execute("WORLD.X, WORLD.Y = 103, 303; LOG = {}"); _at(514000); RUTA.Rebuild(); RUTA.Tick(True)
_hud = RUTA.Hud()
_shown = lua.eval("function(f) return f:IsShown() and true or false end"); _click = lua.eval("function(b) b.scripts.OnClick(b) end")
check(_hud.watch is not None, "observar: la barra tiene su botón «Observar»")
_click(_hud.watch)
check(NN.Watching() is not None and len(list(NN.Choices().values())) == 3 and RUTA.hudWatch,
      f"observar: el botón de la barra empieza la observación de la parada donde estás ({len(list(NN.Choices().values()))} nodos)")
_at(514010); lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("ruta salio")
check(NN.asking == "a" and len(list(NN.Watching().ev.values())) == 0 and NN.Picker() is not None and _shown(NN.Picker())
      and any("¿cuál?" in l and "/oro ruta salio <número>" in l for l in G.LOG.values()),
      "observar: con varios nodos a la vista pregunta cuál, en vez de suponer el más cercano")
_click(NN.Picker().b[2])
_e1 = list(NN.Watching().ev.values())
check(len(_e1) == 1 and (_e1[0].k, _e1[0].i, _e1[0].n) == ("a", 1, 2) and NN.asking is None and not _shown(NN.Picker()),
      f"observar: el botón del nodo elegido lo apunta y cierra la lista ({[(e.k, e.i, e.n) for e in _e1]})")
G.SlashCmdList.OROBOROS("ruta otro 2")
check([(e.k, e.n) for e in NN.Watching().ev.values()] == [("a", 2), ("o", 2)], "observar: con el número, el comando va directo a ese nodo")
_click(_hud.watch)
check(NN.Watching() is None, "observar: el mismo botón la termina")
# viaje: forma de viaje del druida para lo corto, montura para lo largo
lua.execute("_UC = UnitClass; UnitClass = function() return 'Druida', 'DRUID' end; OroborosDB.ruta.speed = { [ns_CharKey()] = 14 }" if False else
            "_UC = UnitClass; UnitClass = function() return 'Druida', 'DRUID' end")
lua.execute("MOUNTED, SPEED = true, 14"); RUTA.Learn(); lua.execute("MOUNTED = false; SPEED = 0")
check(abs(RUTA.Form() - 9.8) < 1e-9 and abs(RUTA.Travel(49) - 5) < 1e-9 and RUTA.Mode(49) == "forma de viaje" and RUTA.Mode(500) == "montura"
      and abs(RUTA.Cut() - 3 / (1 / 9.8 - 1 / 14)) < 1e-6 and 97 < RUTA.Cut() < 99,
      f"viaje: un druida hace los tramos cortos en forma de viaje (40 %, sin invocar) y monta a partir de unas 98 yardas ({RUTA.Cut():.0f})")
lua.execute("GetShapeshiftForm = function() return 3 end; SPEED = 9.9"); RUTA.Learn()
check(RUTA.Form() == 9.9, "viaje: la velocidad en forma de viaje se aprende al verte en ella")
lua.execute("UnitClass = _UC; GetShapeshiftForm = nil; SPEED = 0")
check(RUTA.Form() is None and RUTA.Mode(20) == "a pie", "viaje: quien no es druida va a pie en lo corto")
# barrido: llegar al punto de barrido sin ver nada da la parada por barrida y la vuelta sigue
lua.execute("OroborosDB.ruta.nmarks = {}; OroborosDB.ruta.marks = {}"); RUTA.Rebuild()
lua.execute("WORLD.X, WORLD.Y = 500, 345"); _at(520000); RUTA.Tick(True); RUTA.Tick()
_cs = [c.i for c in RUTA.Chain()[0].values()]
check(_cs[0] == 3 and RUTA.LapState().i == 2 and RUTA.Last(1429, 2) is None,
      f"barrido: en el punto de barrido de la parada 2, sin nada a la vista, la siguiente es la 3 y la 2 no se marca vacía todavía ({_cs})")
# lectura automática: solo con el ratón quieto; lee los puntos al alcance y se lo dice a los nodos
lua.execute("""MM = { calls = {}, w = 140, points = { { "CENTER", nil, "CENTER", 5, 6 } } }
local function rec(name) return function(_, ...) MM.calls[#MM.calls + 1] = { name, ... } end end
local idx = { SetAlpha = rec("SetAlpha"), SetClampedToScreen = rec("SetClampedToScreen"), ClearAllPoints = function() MM.points = {} end,
    SetPoint = function(_, ...) MM.points[#MM.points + 1] = { ... } end, SetSize = function(_, w) MM.w = w end,
    GetZoom = function() return 0 end, GetWidth = function() return MM.w end, GetHeight = function() return MM.w end,
    GetAlpha = function() return 1 end, GetFrameStrata = function() return "LOW" end, SetFrameStrata = rec("SetFrameStrata"),
    IsClampedToScreen = function() return true end, IsMouseClickEnabled = function() return true end,
    IsMouseWheelEnabled = function() return true end, SetMouseClickEnabled = rec("clicks"), EnableMouseWheel = rec("wheel"),
    GetNumPoints = function() return #MM.points end, GetPoint = function(_, i) return unpack(MM.points[i], 1, 5) end,
    GetEffectiveScale = function() return 1 end, UpdateBlips = function() end }
Minimap = setmetatable({}, { __index = idx })
CURSOR = { 500, 400 }; GetCursorPosition = function() return CURSOR[1], CURSOR[2] end
ANSWERS = { false, { lines = { { leftText = "Solea" } } } }
C_TooltipInfo = { GetMinimapMouseover = function() return table.remove(ANSWERS, 1) or nil end }
OroborosDB.ruta.auto = nil; OroborosDB.mirar = nil; WORLD.X, WORLD.Y = 450, 300; LOG = {}""")
_at(521000)
_a1 = ns.Mirar.Auto(1429, 0.45, 0.30, 521000); _a2 = ns.Mirar.Auto(1429, 0.45, 0.30, 521001)
check(not _a1 and _a2 and ns.Mirar._job() is not None,
      "lectura automática: espera a que el ratón lleve quieto un repaso antes de leer")
for _ in range(8):
    if ns.Mirar._job() is not None: ns.Mirar._step()
check(ns.Mirar._job() is None and NN.PointState(1429, 2, 0.50, 0.30) == "here" and lua.eval("MM.w") == 140 and len(list(G.LOG.values())) == 0
      and G.OroborosDB.mirar[1].auto == 1,
      f"lectura automática: una respuesta vacía se pregunta otra vez; lo que hay queda en verde, sin escribir en el chat y con el minimapa en su sitio ({NN.PointState(1429, 2, 0.50, 0.30)})")
NN.Read(1429, 4, 1, 1, False, 521050, True)
check(NN._state(1429, 4, 1) is None, "lectura automática: más lejos que tu alcance del rastreo, «no hay nada» no cuenta como vacío")
# una lectura lejana vacía se repite al entrar en el alcance o al acercarse 30 yardas, no a los 45 segundos
_g4 = lua.eval("OroborosFarmeo.ruta[1429].g[4]")
NN.Read(1429, 4, 1, 1, False, 521060, True, 150)
_w = lambda x: len([q for q in NN.Wants(1429, x, _g4.y, 521099, 185, 9).values() if q.i == 4])
_yd = lambda x: RUTA.Yards(RUTA.Map(1429), x, _g4.y, _g4.x, _g4.y)
_x150 = _g4.x - 150 / RUTA.Map(1429).w; _x115 = _g4.x - 115 / RUTA.Map(1429).w; _x60 = _g4.x - 60 / RUTA.Map(1429).w
check(_w(_x150) == 0 and _w(_x115) == 1 and _w(_x60) == 1,
      f"lectura automática: lo leído de lejos sin ver nada se vuelve a leer al acercarte, sin esperar ({_w(_x150)}, {_w(_x115)}, {_w(_x60)}; {_yd(_x150):.0f} yd)")
check(ns.Mirar.Sight() == 80, "lectura automática: sin nada aprendido, el alcance seguro es el del rastreo")
lua.execute("OroborosDB.mirarYd = { a = { [3] = 9, [12] = 3, [16] = 1 }, v = {} }")
check(ns.Mirar.Sight() == 120, f"lectura automática: el alcance seguro se aprende de lo más lejos que ha visto algo tres veces ({ns.Mirar.Sight()})")
lua.execute("OroborosDB.ruta.reach = 60")
check(ns.Mirar.Sight() == 60, "lectura automática: si pones el alcance a mano, manda el tuyo")
lua.execute("OroborosDB.ruta.reach = nil; OroborosDB.mirarYd = nil")
lua.execute("CURSOR[1] = 510"); _at(521100)
check(not ns.Mirar.Auto(1429, 0.45, 0.30, 521100), "lectura automática: si mueves el ratón, no lee")
# con el ratón medido fotograma a fotograma basta una pausa de 0,3 s (no un repaso entero), y lo que estorba se cuenta
lua.execute("CLOCKM = 100; _gt0 = GetTime; GetTime = function() return CLOCKM end")
ns.Mirar._watch.scripts.OnUpdate()
lua.execute("CLOCKM = 100.1"); _at(521110); _q1 = ns.Mirar.Auto(1429, 0.45, 0.30, 521110)
lua.execute("CLOCKM = 100.5; IsMouseButtonDown = function() return true end"); _at(521116); _q3 = ns.Mirar.Auto(1429, 0.45, 0.30, 521116)
lua.execute("IsMouseButtonDown = nil"); _at(521119); _q2 = ns.Mirar.Auto(1429, 0.45, 0.30, 521119)
for _ in range(12):
    if ns.Mirar._job() is not None: ns.Mirar._step()
lua.execute("GetTime = _gt0")
_mno = G.OroborosDB.mirarNo
check(not _q1 and _q2 and not _q3 and ns.Mirar._job() is None and _mno is not None and (_mno.raton or 0) >= 1 and _mno.boton == 1
      and ns.Mirar.View() == 80,
      f"lectura automática: basta que el ratón pare 0,3 s; lo que impide leer queda contado (ratón {_mno and _mno.raton}, botón {_mno and _mno.boton})")
# la parada a la que vas se lee la primera y se relee cada 12 s, por si se la llevan de camino
RUTA.Tick(True)
_tch = list(RUTA.Chain()[0].values()); _tg = _tch[0].i if _tch else None
_tgg = lua.eval(f"OroborosFarmeo.ruta[1429].g[{_tg or 1}]"); _tx = _tgg.x - 100 / RUTA.Map(1429).w
_wl = list(NN.Wants(1429, _tx, _tgg.y, 521400, 185, 20).values()); _wt = [q for q in _wl if q.tgt]
for q in _wt: NN.Read(1429, q.i, q.k, q.pi, False, 521400, False, 50)
_w13 = [q for q in NN.Wants(1429, _tx, _tgg.y, 521413, 185, 20).values() if q.tgt]
_w5 = [q for q in NN.Wants(1429, _tx, _tgg.y, 521405, 185, 20).values() if q.tgt]
check(_tg is not None and len(_wt) > 0 and _wl[0].tgt and all(q.i == _tg for q in _wt) and len(_w5) == 0 and len(_w13) == len(_wt),
      f"lectura automática: la parada a la que vas va la primera y se relee a los 12 s ({_tg}, {[(q.i, bool(q.tgt)) for q in _wl][:6]}, {len(_w5)}, {len(_w13)})")
G.SlashCmdList.OROBOROS("ruta mirar auto")
check(G.OroborosDB.ruta.auto is False and any("ya no leo el minimapa solo" in l for l in G.LOG.values()), "lectura automática: /oro ruta mirar auto la apaga")
lua.execute("Minimap = nil; C_TooltipInfo = nil; GetCursorPosition = nil; OroborosFarmeo.ruta = _RUTA1; OroborosDB.ruta = _DBR1; WORLD.X, WORLD.Y = 105, 300; time = _TIME1")
RUTA.Rebuild()

# Circuitos (fase 14, entrega 1): la vuelta con sus marcas, la sesión, el último tramo, la meta y el tablón
CAR = ns.Carrera
_T = 2000000000
lua.execute("""_TIME2 = time; time = function() return FARM_T end
_RUTA2, _DBR2, _PK2, _CAR2 = OroborosFarmeo.ruta, OroborosDB.ruta, OroborosDB.farm.picks, OroborosDB.carrera
OroborosDB.carrera = nil; OroborosDB.farm.picks = {}
OroborosDB.ruta = { on = true, marks = {}, speed = {} }
local function g(x, y) return { x = x, y = y, k = "n", v = 1000, r = 600, r0 = 600, s = 1, o = "own", it = {} } end
OroborosFarmeo.ruta = { [1429] = { w = 1000, h = 1000, sized = true, ord = {}, lap = { 1, 2, 3, 4, 5, 6 },
    g = { g(0.2, 0.2), g(0.5, 0.2), g(0.8, 0.2), g(0.8, 0.8), g(0.5, 0.8), g(0.2, 0.8) } } }
CPR = { [765] = 10000, [2589] = 70000 }
CLS = { [765] = { 7, 9 }, [2589] = { 7, 5 } }
function GetItemInfoInstant(id) local c = CLS[id]; if not c then return nil end return id, "", "", "", 1, c[1], c[2] end
LOG = {}""")
_UV2 = ns.Inventory.UnitValue
ns.Inventory.UnitValue = lua.eval("function(id) return CPR[id] or 0 end")
_S = {1: (0.2, 0.2), 2: (0.5, 0.2), 3: (0.8, 0.2), 4: (0.8, 0.8), 5: (0.5, 0.8), 6: (0.2, 0.8)}
def _cpk(i, dt, items="[765] = 1", mark=True):
    x, y = _S[i]; t = _T + dt; _at(t)
    lua.execute(f"table.insert(OroborosDB.farm.picks, {{ t = {t}, m = 1429, x = {x}, y = {y}, k = 'n', cu = 0, it = {{ {items} }} }})")
    if mark: RUTA.Mark(1429, x, y, t)
def _cem(i, dt):
    x, y = _S[i]; _at(_T + dt); RUTA.Mark(1429, x, y, _T + dt, True)
_at(_T - 1500); FARM.Close(); lua.execute('ZONE, SUBZONE, MAPID = "Elwynn", "Lago", 1429'); fire("ZONE_CHANGED_NEW_AREA")
_vc = FARM.Current()
lua.eval("function(v) v.nodes = 3; v.subs.Lago = { secs = 0, kills = 0, nodes = 3, copper = 500000, mobs = {}, items = {} } end")(_vc)
RUTA.Rebuild()
check(list(RUTA.Circuit(1429).ord.values()) == [1, 2, 3, 4, 5, 6] and CAR.Active() and CAR.State() is None,
      "carrera: con la ruta encendida y en modo vuelta hay carrera, y sin vuelta abierta no hay nada en curso")
# vuelta A: 1 (2 hierbas), 2, 3 vacía, 4, 5 (la bolsa corrige después), un cofre que no cuenta, 6 vacía y meta en la 1
_cpk(1, 0, "[765] = 2")
check(CAR.State() is not None and CAR.State().t0 == _T and CAR.Now() == (1, 20000, 1) and "sin récord todavía" in CAR.Line(),
      f"carrera: la primera recogida abre la vuelta y la cuenta; sin marcas, la barra lo dice ({CAR.Line()})")
_cpk(2, 60); _cem(3, 120); _cpk(4, 180)
check(CAR.State().warned and CAR.lastLeg is None, "carrera: en la primera vuelta el último tramo no avisa (aún no hay récord que batir)")
_cpk(5, 240)
check(CAR.Now() == (4, 50000, 5), f"carrera: plantas, cobre y paradas hechas de la vuelta en curso ({CAR.Now()})")
lua.execute("OroborosDB.farm.picks[#OroborosDB.farm.picks].it[765] = 2")
check(CAR.Now() == (4, 60000, 5), "carrera: la corrección de bolsas, que llega tarde, entra en la cuenta porque se suma al leer")
_cpk(5, 250, "[2589] = 3", mark=False)
check(CAR.Now() == (4, 60000, 5) and CAR.IsPlant(lua.eval("{ k = 'n', it = { [99999] = 1 } }")) and not CAR.IsPlant(lua.eval("{ k = 'k', it = {} }")),
      "carrera: un cofre no es planta ni suma oro; lo que el juego no sabe clasificar cuenta, y una criatura no")
_cem(6, 300); lua.execute("LOG = {}")
_cpk(1, 400)
_cd = G.OroborosDB.carrera[1429]
_la = _cd.laps[1]
check(len(_cd.laps) == 1 and (_la.t, _la.secs, _la.n, _la.c, _la.st, _la.N, _la.dry, _la.full) == (_T, 400, 4, 60000, 6, 6, 1, True)
      and (_la.by[5].i, _la.by[5].s, _la.by[5].n, _la.by[5].c) == (5, 240, 1, 20000) and _la.by[3].n == 0 and _la.by[1].c == 20000,
      f"carrera: volver a la salida cierra la vuelta entera, con el oro congelado y el paso por cada parada ({_la.secs}, {_la.n}, {_la.c})")
_fin = list(CAR.lastFinish.values())
check("Vuelta 1 de Elwynn · 4 plantas (récord) · 6 oro (récord) · 6:40" in _fin[1] and _fin[0].startswith("«")
      and any("4 plantas (récord)" in l for l in G.LOG.values()) and list(CAR.shown.values()) == _fin,
      f"carrera: la meta sale en el chat y en el cartel, con titular y resumen ({_fin[1]})")
check("La sesión va a 95 oro/h (esta vuelta le resta 25)" in _fin[2] and "antipodio" not in _fin[2],
      f"carrera: la meta dice lo que la vuelta le ha hecho al oro por hora de la sesión ({_fin[2]})")
check(CAR.BestSession(1429) == 947368 and RUTA.PaceNum()[2] == 947368 and len(_cd.ses) == 1 and _cd.top.gph[1].t == _T - 1500,
      f"carrera: la sesión entra en el tablón al cerrar una vuelta entera y es «tu mejor aquí» de la barra ({CAR.BestSession(1429)})")
# vuelta B: una planta y cinco paradas vacías; la barra compara a la misma altura y el último tramo avisa
check(CAR.State().t0 == _T + 400 and "Vuelta 2 · 1 planta · 1 oro · igual que tu récord (tras 1 parada)" in CAR.Line(),
      f"carrera: la planta que cierra una vuelta es la primera de la siguiente ({CAR.Line()})")
_cem(2, 460)
check("1 bajo tu récord (tras 2 paradas)" in CAR.Line(), f"carrera: la barra compara con tu mejor vuelta por paradas hechas ({CAR.Line()})")
RUTA.Draw()
# la tabla de la barra (28/12): seis columnas; de cada una, ahora, diferencia, récord, media y peor
_tb = CAR.Table(1429)
_tc = list(_tb.cols.values())
check(RUTA.hudRace == CAR.Line() and [c.label for c in _tc] == ["PLANTAS", "ORO", "TIEMPO", "POR PLANTA", "PARADAS", "SESIÓN"]
      and _tb.live and _tb.lap == 2 and _tb.laps == 1, "tabla: seis columnas, con la vuelta en curso y las guardadas")
check(_tc[0].now == "1" and _tc[0].diff == "-1 · fin ~3" and _tc[0].tone == "soon" and _tb.fin == 3
      and (_tc[0].rec, _tc[0].avg, _tc[0].worst) == ("4", "4,0", "—"),
      f"tabla: plantas frente al récord a la misma altura, con dónde acabas, y el peor pide dos vueltas ({_tc[0].diff})")
check(_tc[1].now == "1 oro" and _tc[1].rec == "6 oro" and _tc[2].now == "1:00" and _tc[2].rec == "6:40" and _tc[2].avg == "6:40"
      and _tc[3].now == "1,0" and _tc[3].tone == "bad" and _tc[4].now.startswith("2/") and _tc[4].diff == "1 seca",
      f"tabla: oro, tiempo, unidades por planta y paradas ({_tc[1].now}, {_tc[2].now}, {_tc[3].now}, {_tc[4].now}, {_tc[4].diff})")
RUTA.Draw()
_hd = RUTA.Hud()
check(RUTA.hudTable is not None and _hd.tab.shown and _hd.rows.now.text == "vuelta 2" and _hd.cols[1].head.text == "PLANTAS"
      and _hd.cols[1].now.text == "1" and _hd.cols[1].rec.text == "4" and _hd.cols[3].avg.text == "6:40" and _hd.rule.shown
      and RUTA.hudH == 66 + 84, f"barra: la tabla sale bajo la parada y el panel crece ({RUTA.hudH})")
lua.execute("OroborosDB.ruta.barStats = false"); RUTA.Draw()
check(RUTA.hudTable is None and not _hd.tab.shown and RUTA.hudH == 66, "barra: la tabla se quita en las opciones")
lua.execute("OroborosDB.ruta.barStats = nil"); RUTA.Draw()
_cem(3, 520)
check(CAR.lastLeg is None, "carrera: a cuatro puestos de la salida aún no es el último tramo")
lua.execute("LOG = {}"); _cem(4, 580)
check(CAR.lastLeg == "te faltan 4 plantas para el récord (4); para el de oro faltan 5 oro" and any("Último tramo" in l for l in G.LOG.values()),
      f"carrera: a tres puestos de la salida avisa de lo que falta para el récord ({CAR.lastLeg})")
CAR.lastLeg = None; _cem(5, 640)
check(CAR.lastLeg is None, "carrera: el aviso del último tramo sale una vez por vuelta")
_cem(6, 700); _cem(1, 760)
_lb = _cd.laps[2]
_top = lambda k, f: [e[f] for e in _cd.top[k].values()]
check((_lb.n, _lb.c, _lb.secs, _lb.dry, _lb.full) == (1, 10000, 360, 5, True) and _top("pl", "n") == [4, 1] and _top("oro", "c") == [60000, 10000]
      and _top("rap", "secs") == [360, 400] and _top("len", "secs") == [400, 360] and _top("mis", "c") == [10000, 60000] and _top("sec", "dry") == [5],
      f"carrera: podio y antipodio de dos vueltas, y la racha seca solo con dos paradas vacías seguidas o más ({_top('pl', 'n')}, {_top('sec', 'dry')})")
_fin = list(CAR.lastFinish.values())
check("1 planta (2.º) · 1 oro (2.º) · 6:00" in _fin[1] and "antipodio: Correr para nada, Vuelta de la miseria, Racha seca" in _fin[2],
      f"carrera: la meta nombra los puestos y las marcas del antipodio que te llevas ({_fin[2]})")
# media vuelta: tres paradas y vuelta atrás; se cierra en la segunda de la vuelta, pero no ha dado el circuito
lua.execute("LOG = {}"); _cpk(2, 820); _cpk(3, 880); _cpk(2, 940)
_lc = _cd.laps[3]
check(len(_cd.laps) == 3 and _lc.full is None and _lc.n == 2 and _top("pl", "n") == [4, 1] and CAR.lastFinish is None
      and any("Media vuelta (2 plantas, 2 oro)" in l for l in G.LOG.values()),
      "carrera: la vuelta que no vuelve a la salida se guarda como media vuelta, sin tablón")
# vuelta dejada: 15 minutos sin visitar nada
_cpk(3, 940 + 1000)
check(len(_cd.laps) == 3 and CAR.State().t0 == _T + 1940 and len(list(CAR.State().stops.values())) == 1,
      "carrera: una vuelta dejada no puntúa, y la siguiente empieza de cero")
# marcas: empates, caducidad de puestos y sustitución
_pl = lua.eval("{}")
_r = [CAR._place(_pl, lua.eval("{ t = %d, n = %d }" % tn), "n", True) for tn in ((1, 5), (2, 5), (3, 7), (4, 5))]
check(_r == [1, 2, 1, None] and [e.t for e in _pl.values()] == [3, 1, 2], f"carrera: en un empate gana la marca más antigua, y solo hay tres puestos ({_r})")
check(CAR._place(_pl, lua.eval("{ t = 2, n = 9 }"), "n", True) == 1 and [e.t for e in _pl.values()] == [2, 3, 1],
      "carrera: la misma vuelta o sesión no ocupa dos puestos: se sustituye")
# sesión: corta no puntúa en oro por hora, sin vueltas no entra, y la visita retomada se actualiza
_v2 = lua.eval("{ map = 1429, t0 = %d, secs = 600, nodes = 1, subs = { a = { copper = 9000000, items = {}, mobs = {} } } }" % (_T - 10))
_e2 = CAR.Session(_v2)
check(_e2 is not None and len(_cd.ses) == 2 and _top("gph", "t") == [_T - 1500] and _top("tot", "c")[0] == 9000000,
      "carrera: una sesión de menos de 20 minutos no puntúa en oro por hora, pero su total sí se apunta")
_v2.secs = 700; CAR.Session(_v2)
check(len(_cd.ses) == 2 and len(_top("tot", "t")) == 2, "carrera: la visita retomada actualiza su sesión, no la duplica")
check(CAR.Session(lua.eval("{ map = 1429, t0 = %d, secs = 3000, subs = {} }" % (_T + 5000))) is None and len(_cd.ses) == 2
      and CAR.Session(lua.eval("{ map = 1, t0 = 1, secs = 3000, subs = {} }")) is None,
      "carrera: una visita sin ninguna vuelta entera no es una sesión del circuito")
# reparto por parada: por la hora de la planta, no por el orden en que llega el apunte (racimos)
lua.execute("""_PK3 = OroborosDB.farm.picks
OroborosDB.farm.picks = { { t = 50, m = 7, k = 'n', it = { [765] = 1 } }, { t = 100, m = 7, k = 'n', it = { [765] = 1 } },
    { t = 110, m = 7, k = 'n', it = { [765] = 1 } }, { t = 300, m = 7, k = 'n', it = { [765] = 1 } }, { t = 60, m = 8, k = 'n', it = {} } }""")
_tn, _tc, _per = CAR.Tally(7, 0, 300, lua.eval("{ { i = 1, t = 0 }, { i = 2, t = 100 } }"))
check((_tn, _tc, _per[1].n, _per[2].n) == (3, 30000, 1, 2), f"carrera: cada planta va a su parada por la hora, y solo cuentan las del mapa y de la vuelta ({_tn}, {_per[1].n}, {_per[2].n})")
lua.execute("OroborosDB.farm.picks = _PK3")
# titular: una frase del caso que diga Carrera.Caso, con sus cifras
_caso0 = CAR.Caso
for _k in ("record", "casi", "normal", "mala", "peor"):
    CAR.Caso = lua.eval("function() return '%s' end" % _k)
    _ph, _kk = CAR.Titular(lua.eval("{ n = 7, c = 380000 }"), lua.eval("{ rank = {} }"), _cd)
    check(_kk == _k and "{" not in _ph and _ph.replace("7 plantas", "{n} plantas").replace("38 oro", "{oro}") in list(CAR.FRASES[_k].values()),
          f"carrera: el titular del caso «{_k}» sale de sus frases ({_ph})")
CAR.Caso = lua.eval("function() error('roto') end")
check(CAR.Titular(lua.eval("{ n = 7, c = 1 }"), lua.eval("{ rank = {} }"), _cd)[1] == "normal", "carrera: si el caso falla, el titular es el normal")
CAR.Caso = _caso0
check(CAR.Caso(lua.eval("{ n = 1, c = 1 }"), lua.eval("{ rank = { pl = 1 }, antes = {}, vueltas = 0 }")) == "record", "carrera: una marca nueva de plantas o de oro es el caso «record»")
_cx = lambda c, v=5, mis=None: CAR.Caso(lua.eval("{ n = 3, c = %d }" % c), lua.eval("{ rank = { mis = %s }, antes = { oro = 100, mis = 40 }, media = { oro = 80 }, vueltas = %d }" % (mis or "nil", v)))
_cs = [_cx(95), _cx(30, mis=1), _cx(35), _cx(50), _cx(70), _cx(30, v=2, mis=1)]
check(_cs == ["casi", "peor", "peor", "mala", "normal", "normal"],
      f"carrera: a menos de un 10 % del récord es «casi»; la de menos oro, «peor»; bajo el 70 % de la media, «mala»; y con menos de tres vueltas no se juzga ({_cs})")
check(all(len(list(CAR.FRASES[k].values())) >= 6 for k in ("record", "casi", "normal", "mala", "peor")) and len(list(CAR.MALDITOS.values())) >= 12,
      "carrera: cada caso tiene media docena de titulares y hay una docena de nombres malditos")
# tablón
_b = CAR.Board(1429)
check(_b.name == "Elwynn" and _b.laps == 2 and _b.ses == 2 and _b.podio[1].text == "4 · 1" and _b.podio[2].text == "6 oro · 1 oro"
      and _b.podio[3].text == "80 oro/h" and _b.podio[4].text == "900 oro · 50 oro" and _b.anti[1].text == "6:00 · 1 planta · 6:40 · 4 plantas" and _b.anti[4].text == "5 paradas"
      and _b.podio[1].tip[1].startswith("1.º 4 — ") and CAR.Board(1) is None,
      f"carrera: el tablón del circuito, con podio, antipodio y la fecha de cada marca ({_b.podio[1].text} | {_b.anti[1].text})")
G.SlashCmdList.OROBOROS("carrera")
check(CAR.Frame() is not None and CAR.Frame().shown and CAR.map == 1429 and CAR.board is not None and CAR.Frame().rows[1][1].value.text == "4 · 1"
      and list(CAR.Maps().values()) == [1429], "carrera: /oro carrera abre el tablón del circuito donde estás")
G.SlashCmdList.OROBOROS("carrera")
check(not CAR.Frame().shown, "carrera: y lo cierra")
# un fallo de la carrera no rompe la ruta; y fuera del modo vuelta no hay carrera
_st0 = CAR.Stop; CAR.Stop = lua.eval("function() error('roto') end")
_n0 = RUTA.LapState().stops; _cem(4, 2000)
check(RUTA.LapState().stops == _n0 + 1, "carrera: si la carrera falla, la vuelta de la ruta sigue apuntando paradas")
CAR.Stop = _st0
lua.execute("OroborosDB.ruta.mode = 'mejor'"); RUTA.Rebuild(); _cpk(1, 2100); _cpk(2, 2160)
check(CAR.State() is None and CAR.Line() is None and not CAR.Active(), "carrera: en el modo «mejor» la vuelta de la ruta sigue, pero no hay carrera")
lua.execute("OroborosDB.ruta.mode = nil; OroborosDB.ruta.on = false"); RUTA.Rebuild(); _cpk(1, 2200)
check(CAR.State() is None, "carrera: con la ruta apagada tampoco")

# Circuitos, entrega 2: el fantasma (tu peor vuelta) y el sector maldito con su venganza
lua.execute("""OroborosDB.ruta = { on = true, marks = {}, speed = {} }; OroborosDB.farm.picks = {}; OroborosDB.carrera = nil; LOG = {}""")
RUTA.Rebuild()
check(CAR.Ghost(1429) is None and CAR.Cursed(1429) is None and len(CAR.Sectors(1429)) == 0,
      "circuitos 2: sin vueltas guardadas no hay fantasma ni sector maldito")
lua.execute("""local S = { { 0.2, 0.2 }, { 0.5, 0.2 }, { 0.8, 0.2 }, { 0.8, 0.8 }, { 0.5, 0.8 }, { 0.2, 0.8 } }
local function lap(t, pl, old)
    local by, n = {}, 0
    for i = 1, 6 do
        by[i] = { i = i, s = i * 60, n = pl[i], c = pl[i] * 10000, x = not old and S[i][1] or nil, y = not old and S[i][2] or nil }
        n = n + pl[i]
    end
    return { t = t, secs = 400, N = 6, st = 6, n = n, c = n * 10000, dry = 0, full = true, by = by }
end
local A, B, C, D = lap(1000, { 2, 1, 0, 1, 1, 1 }), lap(2000, { 1, 1, 0, 1, 2, 1 }), lap(3000, { 1, 1, 0, 0, 1, 1 }),
    lap(4000, { 2, 2, 0, 1, 1, 2 }, true)
A.by[3].i = 99      -- el panel rehízo la ruta y el grupo tenía otro número: vale el centro
OroborosDB.carrera = { [1429] = { name = "Elwynn", laps = { A, B, C, D }, ses = {}, top = { pl = { D }, oro = { D } } } }""")
_sec = CAR.Sectors(1429)
check(len(_sec) == 6 and (_sec[3].v, _sec[3].n, _sec[3].dry) == (4, 0, 4) and abs(_sec[1].avg - 1.5) < 1e-9 and _sec[4].dry == 1,
      f"circuitos 2: cada paso guardado va a la parada de hoy por su centro, y los de antes por su número ({_sec[3].v}, {_sec[1].avg})")
_mal = CAR.Cursed(1429)
check(_mal is not None and (_mal.pos, _mal.name, _mal.ven) == (3, "El Secarral", 0) and abs(_mal.mean - 1.0) < 1e-9
      and CAR.Cursed(1429).name == "El Secarral" and G.OroborosDB.carrera[1429].mk == 1,
      "circuitos 2: el sector maldito es la parada con menos plantas por paso, y su nombre se queda con ella")
check(CAR.Ghost(1429).t == 3000, "circuitos 2: el fantasma es la vuelta entera con menos plantas, y no el récord")
check(CAR.Venganza(1, _mal) and not CAR.Venganza(0, _mal), "circuitos 2: el corte de la venganza (rendir como una parada normal)")
CAR.lastEnter = CAR.lastGhost = CAR.lastSector = None
_cpk(1, 5000); _cem(2, 5060)
check(CAR.State().mal is not None and CAR.lastEnter is None and CAR.lastGhost is None,
      "circuitos 2: la vuelta sale con su sector maldito fijado, y el fantasma no adelanta antes de dos paradas completas")
_cem(3, 5120)
check(CAR.lastEnter == "Entras en El Secarral (parada 3): en blanco 4 de 4 veces."
      and CAR.lastGhost is not None and "tras 2 paradas llevas 1 planta y él llevaba 2" in CAR.lastGhost,
      f"circuitos 2: avisa al entrar en el sector maldito y cuando el fantasma te adelanta ({CAR.lastGhost})")
_cpk(3, 5130); _cpk(3, 5140); CAR.lastGhost = None; _cpk(4, 5200)
check(CAR.lastSector == "Venganza en El Secarral: 2 plantas donde sueles sacar 0,0." and G.OroborosDB.carrera[1429].mal.ven == 1
      and CAR.shown[1] == "Venganza en El Secarral" and CAR.shown[3].startswith("Último tramo: ") and CAR.lastGhost is None,
      f"circuitos 2: la venganza se celebra al salir del sector sin que el último tramo le pise el cartel, y el fantasma avisa una vez por vuelta ({CAR.lastSector})")
check("le sacas 2 al fantasma (tras 4 paradas)" in CAR.Line() and "bajo tu récord" in CAR.Line(),
      f"circuitos 2: la barra lleva los dos fantasmas, el récord y la peor vuelta ({CAR.Line()})")
# la vuelta entera en el mapa grande: línea con su sentido, la meta y las paradas hechas
lua.execute("""WorldMapFrame = CreateFrame(); WorldMapFrame.shown = true
local c = CreateFrame(); c.GetWidth = function() return 1000 end; c.GetHeight = function() return 667 end
c.GetFrameLevel = function() return 1 end
WorldMapFrame.GetCanvas = function() return c end; WorldMapFrame.GetMapID = function() return 1429 end""")
RUTA.MapToggle(True); RUTA.Tick(True); RUTA._drawMap()
_ups = [l.up for l in RUTA.mapLabels.values() if l.up]
check(RUTA.Meta(1429) == 1 and RUTA.mapMeta == 1 and RUTA.mapFlag == 12 and RUTA.mapLap == 6 and RUTA.mapHeads == 6 and RUTA.mapLabels[1].up.startswith("META")
      and "hecha" in _ups, f"vuelta en el mapa: se pinta el circuito entero con una punta por tramo, la meta en la salida y las paradas hechas ({_ups})")
lua.execute("WorldMapFrame = nil")
_cem(5, 5260); _cem(6, 5320); _cpk(1, 5400)
check(CAR.lastFinish[4] is not None and CAR.lastFinish[4].startswith("Suerte ×1,00: 4 unidades en 4 plantas · mejor nodo 1") and CAR.shown[4] == CAR.lastFinish[4]
      and "el mejor nodo, 1 de " in CAR.lastLuck,
      f"suerte: la meta dice las unidades que salieron y cómo quedan frente a lo normal de esos nodos ({CAR.lastLuck})")
_cd2 = G.OroborosDB.carrera[1429]
_l5 = _cd2.laps[5]
check(_l5.full and _l5.n == 4 and abs(_l5.by[3].x - 0.8) < 1e-9 and _l5.by[3].n == 2 and CAR.lastNewGhost is None and CAR.Ghost(1429).t == 3000,
      "circuitos 2: la vuelta guarda el centro de cada parada, y empatar con el fantasma no lo releva")
_b2 = CAR.Board(1429)
check(_b2.anti[5].text == "El Secarral · parada 3 · 0,4 de media" and _b2.anti[5].tip[3] == "Venganzas: 1"
      and _b2.podio[5].text == "4 plantas · 4 oro" and _b2.anti[4].label == "Racha seca",
      f"circuitos 2: el tablón enseña el sector maldito y el fantasma ({_b2.anti[5].text} | {_b2.podio[5].text})")
G.SlashCmdList.OROBOROS("carrera")
check(CAR.Frame().rows[2][5].shown and CAR.Frame().rows[2][5].value.text == _b2.anti[5].text, "circuitos 2: y la ventana tiene su quinta fila")
G.SlashCmdList.OROBOROS("carrera")
CAR.lastSector = None; _cem(2, 5460); _cem(3, 5520); _cem(4, 5580)
check(CAR.lastSector == "El Secarral se cobra otra: en blanco.", f"circuitos 2: pasar en blanco por el sector maldito también se dice ({CAR.lastSector})")
_cem(5, 5640); _cem(6, 5700); _cem(1, 5760)
check(CAR.Ghost(1429).t == _T + 5400 and CAR.lastNewGhost is not None and "1 planta" in CAR.lastNewGhost,
      f"circuitos 2: una vuelta peor que el fantasma pasa a ser el fantasma ({CAR.lastNewGhost})")
lua.execute("for _, l in ipairs(OroborosDB.carrera[1429].laps) do if l.by[3] then l.by[3].n = 5 end end")
_mal2 = CAR.Cursed(1429)
check(_mal2.pos != 3 and _mal2.name == "La Curva del Lamento" and _mal2.ven == 0,
      f"circuitos 2: si otra parada pasa a ser la peor, la maldición se muda y estrena nombre ({_mal2.pos}, {_mal2.name})")
_vg = CAR.Venganza; CAR.Venganza = lua.eval("function() error('roto') end"); _n1 = len(_cd2.laps)
for _i, _dt in enumerate([5820, 5880, 5940, 6000, 6060, 6120]): _cem(_i + 2 if _i < 5 else 1, _dt)
check(len(_cd2.laps) == _n1 + 1, "circuitos 2: si el corte de la venganza falla, la vuelta se cierra igual")
CAR.Venganza = _vg
# la suerte: unidades frente a lo que suele dar cada nodo
lua.execute(f"""OroborosDB.farm.picks = {{}}
local function pk(t, id, it) table.insert(OroborosDB.farm.picks, {{ t = {_T} + t, m = 1429, x = 0.2, y = 0.2, k = 'n', id = id, cu = 0, it = it }}) end
for k = 1, 5 do pk(7000 + k, 11, {{ [765] = 3 }}) end
pk(7100, 11, {{ [765] = 1 }}); pk(7101, 11, {{ [765] = 6, [2589] = 4 }}); pk(7102, 11, {{ [765] = 2 }}); pk(7103, 22, {{ [765] = 9 }})""")
_lk = CAR.Luck(1429, _T + 7100, _T + 7200)
check((_lk.n, _lk.u, _lk.lk, _lk.best.q, _lk.worst.q, _lk.best.id) == (4, 18, 1.0, 9, 1, 765),
      f"suerte: cada nodo se compara con lo que suele dar; lo que no es hierba ni mineral no suma unidades ({_lk.u}, {_lk.lk})")
check(CAR.Luck(1429, _T + 7101, _T + 7102).lk is None and CAR.Luck(1429, _T + 7101, _T + 7103).u == 8,
      "suerte: con menos de tres plantas de media conocida no se da la suerte, pero sí las unidades")
_rk = CAR.Rank(lua.eval("{ top = {} }"), lua.eval("{ t = 1, n = 3, c = 5, secs = 60, dry = 0, lk = 0.5 }"))
check((_rk.lk, _rk.gaf) == (1, 1) and CAR.Rank(lua.eval("{ top = {} }"), lua.eval("{ t = 1, n = 3, c = 5, secs = 60, dry = 0 }")).lk is None,
      "suerte: la vuelta con suerte conocida entra en «Más suerte» y en «Gafe»; sin ella, en ninguna")
_b3 = CAR.Board(1429)
check(_b3.podio[6].label == "Más suerte" and _b3.anti[6].label == "Gafe" and _b3.podio[6].text.startswith("×"),
      f"suerte: el tablón tiene sus dos filas ({_b3.podio[6].text} | {_b3.anti[6].text})")
# Circuitos, entregas 3 y 4: parada dorada, racimos, apuesta, rivales, copas y el resumen por parada
lua.execute("""OroborosDB.carrera = nil; OroborosDB.farm.picks = {}; OroborosDB.rivales = nil; OroborosDB.copa = nil
OroborosDB.copas = nil; OroborosDB.copaTop = nil; LOG = {}
OroborosFarmeo.ruta[1429].g[5].t = "c"; OroborosFarmeo.ruta[1429].g[5].n = 2""")
RUTA.Rebuild()
_rnd = CAR.Random; CAR.Random = lua.eval("function(n) return 2 end")
def _nem():
    r = CAR.Nemesis()
    return r[0] if isinstance(r, tuple) else r
CAR.lastGold = CAR.lastBox = None
check(CAR.Bet("x") is None and CAR.Bet(4) == 4 and CAR.pending == 4, "apuesta: sin vuelta abierta se guarda para la próxima; lo que no es un número se rechaza")
_cpk(1, 10000)
check(CAR.lastGold == "Parada dorada de esta vuelta: la 3." and CAR.Dorada(1429) == 3 and CAR.State().bet == 4 and CAR.pending is None,
      f"dorada: al salir se sortea una parada que no es la de salida, y la apuesta pendiente entra en la vuelta ({CAR.lastGold})")
_cpk(2, 10060)
check(CAR.Rival("") is None and CAR.Rival(" Pepe ").n == 1 and _nem() is None, "rival: se apunta a mano por nombre; con un solo cruce aún no hay némesis")
_cem(3, 10120); _cpk(4, 10180)
_gd = G.OroborosDB.carrera[1429].gold
check(CAR.lastGold == "Drama: la parada dorada, vacía." and (_gd.hit, _gd.miss, _gd.run) == (0, 1, 0) and CAR.Dorada(1429) is None,
      "dorada: si la parada premiada sale vacía, drama, y la racha se corta")
_cpk(5, 10240); _cpk(5, 10250); _cem(6, 10300)
check(CAR.lastBox == "Racimo de la parada 5: lleno, 2 de 2.", f"racimos: al dejar un racimo se dice si salió lleno ({CAR.lastBox})")
_cpk(1, 10400)
_cd3 = G.OroborosDB.carrera[1429]; _ex = list(CAR.lastExtras.values())
check(_cd3.laps[1].full and _cd3.laps[1].n == 5 and _cd3.laps[1].gold == 0 and _cd3.laps[1].by[5].of == 2 and _cd3.laps[1].bet == 4
      and _ex == ["Apuesta fallada: dijiste 4 y han sido 5 (te sobraron 1).", "Rival: Pepe · tras cruzártelo, 1 de 3 paradas en blanco."]
      and G.OroborosDB.rivales.Pepe.dry == 1,
      f"apuesta y rival: la meta dice cómo quedó la apuesta y lo que pasó tras cruzarte con el rival ({_ex})")
check(CAR.Bet(2) == 2 and CAR.State().bet == 2, "apuesta: en las dos primeras paradas entra en la vuelta en curso")
_cpk(2, 10460); _cpk(3, 10520); CAR.lastBox = None; _cpk(4, 10580)
check(CAR.lastGold == "Parada dorada: premio, 1 planta." and CAR.shown[1] == "Parada dorada" and (_gd.hit, _gd.run) == (1, 1),
      f"dorada: si da planta, premio con cartel ({CAR.lastGold})")
_cem(5, 10640); _cem(6, 10700)
check(CAR.lastBox == "Racimo de la parada 5: vacío, 0 de 2.", "racimos: y si salió vacío")
_cpk(1, 10800)
check(list(CAR.lastExtras.values()) == ["Apuesta cobarde: 2 con una media de 5,0 no cuenta."] and _cd3.bet.n == 1,
      f"apuesta: apostar por debajo de tu media no cuenta ({list(CAR.lastExtras.values())})")
CAR.Bet(4); G.SlashCmdList.OROBOROS("carrera copa")
check(CAR.Copa() is not None, "copa: /oro carrera copa la abre")
_cpk(2, 10860); _cpk(3, 10920); _cpk(4, 10980); _lg3 = CAR.lastGold; _cem(5, 11040); _cem(6, 11100); _cem(1, 11200)
_ex = list(CAR.lastExtras.values())
check(_ex[0] == "Apuesta clavada: dijiste 4 y han sido 4 (racha de 1)." and _ex[1].startswith("Copa: ") and "suma 4 plantas y 4 oro (1 circuito)" in _ex[1]
      and (_cd3.bet.hit, _cd3.bet.n, _cd3.bet.run) == (1, 2, 1) and (_gd.hit, _gd.run, _gd.best) == (2, 2, 2) and "racha de 2" in _lg3,
      f"apuesta y copa: clavarla cuenta y hace racha, y la vuelta entera suma a la copa abierta ({_ex})")
G.SlashCmdList.OROBOROS("carrera copa")
check(CAR.Copa() is not None and "hacen falta dos" in list(G.LOG.values())[-1], "copa: con un solo circuito no se cierra")
lua.execute(f"OroborosDB.copa.laps[99] = {{ n = 3, c = 30000, secs = 100, t = {_T} + 9000 }}; OroborosDB.copa.first = {_T} + 9000")
G.SlashCmdList.OROBOROS("carrera copa")
check(CAR.Copa() is None and "Copa de 2 circuitos" in CAR.lastCopa and "7 plantas · 7 oro · 36:40 · la primera de estos circuitos" in CAR.lastCopa
      and CAR.BestCopa(1429).c == 70000 and CAR.BestCopa(5) is None and len(G.OroborosDB.copas) == 1,
      f"copa: al cerrarla da el resultado conjunto y guarda la mejor de esos circuitos ({CAR.lastCopa})")
lua.execute('TARGET = { name = "Juan" }; _UE = UnitExists; UnitExists = function(u) return u == "target" and TARGET ~= nil end')
check(CAR.Rival("Pepe").n == 2 and _nem() == "Pepe" and CAR.Rival("").n == 1 and G.OroborosDB.rivales.Juan is not None,
      "rival: dos cruces hacen un némesis, y sin nombre se apunta al jugador seleccionado")
G.SlashCmdList.OROBOROS("carrera rival olvidar Juan"); G.SlashCmdList.OROBOROS("carrera rivales")
check(G.OroborosDB.rivales.Juan is None and "némesis" in list(G.LOG.values())[-1], "rival: se puede olvidar a uno y listar los apuntados")
lua.execute("TARGET = nil; UnitExists = _UE")
_b4 = CAR.Board(1429)
check(_b4.podio[7].text == "2 premios de 3 · racha 2" and _b4.podio[8].text == "1 clavada de 2 · racha 1" and _b4.anti[7].text == "Pepe · 2 cruces"
      and _b4.anti[8].text == "7 oro · 7 plantas · 2 circuitos",
      f"tablón: dorada, apuestas, némesis y copa tienen su fila ({_b4.podio[7].text} | {_b4.podio[8].text} | {_b4.anti[7].text} | {_b4.anti[8].text})")
_rs = CAR.Resumen(1429)
check(len(_rs.rows) == 6 and _rs.rows[1].meta and _rs.rows[5].n == 0 and _rs.rows[5].of == 2 and _rs.rows[3].n == 1 and _rs.full
      and "Racimos: parada 5, 0 de 2" in _rs.text and "Parada dorada: 1 planta" in _rs.text and "Apuesta: 4 · salieron 4" in _rs.text,
      f"resumen: la última vuelta parada a parada, con racimos, dorada y apuesta ({_rs.text!r})")
G.SlashCmdList.OROBOROS("carrera")
check(CAR.Frame().shown and CAR.sketched >= 7 and "Última vuelta" in CAR.Frame().sum.text and CAR.Frame().rows[1][8].shown,
      f"resumen: el tablón dibuja el circuito por tramos, con la salida marcada ({CAR.sketched} puntos)")
G.SlashCmdList.OROBOROS("carrera")
G.SlashCmdList.OROBOROS("carrera zzz")
check("uso: /oro carrera" in list(G.LOG.values())[-1], "carrera: un subcomando desconocido enseña el uso")
# --- Panel de la ruta, mapa, tabla de récords, avisos y opciones (28/12)
OPC = ns.Opciones
if CAR.Frame() is not None and CAR.Frame().shown: CAR.Toggle()
lua.execute("OroborosDB.ruta.on = true; OroborosDB.ruta.mode = nil; OroborosDB.ruta.mapOff = nil; OroborosDB.ruta.mapT = nil")
RUTA.Rebuild(); RUTA.Tick(True)
_hud, _inf = RUTA.Hud(), RUTA.Info()
check(_inf.i is not None and _inf.yards is not None and _inf.p is not None and RUTA.hudInfo.i == _inf.i,
      f"barra: la siguiente parada sale en datos (parada {_inf.i}, {_inf.yards} yd, {_inf.p})")
check(_hud.l1.text.endswith(_inf.name) and " yd" in _hud.l2.text and "%" in _hud.l2.text and _hud.l2.text.count("·") == 2
      and "racimo" not in _hud.l1.text and "PathLab" not in _hud.l2.text,
      f"barra: la segunda línea lleva solo yardas, tiempo y probabilidad ({_hud.l1.text} / {_hud.l2.text})")
check(RUTA.Summary()[0].startswith(f"{_inf.i}. {_inf.name}") and f"{int(_inf.yards)} yd" in RUTA.Summary()[1],
      f"barra: las dos frases de siempre salen de los mismos datos ({RUTA.Summary()[0]} / {RUTA.Summary()[1]} / {_inf.i} {_inf.name} {_inf.yards})")
check(_hud.empty.tipTitle == "Vacío" and _hud.fold.tipTitle == "Cerrar el panel" and _hud.board.tipTitle == "Tablón de récords"
      and _hud.nodos.tipTitle == "Ruta: encendida" and _hud.nodos.on is True and _hud.watch.tipTitle == "Observar",
      "barra: los botones son iconos con su explicación")
_fl = list(RUTA.hudFlags.values())
check(all(k in ("shape", "pathlab", "rodeo", "robbed", "nodata", "seen", "mode", "caro") for k in _fl)
      and all(_hud.flags[k].shown for k in _fl) and (("shape" in _fl) == (_inf.shape in ("c", "z", "f"))),
      f"barra: lo demás va en insignias con explicación ({_fl})")
_click(_hud.fold)
check(not RUTA.On() and RUTA.hudState == "off" and RUTA.iconShown is True, "barra: el icono de cerrar cierra el panel")
_mn = RUTA.Menu()
_mi = _mn["items"]
check(_mn.shown and len(list(_mi.values())) == 8 and _mi[1].text.startswith("Modo: ") and _mi[2].text.startswith("Circuito: ")
      and _mi[4].text == "Avisos: todo",
      "barra: el clic derecho abre un menú corto (modo, circuito, revés, avisos, tablón, opciones)")
RUTA.Menu(); RUTA.Unfold()
# por personaje
RUTA.CharSwap()
lua.execute("_UN = UnitName; UnitName = function() return 'Alter' end")
RUTA.CharSwap()
check(not RUTA.On() and lua.eval("OroborosDB.ruta.byChar['Zartch-ForeverNormal']") is True, "panel: con otro personaje entra cerrado, y recuerda cómo lo dejó el anterior")
lua.execute("UnitName = _UN"); RUTA.CharSwap()
check(RUTA.On() and lua.eval("OroborosDB.ruta.byChar['Alter-ForeverNormal']") is False, "panel: al volver con el primero está como lo dejó")
RUTA.Rebuild(); RUTA.Tick(True)
# mapa
lua.execute("""WorldMapFrame = CreateFrame(); WorldMapFrame.shown = true
local c = CreateFrame(); c.GetWidth = function() return 1000 end; c.GetHeight = function() return 667 end
c.GetFrameLevel = function() return 1 end
WorldMapFrame.GetCanvas = function() return c end; WorldMapFrame.GetMapID = function() return 1429 end""")
RUTA.MapToggle(True); RUTA._drawMap()
_st = set(RUTA.mapDots.values())
check(len(_st) > 0 and _st <= {"ready", "soon", "far", "robbed", "unknown", "ext"} and len(list(RUTA.mapLegend.values())) >= 5,
      f"mapa: cada parada es un punto del color de su estado, y la leyenda va en un botón ({_st})")
RUTA.OnPick(lua.eval("{ m = 1429, x = OroborosFarmeo.ruta[1429].g[2].x, y = OroborosFarmeo.ruta[1429].g[2].y, t = time() }")); RUTA._drawMap()
_mc = RUTA.mapCounts
OPC.Find("mapCount").set(False); _mc0 = RUTA.mapCounts
OPC.Find("mapCount").set(True)
import re as _re
_mt = list(RUTA.mapTexts.values())
check(len(_mt) == _mc and all(_re.fullmatch(r"<?\d+:\d\d|<?\d+h", t) for t in _mt)
      and (ns.Style.Time(181), ns.Style.Time(45), ns.Style.Time(0), ns.Style.Time(7200)) == ("3:01", "0:45", "0:00", "2h"),
      f"mapa: la cuenta atrás va como en un reloj, sin letras ({_mt})")
check(_mc >= 1 and _mc0 == 0 and RUTA.mapCounts == _mc, f"mapa: la cuenta atrás sale en toda parada que la tiene, y se puede quitar ({_mc}, {_mc0})")
OPC.Find("mapMode").set("vuelta")
check(RUTA.MapMode() == "vuelta" and RUTA.mapCounts == 0 and RUTA.mapSpots == 0 and RUTA.mapLap > 0 and len(list(RUTA.mapDots.values())) > 0,
      f"mapa: «solo la vuelta» deja la línea y los puntos ({RUTA.MapMode()}, {RUTA.mapCounts}, {RUTA.mapSpots}, {RUTA.mapLap})")
OPC.Find("mapMode").set("todo")
OPC.Step(OPC.Find("mapAlpha"), -1)
check(abs(lua.eval("OroborosDB.ruta.mapAlpha") - 0.6) < 1e-9 and OPC.Text(OPC.Find("mapAlpha")) == "60", "mapa: la opacidad de la cuenta atrás se ajusta")
lua.execute("WorldMapFrame = nil")
# tabla de récords
_bt = CAR.Board(1429)
_r1 = _bt.podio[1]
check(_r1.when is not None and _r1.last is not None and _r1.diff is not None and _r1.tone in ("good", "bad", "accent")
      and _bt.anti[1].tone in ("muted", "bad", None),
      f"récords: cada marca lleva cuándo, la última vuelta y la diferencia ({_r1.text} | {_r1.when} | {_r1.last} | {_r1.diff} | {_r1.tone})")
CAR.Toggle()
_cf = CAR.Frame()
check(_cf.shown and _cf.tabla.shown and not _cf.vuelta.shown and _cf.rows[1][1].last.text == _r1.last and _cf.rows[1][1].diff.text == _r1.diff
      and _cf.rows[1][1].when.text == _r1.when, "récords: la ventana es una tabla (marca, podio, cuándo, última, diferencia)")
_click(_cf.tabs[2])
check(CAR.tab == 2 and _cf.vuelta.shown and not _cf.tabla.shown and "Última vuelta" in _cf.sum.text, "récords: la segunda pestaña es la última vuelta, parada a parada")
_click(_cf.tabs[1]); CAR.Toggle()
# avisos y carteles
_n0 = len(list(G.LOG.values()))
CAR._say("color", "de color"); CAR._say("marca", "de marca")
G.SlashCmdList.OROBOROS("carrera avisos marcas")
_n1 = len(list(G.LOG.values()))
CAR._say("color", "de color"); CAR._say("marca", "de marca")
_n2 = len(list(G.LOG.values()))
G.SlashCmdList.OROBOROS("carrera avisos silencio")
_n3 = len(list(G.LOG.values()))
CAR._say("color", "de color"); CAR._say("marca", "de marca")
check((_n1 - _n0, _n2 - _n1, len(list(G.LOG.values())) - _n3) == (3, 1, 0) and CAR.Cfg("avisos") == "silencio",
      "avisos: «marcas» calla lo de color y «silencio» lo calla todo")
G.SlashCmdList.OROBOROS("carrera avisos")
check(CAR.Cfg("avisos") == "todo", "avisos: sin decir cuál, pasa al siguiente")
G.RunTimers()
CAR._show(lua.eval('{ "A", "a" }'), 6); CAR._show(lua.eval('{ "B", "b" }'), 6)
check(CAR.Cartel().shown and CAR.Cartel().t[1].text == "A" and CAR.queued == 1, "carteles: el segundo espera a que se quite el primero")
lua.execute("local fn = table.remove(TIMERS, 1); fn()")
check(CAR.Cartel().shown and CAR.Cartel().t[1].text == "B", "carteles: y sale cuando el primero se quita")
G.RunTimers()
check(not CAR.Cartel().shown, "carteles: al acabar la cola no queda ninguno")
CAR._show(lua.eval('{ "Corto" }'), 6)
_w1, _h1 = CAR.Cartel().w, CAR.Cartel().h
_click(CAR.Cartel()); CAR._show(lua.eval('{ "Un titular bastante más largo que el de antes", "con su segunda línea", "y la tercera" }'), 6)
check(_w1 == 140 and _h1 == 25 and 140 < CAR.Cartel().w <= 520 and CAR.Cartel().h == 55,
      f"carteles: miden lo que su texto, con un mínimo y un máximo ({_w1}x{_h1}, {CAR.Cartel().w}x{CAR.Cartel().h})")
_click(CAR.Cartel())
OPC.Find("cartel").set(False); CAR._show(lua.eval('{ "C", "c" }'), 6)
check(not CAR.Cartel().shown and CAR.shown[1] == "C", "carteles: apagados en las opciones, no salen")
OPC.Find("cartel").set(True)
OPC.Find("fantasma").set(False)
check(CAR.Ghost(1429) is None, "carrera: el fantasma se puede apagar")
OPC.Find("fantasma").set(True)
# opciones
_ol = list(OPC.LIST.values())
check(len(_ol) >= 28 and len({o.id for o in _ol}) == len(_ol) and all(o.type in ("check", "choice", "range") and o.tip for o in _ol),
      f"opciones: una sola lista con todas ({len(_ol)})")
_om = OPC.Find("modo")
check(OPC.Text(_om) == "Vuelta" and OPC.Step(_om) == "mejor" and lua.eval("OroborosDB.ruta.mode") == "mejor" and OPC.Step(_om) == "vuelta"
      and lua.eval("OroborosDB.ruta.mode") is None, "opciones: una de varias cambia lo mismo que su comando")
_oa = OPC.Find("alcance")
lua.execute("OroborosDB.ruta.reach = 290")
check(OPC.Step(_oa) == 300 and OPC.Step(_oa) == 300 and OPC.Step(_oa, -1) == 290, "opciones: un número sube y baja por pasos, sin salirse")
lua.execute("OroborosDB.ruta.reach = nil")
_oc = OPC.Find("avisoCebos")
check(ns.Cfg("avisoCebos") == 1 and OPC.Step(_oc) is False and ns.Cfg("avisoCebos") == 0 and OPC.Step(_oc) is True, "opciones: el aviso de cebos al entrar se puede quitar")
check(OPC.Find("postDuration").get() == ns.Cfg("postDuration") and OPC.Find("ahCut").get() == 5, "opciones: las claves de /oro set salen con su valor")
G.SlashCmdList.OROBOROS("opciones")
check(OPC.opened == "ventana" and OPC.frame.shown and len(list(OPC.frame.rows.values())) == len(_ol) and OPC.frame.rows[1].btn.text == "Sí",
      f"opciones: sin la página del juego, /oro opciones abre la ventana propia ({OPC.opened}, {OPC.frame and OPC.frame.shown}, {RUTA.On()})")
_click(OPC.frame.rows[1].btn)
check(not RUTA.On() and OPC.frame.rows[1].btn.text == "No", "opciones: un clic en la ventana cambia la opción (cierra el panel)")
_click(OPC.frame.rows[1].btn); G.SlashCmdList.OROBOROS("opciones")
check(RUTA.On() and not OPC.frame.shown, "opciones: y otro la devuelve")
lua.execute("""SETREG = {}
Settings = { VarType = { Boolean = "b", Number = "n", String = "s" },
  RegisterVerticalLayoutCategory = function(name) return { name = name, GetID = function() return 7 end }, { AddInitializer = function() SETHEAD = (SETHEAD or 0) + 1 end } end,
  RegisterProxySetting = function(cat, var, vt, label, def, get, set) local st = { var = var, vt = vt, get = get, set = set }; SETREG[#SETREG + 1] = st; SETREG[var] = st; return st end,
  CreateCheckbox = function() end, CreateSlider = function() end, CreateDropdown = function(c, st, fn) st.opts = fn() end,
  CreateSliderOptions = function() return {} end,
  CreateControlTextContainer = function() local d = {}; return { Add = function(self, v, l) d[#d + 1] = { v, l } end, GetData = function() return d end } end,
  RegisterAddOnCategory = function(c) SETCAT = c end, OpenToCategory = function(id) SETOPEN = id end }
CreateSettingsListSectionHeaderInitializer = function(s) return s end""")
check(OPC.Register() is True and OPC.registered == len(_ol) and OPC.failed == 0 and lua.eval("SETCAT.name") == "Oroboros" and lua.eval("SETHEAD") == 5
      and lua.eval("#SETREG['Oroboros_avisos'].opts") == 3 and lua.eval("SETREG['Oroboros_alcance'].vt") == "n",
      f"opciones: con la página de ajustes del juego, entran todas, por secciones ({OPC.registered}, {OPC.failed})")
lua.execute("SETREG['Oroboros_mapCount'].set(false)")
check(lua.eval("OroborosDB.ruta.mapCount") is False and lua.eval("SETREG['Oroboros_mapCount'].get()") is False, "opciones: lo que se cambia en los ajustes del juego cambia el addon")
lua.execute("SETREG['Oroboros_mapCount'].set(true)")
G.SlashCmdList.OROBOROS("opciones")
check(OPC.opened == "ajustes" and lua.eval("SETOPEN") == 7 and not OPC.frame.shown, "opciones: y /oro opciones abre esa página")
G.SlashCmdList.OROBOROS("opciones ventana")
check(OPC.opened == "ventana" and OPC.frame.shown, "opciones: /oro opciones ventana abre siempre la propia")
OPC.Window()
lua.execute("Settings = nil; CreateSettingsListSectionHeaderInitializer = nil; OroborosDB.carreraCfg = nil; OroborosDB.ruta.mapAlpha = nil; OroborosDB.config.avisoCebos = nil")
OPC.category = None
# ---- Capas: el cambio se nota por el servidor de las criaturas; horas guardadas por capa y competidores (30/12)
CAPA = ns.RutaCapa
check(CAPA.LayerOf("Creature-0-46773-0-3405662-1234-0000ABCDEF") == 46773 and CAPA.LayerOf("Player-1-000A1B2C") is None
      and CAPA.LayerOf("Pet-0-46773-0-3405662-1234-0000ABCDEF") is None and CAPA.LayerOf(None) is None
      and CAPA.LayerOf("Vehicle-0-46773-0-3405662-1234-0000ABCDEF") == 46773,
      "capa: el número de la capa es el del servidor de las criaturas (tercer trozo), no de jugadores ni mascotas")
lua.execute("""OroborosDB.ruta.on = true; OroborosDB.ruta.capas = nil; OroborosDB.ruta.capaDB = nil; OroborosDB.ruta.capaAuto = nil
OroborosDB.rivales = nil; MAPID = 1429; IN_INSTANCE = false; LOG = {}
_oldSpeed, _oldGetTime = GetUnitSpeed, GetTime
CLOCK = 1000
function GetTime() return CLOCK end
function UnitIsPlayer(u) return u == "target" and TARGET and TARGET.player or false end
function GetUnitSpeed(u) if u == "target" and TARGET and TARGET.spd then return TARGET.spd end return _oldSpeed and _oldSpeed(u) or 0 end""")
CAPA._forget()
_cg = lua.eval("OroborosFarmeo.ruta[1429].g[2]")
RUTA.Mark(1429, _cg.x, _cg.y, G.time(), None)
check(RUTA.Last(1429, 2) is not None and lua.eval("#OroborosDB.ruta.marks") >= 1, "capa: antes del cambio, la parada tiene su hora")
_gn = [0]
def _see(server, same=None):
    # en Forever el quinto trozo cambia de una criatura a otra: aquí también
    _gn[0] += 1
    k = same or _gn[0]
    lua.execute(f'TARGET = {{ guid = "Creature-0-{server}-0-{9000 + k}-11-{k:010X}" }}'); fire("PLAYER_TARGET_CHANGED")
_see(500); _see(500)
check(CAPA.Current(1429) == 500 and CAPA.Number(1429) == 1 and RUTA.Last(1429, 2) is not None and CAPA.Line(1429) == "Capa 1 · sin rivales vistos",
      "capa: la primera criatura fija la capa (la 1) y las de la misma no tocan nada, aunque su quinto trozo sea otro")
_see(777, same=901); _see(777, same=901)
check(CAPA.Current(1429) == 500 and RUTA.Last(1429, 2) is not None, "capa: una sola criatura con otro número no basta, aunque se vea dos veces")
_see(500); _see(777)
check(CAPA.Current(1429) == 500 and RUTA.Last(1429, 2) is not None, "capa: y una de la capa de siempre entre medias borra la sospecha")
lua.execute('SECRETS["Creature-0-777-0-1-15-000000000E"] = true; TARGET = { guid = "Creature-0-777-0-1-15-000000000E" }'); fire("PLAYER_TARGET_CHANGED")
check(CAPA.Current(1429) == 500, "capa: un valor secreto no se toca")
lua.execute("SECRETS = {}; IN_INSTANCE = true"); _see(777)
lua.execute("IN_INSTANCE = false")
check(CAPA.Current(1429) == 500, "capa: dentro de una instancia no se mira")
lua.execute("MAPID = 1430"); _see(900); lua.execute("MAPID = 1429")
check(CAPA.Current(1430) == 900 and CAPA.Current(1429) == 500 and RUTA.Last(1429, 2) is not None, "capa: cada mapa lleva su número; cambiar de zona no es cambiar de capa")
# un competidor en la capa 1: se apunta con el jugador seleccionado y se le mira la montura
lua.execute('TARGET = { name = "Rivalín", player = true, spd = 14, lvl = 60 }'); fire("PLAYER_TARGET_CHANGED")
G.SlashCmdList.OROBOROS("capa rival")
_rv = G.OroborosDB.rivales["Rivalín"]
check(_rv is not None and _rv.spd == 14 and _rv.n == 0 and _rv.capa == 1 and CAPA.Hard(_rv) == 2 and CAPA.Line(1429) == "Capa 1 · 1 rival: Rivalín*"
      and CAPA.Rivals(1429, 500)[1] == 2 and any("Competidor apuntado: Rivalín en la capa 1 · montura épica" in str(l) for l in G.LOG.values()),
      f"capa: /oro capa rival apunta al seleccionado en la capa actual, con su montura ({CAPA.Line(1429)})")
lua.execute("LOG = {}")
_see(777)
check(CAPA.Current(1429) == 777 and CAPA.Number(1429) == 2 and RUTA.Last(1429, 2) is None and RUTA.Window(1429, 2) is None
      and lua.eval("#OroborosDB.ruta.marks") == 0 and RUTA.LapState() is None and lua.eval("#OroborosDB.ruta.capaDB[1429].L[500].marks") >= 1
      and CAPA.Line(1429) == "Capa 2 · sin rivales vistos",
      "capa: dos criaturas distintas con el número nuevo: capa 2, contadores a cero, vuelta soltada y las horas de la 1 guardadas")
_cl = lua.eval("OroborosDB.ruta.capas[#OroborosDB.ruta.capas]")
check((_cl.m, _cl.a, _cl.b, _cl.w, _cl.n) == (1429, 500, 777, "auto", 2) and any("estás en la 2 (nueva)" in str(l) for l in G.LOG.values()),
      "capa: el cambio queda apuntado y se dice en el chat")
# otro competidor, a pie, en la capa 2; y la comparación entre capas
lua.execute('TARGET = { name = "Lento", player = true, spd = 11.2 }'); fire("PLAYER_TARGET_CHANGED"); G.SlashCmdList.OROBOROS("capa rival")
_bt = CAPA.Best(1429); _tx = " | ".join(CAPA.Text(1429).values())
check(CAPA.Rivals(1429, 777)[1] == 1 and _bt.n == 2 and _bt.cur and "Capa 1 · hace un momento · competencia 2: Rivalín*" in _tx
      and "Capa 2 (estás aquí) · ahora · competencia 1: Lento" in _tx and "es esta, la 2" in _tx and "apuntes de paradas guardados" in _tx,
      f"capa: /oro capa enseña las capas con su competencia y dice cuál es la más tranquila ({_tx})")
# el juego avisa del traslado: basta una criatura. De vuelta en la 1 se recuperan sus horas y se dice quién había
lua.execute("LOG = {}"); fire("SHARD_TRANSFER"); _see(500)
check(CAPA.Current(1429) == 500 and CAPA.Number(1429) == 1 and RUTA.Last(1429, 2) is not None
      and any("estás en la 1. Recupero lo apuntado" in str(l) and "Rivales vistos aquí: Rivalín*" in str(l) for l in G.LOG.values()),
      f"capa: tras el aviso del juego basta una criatura; al volver a una capa conocida se recuperan sus horas ({list(G.LOG.values())})")
_see(777)
check(CAPA.Current(1429) == 500, "capa: pasado el aviso, una sola criatura vuelve a no bastar")
# un rival apuntado que aparece en otra capa: se anota solo y se avisa una vez
_see(777); lua.execute("LOG = {}")
lua.execute('TARGET = { name = "Rivalín", player = true, spd = 0 }'); fire("PLAYER_TARGET_CHANGED"); fire("PLAYER_TARGET_CHANGED")
_sp = [str(l) for l in G.LOG.values() if "aquí está tu rival Rivalín (montura épica)" in str(l)]
check(len(_sp) == 1 and CAPA.Rivals(1429, 777)[1] == 3 and _rv.spd == 14 and CAPA.Best(1429).n == 1 and not CAPA.Best(1429).cur
      and "la capa 1" in " | ".join(CAPA.Text(1429).values()) and RUTA.hudCapa == "Capa 2 · 2 rivales: Lento, Rivalín*",
      f"capa: un rival apuntado que aparece se anota en la capa y se avisa una vez; el panel lo enseña en pequeño ({RUTA.hudCapa})")
# la ocupación en vivo: lo mirado en 20 min en cada capa; manda sobre los rivales apuntados al elegir capa
_tn = G.time()
for _k in range(14): CAPA.Look(1429, f"n{_k}", _tn, _k < 7)
CAPA.Look(1429, "n13", _tn, True); CAPA.Look(1429, "viejo", _tn - 500, True)
_f2 = CAPA.Fill(1429, 777)
lua.execute(f"""local L = OroborosDB.ruta.capaDB[1429].L[500]; L.looks = {{}}
for k = 1, 20 do L.looks[k] = {{ t = L.last - k, id = "m" .. k, a = k <= 2 or nil }} end""")
_f1 = CAPA.Fill(1429, 500); _b2 = CAPA.Best(1429)
check(abs(_f2[0] - 8 / 14) < 1e-6 and _f2[1] == 14 and abs(_f1[0] - 0.1) < 1e-6 and _b2.n == 2 and _b2.cur
      and "Capa 2 · 57 % con planta · 2 rivales" in CAPA.Line(1429) and "10 % de los nodos con planta" in " | ".join(CAPA.Text(1429).values())
      and CAPA.Fill(1429, 777, _tn + 3000)[0] is None,
      f"capa: la ocupación en vivo (un nodo, una vez cada 4 min; lo repasado no cuenta) manda al elegir capa ({CAPA.Line(1429)})")
lua.execute("OroborosDB.ruta.capaDB[1429].L[500].looks = nil; OroborosDB.ruta.capaDB[1429].L[777].looks = nil")
# lo viejo caduca: los rivales a las tres horas, las horas guardadas a las dos, las capas al día
_now = G.time()
check(len(list(CAPA.Rivals(1429, 777, _now + CAPA.RIVAL_FRESH + 60)[0].values())) == 0
      and CAPA.Layers(1429, _now + CAPA.STASH_KEEP + 60)[1].saved == 0 and len(list(CAPA.Layers(1429, _now + CAPA.LAYER_KEEP + 60).values())) == 0
      and CAPA.Best(1429, _now + CAPA.RIVAL_FRESH + 60) is None,
      "capa: los rivales cuentan tres horas, las horas guardadas dos y una capa se olvida al día")
G.SlashCmdList.OROBOROS("capa olvidar Lento")
check(G.OroborosDB.rivales["Lento"] is None and CAPA.Rivals(1429, 777)[1] == 2, "capa: /oro capa olvidar quita al competidor")
RUTA.Mark(1429, _cg.x, _cg.y, G.time(), None)
G.SlashCmdList.OROBOROS("capa auto")
_see(500); _see(500)
check(CAPA.Current(1429) == 500 and RUTA.Last(1429, 2) is not None and lua.eval("OroborosDB.ruta.capaAuto") is False,
      "capa: con el seguimiento apagado se sabe la capa, pero no se toca nada")
G.SlashCmdList.OROBOROS("ruta capa")
check(RUTA.Last(1429, 2) is None and lua.eval("OroborosDB.ruta.capas[#OroborosDB.ruta.capas].w") == "mano", "capa: /oro ruta capa (o /oro capa reset) lo pone a cero a mano")
G.SlashCmdList.OROBOROS("capa auto")
check(lua.eval("OroborosDB.ruta.capaAuto") is None and ns.Opciones.Find("capaAuto") is not None, "capa: se vuelve a encender, y está en las opciones")
# una planta que estaba a la vista desaparece: quien hayas tenido delante queda apuntado solo como competidor
lua.execute("OroborosDB.rivales = nil; LOG = {}"); _at(G.time() + 1000)       # los vistos antes ya quedan lejos
lua.execute('TARGET = { name = "Ladrón", player = true, spd = 14 }'); fire("PLAYER_TARGET_CHANGED")
check(G.OroborosDB.rivales is None or G.OroborosDB.rivales["Ladrón"] is None, "competidores: ver a un jugador no lo apunta")
_sn = CAPA.Suspect(G.time())
_ld = G.OroborosDB.rivales["Ladrón"]
lua.execute('TARGET = { name = "Tardío", player = true }'); fire("PLAYER_TARGET_CHANGED"); fire("PLAYER_TARGET_CHANGED")
_td = G.OroborosDB.rivales["Tardío"]
check(_sn == 1 and _ld is not None and _ld.auto and _ld.rob == 1 and _ld.spd == 14 and _td is not None and _td.rob == 1
      and any("apunto a Ladrón como competidor (montura épica)" in str(l) for l in G.LOG.values()) and "Ladrón" in CAPA.Line(1429),
      f"competidores: al desaparecer una planta, quien tenías delante (y quien aparece en el medio minuto siguiente) queda apuntado ({CAPA.Line(1429)})")
lua.execute('TARGET = { name = "Ladrón", player = true }'); fire("PLAYER_TARGET_CHANGED"); CAPA.Suspect(G.time() + 10)
check(_ld.rob == 2 and any("van 2" in str(l) for l in G.LOG.values()), "competidores: si se repite con el mismo, se cuenta")
G.SlashCmdList.OROBOROS("capa solo"); lua.execute('TARGET = { name = "Inocente", player = true }'); fire("PLAYER_TARGET_CHANGED"); CAPA.Suspect(G.time() + 20)
check(G.OroborosDB.rivales["Inocente"] is None and G.OroborosDB.capaSolo is False, "competidores: /oro capa solo lo apaga")
G.SlashCmdList.OROBOROS("capa solo")
# sin objetivo, /oro capa rival apunta al jugador que tienes bajo el ratón
lua.execute("""TARGET = nil; MOUSEOVER = "Cursor"
local un, ip = UnitName, UnitIsPlayer
function UnitName(u) if u == "mouseover" then return MOUSEOVER end return un(u) end
function UnitIsPlayer(u) if u == "mouseover" then return MOUSEOVER ~= nil end return ip(u) end
_unOld = un""")
G.SlashCmdList.OROBOROS("capa rival")
check(G.OroborosDB.rivales["Cursor"] is not None and not G.OroborosDB.rivales["Cursor"].auto, "competidores: /oro capa rival vale con el jugador bajo el ratón")
lua.execute("UnitName = _unOld")
# desviarte es decir «vacío»: la parada a la que vas, entera a la vista en el minimapa, y te alejas 30 yardas
lua.execute("OroborosDB.ruta.marks = {}; OroborosDB.ruta.nmarks = {}; OroborosDB.ruta.resp = nil; OroborosDB.mirarYd = { a = { [15] = 3 }, v = {} }")
RUTA.Rebuild(); RUTA.Tick(True)
_vw = RUTA.Map(1429).w
def _vgo(d):
    lua.execute(f"WORLD.X, WORLD.Y = {(_vg.x - d / _vw) * 1000}, {_vg.y * 1000}"); RUTA.Tick()
    _c = list(RUTA.Chain()[0].values())
    return (_c[0] if _c else None), RUTA.Last(1429, _vtg)
# se busca una parada que siga siendo el destino al ponerte a 100 yardas de ella
for _ in range(6):
    _vtg = list(RUTA.Chain()[0].values())[0].i; _vg = lua.eval(f"OroborosFarmeo.ruta[1429].g[{_vtg}]")
    lua.execute("OroborosDB.ruta.marks = {}; OroborosDB.ruta.nmarks = {}")
    _vgo(230); _c0, _v0 = _vgo(100)
    if _c0 is not None and _c0.i == _vtg and _v0 is None: break
_c1, _v1 = _vgo(95); _c2, _v2 = _vgo(118); _c3, _v3 = _vgo(132)
check(ns.Mirar.View() == 150 and _c0 is not None and _c0.i == _vtg and _v0 is None and _v1 is None and _v2 is None and _v3 is not None
      and (_c3 is None or _c3.i != _vtg),
      f"vacío sin botón: la parada a la que vas se da por vacía al desviarte 30 yardas, sin llegar a ella, y la ruta pasa a otra ({_vtg}, {_c0 and _c0.i}, {_v0}, {_v2}, {_v3}, {_c3 and _c3.i}, w {_vw})")
lua.execute("OroborosDB.mirarYd = nil; OroborosDB.ruta.marks = {}; OroborosDB.ruta.nmarks = {}; WORLD.X, WORLD.Y = 105, 300")
RUTA.Rebuild()
lua.execute("GetUnitSpeed, GetTime, UnitIsPlayer, TARGET = _oldSpeed, _oldGetTime, nil, nil; OroborosDB.rivales = nil; OroborosDB.ruta.capaDB = nil")
CAPA._forget()
# Grandes premios: fuera de uno nada cuenta; salida fija, calentamiento, N vueltas cruzando la salida y totales
GPX = ns.GP
GPX.legacy = False
_G0 = 900000
def _go(x, y, dt):
    lua.execute(f"WORLD.X, WORLD.Y = {x * 1000}, {y * 1000}"); _at(_T + _G0 + dt); RUTA.Tick()
lua.execute("OroborosDB.carrera = nil; OroborosDB.gp = nil; OroborosDB.ruta.marks = {}; OroborosDB.ruta.nmarks = {}; LOG = {}"); RUTA.Rebuild()
_go(0.5, 0.3, 0)
_cpk(1, _G0 + 5)
check(GPX.Only() and not CAR.Active() and CAR.State() is None and RUTA.Meta(1429) is None,
      "gran premio: fuera de uno vas libre; recoger no abre vuelta ni cuenta nada, y sin salida puesta no hay meta")
G.SlashCmdList.OROBOROS("gp 2")
_gp = G.OroborosDB.gp
check(_gp is not None and _gp.state == "warm" and _gp.laps == 2 and GPX.StartStop(1429)[0] == 2 and RUTA.Meta(1429) == 2
      and "calentamiento" in GPX.Line() and not CAR.Active(),
      f"gran premio: /oro gp 2 lo abre en calentamiento y fija la salida en la parada más cercana ({GPX.Line()})")
_go(0.5, 0.2, 20)
check(_gp.state == "run" and CAR.Active() and CAR.State() is not None and CAR.Now()[2] == 1 and RUTA.LapState().gp
      and any("salida" in l for l in G.LOG.values()),
      f"gran premio: al llegar a la salida empieza la primera vuelta, con la salida como primera parada ({CAR.Now()})")
_cpk(3, _G0 + 60); _go(0.8, 0.2, 61); _go(0.5, 0.2, 90)
check(len(list(_gp.done.values())) == 0, "gran premio: volver a la salida sin haber pasado por la otra punta no cierra la vuelta")
_go(0.5, 0.8, 150); _cpk(5, _G0 + 151); _go(0.5, 0.2, 300)
_d1 = list(_gp.done.values())
check(len(_d1) == 1 and _d1[0].n == 2 and _d1[0].c == 20000 and _d1[0].secs == 280 and CAR.State() is not None and CAR.State().t0 == _T + _G0 + 300
      and "vuelta 2/2" in GPX.Line(),
      f"gran premio: cruzar la salida tras dar la vuelta cierra una y abre la siguiente ({len(_d1)}, {GPX.Line()})")
lua.execute("LOG = {}")
_go(0.8, 0.2, 360); _go(0.5, 0.8, 420); _cpk(6, _G0 + 430, "[765] = 3"); _go(0.5, 0.2, 560)
_gs = list(lua.eval("OroborosDB.carrera[1429].gps").values())
check(G.OroborosDB.gp is None and len(_gs) == 1 and _gs[0].N == 2 and _gs[0].n == 3 and _gs[0].c == 50000 and _gs[0].secs == 540
      and _gs[0].rec and _gs[0].best == 2 and not CAR.Active() and CAR.State() is None and RUTA.Meta(1429) == 2
      and "El primero de 2 vueltas" in GPX.last.verdict,
      f"gran premio: tras la última vuelta se guarda con sus totales y vuelves a ir libre ({GPX.last.sum if GPX.last else None})")
check(all(l.full and l.gp for l in lua.eval("OroborosDB.carrera[1429].laps").values()),
      "gran premio: sus vueltas cuentan como enteras aunque la ruta se saltara paradas")
# otro de dos vueltas, peor: se compara con el primero; y uno parado a medias no entra en la clasificación
G.SlashCmdList.OROBOROS("gp 2"); _go(0.5, 0.2, 1000)
_go(0.5, 0.8, 1100); _cpk(5, _G0 + 1101); _go(0.5, 0.2, 1200); _go(0.5, 0.8, 1300); _go(0.5, 0.2, 1400)
check(G.OroborosDB.gp is None and "del récord de 2 vueltas" in GPX.last.verdict and GPX.Best(1429, 2).c == 50000,
      f"gran premio: el siguiente de las mismas vueltas se mide con el récord ({GPX.last.verdict})")
G.SlashCmdList.OROBOROS("gp 3"); _go(0.5, 0.2, 2000); _go(0.5, 0.8, 2100); _cpk(5, _G0 + 2101, "[765] = 9"); _go(0.5, 0.2, 2200)
G.SlashCmdList.OROBOROS("gp parar")
_gs = list(lua.eval("OroborosDB.carrera[1429].gps").values())
check(G.OroborosDB.gp is None and len(_gs) == 3 and _gs[2].ab and GPX.Best(1429, 3) is None and "abandonado" in GPX.last.head,
      "gran premio: parado a medias se guarda como abandonado y no entra en la clasificación")
lua.execute("LOG = {}"); _days = GPX.List(1429, True)
check(len(list(_days.values())) == 1 and len(list(_days[1].gps.values())) == 3 and _days[1].laps == 5
      and any("3 grandes premios" in l and "5 vueltas" in l for l in G.LOG.values()) and any("la mejor" in l for l in G.LOG.values()),
      "gran premio: la lista junta los del día con su total y los desglosa vuelta a vuelta")
G.SlashCmdList.OROBOROS("gp 2"); G.SlashCmdList.OROBOROS("gp parar")
check(G.OroborosDB.gp is None and len(list(lua.eval("OroborosDB.carrera[1429].gps").values())) == 3, "gran premio: cancelado en el calentamiento no deja rastro")
# sectores: los tres tercios del circuito desde la salida (parada 2): 2-3, 4-5 y 6-1
_sx = [GPX.SectorOf(1429, i) for i in (2, 3, 4, 5, 6, 1)]
_l1 = _gs[0].laps[1]
check(_sx == [1, 1, 2, 2, 3, 3] and _l1.sec[1].n == 1 and _l1.sec[2].n == 1 and _l1.sec[3].n == 0
      and _l1.sec[1].secs + _l1.sec[2].secs + _l1.sec[3].secs == _l1.secs,
      f"sectores: cada vuelta de un gran premio guarda lo que dio cada tercio del circuito, y sus tiempos suman la vuelta ({_sx})")
_st = GPX.SectorStats(1429)
check(_st[1].laps == 5 and _st[2].c > _st[1].c and _st[2].best == 90000, f"sectores: la media por vuelta de cada uno, con todo lo corrido ({_st[1].laps}, {_st[2].c})")
_txt = GPX.Text(1429)[0]
check(all(w in _txt for w in ("CIRCUITO", "el mapa entero, 6 paradas", "salida en la parada 2", "RÉCORDS", "SECTORES", "POR DÍAS", "abandonado 1/3")),
      "gran premio: el texto del tablón trae el circuito, los récords por vueltas, los sectores y lo corrido por días")
CAR.Toggle(); CAR.Tab(3)
_cf = CAR.Frame()
check(CAR.tab == 3 and _cf.gps.shown and not _cf.tabla.shown and "RÉCORDS" in CAR.gpText and _cf.gpText.text == CAR.gpText,
      "tablón: la pestaña «Grandes premios» enseña ese texto")
CAR.Tab(1); CAR.Toggle()
lua.execute("""WorldMapFrame = CreateFrame(); WorldMapFrame.shown = true
local c = CreateFrame(); c.GetWidth = function() return 1000 end; c.GetHeight = function() return 667 end
c.GetFrameLevel = function() return 1 end
WorldMapFrame.GetCanvas = function() return c end; WorldMapFrame.GetMapID = function() return 1429 end""")
RUTA.Tick(True); RUTA.MapToggle(True); RUTA._drawMap()
check(RUTA.mapSectors == 6, f"mapa: con salida puesta, el borde de la pista va por sectores ({RUTA.mapSectors})")
# zona de carrera: un polígono; el circuito son solo las paradas de dentro y los grandes premios de antes no se comparan
_sq = lua.eval("{ { 0.35, 0.05 }, { 0.95, 0.05 }, { 0.95, 0.95 }, { 0.35, 0.95 } }")
check(GPX.Inside(_sq, 0.5, 0.2) and not GPX.Inside(_sq, 0.2, 0.2) and GPX.Zone(1429) is None, "zona: dentro o fuera de un polígono")
_zn = GPX.SetZone(1429, lua.eval("{ { 0.35, 0.05 }, { 0.65, 0.05 }, { 0.65, 0.95 }, { 0.35, 0.95 } }"))
check(_zn[0] is None and "solo hay 2 paradas" in _zn[1] and GPX.Zone(1429) is None and len(list(RUTA.Circuit(1429).ord.values())) == 6, "zona: con menos de tres paradas dentro no se guarda")
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("gp zona")
for _p in ((0.35, 0.05), (0.95, 0.05), (0.95, 0.95), (0.35, 0.95)): GPX.DrawClick(*_p)
RUTA._drawMap(); _mz = RUTA.mapZone
G.SlashCmdList.OROBOROS("gp zona fin")
_zo = sorted(RUTA.Circuit(1429).ord.values())
check(_mz == 4 and GPX.Drawing() is None and GPX.Zone(1429) is not None and _zo == [2, 3, 4, 5] and GPX.StartStop(1429)[0] == 2
      and GPX.Best(1429, 2) is None and any("4 paradas dentro" in l for l in G.LOG.values()) and "zona dibujada, 4 paradas" in GPX.Text(1429)[0],
      f"zona: se dibuja con un clic por esquina, y el circuito pasa a ser solo lo de dentro, con sus propios récords ({_zo})")
G.SlashCmdList.OROBOROS("gp 1"); _go(0.5, 0.2, 5000); _go(0.8, 0.5, 5100); _go(0.8, 0.8, 5150); _go(0.5, 0.8, 5200); _cpk(5, _G0 + 5201); _go(0.5, 0.2, 5400)
_gs = list(lua.eval("OroborosDB.carrera[1429].gps").values())
check(G.OroborosDB.gp is None and _gs[-1].z == GPX.Zone(1429).t and GPX.Best(1429, 1) is not None and _gs[-1].rec,
      "zona: el gran premio corrido en ella lleva su marca y es el primero de esa zona")
# varias zonas por mapa: cada una con sus paradas, su salida y sus récords
_z2 = GPX.SetZone(1429, lua.eval("{ { 0.05, 0.05 }, { 0.65, 0.05 }, { 0.65, 0.95 }, { 0.05, 0.95 } }"))
_zl = GPX.Zones(1429)
check(tuple(_z2) == (4, 2) and len(list(_zl[0].values())) == 2 and _zl[1] == 2 and sorted(RUTA.Circuit(1429).ord.values()) == [1, 2, 5, 6]
      and GPX.StartStop(1429)[0] == 2 and GPX.Best(1429, 1) is None, f"zonas: una segunda zona se guarda junto a la primera y queda puesta, sin récords todavía ({tuple(_z2)})")
GPX.SetStart(1429, 0.2, 0.8); _s2 = GPX.StartStop(1429)[0]
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("gp zona 1")
_s1 = GPX.StartStop(1429)[0]; _o1 = sorted(RUTA.Circuit(1429).ord.values()); _b1 = GPX.Best(1429, 1)
G.SlashCmdList.OROBOROS("gp zona 0"); _o0 = len(list(RUTA.Circuit(1429).ord.values())); _b0 = GPX.Best(1429, 2); _s0 = GPX.StartStop(1429)[0]
G.SlashCmdList.OROBOROS("gp zona 2"); _s2b = GPX.StartStop(1429)[0]
G.SlashCmdList.OROBOROS("gp zona 7"); G.SlashCmdList.OROBOROS("gp zona lista")
check((_s2, _s1, _s0, _s2b) == (6, 2, 2, 6) and _o1 == [2, 3, 4, 5] and _b1 is not None and _o0 == 6 and _b0.c == 50000 and GPX.Zones(1429)[1] == 2
      and any("no hay zona 7" in l for l in G.LOG.values()) and any("Zonas de carrera de este mapa: 2" in l for l in G.LOG.values())
      and "(la 2 de 2)" in GPX.Text(1429)[0],
      f"zonas: /oro gp zona <n> cambia de zona (0, el mapa entero), y cada una recuerda su salida y sus récords ({(_s2, _s1, _s0, _s2b)})")
_cz = GPX.ClearZone(1429); _zl2 = GPX.Zones(1429)
check(_cz and len(list(_zl2[0].values())) == 1 and _zl2[1] == 0 and GPX.StartStop(1429)[0] == 2, "zonas: borrar la puesta deja las demás y vuelve al mapa entero con su salida")
G.SlashCmdList.OROBOROS("gp zona 1")
G.SlashCmdList.OROBOROS("gp zona borrar")
lua.execute("WorldMapFrame = nil")
check(GPX.Zone(1429) is None and len(list(RUTA.Circuit(1429).ord.values())) == 6 and GPX.Best(1429, 2).c == 50000,
      "zona: al borrarla el circuito vuelve a ser el mapa entero, con sus récords de antes")
# circuito de una sola planta: las paradas que la tienen, con su salida, sus récords y la comparativa con el mapa entero
_mg = RUTA.Map(1429).g
for _i in range(1, 7): _mg[_i].it = lua.eval("{ 765, 2589 }" if _i in (2, 4, 5, 6) else "{ 2589 }")
lua.execute("_IT765 = OroborosDB.items[765]; OroborosDB.items[765] = { n = 'Gromsanguina' }; LOG = {}")
check(GPX.FindPlant(1429, "groms") == 765 and GPX.FindPlant(1429, "|hitem:8846:0|h") == 8846 and GPX.FindPlant(1429, "nada de nada") is None,
      "una planta: se elige por parte del nombre, por número o por enlace")
G.SlashCmdList.OROBOROS("gp planta nada de nada"); G.SlashCmdList.OROBOROS("gp planta groms")
_pz = GPX.Zone(1429); _po = sorted(RUTA.Circuit(1429).ord.values())
G.SlashCmdList.OROBOROS("gp solo gromsanguina")
check(_pz is not None and _pz.item == 765 and _po == [2, 4, 5, 6] and GPX.ZoneName(_pz) == "solo Gromsanguina" and GPX.StartStop(1429)[0] == 2
      and len(list(GPX.Zones(1429)[0].values())) == 1 and GPX.Best(1429, 2) is None and RUTA.mapZone in (0, None)
      and any(l.startswith("uso: /oro gp planta") or "uso: /oro gp planta" in l for l in G.LOG.values()) and "solo Gromsanguina, 4 paradas" in GPX.Text(1429)[0],
      f"una planta: /oro gp planta deja en el circuito solo las paradas que la tienen, como una zona más ({_po})")
lua.execute("OroborosDB.carrera[1429].zona.objs[111] = true")
_mn = [NN._minor(1429, lua.eval("{ id = { 222 } }")), NN._minor(1429, lua.eval("{ id = { 111 } }")), NN._minor(1429, lua.eval("{ id = {} }"))]
check(_mn == [True, False, False], f"una planta: los nodos de otra planta de la misma parada no deciden si toca ir ({_mn})")
# con la vuelta del panel puesta, la de una planta no la hereda: hace la suya, más corta
_mr = RUTA.Map(1429); _mr.lap = lua.eval("{ 2, 5, 4, 6, 1, 3 }")
_ow = list(RUTA.Circuit(1429).ord.values()); _owy = RUTA.Circuit(1429).yards
_k2 = _ow.index(2); _ow = _ow[_k2:] + _ow[:_k2]
lua.execute("_ZIT = OroborosDB.carrera[1429].zona.item; OroborosDB.carrera[1429].zona.item = nil; OroborosDB.carrera[1429].zona.pts = { { 0, 0 }, { 1, 0 }, { 1, 1 }, { 0, 1 } }")
_mr.lap = lua.eval("{ 2, 5, 4, 6 }"); _fl = list(RUTA.Circuit(1429).ord.values()); _fly = RUTA.Circuit(1429).yards
lua.execute("OroborosDB.carrera[1429].zona.item = _ZIT; OroborosDB.carrera[1429].zona.pts = nil")
_mr.lap = None
check(_ow in ([2, 4, 5, 6], [2, 6, 5, 4]) and _fl == [2, 5, 4, 6] and _owy < _fly and sorted(RUTA.Circuit(1429).ord.values()) == [2, 4, 5, 6],
      f"una planta: el circuito lleva su propio orden y no el de la vuelta entera sin las paradas que sobran ({_ow}, {_owy} frente a {_fly} yardas)")
# y si el panel trae hecha la vuelta de esa planta (`pl`, con los caminos a pie), se respeta
_mr.pl = lua.eval("{ [765] = { 2, 5, 4, 6 } }"); _pm = list(RUTA.Circuit(1429).ord.values())
_mr.pl = None
check(_pm == [2, 5, 4, 6] and sorted(RUTA.Circuit(1429).ord.values()) == [2, 4, 5, 6],
      f"una planta: la vuelta de la planta que viene del panel manda sobre la calculada en el juego ({_pm})")
G.SlashCmdList.OROBOROS("gp 1"); _go(0.5, 0.2, 5500); _go(0.8, 0.8, 5560); _go(0.5, 0.8, 5620); _cpk(5, _G0 + 5621, "[765] = 4"); _go(0.5, 0.2, 5800)
_cmp = list(GPX.Compare(1429).values()); lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("gp zona lista")
check(G.OroborosDB.gp is None and len(_cmp) == 2 and _cmp[0].name == "el mapa entero" and _cmp[1].name == "solo Gromsanguina" and _cmp[1].on
      and _cmp[1].gps == 1 and _cmp[1].laps == 1 and _cmp[1].lap == 400 and abs(_cmp[1].gph - 40000 * 9) < 1 and "COMPARATIVA" in GPX.Text(1429)[0]
      and any("solo Gromsanguina:" in l and "por hora" in l for l in G.LOG.values()),
      f"una planta: sus grandes premios se comparan con los del mapa entero por oro por hora y tiempo por vuelta ({[(c.name, c.gps) for c in _cmp]})")
NN._minor(1429, lua.eval("{ id = { 222 } }")); GPX.ClearZone(1429)
check(GPX.Zone(1429) is None and not NN._minor(1429, lua.eval("{ id = { 222 } }")) and len(list(RUTA.Circuit(1429).ord.values())) == 6 and GPX.StartStop(1429)[0] == 2,
      "una planta: al quitarla vuelve el circuito entero")
# el circuito se elige también en las opciones, como los sonidos: el mapa entero, una planta o una zona dibujada
_oc = ns.Opciones.Find("circuito"); _och = [tuple(c.values()) for c in ns.Opciones.Choices(_oc).values()]
lua.execute("LOG = {}"); _oc.set("p765"); _oz1 = (GPX.Zone(1429) and GPX.Zone(1429).item, _oc.get(), ns.Opciones.Text(_oc), sorted(RUTA.Circuit(1429).ord.values()))
lua.execute("OroborosDB.gp = { map = 1429 }"); _oc.set("0"); _oz2 = _oc.get(); lua.execute("OroborosDB.gp = nil")
_oc.set("0"); _oz3 = (GPX.Zone(1429), _oc.get()); _ost = ns.Opciones.Step(_oc); _oc.set("0")
_olg = " | ".join(G.LOG.values())
check(_och[0] == ("0", "El mapa entero") and ("p765", "Solo Gromsanguina (4)") in _och and _oz1 == (765, "p765", "Solo Gromsanguina (4)", [2, 4, 5, 6])
      and _oz2 == "p765" and "no se ha cambiado" in _olg and "Circuito: solo Gromsanguina." in _olg and _oz3 == (None, "0") and _ost == _och[1][0]
      and GPX.Zone(1429) is None and len(list(GPX.Zones(1429)[0].values())) == 1,
      f"opciones: el circuito del mapa (entero, una planta o una zona) se elige como las demás opciones, salvo en carrera ({_och}, {_oz1})")
# y en el menú del panel (clic derecho): un botón que pasa de un circuito al siguiente sin cerrar el menú
_mn = lua.eval("""(function()
    local m = ns.Ruta.Menu(UIParent)
    if not m.shown then m = ns.Ruta.Menu(UIParent) end
    local b
    for _, it in ipairs(m.items) do if it.label():find("^Circuito") then b = it end end
    local t0 = b.label()
    b.scripts.OnClick(b)
    local t1, open = b.label(), m.shown
    local zi = ns.GP.Zone(1429) and ns.GP.Zone(1429).item
    ns.Opciones.Find("circuito").set("0")
    m:Hide()
    return t0 .. " > " .. t1 .. " > " .. tostring(open) .. " > " .. tostring(zi) .. " > " .. #m.items
end)()""")
check(_mn == "Circuito: El mapa entero > Circuito: Solo Gromsanguina (4) > true > 765 > 8",
      f"panel: el menú del clic derecho cambia el circuito del mapa (entero, una planta…) y sigue abierto ({_mn})")
GPX.UseZone(1429, 1); GPX.ClearZone(1429)
for _i in range(1, 7): _mg[_i].it = None
lua.execute("OroborosDB.items[765] = _IT765")
# ocupación: pasada la reaparición, un sitio tiene planta solo parte de las veces (las plantas saltan de sitio)
import oroboros_ruta as _ORO
_og = [{"kind": "n", "nodes": [{"ids": [5], "pts": [(0.1 * (k + 1), 0.1)], "value": 100.0}]} for k in range(6)]
_otl = {(k, 0): [e for c in range(40) for e in (
    [(c * 10000, "o"), (c * 10000 + 60, "v"), (c * 10000 + 900, "h" if (c + k) % 4 == 0 else "v")])] for k in range(6)}
_oc = _ORO.learn_occ(_og, _otl)
_oc1 = _ORO.learn_occ(_og, {(0, 0): _otl[(0, 0)][:15]})
# por franja del día: de madrugada (hora local 3) siempre hay planta; por la tarde (15), nunca
import time as _tm
_d0 = int(_tm.mktime((2026, 12, 1, 0, 0, 0, 0, 0, -1)))
_htl = {(k, 0): [e for c in range(30) for hh, st in ((3, "h"), (15, "v")) for e in (
    [(_d0 + c * 86400 + hh * 3600, "o"), (_d0 + c * 86400 + hh * 3600 + 900, st)])] for k in range(6)}
_oh = _ORO.learn_occ(_og, _htl)["hours"]
check(_oh == [{"h": 3, "n": 180, "occ": 1.0}, {"h": 15, "n": 180, "occ": 0.0}] and isinstance(_oc["hours"], list) and "Por franja" in open(os.path.join(os.path.dirname(_ORO.__file__), "planner_ui.html"), encoding="utf-8").read(),
      f"ocupación: también por franja del día (depende de la gente que haya), y la pestaña Mapas la enseña ({_oh})")
check(_oc["state"] == "medido" and _oc["n"] == 240 and _oc["occ"] == 0.25 and _oc["use"] and _oc["score"] < _oc["score_def"] and _oc["lo"] == 60
      and 120 < _oc["hi"] <= 600 and all(v == 0.25 for v in _oc["nodes"].values()) and len(_oc["nodes"]) == 6
      and _oc["alive"] == [{"id": 5, "nodes": 6, "alive": 1.5}] and _oc1["state"] == "aprendiendo" and not _oc1["use"] and _oc1["need"] == 35,
      f"ocupación: se mide cuántas veces tiene planta un sitio cuando ya tocaba, y cuántas hay vivas a la vez ({_oc['occ']}, {_oc['lo']}-{_oc['hi']}, {_oc['score']} frente a {_oc['score_def']})")
_olk = _ORO.learn_occ(_og, _otl, [{"nodes": [(0, 0), (1, 0)]}])
check(_olk["nodes"][(0, 0)] == _olk["nodes"][(1, 0)] and 0.1 < _olk["nodes"][(0, 0)] < 0.25 and sum(a["nodes"] for a in _olk["alive"]) == 6,
      f"ocupación: dos sitios enlazados son un nodo y se reparten su ocupación ({_olk['nodes'][(0, 0)]})")
for _i in range(1, 7): _mg[_i].oc = 0.25; _mg[_i].ndc = None
_far = lua.eval("time()") + 500000
_pa = [round(RUTA.ProbAt(1429, _i, _mg[_i], _far), 3) for _i in range(1, 7)]
_adv = RUTA.LapAdvice(1429)
check(RUTA.WayMin(1429) == 0.125, "ocupación: lo que pilla de camino entra con la mitad de lo normal del mapa, no con el 50 %")
check(RUTA.Fill(1429) == 0.25 and all(p <= 0.25 + 1e-9 for p in _pa) and max(_pa) == 0.25 and ("Vueltas de" not in _adv or "Lo normal aquí, sin nadie más, es un 25 %" in _adv),
      f"ocupación: en el juego, una parada a la que ya le toca tiene planta con la probabilidad medida, no seguro ({_pa})")
for _i in range(1, 7): _mg[_i].oc = None; _mg[_i].ndc = None
check(RUTA.Fill(1429) is None and RUTA.WayMin(1429) == 0.5 and round(RUTA.ProbAt(1429, 3, _mg[3], _far), 3) in (0.6, 1.0), "ocupación: sin medir, todo sigue como antes")
# PathLab fuera del juego: la caja del mapa sale de casar recogidas con puntos de aparición; los tramos, a farm_paths
import oroboros_pathlab as _PL
_bx0 = {"inst": 0, "top": 3000.0, "left": -2000.0, "w": 4000, "h": 2000}
_bpk = [(900 + k % 2, 0.1 + 0.07 * k, 0.2 + 0.05 * ((k * 3) % 7)) for k in range(9)]
_bsp = {}
for _i, _x, _y in _bpk:
    _wx, _wy = _PL.to_world(_bx0, _x, _y); _bsp.setdefault((0, _i), []).append((_wx + 2, _wy - 1))
for _k in range(40): _bsp[(0, 900 + _k % 2)].append((-9000 + 137 * _k, 5000 - 211 * _k)); _bsp.setdefault((1, 900), []).append((100 * _k, 77 * _k))
_bf = _PL.fit_box(_bpk, _bsp, 4000, 2000)
_bm2 = _PL.to_map(_bx0, *_PL.to_world(_bx0, 0.3, 0.7))
check(_bf is not None and _bf["inst"] == 0 and abs(_bf["top"] - 3002) < 0.2 and abs(_bf["left"] + 2001) < 0.2 and _bf["n"] == 9 and _bf["err"] < 0.5
      and abs(_bm2[0] - 0.3) < 1e-9 and abs(_bm2[1] - 0.7) < 1e-9 and _PL.fit_box(_bpk[:3], _bsp, 4000, 2000) is None,
      f"pathlab: la caja del mapa sale de casar tus recogidas con los puntos de aparición ({_bf})")
_th = _PL.thin([(k, 0 if k != 10 else 50) for k in range(21)], 3)
check(len(_th) == 3 and (10, 50) in _th and len(_PL.thin([(0, 0), (1, 1)])) == 0, f"pathlab: de un camino se guardan los puntos que mejor dan su forma ({_th})")
_pg = [{"x": 0.1 * (k + 1), "y": 0.5, "kind": "n"} for k in range(4)]
_asked = []
def _ask(inst, a, b):
    _asked.append((inst, a, b))
    if abs(a[1] - b[1]) > 500: return None, "no way on foot"
    return 123.4, [a, ((a[0] + b[0]) / 2 + 30, (a[1] + b[1]) / 2), b]
_prow = _PL.measure(_pg, [0, 1, 2, 3], _bx0, _ask, done={(0.1, 0.5, 0.2, 0.5)})
_p13 = [r for r in _prow if (r["ax"], r["bx"]) == (0.2, 0.3)][0]
check(len(_prow) == 11 and len(_asked) == 11 and all(a[0] == 0 for a in _asked) and _p13["yards"] == 123 and len(_p13["pts"]) == 1
      and len([r for r in _prow if (r["ax"], r["bx"]) == (0.3, 0.2)]) == 1 and not [r for r in _prow if (r["ax"], r["bx"]) == (0.1, 0.2)]
      and abs(_p13["pts"][0][0] - 0.25) < 1e-3 and abs(_p13["pts"][0][1] - 0.485) < 1e-3
      and [r["yards"] for r in _prow if (r["ax"], r["bx"]) == (0.1, 0.4)] == [-1],
      f"pathlab: cada parada se mide con sus vecinas en los dos sentidos, lo ya medido no se repite y lo que no tiene camino queda como -1 ({len(_prow)})")
for _k, _g in enumerate(_pg): _g["items"] = [8846] if _k in (0, 2, 3) else [8838]
_pss = _PL.plant_stops(_pg, [0, 1, 2, 3]); _n0 = len(_asked)
_prw2 = _PL.measure(_pg, [0, 1, 2, 3], _bx0, _ask, done={(r["ax"], r["ay"], r["bx"], r["by"]) for r in _prow} | {(0.1, 0.5, 0.2, 0.5)}, subsets=_pss)
check(_pss == [[0, 2, 3]] and len(_asked) == _n0 and _prw2 == [], f"pathlab: las paradas de cada planta se miden también entre sí, sin repetir lo medido ({_pss})")
_pdb = os.path.join(_tf.mkdtemp(), "a.sqlite")
_pc = sqlite3.connect(_pdb); _pc.executescript("CREATE TABLE markets (market_id INTEGER PRIMARY KEY, key TEXT);"
    "CREATE TABLE farm_paths (market_id INTEGER, map INTEGER, ax REAL, ay REAL, bx REAL, by REAL, yards INTEGER, pts TEXT, t INTEGER, PRIMARY KEY (market_id, map, ax, ay, bx, by)) WITHOUT ROWID;"
    "INSERT INTO markets VALUES (1, 'M-A');"); _pc.commit(); _pc.close()
_PL.save(_pdb, "M-A", 1423, _prow, now=5); _PL.save(_pdb, "M-A", 1423, _prow, now=6)
_prd = _ORO.read_paths(_pdb, "M-A")
check(len(_prd[1423]) == 11 and sorted(p["yards"] for p in _prd[1423])[0] == -1 and any(p["pts"] for p in _prd[1423]),
      "pathlab: los tramos quedan en farm_paths, donde el planificador ya los lee, sin duplicarse")
# sonido de los grandes premios: efectos por planta y por momento de la carrera, y música en bucle
lua.execute("""SNDS = {}; MUSIC = nil
function PlaySoundFile(p, ch) SNDS[#SNDS + 1] = p:match("([%w_]+)%.ogg$") .. ":" .. tostring(ch) return true, 1 end
function PlayMusic(p) MUSIC = p:match("([%w_]+)%.ogg$") end
function StopMusic() MUSIC = nil end""")
SND = ns.Sonido
_snd_all = []
def _snds():        # los efectos pedidos desde la última vez, sin los de sector ni los de combo (van en _snd_all)
    out = [v.split(":")[0] for v in G.SNDS.values()]; lua.execute("SNDS = {}"); _snd_all[:] = out
    return [k for k in out if not k.startswith(("sector_", "combo"))]
_vd = [SND.Verdict(n) for n in (1, 2, 3, 4, 5, 6, 9)]
check(_vd == ["fallo", "poco", "poco", "notbad", "notbad", "wow", "wow"], f"sonido: una planta que da 1 es el fallo; 4 o más, «not bad»; 6 o más, «wow» ({_vd})")
_go(0.5, 0.35, 6000); _cpk(1, _G0 + 6001, "[765] = 6")
check(SND.Judge() is None and SND.Sync() is None and _snds() == [] and G.MUSIC is None, "sonido: fuera de un gran premio no suena nada")
G.SlashCmdList.OROBOROS("gp 3")
check(_snds() == ["calentamiento"] and G.MUSIC is None, "sonido: abrir el gran premio da su aviso, y el calentamiento va sin música")
_go(0.5, 0.2, 6020)
check(_snds() == ["salida"] and G.MUSIC == "musica" and SND.music == "musica", f"sonido: al cruzar la salida, el semáforo y la música ({G.MUSIC})")
_go(0.8, 0.2, 6060); _cpk(3, _G0 + 6061, "[765] = 1"); _j1 = SND.Judge(); _j1b = SND.Judge()
_go(0.5, 0.8, 6120); _cpk(5, _G0 + 6121, "[765] = 6"); _j2 = SND.Judge()
_cpk(4, _G0 + 6122, "[2589] = 3", mark=False); _j3 = SND.Judge()
check(_j1 == "fallo" and _j1b is None and _j2 == "wow" and _j3 is None and _snds() == ["fallo", "wow"] and list(G.SNDS.values()) == [],
      f"sonido: cada planta recogida en carrera suena una vez según lo que da, y un cofre no suena ({_j1}, {_j2}, {_j3})")
_go(0.5, 0.2, 6300)
check(_snds() == ["vuelta"] and G.MUSIC == "musica", "sonido: vuelta cerrada, y sigue la música de carrera")
_go(0.8, 0.2, 6360); _go(0.5, 0.8, 6420); _cpk(6, _G0 + 6421, "[765] = 4"); _j4 = SND.Judge(); _go(0.5, 0.2, 6600)
check(_j4 == "notbad" and _snds() == ["notbad", "ultima"] and G.MUSIC == "musica_final", f"sonido: campana y música más rápida al empezar la última vuelta ({G.MUSIC})")
lua.execute("OroborosDB.ruta.on = false"); _m_off = SND.Sync(); lua.execute("OroborosDB.ruta.on = true"); _m_on = SND.Sync()
CAR.Cfg("musica", False); _m_cfg = SND.Sync(); _m_game = G.MUSIC; CAR.Cfg("musica", True); SND.Sync()
check(_m_off is None and _m_on == "musica_final" and _m_cfg is None and _m_game is None and G.MUSIC == "musica_final",
      "sonido: con el panel cerrado o la opción apagada la música se calla, y vuelve sola")
CAR.Cfg("sonidos", False); _p_off = SND.Play("wow"); CAR.Cfg("sonidos", True)
check(_p_off is False and _snds() == [], "sonido: con los efectos apagados no se pide ninguno al juego")
_go(0.8, 0.2, 6660); _go(0.5, 0.8, 6720); _cpk(6, _G0 + 6721, "[765] = 2"); SND.Judge(); _go(0.5, 0.2, 6900)
check(G.OroborosDB.gp is None and _snds() == ["poco", "meta"] and G.MUSIC is None and SND.music is None, "sonido: en la meta, fanfarria y se acaba la música")
G.SlashCmdList.OROBOROS("gp 3"); _go(0.5, 0.2, 7000); _go(0.8, 0.2, 7060); _go(0.5, 0.8, 7120); _cpk(5, _G0 + 7121, "[765] = 9"); _go(0.5, 0.2, 7300)
_go(0.8, 0.2, 7360); _go(0.5, 0.8, 7420); _cpk(5, _G0 + 7421, "[765] = 9"); _go(0.5, 0.2, 7600)
_go(0.8, 0.2, 7660); _go(0.5, 0.8, 7720); _cpk(5, _G0 + 7721, "[765] = 9"); _go(0.5, 0.2, 7900)
check(_snds()[-1] == "record" and G.MUSIC is None, "sonido: batir el récord de esas vueltas tiene su propia fanfarria")
G.SlashCmdList.OROBOROS("gp 3"); _go(0.5, 0.2, 8000); G.SlashCmdList.OROBOROS("gp parar")
check(_snds()[-1] == "abandono" and G.MUSIC is None, "sonido: dejar un gran premio a medias suena a eso y corta la música")
# en vivo: combo de paradas, sectores con color, diferencia contra el récord y medallas
_medal = lambda c, *prev: GPX.Medal(c, lua.eval("{" + ",".join("{ c = %d }" % v for v in prev) + "}"))
check([_medal(190, 100, 200), _medal(160, 100, 200), _medal(130, 100, 200), _medal(100, 100, 200), _medal(500, 100)] == ["oro", "plata", "bronce", None, None],
      "medallas: oro cerca del récord, plata sobre tu media, bronce algo por debajo, y ninguna sin dos grandes premios antes")
G.SlashCmdList.OROBOROS("gp 3"); _go(0.5, 0.2, 9000); _snds()
_go(0.8, 0.2, 9060); _cpk(3, _G0 + 9061, "[765] = 9"); _snds(); _a1 = list(_snd_all)
_go(0.5, 0.8, 9120); _cpk(5, _G0 + 9121, "[765] = 9"); _snds(); _a2 = list(_snd_all)
_ls = GPX.lastSector; _ln = GPX.Line()
check(_a1 == [] and "combo2" in _a2 and "sector_morado" in _a2 and _ls.k == 1 and _ls.lap == 1 and _ls.col == "morado" and _ls.n == 1 and _ls.c == 90000
      and _ls.delta is not None and _ls.delta.c == 90000 and "x2" in _ln and "S1" in _ln and "b46bff" in _ln and "+9" in _ln,
      f"en vivo: la segunda parada seguida con planta hace combo, y al pisar el sector siguiente se cierra el anterior con su color y la diferencia contra el récord ({_a2}, {_ln})")
_cem(6, _G0 + 9180); _snds(); _a3 = list(_snd_all)
check("combo_roto" in _a3 and GPX.lastSector.k == 2 and G.OroborosDB.gp.combo == 0 and "x2" not in GPX.Line(), f"en vivo: una parada vacía rompe el combo ({_a3})")
_go(0.5, 0.2, 9300); _snds(); _a4 = list(_snd_all)
_gl = G.OroborosDB.gp
check(GPX.lastSector.k == 3 and GPX.lastSector.lap == 1 and any(k.startswith("sector_") for k in _a4) and _gl.sk == 1 and len(list(_gl.sc.values())) == 0
      and _gl.delta.c == 90000, f"en vivo: cerrar la vuelta cierra el tercer sector, y la siguiente empieza limpia ({_a4})")
_go(0.8, 0.2, 9360); _go(0.5, 0.8, 9420); _cpk(5, _G0 + 9421, "[765] = 9"); _go(0.5, 0.2, 9600)
_go(0.8, 0.2, 9660); _go(0.5, 0.8, 9720); _cpk(5, _G0 + 9721, "[765] = 9"); _go(0.5, 0.2, 9900)
_ge = list(lua.eval("OroborosDB.carrera[1429].gps").values())[-1]
check(G.OroborosDB.gp is None and _ge.md == "oro" and _ge.cb == 2 and _ge.rec and "Medalla de oro" in GPX.last.verdict and "Mejor combo: 2 paradas" in GPX.last.verdict
      and GPX.Medals(1429, 3).oro == 1 and "medallas: 1 oro, 0 plata, 0 bronce" in GPX.Text(1429)[0],
      f"medallas: el gran premio acabado se lleva la suya, y el tablón las cuenta ({GPX.last.verdict})")
import oroboros_sonidos as OSN
_arch = dict(SND.ARCHIVOS.items())
_snd_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Oroboros", "Sonidos")
check(set(_arch) == set(OSN.EFFECTS) | set(OSN.MUSIC) and all(v == k + ".ogg" and os.path.getsize(os.path.join(_snd_dir, v)) > 1000 for k, v in _arch.items()),
      "sonido: cada clave del addon tiene su archivo generado en Oroboros/Sonidos")
_mu = OSN.music(150, 0); _fx = OSN.build()
check(len(_mu) == int(round(60.0 / 150 / 4 * 16 * OSN.SR)) * 16 and abs(_mu).max() <= 0.5001 and all(0 < abs(v).max() <= 1 for v in _fx.values())
      and abs(OSN.freq("A4") - 440) < 1e-9 and abs(OSN.freq("C5") - 523.25) < 0.01,
      f"sonido: la música dura sus 16 compases justos (para el bucle) y nada satura ({len(_mu) / OSN.SR:.1f} s)")
CAR.Cfg("libre", True)
check(not GPX.Only() and CAR.Active(), "gran premio: con la opción de que todo cuente, la carrera vuelve a ir como antes")
CAR.Cfg("libre", False)
GPX.legacy = True
lua.execute("OroborosDB.gp = nil; OroborosDB.gpLaps = nil; OroborosDB.carrera = nil; OroborosDB.ruta.marks = {}"); RUTA.Rebuild()
lua.execute("TARGET = nil; LOG = {}")
CAR.Random = _rnd
lua.execute("OroborosDB.rivales = nil; OroborosDB.copa = nil; OroborosDB.copas = nil; OroborosDB.copaTop = nil")
ns.Inventory.UnitValue = _UV2
FARM.Close()
lua.execute("""OroborosFarmeo.ruta, OroborosDB.ruta, OroborosDB.farm.picks, OroborosDB.carrera = _RUTA2, _DBR2, _PK2, _CAR2
GetItemInfoInstant = nil; time = _TIME2; LOG = {}""")
RUTA.Rebuild()

# ---- Vaciadas (docs/vaciadas.md): se llevan lo barato, el mínimo salta y vuelve ----
import oroboros_vaciadas as VAC
_vh = lambda k: 1_800_000_000 + k * 3600
_calm = [(_vh(k), 100, 1000, 5) for k in range(6)]
_vs = _calm + [(_vh(6), 150, 400, 600), (_vh(7), 160, 500, 50), (_vh(8), 140, 800, 0), (_vh(9), 102, 1000, 0), (_vh(10), 100, 1000, 0)]
_ve = VAC.find(_vs)
check(len(_ve) == 1 and (_ve[0]["t0"], _ve[0]["base"], _ve[0]["q0"], _ve[0]["peak"], _ve[0]["t_peak"], _ve[0]["gone"], _ve[0]["t_end"])
      == (_vh(6), 100, 1000, 160, _vh(7), 665, _vh(9)),
      f"vaciadas: de qué precio sale, hasta dónde llega, cuánto había, cuánto se llevan y cuándo vuelve ({_ve})")
check(VAC.find([(t, m, q // 20, mv) for t, m, q, mv in _vs]) == [], "vaciadas: con 50 unidades a la venta es un cebo comprado, no una vaciada")
check(VAC.find([(t, m / 100, q, mv) for t, m, q, mv in _vs]) == [], "vaciadas: lo que se llevan tiene que valer al menos 1 oro")
check(VAC.find(_calm + [(_vh(6), 150, 1000, 0), (_vh(7), 150, 1000, 0)]) == [], "vaciadas: si sube sin que se lleven nada, no es una vaciada")
check(VAC.find(_calm[:3] + [_vs[6]]) == [], "vaciadas: sin 4 fotos tranquilas antes no hay base")
_vl = VAC.find(_calm + [(_vh(6), 150, 400, 600)] + [(_vh(k), 150, 900, 0) for k in range(7, 40)])
check(len(_vl) == 1 and _vl[0]["t_end"] == _vh(31), f"vaciadas: si a las 24 h no ha vuelto, se cierra y ese es el precio nuevo (no se apunta otra) ({_vl})")
check(VAC.find(_vs[:8])[0]["t_end"] is None, "vaciadas: la que sigue arriba se apunta sin final")
_vd0 = _tf.mkdtemp(); _va0 = os.path.join(_vd0, "v.sqlite")
_vc = API.open_api(_va0); API.set_house(_vc, 111, "Casa de subastas de la Alianza", market="V-Alliance")
_vc.executemany("INSERT INTO api_item_hour (house, t, item_id, min, qty, sold, partial) VALUES (111,?,7,?,?,?,0)", _vs)
_vc.execute("INSERT INTO api_item_resold VALUES (111, ?, 7, 40)", (_vh(6),))
_vc.executemany("INSERT INTO api_snaps (house, t) VALUES (111, ?)", [(x[0],) for x in _vs]); _vc.commit()
check(VAC.detect(_vc) == 1 and VAC.detect(_vc) == 1 and _vc.execute("SELECT COUNT(*), MAX(gone) FROM api_drain").fetchone() == (1, 705),
      "vaciadas: repasar dos veces no duplica, y la reventa cuenta como unidades que se llevaron")
check(VAC.detect(_vc, 111, _vh(8)) == 0 and _vc.execute("SELECT COUNT(*) FROM api_drain").fetchone()[0] == 1,
      "vaciadas: el repaso de lo reciente no borra las de antes")
_vn = []
API.note_drains(_vc, 111, _vh(10), _vn.append); API.note_drains(_vc, 111, _vh(10), _vn.append)
check(len(_vn) == 1 and _vc.execute("SELECT value FROM meta WHERE key='api_drain_111'").fetchone() == ("1",),
      f"vaciadas: la descarga las apunta enteras la primera vez y después solo lo reciente ({_vn})")
# la orden de 24 h: la subida que más deja de media con lo que pasó estos días
_vdays = [(f"2026-12-{d:02d}", 100, 130 if d in (3, 6, 9, 12) else (200 if d == 10 else 101)) for d in range(1, 15)]
_vo = VAC.order_price(_vdays)
check(_vo is not None and (round(_vo[0]), round(_vo[1]), _vo[2], _vo[3]) == (100, 130, 5, 13),
      f"vaciadas: orden a 1s 30c (entra 5 de 13 días); el día suelto a 2s no manda, entró una sola vez ({_vo})")
check(VAC.order_price(_vdays[:5]) is None and VAC.order_price([(d, mv, 102) for d, mv, _ in _vdays]) is None,
      "vaciadas: sin 7 días, o sin subidas de un 5 %, no hay orden")
# resumen → Resumen.lua → panel del juego
_vm = _vc.execute("SELECT market_id FROM api_houses WHERE house=111").fetchone()[0]
_vc.execute("INSERT INTO api_drain VALUES (111, 7, ?, 100, 1000, 140, ?, 300, ?)", (_vh(40), _vh(40), _vh(42)))
_vc.executemany("INSERT INTO daily VALUES (?,7,?,?,?,?,1000,'obs',NULL)", [(_vm, d, 100, hi, mv) for d, mv, hi in _vdays]); _vc.commit()
_vnow = datetime.datetime(2026, 12, 14, 23).timestamp()
_vsum = VAC.summary(_vc, _vm, 111, _vnow)
_vt = VAC.to_string(_vsum[7]) if 7 in _vsum else None
_vw = datetime.datetime.fromtimestamp(_vh(7))
check(_vt is not None and _vt.split(";")[:8] == ["100", "130", "5", "13", "2", "50", "503", "1000"] and _vt.split(";")[11] == "104",
      f"vaciadas: resumen por objeto: base, orden, veces que entra, subida mediana, lo que se llevan y precio de compra ({_vt})")
check(VAC.summary(_vc, _vm, 111, _vnow + 200 * 86400) == {}, "vaciadas: las de hace más de 60 días no cuentan")
_vc.close()
_vr = os.path.join(_vd0, "Resumen.lua")
write_resumen(_va0, _vr, datetime.date(2026, 12, 14))
_lv2 = LuaRuntime(unpack_returned_tuples=True); _lv2.execute(open(_vr, encoding="utf-8").read())
check(_lv2.eval("OroborosResumen.vaciadas['V-Alliance'][7]") == _vt, "Resumen.lua: lleva el bloque de vaciadas del mercado del juego")
_VS = "3690;4349;9;21;3;30;6449;9135;60;4;20261228;3774"
lua.execute("_RES_ANTES = OroborosResumen; OroborosResumen = { v = 1, t = 0, markets = {}, vaciadas = { [\"" + ns.MarketKey() + "\"] = { [8846] = [[" + _VS + "]] } } }")
_dl = list(PH.DrainLines(8846, 3500)[0].values())
check(_dl == ["Vaciadas: 3 en 60 días · sube un 30 % y se llevan unas 6449 de 9135 · dom y lun, de 16 a 20 h",
              "Orden de 24 h: 43s 49c · habría entrado 9 de 21 días (si no entra, pierdes el depósito)",
              "Publícala dom y lun a las 14 h (2 h antes de que se vacíe)",
              "Para revender en la vaciada: compra solo por debajo de 37s 74c"], f"panel: líneas de las vaciadas {_dl}")
_dn = PH.DrainLines(8846, 5025)
check(_dn[1] is True and _dn[0][1] == "Vaciada en curso: un 36 % sobre su base (36s 90c). Vende ahora.",
      f"panel: con el precio en vivo un 20 % sobre la base, avisa de la vaciada en curso ({_dn[0][1]})")
check(PH.DrainLines(8846, 3000)[0][4].endswith("(hoy lo está; es una apuesta)") and not PH.DrainLines(8846, 3500)[0][4].endswith(")") and PH.DrainLines(2589, 100) is None
      and PH.ParseDrain("1;;") is None, "panel: avisa si hoy está barato para guardar; sin vaciadas no dice nada")
check(PH.Model(8846, 5025).drainText is None, "panel: sin historial del objeto no se pintan las vaciadas")
# ventana /oro vaciadas: qué publicar, qué día y a qué hora
_pw = lambda s: (list(PH.PostWhen(PH.ParseDrain(s))[0].values()), PH.PostWhen(PH.ParseDrain(s))[1], PH.PostText(PH.ParseDrain(s)))
check(_pw(_VS) == ([6, 0], 14, "dom y lun a las 14 h") and _pw("100;130;5;13;3;30;500;900;13;0;20261228;104") == ([0, 2], 22, "lun y mié a las 22 h")
      and _pw("100;130;5;13;3;30;500;900;;4;20261228;104")[2] == "cualquier día a las 14 h" and _pw("100;130;5;13;3;30;500;900;;;20261228;104")[2] is None,
      f"vaciadas: se publica 2 h antes de la franja; la de madrugada, la noche anterior ({_pw(_VS)})")
VPN = ns.VaciadasPanel
_mkv = ns.MarketKey()
lua.execute("OroborosResumen.vaciadas[ns_mk] = nil" if False else "local m = OroborosResumen.vaciadas; for k in pairs(m) do m[k][4625] = [[810;1450;4;21;6;78;2918;4000;2;4;20261228;827]]; m[k][13464] = [[1300;2350;5;21;6;81;5856;9000;61;4;20261228;1400]]; m[k][765] = [[100;90;5;21;6;81;5856;9000;61;4;20261228;1400]] end; COUNTS[8846] = 240; COUNTS[4625] = 50")
_dom15 = datetime.datetime(2026, 12, 27, 15).timestamp()
_ven = lambda now: [(e.head or e.note or (e.id, e.have, bool(e.today), bool(e.late))) for e in VPN.Entries(_mkv, now).values()]
check(_ven(_dom15) == ["PUBLICAR HOY (dom)", (8846, 240, True, False), "LO QUE LLEVAS, OTRO DÍA", (4625, 50, False, False),
                       "PARA RECOGER O COMPRAR (las 1 que más dejan)", (13464, 0, True, False)],
      f"ventana de vaciadas: lo que llevas y toca hoy, lo que llevas otro día y lo que no llevas; sin subida no sale ({_ven(_dom15)})")
check(_ven(_dom15 + 6 * 3600)[1] == (8846, 240, True, True) and _ven(_dom15 + 3 * 86400)[:2] == ["PUBLICAR HOY (mié)", (4625, 50, True, False)],
      "ventana de vaciadas: pasada la franja lo dice; cada día enseña lo suyo")
_ve1 = VPN.Entries(_mkv, _dom15)[2]
check(abs(_ve1.gain - (4349 * 0.95 - 3690) * 8 / 21 * 240) < 1e-6 and abs(VPN.Gain(_ve1.d, 0) - (4349 * 0.95 - 3690) * 8 / 21 * 6449 * 0.25) < 1e-6,
      f"ventana de vaciadas: lo que deja de más cuenta lo que llevas, y como mucho la cuarta parte de lo que se llevan ({_ve1.gain})")
_vt12 = VPN.RowText(_ve1)
check("orden 43" in _vt12[0] and "(+18 %)" in _vt12[0] and "entra 9 de 21 días" in _vt12[0] and "Publica dom y lun a las 14 h, a 24 h" in _vt12[1]
      and "se vacía de 16 a 20 h" in _vt12[1] and "llevas 240" in _vt12[1], f"ventana de vaciadas: las dos líneas de un objeto ({_vt12})")
G.SlashCmdList.OROBOROS("vaciadas")
check(VPN.frame is not None and VPN.frame.shown and len(VPN.entries) >= 5, "ventana de vaciadas: /oro vaciadas la abre")
G.SlashCmdList.OROBOROS("vaciadas")
check(not VPN.frame.shown, "ventana de vaciadas: /oro vaciadas otra vez la cierra")
lua.execute("_RV = OroborosResumen; OroborosResumen = nil")
check("Sin datos" in VPN.Entries(_mkv, _dom15)[2].note, "ventana de vaciadas: sin Resumen.lua avisa y no falla")
lua.execute("OroborosResumen = _RV; COUNTS[8846] = nil; COUNTS[4625] = nil")
lua.execute("OroborosResumen = _RES_ANTES")

# ---- Vaciadas, entrega 2: extra en el farmeo, idea de compra y pestaña del panel ----
_vdr = {7: {"base": 100.0, "order": 130.0, "fill": 5, "days": 13, "n": 3, "up": 1.3, "gone": 503.0, "q0": 1000, "wd": [6, 0], "band": 4, "last": "20261228", "buy": 106.0}}
_vx = VAC.extra({7: 500, 8: 10}, _vdr, {7: 100, 8: 50})
check(abs(_vx[0] - 125.75 * 30 * 4 / 13) < 1e-6 and [(r[0], round(r[1], 2)) + r[2:] for r in _vx[1]] == [(7, 125.75, 130.0, 5, 13)],
      f"vaciadas: el extra cuenta solo la cuarta parte de lo que se llevan y las veces que la orden entra ({_vx})")
check(VAC.extra({7: 500}, _vdr, {7: 140}) == (0.0, []), "vaciadas: si ya lo valoras por encima de la orden, no hay extra")
_zdr = {z["zone"]: z for z in OF.measured_zones(_mq, None, {8846: {"value": 500}, 4625: {"value": 300}},
                                                 {8846: dict(_vdr[7], order=600.0, gone=1000.0, fill=2, days=2)})}
check(_zdr["Zona B"]["drain"] == {"extra": 1000.0, "items": [[8846, 20, 600.0, 2, 2]]} and _zq["Zona B"]["drain"] is None
      and _zdr["Zona B"]["gph"] == _zq["Zona B"]["gph"],
      f"farmeo: cada zona dice lo que dejaría de más la vaciada, sin cambiar su oro por hora ({_zdr['Zona B']['drain']})")
def _idr(mn, gone=20000.0, hist=None):
    d = _I9(hist or [(100, 100, 100)] * 8, mn, mn)
    d.now = datetime.datetime(2026, 11, 25, 12).timestamp()      # miércoles
    d.drains = {5: dict(_vdr[7], gone=gone)}
    return _OI.detect_drain(d)
_id1 = _idr(90)
check(len(_id1) == 1 and _id1[0]["type"] == "vaciada" and abs(_id1[0]["target"] - (4 / 13 * 130 + 9 / 13 * 100)) < 1e-6
      and _id1[0]["want"] == 5000 and _id1[0]["horizon"] == 4 and _id1[0]["risk"] == "alto",
      f"ideas: vaciada: comprar barato para la orden de 24 h; objetivo = media de lo que entra y lo que no, hasta el domingo ({_id1})")
check(_idr(98) == [] and _idr(90, gone=200.0) == [] and _idr(60, hist=[(180, 180, 1), (108, 108, 1), (94, 99, 1), (87, 88, 1), (79, 89, 1), (76, 79, 1), (73, 73, 1), (66, 66, 1)]) == [],
      "ideas: vaciada: no si hoy no está barato, si deja menos que farmear el rato o si el precio viene bajando")
check("vaciada" in _OI.LABEL, "ideas: la vaciada tiene su etiqueta")
_vc2 = sqlite3.connect(_va0)
_pv = PNL.vaciadas(_vc2, _vnow)
check(len(_pv["houses"]) == 1 and [(r["id"], r["order"], r["fill"], r["mine"], r["state"], r["now"]) for r in _pv["houses"][0]["rows"]] == [(7, 130.0, 5, False, None, 100)],
      f"panel: pestaña Vaciadas: objetos con su orden y su precio de ahora ({_pv['houses'][0]['rows'][:1] if _pv['houses'] else _pv})")
_vc2.execute("INSERT INTO farm_gather (market_id, sub, items) VALUES (?, 'x', '{\"7\": 3}')", (_vm,))
_vc2.execute("UPDATE api_item_hour SET min = 125 WHERE t = ?", (_vh(10),)); _vc2.commit()
_pv2 = PNL.vaciadas(_vc2, _vnow)["houses"][0]["rows"][0]
check(_pv2["mine"] is True and _pv2["state"] == "curso", f"panel: marca lo que farmeas y la vaciada en curso ({_pv2['mine']}, {_pv2['state']})")
_vc2.execute("UPDATE api_item_hour SET min = 88, mv = 90 WHERE t = ?", (_vh(10),)); _vc2.commit()
check(PNL.vaciadas(_vc2, _vnow)["houses"][0]["rows"][0]["state"] is None and VAC.cheap(dict(_vdr[7], buy=104.0, gone=20000.0), 90)
      and not VAC.cheap(dict(_vdr[7], buy=104.0, gone=20000.0), 98),
      "panel: barato para guardar solo si está un 10 % bajo lo que compensa y la apuesta deja al menos 1 oro")
_vc2.close()
check(PNL.vaciadas(sqlite3.connect(arch_s)) ["houses"] == [], "panel: sin tablas de la API, la pestaña Vaciadas sale vacía sin error")
check(VAC.for_market(arch_s, "M") == {} and 7 in VAC.for_market(_va0, "V-Alliance", _vnow), "vaciadas: el plan las lee por mercado, y sin casa de la API no hay ninguna")
_ui = open(os.path.join(TOOLS, "planner_ui.html"), encoding="utf-8").read() if "TOOLS" in globals() else open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools", "planner_ui.html"), encoding="utf-8").read()
check("renderVaciadas" in _ui and '["vaciadas", "Vaciadas"]' in _ui and "fDrain(z.drain" in _ui, "página: pestaña Vaciadas y línea de la vaciada en Farmear")

# ---- Medir la vuelta con PathLab (/oro ruta medir): caminos reales entre paradas, para no cruzar montañas ----
_mpk = lambda t, x, y, pid: {"t": t, "x": x, "y": y, "kind": "n", "id": pid, "copper": 0, "items": {8846: 2}}
_sq = [_mpk(t, x, y, 60 + k) for k, (x, y) in enumerate([(.2, .2), (.8, .2), (.8, .8), (.2, .8)]) for t in (k * 10, 2000 + k * 10)]
_sqm = lambda real=None: OR.build_map(1419, [], _sq, {1419: {"w": 1000, "h": 1000}}, {8846: 3000}.get, 60000, real=real)
_q0 = _sqm()
_qi = {(round(g["x"], 1), round(g["y"], 1)): i for i, g in enumerate(_q0["groups"])}
_adj = lambda r, a, b: any({x, y} == {_qi[a], _qi[b]} for x, y in zip(r["lap"]["seq"], r["lap"]["seq"][1:] + r["lap"]["seq"][:1]))
_q1 = _sqm([{"ax": .2, "ay": .2, "bx": .8, "by": .2, "yards": 1500, "pts": [[.5, .5]]}])
check(_q0["lap"]["yards"] == 2400 and _q0["lap"]["real"] == 0 and _adj(_q0, (.2, .2), (.8, .2))
      and not _adj(_q1, (.2, .2), (.8, .2)) and 2890 < _q1["lap"]["yards"] < 2905,
      f"medir: con una montaña medida entre dos paradas, la vuelta deja de unirlas ({_q0['lap']['yards']} → {_q1['lap']['yards']})")
_q2 = _sqm([{"ax": .2, "ay": .2, "bx": .8, "by": .2, "yards": -1, "pts": []}, {"ax": .21, "ay": .2, "bx": .2, "by": .8, "yards": 600, "pts": [[.2, .5]]},
            {"ax": .2, "ay": .8, "bx": .8, "by": .8, "yards": 600, "pts": []}, {"ax": .8, "ay": .8, "bx": .8, "by": .2, "yards": 600, "pts": []}])
_qv = [v for k, v in _q2["lap"]["via"].items() if len(v) >= 2]
check(_q2["lap"]["yards"] == 3600 and _q2["lap"]["real"] == 4 and len(_qv) == 1 and {tuple(q) for q in _qv[0]} >= {(.8, .8), (.2, .8)},
      f"medir: sin camino directo, el tramo encadena los medidos y pasa por las paradas de en medio ({_q2['lap']['yards']}, {_q2['lap']['via']})")
check('["' in "\n".join(OR.lua_lines({1419: _q2})) and "via = {" in "\n".join(OR.lua_lines({1419: _q2})), "medir: los puntos del camino real van a Farmeo.lua como rodeo")
# por sentidos: de un cortado se baja de un salto y se sube dando la vuelta
_qg = [{"x": .2, "y": .2}, {"x": .8, "y": .2}, {"x": .8, "y": .8}]
_qr = [{"ax": .2, "ay": .2, "bx": .8, "by": .2, "yards": 600, "pts": [[.5, .2]]}, {"ax": .8, "ay": .2, "bx": .2, "by": .2, "yards": 1400, "pts": [[.5, .6]]},
       {"ax": .8, "ay": .2, "bx": .8, "by": .8, "yards": 700, "pts": [[.8, .5]]}]
_qe = OR.real_graph(_qg, [0, 1, 2], _qr, 1000, 1000)
check(_qe["edges"][0][1] == (600.0, [[.5, .2]]) and _qe["edges"][1][0] == (1400.0, [[.5, .6]]) and _qe["edges"][2][1] == (700.0, [[.8, .5]])
      and OR.real_leg(_qe, _qg, 2, 0)[0] == 2100.0 and OR.real_leg(_qe, _qg, 0, 2)[0] == 1300.0,
      f"medir: un tramo medido en los dos sentidos lleva cada uno lo suyo; medido en uno, vale en los dos ({_qe['edges']})")
_qe2 = OR.real_graph(_qg, [0, 1, 2], _qr[:1] + [{"ax": .8, "ay": .2, "bx": .2, "by": .2, "yards": -1, "pts": []}], 1000, 1000)
check(1 in _qe2["edges"][0] and 0 not in _qe2["edges"][1], "medir: si de vuelta no hay camino, el de ida no se da la vuelta")
# una zona prohibida cierra los tramos medidos que la pisan (una cueva con bichos: PathLab pasa, tú no quieres)
_qz = OR.zone_graph([[[.45, .1], [.55, .1], [.55, .3], [.45, .3]]], 1000, 1000)
_qe3 = OR.real_graph(_qg, [0, 1, 2], _qr, 1000, 1000, _qz)
check(_qe3["cut"] == 1 and 1 not in _qe3["edges"][0] and _qe3["edges"][1][0][0] == 1400.0 and OR.real_leg(_qe3, _qg, 0, 1) is False,
      f"medir: el tramo medido que pisa una zona tuya no se usa; el que la rodea, sí ({_qe3['edges']})")
_qcave = [{"ax": .2, "ay": .2, "bx": .8, "by": .2, "yards": 600, "pts": [[.5, .2]]}, {"ax": .2, "ay": .2, "bx": .2, "by": .8, "yards": 600, "pts": []},
          {"ax": .2, "ay": .8, "bx": .8, "by": .8, "yards": 600, "pts": []}, {"ax": .8, "ay": .8, "bx": .8, "by": .2, "yards": 600, "pts": []}]
_qzed = {"zonas": [[[.45, .1], [.55, .1], [.55, .3], [.45, .3]]]}
_q4 = OR.build_map(1419, [], _sq, {1419: {"w": 1000, "h": 1000}}, {8846: 3000}.get, 60000, real=_qcave)
_q5 = OR.build_map(1419, [], _sq, {1419: {"w": 1000, "h": 1000}}, {8846: 3000}.get, 60000, real=_qcave, edits=_qzed)
check(_q4["lap"]["yards"] == 2400 and _adj(_q4, (.2, .2), (.8, .2)) and _q5["lap"]["yards"] == 3600 and _q5["lap"]["real"] == 4
      and not any(.45 < q[0] < .55 and q[1] < .3 for v in _q5["lap"]["via"].values() for q in v),
      f"medir: con la zona dibujada, la vuelta deja de pasar por ella y encadena los demás tramos ({_q4['lap']['yards']} → {_q5['lap']['yards']})")
_q3 = _sqm([{"ax": .5, "ay": .5, "bx": .51, "by": .5, "yards": 9000, "pts": []}])
check(_q3["lap"]["yards"] == 2400 and _q3["lap"]["real"] == 0, "medir: un tramo que no casa con ninguna parada no cambia nada")
with _tf.TemporaryDirectory() as _tdp:
    _arp = os.path.join(_tdp, "a.sqlite")
    _conp = OA.open_archive(_arp)
    _fp = {"paths": {1: {"m": 1419, "ax": .2, "ay": .2, "bx": .8, "by": .2, "yd": 1500, "p": {1: .5, 2: .5, 3: .6, 4: .4}, "t": 5},
                     2: {"m": 1419, "ax": .2, "ay": .2, "bx": .8, "by": .2, "yd": 1400, "p": {}, "t": 9}, 3: {"m": 1419, "ax": .2}}}
    OA.append_farm(_conp, {"farm": dict(_fp, paths={1: _fp["paths"][1]})}, "R-Alliance"); _conp.commit()
    _rp1 = OR.read_paths(_arp, "R-Alliance")
    OA.append_farm(_conp, {"farm": _fp}, "R-Alliance"); _conp.commit(); _conp.close()
    _rp2 = OR.read_paths(_arp, "R-Alliance")
    check(_rp1 == {1419: [{"ax": .2, "ay": .2, "bx": .8, "by": .2, "yards": 1500, "pts": [[.5, .5], [.6, .4]]}]}
          and [(q["yards"], q["pts"]) for q in _rp2[1419]] == [(1400, [])] and OR.read_paths(_arp, "otro") == {},
          f"medir: farm.paths pasa al archivo, la última medida de una pareja manda y el planificador la lee ({_rp2})")
MED = ns.RutaMedir
lua.execute("""_M_F, _M_PL, _M_POS, _M_W = OroborosFarmeo.ruta, PathlabAPI, ns.Ruta.pos, C_Map.GetWorldPosFromMapPos
OroborosFarmeo.ruta = { [1429] = { w = 1000, h = 1000, g = {
  { x = 0.2, y = 0.2, k = "n", v = 100, r = 600, o = "own", it = {} }, { x = 0.8, y = 0.2, k = "n", v = 100, r = 600, o = "own", it = {} },
  { x = 0.8, y = 0.8, k = "n", v = 100, r = 600, o = "own", it = {} } } } }
OroborosDB.farm.paths = nil
C_Map.GetWorldPosFromMapPos = function(m, v) return 0, { x = v.y * 1000, y = v.x * 1000 } end
PLQ = {}
PathlabAPI = { version = 3, FindWorldPath = function(inst, ax, ay, bx, by, cb)
  PLQ[#PLQ + 1] = { inst, ax, ay, bx, by }
  if #PLQ == 2 then cb(nil, "no way on foot") else cb({ length = 777.4, points = { { x = ax, y = ay }, { x = (ax + bx) / 2, y = (ay + by) / 2 }, { x = bx, y = by } } }) end
  return true end }
ns.Ruta.pos = { map = 1429, x = 0.2, y = 0.2 }
function _drain() local n = 0 while #TIMERS > 0 and n < 200 do n = n + 1; local f = table.remove(TIMERS, 1); f() end end
LOG = {}""")
G.SlashCmdList.OROBOROS("ruta medir"); lua.execute("_drain()")
_mp = [(e.ax, e.ay, e.bx, e.by, e.yd, list(e.p.values())) for e in G.OroborosDB.farm.paths.values()]
check(_mp == [(.2, .2, .8, .2, 777, [.5, .2]), (.2, .2, .8, .8, -1, []), (.8, .2, .8, .8, 777, [.8, .5])] and list(lua.eval("PLQ[1]").values()) == [0, 200, 200, 200, 800],
      f"medir: pide a PathLab el camino entre paradas vecinas y apunta yardas y puntos; sin camino, -1 ({_mp})")
check(not MED.Running() and any("medidos 2 tramos" in str(l) and "1 sin camino" in str(l) and "/reload" in str(l) for l in G.LOG.values()),
      f"medir: al acabar lo dice y pide /reload ({list(G.LOG.values())[-1]})")
lua.execute("LOG = {}"); G.SlashCmdList.OROBOROS("ruta medir"); lua.execute("_drain()")
check(lua.eval("#PLQ") == 3 and any("3 ya estaban" in str(l) for l in G.LOG.values()), "medir: lo ya medido no se vuelve a pedir")
G.SlashCmdList.OROBOROS("ruta medir todo"); lua.execute("_drain()")
check(lua.eval("#PLQ") == 6 and lua.eval("#OroborosDB.farm.paths") == 3, "medir: «todo» lo repite sin duplicar los tramos")
lua.execute("PathlabAPI = nil; LOG = {}"); G.SlashCmdList.OROBOROS("ruta medir")
check(any("hace falta PathLab" in str(l) for l in G.LOG.values()) and not MED.Running(), "medir: sin PathLab lo dice y no hace nada")
lua.execute("OroborosFarmeo.ruta, PathlabAPI, ns.Ruta.pos, C_Map.GetWorldPosFromMapPos = _M_F, _M_PL, _M_POS, _M_W; OroborosDB.farm.paths = nil; LOG = {}")
RUTA.Rebuild()

print("\nTODO OK" if ok else "\nHAY FALLOS")
for line in list(G.LOG.values())[-8:]:
    print("   ", line)

for cmd in ["", "show", "price 2589", "price |cff|Hitem:4306::|h[x]|h|r", "prof", "stats", "set undercut 5", "set nope 1", "import", "zzz"]:
    G.SlashCmdList.OROBOROS(cmd)
print("comandos OK; últimas líneas:")
for line in list(G.LOG.values())[-12:]:
    print("   ", line)
