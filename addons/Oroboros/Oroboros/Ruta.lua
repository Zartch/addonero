-- Oroboros: ruta de reaparición (docs/planes/2026-12-21-ruta-de-reaparicion.md).
-- Los grupos de nodos y criaturas de cada mapa vienen hechos de fuera del juego (OroborosFarmeo.ruta, que escribe
-- tools/oroboros_ruta.py con los mapas de GatherMate2 y lo apuntado en Farm.lua). Aquí se lleva la hora de la última
-- recogida de cada grupo, se elige la siguiente parada y se dibuja. Solo enseña información: no actúa por ti.
-- OroborosDB.ruta = { on, marks = { { m, x, y, t, e = vacío } }, speed = { [personaje] = yardas por segundo montado } }
local _, ns = ...
local Ruta = {}
ns.Ruta = Ruta

local DETOUR, DETOUR_MIN, WAY_PROB = 0.3, 40, 0.5     -- lo que se desvía la ruta por algo de camino, y lo probable que debe ser
local FOOT = 7              -- yardas por segundo a pie
local MOUNT = 11.2          -- montura normal (60 %), hasta que se te vea montado; la épica (100 %) son 14
local MOUNT_CAST = 3        -- s que cuesta montar: en tramos cortos sale mejor ir a pie
local SPEED_MAX = 20        -- por encima de esto no es una montura de suelo (vuelo, transporte)
local UNSEEN = 0.6          -- probabilidad de un grupo que no se ha tocado en esta sesión
local HANDLE = { n = 6, k = 35 }    -- s que se pasa en un grupo de nodos y en uno de criaturas
local CHAIN = 5             -- paradas que se encadenan
local NEAR = 120            -- yardas: una recogida a esta distancia del centro es de ese grupo
local REACH = 80            -- yardas a las que el rastreo del minimapa ya te enseña si hay algo (/oro ruta alcance)
local SOON = 30              -- la ruta solo lleva a un grupo si al llegar le faltan menos de estos segundos para tocar
local SEE_MIN = 25           -- una zona ancha se da por vista, como poco, al pasar a estas yardas de su centro
local LEAVE = 30            -- pasar a esa distancia de un grupo y alejarte estas yardas más sin recoger lo marca vacío
local MARK_KEEP = 7200      -- s que se recuerda una recogida
local MAP_IDLE = 1800       -- s sin recoger tras los que el mapa grande deja de pintar la ruta
local TICK = 1

local last = {}             -- [mapa] = { [grupo] = hora de la última recogida o del último «vacío» }
local chain, chainMap = {}, nil
local inside = {}           -- [grupo] = { map, i, t, picked }: grupos que tienes a la vista en el minimapa
local circ, lapS = {}, nil  -- circuito por mapa; vuelta en curso { map, t0, t, i, stops, hits, n, run, seen, hit }
local lapNote               -- apunta una parada en la vuelta en curso (se define con el modo vuelta)

-- Avisos a la carrera (Carrera.lua): vuelta abierta, parada apuntada, vuelta cerrada o dejada. Un fallo allí no
-- rompe la ruta.
local function race(what, ...)
    local C = ns.Carrera
    if C and C[what] then pcall(C[what], ...) end
end
local function lapNew(map, t)
    local l = { map = map, t0 = t, stops = 0, hits = 0, n = 0, run = 0, seen = {}, hit = {} }
    race("Open", l)
    return l
end
local function lapDrop()
    if lapS then race("Drop") end
    lapS = nil
end

local function db()
    OroborosDB.ruta = OroborosDB.ruta or {}
    local d = OroborosDB.ruta
    d.marks = d.marks or {}
    d.speed = d.speed or {}
    return d
end

function Ruta.DB() return db() end

function Ruta.Map(map)
    local f = OroborosFarmeo
    return f and f.ruta and map and f.ruta[map] or nil
end

-- ¿Le sirve el grupo a este personaje? Los de hierbas o minerales, solo si tiene la profesión
-- Solo entran los grupos donde has recogido o cazado tú: los que vienen solo de GatherMate2 mandan a sitios
-- donde luego no hay nada. /oro ruta externos los vuelve a meter.
function Ruta.Usable(g)
    -- (los puntos de loto negro, «rare», sí entran: valen poco cada uno y solo se pasa por ellos de camino)
    -- Lo editado en el panel (pestaña Mapas) manda: off = quitado a mano, inc = de GatherMate2 pero incluido
    if g.off then return false end
    if g.o == "gm" and not g.rare and not g.inc and not (OroborosDB and db().ext) then return false end
    if not g.p then return true end
    local c = OroborosFarmeo and OroborosFarmeo.chars and OroborosFarmeo.chars[ns.CharKey()]
    if not c or not c.gather then return true end
    return c.gather[g.p] ~= nil
end

function Ruta.Yards(r, x1, y1, x2, y2)
    local dx, dy = (x1 - x2) * r.w, (y1 - y2) * r.h
    return math.sqrt(dx * dx + dy * dy)
end

