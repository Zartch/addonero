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
    local w0, w1 = Ruta.Window(map, i)
    if not w0 then return Ruta.Prob(last[map] and last[map][i], g.r, at) end
    if at >= w1 then return 1 elseif at <= w0 then return 0 end
    return (at - w0) / (w1 - w0)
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
    last, legs, st, circ, lapS = {}, {}, {}, {}, nil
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
                        if p >= WAY_PROB then via, vd, vp = i, d1, p end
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

-- El circuito de un mapa: { ord = { grupos en orden }, pos = { [grupo] = puesto }, yards = largo }. Vecino más
-- cercano desde el de más al norte y al oeste, y mejora por intercambio de tramos (2-opt).
function Ruta.Circuit(map)
    local r = Ruta.Map(map)
    if not r then return nil end
    local ids = {}
    for i, g in ipairs(r.g) do if inLap(g) then ids[#ids + 1] = i end end
    local key = #r.g .. ":" .. #ids
    local c = circ[map]
    if c and c.key == key and c.r == r then return c end
    local function d(a, b)
        return Ruta.PathYards(r, r.g[a].x, r.g[a].y, Ruta.Via(map, a, b), r.g[b].x, r.g[b].y)
    end
    local ord, n = {}, 0
    if r.lap then
        -- La vuelta viene hecha del panel (orden a mano, zonas prohibidas, ajuste a la reaparición): se respeta.
        -- Solo se añaden los grupos provisionales de esta sesión, donde menos desvían.
        local has = {}
        for _, i in ipairs(r.lap) do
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
                            if p >= WAY_PROB and ready(j, te) then via, vd, vp = j, d1, p end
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

local function closeLap(t)
    if lapS.stops < LAP_MIN then return end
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
    if lapS and (lapS.map ~= map or t - lapS.t > LAP_IDLE) then lapS = nil end
    if lapS and i ~= lapS.i and lapS.seen[i] and lapS.stops >= math.max(LAP_MIN, math.floor(#c.ord / 2)) then
        closeLap(t)
        lapS = nil
    end
    lapS = lapS or { map = map, t0 = t, stops = 0, hits = 0, n = 0, run = 0, seen = {}, hit = {} }
    local l = lapS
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
    if l.run >= l.need and not l.warned then
        l.warned = true
        local alt = Ruta.Elsewhere()
        ns.Print(("Ruta: %d paradas seguidas vacías. Puede que lleves a alguien delante: prueba la vuelta al revés "
            .. "(botón «Revés»)%s."):format(l.run, alt and (", o cambia de sitio: " .. alt) or ""))
    end
end

function Ruta.LapState() return lapS end

-- La parada i está barrida (has llegado a su punto de barrido y no se ve nada): la vuelta sigue por la siguiente,
-- sin esperar a que te alejes. No cuenta como vacía: eso lo dirá el minimapa o el pasar de largo.
function Ruta.Pass(map, i, t)
    local c = Ruta.Circuit(map)
    if not c or not c.pos[i] then return false end
    if lapS and (lapS.map ~= map or t - lapS.t > LAP_IDLE) then lapS = nil end
    lapS = lapS or { map = map, t0 = t, stops = 0, hits = 0, n = 0, run = 0, seen = {}, hit = {} }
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
    if s.fill < FILL_LOW then
        return head .. " Vas más rápido que la reaparición: alarga la vuelta o alterna con otro sitio."
    elseif s.fill >= FILL_HIGH then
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
local function arrivals(map, x, y, now)
    local r = Ruta.Map(map)
    local reach = Ruta.Reach()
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
local GOLD, GREY, GREEN = { 1, 0.82, 0 }, { 0.62, 0.62, 0.62 }, { 0.2, 1, 0.2 }
local DOT = "Interface\\CHARACTERFRAME\\TempPortraitAlphaMaskSmall"     -- un círculo blanco: se tiñe
local hud, overlay, ticker
local pool = { tex = {}, txt = {}, line = {} }
local used = { tex = 0, txt = 0, line = 0 }

local function clock(secs)
    if secs < 60 then return ("%ds"):format(math.max(0, secs)) end
    return ("%dm"):format(math.floor(secs / 60 + 0.5))
end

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

local function names(g)
    local out = {}
    for _, id in ipairs(g.it or {}) do out[#out + 1] = ns.DB.ItemName(id) end
    if #out == 0 then return g.k == "k" and "criaturas" or "nodos" end
    return table.concat(out, ", ")
end

----------------------------------------------------------------------
-- PathLab (addon aparte, opcional): conoce el terreno y da el camino real a pie. Si está instalado, la siguiente
-- parada se le pasa como destino por su API pública (PathlabAPI) y la línea, las yardas y la esquina a la que
-- apunta la flecha son las suyas. Sin él, o con /oro ruta pathlab apagado, todo va como siempre.
----------------------------------------------------------------------
local OWNER = "Oroboros"
local CORNER = 15           -- yardas: la flecha apunta a la primera esquina del camino que esté más lejos que esto
local guide                 -- { key, id, i, yards, cx, cy }: el destino puesto en PathLab y lo que contesta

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
    local tx, ty = Ruta.Target(chainMap, c.i, pos.x, pos.y)
    local key = chainMap .. ":" .. c.i .. ":" .. math.floor(tx * 1e4) .. ":" .. math.floor(ty * 1e4)
    if not guide or guide.key ~= key or not g then
        local ok, done, id = pcall(a.SetGoal, chainMap, tx, ty, ("%d. %s"):format(c.i, names(r.g[c.i])), { owner = OWNER })
        if not (ok and done) then guideClear() return nil end
        guide = { key = key, id = id, i = c.i }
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

-- Texto del aviso: la siguiente parada y lo que viene detrás
function Ruta.Summary()
    if ns.RutaNodos and ns.RutaNodos.Watching() then return ns.RutaNodos.WatchLines(time()) end
    local r = Ruta.Map(chainMap)
    if not r then return "Sin ruta para este mapa todavía.", "" end
    local c = chain[1]
    if not c then
        local soon, now = nil, time()
        for i, g in ipairs(r.g) do
            local due = Ruta.Usable(g) and (g.v or 0) > 0 and Ruta.Due(chainMap, i)
            if due and (not soon or due < soon) then soon = due end
        end
        if soon then return "Nada listo todavía.", ("Lo primero, en %s."):format(clock(math.max(0, soon - now))) end
        return "Nada que valga la pena ahora mismo.", ""
    end
    local g = r.g[c.i]
    local p = Ruta.pos
    local tx, ty = Ruta.Target(chainMap, c.i, p and p.x, p and p.y)
    local yards = p and Ruta.PathYards(r, p.x, p.y, c.path, tx, ty) or 0
    local kind = g.t == "c" and (" · racimo ×%d"):format(g.n or 2) or g.t == "z" and " · zona" or g.t == "f" and " · punto fijo" or ""
    if c.more and pend then kind = (" · racimo, llevas %d de %d"):format(pend.n, g.n or 2) end
    local line1 = ("%d. %s%s"):format(c.i, names(g), kind)
    local _, robbed = Ruta.Left(chainMap, c.i, time())
    local gd, eta = Ruta.Guided(c.i), c.eta
    if gd then yards, eta = gd.yards, Ruta.Travel(gd.yards) end      -- el camino real, por el terreno
    local line2 = ("%d yd · %s · %d %%%s"):format(yards, clock(eta), math.floor(c.p * 100 + 0.5),
        (gd and " · PathLab" or c.path and " · con rodeo" or "") .. (robbed and " · expoliado" or g.o == "gm" and " · sin datos tuyos" or "")
        .. (c.seen and " · a la vista" or "") .. (Ruta.Form() and (" · " .. Ruta.Mode(yards)) or "")
        .. (ns.RutaNodos and ns.RutaNodos.Selective(chainMap) and " · se llevan lo caro" or ""))
    return line1, line2
end

local function buildHud()
    hud = CreateFrame("Frame", "OroborosRutaHUD", UIParent, BackdropTemplateMixin and "BackdropTemplate" or nil)
    hud:SetSize(576, 62)
    hud:SetPoint("TOP", UIParent, "TOP", 0, -120)
    hud:SetMovable(true); hud:EnableMouse(true); hud:RegisterForDrag("LeftButton")
    hud:SetScript("OnDragStart", hud.StartMoving)
    hud:SetScript("OnDragStop", hud.StopMovingOrSizing)
    if hud.SetBackdrop then
        hud:SetBackdrop({ bgFile = "Interface\\Buttons\\WHITE8X8" })
        hud:SetBackdropColor(0, 0, 0, 0.55)
    end
    hud.arrow = hud:CreateTexture(nil, "OVERLAY")          -- apunta a la siguiente parada según hacia dónde miras
    hud.arrow:SetTexture("Interface\\Minimap\\MiniMap-QuestArrow")
    hud.arrow:SetSize(36, 36)
    hud.arrow:SetPoint("LEFT", 4, 0)
    hud.l1 = hud:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
    hud.l1:SetPoint("TOPLEFT", 44, -7); hud.l1:SetWidth(238); hud.l1:SetJustifyH("LEFT"); hud.l1:SetWordWrap(false)
    hud.l2 = hud:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    hud.l2:SetPoint("TOPLEFT", 44, -24); hud.l2:SetWidth(238); hud.l2:SetJustifyH("LEFT"); hud.l2:SetWordWrap(false)
    hud.l3 = hud:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")        -- el ritmo de la sesión
    hud.l3:SetPoint("TOPLEFT", 44, -41); hud.l3:SetWidth(238); hud.l3:SetJustifyH("LEFT"); hud.l3:SetWordWrap(false)
    local rv = CreateFrame("Button", nil, hud, "UIPanelButtonTemplate")          -- la vuelta, en el otro sentido
    rv:SetSize(56, 22); rv:SetPoint("RIGHT", -164, 0); rv:SetText("Revés")
    rv:SetScript("OnClick", function() Ruta.Reverse() end)
    hud.rev = rv
    local b = CreateFrame("Button", nil, hud, "UIPanelButtonTemplate")
    b:SetSize(52, 22); b:SetPoint("RIGHT", -28, 0); b:SetText("Vacío")
    b:SetScript("OnClick", function() Ruta.Empty() end)
    hud.empty = b
    -- modo observación: lo que el addon no puede ver se apunta con estos dos (ocupan el sitio de «Revés» y «Vacío»)
    local wo = CreateFrame("Button", nil, hud, "UIPanelButtonTemplate")
    wo:SetSize(66, 22); wo:SetPoint("RIGHT", -164, 0); wo:SetText("Ha salido")
    wo:SetScript("OnClick", function() ns.RutaNodos.Manual("a") end)
    wo:Hide()
    hud.wOut = wo
    local wt = CreateFrame("Button", nil, hud, "UIPanelButtonTemplate")
    wt:SetSize(52, 22); wt:SetPoint("RIGHT", -28, 0); wt:SetText("Otro")
    wt:SetScript("OnClick", function() ns.RutaNodos.Manual("o") end)
    wt:Hide()
    hud.wOther = wt
    -- el interruptor de todo lo de los nodos (Nodos.lua) va en la misma barra, a la izquierda de «Vacío»
    local n = ns.Style.Button(hud, "Nodos", 76, 22, "neutral")
    n:SetPoint("RIGHT", -84, 0)
    n:SetScript("OnClick", function() ns.Nodos.Toggle() end)
    hud.nodos = n
    -- recoge la barra en el icono sin apagar la ruta: el minimapa y el mapa siguen marcándola
    local f = CreateFrame("Button", nil, hud, "UIPanelButtonTemplate")
    f:SetSize(20, 22); f:SetPoint("RIGHT", -4, 0); f:SetText("–")
    f:SetScript("OnClick", function() Ruta.Fold(true) end)
    hud.fold = f
    -- empieza o termina una observación de las paradas que tienes a la vista (lo mismo que /oro ruta observar)
    local ob = CreateFrame("Button", nil, hud, "UIPanelButtonTemplate")
    ob:SetSize(64, 22); ob:SetPoint("RIGHT", -224, 0); ob:SetText("Observar")
    ob:SetScript("OnClick", function() ns.RutaNodos.Watch() end)
    hud.watch = ob
end

-- Con la ruta apagada, o plegada con su botón «–», la barra se recoge en un icono; un clic la despliega (y enciende
-- la ruta si estaba apagada). Se arrastra.
local icon
local function buildIcon()
    icon = CreateFrame("Button", "OroborosRutaIcono", UIParent)
    icon:SetSize(30, 30)
    icon:SetPoint("TOP", UIParent, "TOP", 0, -120)
    icon:SetMovable(true); icon:RegisterForDrag("LeftButton")
    icon:SetScript("OnDragStart", icon.StartMoving)
    icon:SetScript("OnDragStop", icon.StopMovingOrSizing)
    local t = icon:CreateTexture(nil, "ARTWORK")
    t:SetAllPoints(icon)
    t:SetTexture("Interface\\Icons\\Trade_Herbalism")
    icon:SetScript("OnClick", function() Ruta.Unfold() end)
    icon:SetScript("OnEnter", function(self)
        if not GameTooltip then return end
        GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
        GameTooltip:SetText("Oroboros: ruta de nodos")
        GameTooltip:AddLine(Ruta.On() and "Clic: desplegar la barra. La ruta sigue encendida." or "Clic: desplegar la barra y encender la ruta.", 1, 1, 1)
        GameTooltip:AddLine("Arrastrar: mover. /oro nodos boton lo quita.", 0.7, 0.7, 0.7)
        GameTooltip:Show()
    end)
    icon:SetScript("OnLeave", function() if GameTooltip then GameTooltip:Hide() end end)
end
function Ruta.Icon() return icon end
function Ruta.Unfold()                              -- el clic en el icono
    if not OroborosDB then return end
    db().fold = nil
    if db().on then Ruta.Draw() else Ruta.Toggle(true) end
end
-- Pliega (o despliega) la barra con la ruta encendida: /oro ruta plegar y el botón «–»
function Ruta.Fold(on)
    if not OroborosDB then return end
    local d = db()
    if on == nil then on = not d.fold end
    d.fold = on and true or nil
    Ruta.Draw()
end

-- La barra, hecha si hace falta (Nodos.lua pinta su botón en ella)
function Ruta.Hud()
    if not hud and OroborosDB then pcall(buildHud) end
    return hud
end

local function get(kind, make)
    used[kind] = used[kind] + 1
    local o = pool[kind][used[kind]]
    if not o then o = make(); pool[kind][used[kind]] = o end
    o:Show()
    return o
end

local function dot(cw, ch, g, size, c, alpha)
    local t = get("tex", function() return overlay:CreateTexture(nil, "ARTWORK") end)
    t:SetTexture(DOT)
    t:SetVertexColor(c[1], c[2], c[3], alpha or 1)
    t:SetSize(size, size)
    t:ClearAllPoints()
    t:SetPoint("CENTER", overlay, "TOPLEFT", g.x * cw, -g.y * ch)
    return t
end

local function line(cw, ch, a, b, thick, c, alpha)
    local l = get("line", function() return overlay:CreateLine(nil, "BACKGROUND") end)
    l:SetColorTexture(c[1], c[2], c[3], alpha)
    l:SetThickness(thick)
    l:SetStartPoint("TOPLEFT", overlay, a.x * cw, -a.y * ch)
    l:SetEndPoint("TOPLEFT", overlay, b.x * cw, -b.y * ch)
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

-- El botón del mapa grande: fuera del lienzo, para que no cambie de tamaño al acercar el mapa
local mapBtn
local function mapButton()
    if not mapBtn then
        local host = WorldMapFrame.ScrollContainer or WorldMapFrame
        mapBtn = CreateFrame("Button", "OroborosRutaMapa", host)
        mapBtn:SetSize(28, 28)
        mapBtn:SetPoint("BOTTOMLEFT", host, "BOTTOMLEFT", 10, 10)
        mapBtn:SetFrameStrata("HIGH")
        mapBtn.tex = mapBtn:CreateTexture(nil, "ARTWORK")
        mapBtn.tex:SetAllPoints(mapBtn)
        mapBtn.tex:SetTexture("Interface\\Icons\\Trade_Herbalism")
        mapBtn:SetScript("OnClick", function() Ruta.MapToggle() end)
        mapBtn:SetScript("OnEnter", function(self)
            if not GameTooltip then return end
            GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
            GameTooltip:AddLine("Ruta de Oroboros en el mapa")
            GameTooltip:AddLine(Ruta.MapShown() and "Clic: quitarla del mapa." or "Clic: pintarla en el mapa.", 1, 1, 1)
            GameTooltip:AddLine("Se quita sola a los 30 min sin recoger y vuelve al recoger.", 0.7, 0.7, 0.7)
            GameTooltip:Show()
        end)
        mapBtn:SetScript("OnLeave", function() if GameTooltip then GameTooltip:Hide() end end)
    end
    local on = OroborosDB and db().on
    if on then mapBtn:Show() else mapBtn:Hide() end
    local shown = Ruta.MapShown()
    if mapBtn.tex.SetDesaturated then mapBtn.tex:SetDesaturated(not shown) end
    mapBtn:SetAlpha(shown and 1 or 0.6)
    Ruta.mapBtnOn = on and shown or false
    return mapBtn
end
function Ruta.MapButton() return mapBtn end

-- El mapa grande: cada grupo con el tiempo que le queda, la vuelta base y las paradas siguientes
local function drawMap()
    if not (WorldMapFrame and WorldMapFrame.IsShown and WorldMapFrame:IsShown() and WorldMapFrame.GetMapID) then return end
    local canvas = WorldMapFrame.GetCanvas and WorldMapFrame:GetCanvas()
    if not canvas then return end
    if not overlay then
        overlay = CreateFrame("Frame", nil, canvas)
        overlay:SetAllPoints(canvas)
        overlay:SetFrameLevel((canvas:GetFrameLevel() or 1) + 3000)
    end
    for kind, list in pairs(pool) do
        for i = 1, #list do list[i]:Hide() end
        used[kind] = 0
    end
    local map = WorldMapFrame:GetMapID()
    pcall(mapButton)
    Ruta.mapLabels = {}
    local r = OroborosDB and db().on and Ruta.MapShown() and Ruta.Map(map)
    if not r then overlay:Hide() return end
    overlay:Show()
    local cw, ch = canvas:GetWidth() or 0, canvas:GetHeight() or 0
    if cw <= 0 or ch <= 0 then return end
    local unit = cw / 1000      -- los tamaños van con el lienzo, que mide unas 1.000 unidades de ancho
    local now, lasts = time(), last[map] or {}
    if overlay.CreateLine then
        local loop, c = {}, Ruta.Circuit(map)           -- la vuelta, en blanco fino
        for _, i in ipairs(c and c.ord or {}) do loop[#loop + 1] = r.g[i] end
        Ruta.mapVia = 0                                 -- trozos de rodeo pintados (para las pruebas)
        for k = 1, #loop do
            if #loop > 1 then
                local prev = loop[k]
                for _, q in ipairs(Ruta.Via(map, c.ord[k], c.ord[k % #loop + 1]) or {}) do
                    line(cw, ch, prev, q, 1.2 * unit, { 1, 1, 1 }, 0.22)
                    prev, Ruta.mapVia = q, Ruta.mapVia + 1
                end
                line(cw, ch, prev, loop[k % #loop + 1], 1.2 * unit, { 1, 1, 1 }, 0.22)
            end
        end
        if chainMap == map and Ruta.pos and Ruta.pos.map == map then
            local prev = Ruta.pos
            for k, c in ipairs(chain) do
                local g = r.g[c.i]
                if not (k == 1 and Ruta.Guided(c.i)) then       -- el primer tramo lo pinta PathLab si guía él
                    for _, q in ipairs(c.path or {}) do
                        line(cw, ch, prev, q, 3 * unit, GOLD, 0.9)
                        prev = q
                    end
                    line(cw, ch, prev, g, 3 * unit, GOLD, 0.9)
                end
                prev = g
            end
        end
    end
    -- Los textos, siempre del mismo tamaño en pantalla aunque acerques el mapa (el lienzo cambia de escala)
    local zoom = tonumber(canvas.GetScale and canvas:GetScale()) or 1
    if zoom <= 0 then zoom = 1 end
    local function text(str, size, c, anchor, x, y)
        local f = get("txt", function() return overlay:CreateFontString(nil, "OVERLAY") end)
        if f.SetFont then f:SetFont(STANDARD_TEXT_FONT or "Fonts\\FRIZQT__.TTF", size / zoom, "OUTLINE") end
        f:SetText(str)
        if f.SetTextColor then f:SetTextColor(c[1], c[2], c[3]) end
        f:ClearAllPoints()
        f:SetPoint(anchor, overlay, "TOPLEFT", x, y)
        return f
    end
    local order, etas = {}, {}
    if chainMap == map then for n, c in ipairs(chain) do order[c.i], etas[c.i] = n, c.eta end end
    Ruta.mapLabels, Ruta.mapSpots = {}, 0
    for i, g in ipairs(r.g) do if Ruta.Usable(g) then
        local left, robbed, ready = Ruta.Left(map, i, now)
        if ready or order[i] == 1 then dot(cw, ch, g, 15 * unit, GREEN) end
        dot(cw, ch, g, 10 * unit, g.o == "gm" and GREY or GOLD)
        -- arriba, en dorado: el orden de la ruta y lo que tardas en llegar. Abajo: cuándo reaparece.
        local up, down, dc = nil, nil, GREY
        if order[i] then up = ("%dº · llegas en %s"):format(order[i], clock(etas[i])) end
        if left then
            down, dc = (robbed and "expoliado · " or "") .. "sale en " .. left, robbed and { 1, 0.3, 0.3 } or { 1, 0.55, 0.2 }
        elseif ready then down, dc = "listo", GREEN end
        -- la forma del grupo: zona (círculo con su radio), racimo (círculo y un punto por sitio) o punto fijo
        local kind = g.t == "c" and ("racimo ×%d"):format(g.n or 2) or g.t == "z" and "zona" or g.t == "f" and "fijo" or nil
        if kind then down = kind .. (down and " · " .. down or "") end
        if (g.t == "z" or g.t == "c") and overlay.CreateLine and (g.rad or 0) > 0 then
            local rx, ry, prevp = g.rad / r.w, g.rad / r.h, nil
            for k = 0, 20 do
                local a = 2 * math.pi * k / 20
                local pt = { x = g.x + math.cos(a) * rx, y = g.y + math.sin(a) * ry }
                if prevp then line(cw, ch, prevp, pt, 1 * unit, g.o == "gm" and GREY or GOLD, 0.55) end
                prevp = pt
            end
        end
        -- cada sitio donde la has cogido: en un racimo y también en una zona (la planta salta de uno a otro, y sin
        -- esto el sitio donde acabas de recoger no salía en el mapa: solo el centro de la zona, que puede caer lejos)
        if g.t == "c" or g.t == "z" then
            for _, sp in ipairs(g.pts or {}) do
                local ps = ns.RutaNodos and ns.RutaNodos.PointState(map, i, sp[1], sp[2])
                dot(cw, ch, { x = sp[1], y = sp[2] }, 6 * unit, ps == "here" and GREEN or ps == "empty" and GREY or GOLD)
                Ruta.mapSpots = (Ruta.mapSpots or 0) + 1
            end
        end
        Ruta.mapLabels[i] = { up = up, down = down }
        if up then text(up, 12, GOLD, "BOTTOM", g.x * cw, -g.y * ch + 9 * unit) end
        if down then text(down, 11, dc, "TOP", g.x * cw, -g.y * ch - 9 * unit) end
    end end
    local key = text("Ruta de Oroboros · dorado: orden y lo que tardas en llegar · naranja: lo que falta para que reaparezca · rojo: expoliado "
        .. "(~ supuesto) · verde: listo · sin texto: aún no has pasado", 11, { 1, 1, 1 }, "TOPLEFT", 8 * unit, -8 * unit)
    if key.SetJustifyH then key:SetJustifyH("LEFT") end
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
-- rad: radio en píxeles. Un aro pequeño lleva la mitad de los puntitos; uno grande (una zona), todos y más separados.
local function shape(f, ring, c, rad)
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
                d:SetVertexColor(c[1], c[2], c[3])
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
    miniInfo[n] = { f = f, x = x, y = y, edge = edge, seg = seg, live = live, c = c, ring = not seg and not live }
    if miniTexts[f] then miniTexts[f]:SetText("") end
    shape(f, not seg and not live, c)
    if not seg and not live then f.t:SetRotation(0) end
    f:SetSize(size, size)
    f.t:SetVertexColor(c[1], c[2], c[3])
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
        or not chain[1] and "no hay ninguna parada propuesta ahora"
        or not pos and "no sé dónde estás"
        or pos.map ~= chainMap and "estás en otro mapa que el de la ruta" or nil
    local key
    if not miniWhy then
        local parts = { chainMap, math.floor(pos.x * r.w / 25), math.floor(pos.y * r.h / 25) }
        for _, c in ipairs(chain) do parts[#parts + 1] = c.i .. (c.path and "v" .. #c.path or "") end
        if chain[1] and Ruta.Guided(chain[1].i) then parts[#parts + 1] = "pl" end
        if ns.RutaNodos then parts[#parts + 1] = "n" .. ns.RutaNodos.ver end
        key = table.concat(parts, ":")
    end
    if key == miniKey then return end
    miniKey = key
    miniBuilt = miniBuilt + 1
    for k in pairs(miniInfo) do miniInfo[k] = nil end
    for _, f in pairs(miniPool) do f:Hide() end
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
        local legs, guided = {}, k == 1 and Ruta.Guided(c.i)
        for _, q in ipairs(c.path or {}) do legs[#legs + 1] = q end
        legs[#legs + 1] = g
        if guided then legs = {} end        -- el primer tramo lo pinta PathLab con su línea
        for _, q in ipairs(legs) do         -- las flechitas siguen el rodeo, si lo hay
            local steps = math.floor(Ruta.Yards(r, prev.x, prev.y, q.x, q.y) / DOT_YARDS)
            for st = 1, steps - 1 do
                if n >= DOTS_MAX then break end
                n = n + 1
                local f = st / steps
                miniIcon(n, 11, GOLD, ARROW, prev.x + (q.x - prev.x) * f, prev.y + (q.y - prev.y) * f, false,
                    Ruta.Bearing(r, prev.x, prev.y, q.x, q.y, 0))
            end
            prev = q
        end
        prev = g
        local turn = k == 1 and not guided and c.path and c.path[1]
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
            local txt = Ruta.Left(chainMap, m.gi, now) or ""
            if txt ~= m.txt then
                m.txt = txt
                local fs = miniTexts[m.f]
                if not fs and txt ~= "" and m.f.CreateFontString then
                    fs = m.f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
                    if fs then fs:SetPoint("TOP", m.f, "BOTTOM", 0, 6); miniTexts[m.f] = fs end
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
    if not r or not next(miniInfo) or not (Minimap and Minimap.GetWidth) then return end
    local map, x, y = ns.Farm.Position()
    if map ~= chainMap or not x then
        for _, m in pairs(miniInfo) do if m.shown ~= false then m.shown = false; m.f:Hide() end end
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
            if ring ~= m.ring then m.ring = ring; m.pxr = ring and want or nil; shape(m.f, ring, m.c, want); m.rot = nil end
        end
        if m.ring and m.pxr ~= want then m.pxr = want; shape(m.f, true, m.c, want) end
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
end
Ruta._mini = miniInfo
function Ruta._miniBuilt() return miniBuilt end

-- /oro ruta minimapa: rehace el minimapa a la vista y dice por qué no sale nada, si no sale
function Ruta.MiniCheck()
    miniKey = false
    local ok, err = pcall(drawMini)
    if not ok then ns.Print("Ruta, minimapa: error al dibujar: " .. tostring(err)) return end
    if miniWhy then ns.Print("Ruta, minimapa: no se dibuja porque " .. miniWhy .. ".") return end
    local all, shown = 0, 0
    for _, m in pairs(miniInfo) do all = all + 1; if m.shown then shown = shown + 1 end end
    ns.Print(("Ruta, minimapa: %d marcas, %d dentro del minimapa ahora (mapa %s, %d paradas, %d yardas hasta el borde).")
        :format(all, shown, tostring(chainMap), #chain, miniYards()))
end

Ruta._drawMap, Ruta._drawMini = drawMap, drawMini     -- para las pruebas: sin pcall, los errores se ven

-- La flecha se mueve más a menudo que el resto: al girarte tiene que seguirte
function Ruta.Arrow()
    if not (hud and hud.arrow and hud.IsShown and hud:IsShown()) then return nil end
    if not (OroborosDB and db().on) then hud.arrow:Hide() return nil end
    local r, c = Ruta.Map(chainMap), chain[1]
    local facing = GetPlayerFacing and GetPlayerFacing() or nil
    if not r or not c or type(facing) ~= "number" or (issecretvalue and issecretvalue(facing)) then
        hud.arrow:Hide()
        return nil
    end
    local map, x, y = ns.Farm.Position()
    if map ~= chainMap then hud.arrow:Hide() return nil end
    local tx, ty = Ruta.Target(chainMap, c.i, x, y)
    if c.path and c.path[1] then tx, ty = c.path[1].x, c.path[1].y end      -- con rodeo: al punto por el que hay que pasar
    local a = Ruta.Bearing(r, x, y, tx, ty, facing)
    local gd = Ruta.Guided(c.i)
    if gd and gd.cx and UnitPosition then       -- con PathLab: a la siguiente esquina de su camino (x norte, y oeste)
        local wx, wy = UnitPosition("player")
        if type(wx) == "number" and type(wy) == "number" and not (issecretvalue and (issecretvalue(wx) or issecretvalue(wy)))
            and (gd.cx ~= wx or gd.cy ~= wy) then
            a = math.atan2(gd.cy - wy, gd.cx - wx) - facing
        end
    end
    hud.arrow:SetRotation(a)
    hud.arrow:Show()
    return a
end

function Ruta.Draw()
    local on = OroborosDB and db().on
    -- con la ruta apagada la barra se queda, encogida, para poder encenderla con su botón (salvo /oro nodos boton)
    local keep = OroborosDB and not (OroborosDB.nodos and OroborosDB.nodos.hide)
    if (on or keep) and not hud then pcall(buildHud) end
    if hud and hud.l2 then
        local fold = on and db().fold and true or false
        Ruta.hudState = fold and "fold" or on and "on" or keep and "off" or "hidden"
        if on and not fold then
            local l1, l2 = Ruta.Summary()
            hud.l1:SetText(l1); hud.l2:SetText(l2)
            local okp, pace = pcall(Ruta.Pace)
            Ruta.hudPace = okp and pace or nil
            hud.l3:SetText(Ruta.hudPace or "")
            hud:SetHeight(62)
            Ruta.hudRev = db().mode ~= "mejor" and (Ruta.Rival() and "¡Revés!" or "Revés") or nil
            if Ruta.hudRev then hud.rev:SetText(Ruta.hudRev); hud.rev:Show() else hud.rev:Hide() end
            if hud.empty then hud.empty:Show() end
            Ruta.hudWatch = ns.RutaNodos and ns.RutaNodos.Watching() and true or false
            if hud.watch then hud.watch:SetText(Ruta.hudWatch and "Terminar" or "Observar") end
            if hud.wOut then
                if Ruta.hudWatch then
                    hud.rev:Hide(); hud.empty:Hide(); hud.wOut:Show(); hud.wOther:Show()
                    Ruta.hudRev = nil
                else hud.wOut:Hide(); hud.wOther:Hide() end
            end
            hud:Show()
        else                        -- apagada: la barra se recoge; queda el icono (salvo /oro nodos boton)
            Ruta.hudPace, Ruta.hudRev = nil, nil
            hud:Hide()
        end
        local want = fold or (keep and not on)
        if want and not icon then pcall(buildIcon) end
        Ruta.iconShown = (want and icon) and true or false
        if icon then if Ruta.iconShown then icon:Show() else icon:Hide() end end
        if hud.nodos then if keep then hud.nodos:Show() else hud.nodos:Hide() end end
    end
    pcall(drawMap)
    pcall(drawMini)
    pcall(Ruta.MiniCount)
    pcall(Ruta.Arrow)
end

-- La ruta del mapa grande se pinta en el momento de abrirlo o de cambiar de mapa, sin esperar al repaso. El mapa
-- puede no existir todavía cuando carga el addon, así que el enganche se intenta cada vez que se enciende la ruta.
local mapHooked
function Ruta.HookMap()
    if mapHooked or not WorldMapFrame then return mapHooked end
    local function now() pcall(drawMap) end
    if WorldMapFrame.HookScript then pcall(WorldMapFrame.HookScript, WorldMapFrame, "OnShow", now); mapHooked = true end
    if hooksecurefunc and WorldMapFrame.OnMapChanged then
        pcall(hooksecurefunc, WorldMapFrame, "OnMapChanged", now); mapHooked = true
    end
    return mapHooked
end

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
    elseif rest == "observar" then ns.RutaNodos.Watch()
    elseif rest:match("^sali[oó]") then ns.RutaNodos.Manual("a", tonumber(rest:match("(%d+)$")))
    elseif rest:match("^otro") then ns.RutaNodos.Manual("o", tonumber(rest:match("(%d+)$")))
    elseif rest == "reves" or rest == "revés" then Ruta.Reverse()
    elseif rest == "pathlab" then
        local d = db()
        if d.pathlab == false then d.pathlab = nil else d.pathlab = false end
        Ruta.Tick(true)
        ns.Print(d.pathlab == false and "Ruta: sin PathLab; las líneas y las yardas son las de Oroboros."
            or type(PathlabAPI) == "table" and "Ruta: la siguiente parada se pasa a PathLab, que pinta el camino real."
            or "Ruta: PathLab no está cargado; en cuanto lo esté, la siguiente parada se le pasa como destino.")
    elseif rest == "plegar" then
        Ruta.Fold()
        ns.Print(db().fold and "Ruta: barra plegada en el icono; la ruta sigue encendida." or "Ruta: barra desplegada.")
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
    else ns.Print("uso: /oro ruta (enciende o apaga) · vacio · reves · vuelta · modo · plegar · pathlab · alcance <yardas> · mirar · mirar auto · observar · salio · otro") end
end

ns.On("PLAYER_REGEN_DISABLED", function() combatAt = time() end)
ns.On("PLAYER_REGEN_ENABLED", function() if combatAt then combat = combat + (time() - combatAt); combatAt = nil end end)
ns.On("PLAYER_ENTERING_WORLD", function()
    if OroborosDB and db().on then Ruta.Rebuild(); start(); Ruta.Tick(true) end
end)
Ruta.HookMap()
