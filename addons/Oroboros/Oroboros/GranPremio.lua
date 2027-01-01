-- Oroboros: grandes premios (29/12, final de docs/farmeo.md). Una carrera con principio y fin.
-- Fuera de un gran premio nada cuenta: ni tiempos, ni vueltas, ni récords, ni carteles (vas «libre»). Tú decides
-- cuándo correr: /oro gp 5 (o el botón del cronómetro del panel) abre un gran premio de cinco vueltas en el circuito
-- del mapa donde estás. Hasta llegar a la salida es calentamiento; al cruzarla empieza la primera vuelta, y cada
-- vez que vuelves a cruzarla, tras haber pasado por la otra punta del circuito, se cierra una vuelta y se abre la
-- siguiente. Al acabar la última se dan los totales y se compara con tus otros grandes premios de las mismas
-- vueltas en ese circuito. /oro gp parar lo deja a medias (se guarda como abandonado y no entra en la clasificación).
--   OroborosDB.gp = el que está en marcha { map, laps, state = "warm" | "run", t, t0, last, done = { vueltas }, away, half }
--   OroborosDB.carrera[mapa].start = { x, y }: la salida del circuito, siempre la misma (/oro gp salida la mueve)
--   OroborosDB.carrera[mapa].gps = los corridos { t, secs, N, n, c, laps = { { secs, n, c, st, dry, sec } }, best, ab, z }
--   OroborosDB.carrera[mapa].zona = { t, pts = { { x, y } } }: la zona de carrera, un polígono dibujado en el mapa
--     grande (/oro gp zona). Con zona, el circuito son solo las paradas de dentro, y los grandes premios solo se
--     comparan con los corridos en esa misma zona (z = la hora en que se dibujó).
-- Sectores: el circuito se parte en tres tercios desde la salida, en el sentido de la vuelta. De cada vuelta se
-- guarda lo que dio cada uno (sec = { { n, c, secs } }).
-- La vuelta por dentro (plantas, oro, fantasma, récords de vuelta) la sigue llevando Carrera.lua; aquí solo se
-- decide cuándo empieza y acaba cada una y se suman.
local _, ns = ...
local GP = {}
ns.GP = GP

local START_YD = 45         -- yardas: tan cerca de la salida, la has cruzado
local LEAVE_YD = 110        -- hay que alejarse esto de la salida para que vuelva a contar el cruce
local HALF_YD = 160         -- y pasar así de cerca de la parada de la otra punta del circuito
local KEEP = 60             -- grandes premios que se guardan por circuito
local LAPS_DEF, LAPS_MAX = 3, 30
local STALE = 7200          -- s sin novedad: el gran premio abierto se da por abandonado
local STOPS_MIN = 3         -- paradas que debe tener el circuito

local function cdb(map)
    OroborosDB.carrera = OroborosDB.carrera or {}
    local d = OroborosDB.carrera[map]
    if not d then d = {}; OroborosDB.carrera[map] = d end
    d.gps = d.gps or {}
    return d
end

local function oro(c)
    c = c or 0
    if c >= 10000 then return (("%.1f oro"):format(c / 10000):gsub("%.", ",")) end
    return ns.Money(c)
end
local function clock(secs) return ns.Style.Time(secs) end
local function plantas(n) return ("%d %s"):format(n, n == 1 and "planta" or "plantas") end
local function vueltas(n) return ("%d %s"):format(n, n == 1 and "vuelta" or "vueltas") end

-- ¿Solo cuentan los grandes premios? Sí, salvo que se pida lo de antes (opción «libre»: todo cuenta siempre).
-- GP.legacy lo fuerza en las pruebas antiguas de la carrera.
function GP.Only()
    if GP.legacy then return false end
    return not (ns.Carrera and ns.Carrera.Cfg("libre") == true)
end

function GP.Current(map)
    local g = OroborosDB and OroborosDB.gp
    if g and (map == nil or g.map == map) then return g end
    return nil
end

function GP.Racing(map)
    local g = GP.Current(map)
    return g and g.state == "run" or false
end

-- La parada de salida del circuito: la del circuito más cercana al punto guardado. nil si no hay salida puesta.
function GP.StartStop(map)
    local d = OroborosDB and OroborosDB.carrera and OroborosDB.carrera[map]
    local s = d and d.start
    local r, c = ns.Ruta.Map(map), ns.Ruta.Circuit(map)
    if not s or not r or not c then return nil end
    local bi, bd
    for _, i in ipairs(c.ord) do
        local yd = ns.Ruta.Yards(r, s.x, s.y, r.g[i].x, r.g[i].y)
        if not bd or yd < bd then bi, bd = i, yd end
    end
    return bi, s
end

-- Pone la salida en la parada del circuito más cercana a (x, y)
function GP.SetStart(map, x, y)
    local r, c = ns.Ruta.Map(map), ns.Ruta.Circuit(map)
    if not r or not c or #c.ord < STOPS_MIN then return nil end
    local bi, bd
    for _, i in ipairs(c.ord) do
        local yd = ns.Ruta.Yards(r, x, y, r.g[i].x, r.g[i].y)
        if not bd or yd < bd then bi, bd = i, yd end
    end
    cdb(map).start = { x = r.g[bi].x, y = r.g[bi].y }
    return bi, bd
end

