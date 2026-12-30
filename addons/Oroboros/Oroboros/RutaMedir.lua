-- Oroboros: medir la vuelta con PathLab (/oro ruta medir, docs/farmeo.md). PathLab conoce el terreno: se le pide
-- el camino a pie de cada parada a sus vecinas y se apuntan las yardas reales y unos pocos puntos del camino en
-- OroborosDB.farm.paths. Fuera del juego (tools/oroboros_ruta.py, `real`) la vuelta se ordena con esas yardas y
-- los tramos se pintan por donde se puede pasar, sin cruzar montañas. Solo pregunta y apunta: no mueve nada.
local _, ns = ...
local M = {}
ns.RutaMedir = M

M.NEAR = 6          -- vecinas de cada parada a las que se mide el camino
M.MAX_PTS = 10      -- puntos intermedios que se guardan de cada camino
M.KEEP = 4000       -- tramos guardados como mucho (se van los más antiguos)
M.TIMEOUT = 20      -- s: si PathLab no contesta un tramo en este tiempo, se pasa al siguiente

local job           -- { map, r, queue = { {a, b} }, at, ok, fail, skip, t, token }

local function store()
    OroborosDB.farm = OroborosDB.farm or {}
    OroborosDB.farm.paths = OroborosDB.farm.paths or {}
    return OroborosDB.farm.paths
end

local function r4(v) return math.floor(v * 1e4 + 0.5) / 1e4 end

-- La clave de un tramo: mapa y los dos extremos, redondeados (el tramo se mide en un solo sentido)
function M.Key(map, a, b)
    return ("%d:%.4f:%.4f:%.4f:%.4f"):format(map, a.x, a.y, b.x, b.y)
end

-- De 0 a 1 en el mapa a yardas del mundo (las de UnitPosition, que son las de PathLab), y al revés
function M.ToWorld(map, x, y)
    if not (C_Map and C_Map.GetWorldPosFromMapPos and CreateVector2D) then return nil end
    local ok, inst, v = pcall(C_Map.GetWorldPosFromMapPos, map, CreateVector2D(x, y))
    if not ok or not inst or not v then return nil end
    local wx, wy = v.x, v.y
    if v.GetXY then wx, wy = v:GetXY() end
    return inst, wx, wy
end

function M.ToMap(map, inst, wx, wy)
    if not (C_Map and C_Map.GetMapPosFromWorldPos and CreateVector2D) then return nil end
    local ok, _, v = pcall(C_Map.GetMapPosFromWorldPos, inst, CreateVector2D(wx, wy), map)
    if not ok or not v then return nil end
    local x, y = v.x, v.y
    if v.GetXY then x, y = v:GetXY() end
    return x, y
end