-- Los rodeos que trae la vuelta del panel (zonas prohibidas y bajadas): los puntos intermedios { x, y } del tramo
-- del grupo a al b, o nil si va en línea recta. El tramo al revés vale con los mismos puntos, del último al primero.
function Ruta.Via(map, a, b)
    local r = Ruta.Map(map)
    if not r or not r.via or not a or not b then return nil end
    r.viaC = r.viaC or {}
    local key = a .. ":" .. b
    local c = r.viaC[key]
    if c == nil then
        c = false
        local raw, back = r.via[key], r.via[b .. ":" .. a]
        if raw or back then
            c = {}
            for _, q in ipairs(raw or back) do
                local pt = { x = q[1], y = q[2] }
                if raw then c[#c + 1] = pt else table.insert(c, 1, pt) end
            end
        end
        r.viaC[key] = c
    end
    return c or nil
end

-- Yardas de una línea quebrada: de (x, y) por los puntos de `pts` hasta (tx, ty)
function Ruta.PathYards(r, x, y, pts, tx, ty)
    local sum, px, py = 0, x, y
    for _, q in ipairs(pts or {}) do
        sum, px, py = sum + Ruta.Yards(r, px, py, q.x, q.y), q.x, q.y
    end
    return sum + Ruta.Yards(r, px, py, tx, ty)
end

-- Lo que queda del rodeo yendo del grupo `from` al `i` cuando estás en (x, y): los puntos por los que aún hay que
-- pasar, o nil si ya no queda ninguno (o el tramo es recto). Se mira en qué trozo del rodeo estás más cerca.
local PASSED = 20           -- yardas: un punto del rodeo más cerca que esto ya está pasado
function Ruta.Path(map, from, i, x, y)
    local via = Ruta.Via(map, from, i)
    local r = Ruta.Map(map)
    if not via or not r or not r.g[from] or not r.g[i] then return nil end
    local P = { r.g[from] }
    for _, q in ipairs(via) do P[#P + 1] = q end
    P[#P + 1] = r.g[i]
    local bs, bd
    for s = 1, #P - 1 do
        local ax, ay = P[s].x * r.w, P[s].y * r.h
        local dx, dy = P[s + 1].x * r.w - ax, P[s + 1].y * r.h - ay
        local l2 = dx * dx + dy * dy
        local f = l2 > 0 and ((x * r.w - ax) * dx + (y * r.h - ay) * dy) / l2 or 0
        f = f < 0 and 0 or f > 1 and 1 or f
        local ex, ey = x * r.w - (ax + dx * f), y * r.h - (ay + dy * f)
        local d = ex * ex + ey * ey
        if not bd or d < bd then bs, bd = s, d end
    end
    local out = {}
    for k = bs + 1, #P - 1 do
        if #out > 0 or Ruta.Yards(r, x, y, P[k].x, P[k].y) > PASSED then out[#out + 1] = P[k] end
    end
    return #out > 0 and out or nil
end

-- Grupo más cercano a un punto del mapa: índice y yardas
function Ruta.Nearest(map, x, y)
    local r = Ruta.Map(map)
    if not r then return nil end
    local best, bd
    for i, g in ipairs(r.g) do
        if Ruta.Usable(g) then          -- los que no entran en tu ruta no cuentan: lo recogido no se apunta a ellos
            local d = Ruta.Yards(r, x, y, g.x, g.y)
            for _, s in ipairs(g.pts or {}) do      -- una zona ancha llega hasta donde llegan sus puntos
                local ds = Ruta.Yards(r, x, y, s[1], s[2])
                if ds < d then d = ds end
            end
            if not bd or d < bd then best, bd = i, d end
        end
    end
    return best, bd
end

-- Grupos al momento. Los grupos de Farmeo.lua los hace el vigilante con lo guardado, y el juego solo guarda al
-- recargar o al salir: lo que recoges en un sitio nuevo no saldría hasta la siguiente pasada del vigilante. Así que
-- cada recogida de nodo sin grupo cerca hace aquí uno provisional (g.live), con el valor medio de los tuyos del mapa,
-- que desaparece solo cuando Farmeo.lua ya trae uno en ese sitio. Se rehacen al cargar con lo apuntado en
-- OroborosDB.farm.picks (los de este personaje).
local LIVE_V, LIVE_SKIP = 1000, { [176589] = true }       -- valor si no hay con qué comparar; el loto negro no hace grupo

local function liveMap(map)
    OroborosFarmeo = OroborosFarmeo or {}
    OroborosFarmeo.ruta = OroborosFarmeo.ruta or {}
    local r = OroborosFarmeo.ruta[map]
    if not r then
        local sz = OroborosDB and OroborosDB.farm and OroborosDB.farm.mapSize and OroborosDB.farm.mapSize[map]
        r = { w = sz and sz.w or 3500, h = sz and sz.h or 2333, sized = sz and true or false, ord = {}, g = {}, live = true }
        OroborosFarmeo.ruta[map] = r
    end
    return r
end

-- Otra recogida en un grupo provisional: cada sitio distinto (a más de LIVE_SPOT yardas) es un punto más, con su aro.
-- Dos sitios en la misma pasada (LIVE_PASS segundos) hacen un racimo de tantas plantas; en pasadas distintas, una zona.
local LIVE_SPOT, LIVE_PASS = 20, 240
local function liveGrow(r, g, p)
    local seen
    for _, s in ipairs(g.pts) do
        if Ruta.Yards(r, p.x, p.y, s[1], s[2]) <= LIVE_SPOT then seen = s end
    end
    if seen then seen[3] = p.t or seen[3] return end
    g.pts[#g.pts + 1] = { p.x, p.y, p.t or 0 }
    local sx, sy, same = 0, 0, 0
    for _, s in ipairs(g.pts) do
        sx, sy = sx + s[1], sy + s[2]
        if math.abs((p.t or 0) - (s[3] or 0)) <= LIVE_PASS then same = same + 1 end
    end
    g.x, g.y = sx / #g.pts, sy / #g.pts
    local rad = 15
    for _, s in ipairs(g.pts) do rad = math.max(rad, Ruta.Yards(r, g.x, g.y, s[1], s[2]) + 10) end
    g.rad = math.floor(rad + 0.5)
    if same > 1 then g.t, g.n = "c", math.max(g.n or 1, same)
    elseif g.t ~= "c" then g.t = "z" end
end

-- Añade un grupo provisional para la recogida p si no hay ninguno tuyo cerca (devuelve su índice), o le suma el
-- sitio al provisional que ya hay (devuelve nil).
function Ruta.Live(p)
    if not p or p.k ~= "n" or not p.m or not p.x or LIVE_SKIP[p.id or 0] then return nil end
    local i, d = Ruta.Nearest(p.m, p.x, p.y)
    if i and d <= NEAR then
        local r0 = Ruta.Map(p.m)
        if r0.g[i].live then liveGrow(r0, r0.g[i], p) end
        return nil
    end
    local r = liveMap(p.m)
    for _, g in ipairs(r.g) do          -- un sitio quitado a mano no vuelve como grupo provisional
        if g.off and Ruta.Yards(r, p.x, p.y, g.x, g.y) <= NEAR then return nil end
    end
    local sum, n = 0, 0
    for _, g in ipairs(r.g) do
        if g.k == "n" and not g.live and not g.rare and g.o ~= "gm" and (g.v or 0) > 0 then sum, n = sum + g.v, n + 1 end
    end
    local it = {}
    for id in pairs(p.it or {}) do it[#it + 1] = id end
    r.g[#r.g + 1] = { x = p.x, y = p.y, k = "n", v = n > 0 and math.floor(sum / n) or LIVE_V, r = 900, r0 = 180, s = 1,
        o = "own", t = "u", n = 1, rad = 15, pts = { { p.x, p.y, p.t or 0 } }, it = it, live = true }
    return #r.g
end

local function liveRebuild()
    local f = OroborosFarmeo
    for _, r in pairs(f and f.ruta or {}) do
        for k = #r.g, 1, -1 do if r.g[k].live then table.remove(r.g, k) end end
    end
    local me = ns.CharKey()
    for _, p in ipairs(OroborosDB.farm and OroborosDB.farm.picks or {}) do
        if p.c == me then Ruta.Live(p) end
    end
end

local legs = {}             -- [mapa][grupo de salida][grupo de llegada] = proporción medida
local LEG_MIN, LEG_MAX, LEG_KEEP, LEG_F = 60, 600, 600, { 0.7, 6 }     -- yardas mínimas, segundos máximos, cuántos se guardan, topes

----------------------------------------------------------------------
-- Aprendizaje: quién se llevó el nodo y cuándo vuelve
----------------------------------------------------------------------
-- La reaparición no es un número exacto, es una horquilla (lo, hi): en AzerothCore las hierbas van a 15 minutos y en
-- grupos compartidos (salen 3 de 12 puntos a la vez), pero en Forever un mismo punto ha dado planta a los 3 minutos.
-- De cada grupo se lleva una cuenta «imaginada» (st): s.a es la hora en que se supone que alguien se lo llevó por
-- última vez, y vuelve entre s.a + lo y s.a + hi.
--   mine: te lo llevaste tú; s.a es la hora de tu recogida.
--   gone: se lo llevó otro. Verlo vacío antes de s.a + hi no mueve la cuenta (aún puede no haber salido): solo se
--         apunta que a esa hora no había nada (s.seen). Verlo vacío cuando ya tenía que estar es un expolio (s.x):
--         la cuenta sigue como si se lo hubieran ido llevando cada vez que salía (s.a avanza de vuelta en vuelta), en
--         vez de empezar de cero. s.n: cuántas veces.
-- La horquilla se va cerrando por mapa y profesión (OroborosDB.ruta.resp):
--   hi baja cuando recoges dos veces seguidas en un grupo: tardó como mucho ese hueco;
--   lo sube cuando vuelves antes de hi a un grupo que cogiste tú y sigue vacío: tardó más que ese hueco. Vale la
--   segunda mayor de esas esperas, porque una sola puede ser de alguien que pasó entre medias.
local st = {}               -- [mapa][grupo] = estado
local GAP_MIN, FAILS = 120, 5

local function respKey(map, g) return map .. ":" .. (g.rare and "rare" or g.p or g.k or "n") end

-- La horquilla de la reaparición de un grupo, en segundos: lo, hi
function Ruta.Bounds(map, g)
    local hi, lo = g.r or 600, g.r0 or 0
    if g.s == 1 then                                       -- supuesta: vale lo aprendido en el juego
        local rec = OroborosDB and db().resp and db().resp[respKey(map, g)]
        if rec and rec.hi then hi = rec.hi end
        if rec and rec.f and rec.f[2] and rec.f[2] > lo then lo = rec.f[2] end
    end
    return math.min(lo, hi * 0.9), hi
end

local function learn(map, g, gap, ok)
    if g.k ~= "n" or g.s ~= 1 or gap < GAP_MIN then return end
    local d = db()
    d.resp = d.resp or {}
    local key = respKey(map, g)
    local rec = d.resp[key] or { f = {} }
    d.resp[key] = rec
    if ok then
        if gap < (rec.hi or g.r or 600) then rec.hi = gap end
    elseif gap < (rec.hi or g.r or 600) then
        rec.f[#rec.f + 1] = gap
    end
    table.sort(rec.f, function(a, b) return a > b end)
    for k = #rec.f, 1, -1 do if rec.f[k] >= (rec.hi or g.r or 600) or k > FAILS then table.remove(rec.f, k) end end
end

-- Entre qué dos horas vuelve a haber algo en el grupo: w0, w1 y su estado; nil si no se sabe nada de él
function Ruta.Window(map, i)
    local NN = ns.RutaNodos
    if NN then              -- con varios nodos, o con algo visto en el minimapa, manda la cuenta de cada nodo
        local led, n0, n1, sN = NN.Window(map, i)
        if led then if n0 then return n0, n1, sN end return nil end
    end
    local r = Ruta.Map(map)
    local g, s = r and r.g[i], st[map] and st[map][i]
    if not g or not s then return nil end
    local lo, hi = Ruta.Bounds(map, g)
    local w0 = math.max(s.a + lo, s.seen or 0)
    return w0, math.max(s.a + hi, w0), s
end

-- La hora a la que ya debería haber algo: la mitad de la horquilla. nil si no se sabe nada del grupo.
function Ruta.Due(map, i)
    local w0, w1 = Ruta.Window(map, i)
    if not w0 then return nil end
    return (w0 + w1) / 2
end

-- Lo probable que es que haya algo en el grupo a la hora `at`
function Ruta.ProbAt(map, i, g, at)
    local pn = ns.RutaNodos and ns.RutaNodos.Prob(map, i, at)
    if pn then return pn end
    -- oc (ocupación medida por el planificador): pasada la reaparición, la parada tiene planta esa parte de las veces
    local oc = g.oc or 1
    local w0, w1 = Ruta.Window(map, i)
    if not w0 then
        local lastT = last[map] and last[map][i]
        if not lastT and g.oc then return g.oc end
        return Ruta.Prob(lastT, g.r, at) * (lastT and oc or 1)
    end
    if at >= w1 then return oc elseif at <= w0 then return 0 end
    return (at - w0) / (w1 - w0) * oc
end

-- Lo normal en este circuito: la parte de las paradas que tiene algo cuando ya les tocaba (nil si no se ha medido).
-- Una parada con varios nodos tiene algo si lo tiene alguno.
function Ruta.Fill(map)
    local r, c = Ruta.Map(map), Ruta.Circuit(map)
    if not r or not c or #c.ord == 0 then return nil end
    local sum, any = 0, false
    for _, i in ipairs(c.ord) do
        local g, none = r.g[i], 1
        if g.nd then
            for _, n in ipairs(g.nd) do
                if n.oc or g.oc then any = true end
                none = none * (1 - (n.oc or g.oc or 1))
            end
        else
            if g.oc then any = true end
            none = 1 - (g.oc or 1)
        end
        sum = sum + (1 - none)
    end
    return any and sum / #c.ord or nil
end

-- Una observación del grupo i a la hora t: lo has recogido (empty = nil) o estaba vacío. aprende: afina la horquilla.
local function observe(map, i, t, empty, aprende)
    local r = Ruta.Map(map)
    local g = r and r.g[i]
    if not g then return end
    st[map] = st[map] or {}
    last[map] = last[map] or {}
    local s = st[map][i]
    local lo, hi = Ruta.Bounds(map, g)
    if not empty then
        if aprende and s and s.k == "mine" then learn(map, g, t - s.a, true) end
        st[map][i] = { k = "mine", a = t, n = s and s.n or nil }
        last[map][i] = t
        return
    end
    if not s then                                           -- primera noticia del grupo: vacío, sin saber desde cuándo
        st[map][i] = { k = "gone", a = t, seen = t }
        last[map][i] = t
        return
    end
    s.seen = math.max(s.seen or 0, t)
    if t < s.a + hi then                                    -- aún puede no haber salido: la cuenta sigue como iba
        if aprende and s.k == "mine" then learn(map, g, t - s.a, false) end
        return
    end
    -- ya tenía que estar y no está: se lo han llevado. La cuenta sigue de vuelta en vuelta, no empieza de cero.
    local turn = math.max(1, (lo + hi) / 2)
    s.a = s.a + math.floor((t - s.a) / turn) * turn
    s.k, s.x, s.n = "gone", true, (s.n or 0) + 1
    last[map][i] = t
end

local function setLast(map, x, y, t, empty, aprende)
    local i, d = Ruta.Nearest(map, x, y)
    if not i or d > NEAR then return nil end
    observe(map, i, t, empty, aprende)
    return i
end

-- Apunta que el grupo de ese punto se ha recogido (o estaba vacío) a la hora t
function Ruta.Mark(map, x, y, t, empty)
    local d, now = db(), time()
    local marks = d.marks
    while marks[1] and (marks[1].t or 0) < now - MARK_KEEP do table.remove(marks, 1) end
    marks[#marks + 1] = { m = map, x = x, y = y, t = t, e = empty and true or nil }
    if not empty then d.mapT, d.mapOff = now, nil end     -- recoger vuelve a pintar la ruta en el mapa grande
    local i = setLast(map, x, y, t, empty, true)
    if i then pcall(lapNote, map, i, t, empty) end
    if i and empty and ns.RutaNodos then pcall(ns.RutaNodos.Empty, map, i, t) end
    return i
end

-- Tramos medidos. El juego no da el relieve, así que se aprende de ti: entre dos recogidas seguidas en sitios
-- distintos se apunta lo que has tardado de verdad (sin el tiempo en combate) frente a lo que daría la línea recta.
-- De cada par de grupos se guarda la mejor proporción vista: el risco está siempre, las paradas por el camino no.
-- Se guardan los dos puntos, no los grupos, que cambian al rehacer Farmeo.lua.
local function setLeg(l)
    local a, da = Ruta.Nearest(l.m, l.ax, l.ay)
    local b, dbb = Ruta.Nearest(l.m, l.bx, l.by)
    if not a or not b or a == b or da > NEAR or dbb > NEAR then return end
    legs[l.m] = legs[l.m] or {}
    legs[l.m][a] = legs[l.m][a] or {}
    if not legs[l.m][a][b] or l.f < legs[l.m][a][b] then legs[l.m][a][b] = l.f end
end

-- Cuánto más que la línea recta se tarda de un grupo a otro (1 si no se ha medido; vale el sentido contrario)
function Ruta.LegF(map, a, b)
    local m = legs[map]
    if not m or not a or not b then return 1 end
    return (m[a] and m[a][b]) or (m[b] and m[b][a]) or 1
end

local combat, combatAt, anchor = 0, nil, nil
local function fought(now) return combat + (combatAt and (now - combatAt) or 0) end

-- Una recogida de nodo: cierra el tramo desde la anterior y abre el siguiente
function Ruta.Leg(p)
    if not p or p.k ~= "n" or not p.m or not p.t then return nil end
    local r, prev, f = Ruta.Map(p.m), anchor, nil
    anchor = { m = p.m, x = p.x, y = p.y, t = p.t, c = fought(p.t) }
    if not r or not prev or prev.m ~= p.m then return nil end
    local yards = Ruta.Yards(r, prev.x, prev.y, p.x, p.y)
    local secs = (p.t - prev.t) - (anchor.c - prev.c) - HANDLE.n
    if yards < LEG_MIN or secs <= 0 or p.t - prev.t > LEG_MAX then return nil end
    f = secs / Ruta.Travel(yards)
    f = math.floor(math.max(LEG_F[1], math.min(LEG_F[2], f)) * 100 + 0.5) / 100
    local d = db()
    d.legs = d.legs or {}
    local l = { m = p.m, ax = prev.x, ay = prev.y, bx = p.x, by = p.y, f = f, t = p.t }
    d.legs[#d.legs + 1] = l
    while #d.legs > LEG_KEEP do table.remove(d.legs, 1) end
    setLeg(l)
    return f
end

-- Tras cargar (o al cambiar Farmeo.lua): las horas de cada grupo salen de las marcas guardadas, y los tramos medidos
function Ruta.Rebuild()
    lapDrop()
    last, legs, st, circ = {}, {}, {}, {}
    if not OroborosDB then return end
    liveRebuild()
    for _, m in ipairs(db().marks) do setLast(m.m, m.x, m.y, m.t, m.e, false) end
    for _, l in ipairs(db().legs or {}) do setLeg(l) end
    if ns.RutaNodos then pcall(ns.RutaNodos.Rebuild) end
end

function Ruta.Last(map, i) return last[map] and last[map][i] or nil end

-- Lo probable que es que el grupo esté a la hora `at`: sube con el tiempo hasta su reaparición
function Ruta.Prob(lastT, respawn, at)
    if not lastT then return UNSEEN end
    local p = (at - lastT) / math.max(1, respawn or 600)
    if p < 0 then return 0 elseif p > 1 then return 1 end
    return p
end

-- Velocidad montado: la última que se te ha visto (montura normal o épica); si no, la normal
function Ruta.Speed()
    return OroborosDB and db().speed[ns.CharKey()] or MOUNT
end

-- Forma de viaje del druida: sin lanzamiento y un 40 % más rápida que a pie. Para un tramo corto gana a la montura,
-- que tarda MOUNT_CAST en invocarse. nil si el personaje no es druida.
local FORM = 1.4
function Ruta.Form()
    if not (UnitClass and OroborosDB) then return nil end
    local _, cls = UnitClass("player")
    if cls ~= "DRUID" then return nil end
    return db().form and db().form[ns.CharKey()] or FOOT * FORM
end

function Ruta.Learn()
    if Ruta.Form() and IsMounted and GetUnitSpeed and GetShapeshiftForm and not IsMounted() then
        local s, f = GetUnitSpeed("player"), GetShapeshiftForm()
        if type(s) == "number" and type(f) == "number" and not (issecretvalue and (issecretvalue(s) or issecretvalue(f)))
            and f > 0 and s >= FOOT * 1.35 and s < FOOT * 1.9 then       -- la forma felina (30 %) no llega
            db().form = db().form or {}
            db().form[ns.CharKey()] = math.floor(s * 10 + 0.5) / 10
        end
    end
    if not (IsMounted and GetUnitSpeed and IsMounted()) then return end
    if UnitOnTaxi and UnitOnTaxi("player") then return end
    local s = GetUnitSpeed("player")
    if type(s) ~= "number" or (issecretvalue and issecretvalue(s)) then return end
    if s > FOOT * 1.2 and s <= SPEED_MAX then db().speed[ns.CharKey()] = math.floor(s * 10 + 0.5) / 10 end
end

-- Segundos de viaje: a pie, o montando (con lo que cuesta montar), lo que sea más rápido
function Ruta.Travel(yards)
    local foot, ride = yards / (Ruta.Form() or FOOT), MOUNT_CAST + yards / Ruta.Speed()
    return foot < ride and foot or ride
end

-- Cómo conviene hacer un tramo de esas yardas: "montura", "forma de viaje" o "a pie"
function Ruta.Mode(yards)
    local walk = Ruta.Form()
    if MOUNT_CAST + yards / Ruta.Speed() < yards / (walk or FOOT) then return "montura" end
    return walk and "forma de viaje" or "a pie"
end

-- Las yardas a partir de las que compensa montar (nil si la montura no es más rápida)
function Ruta.Cut()
    local walk, ride = Ruta.Form() or FOOT, Ruta.Speed()
    if ride <= walk then return nil end
    return MOUNT_CAST / (1 / walk - 1 / ride)
end

-- Las n paradas siguientes desde (x, y): cada vez, el grupo con más valor esperado por segundo de viaje y de parada;
-- y antes de ir a él, lo que pille de camino (un rodeo de menos de DETOUR_MIN yardas o de DETOUR del tramo), para
-- no cruzar el mapa hacia lo caro saltándose lo que hay al lado.
-- Devuelve { { i = grupo, eta = segundos desde ahora, p = probabilidad al llegar, way = true si es de camino } }.
function Ruta.Next(map, x, y, now, n)
    local r = Ruta.Map(map)
    local out = {}
    if not r then return out end
    n = n or CHAIN
    local used, px, py, t = {}, x, y, now
    local lasts = last[map] or {}
    local wayMin = Ruta.WayMin(map)
    local cur, cd = Ruta.Nearest(map, x, y)      -- de qué grupo sales, para usar el tramo medido si lo hay
    if cd and cd > NEAR then cur = nil end
    -- yardas «de verdad» hasta el grupo i: la línea recta por lo que se tarda de más en ese tramo
    local function far(i, g) return Ruta.Yards(r, px, py, g.x, g.y) * Ruta.LegF(map, cur, i) end
    local function add(i, eta, p, way)
        local g = r.g[i]
        used[i] = true
        out[#out + 1] = { i = i, eta = t + eta - now, p = p, way = way or nil }
        px, py, t, cur = g.x, g.y, t + eta + (HANDLE[g.k] or HANDLE.n), i
    end
    while #out < n do
        local best, bs
        for i, g in ipairs(r.g) do
            if not used[i] and Ruta.Usable(g) then
                local eta = Ruta.Travel(far(i, g))
                local due = Ruta.Due(map, i)
                -- solo lo que ya debería estar cuando llegues (con SOON segundos de margen); lo demás, a esperar
                if not due or t + eta >= due - SOON then
                    local s = (g.v or 0) * (ns.RutaNodos and ns.RutaNodos.Factor(map, i) or 1) * Ruta.ProbAt(map, i, g, t + eta)
                        / (eta + (HANDLE[g.k] or HANDLE.n))
                    if s > 0 and (not bs or s > bs) then best, bs = i, s end
                end
            end
        end
        if not best then break end
        local b = r.g[best]
        while #out < n - 1 do           -- de camino: el más cercano de los que casi no desvían
            local direct = far(best, b)
            local room = math.max(DETOUR_MIN, direct * DETOUR)
            local via, vd, vp
            for i, g in ipairs(r.g) do
                if not used[i] and i ~= best and (g.v or 0) > 0 and Ruta.Usable(g) then
                    local d1 = far(i, g)
                    local d2 = Ruta.Yards(r, g.x, g.y, b.x, b.y) * Ruta.LegF(map, i, best)
                    if d1 + d2 - direct <= room and (not vd or d1 < vd) then
                        local p = Ruta.ProbAt(map, i, g, t + Ruta.Travel(d1))
                        if p >= wayMin then via, vd, vp = i, d1, p end
                    end
                end
            end
            if not via then break end
            add(via, Ruta.Travel(vd), vp, true)
        end
        local eta = Ruta.Travel(far(best, b))
        add(best, eta, Ruta.ProbAt(map, best, b, t + eta))
    end
    return out
end

----------------------------------------------------------------------
-- Modo vuelta (el de siempre al farmear plantas): un circuito cerrado por tus grupos de nodos, calculado una vez por
-- mapa. La siguiente parada es la que sigue en el circuito a la última que visitaste; los contadores solo sirven
-- para saltarse lo que aún no toca. El servidor no repone el punto sino el grupo de puntos, en otro sitio, así que
-- lo que se mide es la vuelta entera: cuánto dura y cuántas paradas tenían algo.
----------------------------------------------------------------------
local LAP_IDLE = 900        -- s sin visitar nada: la vuelta se da por dejada y se empieza por lo más cercano
local LAP_MIN = 3           -- paradas mínimas para que una vuelta cuente
local LAPS_KEEP = 30        -- vueltas que se guardan
local RIVAL = 5             -- paradas seguidas vacías que hacen pensar que llevas a alguien delante
local FILL_LOW, FILL_HIGH = 0.5, 0.85   -- parte de las paradas con algo: por debajo vas demasiado rápido; por encima, sobra

local function inLap(g) return g.k == "n" and not g.rare and (g.v or 0) > 0 and Ruta.Usable(g) end

-- Lo probable que debe ser algo para desviarse un poco a por ello de camino. Sin la ocupación medida, WAY_PROB.
-- Con ella ninguna parada llega a tanto (en las Tierras Devastadas, un 23 % es lo normal): vale con la mitad de lo
-- normal del mapa, que el rodeo es corto (DETOUR) y es lo que hace que en la vuelta de una sola planta se recoja
-- lo demás que pille de paso.
function Ruta.WayMin(map)
    local fill = Ruta.Fill and Ruta.Fill(map)
    return fill and math.max(0.05, fill * 0.5) or WAY_PROB
end

-- El circuito de un mapa: { ord = { grupos en orden }, pos = { [grupo] = puesto }, yards = largo }. Vecino más
-- cercano desde el de más al norte y al oeste, y mejora por intercambio de tramos (2-opt).
function Ruta.Circuit(map)
    local r = Ruta.Map(map)
    if not r then return nil end
    -- con una zona de carrera dibujada (GranPremio.lua), el circuito son solo las paradas de dentro
    local zone = ns.GP and ns.GP.Zone and ns.GP.Zone(map) or nil
    local base = inLap
    local function inLap(g) return base(g) and (not zone or ns.GP.InZone(zone, g)) end
    local ids = {}
    for i, g in ipairs(r.g) do if inLap(g) then ids[#ids + 1] = i end end
    -- Una sola planta (zona con `item`) lleva su propio orden: la vuelta del panel está pensada para pasar por
    -- todas las paradas, y quitándole las que sobran queda con rodeos (en las Tierras Devastadas, 3.860 yardas
    -- frente a 3.340 de la suya; estudio del 29/12 en docs/farmeo.md).
    local own = zone and zone.item and true or false
    local key = #r.g .. ":" .. #ids .. ":" .. (zone and zone.t or 0) .. ":" .. (r.lap and #r.lap or 0)
        .. ":" .. (own and r.pl and r.pl[zone.item] and #r.pl[zone.item] or 0)
    local c = circ[map]
    if c and c.key == key and c.r == r then return c end
    local function d(a, b)
        return Ruta.PathYards(r, r.g[a].x, r.g[a].y, Ruta.Via(map, a, b), r.g[b].x, r.g[b].y)
    end
    local ord, n = {}, 0
    -- La vuelta de una planta también puede venir hecha del panel (`pl`, con los caminos a pie medidos con PathLab)
    local made = r.lap
    if own then made = r.pl and r.pl[zone.item] or nil end
    if made then
        -- La vuelta viene hecha del panel (orden a mano, zonas prohibidas, ajuste a la reaparición): se respeta.
        -- Solo se añaden los grupos provisionales de esta sesión, donde menos desvían.
        local has = {}
        for _, i in ipairs(made) do
            if r.g[i] and inLap(r.g[i]) then ord[#ord + 1] = i; has[i] = true end
        end
        for _, i in ipairs(ids) do
            if not has[i] and r.g[i].live then
                local at, add = #ord, nil
                for k = 1, #ord do
                    local nx = ord[k % #ord + 1]
                    local extra = d(ord[k], i) + d(i, nx) - d(ord[k], nx)
                    if not add or extra < add then at, add = k, extra end
                end
                table.insert(ord, at + 1, i)
            end
        end
        n = #ord
    else
        local left, first = {}, nil
        for _, i in ipairs(ids) do
            left[i] = true
            if not first or r.g[i].x + r.g[i].y < r.g[first].x + r.g[first].y then first = i end
        end
        local at = first
        while at do
            ord[#ord + 1] = at
            left[at] = nil
            local nb, nd
            for _, i in ipairs(ids) do
                if left[i] then
                    local dd = d(at, i)
                    if not nd or dd < nd then nb, nd = i, dd end
                end
            end
            at = nb
        end
        n = #ord
        local better, guard = n > 3, 0
        while better and guard < 50 do
            better, guard = false, guard + 1
            for a = 1, n - 1 do
                for b = a + 1, n do
                    local nx = b % n + 1
                    if nx ~= a then
                        local delta = d(ord[a], ord[b]) + d(ord[a + 1], ord[nx]) - d(ord[a], ord[a + 1]) - d(ord[b], ord[nx])
                        if delta < -0.01 then
                            local lo, hi = a + 1, b
                            while lo < hi do ord[lo], ord[hi] = ord[hi], ord[lo]; lo, hi = lo + 1, hi - 1 end
                            better = true
                        end
                    end
                end
            end
        end
    end
    local pos, yards = {}, 0
    for k, i in ipairs(ord) do
        pos[i] = k
        if n > 1 then yards = yards + d(i, ord[k % n + 1]) end
    end
    c = { key = key, r = r, ord = ord, pos = pos, yards = math.floor(yards + 0.5) }
    circ[map] = c
    return c
end

-- Las n paradas siguientes de la vuelta desde (x, y). Mismo formato que Ruta.Next. Lo que no es del circuito (loto
-- negro, criaturas que valen la pena) entra solo si pilla de camino.
function Ruta.Lap(map, x, y, now, n)
    local r, c = Ruta.Map(map), Ruta.Circuit(map)
    local out = {}
    if not r or not c or #c.ord == 0 then return out end
    n = n or CHAIN
    local N, dir = #c.ord, db().dir == -1 and -1 or 1
    local k
    if lapS and lapS.map == map and lapS.i and c.pos[lapS.i] and now - lapS.t <= LAP_IDLE then
        k = c.pos[lapS.i] + dir
    else
        local bi, bd
        for _, i in ipairs(c.ord) do
            local dd = Ruta.Yards(r, x, y, r.g[i].x, r.g[i].y)
            if not bd or dd < bd then bi, bd = i, dd end
        end
        k = c.pos[bi]
    end
    local used, px, py, t = {}, x, y, now
    local cur, cd = Ruta.Nearest(map, x, y)
    if cd and cd > NEAR then cur = nil end
    -- la parada de la que vienes: de ella a la siguiente puede haber un rodeo (zonas prohibidas, bajadas)
    local from = lapS and lapS.map == map and lapS.i and c.pos[lapS.i] and now - lapS.t <= LAP_IDLE and lapS.i or nil
    local function far(i, g)
        local path = from and Ruta.Path(map, from, i, px, py)
        if path then return Ruta.PathYards(r, px, py, path, g.x, g.y), path end
        return Ruta.Yards(r, px, py, g.x, g.y) * Ruta.LegF(map, cur, i)
    end
    local function ready(i, eta)
        local due = Ruta.Due(map, i)
        return not due or t + eta >= due - SOON
    end
    local function add(i, eta, p, way, path)
        local g = r.g[i]
        used[i] = true
        out[#out + 1] = { i = i, eta = t + eta - now, p = p, way = way or nil, path = path or nil }
        px, py, t, cur, from = g.x, g.y, t + eta + (HANDLE[g.k] or HANDLE.n), i, i
    end
    local wayMin = Ruta.WayMin(map)
    for s = 0, N - 1 do
        if #out >= n then break end
        local i = c.ord[(k - 1 + s * dir) % N + 1]
        local g = r.g[i]
        local skip = false
        if N > 2 and ns.RutaNodos and ns.RutaNodos.Factor(map, i) < 0.75 then
            -- alguien se lleva lo caro de este mapa: no se da un rodeo por una parada que casi solo tiene eso
            local nx = r.g[c.ord[(k - 1 + (s + 1) * dir) % N + 1]]
            skip = Ruta.Yards(r, px, py, g.x, g.y) + Ruta.Yards(r, g.x, g.y, nx.x, nx.y) - Ruta.Yards(r, px, py, nx.x, nx.y) > DETOUR_MIN
        end
        if not skip and ready(i, Ruta.Travel((far(i, g)))) then
            if #out < n - 1 then
                local direct = far(i, g)
                local room = math.max(DETOUR_MIN, direct * DETOUR)
                local via, vd, vp
                for j, e in ipairs(r.g) do
                    if not used[j] and not c.pos[j] and (e.v or 0) > 0 and Ruta.Usable(e) then
                        local d1 = Ruta.Yards(r, px, py, e.x, e.y) * Ruta.LegF(map, cur, j)
                        local d2 = Ruta.Yards(r, e.x, e.y, g.x, g.y) * Ruta.LegF(map, j, i)
                        if d1 + d2 - direct <= room and (not vd or d1 < vd) then
                            local te = Ruta.Travel(d1)
                            local p = Ruta.ProbAt(map, j, e, t + te)
                            if p >= wayMin and ready(j, te) then via, vd, vp = j, d1, p end
                        end
                    end
                end
                if via then add(via, Ruta.Travel(vd), vp, true) end
            end
            local yd, path = far(i, g)
            local eta = Ruta.Travel(yd)
            add(i, eta, Ruta.ProbAt(map, i, g, t + eta), nil, path)
        end
    end
    return out
end

-- El mejor sitio medido que no es este, para proponer el cambio: "Zona (N oro/h)" o nil
function Ruta.Elsewhere()
    local v = ns.Farm.Current and ns.Farm.Current()
    local here, best = v and v.zone, nil
    for _, z in ipairs(OroborosFarmeo and OroborosFarmeo.zones or {}) do
        if not z.old and (z.vis or 0) > 0 and z.g and z.zone ~= here and (not best or z.g > best.g) then best = z end
    end
    -- solo si allí sacas más de lo que llevas aquí en esta visita; si aún no se sabe lo de aquí, no se propone nada
    local okp, _, gph = pcall(Ruta.PaceNum)
    if not best or not okp or not gph or best.g <= gph * 10000 then return nil end
    return ("%s (%d oro/h)"):format(best.zone, math.floor(best.g / 10000 + 0.5))
end

local function closeLap(t, i)
    if lapS.stops < LAP_MIN then race("Drop") return end
    race("Close", lapS, i, t)
    local d = db()
    d.laps = d.laps or {}
    d.laps[#d.laps + 1] = { m = lapS.map, t = lapS.t0, secs = t - lapS.t0, stops = lapS.stops, hits = lapS.hits, n = lapS.n }
    while #d.laps > LAPS_KEEP do table.remove(d.laps, 1) end
end

-- Una parada de la vuelta: el grupo i, visitado a la hora t, con algo o vacío. Volver a un grupo ya visitado con
-- media vuelta hecha cierra la vuelta y abre otra.
lapNote = function(map, i, t, empty)
    local c = Ruta.Circuit(map)
    if not c or not c.pos[i] then return end
    -- en un gran premio la vuelta no caduca ni se cierra sola: la cierra cruzar la salida (GranPremio.lua)
    if lapS and (lapS.map ~= map or (not lapS.gp and t - lapS.t > LAP_IDLE)) then lapDrop() end
    if lapS and not lapS.gp and i ~= lapS.i and lapS.seen[i] and lapS.stops >= math.max(LAP_MIN, math.floor(#c.ord / 2)) then
        closeLap(t, i)
        lapS = nil
    end
    lapS = lapS or lapNew(map, t)
    local l = lapS
    l.start = l.start or i      -- la salida: ahí está la meta
    if not l.seen[i] then
        l.seen[i], l.stops = true, l.stops + 1
        if empty then l.run = l.run + 1 end
    end
    if not empty then
        l.n, l.run = l.n + 1, 0
        if not l.hit[i] then l.hit[i], l.hits = true, l.hits + 1 end
    end
    -- una parada ya barrida (Ruta.Pass) que se marca vacía al alejarte no devuelve la vuelta atrás
    if not (empty and l.passed and l.passed[i] and l.i ~= i) then l.i = i end
    l.t = t
    l.need = math.min(RIVAL, math.max(3, #c.ord - 1))      -- en un circuito corto no caben cinco seguidas
    -- con la ocupación medida, varias paradas vacías seguidas son lo normal: hacen falta tantas que por casualidad
    -- solo pasaría 3 de cada 100 veces
    local fill = Ruta.Fill(l.map)
    if fill and fill < 0.99 then
        local k = math.ceil(math.log(0.03) / math.log(1 - fill))
        l.need = math.min(math.max(l.need, k), math.max(3, #c.ord - 1), 15)
    end
    race("Stop", l, i, t, empty)
    if l.run >= l.need and not l.warned then
        l.warned = true
        local alt = Ruta.Elsewhere()
        ns.Print(("Ruta: %d paradas seguidas vacías. Puede que lleves a alguien delante: prueba la vuelta al revés "
            .. "(botón «Revés»)%s."):format(l.run, alt and (", o cambia de sitio: " .. alt) or ""))
    end
end

function Ruta.LapState() return lapS end
function Ruta.LapDrop() lapDrop() end

-- Gran premio: abre una vuelta que sale de la parada i a la hora t (la anterior, si la había, se deja)
function Ruta.LapStart(map, i, t)
    lapDrop()
    lapS = lapNew(map, t)
    lapS.gp, lapS.start, lapS.i, lapS.t = true, i, i, t
    lapS.seen[i], lapS.stops = true, 1
    return lapS
end

-- Gran premio: se cruza la salida (parada i) a la hora t; la vuelta se cierra tenga las paradas que tenga
function Ruta.LapCross(map, i, t)
    if not lapS or lapS.map ~= map then return false end
    race("Close", lapS, i, t)
    local d = db()
    d.laps = d.laps or {}
    d.laps[#d.laps + 1] = { m = lapS.map, t = lapS.t0, secs = t - lapS.t0, stops = lapS.stops, hits = lapS.hits, n = lapS.n }
    while #d.laps > LAPS_KEEP do table.remove(d.laps, 1) end
    lapS = nil
    return true
end

-- La meta de la vuelta en curso en ese mapa: el grupo de salida, o nil si no hay vuelta abierta
function Ruta.Meta(map)
    if ns.GP and ns.GP.Only() then return (ns.GP.StartStop(map)) end       -- la salida fija del circuito, haya carrera o no
    if not lapS or lapS.map ~= map or not lapS.start then return nil end
    if time() - (lapS.t or 0) > LAP_IDLE then return nil end
    return lapS.start
end

-- La parada i está barrida (has llegado a su punto de barrido y no se ve nada): la vuelta sigue por la siguiente,
-- sin esperar a que te alejes. No cuenta como vacía: eso lo dirá el minimapa o el pasar de largo.
function Ruta.Pass(map, i, t)
    local c = Ruta.Circuit(map)
    if not c or not c.pos[i] then return false end
    if lapS and (lapS.map ~= map or (not lapS.gp and t - lapS.t > LAP_IDLE)) then lapDrop() end
    lapS = lapS or lapNew(map, t)
    lapS.passed = lapS.passed or {}
    lapS.passed[i] = t
    lapS.i, lapS.t = i, t
    return true
end

-- ¿Hay que avisar de competencia en la vuelta en curso?
function Ruta.Rival() return lapS and lapS.warned and lapS.run >= (lapS.need or RIVAL) or false end

-- /oro ruta reves y el botón «Revés»: la vuelta, en el otro sentido
function Ruta.Reverse()
    local d = db()
    d.dir = d.dir == -1 and 1 or -1
    if lapS then lapS.run, lapS.warned = 0, nil end
    ns.Print(d.dir == -1 and "Ruta: la vuelta, al revés." or "Ruta: la vuelta, en su sentido de siempre.")
    Ruta.Tick(true)
end

-- Lo medido en las últimas vueltas de un mapa: { laps, secs, stops, hits, n, fill } de media, o nil
function Ruta.LapStats(map, last5)
    local sum, k = { secs = 0, stops = 0, hits = 0, n = 0 }, 0
    local laps = OroborosDB and db().laps or {}
    for j = #laps, 1, -1 do
        local l = laps[j]
        if l.m == map and k < (last5 or 5) then
            k = k + 1
            sum.secs, sum.stops, sum.hits, sum.n = sum.secs + l.secs, sum.stops + l.stops, sum.hits + l.hits, sum.n + l.n
        end
    end
    if k == 0 then return nil end
    return { laps = k, secs = sum.secs / k, stops = sum.stops / k, hits = sum.hits / k, n = sum.n / k,
        fill = sum.stops > 0 and sum.hits / sum.stops or 0 }
end

-- El consejo que sale de esas vueltas
function Ruta.LapAdvice(map)
    local s = Ruta.LapStats(map)
    if not s then return "Aún no hay ninguna vuelta completa en este mapa." end
    local head = ("Vueltas de %s: %.0f de %.0f paradas con algo (%d %%), %.0f nodos."):format(
        s.secs >= 60 and ("%dm"):format(math.floor(s.secs / 60 + 0.5)) or ("%ds"):format(s.secs),
        s.hits, s.stops, math.floor(s.fill * 100 + 0.5), s.n)
    local low, high = FILL_LOW, FILL_HIGH
    local fill = Ruta.Fill(map)
    if fill then            -- lo normal aquí no es que todo esté lleno: se compara con lo medido
        head = head .. (" Lo normal aquí, sin nadie más, es un %d %%."):format(math.floor(fill * 100 + 0.5))
        low, high = fill * 0.6, math.min(0.95, math.max(fill * 1.5, fill + 0.2))
    end
    if s.fill < low then
        return head .. " Vas más rápido que la reaparición: alarga la vuelta o alterna con otro sitio."
    elseif s.fill >= high then
        return head .. " Casi todo lleno: la zona da para ir más deprisa o para una vuelta más corta."
    end
    return head .. " Buen ritmo."
end

-- Ritmo de la visita en curso, para la barra: nodos y oro por hora, y tu mejor visita medida a esta zona
local PACE_MIN, PACE_BEST = 300, 600
function Ruta.Pace()
    local nph, gph, best = Ruta.PaceNum()
    if not nph then return nil end
    return ("Sesión: %d nodos/h · %d oro/h%s"):format(math.floor(nph + 0.5), math.floor(gph + 0.5),
        best and (" · tu mejor aquí: %d"):format(math.floor(best / 10000 + 0.5)) or "")
end

-- Lo mismo en números: nodos por hora, oro por hora y el cobre por hora de tu mejor visita a la zona (o nil)
function Ruta.PaceNum()
    local v = ns.Farm.Current and ns.Farm.Current()
    if not v or v.inst then return nil end
    ns.Farm.Touch()
    local secs = v.secs or 0
    if secs < PACE_MIN then return nil end
    local copper = 0
    for _, s in pairs(v.subs or {}) do
        copper = copper + (s.copper or 0)
        for id, q in pairs(s.items or {}) do copper = copper + q * (ns.Inventory.UnitValue(id) or 0) end
    end
    local best
    for _, o in ipairs(OroborosFarmeo and OroborosFarmeo.visits or {}) do
        if o.zone == v.zone and o.g and (o.secs or 0) >= PACE_BEST and (not best or o.g > best) then best = o.g end
    end
    -- con marca de sesión en la carrera (20 minutos, precios del juego), esa es «tu mejor aquí»
    local okc, cb = pcall(function() return ns.Carrera and ns.Carrera.BestSession(v.map) end)
    if okc and cb then best = cb end
    return (v.nodes or 0) * 3600 / secs, copper * 3600 / secs / 10000, best
end

----------------------------------------------------------------------
-- Lo que pasa en el juego: recogidas, vacíos y el repaso cada pocos segundos
----------------------------------------------------------------------
-- Racimos (grupos donde suelen salir varias plantas a la vez, t = "c"): la primera recogida no cierra el grupo. Queda
-- «a medias» hasta coger las que se esperan (g.n), alejarte o pasar PEND_SECS; mientras, sigue siendo la parada.
local pend = nil            -- { map, i, n = recogidas, t = hora de la primera, got = { [punto] = true } }
-- Zonas y racimos con puntos conocidos: no se ven enteros desde el centro. Se dan por vacíos cuando has pasado a la
-- distancia del rastreo de todos sus puntos sin recoger nada, en una misma vuelta (LOOK_SECS).
local looked = {}           -- [grupo] = { map, t = hora del primer punto mirado, got = { [punto] = true } }
local LOOK_SECS = 900
local PEND_SECS, SPOT_YARDS = 240, 30

local function closePend(now)
    local e = pend
    pend = nil
    if not e then return end
    local r = Ruta.Map(e.map)
    local g = r and r.g[e.i]
    if g then Ruta.Mark(e.map, g.x, g.y, e.t) end
end

function Ruta.Pending() return pend end

-- A dónde ir dentro de un grupo: en un racimo, al punto de aparición más cercano que no hayas cogido ya en esta
-- pasada; en los demás, al centro (que en un punto fijo es el sitio exacto).
function Ruta.Target(map, i, x, y)
    local r = Ruta.Map(map)
    local g = r and r.g[i]
    if not g then return nil end
    if ns.RutaNodos then        -- una planta a la vista: a por ella, la más cara primero
        local nx, ny = ns.RutaNodos.Target(map, i, x, y)
        if nx then return nx, ny end
    end
    local mid = pend and pend.map == map and pend.i == i
    -- el punto de barrido que trae la vuelta: desde él se ve la parada entera sin llegar a su centro
    if g.bx and not mid and Ruta.Reach() >= (r.sr or 80) then return g.bx, g.by end
    if not g.pts or #g.pts < 2 or (g.t ~= "c" and g.t ~= "z") then return g.x, g.y end
    local got = g.t == "c" and (pend and pend.map == map and pend.i == i and pend.got or {})
        or (looked[i] and looked[i].map == map and looked[i].got or {})
    local bx, by, bd
    for k, s in ipairs(g.pts) do
        if not got[k] then
            local d = Ruta.Yards(r, x or g.x, y or g.y, s[1], s[2])
            if not bd or d < bd then bx, by, bd = s[1], s[2], d end
        end
    end
    if not bx then return g.x, g.y end
    return bx, by
end

function Ruta.OnPick(p)
    if not OroborosDB or not p or not p.m then return end
    pcall(Ruta.Leg, p)
    Ruta.Live(p)                 -- un sitio nuevo: su grupo, ya
    local r = Ruta.Map(p.m)
    local ni, nd = Ruta.Nearest(p.m, p.x, p.y)
    local g = r and ni and nd <= NEAR and r.g[ni] or nil
    if g and ns.RutaNodos then pcall(ns.RutaNodos.Pick, p, ni) end
    if g and g.t == "c" and (g.n or 1) > 1 and p.k ~= "k" then
        if pend and (pend.map ~= p.m or pend.i ~= ni) then closePend(p.t) end
        pend = pend or { map = p.m, i = ni, n = 0, t = p.t, got = {} }
        pend.n = pend.n + 1
        for k, s in ipairs(g.pts or {}) do
            if Ruta.Yards(r, p.x, p.y, s[1], s[2]) <= SPOT_YARDS then pend.got[k] = true end
        end
        if inside[ni] and inside[ni].map == p.m then inside[ni].picked = true end
        if pend.n >= g.n then closePend(p.t) end
    else
        if pend then closePend(p.t) end
        local i = Ruta.Mark(p.m, p.x, p.y, p.t)
        if i and inside[i] and inside[i].map == p.m then inside[i].picked = true end
    end
    local pi = Ruta.Nearest(p.m, p.x, p.y)
    if pi then              -- has recogido aquí: en esta pasada el grupo ya no se da por vacío
        looked[pi] = looked[pi] or { map = p.m, t = p.t, got = {} }
        looked[pi].picked = true
    end
    if db().on then Ruta.Tick(true) end
end

-- /oro ruta vacio y el botón «Vacío»: la siguiente parada (la que marca la flecha) no tiene nada; se lo ha llevado
-- otro o lo ves vacío desde lejos. Sin ruta en este mapa, vale el grupo donde estás.
function Ruta.Empty()
    local map, x, y = ns.Farm.Position()
    if not map then ns.Print("Ruta: el juego no da tu posición ahora.") return end
    local r, c, i = Ruta.Map(map), chainMap == map and chain[1] or nil, nil
    if r and c and r.g[c.i] then
        local g = r.g[c.i]
        i = Ruta.Mark(map, g.x, g.y, time(), true)
    else
        i = Ruta.Mark(map, x, y, time(), true)
    end
    if i then
        if inside[i] and inside[i].map == map then inside[i].picked = true end
        ns.Print(("Ruta: grupo %d marcado como vacío."):format(i))
        Ruta.Tick(true)
    else
        ns.Print("Ruta: no hay ninguna parada que marcar ni ningún grupo cerca de donde estás.")
    end
    return i
end

-- Un nodo visto de verdad a tu lado (Destellos.lua): el grupo donde estás tiene algo seguro ahora mismo
function Ruta.Present()
    if not OroborosDB then return nil end
    local map, x, y = ns.Farm.Position()
    local r = Ruta.Map(map)
    if not r then return nil end
    local i, d = Ruta.Nearest(map, x, y)
    if not i or d > NEAR then return nil end
    last[map] = last[map] or {}
    last[map][i] = time() - r.g[i].r
    if st[map] then st[map][i] = nil end
    if inside[i] and inside[i].map == map then inside[i].picked = true end     -- al irte no se marca vacío
    return i
end

function Ruta.Reach() return OroborosDB and db().reach or REACH end

-- El grupo i ya está visto en esta pasada: al alejarte no se vuelve a marcar vacío
function Ruta.Done(map, i)
    if inside[i] and inside[i].map == map then inside[i].picked = true end
    if looked[i] and looked[i].map == map then looked[i].picked = true end
end

-- El juego no deja leer los puntos del rastreo, pero tú los ves: pasar a la distancia del rastreo de un grupo y
-- seguir de largo sin recoger nada lo da por vacío, sin tener que llegar ni tocar nada.
local VEER = 30             -- yardas que hay que alejarse del punto más cercano al que llegaste para dar por hecho que pasas de largo
local veer = {}             -- [grupo] = { map, min }: lo más cerca que has estado de tener la parada entera a la vista

-- Desviarte es decir «vacío»: si la parada ha estado entera a la vista en tu minimapa y te alejas sin recoger nada,
-- es que no había nada. No hace falta llegar ni pulsar «Vacío». Se mide desde lo más cerca que estuviste, no desde
-- un radio fijo: en cuanto giras hacia otro lado, cuenta.
local function veering(map, x, y, now, r)
    -- La parada a la que vas la buscas con los ojos en cuanto entra en el minimapa: vale todo lo que ves. Las demás,
    -- solo a la distancia corta de siempre (de lejos no es seguro que las hayas mirado).
    local far0 = ns.Mirar and ns.Mirar.View and ns.Mirar.View() or Ruta.Reach()
    local reach = Ruta.Reach()
    local tgt = chainMap == map and chain[1] and chain[1].i or nil
    for i, e in pairs(veer) do
        if e.map ~= map or not r or not r.g[i] then veer[i] = nil end
    end
    if not r then return end
    for i, g in ipairs(r.g) do
        if g.k == "n" and not g.rare and Ruta.Usable(g) then
            local d = Ruta.Yards(r, x, y, g.x, g.y)
            local view = i == tgt and math.max(far0, reach) or reach
            if d <= far0 + (g.rad or 0) + VEER then
                -- lo lejos que queda su punto más lejano: hasta que no entra ese, la parada no se ha visto entera
                -- (una zona sin puntos conocidos: su centro más su radio)
                local far, known = d, false
                for _, s in ipairs(g.pts or {}) do far, known = math.max(far, Ruta.Yards(r, x, y, s[1], s[2])), true end
                for _, n in ipairs(g.nd or {}) do
                    for _, s in ipairs(n.pts or {}) do far, known = math.max(far, Ruta.Yards(r, x, y, s[1], s[2])), true end
                end
                if not known then far = d + (g.rad or 0) end
                local e = veer[i]
                if far <= (i == tgt and view * 0.9 or view) then
                    if not e then e = { map = map, min = far }; veer[i] = e end
                    if far < e.min then e.min = far end
                end
                if e and not e.done and far >= e.min + VEER then
                    e.done = true
                    local skip = (inside[i] and inside[i].picked) or (looked[i] and (looked[i].picked or looked[i].done))
                    if not skip then
                        Ruta.Done(map, i)
                        Ruta.Mark(map, g.x, g.y, now, true)
                    end
                end
            elseif veer[i] then
                veer[i] = nil
            end
        end
    end
end
Ruta._veer = function() return veer end

local function arrivals(map, x, y, now)
    local r = Ruta.Map(map)
    local reach = Ruta.Reach()
    pcall(veering, map, x, y, now, r)
    for i, e in pairs(inside) do
        local g = e.map == map and r and r.g[i] or nil
        if not g then
            inside[i] = nil
        elseif Ruta.Yards(r, x, y, g.x, g.y) > reach + LEAVE then
            if not e.picked then Ruta.Mark(map, g.x, g.y, now, true) end
            inside[i] = nil
        end
    end
    for i, e in pairs(looked) do
        if e.map ~= map or not r or not r.g[i] or now - e.t > LOOK_SECS then looked[i] = nil end
    end
    if not r then return end
    for i, g in ipairs(r.g) do
        if Ruta.Usable(g) then
            if (g.t == "z" or g.t == "c") and g.pts and #g.pts > 1 then
                -- con puntos conocidos: hay que haberlos mirado todos
                local e, all, near = looked[i], true, false
                for k, s in ipairs(g.pts) do
                    if Ruta.Yards(r, x, y, s[1], s[2]) <= reach + LEAVE then near = true end
                    if Ruta.Yards(r, x, y, s[1], s[2]) <= reach then
                        e = e or { map = map, t = now, got = {} }
                        looked[i] = e
                        e.got[k] = true
                    end
                    if not (e and e.got[k]) then all = false end
                end
                if e and all and not e.done then
                    -- se marca una vez por pasada: la entrada se queda hasta que te alejas de todos sus puntos
                    e.done = true
                    if not e.picked then Ruta.Mark(map, g.x, g.y, now, true) end
                end
                if e and (e.done or e.picked) and not near then looked[i] = nil end
            else
                -- una zona sin puntos conocidos solo se da por vista cuando cabe entera en el alcance: hay que
                -- pasar más cerca del centro cuanto más ancha es
                local see = (g.t == "z" or g.t == "c") and math.max(SEE_MIN, reach - (g.rad or 0)) or reach
                if not inside[i] and Ruta.Yards(r, x, y, g.x, g.y) <= see then
                    inside[i] = { map = map, i = i, t = now }
                end
            end
        end
    end
end

function Ruta.Tick(force)
    if not OroborosDB or not db().on then return end
    if ns.Farm.InInstance() then chain, chainMap = {}, nil; pcall(Ruta.Guide); Ruta.Draw() return end
    Ruta.Learn()
    local map, x, y = ns.Farm.Position()
    if not map then return end
    local now = time()
    if not force then arrivals(map, x, y, now) end
    local NN = ns.RutaNodos
    if NN and not force then pcall(NN.Tick, map, x, y, now) end
    if ns.RutaMedir and not force then pcall(ns.RutaMedir.Tick, now) end
    if ns.GP and not force and db().mode ~= "mejor" then pcall(ns.GP.Tick, map, x, y, now) end
    if NN and NN.Watching() then        -- observando: la ruta no te manda a otro sitio
        chain, chainMap = {}, map
        Ruta.pos = { map = map, x = x, y = y }
        pcall(Ruta.Guide)
        Ruta.Draw()
        return
    end
    if pend then            -- un racimo a medias se cierra si te vas, cambias de mapa o pasa el rato
        local r0 = Ruta.Map(pend.map)
        local g0 = r0 and r0.g[pend.i]
        if pend.map ~= map or not g0 or now - pend.t > PEND_SECS
            or Ruta.Yards(r0, x, y, g0.x, g0.y) > (g0.rad or 0) + Ruta.Reach() + LEAVE then closePend(now) end
    end
    chain, chainMap = (db().mode == "mejor" and Ruta.Next or Ruta.Lap)(map, x, y, now, CHAIN), map
    if NN and not pend then
        -- barrido: llegar al punto desde el que se ve la parada, sin ver nada, la da por barrida; y lo que se ve
        -- en el minimapa (la planta más cara primero) pasa por delante de la vuelta
        local oks, swept = pcall(NN.Swept, chain, map, x, y, now)
        if oks and swept and db().mode ~= "mejor" and Ruta.Pass(map, chain[1].i, now) then
            chain = Ruta.Lap(map, x, y, now, CHAIN)
        end
        local okc, ch = pcall(NN.Chain, chain, map, x, y, now, CHAIN)
        if okc and ch then chain = ch end
    end
    if pend then            -- y mientras, es la primera parada: quedan plantas por coger
        for k = #chain, 1, -1 do if chain[k].i == pend.i then table.remove(chain, k) end end
        local r0 = Ruta.Map(map)
        local tx, ty = Ruta.Target(map, pend.i, x, y)
        table.insert(chain, 1, { i = pend.i, eta = Ruta.Travel(Ruta.Yards(r0, x, y, tx, ty)), p = 1, more = true })
        while #chain > CHAIN do table.remove(chain) end
    end
    Ruta.pos = { map = map, x = x, y = y }
    pcall(Ruta.Guide)
    Ruta.Draw()
end

function Ruta.Chain() return chain, chainMap end
-- El grupo a la vista de número más bajo, o nil (para el aviso y las pruebas)
function Ruta.Inside()
    local best
    for i, e in pairs(inside) do if not best or i < best.i then best = e end end
    return best
end

----------------------------------------------------------------------
-- Dibujo: aviso en pantalla, mapa grande y minimapa. Por validar en el juego.
----------------------------------------------------------------------
local GOLD, GREY, GREEN = ns.Style.Sem.unknown, ns.Style.Sem.far, ns.Style.Sem.ready     -- la paleta común (Style.lua)
local DOT = "Interface\\CHARACTERFRAME\\TempPortraitAlphaMaskSmall"     -- un círculo blanco: se tiñe
local ticker

local function clock(secs) return ns.Style.Clock(secs) end
Ruta.Clock = clock

-- Lo que falta para que vuelva a haber algo en un grupo: texto («3m-9m», «~8m») y si te lo quitaron. nil si ya
-- toca o no se sabe nada.
function Ruta.Left(map, i, now)
    local r = Ruta.Map(map)
    local g = r and r.g[i]
    if not g then return nil end
    local w0, w1, s = Ruta.Window(map, i)
    if not w0 then
        if ns.RutaNodos and ns.RutaNodos.Multi(map, i) then return nil end
        local t = last[map] and last[map][i]
        if not t then return nil end
        w0, w1 = t + g.r, t + g.r
    end
    local a, b = w0 - now, w1 - now
    if b <= 0 then return nil, s and s.x, true end
    local about = g.s == 1 and "~" or ""
    if a <= 0 or b - a < 60 then return about .. clock(b), s and s.x end
    return about .. clock(a) .. "-" .. clock(b), s and s.x
end

-- Lo mismo, lo mínimo, para pintar encima del mapa y del minimapa: «3:01» es lo que falta para que pueda salir;
-- con la horquilla ya abierta (puede estar ya), «<3:01» es lo que falta como mucho. nil si ya toca o no se sabe.
function Ruta.Count(map, i, now)
    local r = Ruta.Map(map)
    local g = r and r.g[i]
    if not g then return nil end
    local w0, w1, s = Ruta.Window(map, i)
    if not w0 then
        if ns.RutaNodos and ns.RutaNodos.Multi(map, i) then return nil end
        local t = last[map] and last[map][i]
        if not t then return nil end
        w0, w1 = t + g.r, t + g.r
    end
    local a, b = w0 - now, w1 - now
    if b <= 0 then return nil end
    if a > 0 then return ns.Style.Time(a), s and s.x end
    return "<" .. ns.Style.Time(b), s and s.x
end

local function names(g)
    local out = {}
    for _, id in ipairs(g.it or {}) do out[#out + 1] = ns.DB.ItemName(id) end
    if #out == 0 then return g.k == "k" and "criaturas" or "nodos" end
    return table.concat(out, ", ")
end
Ruta.Names = names

----------------------------------------------------------------------
-- PathLab (addon aparte, opcional): conoce el terreno y da el camino real a pie. Si está instalado, la siguiente
-- parada se le pasa como destino por su API pública (PathlabAPI) y la línea, las yardas y la esquina a la que
-- apunta la flecha son las suyas. Sin él, o con /oro ruta pathlab apagado, todo va como siempre.
----------------------------------------------------------------------
local OWNER = "Oroboros"
local CORNER = 15           -- yardas: la flecha apunta a la primera esquina del camino que esté más lejos que esto
local AT_GOAL = 8            -- yardas: tan cerca del destino ya no se le pide camino a PathLab
local guide                 -- { key, id, i, yards, cx, cy }: el destino puesto en PathLab y lo que contesta
local guideDone             -- clave del destino al que ya llegaste (o que quitaste tú): no se vuelve a poner

function Ruta.PathLab()
    local a = PathlabAPI
    if type(a) ~= "table" or type(a.SetGoal) ~= "function" or not OroborosDB or db().pathlab == false then return nil end
    return a
end

local function guideClear()
    local a = type(PathlabAPI) == "table" and PathlabAPI or nil
    if guide and guide.id and a and type(a.ClearGoal) == "function" then pcall(a.ClearGoal, guide.id) end
    guide = nil
end

-- ¿Guía PathLab ahora mismo a la parada i? (ya tiene camino calculado)
function Ruta.Guided(i)
    return guide and guide.yards and (i == nil or guide.i == i) and guide or nil
end

-- Pone (o quita) el destino en PathLab según la primera parada. Se llama en cada repaso.
function Ruta.Guide()
    local a = Ruta.PathLab()
    local c = OroborosDB and db().on and chain[1] or nil
    local r, pos = c and Ruta.Map(chainMap), Ruta.pos
    if not a or not c or not r or not r.g[c.i] or not pos or pos.map ~= chainMap then guideClear() return nil end
    -- un destino tuyo, o de otro addon, no se pisa
    local okg, g = pcall(a.GetGoal)
    g = okg and type(g) == "table" and g or nil
    if g and g.owner ~= OWNER and not (guide and g.id == guide.id) then guide = nil return nil end
    -- La vuelta (con sus rodeos por las zonas) la pinta Oroboros; PathLab lleva al siguiente punto: la esquina del
    -- rodeo mientras quede alguna y, ya sin rodeo, derecho a la planta.
    local tx, ty = Ruta.Target(chainMap, c.i, pos.x, pos.y)
    local turn = c.path and c.path[1] or nil
    if turn then tx, ty = turn.x, turn.y end
    local key = chainMap .. ":" .. c.i .. ":" .. math.floor(tx * 1e4) .. ":" .. math.floor(ty * 1e4)
    -- Al llegar, PathLab quita el destino y lo dice en el chat. Si se le vuelve a poner el mismo, llega otra vez y
    -- lo repite en cada repaso: ese destino queda hecho hasta que la ruta proponga otro punto. Lo mismo si lo
    -- quitas tú a mano, o si ya estás encima.
    if guideDone and guideDone ~= key then guideDone = nil end
    if guide and guide.key == key and not g then guideDone = key end
    if not guideDone and Ruta.Yards(r, pos.x, pos.y, tx, ty) <= AT_GOAL then guideDone = key end
    if guideDone then guideClear() return nil end
    if not guide or guide.key ~= key or not g then
        local ok, done, id = pcall(a.SetGoal, chainMap, tx, ty, ("%d. %s"):format(c.i, names(r.g[c.i])), { owner = OWNER })
        if not (ok and done) then guideClear() return nil end
        guide = { key = key, id = id, i = c.i, turn = turn and true or nil }
    end
    guide.yards, guide.cx, guide.cy = nil, nil, nil
    local okh, has, yd = pcall(a.HasRoute)
    if okh and has and type(yd) == "number" and yd >= 0 then guide.yards = yd end
    if guide.yards and type(a.GetRoute) == "function" then
        local okr, legs = pcall(a.GetRoute)
        local pts = okr and type(legs) == "table" and legs[1] and legs[1].points or nil
        if pts and pts[2] then
            local p0 = pts[1]
            for k = 2, #pts do
                guide.cx, guide.cy = pts[k].x, pts[k].y
                local dx, dy = pts[k].x - p0.x, pts[k].y - p0.y
                if dx * dx + dy * dy > CORNER * CORNER then break end
            end
        end
    end
    return guide
end

-- Lo que enseña la barra, en datos: o un mensaje ({ msg1, msg2 }) o la siguiente parada
-- { i, name, shape = "c"/"z"/"f", n = sitios del racimo, pend = plantas que llevas de un racimo a medias, yards, eta,
--   p = probabilidad, pathlab, rodeo, robbed, nodata, seen, mode = texto de cómo conviene ir, caro }
function Ruta.Info()
    if ns.RutaNodos and ns.RutaNodos.Watching() then
        local a, b2 = ns.RutaNodos.WatchLines(time())
        return { msg1 = a, msg2 = b2, watch = true }
    end
    local r = Ruta.Map(chainMap)
    if not r then return { msg1 = "Sin ruta para este mapa todavía.", msg2 = "" } end
    local c = chain[1]
    if not c then
        local soon, now = nil, time()
        for i, g in ipairs(r.g) do
            local due = Ruta.Usable(g) and (g.v or 0) > 0 and Ruta.Due(chainMap, i)
            if due and (not soon or due < soon) then soon = due end
        end
        if soon then return { msg1 = "Nada listo todavía.", msg2 = ("Lo primero, en %s."):format(clock(math.max(0, soon - now))) } end
        return { msg1 = "Nada que valga la pena ahora mismo.", msg2 = "" }
    end
    local g = r.g[c.i]
    local p = Ruta.pos
    local tx, ty = Ruta.Target(chainMap, c.i, p and p.x, p and p.y)
    local yards = p and Ruta.PathYards(r, p.x, p.y, c.path, tx, ty) or 0
    local _, robbed = Ruta.Left(chainMap, c.i, time())
    local gd, eta = Ruta.Guided(c.i), c.eta
    if gd then                                                      -- el camino real, por el terreno
        yards = gd.yards
        if gd.turn and c.path and c.path[1] then                    -- PathLab va a la esquina: falta el resto del rodeo
            local rest = {}
            for k = 2, #c.path do rest[#rest + 1] = c.path[k] end
            yards = yards + Ruta.PathYards(r, c.path[1].x, c.path[1].y, rest, tx, ty)
        end
        yards = math.floor(yards + 0.5)
        eta = Ruta.Travel(yards)
    end
    return {
        i = c.i, name = names(g), shape = g.t, n = g.n or 2, pend = c.more and pend and pend.n or nil,
        yards = yards, eta = eta, p = c.p,
        pathlab = gd and true or nil, rodeo = not gd and c.path and true or nil,
        robbed = robbed and true or nil, nodata = not robbed and g.o == "gm" or nil,
        seen = c.seen and true or nil, mode = Ruta.Form() and Ruta.Mode(yards) or nil,
        caro = ns.RutaNodos and ns.RutaNodos.Selective(chainMap) and true or nil,
    }
end

-- Lo mismo en dos frases (el chat, las pruebas y la explicación de la barra)
function Ruta.Summary()
    local o = Ruta.Info()
    if o.msg1 then return o.msg1, o.msg2 end
    local kind = o.shape == "c" and (" · racimo ×%d"):format(o.n) or o.shape == "z" and " · zona" or o.shape == "f" and " · punto fijo" or ""
    if o.pend then kind = (" · racimo, llevas %d de %d"):format(o.pend, o.n) end
    local line1 = ("%d. %s%s"):format(o.i, o.name, kind)
    local line2 = ("%d yd · %s · %d %%%s"):format(o.yards, clock(o.eta), math.floor(o.p * 100 + 0.5),
        (o.pathlab and " · PathLab" or o.rodeo and " · con rodeo" or "") .. (o.robbed and " · expoliado" or o.nodata and " · sin datos tuyos" or "")
        .. (o.seen and " · a la vista" or "") .. (o.mode and (" · " .. o.mode) or "")
        .. (o.caro and " · se llevan lo caro" or ""))
    return line1, line2
end

function Ruta.Unfold()                              -- el clic en el icono
    if not OroborosDB then return end
    db().fold = nil
    if db().on then Ruta.Draw() else Ruta.Toggle(true) end
end
-- Cierra (o abre) el panel: /oro ruta plegar y el botón «–». Cerrado no pasa nada de los nodos: ni lectura del
-- minimapa, ni líneas, ni flechas, ni destino en PathLab, ni carrera. Solo queda el icono, y lo recogido se
-- sigue apuntando (Farm.lua). Los destellos van aparte y no se tocan. Antes plegar dejaba la ruta encendida.
function Ruta.Fold(on)
    if not OroborosDB then return end
    local d = db()
    if on == nil then on = d.on and true or false end
    d.fold = nil
    if not on then Ruta.Unfold() return end
    if d.on then Ruta.Toggle(false) else Ruta.Draw() end
end

-- ¿Se pinta la ruta en el mapa grande? Solo mientras farmeas: se apaga sola a los MAP_IDLE segundos de la
-- última recogida (o de encenderla a mano) y con el botón del mapa; recoger la vuelve a encender.
function Ruta.MapShown(now)
    if not OroborosDB then return false end
    local d = db()
    if not d.on or d.mapOff then return false end
    return d.mapT == nil or (now or time()) - d.mapT < MAP_IDLE
end

function Ruta.MapToggle(on)
    local d = db()
    if on == nil then on = not Ruta.MapShown() end
    if on then d.mapT, d.mapOff = time(), nil else d.mapOff = true end
    pcall(Ruta._drawMap)
    return Ruta.MapShown()
end

-- Hacia dónde queda un punto respecto a donde miras, en radianes y en sentido antihorario (0 = de frente).
-- facing: GetPlayerFacing (0 = norte, crece hacia el oeste). En el mapa, x crece al este e y al sur.
function Ruta.Bearing(r, px, py, gx, gy, facing)
    local east, north = (gx - px) * r.w, (py - gy) * r.h
    if east == 0 and north == 0 then return 0 end
    return math.atan2(-east, north) - (facing or 0)
end

-- El minimapa: flechas pequeñas desde donde estás por las paradas siguientes, apuntando hacia donde hay que ir;
-- cada parada con su marca, y la primera es una flecha verde grande que se queda en el borde si está lejos y
-- apunta de ti a ella. Las posiciones, el giro y el zoom se calculan aquí: no hace falta
-- ningún otro addon.
local DOT_YARDS, DOTS_MAX = 35, 70
local ARROW = "Interface\\Minimap\\MiniMap-QuestArrow"     -- apunta hacia arriba; se gira
local ZOOM_YARDS = { [0] = 233.3, 200, 166.7, 133.3, 100, 66.7 }     -- yardas del centro al borde, por nivel de zoom
local EDGE = 0.92                                                   -- hasta dónde llega una marca, en radios
local miniPool, miniKey = {}, nil
local miniInfo = {}      -- [n] = { f = marco, x, y, edge, seg = rumbo del tramo, live = parada a la que apunta, rot, px, py, shown }
local miniWhy, miniBuilt = nil, 0

-- Una parada es un aro hueco, para no tapar el punto que pinta el juego encima de la planta. Va hecho de puntitos
-- (no hay una textura de aro que exista seguro en todos los clientes).
local RING_DOTS, miniRings = 24, {}
local miniTexts = {}                -- [marco] = su contador
local AROUND, AROUND_MAX = 300, 20  -- grupos de alrededor que se pintan en el minimapa: hasta estas yardas y este número
local RING_PX, SPOT_PX = 7, 5       -- radio del aro de un grupo y del de un punto de aparición, en píxeles
-- El aspecto del minimapa, junto: transparencias de cada cosa, para que se vea lo que hay debajo
local MINI = { first = 1, chain = 0.85, around = 0.45, way = 0.75, wayPx = 9, count = 0.9, countPx = 10,
    kerb = 0.6, kerbPx = 5, road = 0.65, roadPx = 3, flag = 0.95, flagPx = 2.5 }     -- la pista y la línea de meta
Ruta.miniLook = MINI
-- La vuelta entera en el minimapa, como el plano de un circuito: una banda de asfalto oscuro con un borde fino del
-- color de la vuelta, recortada al círculo del minimapa, y la línea de meta de cuadros atravesada en la pista (se
-- queda en el borde si está lejos). Va aparte de las marcas de las paradas (miniInfo), que quedan encima.
local LAP_NEAR, LAP_SEGS = 320, 60      -- yardas hasta las que se guarda un trozo de la vuelta, y cuántos como mucho
local lapSegs, lapLines, lapHost, lapFlag, flagCells = {}, {}, nil, nil, {}
local ASPHALT = { 0.09, 0.10, 0.13 }

-- Una línea de meta: dos filas de `cols` cuadros alternos, atravesada a una pista que lleva el rumbo `ang` (radianes,
-- en pantalla). put(px, py, lado, blanco) pinta cada cuadro, con px y py desde el centro; side: desplazamiento hacia
-- delante, para que no tape el punto de la parada. Devuelve cuántos cuadros ha puesto. La usan el mapa y el minimapa.
function Ruta.Checker(put, ang, cell, cols, ahead)
    local ux, uy = math.cos(ang), math.sin(ang)         -- a lo largo de la pista
    local vx, vy = -uy, ux                              -- de lado a lado
    local n = 0
    for row = 0, 1 do
        for col = 0, cols - 1 do
            local along = (ahead or 0) + (row - 0.5) * cell
            local across = (col - (cols - 1) / 2) * cell
            put(ux * along + vx * across, uy * along + vy * across, cell, (row + col) % 2 == 0)
            n = n + 1
        end
    end
    return n
end

-- Distancia en yardas de un punto a un trozo (para guardar solo lo que tienes alrededor)
local function segYards(r, px, py, a, b)
    local ax, ay, bx, by = (a.x - px) * r.w, (a.y - py) * r.h, (b.x - px) * r.w, (b.y - py) * r.h
    local dx, dy = bx - ax, by - ay
    local len2 = dx * dx + dy * dy
    local t = len2 > 0 and math.max(0, math.min(1, -(ax * dx + ay * dy) / len2)) or 0
    local cx, cy = ax + dx * t, ay + dy * t
    return math.sqrt(cx * cx + cy * cy)
end

function Ruta.MiniLapOn() return OroborosDB and db().miniLap ~= false and db().mode ~= "mejor" or false end

local function drawLap(r, pos)
    for k in pairs(lapSegs) do lapSegs[k] = nil end
    for _, l in ipairs(lapLines) do l:Hide() end
    for _, t in ipairs(flagCells) do t:Hide() end
    lapFlag, Ruta.miniMeta = nil, nil
    if not r or not pos or not Ruta.MiniLapOn() then return end
    local c = Ruta.Circuit(chainMap)
    local N = c and #c.ord or 0
    if N < 2 then return end
    for k = 1, N do
        local a, b = c.ord[k], c.ord[k % N + 1]
        local pts = { r.g[a] }
        for _, q in ipairs(Ruta.Via(chainMap, a, b) or {}) do pts[#pts + 1] = q end
        pts[#pts + 1] = r.g[b]
        for j = 2, #pts do
            if #lapSegs < LAP_SEGS and segYards(r, pos.x, pos.y, pts[j - 1], pts[j]) <= LAP_NEAR then
                lapSegs[#lapSegs + 1] = { a = pts[j - 1], b = pts[j] }
            end
        end
    end
    local meta = Ruta.Meta(chainMap)
    local g = meta and r.g[meta]
    if g then
        local k = c.pos[meta]
        local nx = k and r.g[c.ord[k % N + 1]] or nil
        local via = k and Ruta.Via(chainMap, meta, c.ord[k % N + 1]) or nil
        if via and via[1] then nx = via[1] end
        lapFlag = { x = g.x, y = g.y, i = meta, nx = nx ~= g and nx or nil }
        Ruta.miniMeta = meta
    end
end
Ruta._miniLap = lapSegs
function Ruta._miniFlag() return lapFlag end

-- Recorta el trozo (ax, ay)-(bx, by), en píxeles desde el centro, al círculo de radio R. nil si queda fuera.
local function clip(ax, ay, bx, by, R)
    local dx, dy = bx - ax, by - ay
    local A = dx * dx + dy * dy
    if A == 0 then return nil end
    local B = 2 * (ax * dx + ay * dy)
    local C = ax * ax + ay * ay - R * R
    local disc = B * B - 4 * A * C
    if disc <= 0 then return nil end
    local sq = math.sqrt(disc)
    local t0, t1 = math.max(0, (-B - sq) / (2 * A)), math.min(1, (-B + sq) / (2 * A))
    if t0 >= t1 then return nil end
    return ax + dx * t0, ay + dy * t0, ax + dx * t1, ay + dy * t1
end
Ruta._clip = clip

-- Coloca la pista y la línea de meta (lo llama Ruta.MiniTurn con la escala y el giro ya calculados)
local function placeLap(r, x, y, scale, cosT, sinT, half)
    Ruta.miniLapShown = 0
    if not lapSegs[1] and not lapFlag then return end
    if not lapHost then
        lapHost = CreateFrame("Frame", nil, Minimap)
        lapHost:SetAllPoints(Minimap)
        if lapHost.SetFrameStrata then lapHost:SetFrameStrata("MEDIUM") end
        if lapHost.SetFrameLevel and Minimap.GetFrameLevel then lapHost:SetFrameLevel((tonumber(Minimap:GetFrameLevel()) or 1) + 17) end
    end
    local function px(p)
        local east, north = (p.x - x) * r.w, (y - p.y) * r.h
        return (east * cosT + north * sinT) * scale, (-east * sinT + north * cosT) * scale
    end
    local R, c, n = half * EDGE, ns.Style.Sem.lap, 0
    local function stroke(layer, thick, col, alpha, ax, ay, bx, by)
        n = n + 1
        local l = lapLines[n]
        if not l then
            if not lapHost.CreateLine then return end
            l = lapHost:CreateLine(nil, "BACKGROUND")
            lapLines[n] = l
        end
        if l.SetDrawLayer then l:SetDrawLayer(layer, 0) end
        l:SetColorTexture(col[1], col[2], col[3], alpha)
        l:SetThickness(thick)
        l:SetStartPoint("CENTER", lapHost, ax, ay)
        l:SetEndPoint("CENTER", lapHost, bx, by)
        l:Show()
    end
    for _, sgm in ipairs(lapSegs) do
        local ax, ay = px(sgm.a)
        local bx, by = px(sgm.b)
        local cx, cy, ex, ey = clip(ax, ay, bx, by, R)
        if cx then
            stroke("BACKGROUND", MINI.kerbPx, c, MINI.kerb, cx, cy, ex, ey)
            stroke("BORDER", MINI.roadPx, ASPHALT, MINI.road, cx, cy, ex, ey)
            Ruta.miniLapShown = Ruta.miniLapShown + 1
        end
    end
    for k = n + 1, #lapLines do lapLines[k]:Hide() end
    local used = 0
    if lapFlag then
        local fx, fy = px(lapFlag)
        local d = math.sqrt(fx * fx + fy * fy)
        local ang, ahead = 0, RING_PX + MINI.flagPx
        if lapFlag.nx then
            local qx, qy = px(lapFlag.nx)
            if qx ~= fx or qy ~= fy then ang = math.atan2(qy - fy, qx - fx) end
        end
        if d > R then fx, fy, ahead = fx / d * R, fy / d * R, 0 end     -- lejos: en el borde, hacia donde queda
        lapFlag.px, lapFlag.py, lapFlag.edge = fx, fy, d > R
        Ruta.Checker(function(ox, oy, cell, white)
            used = used + 1
            local t = flagCells[used]
            if not t then
                t = lapHost:CreateTexture(nil, "OVERLAY")
                t:SetTexture("Interface\\Buttons\\WHITE8X8")
                flagCells[used] = t
            end
            local w = white and 0.95 or 0.06
            t:SetVertexColor(w, w, w, MINI.flag)
            t:SetSize(cell, cell)
            if t.SetRotation then t:SetRotation(ang) end
            t:ClearAllPoints()
            t:SetPoint("CENTER", lapHost, "CENTER", fx + ox, fy + oy)
            t:Show()
        end, ang, MINI.flagPx, 4, ahead)
    end
    for k = used + 1, #flagCells do flagCells[k]:Hide() end
end
-- rad: radio en píxeles. Un aro pequeño lleva la mitad de los puntitos; uno grande (una zona), todos y más separados.
local function shape(f, ring, c, rad, alpha)
    local dots = miniRings[f]
    if ring and not dots then
        dots = {}
        for i = 1, RING_DOTS do
            local d = f:CreateTexture(nil, "OVERLAY")
            d:SetTexture("Interface\\Buttons\\WHITE8X8")
            d:SetSize(2, 2)
            dots[i] = d
        end
        miniRings[f] = dots
    end
    if dots then
        rad = rad or RING_PX
        local use = rad > 10 and RING_DOTS or RING_DOTS / 2
        for i, d in ipairs(dots) do
            if ring and i <= use then
                local a = 2 * math.pi * i / use
                d:ClearAllPoints()
                d:SetPoint("CENTER", f, "CENTER", math.cos(a) * rad, math.sin(a) * rad)
                d:SetVertexColor(c[1], c[2], c[3], alpha or 1)
                d:Show()
            else
                d:Hide()
            end
        end
    end
    if ring then f.t:Hide() else f.t:Show() end
end

local function miniIcon(n, size, c, tex, x, y, edge, seg, live)
    local f = miniPool[n]
    if not f then
        f = CreateFrame("Frame", nil, Minimap)
        f.t = f:CreateTexture(nil, "OVERLAY")
        f.t:SetAllPoints()
        if f.SetFrameStrata then f:SetFrameStrata("MEDIUM") end                  -- por encima del minimapa y de sus adornos
        if f.SetFrameLevel and Minimap and Minimap.GetFrameLevel then f:SetFrameLevel((tonumber(Minimap:GetFrameLevel()) or 1) + 20) end
        miniPool[n] = f
    end
    f.t:SetTexture(tex or DOT)
    -- lo que se ve de cada marca: la flecha verde entera, las flechitas del camino y los grupos de alrededor, menos
    local a = live and MINI.first or seg and MINI.way or c == GREY and MINI.around or MINI.chain
    miniInfo[n] = { f = f, x = x, y = y, edge = edge, seg = seg, live = live, c = c, ring = not seg and not live, a = a }
    if miniTexts[f] then miniTexts[f]:SetText("") end
    shape(f, not seg and not live, c, nil, a)
    if not seg and not live then f.t:SetRotation(0) end
    f:SetSize(size, size)
    f.t:SetVertexColor(c[1], c[2], c[3], a)
    return f
end

-- Yardas del centro del minimapa a su borde, con el zoom que tengas
local function miniYards()
    if C_Minimap and C_Minimap.GetViewRadius then
        local ok, v = pcall(C_Minimap.GetViewRadius)
        if ok and type(v) == "number" and v > 0 then return v end
    end
    local z = Minimap and Minimap.GetZoom and Minimap:GetZoom()
    return ZOOM_YARDS[type(z) == "number" and z or 0] or ZOOM_YARDS[0]
end

-- Decide qué marcas hay: flechas por el camino desde donde estás y una marca por parada. Se rehace al cambiar las
-- paradas o al moverte unas 25 yardas; colocarlas en pantalla es cosa de Ruta.MiniTurn, que va más a menudo.
local function drawMini()
    local r, pos = Ruta.Map(chainMap), Ruta.pos
    miniWhy = not (Minimap and Minimap.GetWidth) and "no encuentro el minimapa"
        or not (OroborosDB and db().on) and "la ruta está apagada"
        or not r and "no hay grupos para este mapa"
        or not pos and "no sé dónde estás"
        or pos.map ~= chainMap and "estás en otro mapa que el de la ruta" or nil
    -- sin ninguna parada propuesta se pintan igual la vuelta y los grupos de alrededor, con sus contadores
    Ruta.miniNote = not miniWhy and not chain[1] and "no hay ninguna parada propuesta ahora (solo salen los grupos de alrededor)" or nil
    local key
    if not miniWhy then
        local parts = { chainMap, math.floor(pos.x * r.w / 25), math.floor(pos.y * r.h / 25) }
        for _, c in ipairs(chain) do parts[#parts + 1] = c.i .. (c.path and "v" .. #c.path or "") end
        if chain[1] and Ruta.Guided(chain[1].i) then parts[#parts + 1] = "pl" end
        if ns.RutaNodos then parts[#parts + 1] = "n" .. ns.RutaNodos.ver end
        parts[#parts + 1] = "m" .. tostring(Ruta.MiniLapOn() and (Ruta.Meta(chainMap) or 0))
        key = table.concat(parts, ":")
    end
    if key == miniKey then return end
    miniKey = key
    miniBuilt = miniBuilt + 1
    for k in pairs(miniInfo) do miniInfo[k] = nil end
    for _, f in pairs(miniPool) do f:Hide() end
    -- la vuelta va aparte: si fallara, las marcas de las paradas salen igual (y /oro ruta minimapa dice el error)
    local okl, errl = pcall(drawLap, not miniWhy and r or nil, pos)
    Ruta.miniErr = not okl and tostring(errl) or nil
    if miniWhy then return end
    local n, prev, inChain = 0, pos, {}
    -- Las marcas de un grupo según su forma: un aro en el centro (pequeño si es un punto fijo, del tamaño de la zona
    -- si la planta sale cada vez en un sitio) o un aro pequeño en cada punto de un racimo. La primera parada lleva
    -- además la flecha verde del borde, que apunta a donde hay que ir.
    local function stop(n, i, g, c, first)
        if (g.t == "c" or g.t == "z") and g.pts and #g.pts > 1 then
            for k, s in ipairs(g.pts) do
                n = n + 1
                -- verde: el minimapa dice que hay algo en ese punto; gris: su nodo está vacío
                local ps = ns.RutaNodos and ns.RutaNodos.PointState(chainMap, i, s[1], s[2])
                miniIcon(n, 12, ps == "here" and GREEN or ps == "empty" and GREY or c, nil, s[1], s[2], false)
                miniInfo[n].px0 = SPOT_PX
                if k == 1 then miniInfo[n].gi = i end
            end
            if first then
                n = n + 1
                local tx, ty = Ruta.Target(chainMap, i, pos.x, pos.y)
                miniIcon(n, 20, c, ARROW, tx, ty, true, nil, { x = tx, y = ty })
                miniInfo[n].only = true
            end
            return n
        end
        n = n + 1
        if first then       -- la flecha va a donde hay que ir: la planta a la vista, el punto de barrido o el centro
            local tx, ty = Ruta.Target(chainMap, i, pos.x, pos.y)
            miniIcon(n, 20, c, ARROW, tx, ty, true, nil, (tx == g.x and ty == g.y) and g or { x = tx, y = ty })
        else miniIcon(n, 16, c, nil, g.x, g.y, false) end
        miniInfo[n].gi = i
        if g.t == "z" then miniInfo[n].radYd = g.rad elseif g.t == "f" then miniInfo[n].px0 = SPOT_PX end
        return n
    end
    for k, c in ipairs(chain) do
        local g = r.g[c.i]
        local legs = {}                     -- también el primer tramo aunque guíe PathLab: estas siguen la vuelta
        for _, q in ipairs(c.path or {}) do legs[#legs + 1] = q end
        legs[#legs + 1] = g
        for _, q in ipairs(legs) do         -- las flechitas siguen el rodeo, si lo hay
            local steps = math.floor(Ruta.Yards(r, prev.x, prev.y, q.x, q.y) / DOT_YARDS)
            for st = 1, steps - 1 do
                if n >= DOTS_MAX then break end
                n = n + 1
                local f = st / steps
                miniIcon(n, MINI.wayPx, GOLD, ARROW, prev.x + (q.x - prev.x) * f, prev.y + (q.y - prev.y) * f, false,
                    Ruta.Bearing(r, prev.x, prev.y, q.x, q.y, 0))
            end
            prev = q
        end
        prev = g
        local turn = k == 1 and c.path and c.path[1]
        n = stop(n, c.i, g, k == 1 and GREEN or GOLD, k == 1 and not turn)
        if turn then                        -- con rodeo, la flecha verde apunta al punto por el que hay que pasar
            n = n + 1
            miniIcon(n, 20, GREEN, ARROW, turn.x, turn.y, true, nil, { x = turn.x, y = turn.y })
            miniInfo[n].only = true
        end
        inChain[c.i] = true
        prev = g
    end
    -- los demás grupos que tienes cerca, en gris, para ver su contador aunque la ruta no pase ahora por ellos
    local extra = 0
    for i, g in ipairs(r.g) do
        if extra >= AROUND_MAX then break end
        if not inChain[i] and (g.v or 0) > 0 and Ruta.Usable(g) and Ruta.Yards(r, pos.x, pos.y, g.x, g.y) <= AROUND then
            n, extra = stop(n, i, g, GREY, false), extra + 1
        end
    end
    Ruta.MiniTurn()
    Ruta.MiniCount()
end

-- El contador de cada grupo del minimapa: lo que le falta para reaparecer desde la última vez que lo recogiste o lo
-- viste vacío. Sin número: ya toca, o todavía no se sabe nada de él.
function Ruta.MiniCount()
    local r = Ruta.Map(chainMap)
    if not r then return end
    local now = time()
    for _, m in pairs(miniInfo) do
        if m.gi then
            local txt = Ruta.Count(chainMap, m.gi, now) or ""
            if txt ~= m.txt then
                m.txt = txt
                local fs = miniTexts[m.f]
                if not fs and txt ~= "" and m.f.CreateFontString then
                    fs = m.f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
                    if fs then
                        if fs.SetFont then fs:SetFont(ns.Style.NUM_FONT, MINI.countPx, "OUTLINE") end
                        if fs.SetAlpha then fs:SetAlpha(MINI.count) end
                        fs:SetPoint("TOP", m.f, "BOTTOM", 0, 6); miniTexts[m.f] = fs
                    end
                end
                if fs then fs:SetText(txt) end
            end
        end
    end
end

-- Coloca y gira las marcas del minimapa según dónde estás, el zoom y hacia dónde miras. Las flechas del camino
-- apuntan según su tramo; la verde, de ti a la primera parada, y se queda en el borde si está lejos. Si tienes
-- puesto que el minimapa gire contigo, todo gira al revés que tú.
function Ruta.MiniTurn()
    local r = Ruta.Map(chainMap)
    if not r or not (next(miniInfo) or lapSegs[1] or lapFlag) or not (Minimap and Minimap.GetWidth) then return end
    local map, x, y = ns.Farm.Position()
    if map ~= chainMap or not x then
        for _, m in pairs(miniInfo) do if m.shown ~= false then m.shown = false; m.f:Hide() end end
        for _, l in ipairs(lapLines) do l:Hide() end
        for _, t in ipairs(flagCells) do t:Hide() end
        return
    end
    local turn = 0
    if GetCVar and GetCVar("rotateMinimap") == "1" then
        local facing = GetPlayerFacing and GetPlayerFacing() or nil
        if type(facing) == "number" and not (issecretvalue and issecretvalue(facing)) then turn = facing end
    end
    local half = (tonumber(Minimap:GetWidth()) or 140) / 2
    local scale = half / miniYards()
    local cosT, sinT = math.cos(turn), math.sin(turn)
    for _, m in pairs(miniInfo) do
        local east, north = (m.x - x) * r.w, (y - m.y) * r.h
        local sx, sy = (east * cosT + north * sinT) * scale, (-east * sinT + north * cosT) * scale
        local d = math.sqrt(sx * sx + sy * sy)
        local show = true
        local want = m.radYd and math.max(RING_PX, m.radYd * scale) or m.px0 or RING_PX       -- radio del aro, en píxeles
        if m.live and not m.only then   -- la primera parada: flecha mientras está fuera del minimapa, aro cuando ya la tienes dentro
            local ring = d <= half * EDGE
            if ring ~= m.ring then m.ring = ring; m.pxr = ring and want or nil; shape(m.f, ring, m.c, want, m.a); m.rot = nil end
        end
        if m.ring and m.pxr ~= want then m.pxr = want; shape(m.f, true, m.c, want, m.a) end
        if m.only and d <= half * EDGE then show = false end     -- en un racimo, dentro del minimapa mandan sus aros
        if d > half * EDGE then
            if m.edge then sx, sy = sx / d * half * EDGE, sy / d * half * EDGE else show = false end
        end
        if show then
            if sx ~= m.px or sy ~= m.py then
                m.px, m.py = sx, sy
                m.f:ClearAllPoints()
                m.f:SetPoint("CENTER", Minimap, "CENTER", sx, sy)
            end
            if m.seg or (m.live and not m.ring) then
                local a = (m.seg or Ruta.Bearing(r, x, y, m.live.x, m.live.y, 0)) - turn
                if a ~= m.rot then m.rot = a; m.f.t:SetRotation(a) end
            end
        end
        if show ~= m.shown then
            m.shown = show
            if show then m.f:Show() else m.f:Hide() end
        end
    end
    placeLap(r, x, y, scale, cosT, sinT, half)
end
Ruta._mini = miniInfo
function Ruta._miniBuilt() return miniBuilt end

-- /oro ruta minimapa: rehace el minimapa a la vista y dice por qué no sale nada, si no sale
function Ruta.MiniCheck(quiet)
    miniKey = false
    local ok, err = pcall(drawMini)
    if quiet then return end
    if not ok then ns.Print("Ruta, minimapa: error al dibujar: " .. tostring(err)) return end
    if miniWhy then ns.Print("Ruta, minimapa: no se dibuja porque " .. miniWhy .. ".") return end
    local all, shown = 0, 0
    for _, m in pairs(miniInfo) do all = all + 1; if m.shown then shown = shown + 1 end end
    if Ruta.miniErr then ns.Print("Ruta, minimapa: la vuelta no se ha podido pintar: " .. Ruta.miniErr) end
    if Ruta.miniNote then ns.Print("Ruta, minimapa: " .. Ruta.miniNote .. ".") end
    ns.Print(("Ruta, minimapa: %d marcas, %d dentro del minimapa ahora (mapa %s, %d paradas, %d yardas hasta el borde).")
        :format(all, shown, tostring(chainMap), #chain, miniYards()))
end

Ruta._drawMini = drawMini     -- para las pruebas: sin pcall, los errores se ven

-- El mapa grande (RutaMapa.lua) y la barra (RutaBarra.lua) se pintan en sus archivos
function Ruta.HookMap() return false end

local function start()
    Ruta.HookMap()
    if ticker then ticker:Show() return end
    ticker = CreateFrame("Frame")
    local acc, fast = 0, 0
    ticker:SetScript("OnUpdate", function(_, elapsed)
        acc, fast = acc + (elapsed or 0), fast + (elapsed or 0)
        if fast >= 0.1 then fast = 0; pcall(Ruta.Arrow); pcall(Ruta.MiniTurn) end
        if acc >= TICK then acc = 0; Ruta.Tick() end
    end)
end

function Ruta.On() return OroborosDB and db().on and true or false end

function Ruta.Toggle(on)
    local d = db()
    if on == nil then on = not d.on end
    d.on = on and true or false
    if d.on then
        d.mapT, d.mapOff = time(), nil
        Ruta.Rebuild()
        start()
        local map = ns.Farm.Position()
        local r = Ruta.Map(map)
        if r then
            local n, own = 0, 0
            for _, g in ipairs(r.g) do
                if Ruta.Usable(g) then
                    n = n + 1
                    if g.o ~= "gm" then own = own + 1 end
                end
            end
            ns.Print(("Ruta encendida: %d grupos en este mapa%s. Montado vas a %.1f yd/s.%s")
                :format(n, db().ext and (", %d con datos tuyos"):format(own) or ", todos con datos tuyos", Ruta.Speed(),
                    Ruta.PathLab() and " El camino lo pinta PathLab." or ""))
        else
            ns.Print("Ruta encendida. Todavía no hay grupos para este mapa: recoge aquí y pasa el vigilante.")
        end
        Ruta.Tick(true)
    else
        if ticker then ticker:Hide() end
        if ns.RutaNodos then pcall(ns.RutaNodos.WatchEnd) end       -- una observación a medias se cierra con su resumen
        chain, chainMap, inside, looked = {}, nil, {}, {}
        pcall(Ruta.Guide)           -- quita el destino que tuviera puesto en PathLab
        Ruta.Draw()
        ns.Print("Ruta apagada.")
    end
    if ns.Nodos then ns.Nodos.Paint() end
end

function Ruta.Command(rest)
    rest = (rest or ""):lower()
    if rest == "vacio" or rest == "vacío" then Ruta.Empty()
    elseif rest == "mirar" then ns.Mirar.Run()        -- a mano: una lectura del minimapa, contada en el chat
    elseif rest == "mirar auto" then
        local d = db()
        if d.auto == false then d.auto = nil else d.auto = false end
        ns.Print(d.auto == false and "Ruta: ya no leo el minimapa solo; las paradas se dan por vacías al pasar de largo."
            or "Ruta: leo el minimapa solo, nodo a nodo, cuando tienes el ratón quieto y sin botones pulsados.")
    elseif rest == "capa" then ns.RutaCapa.Command("reset")       -- como siempre: contadores a cero, a mano
    elseif rest:match("^capa ") then ns.RutaCapa.Command(rest)
    elseif rest == "observar" then ns.RutaNodos.Watch()
    elseif rest:match("^sali[oó]") then ns.RutaNodos.Manual("a", tonumber(rest:match("(%d+)$")))
    elseif rest:match("^otro") then ns.RutaNodos.Manual("o", tonumber(rest:match("(%d+)$")))
    elseif rest == "reves" or rest == "revés" then Ruta.Reverse()
    elseif rest:match("^medir") then ns.RutaMedir.Command(rest:match("^medir%s*(.*)$"))
    elseif rest == "pathlab" then
        local d = db()
        if d.pathlab == false then d.pathlab = nil else d.pathlab = false end
        Ruta.Tick(true)
        ns.Print(d.pathlab == false and "Ruta: sin PathLab; las líneas y las yardas son las de Oroboros."
            or type(PathlabAPI) == "table" and "Ruta: la siguiente parada se pasa a PathLab, que pinta el camino real."
            or "Ruta: PathLab no está cargado; en cuanto lo esté, la siguiente parada se le pasa como destino.")
    elseif rest == "plegar" then
        Ruta.Fold()
        if not db().on then ns.Print("Ruta: panel cerrado. No leo el minimapa ni pinto nada hasta que lo abras (clic en el icono).") end
    elseif rest == "modo" then
        local d = db()
        d.mode = d.mode ~= "mejor" and "mejor" or nil
        ns.Print(d.mode and "Ruta: a lo mejor de cada momento (salta de un lado a otro si compensa)."
            or "Ruta: en vuelta, siempre por el mismo circuito.")
        Ruta.Tick(true)
    elseif rest == "vuelta" then
        local map = ns.Farm.Position()
        local c = Ruta.Circuit(map)
        if not c or #c.ord == 0 then ns.Print("Ruta: todavía no hay circuito para este mapa.") return end
        ns.Print(("Ruta: la vuelta tiene %d paradas y %d yardas: unos %s de camino, sin contar lo que tardas en recoger.")
            :format(#c.ord, c.yards, clock(c.yards / Ruta.Speed())))
        ns.Print("Ruta: " .. Ruta.LapAdvice(map))
        local r, st5 = Ruta.Map(map), Ruta.LapStats(map)
        if r and r.ls and st5 then
            ns.Print(("Ruta: prevista %s por vuelta; medida %s (%+d %%)."):format(clock(r.ls), clock(st5.secs),
                math.floor((st5.secs / math.max(1, r.ls) - 1) * 100 + 0.5)))
        elseif r and r.ls then ns.Print(("Ruta: prevista %s por vuelta, con lo que se tarda en recoger."):format(clock(r.ls))) end
        local cut = Ruta.Cut()
        if cut then
            ns.Print(("Ruta: %s hasta %d yardas; más lejos, montura (%.1f yd/s y %d s de invocarla)."):format(
                Ruta.Form() and "forma de viaje" or "a pie", math.floor(cut + 0.5), Ruta.Speed(), MOUNT_CAST))
        end
    elseif rest == "minimapa" then Ruta.MiniCheck()
    elseif rest == "externos" then
        local d = db()
        d.ext = not d.ext
        Ruta.Rebuild(); Ruta.Tick(true)
        ns.Print(d.ext and "Ruta: entran también los grupos de GatherMate2 donde no has recogido nada (en gris)."
            or "Ruta: solo los grupos donde has recogido o cazado tú.")
    elseif rest == "" then Ruta.Toggle()
    elseif rest:match("^alcance") then
        local n = tonumber(rest:match("^alcance%s+(%d+)$"))
        if n and n >= 20 and n <= 300 then db().reach = n end
        ns.Print(("Ruta: un grupo se da por visto a %d yardas (lo que alcanza tu rastreo en el minimapa). "
            .. "Para cambiarlo: /oro ruta alcance <20-300>."):format(Ruta.Reach()))
        local sight = ns.Mirar and ns.Mirar.Sight and ns.Mirar.Sight() or Ruta.Reach()
        if not db().reach and sight > Ruta.Reach() then
            ns.Print(("Ruta: la lectura del minimapa ya ha visto plantas a %d yardas: de ahí para dentro, si no ve nada da el nodo por vacío."):format(sight))
        end
    else ns.Print("uso: /oro ruta (enciende o apaga) · vacio · reves · vuelta · modo · plegar · pathlab · medir · alcance <yardas> · capa · capa auto · mirar · mirar auto · observar · salio · otro") end
end

ns.On("PLAYER_REGEN_DISABLED", function() combatAt = time() end)
ns.On("PLAYER_REGEN_ENABLED", function() if combatAt then combat = combat + (time() - combatAt); combatAt = nil end end)
-- El panel abierto o cerrado es de cada personaje: al entrar con otro se guarda cómo lo dejó el anterior y se
-- pone como lo dejó este (cerrado si es la primera vez que entra).
function Ruta.CharSwap()
    if not OroborosDB then return end
    local d, key = db(), ns.CharKey()
    if d.char == nil then d.char = key return end
    if d.char == key then return end
    d.byChar = d.byChar or {}
    d.byChar[d.char] = d.on and true or false
    d.on = d.byChar[key] and true or false
    d.char = key
    return true
end

ns.On("PLAYER_ENTERING_WORLD", function()
    pcall(Ruta.CharSwap)
    -- lo guardado con la barra plegada y la ruta encendida (antes del 28/12) pasa a cerrado
    if OroborosDB and db().fold then Ruta.Fold(true) end
    if OroborosDB and db().on then Ruta.Rebuild(); start(); Ruta.Tick(true) end
end)
Ruta.HookMap()