-- La parada de la otra punta: medio circuito más allá de la salida
local function halfStop(map, si)
    local c = ns.Ruta.Circuit(map)
    if not c or not c.pos[si] then return nil end
    return c.ord[(c.pos[si] - 1 + math.floor(#c.ord / 2)) % #c.ord + 1]
end

local function totals(done)
    local e = { n = 0, c = 0, secs = 0, st = 0 }
    for k, l in ipairs(done) do
        e.n, e.c, e.secs, e.st = e.n + (l.n or 0), e.c + (l.c or 0), e.secs + (l.secs or 0), e.st + (l.st or 0)
        if not e.best or (l.c or 0) > (done[e.best].c or 0) then e.best = k end
    end
    return e
end
GP._totals = totals

----------------------------------------------------------------------
-- La zona de carrera
----------------------------------------------------------------------
-- ¿Está (x, y) dentro del polígono? (cuenta los cruces de un rayo hacia la derecha)
function GP.Inside(pts, x, y)
    local inside, n = false, #pts
    local j = n
    for i = 1, n do
        local xi, yi, xj, yj = pts[i][1], pts[i][2], pts[j][1], pts[j][2]
        if (yi > y) ~= (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi then inside = not inside end
        j = i
    end
    return inside
end

function GP.Zone(map)
    local d = OroborosDB and OroborosDB.carrera and OroborosDB.carrera[map]
    local z = d and d.zona
    return z and ((z.pts and #z.pts >= 3) or z.item) and z or nil
end

-- ¿Entra la parada g en la zona z? Una zona es un polígono dibujado (pts) o una sola planta (item: las paradas
-- que la tienen).
function GP.InZone(z, g)
    if not z then return true end
    if z.item then
        for _, id in ipairs(g.it or {}) do if id == z.item then return true end end
        return false
    end
    return GP.Inside(z.pts, g.x, g.y)
end

-- Con una zona de una sola planta puesta: los objetos del juego que la dan ({ [objeto] = true }), o nil.
-- RutaNodos.lua deja de contar con los demás nodos de cada parada para decidir si toca ir.
function GP.Focus(map)
    local z = GP.Zone(map)
    return z and z.item and z.objs or nil, z and z.item or nil
end

local function zoneId(map)
    local z = GP.Zone(map)
    return z and z.t or 0
end

-- Cuántas paradas de las que entrarían en la vuelta caen dentro de un polígono
local function stopsIn(map, pts)
    local r, n = ns.Ruta.Map(map), 0
    for _, g in ipairs(r and r.g or {}) do
        if g.k == "n" and not g.rare and (g.v or 0) > 0 and ns.Ruta.Usable(g) and GP.Inside(pts, g.x, g.y) then n = n + 1 end
    end
    return n
end

-- Varias zonas por mapa: d.zonas las guarda todas ({ t, pts, start }) y d.zona es una copia de la que está puesta
-- (nil = el mapa entero, cuya salida se guarda en d.start0 mientras hay una zona puesta).
local ZONES_MAX = 8
local function zones(d)
    if not d.zonas then d.zonas = d.zona and { { t = d.zona.t, pts = d.zona.pts, item = d.zona.item, objs = d.zona.objs } } or {} end     -- la zona única de antes
    return d.zonas
end
local function activate(d, z, forget)        -- forget: la zona puesta se ha borrado, su salida no se guarda
    local keep = d.start and { x = d.start.x, y = d.start.y } or nil
    if forget then
        d.zona = nil
    elseif d.zona then
        for _, o in ipairs(zones(d)) do if o.t == d.zona.t then o.start = keep end end
    else
        d.start0 = keep
    end
    d.zona = z and { t = z.t, pts = z.pts, item = z.item, objs = z.objs } or nil
    local s = z and z.start or (not z and d.start0) or nil
    d.start = s and { x = s.x, y = s.y } or nil
    pcall(ns.Ruta.LapDrop)
    pcall(ns.Ruta.Tick, true)
end

-- Guarda la zona (tres puntos o más, con al menos tres paradas dentro). Devuelve las paradas que quedan, o nil y por qué.
function GP.SetZone(map, pts)
    if OroborosDB.gp then return nil, "con un gran premio en marcha no se cambia la zona" end
    if not ns.Ruta.Map(map) then return nil, "este mapa no tiene ruta" end
    if type(pts) ~= "table" or #pts < 3 then return nil, "hacen falta tres puntos o más" end
    local n = stopsIn(map, pts)
    if n < STOPS_MIN then return nil, ("dentro solo hay %d paradas y hacen falta %d"):format(n, STOPS_MIN) end
    local copy = {}
    for k, p in ipairs(pts) do copy[k] = { p[1], p[2] } end
    local d = cdb(map)
    local list = zones(d)
    if #list >= ZONES_MAX then return nil, ("ya hay %d zonas en este mapa: borra alguna antes"):format(ZONES_MAX) end
    local t = time()
    for _, o in ipairs(list) do if o.t >= t then t = o.t + 1 end end       -- la hora es su nombre interno: que no se repita
    local z = { t = t, pts = copy }
    -- la salida de ahora vale para la zona nueva si cae dentro; si no, se elegirá otra
    if d.start and GP.Inside(copy, d.start.x, d.start.y) then z.start = { x = d.start.x, y = d.start.y } end
    list[#list + 1] = z
    activate(d, z)
    return n, #list
end

-- El nombre de una zona, para enseñarlo
function GP.ZoneName(z)
    if not z then return "el mapa entero" end
    if z.item then return "solo " .. (ns.DB.ItemName(z.item) or ("objeto " .. z.item)) end
    return "zona dibujada"
end

-- Una zona de una sola planta: el circuito son las paradas que la tienen. item = el objeto (8846, gromsanguina).
-- Los objetos del juego que la dan se sacan de lo que ya has recogido en el mapa. Si ya existe, se pone esa.
function GP.SetPlant(map, item)
    if OroborosDB.gp then return nil, "con un gran premio en marcha no se cambia la zona" end
    local r = ns.Ruta.Map(map)
    if not r then return nil, "este mapa no tiene ruta" end
    item = tonumber(item)
    if not item then return nil, "no sé qué planta es" end
    local d = cdb(map)
    local list = zones(d)
    for k, o in ipairs(list) do
        if o.item == item then activate(d, o) return ns.Ruta.Circuit(map) and #ns.Ruta.Circuit(map).ord or 0, k end
    end
    local z = { t = time(), item = item, objs = {} }
    local n = 0
    for _, g in ipairs(r.g) do
        if g.k == "n" and not g.rare and (g.v or 0) > 0 and ns.Ruta.Usable(g) and GP.InZone(z, g) then n = n + 1 end
    end
    if n < STOPS_MIN then return nil, ("solo hay %d paradas con esa planta y hacen falta %d"):format(n, STOPS_MIN) end
    if #list >= ZONES_MAX then return nil, ("ya hay %d zonas en este mapa: borra alguna antes"):format(ZONES_MAX) end
    for _, p in ipairs(OroborosDB.farm and OroborosDB.farm.picks or {}) do
        if p.m == map and p.k == "n" and p.id and p.it and p.it[item] then z.objs[p.id] = true end
    end
    for _, o in ipairs(list) do if o.t >= z.t then z.t = o.t + 1 end end
    if d.start then z.start = { x = d.start.x, y = d.start.y } end      -- la salida será la parada del circuito nuevo más cercana
    list[#list + 1] = z
    activate(d, z)
    return n, #list
end

-- Qué planta ha querido decir: un número, un enlace o parte del nombre de una de las plantas de las paradas del mapa
function GP.FindPlant(map, text)
    text = (text or ""):lower()
    local id = tonumber(text) or tonumber(text:match("item:(%d+)"))
    if id then return id end
    local r = ns.Ruta.Map(map)
    if text == "" or not r then return nil end
    local seen = {}
    for _, g in ipairs(r.g) do
        for _, it in ipairs(g.it or {}) do
            if not seen[it] then
                seen[it] = true
                local name = ns.DB.ItemName(it)
                if type(name) == "string" and name:lower():find(text, 1, true) then return it end
            end
        end
    end
    return nil
end

-- Las plantas (o vetas) del mapa que pueden tener circuito propio: las que están en STOPS_MIN paradas o más.
-- { { item, name, n = paradas } }, de más a menos paradas. Lo que no es hierba ni mineral (botín suelto que sale
-- con la planta) no entra, si el juego dice de qué clase es.
local HERB, ORE = 9, 7
function GP.Plants(map)
    local r = ns.Ruta.Map(map)
    local out, n = {}, {}
    if not r then return out end
    for _, g in ipairs(r.g) do
        if g.k == "n" and not g.rare and (g.v or 0) > 0 and ns.Ruta.Usable(g) then
            for _, it in ipairs(g.it or {}) do n[it] = (n[it] or 0) + 1 end
        end
    end
    local fn = (C_Item and C_Item.GetItemInfoInstant) or GetItemInfoInstant
    for it, k in pairs(n) do
        local good = k >= STOPS_MIN
        if good and fn then
            local ok, _, _, _, _, _, class, sub = pcall(fn, it)
            if ok and class ~= nil and not (class == 7 and (sub == HERB or sub == ORE)) then good = false end
        end
        if good then out[#out + 1] = { item = it, name = ns.DB.ItemName(it) or ("objeto " .. it), n = k } end
    end
    table.sort(out, function(a, b) if a.n ~= b.n then return a.n > b.n end return a.item < b.item end)
    return out
end

-- Los circuitos que se pueden poner en un mapa, para elegir en las opciones: { { clave, texto } }. Claves: "0" el
-- mapa entero, "p<objeto>" solo una planta, "z<hora>" una zona dibujada.
function GP.Choices(map)
    local out = { { "0", "El mapa entero" } }
    if not map then return out end
    for _, p in ipairs(GP.Plants(map)) do out[#out + 1] = { "p" .. p.item, ("Solo %s (%d)"):format(p.name, p.n) } end
    local k = 0
    for _, z in ipairs((GP.Zones(map))) do
        if z.pts then k = k + 1; out[#out + 1] = { "z" .. z.t, "Zona dibujada " .. k } end
    end
    return out
end

function GP.Choice(map)
    local z = map and GP.Zone(map)
    if not z then return "0" end
    return z.item and ("p" .. z.item) or ("z" .. z.t)
end

-- Pone el circuito de esa clave. Devuelve las paradas que quedan, o nil y por qué.
function GP.Choose(map, key)
    if not map then return nil, "no sé en qué mapa estás" end
    key = tostring(key or "0")
    if key:sub(1, 1) == "p" then return GP.SetPlant(map, tonumber(key:sub(2))) end
    if key:sub(1, 1) == "z" then
        for k, z in ipairs((GP.Zones(map))) do
            if tostring(z.t) == key:sub(2) then return GP.UseZone(map, k) end
        end
        return nil, "esa zona ya no existe"
    end
    if not GP.Zone(map) then return 0 end
    return GP.UseZone(map, 0)
end

-- Para comparar circuitos del mismo mapa (el mapa entero, cada zona, cada planta): lo que rinden los grandes
-- premios enteros de cada uno. { { k = número de zona (0 = mapa entero), name, gps, laps, n, c, secs,
-- gph = cobre por hora, lap = segundos por vuelta, on = es la puesta } }, solo los que tienen alguno corrido.
function GP.Compare(map)
    local d = OroborosDB and OroborosDB.carrera and OroborosDB.carrera[map]
    if not d then return {} end
    local list, on = GP.Zones(map)
    local rows, by = {}, {}
    local function row(k, z)
        local o = { k = k, name = GP.ZoneName(z), gps = 0, laps = 0, n = 0, c = 0, secs = 0, on = k == on }
        by[z and z.t or 0] = o
        rows[#rows + 1] = o
    end
    row(0, nil)
    for k, z in ipairs(list) do row(k, z) end
    for _, e in ipairs(d.gps or {}) do
        local o = by[e.z or 0]
        if o and not e.ab then
            o.gps, o.laps, o.n, o.c, o.secs = o.gps + 1, o.laps + #e.laps, o.n + (e.n or 0), o.c + (e.c or 0), o.secs + (e.secs or 0)
        end
    end
    local out = {}
    for _, o in ipairs(rows) do
        if o.gps > 0 and o.secs > 0 then
            o.gph, o.lap = o.c / o.secs * 3600, o.secs / o.laps
            out[#out + 1] = o
        end
    end
    return out
end

-- Las zonas guardadas de un mapa y cuál está puesta (0 = el mapa entero)
function GP.Zones(map)
    local d = OroborosDB and OroborosDB.carrera and OroborosDB.carrera[map]
    if not d then return {}, 0 end
    local list, on = zones(d), 0
    for k, o in ipairs(list) do if d.zona and o.t == d.zona.t then on = k end end
    return list, on
end

-- Pone la zona k de la lista (0 o nil: el mapa entero). Cada una recuerda su salida y tiene sus récords.
function GP.UseZone(map, k)
    if OroborosDB.gp then return nil, "con un gran premio en marcha no se cambia la zona" end
    local d = OroborosDB.carrera and OroborosDB.carrera[map]
    if not d then return nil, "este mapa no tiene zonas" end
    k = tonumber(k) or 0
    local z = zones(d)[k]
    if k ~= 0 and not z then return nil, ("no hay zona %d aquí"):format(k) end
    activate(d, z)
    return k
end

-- Borra la zona puesta: el circuito vuelve a ser el mapa entero
function GP.ClearZone(map)
    if OroborosDB.gp then return false end
    local d = OroborosDB.carrera and OroborosDB.carrera[map]
    if not d or not d.zona then return false end
    local list = zones(d)
    for k = #list, 1, -1 do if list[k].t == d.zona.t then table.remove(list, k) end end
    activate(d, nil, true)
    return true
end

-- Dibujar la zona en el mapa grande: cada clic es una esquina (RutaMapa.lua recoge los clics y pinta)
function GP.Drawing() return GP.draw end
function GP.DrawStart(map)
    if OroborosDB.gp then ns.Print("Gran premio: con uno en marcha no se cambia la zona.") return nil end
    if not map or not ns.Ruta.Map(map) then ns.Print("Gran premio: abre el mapa de una zona con ruta para dibujar en él.") return nil end
    GP.draw = { map = map, pts = {} }
    ns.Print("Zona de carrera: en el mapa grande, un clic por esquina alrededor de lo que quieres correr. Clic derecho (o el botón) la cierra.")
    pcall(ns.Ruta._drawMap)
    return GP.draw
end
function GP.DrawClick(x, y)
    local w = GP.draw
    if not w or type(x) ~= "number" or type(y) ~= "number" or x < 0 or x > 1 or y < 0 or y > 1 then return nil end
    w.pts[#w.pts + 1] = { x, y }
    pcall(ns.Ruta._drawMap)
    return #w.pts
end
function GP.DrawEnd(save)
    local w = GP.draw
    GP.draw = nil
    local n, why
    if w and save ~= false then
        n, why = GP.SetZone(w.map, w.pts)
        ns.Print(n and ("Zona de carrera guardada: %d paradas dentro. El circuito es ahora solo eso; los grandes premios de antes no se comparan con los nuevos."):format(n)
            or ("Zona de carrera sin guardar: %s."):format(why))
    end
    pcall(ns.Ruta._drawMap)
    return n
end

----------------------------------------------------------------------
-- Sectores
----------------------------------------------------------------------
local SECTORS = 3
GP.SECTORS = SECTORS

-- El sector (1 a 3) de la parada i: el tercio del circuito en el que cae, contando desde la salida y en el sentido
-- de la vuelta. nil sin salida o si la parada no es del circuito.
function GP.SectorOf(map, i)
    local c = ns.Ruta.Circuit(map)
    local si = GP.StartStop(map)
    if not c or not si or not c.pos[i] or not c.pos[si] then return nil end
    local N = #c.ord
    local dir = ns.Ruta.DB().dir == -1 and -1 or 1
    local off = ((c.pos[i] - c.pos[si]) * dir) % N
    return math.min(SECTORS, math.floor(off * SECTORS / N) + 1)
end

-- Lo que dio cada sector en una vuelta cerrada (lap.by = el paso por cada parada)
function GP.LapSectors(map, lap)
    local sec, last = {}, {}
    for k = 1, SECTORS do sec[k] = { n = 0, c = 0, secs = 0 } end
    for _, b in ipairs(lap.by or {}) do
        local k = GP.SectorOf(map, b.i)
        if k then
            sec[k].n, sec[k].c = sec[k].n + (b.n or 0), sec[k].c + (b.c or 0)
            last[k] = math.max(last[k] or 0, b.s or 0)
        end
    end
    local prev = 0
    for k = 1, SECTORS do
        local stop = k == SECTORS and (lap.secs or prev) or last[k] or prev
        if stop < prev then stop = prev end
        sec[k].secs = stop - prev
        prev = stop
    end
    return sec
end

-- Los sectores de este circuito, con todas las vueltas de los grandes premios corridos en la zona de ahora:
-- { { laps, n, c, secs (medias por vuelta), best = el mejor en cobre } }
function GP.SectorStats(map)
    local d = OroborosDB and OroborosDB.carrera and OroborosDB.carrera[map]
    local z, out = zoneId(map), {}
    for k = 1, SECTORS do out[k] = { laps = 0, n = 0, c = 0, secs = 0, best = 0 } end
    for _, e in ipairs(d and d.gps or {}) do
        if (e.z or 0) == z then
            for _, l in ipairs(e.laps) do
                for k, s in ipairs(l.sec or {}) do
                    local o = out[k]
                    if o then
                        o.laps, o.n, o.c, o.secs = o.laps + 1, o.n + s.n, o.c + s.c, o.secs + s.secs
                        if s.c > o.best then o.best = s.c end
                    end
                end
            end
        end
    end
    for _, o in ipairs(out) do
        if o.laps > 0 then o.n, o.c, o.secs = o.n / o.laps, o.c / o.laps, o.secs / o.laps end
    end
    return out
end

-- El mejor gran premio entero de N vueltas en ese circuito y con la zona de ahora (por oro), sin contar `skip`
function GP.Best(map, N, skip)
    local d = OroborosDB and OroborosDB.carrera and OroborosDB.carrera[map]
    local best, z = nil, zoneId(map)
    for _, e in ipairs(d and d.gps or {}) do
        if e ~= skip and not e.ab and e.N == N and (e.z or 0) == z and (not best or e.c > best.c) then best = e end
    end
    return best
end

local show
local function snd(k) if ns.Sonido then pcall(ns.Sonido.Play, k); pcall(ns.Sonido.Sync) end end

----------------------------------------------------------------------
-- En vivo: sectores con color, diferencia contra el récord, combo de paradas y medallas
----------------------------------------------------------------------
local COMBO_MIN = 2         -- paradas seguidas con planta para que haya combo
local COMBO_TOP = 5         -- de aquí arriba suena igual (combo5)
local MEDAL_MIN = 2         -- grandes premios enteros anteriores (mismas vueltas y zona) para que haya medallas
local MEDAL = { oro = 0.95, plata = 1.0, bronce = 0.85 }    -- oro: de la marca a batir; plata y bronce: de tu media
local SEC_COL = { morado = "b46bff", verde = "4fd66a", amarillo = "f2c230", gris = "8a8f98" }
local SEC_SAY = { morado = "el mejor de siempre", verde = "por encima de tu media", amarillo = "por debajo de tu media" }
GP.MEDAL, GP.SEC_COL = MEDAL, SEC_COL

local function paint(col, text) return ("|cff%s%s|r"):format(SEC_COL[col] or SEC_COL.gris, text) end
local function signed(v, fmt) return (v >= 0 and "+" or "-") .. fmt(math.abs(v)) end

-- Con qué se compara el sector k: todas las vueltas guardadas en esta zona y las ya cerradas de este gran premio
local function sectorRef(g, k)
    local d = cdb(g.map)
    local z, laps, sum, best = zoneId(g.map), 0, 0, 0
    local function add(l)
        local s = l.sec and l.sec[k]
        if s then laps, sum, best = laps + 1, sum + s.c, math.max(best, s.c) end
    end
    for _, e in ipairs(d.gps) do
        if (e.z or 0) == z then for _, l in ipairs(e.laps) do add(l) end end
    end
    for _, l in ipairs(g.done) do add(l) end
    return { laps = laps, best = best, mean = laps > 0 and sum / laps or 0 }
end

-- Lo que llevaba el récord de estas vueltas al acabar el sector k de su vuelta L: cobre y segundos. nil si no hay
-- récord o es de antes de los sectores.
function GP.RefAt(map, N, L, k)
    local b = GP.Best(map, N)
    if not b or not b.laps[L] or not b.laps[L].sec then return nil end
    local c, secs = 0, 0
    for j = 1, L - 1 do c, secs = c + (b.laps[j].c or 0), secs + (b.laps[j].secs or 0) end
    for j = 1, k do
        local s = b.laps[L].sec[j]
        if s then c, secs = c + s.c, secs + s.secs end
    end
    return c, secs
end

-- Se cierra el sector k de la vuelta L: color, sonido, cartel y diferencia contra el récord.
-- n, c: lo que dio el sector; cumC, cumSecs: lo que llevas de gran premio al cerrarlo.
local function sectorClosed(g, L, k, n, c, cumC, cumSecs)
    g.sc = g.sc or {}
    if g.sc[k] then return nil end
    local ref = sectorRef(g, k)
    local col = "gris"
    if ref.laps > 0 then col = c > ref.best and "morado" or c >= ref.mean and "verde" or "amarillo" end
    g.sc[k] = col
    if cumC then                                        -- sin acumulado (sector saltado), la diferencia no se toca
        local rc, rs = GP.RefAt(g.map, g.laps, L, k)
        g.delta = rc and { c = cumC - rc, secs = cumSecs - rs } or nil
    end
    local lines = { paint(col, ("Sector %d"):format(k)) .. (SEC_SAY[col] and (" · " .. SEC_SAY[col]) or ""),
                    ("%s · %s"):format(plantas(n), oro(c)) }
    if cumC and g.delta then
        lines[#lines + 1] = ("%s y %s respecto al récord"):format(signed(g.delta.c, oro), signed(g.delta.secs, clock))
    end
    GP.lastSector = { lap = L, k = k, col = col, n = n, c = c, delta = g.delta, lines = lines }
    if col ~= "gris" then snd("sector_" .. col) end
    show(lines, 4)
    return col
end

-- Una parada nueva de la vuelta en carrera (la llama Carrera.Stop): lleva el combo y cierra el sector anterior
function GP.OnStop(map, i, t, empty)
    local g = GP.Current(map)
    if GP.mute or not g or g.state ~= "run" then return end
    if empty then
        if (g.combo or 0) >= COMBO_MIN then snd("combo_roto") end
        g.combo = 0
    else
        g.combo = (g.combo or 0) + 1
        g.cb = math.max(g.cb or 0, g.combo)
        if g.combo >= COMBO_MIN then snd("combo" .. math.min(g.combo, COMBO_TOP)) end
    end
    local k = GP.SectorOf(map, i)
    if not k then return end
    if g.sk and k ~= g.sk then
        local cur = ns.Carrera.State()
        if cur then
            local _, _, per = ns.Carrera.Tally(cur.map, cur.t0, nil, cur.stops)
            local n, c, cum = 0, 0, 0
            for j, s in ipairs(cur.stops) do
                local sk, p = GP.SectorOf(map, s.i), per[j]
                if sk and p and s.i ~= i then
                    if sk == g.sk then n, c = n + p.n, c + p.c end
                    if sk <= g.sk then cum = cum + p.c end
                end
            end
            sectorClosed(g, #g.done + 1, g.sk, n, c, totals(g.done).c + cum, t - (g.t0 or t))
        end
    end
    g.sk = k
end

-- La medalla de un gran premio entero, contra los anteriores de las mismas vueltas y zona (prev). nil si aún
-- no hay bastantes para comparar.
function GP.Medal(c, prev)
    if #prev < MEDAL_MIN then return nil end
    local best, sum = 0, 0
    for _, o in ipairs(prev) do best, sum = math.max(best, o.c), sum + o.c end
    local mean = sum / #prev
    if c >= best * MEDAL.oro then return "oro" end
    if c >= mean * MEDAL.plata then return "plata" end
    if c >= mean * MEDAL.bronce then return "bronce" end
    return nil
end

-- Cuántas medallas de cada llevas en los grandes premios de N vueltas de la zona de ahora
function GP.Medals(map, N)
    local d = OroborosDB and OroborosDB.carrera and OroborosDB.carrera[map]
    local z, out = zoneId(map), { oro = 0, plata = 0, bronce = 0 }
    for _, e in ipairs(d and d.gps or {}) do
        if e.md and (not N or e.N == N) and (e.z or 0) == z then out[e.md] = (out[e.md] or 0) + 1 end
    end
    return out
end

show = function(lines, secs)
    if ns.Carrera and ns.Carrera._show and ns.Carrera.Cfg("cartel") ~= false then pcall(ns.Carrera._show, lines, secs or 14) end
end

-- Cierra el gran premio: lo guarda y da los totales. abandon: se ha parado antes de la última vuelta.
function GP.Finish(abandon)
    local g = OroborosDB and OroborosDB.gp
    if not g then return nil end
    OroborosDB.gp = nil
    pcall(ns.Ruta.LapDrop)
    if #g.done == 0 then
        GP.last = nil
        snd("abandono")
        ns.Print("Gran premio dejado antes de acabar una vuelta: no se guarda nada. Vuelves a ir libre.")
        return nil
    end
    local tot = totals(g.done)
    local e = { t = g.t0 or g.t, secs = tot.secs, N = g.laps, n = tot.n, c = tot.c, st = tot.st, laps = g.done,
                best = tot.best, ab = abandon and true or nil, z = zoneId(g.map) ~= 0 and zoneId(g.map) or nil }
    local d = cdb(g.map)
    local old = not abandon and GP.Best(g.map, g.laps) or nil
    local count, prev = 0, {}
    for _, o in ipairs(d.gps) do
        if not o.ab and o.N == g.laps and (o.z or 0) == zoneId(g.map) then count = count + 1; prev[#prev + 1] = o end
    end
    e.cb = (g.cb or 0) >= COMBO_MIN and g.cb or nil
    e.md = not abandon and GP.Medal(e.c, prev) or nil
    d.gps[#d.gps + 1] = e
    while #d.gps > KEEP do table.remove(d.gps, 1) end
    local bl = g.done[tot.best]
    local head = abandon and ("Gran premio abandonado en la vuelta %d de %d"):format(#g.done + 1, g.laps)
        or ("Gran premio de %s"):format(vueltas(g.laps))
    local sum = ("%s · %s · %s"):format(plantas(e.n), oro(e.c), clock(e.secs))
    local bestLine = ("Mejor vuelta, la %d.ª: %s · %s · %s"):format(tot.best, plantas(bl.n or 0), oro(bl.c), clock(bl.secs))
    local verdict
    if abandon then verdict = "No entra en la clasificación."
    elseif not old then verdict = ("El primero de %s en este circuito: es la marca a batir."):format(vueltas(g.laps))
    elseif e.c > old.c then verdict = ("Récord de %s: %s más que el anterior (%s)."):format(vueltas(g.laps), oro(e.c - old.c), oro(old.c))
    else verdict = ("A %s del récord de %s (%s). Llevas %d corridos."):format(oro(old.c - e.c), vueltas(g.laps), oro(old.c), count + 1) end
    e.rec = (not abandon and (not old or e.c > old.c)) and true or nil
    if e.md then verdict = verdict .. (" Medalla de %s."):format(e.md) end
    if e.cb then verdict = verdict .. (" Mejor combo: %d paradas."):format(e.cb) end
    GP.last = { e = e, head = head, sum = sum, best = bestLine, verdict = verdict }
    ns.Print(head .. ": " .. sum .. ".")
    ns.Print(bestLine .. ". " .. verdict)
    show({ head, sum, bestLine, verdict }, 16)
    snd(abandon and "abandono" or (old and e.rec) and "record" or "meta")
    return e
end

-- Una vuelta cerrada en carrera (la llama Carrera.Close): se suma y, si era la última, se acaba el gran premio
function GP.Lap(map, lap)
    local g = GP.Current(map)
    if not g or g.state ~= "run" or not lap then return nil end
    local oks, sec = pcall(GP.LapSectors, map, lap)
    if oks and sec[SECTORS] then
        local tot0 = totals(g.done)
        for k = g.sk or SECTORS, SECTORS - 1 do         -- sectores en los que no llegaste a pisar el siguiente
            pcall(sectorClosed, g, #g.done + 1, k, sec[k].n, sec[k].c)
        end
        pcall(sectorClosed, g, #g.done + 1, SECTORS, sec[SECTORS].n, sec[SECTORS].c, tot0.c + (lap.c or 0), tot0.secs + (lap.secs or 0))
    end
    g.done[#g.done + 1] = { t = lap.t, secs = lap.secs, n = lap.n, c = lap.c, st = lap.st, dry = lap.dry, u = lap.u,
                            sec = oks and sec or nil }
    g.last = time()
    if #g.done >= g.laps then return GP.Finish(false) end
    local tot = totals(g.done)
    -- campana si la que empieza es la última; si no, ¿ha sido la mejor vuelta del gran premio hasta ahora?
    snd(#g.done + 1 >= g.laps and "ultima" or (#g.done > 1 and tot.best == #g.done) and "rapida" or "vuelta")
    ns.Print(("Gran premio, vuelta %d de %d: %s · %s · %s. Llevas %s · %s · %s."):format(#g.done, g.laps, plantas(lap.n),
        oro(lap.c), clock(lap.secs), plantas(tot.n), oro(tot.c), clock(tot.secs)))
    return nil
end

local function beginLap(g, si, now)
    g.away, g.half = false, false
    local l = ns.Ruta.LapStart(g.map, si, now)
    GP.mute = true                                      -- la salida no suma al combo ni cierra sector
    if l and ns.Carrera then pcall(ns.Carrera.Stop, l, si, now, false) end      -- la salida es la primera parada
    GP.mute = nil
    g.sk, g.sc = 1, {}
    return l
end

-- El repaso (lo llama Ruta.Tick): ¿has llegado a la salida?, ¿has dado la vuelta?
function GP.Tick(map, x, y, now)
    local g = OroborosDB and OroborosDB.gp
    if not g then return end
    if now - (g.last or g.t) > STALE then
        ns.Print("Gran premio: dos horas sin novedad, se da por abandonado.")
        GP.Finish(true)
        return
    end
    if g.map ~= map then return end
    local si, s = GP.StartStop(map)
    local r = ns.Ruta.Map(map)
    if not si or not r then return end
    local yd = ns.Ruta.Yards(r, x, y, s.x, s.y)
    GP.yards = yd
    if g.state == "warm" then
        if yd > START_YD then return end
        g.state, g.t0, g.last = "run", now, now
        beginLap(g, si, now)
        ns.Print(("Gran premio: ¡salida! Vuelta 1 de %d."):format(g.laps))
        show({ "¡Salida!", ("Gran premio de %s"):format(vueltas(g.laps)) }, 5)
        snd("salida")
        return
    end
    if yd > LEAVE_YD then g.away = true end
    if not g.half then
        local hi = halfStop(map, si)
        local h = hi and r.g[hi]
        if h and ns.Ruta.Yards(r, x, y, h.x, h.y) <= HALF_YD then g.half = true end
    end
    local l = ns.Ruta.LapState()
    if not (l and l.gp and l.map == map) then           -- la vuelta se perdió (recarga, ruta rehecha): otra desde la salida
        if yd <= START_YD then beginLap(g, si, now) end
        return
    end
    if g.away and g.half and yd <= START_YD then
        ns.Ruta.LapCross(map, si, now)                  -- cierra la vuelta: Carrera.Close la apunta y llama a GP.Lap
        if OroborosDB.gp == g then beginLap(g, si, now) end
    end
end

-- Abre un gran premio de n vueltas en el mapa donde estás
function GP.Start(n)
    if not OroborosDB then return nil end
    n = math.floor(tonumber(n) or (OroborosDB.gpLaps or LAPS_DEF))
    if n < 1 or n > LAPS_MAX then ns.Print(("Gran premio: de 1 a %d vueltas."):format(LAPS_MAX)) return nil end
    if OroborosDB.gp then ns.Print("Ya hay un gran premio en marcha. /oro gp parar lo deja.") return nil end
    if not ns.Ruta.On() then ns.Print("Gran premio: enciende antes la ruta (/oro ruta).") return nil end
    if ns.Ruta.DB().mode == "mejor" then ns.Print("Gran premio: solo en modo vuelta (/oro ruta modo).") return nil end
    local map, x, y = ns.Farm.Position()
    local c = map and ns.Ruta.Circuit(map)
    if not c or #c.ord < STOPS_MIN then ns.Print("Gran premio: este mapa no tiene circuito todavía.") return nil end
    local si = GP.StartStop(map)
    local fresh = false
    if not si then si, fresh = GP.SetStart(map, x, y), true end
    if not si then return nil end
    OroborosDB.gpLaps = n
    OroborosDB.gp = { map = map, laps = n, state = "warm", t = time(), done = {} }
    pcall(ns.Ruta.LapDrop)
    local r, s = ns.Ruta.Map(map), cdb(map).start
    local yd = math.floor(ns.Ruta.Yards(r, x, y, s.x, s.y) + 0.5)
    ns.Print(("Gran premio de %s. %s en la parada %d, a %d yardas: hasta llegar es calentamiento."):format(vueltas(n),
        fresh and "La salida queda fijada" or "La salida está", si, yd))
    snd("calentamiento")
    GP.Tick(map, x, y, time())
    pcall(ns.Ruta.Tick, true)
    return OroborosDB.gp
end

function GP.Stop()
    local g = OroborosDB and OroborosDB.gp
    if not g then ns.Print("No hay ningún gran premio en marcha.") return nil end
    if g.state == "warm" then
        OroborosDB.gp = nil
        ns.Print("Gran premio cancelado en el calentamiento. Vuelves a ir libre.")
        pcall(ns.Ruta.Tick, true)
        return nil
    end
    local e = GP.Finish(true)
    pcall(ns.Ruta.Tick, true)
    return e
end

-- La línea del panel: en qué punto está el gran premio. nil si vas libre.
function GP.Line()
    local g = OroborosDB and OroborosDB.gp
    if not g then return nil end
    if g.state == "warm" then
        return ("GP %s · calentamiento · salida a %d yd"):format(vueltas(g.laps), math.floor((GP.yards or 0) + 0.5))
    end
    local tot = totals(g.done)
    local n, c = 0, 0
    if ns.Carrera and ns.Carrera.Now then
        local ok, a, b = pcall(ns.Carrera.Now)
        if ok and a then n, c = a, b or 0 end
    end
    local extra = ""
    for k = 1, SECTORS do
        if g.sc and g.sc[k] then extra = extra .. (k == 1 and " · " or "") .. paint(g.sc[k], "S" .. k) end
    end
    if g.delta then extra = extra .. " · " .. paint(g.delta.c >= 0 and "verde" or "amarillo", signed(g.delta.c, oro)) end
    if (g.combo or 0) >= COMBO_MIN then extra = extra .. (" · x%d"):format(g.combo) end
    return ("GP · vuelta %d/%d · total %s · %s · %s"):format(math.min(#g.done + 1, g.laps), g.laps, plantas(tot.n + n),
        oro(tot.c + c), clock(time() - (g.t0 or g.t))) .. extra
end

-- Los grandes premios de un circuito, por días (del más reciente al más antiguo), con sus totales:
-- { { day = "29/12", gps = { ... }, n, c, secs, laps } }
function GP.Days(map)
    local d = OroborosDB and OroborosDB.carrera and OroborosDB.carrera[map]
    local out, by = {}, {}
    for k = #(d and d.gps or {}), 1, -1 do
        local e = d.gps[k]
        local day = date("%d/%m", e.t)
        local o = by[day]
        if not o then
            o = { day = day, gps = {}, n = 0, c = 0, secs = 0, laps = 0 }
            by[day] = o
            out[#out + 1] = o
        end
        o.gps[#o.gps + 1] = e
        o.n, o.c, o.secs, o.laps = o.n + e.n, o.c + e.c, o.secs + e.secs, o.laps + #e.laps
    end
    return out
end

-- /oro gp lista [detalle]: cada día con su total y, debajo, cada gran premio; con «detalle», vuelta a vuelta
function GP.List(map, detail)
    local days = GP.Days(map)
    if #days == 0 then ns.Print("Grandes premios: aún no has corrido ninguno en este circuito. /oro gp 3 abre uno de tres vueltas.") return days end
    for _, o in ipairs(days) do
        ns.Print(("%s · %d %s · %s · %s · %s · %s"):format(o.day, #o.gps, #o.gps == 1 and "gran premio" or "grandes premios",
            vueltas(o.laps), plantas(o.n), oro(o.c), clock(o.secs)))
        for _, e in ipairs(o.gps) do
            local per = #e.laps > 0 and e.c / #e.laps or 0
            ns.Print(("   %s · %s · %s · %s · %s · %s por vuelta%s"):format(date("%H:%M", e.t),
                e.ab and ("abandonado (%d de %d)"):format(#e.laps, e.N) or vueltas(e.N), plantas(e.n), oro(e.c), clock(e.secs),
                oro(per), (e.rec and " · récord" or "") .. (e.md and (" · medalla de " .. e.md) or "")))
            if detail then
                for k, l in ipairs(e.laps) do
                    local ss = {}
                    for j, s in ipairs(l.sec or {}) do ss[j] = ("S%d %d/%s"):format(j, s.n, clock(s.secs)) end
                    ns.Print(("      %d.ª %s · %s · %s%s%s"):format(k, plantas(l.n or 0), oro(l.c), clock(l.secs),
                        k == e.best and " · la mejor" or "", #ss > 0 and (" · " .. table.concat(ss, " · ")) or ""))
                end
            end
        end
    end
    return days
end

-- El texto de la pestaña «Grandes premios» del tablón: el circuito, los récords por número de vueltas, los
-- sectores y lo corrido por días, desglosado. Líneas ya con color.
function GP.Text(map)
    local H = ns.Style.Hex
    local d = OroborosDB and OroborosDB.carrera and OroborosDB.carrera[map]
    local c = ns.Ruta.Circuit(map)
    local out = {}
    local z, si = GP.Zone(map), GP.StartStop(map)
    out[#out + 1] = ("%s  %s · %s"):format(H("accent", "CIRCUITO"),
        z and ("%s, %d paradas%s"):format(GP.ZoneName(z), c and #c.ord or 0,
            #(d and d.zonas or {}) > 1 and (" (la %d de %d)"):format(select(2, GP.Zones(map)), #d.zonas) or "") or ("el mapa entero, %d paradas"):format(c and #c.ord or 0),
        si and ("salida en la parada %d"):format(si) or "sin salida todavía (se fija al abrir el primero)")
    local g = GP.Current(map)
    if g then out[#out + 1] = H("good", GP.Line() or "") end
    if not d or not d.gps or #d.gps == 0 then
        out[#out + 1] = ""
        out[#out + 1] = H("muted", "Aún no has corrido ningún gran premio aquí. /oro gp 3, o el cronómetro del panel, abre uno de tres vueltas.")
        return table.concat(out, "\n"), out
    end
    -- récords: el mejor de cada número de vueltas, con la zona de ahora
    local byN, order = {}, {}
    local zid = zoneId(map)
    for _, e in ipairs(d.gps) do
        if not e.ab and (e.z or 0) == zid then
            local o = byN[e.N]
            if not o then o = { n = 0 }; byN[e.N] = o; order[#order + 1] = e.N end
            o.n = o.n + 1
            if not o.best or e.c > o.best.c then o.best = e end
        end
    end
    table.sort(order)
    out[#out + 1] = ""
    out[#out + 1] = H("accent", "RÉCORDS") .. H("muted", "  el mejor de cada número de vueltas, por oro")
    if #order == 0 then out[#out + 1] = H("muted", "   ninguno entero con esta zona todavía") end
    for _, N in ipairs(order) do
        local b = byN[N].best
        out[#out + 1] = ("   %s  %s · %s · %s  %s"):format(H("value", vueltas(N)), plantas(b.n), oro(b.c), clock(b.secs),
            H("muted", ("%s · %s por vuelta · %d %s"):format(date("%d/%m", b.t), oro(b.c / N), byN[N].n, byN[N].n == 1 and "corrido" or "corridos")))
        local m = GP.Medals(map, N)
        if m.oro + m.plata + m.bronce > 0 then
            out[#out] = out[#out] .. H("muted", ("  · medallas: %d oro, %d plata, %d bronce"):format(m.oro, m.plata, m.bronce))
        end
    end
    -- comparativa: lo que rinde cada circuito de este mapa (mapa entero, zonas, una sola planta)
    local cmp = GP.Compare(map)
    if #cmp > 1 then
        local top = 1
        for k = 2, #cmp do if cmp[k].gph > cmp[top].gph then top = k end end
        out[#out + 1] = ""
        out[#out + 1] = H("accent", "COMPARATIVA") .. H("muted", "  grandes premios enteros de cada circuito de este mapa")
        for k, o in ipairs(cmp) do
            out[#out + 1] = ("   %s  %s por hora · %s por vuelta · %s plantas por vuelta  %s"):format(H(k == top and "good" or "value", o.name),
                oro(o.gph), clock(o.lap), (("%.1f"):format(o.n / o.laps):gsub("%.", ",")),
                H("muted", ("%d GP%s"):format(o.gps, o.on and " · puesto" or "")))
        end
    end
    -- sectores: la media por vuelta de cada tercio del circuito
    local st = GP.SectorStats(map)
    if st[1].laps > 0 then
        local top = 1
        for k = 2, #st do if st[k].c > st[top].c then top = k end end
        out[#out + 1] = ""
        out[#out + 1] = H("accent", "SECTORES") .. H("muted", ("  media por vuelta, en %d vueltas"):format(st[1].laps))
        for k, o in ipairs(st) do
            out[#out + 1] = ("   %s  %s plantas · %s · %s  %s"):format(H(k == top and "good" or "value", "S" .. k),
                (("%.1f"):format(o.n):gsub("%.", ",")), oro(o.c), clock(o.secs), H("muted", "mejor " .. oro(o.best)))
        end
    end
    -- por días, lo más reciente arriba; cada gran premio con sus vueltas en una línea
    out[#out + 1] = ""
    out[#out + 1] = H("accent", "POR DÍAS")
    local room = 26
    for _, o in ipairs(GP.Days(map)) do
        if #out >= room then break end
        out[#out + 1] = ("%s  %s  %s · %s · %s · %s"):format(H("value", o.day), H("muted", ("%d GP"):format(#o.gps)), vueltas(o.laps),
            plantas(o.n), oro(o.c), clock(o.secs))
        for _, e in ipairs(o.gps) do
            if #out >= room then break end
            local laps = {}
            for k, l in ipairs(e.laps) do
                local t = ("%d"):format(l.n or 0)
                laps[k] = k == e.best and H("good", t) or t
            end
            out[#out + 1] = ("   %s  %s  %s · %s · %s  %s%s"):format(date("%H:%M", e.t),
                e.ab and H("bad", ("abandonado %d/%d"):format(#e.laps, e.N)) or vueltas(e.N), plantas(e.n), oro(e.c), clock(e.secs),
                H("muted", "plantas por vuelta: ") .. table.concat(laps, " · "),
                (e.rec and H("good", "  récord") or "") .. (e.md and H("value", "  " .. e.md) or ""))
        end
    end
    return table.concat(out, "\n"), out
end

-- /oro gp [vueltas] · parar · salida · zona [fin | borrar] · lista [detalle]
function GP.Command(rest)
    rest = (rest or ""):match("^%s*(.-)%s*$"):lower()
    local map, x, y = ns.Farm.Position()
    if rest == "parar" or rest == "stop" then GP.Stop()
    elseif rest == "salida" then
        if OroborosDB.gp then ns.Print("Gran premio: la salida no se mueve con uno en marcha.") return end
        local i = map and GP.SetStart(map, x, y)
        ns.Print(i and ("Gran premio: la salida de este circuito queda en la parada %d."):format(i)
            or "Gran premio: este mapa no tiene circuito todavía.")
        pcall(ns.Ruta.Tick, true)
    elseif rest == "zona" then
        local shown = WorldMapFrame and WorldMapFrame.IsShown and WorldMapFrame:IsShown() and WorldMapFrame.GetMapID and WorldMapFrame:GetMapID()
        GP.DrawStart(shown or map)
    elseif rest == "zona fin" then GP.DrawEnd(true)
    elseif rest == "zona borrar" then
        GP.draw = nil
        ns.Print(map and GP.ClearZone(map) and "Zona de carrera borrada: el circuito vuelve a ser el mapa entero."
            or "No hay zona de carrera que borrar aquí (o hay un gran premio en marcha).")
        pcall(ns.Ruta._drawMap)
    elseif rest == "zona lista" then
        local list, on = GP.Zones(map)
        if #list == 0 then ns.Print("Zonas de carrera: ninguna en este mapa. /oro gp zona dibuja una en el mapa grande.") return end
        ns.Print(("Zonas de carrera de este mapa: %d. Puesta: %s. /oro gp zona <n> la cambia; /oro gp zona 0, el mapa entero."):format(
            #list, on == 0 and "el mapa entero" or ("la %d"):format(on)))
        for k, z in ipairs(list) do
            ns.Print(z.item and ("   %d%s · %s"):format(k, k == on and " (puesta)" or "", GP.ZoneName(z))
                or ("   %d%s · dibujada el %s · %d esquinas · %d paradas dentro"):format(k, k == on and " (puesta)" or "",
                    date("%d/%m %H:%M", z.t), #z.pts, stopsIn(map, z.pts)))
        end
        for _, o in ipairs(GP.Compare(map)) do
            ns.Print(("   %s: %s por hora · %s por vuelta · %d %s"):format(o.name, oro(o.gph), clock(o.lap), o.gps,
                o.gps == 1 and "gran premio" or "grandes premios"))
        end
    elseif rest:match("^planta") or rest:match("^solo") then
        GP.draw = nil
        local what = rest:gsub("^%a+%s*", "")
        local item = map and GP.FindPlant(map, what)
        if not item then
            ns.Print("uso: /oro gp planta <nombre, número o enlace>. El circuito pasa a ser solo las paradas con esa planta (por ejemplo, /oro gp planta gromsanguina). /oro gp zona 0 vuelve al mapa entero.")
            return
        end
        local n, k = GP.SetPlant(map, item)
        ns.Print(n and ("Circuito de %s: %d paradas (zona %d). Lo demás que cojas de paso también cuenta. Tiene su salida y sus récords; /oro gp zona lista los compara."):format(
            GP.ZoneName(GP.Zone(map)), n, k) or ("Circuito de una planta: %s."):format(k))
        pcall(ns.Ruta._drawMap)
    elseif rest:match("^zona %d+$") then
        GP.draw = nil
        local k, why = GP.UseZone(map, rest:match("%d+"))
        ns.Print(not k and ("Zona de carrera: %s."):format(why) or k == 0 and "Zona de carrera: el circuito es el mapa entero."
            or ("Zona de carrera %d puesta: el circuito son sus paradas, con su salida y sus récords."):format(k))
        pcall(ns.Ruta._drawMap)
    elseif rest:match("^lista") then GP.List(map, rest:match("detalle") and true or false)
    elseif rest == "" and OroborosDB.gp then ns.Print(GP.Line() .. ". /oro gp parar lo deja.")
    elseif rest == "" or tonumber(rest) then GP.Start(tonumber(rest))
    else ns.Print("uso: /oro gp [vueltas] (abre un gran premio) · parar · salida (aquí) · zona (dibujar una nueva) · zona fin · zona lista · zona <n> (ponerla; 0, el mapa entero) · zona borrar · planta <nombre> (circuito de una sola planta) · lista · lista detalle") end
end
