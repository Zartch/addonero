-- Oroboros: los nodos de cada parada de la ruta (25/12, final de docs/farmeo.md).
-- Una parada (grupo) es lo que se ve a la vez; dentro, cada planta tiene su nodo, con sus puntos. Farmeo.lua los trae
-- en g.nd = { { v = cobre por planta, id = { plantas }, pts = { { x, y } }, lk = enlace } }. Aquí se lleva:
--   · un contador de reaparición por nodo (recoger uno no pone a cero los demás de la parada);
--   · el expolio selectivo: el nodo caro vacío cuando tocaba y los baratos presentes;
--   · lo que dice el minimapa de cada punto (Mirar.lua lo lee solo, con el ratón quieto): hay algo o está vacío;
--   · el modo observación (/oro ruta observar): quedarse en un sitio a ver cómo salen las plantas;
--   · los nodos enlazados (lk): varios nodos que comparten reaparición llevan un solo contador.
-- Solo enseña información: no actúa por ti. Todo lo que se observa queda en OroborosDB.farm.obs para el planificador.
local _, ns = ...
local Ruta = ns.Ruta
local N = {}
ns.RutaNodos = N

local SPOT = 30             -- yardas: una recogida a esta distancia de un punto es de ese nodo
local VISIT_SECS = 240      -- s que dura como mucho una visita a una parada
local LEAVE = 30            -- yardas de más, sobre el alcance, a las que la visita se da por acabada
local DEAR = 2              -- «caro»: vale al menos esto por la planta mediana del mapa
local SEL_WARN = 3          -- expolios selectivos seguidos que hacen saltar el aviso
local SEL_CUT = 0.5         -- lo que se rebaja el valor esperado de los nodos caros mientras alguien se los lleva
local HERE_SECS = 120       -- s que vale «lo he visto en el minimapa» sin volver a mirarlo
local UNSEEN = 0.6          -- probabilidad de un nodo del que no se sabe nada
local NMARK_KEEP, NMARK_MAX = 7200, 600
local OBS_MAX, OBS_DAYS = 4000, 14
local READ_AGAIN, READ_WATCH = 45, 8        -- s entre dos lecturas del mismo punto: en ruta y observando
local READ_TARGET = 12                      -- y de la parada a la que vas: se relee a menudo, por si se la llevan de camino
local FAR_CLOSER = 30       -- yardas que hay que acercarse para repetir una lectura lejana que no vio nada
local READ_ALL = 90         -- s: todos los puntos de un nodo leídos vacíos en este rato = el nodo está vacío
local LINK_ALL = 300        -- s: lo mismo para todos los nodos de un enlace
local PASS_AT = 15          -- yardas: llegar así de cerca del punto de barrido sin ver nada da la parada por barrida
local WATCH_DEF, WATCH_FAR = 600, 150       -- s de observación si no se sabe la reaparición; yardas a las que se deja

local nst = {}              -- [mapa][clave del nodo] = estado { k = "mine" | "gone", a, seen, h = visto con planta, x, n, o }
local vis = {}              -- [mapa:grupo] = visita en curso { map, i, t, got = {}, seen = {}, ev = {} }
local reads = {}            -- [mapa:grupo:nodo:punto] = hora de la última lectura vacía
local doneAt = {}           -- [mapa:grupo] = hora en que la lectura dio la parada por vacía
local readAt = {}           -- [mapa:grupo:nodo:punto] = hora de la última lectura que vale, con algo o sin nada
local farAt = {}            -- [mapa:grupo:nodo:punto] = yardas desde las que se leyó de lejos sin ver nada (no prueba nada)
local watch                 -- observación en curso
N.ver = 0                   -- cambia con cada novedad de un nodo: el minimapa se repinta

local function db()
    local d = Ruta.DB()
    d.nmarks = d.nmarks or {}
    return d
end