-- Los tramos que hay que medir en un mapa: cada parada de la vuelta con sus NEAR vecinas más cercanas en línea
-- recta, cada pareja una sola vez. { { a = grupo, b = grupo } }, con a < b.
function M.Pairs(map)
    local Ruta = ns.Ruta
    local r, c = Ruta.Map(map), Ruta.Circuit(map)
    local out, seen = {}, {}
    if not r or not c then return out, r end
    for _, i in ipairs(c.ord) do
        local near = {}
        for _, j in ipairs(c.ord) do
            if j ~= i then near[#near + 1] = { j = j, d = Ruta.Yards(r, r.g[i].x, r.g[i].y, r.g[j].x, r.g[j].y) } end
        end
        table.sort(near, function(p, q) if p.d ~= q.d then return p.d < q.d end return p.j < q.j end)
        for k = 1, math.min(M.NEAR, #near) do
            local a, b = math.min(i, near[k].j), math.max(i, near[k].j)
            if not seen[a .. ":" .. b] then
                seen[a .. ":" .. b] = true
                out[#out + 1] = { a = a, b = b }
            end
        end
    end
    return out, r
end

-- Apunta un tramo medido (yd < 0: PathLab no encuentra camino a pie). pts: { {x, y}, … } de 0 a 1.
function M.Save(map, a, b, yd, pts)
    local list, key = store(), M.Key(map, a, b)
    local p = {}
    for _, q in ipairs(pts or {}) do p[#p + 1] = r4(q[1]); p[#p + 1] = r4(q[2]) end
    local e = { m = map, ax = r4(a.x), ay = r4(a.y), bx = r4(b.x), by = r4(b.y), yd = math.floor(yd + 0.5), p = p, t = time(), key = key }
    for k, old in ipairs(list) do
        if old.key == key then list[k] = e return e end
    end
    list[#list + 1] = e
    while #list > M.KEEP do table.remove(list, 1) end
    return e
end

function M.Known(map, a, b)
    local key = M.Key(map, a, b)
    for _, old in ipairs(store()) do if old.key == key then return old end end
    return nil
end

-- De los puntos del camino de PathLab (yardas del mundo) se guardan como mucho MAX_PTS, sin los extremos
function M.Thin(map, inst, points)
    local inner = {}
    for k = 2, #points - 1 do inner[#inner + 1] = points[k] end
    local out, n = {}, #inner
    local take = math.min(n, M.MAX_PTS)
    for k = 1, take do
        local q = inner[take == n and k or math.floor((k - 0.5) * n / take) + 1]
        local x, y = M.ToMap(map, inst, q.x, q.y)
        if x and y and x >= 0 and x <= 1 and y >= 0 and y <= 1 then out[#out + 1] = { x, y } end
    end
    return out
end

local step

local function finish()
    local j = job
    job = nil
    if not j then return end
    ns.Print(("Ruta: medidos %d tramos con PathLab (%d sin camino a pie, %d ya estaban). Haz /reload para que el panel ordene la vuelta con ellos.")
        :format(j.ok, j.fail, j.skip))
end

local function later(fn)
    if C_Timer and C_Timer.After then C_Timer.After(0, fn) else fn() end
end

step = function()
    local j = job
    if not j then return end
    j.at = j.at + 1
    local pr = j.queue[j.at]
    if not pr then finish() return end
    local a, b = j.r.g[pr.a], j.r.g[pr.b]
    if not j.all and M.Known(j.map, a, b) then j.skip = j.skip + 1 return step() end
    local inst, ax, ay = M.ToWorld(j.map, a.x, a.y)
    local inst2, bx, by = M.ToWorld(j.map, b.x, b.y)
    if not inst or inst ~= inst2 then j.fail = j.fail + 1 return later(step) end
    local token = {}
    j.token, j.t = token, time()
    local function done(path)
        if job ~= j or j.token ~= token then return end       -- contestó tarde: ese tramo ya se saltó
        j.token = nil
        if type(path) == "table" and type(path.length) == "number" and type(path.points) == "table" then
            M.Save(j.map, a, b, path.length, M.Thin(j.map, inst, path.points))
            j.ok = j.ok + 1
        else
            M.Save(j.map, a, b, -1)
            j.fail = j.fail + 1
        end
        if (j.ok + j.fail) % 25 == 0 then ns.Print(("Ruta: midiendo… %d de %d tramos."):format(j.at, #j.queue)) end
        later(step)
    end
    local ok, sent = pcall(PathlabAPI.FindWorldPath, inst, ax, ay, bx, by, done)
    if not (ok and sent) then                                   -- cola llena o PathLab apagado: se reintenta luego
        j.token = nil
        j.at = j.at - 1
        j.retry = (j.retry or 0) + 1
        if j.retry > 50 then
            ns.Print("Ruta: PathLab no acepta la consulta (¿está apagado?). Lo dejo.")
            finish()
            return
        end
        if C_Timer and C_Timer.After then C_Timer.After(1, step) else finish() end
    end
end

-- Si PathLab se queda callado con un tramo, se pasa al siguiente (lo llama el repaso de la ruta)
function M.Tick(now)
    local j = job
    if j and j.token and (now or time()) - j.t > M.TIMEOUT then
        j.token = nil
        j.fail = j.fail + 1
        step()
    end
end

function M.Running() return job ~= nil end

-- /oro ruta medir [todo | parar]
function M.Command(rest)
    rest = rest or ""
    if rest == "parar" then
        if job then finish() else ns.Print("Ruta: no estoy midiendo nada.") end
        return
    end
    if job then ns.Print(("Ruta: ya estoy midiendo (%d de %d). /oro ruta medir parar lo corta."):format(job.at, #job.queue)) return end
    if type(PathlabAPI) ~= "table" or type(PathlabAPI.FindWorldPath) ~= "function" then
        ns.Print("Ruta: para medir hace falta PathLab cargado (versión con FindWorldPath).")
        return
    end
    local map = ns.Ruta.pos and ns.Ruta.pos.map or (C_Map and C_Map.GetBestMapForUnit and C_Map.GetBestMapForUnit("player"))
    local queue, r = M.Pairs(map)
    if not r or #queue == 0 then
        ns.Print("Ruta: este mapa no tiene vuelta que medir (hacen falta al menos dos paradas con recogidas tuyas).")
        return
    end
    job = { map = map, r = r, queue = queue, at = 0, ok = 0, fail = 0, skip = 0, all = rest == "todo", t = time() }
    ns.Print(("Ruta: mido con PathLab %d tramos entre paradas. Puedes seguir jugando; aviso al acabar."):format(#queue))
    step()
end