-- Los nodos de un grupo. Sin `nd` (una sola planta, un grupo provisional o un Farmeo.lua antiguo), el grupo entero
-- es un nodo con sus puntos.
function N.Nodes(map, i)
    local r = Ruta.Map(map)
    local g = r and r.g[i]
    if not g or g.k ~= "n" then return nil end
    if g.ndc and g.ndn == #(g.pts or {}) then return g.ndc, g end
    local out = {}
    if g.nd then
        for k, n in ipairs(g.nd) do out[k] = { v = n.v or 0, id = n.id or {}, pts = n.pts or { { g.x, g.y } }, lk = n.lk, oc = n.oc or g.oc } end
    else
        local pts = {}
        for _, s in ipairs(g.pts or {}) do pts[#pts + 1] = { s[1], s[2] } end
        if #pts == 0 then pts[1] = { g.x, g.y } end
        out[1] = { v = (g.v or 0) / math.max(1, g.n or 1), id = {}, pts = pts, oc = g.oc }
    end
    g.ndc, g.ndn = out, #(g.pts or {})
    return out, g
end

local function key(i, k, n) return n and n.lk and ("L" .. n.lk) or (i .. ":" .. k) end

local function state(map, i, k, n) return nst[map] and nst[map][key(i, k, n)] or nil end

-- A partir de qué valor un nodo es «caro» en este mapa: DEAR veces la planta mediana de tus nodos
function N.DearFrom(map)
    local r = Ruta.Map(map)
    if not r then return nil end
    if r.dearN == #r.g then return r.dear end
    local vs = {}
    for i, g in ipairs(r.g) do
        if g.k == "n" and not g.rare and g.o ~= "gm" then
            for _, n in ipairs(N.Nodes(map, i) or {}) do if n.v > 0 then vs[#vs + 1] = n.v end end
        end
    end
    table.sort(vs)
    r.dearN, r.dear = #r.g, #vs >= 3 and vs[math.floor((#vs + 1) / 2)] * DEAR or nil
    return r.dear
end

function N.Dear(map, n)
    local from = N.DearFrom(map)
    return from ~= nil and n.v >= from
end

-- ¿Alguien se está llevando solo lo caro en este mapa? (aviso dado y aún sin desmentir)
function N.Selective(map) return OroborosDB and db().sel and db().sel[map] and true or false end

----------------------------------------------------------------------
-- Lo observado: OroborosDB.farm.obs = { { t, m, x, y, s, w, id, c, o } }
--   s: "h" hay algo · "v" vacío · "o" se la llevó otro · "a" ha salido
--   w: "m" minimapa · "p" al pasar de largo · "b" botón (a mano) · "d" deducido (estaba y ya no)
--   o = 1 si fue durante una observación (vale más: da la hora con poco margen)
----------------------------------------------------------------------
local function log(map, x, y, t, s, w, n)
    if not OroborosDB then return end
    OroborosDB.farm = OroborosDB.farm or {}
    local f = OroborosDB.farm
    f.obs = f.obs or {}
    local list = f.obs
    while list[1] and (#list >= OBS_MAX or (list[1].t or 0) < t - OBS_DAYS * 86400) do table.remove(list, 1) end
    list[#list + 1] = { t = t, m = map, x = x, y = y, s = s, w = w, id = n and n.id and n.id[1] or nil, c = ns.CharKey(),
        o = watch and 1 or nil }
end

local function remember(map, n, t, what)
    local m = db().nmarks
    while m[1] and (#m >= NMARK_MAX or (m[1].t or 0) < t - NMARK_KEEP) do table.remove(m, 1) end
    m[#m + 1] = { m = map, x = n.pts[1][1], y = n.pts[1][2], t = t, w = what }
end

-- Una novedad de un nodo a la hora t. what: "mine" lo has recogido · "here" hay algo · "empty" no hay nada ·
-- "taken" se lo ha llevado otro (a mano). Devuelve "robbed" si estaba vacío cuando ya tocaba y "taken" si estaba y
-- ya no. sib: en un enlace, de qué nodo es la noticia.
local function nobs(map, i, k, n, g, t, what, sib)
    nst[map] = nst[map] or {}
    local id = key(i, k, n)
    local s = nst[map][id]
    local lo, hi = Ruta.Bounds(map, g)
    N.ver = N.ver + 1
    -- para la ocupación en vivo de la capa (los enlazados no: verlos vacíos no dice nada)
    if ns.RutaCapa and not n.lk then pcall(ns.RutaCapa.Look, map, id, t, what == "mine" or what == "here") end
    if what == "mine" or what == "taken" then
        nst[map][id] = { k = what == "mine" and "mine" or "gone", a = t, n = s and s.n or nil, o = what == "taken" or nil,
            seen = what == "taken" and t or nil }
        return what == "taken" and "taken" or nil
    end
    if what == "here" then
        s = s or { k = "gone", a = t - hi }
        nst[map][id] = s
        if s.a + lo > t then s.a = t - hi end           -- ha salido antes de lo que decía la cuenta
        s.h, s.hk, s.sn = t, sib or (i .. ":" .. k), nil
        return nil
    end
    -- vacío
    if n.lk then
        -- enlazado: ver vacío uno no dice nada hasta haber mirado los demás
        s = s or { k = "gone", a = t, seen = t, fresh = true }
        nst[map][id] = s
        s.sn = s.sn or {}
        s.sn[sib or (i .. ":" .. k)] = t
        local all = true
        for _, other in ipairs(N.Linked(map, n.lk)) do
            if not (s.sn[other] and t - s.sn[other] <= LINK_ALL) then all = false end
        end
        if not all then return nil end
        if s.fresh then s.fresh = nil; s.a, s.seen = t, t return nil end
    end
    if s and s.h and t - s.h <= math.max(lo, HERE_SECS * 3) and (not n.lk or s.hk) then
        -- estaba y ya no está, sin que la recogieras tú: se la ha llevado otro (con duda hasta que lo confirmes)
        nst[map][id] = { k = "gone", a = t, seen = t, o = true, n = s.n }
        return "taken"
    end
    if not s then nst[map][id] = { k = "gone", a = t, seen = t } return nil end
    s.h, s.hk = nil, nil
    s.seen = math.max(s.seen or 0, t)
    if t < s.a + hi then return nil end                  -- aún puede no haber salido: la cuenta sigue
    local turn = math.max(1, (lo + hi) / 2)
    s.a = s.a + math.floor((t - s.a) / turn) * turn
    s.k, s.x, s.n = "gone", true, (s.n or 0) + 1
    return "robbed"
end

-- Los nodos de un enlace en este mapa: { "grupo:nodo", … }
function N.Linked(map, lk)
    local r = Ruta.Map(map)
    if not r then return {} end
    r.links = r.linksN == #r.g and r.links or nil
    if not r.links then
        r.links, r.linksN = {}, #r.g
        for i, g in ipairs(r.g) do
            if g.k == "n" and g.nd and Ruta.Usable(g) then       -- los que no entran en tu ruta no se miran nunca
                for k, n in ipairs(g.nd) do
                    if n.lk then
                        r.links[n.lk] = r.links[n.lk] or {}
                        table.insert(r.links[n.lk], i .. ":" .. k)
                    end
                end
            end
        end
    end
    return r.links[lk] or {}
end

-- El nodo de un grupo al que pertenece una recogida en (x, y) de la planta `id`: su número, o nil
function N.At(map, i, x, y, id)
    local nodes = N.Nodes(map, i)
    local r = Ruta.Map(map)
    if not nodes then return nil end
    local best, bd, mine
    for k, n in ipairs(nodes) do
        local own = #n.id == 0
        for _, q in ipairs(n.id) do if q == id then own = true end end
        for _, s in ipairs(n.pts) do
            local d = Ruta.Yards(r, x, y, s[1], s[2])
            -- gana el nodo de esa planta; el de otra solo si no hay ninguno suyo cerca
            if d <= SPOT and (not bd or (own and not mine) or (own == mine and d < bd)) and (own or not mine) then
                best, bd, mine = k, d, own
            end
        end
    end
    if not best and #nodes == 1 then return 1 end
    return best
end

-- Con un circuito de una sola planta (GranPremio.lua), ¿es este nodo de otra? Entonces no decide si toca ir a la
-- parada ni cuánto promete: se coge de paso si está. Un nodo sin objetos conocidos cuenta como de la planta.
local function minor(map, n)
    local objs = ns.GP and ns.GP.Focus and ns.GP.Focus(map)
    if not objs or not next(objs) or #n.id == 0 then return false end
    for _, id in ipairs(n.id) do if objs[id] then return false end end
    return true
end
N._minor = minor

-- Entre qué dos horas vuelve a haber algo en un nodo: w0, w1; nil si no se sabe nada
local function window(map, i, k, n, g, now)
    local s = state(map, i, k, n)
    if not s then return nil end
    if s.h and now - s.h <= HERE_SECS then
        -- en un enlace, la planta está en uno: los demás no tienen nada hasta que se recoja
        if n.lk and s.hk ~= i .. ":" .. k then
            local lo, hi = Ruta.Bounds(map, g)
            return now + lo, now + hi, s
        end
        return s.h, s.h, s, true
    end
    local lo, hi = Ruta.Bounds(map, g)
    local w0 = math.max(s.a + lo, s.seen or 0)
    -- enlazado y visto vacío este nodo (sin haber mirado aún los demás): aquí no vuelve antes del mínimo
    local own = n.lk and s.sn and s.sn[i .. ":" .. k]
    if own then w0 = math.max(w0, own + lo) end
    return w0, math.max(s.a + hi, w0), s
end

-- ¿Lleva este grupo las cuentas por nodo? Sí con varios nodos, con alguno enlazado o con algo visto en el minimapa
function N.Multi(map, i)
    local nodes = N.Nodes(map, i)
    if not nodes then return false end
    if #nodes > 1 then return true end
    return nodes[1].lk ~= nil
end

-- Para Ruta.Window: la ventana del nodo que antes vuelve. Devuelve (llevado, w0, w1, estado)
function N.Window(map, i)
    local nodes, g = N.Nodes(map, i)
    if not nodes then return false end
    local now, multi = time(), N.Multi(map, i)
    local b0, b1, bs, unknown
    for k, n in ipairs(nodes) do
        if not minor(map, n) then
            local w0, w1, s, here = window(map, i, k, n, g, now)
            if here then return true, w0, w1, s end
            if not w0 then unknown = true
            elseif not b0 or w0 + w1 < b0 + b1 then b0, b1, bs = w0, w1, s end
        end
    end
    if not multi then return false end
    if unknown then return true end
    return true, b0, b1, bs
end

-- Para Ruta.ProbAt: lo probable que es que haya algo, pesando cada nodo por lo que vale (nil si no lleva cuentas)
function N.Prob(map, i, at)
    local nodes, g = N.Nodes(map, i)
    if not nodes then return nil end
    local now, multi, sel = time(), N.Multi(map, i), N.Selective(map)
    local sum, tot, any = 0, 0, false
    for k, n in ipairs(nodes) do
        local w0, w1, _, here = window(map, i, k, n, g, now)
        -- oc (ocupación medida): pasada la reaparición, el nodo tiene planta solo esa parte de las veces
        local p = n.oc or UNSEEN
        if here then p, any = 1, true
        elseif w0 then p = (at >= w1 and 1 or at <= w0 and 0 or (at - w0) / (w1 - w0)) * (n.oc or 1) end
        local v = math.max(1, n.v) * (sel and N.Dear(map, n) and not here and SEL_CUT or 1)
        if minor(map, n) then v = 0 end
        sum, tot = sum + v * p, tot + v
    end
    if not multi and not any then return nil end
    return tot > 0 and sum / tot or nil
end

-- Lo que vale de verdad la parada ahora: con expolio selectivo en el mapa, los nodos caros cuentan la mitad
function N.Factor(map, i)
    if not N.Selective(map) then return 1 end
    local nodes = N.Nodes(map, i)
    if not nodes then return 1 end
    local full, cut = 0, 0
    for _, n in ipairs(nodes) do
        full = full + n.v
        cut = cut + n.v * (N.Dear(map, n) and SEL_CUT or 1)
    end
    return full > 0 and cut / full or 1
end

-- Color de un punto de un grupo, por lo que se sabe de su nodo: "here" hay algo, "empty" vacío, nil no se sabe
function N.PointState(map, i, x, y)
    local nodes, g = N.Nodes(map, i)
    if not nodes then return nil end
    local now = time()
    for k, n in ipairs(nodes) do
        for pi, s in ipairs(n.pts) do
            if math.abs(s[1] - x) < 1e-4 and math.abs(s[2] - y) < 1e-4 then
                local w0, _, st, here = window(map, i, k, n, g, now)
                if here then return (#n.pts == 1 or st.hp == nil or st.hp == pi) and "here" or "empty" end
                if w0 and now < w0 then return "empty" end
                return nil
            end
        end
    end
    return nil
end

----------------------------------------------------------------------
-- Visitas: lo que se recoge y lo que se ve en una parada, y al acabar, qué nodos estaban vacíos
----------------------------------------------------------------------
local function visit(map, i, t)
    local id = map .. ":" .. i
    if vis[id] and t - vis[id].t > VISIT_SECS then vis[id] = nil end       -- una visita vieja no cuenta para esta pasada
    vis[id] = vis[id] or { map = map, i = i, t = t, got = {}, seen = {}, ev = {} }
    return vis[id]
end

-- El expolio selectivo se mira al acabar la visita: lo caro vacío cuando tocaba y lo barato presente
local function selective(map, v, nodes)
    local dearGone, dearGot, cheapHere = false, false, false
    for k, n in ipairs(nodes) do
        local dear = N.Dear(map, n)
        if dear and (v.ev[k] == "robbed" or v.ev[k] == "taken") then dearGone = true end
        if dear and v.got[k] then dearGot = true end
        if not dear and (v.got[k] or v.seen[k] == "here") then cheapHere = true end
    end
    local d = db()
    d.selRun = d.selRun or {}
    if dearGot then
        d.selRun[map] = 0
        if d.sel and d.sel[map] then
            d.sel[map] = nil
            ns.Print("Ruta: has vuelto a coger una planta cara aquí; dejo de darlas por expoliadas.")
        end
    elseif dearGone and cheapHere then
        d.selRun[map] = (d.selRun[map] or 0) + 1
        N.lastSel = { map = map, i = v.i, t = time() }
        if d.selRun[map] >= SEL_WARN and not (d.sel and d.sel[map]) then
            d.sel = d.sel or {}
            d.sel[map] = time()
            local names = {}
            for _, n in ipairs(nodes) do
                if N.Dear(map, n) and n.id[1] then names[#names + 1] = ns.DB.ItemName(n.id[1]) end
            end
            ns.Print(("Ruta: %d paradas seguidas con lo barato y sin lo caro. Alguien se lleva solo lo que vale (%s): bajo "
                .. "el valor esperado de los nodos caros y la ruta deja de dar rodeos por ellos."):format(d.selRun[map],
                    #names > 0 and table.concat(names, ", ") or "lo caro"))
        end
    end
end

local function resolve(v, t, replay)
    vis[v.map .. ":" .. v.i] = nil
    local nodes, g = N.Nodes(v.map, v.i)
    if not nodes then return end
    for k, n in ipairs(nodes) do
        if not v.got[k] and not v.seen[k] then
            v.ev[k] = nobs(v.map, v.i, k, n, g, t, "empty")
            if not replay then
                remember(v.map, n, t, "e")
                for _, s in ipairs(n.pts) do log(v.map, s[1], s[2], t, "v", "p", n) end
            end
        end
    end
    if not replay then pcall(selective, v.map, v, nodes) end
end

-- Una recogida en el grupo i (la llama Ruta.OnPick)
function N.Pick(p, i)
    if not p or p.k ~= "n" or not i then return nil end
    local nodes, g = N.Nodes(p.m, i)
    local k = N.At(p.m, i, p.x, p.y, p.id)
    if not k then return nil end
    for id, v in pairs(vis) do
        if id ~= p.m .. ":" .. i and (v.map ~= p.m or p.t - v.t > VISIT_SECS) then resolve(v, p.t) end
    end
    local v = visit(p.m, i, p.t)
    v.got[k] = true
    nobs(p.m, i, k, nodes[k], g, p.t, "mine")
    remember(p.m, nodes[k], p.t, "m")
    if watch then N.WatchEvent("y", i, k, p.t) end
    return k
end

-- El grupo i se ha dado por vacío (la llama Ruta.Mark): los nodos que no has cogido ni visto, vacíos
function N.Empty(map, i, t)
    if not N.Nodes(map, i) then return end
    resolve(visit(map, i, t), t)
end

-- Lo que contesta el minimapa de un punto de un nodo (la llama Mirar.lua): hay algo o no
-- far: el punto está más lejos que tu alcance del rastreo (/oro ruta alcance). Ahí «hay algo» vale, pero «no hay
-- nada» no prueba que esté vacío: puede que el juego aún no lo enseñe.
-- yd: yardas desde las que se ha leído. Una lectura lejana vacía no gasta la espera del punto: se repite en cuanto
-- entras en el alcance o te acercas FAR_CLOSER yardas (antes esperaba 45 s y llegabas al nodo sin saber nada).
function N.Read(map, i, k, pi, present, t, far, yd)
    local nodes, g = N.Nodes(map, i)
    local n = nodes and nodes[k]
    if not n or not n.pts[pi] then return end
    local id = map .. ":" .. i .. ":" .. k
    if far and not present then
        farAt[id .. ":" .. pi] = yd or 0
        if not yd then readAt[id .. ":" .. pi] = t end
        return
    end
    readAt[id .. ":" .. pi], farAt[id .. ":" .. pi] = t, nil
    local v = visit(map, i, t)
    local before = state(map, i, k, n)
    local was = before and before.h and t - before.h <= HERE_SECS
    if present then
        reads[id .. ":" .. pi] = nil
        nobs(map, i, k, n, g, t, "here")
        local s = state(map, i, k, n)
        if s then s.hp = pi end
        v.seen[k] = "here"
        log(map, n.pts[pi][1], n.pts[pi][2], t, "h", "m", n)
        if not was then remember(map, n, t, "h") end
        if watch and not was then N.WatchEvent("a", i, k, t, before and before.seen) end
        return
    end
    reads[id .. ":" .. pi] = t
    log(map, n.pts[pi][1], n.pts[pi][2], t, "v", "m", n)
    if before and before.man then return end            -- «Ha salido» a mano: es lo que el minimapa no ve
    if was and before.hp and before.hp ~= pi and #n.pts > 1 then return end     -- la planta está en otro punto del nodo
    for q = 1, #n.pts do
        if not (reads[id .. ":" .. q] and t - reads[id .. ":" .. q] <= READ_ALL) then return end
    end
    if v.got[k] then return end
    local ev = nobs(map, i, k, n, g, t, "empty")
    v.ev[k] = ev or v.ev[k]         -- releer el mismo nodo no borra el expolio ya visto en esta visita
    v.seen[k] = "empty"
    remember(map, n, t, "e")
    if ev == "taken" then
        -- estaba y ya no: se la ha llevado alguien. Quien tengas a la vista ahora queda apuntado como competidor
        if ns.RutaCapa and ns.RutaCapa.Suspect then pcall(ns.RutaCapa.Suspect, t) end
        log(map, n.pts[pi][1], n.pts[pi][2], t, "o", "d", n)
        if watch then N.WatchEvent("o", i, k, t, nil, true) end
    end
    -- la parada se da por vista cuando se han leído todos sus nodos: la ruta salta lo vacío sin tener que llegar
    local here = false
    for q = 1, #nodes do
        if v.seen[q] == "here" then here = true end
        if not v.seen[q] and not v.got[q] then return end
    end
    if here or next(v.got) or watch then return end
    if doneAt[map .. ":" .. i] and t - doneAt[map .. ":" .. i] < VISIT_SECS then return end     -- ya se marcó en esta pasada
    doneAt[map .. ":" .. i] = t
    Ruta.Done(map, i)
    Ruta.Mark(map, g.x, g.y, t, true)
end

-- Los puntos que conviene leer ahora en el minimapa: { { i, k, pi, x, y, yd } }, de cerca a lejos
function N.Wants(map, x, y, now, sight, max)
    local r = Ruta.Map(map)
    local out = {}
    if not r then return out end
    local again = watch and READ_WATCH or READ_AGAIN
    local sure = ns.Mirar and ns.Mirar.Sight and ns.Mirar.Sight() or Ruta.Reach()
    local ch, cm = Ruta.Chain()
    local tgt = cm == map and ch and ch[1] and ch[1].i or nil        -- la parada a la que vas: lo primero que se lee
    for i, g in ipairs(r.g) do
        if g.k == "n" and not g.rare and Ruta.Usable(g) and Ruta.Yards(r, x, y, g.x, g.y) <= sight + (g.rad or 0) then
            local v = vis[map .. ":" .. i]
            for k, n in ipairs(N.Nodes(map, i)) do
                if not (v and v.got[k]) then
                    local sn = state(map, i, k, n)
                    local wait = sn and sn.h and not sn.man and now - sn.h <= HERE_SECS and READ_WATCH or again
                    if i == tgt then wait = math.min(wait, READ_TARGET) end
                    for pi, s in ipairs(n.pts) do
                        local yd = Ruta.Yards(r, x, y, s[1], s[2])
                        local id = map .. ":" .. i .. ":" .. k .. ":" .. pi
                        local last, lf = readAt[id], farAt[id]
                        local farWait = lf and yd > sure and yd > lf - FAR_CLOSER
                        if yd <= sight and not (last and now - last < wait) and not farWait then
                            out[#out + 1] = { i = i, k = k, pi = pi, x = s[1], y = s[2], yd = yd, tgt = i == tgt or nil }
                        end
                    end
                end
            end
        end
    end
    table.sort(out, function(a, b)
        if (a.tgt and 1 or 0) ~= (b.tgt and 1 or 0) then return a.tgt ~= nil end
        return a.yd < b.yd
    end)
    while #out > (max or 3) do table.remove(out) end
    return out
end

-- A dónde ir dentro de un grupo (para Ruta.Target): si se ve alguna planta, a la más cara (la tuya: lo caro primero)
function N.Target(map, i, x, y)
    local nodes, g = N.Nodes(map, i)
    if not nodes then return nil end
    local r, now, v = Ruta.Map(map), time(), vis[map .. ":" .. i]
    local best, bv, bd
    for k, n in ipairs(nodes) do
        local _, _, s, here = window(map, i, k, n, g, now)
        if here and not (v and v.got[k]) then
            local pt = n.pts[s.hp or 1] or n.pts[1]
            local d = Ruta.Yards(r, x or g.x, y or g.y, pt[1], pt[2])
            if not best or n.v > bv or (n.v == bv and d < bd) then best, bv, bd = pt, n.v, d end
        end
    end
    if best then return best[1], best[2], bv end
    return nil
end

-- Lo que se ve ahora mismo en el mapa: { { i, k, x, y, v, yd } } de más caro a más barato
function N.Seen(map, x, y, now)
    local r = Ruta.Map(map)
    local out = {}
    for id, s in pairs(nst[map] or {}) do
        if s.h and now - s.h <= HERE_SECS and s.hk then
            local i, k = s.hk:match("^(%d+):(%d+)$")
            i, k = tonumber(i), tonumber(k)
            local nodes = i and N.Nodes(map, i)
            local n, v = nodes and nodes[k], vis[map .. ":" .. (i or 0)]
            if n and Ruta.Usable(r.g[i]) and not (v and v.got[k]) then
                local pt = n.pts[s.hp or 1] or n.pts[1]
                out[#out + 1] = { i = i, k = k, x = pt[1], y = pt[2], v = n.v, yd = Ruta.Yards(r, x, y, pt[1], pt[2]) }
            end
        end
    end
    table.sort(out, function(a, b) if a.v ~= b.v then return a.v > b.v end return a.yd < b.yd end)
    return out
end

-- Recoger lo que se ve (la llama Ruta.Tick con la cadena ya hecha): la planta más cara a la vista pasa a ser la
-- primera parada. Una barata solo se deja si ir a por ella cuesta más de lo que vale a tu ritmo de farmeo.
function N.Chain(chain, map, x, y, now, max)
    local r = Ruta.Map(map)
    if not r then return chain end
    local seen = N.Seen(map, x, y, now)
    if #seen == 0 then return chain end
    local rate = nil
    local ok, _, gph = pcall(Ruta.PaceNum)
    if ok and gph then rate = gph * 10000 / 3600 end        -- cobre por segundo
    local first = chain[1] and r.g[chain[1].i]
    for _, e in ipairs(seen) do
        local go = Ruta.Travel(e.yd)
        local extra = go + 6
        if first and chain[1].i ~= e.i then
            extra = extra + Ruta.Travel(Ruta.Yards(r, e.x, e.y, first.x, first.y)) - Ruta.Travel(Ruta.Yards(r, x, y, first.x, first.y))
        end
        if not rate or e.v >= rate * math.max(0, extra) then
            for k = #chain, 1, -1 do if chain[k].i == e.i then table.remove(chain, k) end end
            table.insert(chain, 1, { i = e.i, eta = go, p = 1, seen = true })
            while #chain > (max or 5) do table.remove(chain) end
            return chain
        end
    end
    return chain
end

----------------------------------------------------------------------
-- Modo observación: quedarte en un sitio a ver cómo salen (/oro ruta observar)
----------------------------------------------------------------------
function N.Watching() return watch end

local function label(map, i, k)
    local nodes = N.Nodes(map, i)
    local n = nodes and nodes[k]
    return ("%d.%d %s"):format(i, k, n and n.id[1] and ns.DB.ItemName(n.id[1]) or "nodo")
end

-- Un suceso de la observación. kind: "a" ha salido · "o" se la llevó otro · "y" la has cogido tú. since: la última
-- vez que se vio vacío (el margen de la hora de salida); doubt: deducido, sin confirmar.
function N.WatchEvent(kind, i, k, t, since, doubt)
    if not watch then return end
    watch.ev[#watch.ev + 1] = { t = t, k = kind, i = i, n = k, since = since, d = doubt and 1 or nil }
end

-- El nodo de la observación más cercano a ti (o el número n de la lista)
local function nearest(want)
    if not watch then return nil end
    local map, x, y = ns.Farm.Position()
    local r = Ruta.Map(watch.map)
    if not r or map ~= watch.map then return nil end
    local best, bd, c = nil, nil, 0
    for _, i in ipairs(watch.g) do
        for k, n in ipairs(N.Nodes(watch.map, i) or {}) do
            c = c + 1
            if want and c == want then return i, k end
            for _, s in ipairs(n.pts) do
                local d = Ruta.Yards(r, x, y, s[1], s[2])
                if not bd or d < bd then best, bd = { i, k }, d end
            end
        end
    end
    if want or not best then return nil end
    return best[1], best[2]
end

-- Los nodos que se están observando, numerados como en la barra: { { n, i, k, label, yd } }
function N.Choices()
    local out = {}
    if not watch then return out end
    local map, x, y = ns.Farm.Position()
    local r = Ruta.Map(watch.map)
    for _, i in ipairs(watch.g) do
        for k, n in ipairs(N.Nodes(watch.map, i) or {}) do
            local yd
            for _, s in ipairs(n.pts) do
                local d = r and map == watch.map and Ruta.Yards(r, x, y, s[1], s[2]) or nil
                if d and (not yd or d < yd) then yd = d end
            end
            out[#out + 1] = { n = #out + 1, i = i, k = k, label = label(watch.map, i, k), yd = yd }
        end
    end
    return out
end

-- Con varios nodos a la vista hay que decir cuál: una lista de botones bajo la barra, uno por nodo
local picker
local PICK_MAX = 8
local function ask(kind, list)
    N.asking = kind
    local hud = Ruta.Hud()
    if not (hud and CreateFrame) then return end
    if not picker then
        picker = CreateFrame("Frame", "OroborosRutaElegir", UIParent, BackdropTemplateMixin and "BackdropTemplate" or nil)
        picker:SetPoint("TOP", hud, "BOTTOM", 0, -2)
        if picker.SetBackdrop then
            picker:SetBackdrop({ bgFile = "Interface\\Buttons\\WHITE8X8" })
            picker:SetBackdropColor(0, 0, 0, 0.7)
        end
        picker.title = picker:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
        picker.title:SetPoint("TOPLEFT", 8, -6)
        picker.b = {}
    end
    picker.title:SetText(kind == "a" and "¿Cuál ha salido?" or "¿Cuál se han llevado?")
    local shown = math.min(#list, PICK_MAX)
    for j = 1, shown do
        local b = picker.b[j]
        if not b then
            b = CreateFrame("Button", nil, picker, "UIPanelButtonTemplate")
            b:SetSize(240, 20)
            b:SetPoint("TOPLEFT", 8, -4 - 20 * j)
            picker.b[j] = b
        end
        local c = list[j]
        b:SetText(("%d · %s%s"):format(c.n, c.label, c.yd and (" · %d yd"):format(c.yd) or ""))
        b:SetScript("OnClick", function() N.Manual(N.asking or kind, c.n) end)
        b:Show()
    end
    for j = shown + 1, #picker.b do picker.b[j]:Hide() end
    picker:SetSize(256, 30 + 20 * shown)
    picker:Show()
end
function N.Picker() return picker end

-- Los botones para lo que el addon no puede ver: «Ha salido» y «Se la ha llevado otro»
function N.Manual(kind, want)
    if not watch then ns.Print("Ruta: esto es para el modo observación (/oro ruta observar).") return end
    if not want then
        local list = N.Choices()
        if #list > 1 then       -- varios a la vista: se pregunta cuál, en vez de suponer el más cercano
            pcall(ask, kind, list)
            local names = {}
            for j = 1, math.min(#list, PICK_MAX) do names[#names + 1] = ("%d %s"):format(list[j].n, list[j].label) end
            ns.Print(("Ruta: ¿cuál? Pulsa su botón o escribe /oro ruta %s <número>: %s."):format(kind == "a" and "salio" or "otro",
                table.concat(names, " · ")))
            return
        end
    end
    N.asking = nil
    if picker then picker:Hide() end
    local i, k = nearest(want)
    if not i then ns.Print("Ruta: no encuentro ese nodo entre los que estás observando.") return end
    local nodes, g = N.Nodes(watch.map, i)
    local n, t = nodes[k], time()
    if kind == "a" then
        nobs(watch.map, i, k, n, g, t, "here")
        local s = state(watch.map, i, k, n)
        if s then s.man, s.h = t, t + 1e7 end       -- vale hasta que la recojas o digas que se la han llevado
        remember(watch.map, n, t, "h")
        log(watch.map, n.pts[1][1], n.pts[1][2], t, "a", "b", n)
        N.WatchEvent("a", i, k, t)
        ns.Print(("Ruta: apuntado, ha salido %s."):format(label(watch.map, i, k)))
    else
        local last          -- si ya estaba apuntado con duda (estaba y dejó de estar), esto lo confirma
        for j = #watch.ev, 1, -1 do
            local e = watch.ev[j]
            if e.k == "o" and e.d and e.i == i and e.n == k and t - e.t <= 120 then last = e break end
        end
        nobs(watch.map, i, k, n, g, t, "taken")
        remember(watch.map, n, t, "o")
        log(watch.map, n.pts[1][1], n.pts[1][2], t, "o", "b", n)
        if last then last.d = nil else N.WatchEvent("o", i, k, t) end
        ns.Print(("Ruta: apuntado, se han llevado %s."):format(label(watch.map, i, k)))
    end
    Ruta.Tick(true)
end

-- Resumen al terminar: cuántas veces salió cada nodo, cada cuánto, y si dos salieron a la vez o se turnaron
function N.WatchSummary(w)
    local by, order = {}, {}
    for _, e in ipairs(w.ev) do
        local id = e.i .. ":" .. e.n
        if not by[id] then by[id] = { i = e.i, n = e.n, out = 0, gaps = {}, took = 0, mine = 0 }; order[#order + 1] = id end
        local b = by[id]
        if e.k == "a" then
            b.out = b.out + 1
            if b.gone then b.gaps[#b.gaps + 1] = e.t - b.gone; b.gone = nil end
            b.up = e.t
        else
            if e.k == "o" then b.took = b.took + 1 else b.mine = b.mine + 1 end
            b.gone, b.up = e.t, nil
        end
    end
    local lines = {}
    for _, id in ipairs(order) do
        local b = by[id]
        local gap = ""
        if #b.gaps > 0 then
            table.sort(b.gaps)
            gap = (", vuelve a los %d-%d s"):format(b.gaps[1], b.gaps[#b.gaps])
        end
        lines[#lines + 1] = ("%s: salió %d, tú %d, otro %d%s"):format(label(w.map, b.i, b.n), b.out, b.mine, b.took, gap)
    end
    -- ¿dos nodos de la misma planta con planta a la vez? (rompe un enlace) ¿o se turnaron? (lo apoya)
    local up, both = {}, 0
    for _, e in ipairs(w.ev) do
        local id = e.i .. ":" .. e.n
        if e.k == "a" then
            for other in pairs(up) do if other ~= id then both = both + 1 end end
            up[id] = true
        else up[id] = nil end
    end
    return lines, both
end

-- Termina la observación en curso, con su resumen (tick: repasar la ruta después)
function N.WatchEnd(tick)
    if watch then N.Watch(false, not tick) end
end

function N.Watch(on, quiet)
    if not OroborosDB then return end
    local now = time()
    if watch and on ~= true then
        local w = watch
        watch = nil
        N.asking = nil
        if picker then picker:Hide() end
        for _, s in pairs(nst[w.map] or {}) do      -- lo apuntado a mano deja de darse por seguro al terminar
            if s.man then s.man, s.h = nil, now end
        end
        local lines, both = N.WatchSummary(w)
        ns.Print(("Ruta: observación terminada (%d min, %d sucesos)."):format(math.floor((now - w.t0) / 60 + 0.5), #w.ev))
        for _, l in ipairs(lines) do ns.Print("  " .. l) end
        if #w.g > 1 or #lines > 1 then
            ns.Print(both > 0 and ("  %d veces hubo planta en dos nodos a la vez: no comparten reaparición."):format(both)
                or "  Nunca hubo planta en dos nodos a la vez: puede que compartan reaparición.")
        end
        local d = db()
        d.watches = d.watches or {}
        d.watches[#d.watches + 1] = { m = w.map, x = w.x, y = w.y, t0 = w.t0, t1 = now, ev = w.ev }
        while #d.watches > 20 do table.remove(d.watches, 1) end
        if not quiet then Ruta.Tick(true) end
        return
    end
    if watch or on == false then return end
    if not Ruta.On() then ns.Print("Ruta: enciende antes la ruta (/oro ruta); la observación la necesita.") return end
    local map, x, y = ns.Farm.Position()
    local r = Ruta.Map(map)
    if not r then ns.Print("Ruta: no hay grupos en este mapa que observar.") return end
    local reach, gs, secs = Ruta.Reach(), {}, nil
    for i, g in ipairs(r.g) do
        if g.k == "n" and not g.rare and Ruta.Usable(g) and Ruta.Yards(r, x, y, g.x, g.y) <= reach + (g.rad or 0) then
            gs[#gs + 1] = i
            local _, hi = Ruta.Bounds(map, g)
            local known = g.s ~= 1 or (db().resp and db().resp[map .. ":" .. (g.p or "n")] and db().resp[map .. ":" .. (g.p or "n")].hi)
            if known then secs = math.max(secs or 0, 2 * hi) end
        end
    end
    if #gs == 0 then ns.Print("Ruta: no tienes ninguna parada a la vista. Acércate a una y repite.") return end
    watch = { map = map, x = x, y = y, t0 = now, till = now + (secs or WATCH_DEF), g = gs, ev = {} }
    ns.Print(("Ruta: observando %d parada(s) durante %d minutos%s. No muevas el ratón: el minimapa se lee solo. "
        .. "Botones: «Ha salido» y «Otro» para lo que yo no vea. /oro ruta observar otra vez para terminar.")
        :format(#gs, math.floor((watch.till - now) / 60 + 0.5), secs and " (dos reapariciones largas)" or " (aún no se sabe la reaparición)"))
    Ruta.Tick(true)
end

-- Las dos líneas de la barra mientras se observa
function N.WatchLines(now)
    local w = watch
    local function mmss(s) return ("%d:%02d"):format(math.floor(s / 60), s % 60) end
    local l1 = ("Observando · %s de %s · %d sucesos"):format(mmss(now - w.t0), mmss(w.till - w.t0), #w.ev)
    local parts, c = {}, 0
    for _, i in ipairs(w.g) do
        local nodes, g = N.Nodes(w.map, i)
        for k, n in ipairs(nodes or {}) do
            c = c + 1
            local w0, _, _, here = window(w.map, i, k, n, g, now)
            local what = here and "|cff33ff33hay|r" or not w0 and "?" or ("vacío %s"):format(mmss(math.max(0, now - (state(w.map, i, k, n).seen or now))))
            if #parts < 4 then parts[#parts + 1] = ("%d %s: %s"):format(c, n.id[1] and ns.DB.ItemName(n.id[1]) or "nodo", what) end
        end
    end
    return l1, table.concat(parts, " · ")
end

----------------------------------------------------------------------
-- El repaso (lo llama Ruta.Tick antes de calcular la cadena) y la carga
----------------------------------------------------------------------
function N.Tick(map, x, y, now)
    local reach = Ruta.Reach()
    for id, v in pairs(vis) do
        local r = Ruta.Map(v.map)
        local g = r and r.g[v.i]
        local staying = watch and v.map == watch.map       -- observando no se da nada por vacío por el paso del rato
        if not g or v.map ~= map or (now - v.t > VISIT_SECS and not staying)
            or Ruta.Yards(r, x, y, g.x, g.y) > (g.rad or 0) + math.max(reach, 185) + LEAVE then
            if g and (next(v.got) or next(v.seen)) then resolve(v, now) else vis[id] = nil end
        end
    end
    if watch then
        local r = Ruta.Map(watch.map)
        if now >= watch.till or map ~= watch.map or not r or Ruta.Yards(r, x, y, watch.x, watch.y) > WATCH_FAR then
            N.Watch()       -- termina y resume
        end
    end
    if OroborosDB and db().auto ~= false and ns.Mirar and ns.Mirar.Auto then pcall(ns.Mirar.Auto, map, x, y, now) end
end

-- ¿Has llegado al punto de barrido de la primera parada sin ver nada? Entonces está barrida: a la siguiente.
function N.Swept(chain, map, x, y, now)
    local c = chain[1]
    local r = Ruta.Map(map)
    local g = c and r and r.g[c.i]
    if not g or c.seen or c.more or g.k ~= "n" then return false end
    local tx, ty = Ruta.Target(map, c.i, x, y)
    if Ruta.Yards(r, x, y, tx, ty) > PASS_AT then return false end
    if #N.Seen(map, x, y, now) > 0 then return false end
    return true
end

function N.Rebuild()
    N.WatchEnd()
    nst, vis, reads, readAt, farAt, doneAt, watch = {}, {}, {}, {}, {}, {}, nil
    if not OroborosDB then return end
    for _, m in ipairs(db().nmarks) do
        local i, d = Ruta.Nearest(m.m, m.x, m.y)
        local k = i and d <= 120 and N.At(m.m, i, m.x, m.y, nil)
        if k then
            local nodes, g = N.Nodes(m.m, i)
            local n = nodes[k]
            -- solo vale si es el mismo nodo: su primer punto está donde se apuntó
            if Ruta.Yards(Ruta.Map(m.m), m.x, m.y, n.pts[1][1], n.pts[1][2]) <= SPOT then
                nobs(m.m, i, k, n, g, m.t, m.w == "m" and "mine" or m.w == "o" and "taken" or m.w == "h" and "here" or "empty")
            end
        end
    end
end

N._state = function(map, i, k) local nodes = N.Nodes(map, i); return nodes and state(map, i, k, nodes[k]) end
N._vis = function() return vis end
