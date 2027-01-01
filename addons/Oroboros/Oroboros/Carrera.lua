-- Oroboros: circuitos, la recolección como carrera (docs/planes/2026-12-26-circuitos.md, entregas 1 a 4).
-- Cada zona con vuelta es un circuito y cada pasada, una vuelta con sus marcas: plantas y oro. La sesión (la visita
-- a la zona) lleva la otra cuenta: oro por hora. Ruta.lua avisa de cuándo se abre una vuelta, de cada parada y de
-- cuándo se cierra o se deja; aquí van las cuentas, las marcas, el cartel de meta y el tablón (/oro carrera).
-- Solo enseña información: no actúa por ti.
-- OroborosDB.carrera = { [mapa] = { name, ti,
--     laps = { { t, secs, N = paradas del circuito, st = paradas hechas, n = plantas, c = cobre, dry = racha seca,
--                u = unidades, lk = suerte (unidades frente a lo normal de esos nodos; 1 = lo normal),
--                full = vuelve a la salida, by = { { i, s = segundos desde la salida, n, c, x, y = centro } } } },
--     ses = { { t, secs, c, n = nodos, g = cobre por hora } },
--     top = { pl, oro, rap, len, mis, sec, lk, gaf = vueltas con puesto; gph, tot = sesiones con puesto },
--     mal = { i, x, y, name, ven = venganzas } el sector maldito y su nombre, mk = nombres ya gastados,
--     gold = { hit, miss, run, best } la parada dorada, bet = { n, hit, run, best } las apuestas } }
-- OroborosDB.rivales = { [nombre] = { n = cruces, dry = paradas en blanco tras cruzártelo, t } }  (a mano y privado)
-- OroborosDB.copa = la copa abierta { t, first, last, laps = { [mapa] = { n, c, secs, t } } }
-- OroborosDB.copas = las últimas copas { t, secs, n, c, maps, key }; OroborosDB.copaTop = { [key] = la mejor }
local _, ns = ...
local Carrera = {}
ns.Carrera = Carrera

local KEEP = 40             -- vueltas y sesiones que se guardan por circuito
local PODIO = 3             -- puestos de cada marca
local SES_MIN = 1200        -- s que debe durar una sesión para puntuar en oro por hora
local PACE_MIN = 300        -- s de visita antes de dar un ritmo (como la barra)
local META = 3              -- la vuelta entera se cierra en la parada de salida o en una de las dos siguientes,
                            -- y sin haberse saltado medio circuito seguido (ver «hole»)
local TRAMO, TRAMO_MIN = 3, 6   -- último tramo: puestos que quedan hasta la salida, y paradas mínimas del circuito
local DRY_MIN = 2           -- paradas vacías seguidas para que una racha seca entre en el antipodio
local SCAN = 300            -- recogidas que se repasan hacia atrás para contar una vuelta
local CARTEL = 12           -- s que se queda el cartel de meta
local HERB, ORE = 9, 7      -- subclases de «objeto comerciable» (clase 7): hierba, y metal y piedra
local SEC_NEAR = 120        -- yardas: un paso guardado es de la parada de hoy cuyo centro cae a menos de esto
local SEC_MIN = 4           -- pasos por una parada para poder juzgarla
local SEC_STOPS = 3         -- paradas juzgables que hacen falta para que haya sector maldito
local LUCK_MIN = 5           -- recogidas de un mismo nodo para saber cuánto suele dar
local LUCK_PICKS = 3         -- plantas con «lo normal» conocido para dar la suerte de una vuelta
local GOLD_MIN = 4          -- paradas del circuito para que haya parada dorada
local BET_STOPS = 2         -- la apuesta entra en la vuelta en curso hasta estas paradas hechas; después, en la siguiente
local RIVAL_STOPS = 3       -- paradas tras cruzarte con un rival en las que un vacío se le apunta a él
local COPA_IDLE = 10800     -- s sin sumar una vuelta: la copa abierta se da por dejada
local COPAS_KEEP = 20       -- copas que se guardan
local GHOST_MIN = 2         -- paradas completas antes de que el fantasma pueda adelantarte

-- Titulares de la meta, por caso. Son de arranque: cámbialas por las tuyas. {n} son las plantas y {oro} el oro.
Carrera.FRASES = {
    record = { "{n} plantas y ni un alma delante", "Marca nueva: que alguien avise a la subasta",
               "La vuelta que se contará en la taberna", "Vuelta de pole: {oro} en el saco",
               "El circuito ya tiene dueño", "Así se riega un récord: {n} plantas" },
    casi   = { "A un suspiro del récord", "Casi, casi: el récord sigue temblando", "Tan cerca que escuece",
               "Por una planta, por una sola", "El récord te ha visto venir", "Segundo cajón, y con rabia" },
    normal = { "Una vuelta honrada", "Ni gloria ni pena: {n} plantas", "Vuelta de oficio",
               "Otra más para la saca: {oro}", "Ritmo de carrera, sin sustos", "Ni frío ni calor: {n} plantas" },
    mala   = { "Hay días de {n} plantas", "El campo estaba pelado", "Mucho paseo para tan poca hierba",
               "Alguien pasó antes y se lo llevó todo", "Vuelta de reconocimiento, digamos", "{oro}: ni para el herrero" },
    peor   = { "Nuevo fondo del pozo: {oro}", "Para esto, mejor pescar", "El antipodio te saluda",
               "Bandera negra: {n} plantas", "Ni las malas hierbas han salido hoy", "Esta vuelta no ha ocurrido" },
}

-- Nombres del sector maldito, por turno: cada vez que la maldición cambia de parada estrena el siguiente.
Carrera.MALDITOS = { "El Secarral", "La Curva del Lamento", "El Erial", "La Cuesta de los Suspiros",
                     "El Pedregal del Olvido", "La Hondonada Pelada", "La Chicane del Hambre", "El Páramo",
                     "La Recta de Nadie", "El Barbecho", "La Horquilla Yerma", "El Rincón del Segador" }

local cur                   -- vuelta en curso: { map, t0, stops = { { i, t } }, has = { [parada] = orden }, dry, gph0, warned }
local frame, cartel, token = nil, nil, 0
local sectorStop, sectorEnd, ghostStop     -- se definen con el fantasma y el sector maldito
local pickGold, rivalStop, legEnd          -- y con la parada dorada y los rivales

local function db(map)
    OroborosDB.carrera = OroborosDB.carrera or {}
    local d = OroborosDB.carrera[map]
    if not d then d = {}; OroborosDB.carrera[map] = d end
    d.laps, d.ses, d.top = d.laps or {}, d.ses or {}, d.top or {}
    return d
end

local function peek(map) return OroborosDB and OroborosDB.carrera and map and OroborosDB.carrera[map] or nil end

-- Hay carrera con la ruta encendida y en modo vuelta
-- y, salvo que se pida que todo cuente (opción «libre»), solo durante un gran premio (GranPremio.lua)
function Carrera.Active()
    if not (OroborosDB and ns.Ruta and ns.Ruta.On() and ns.Ruta.DB().mode ~= "mejor") then return false end
    if ns.GP and ns.GP.Only() and not ns.GP.Racing() then return false end
    return true
end

----------------------------------------------------------------------
-- Cuentas
----------------------------------------------------------------------
local function oro(c)
    c = c or 0
    if c >= 10000 then return ("%d oro"):format(math.floor(c / 10000 + 0.5)) end
    return ns.Money(c)
end

local function clock(secs)
    secs = math.max(0, math.floor((secs or 0) + 0.5))
    return ("%d:%02d"):format(math.floor(secs / 60), secs % 60)
end

-- Ajustes de la carrera (OroborosDB.carreraCfg): avisos = "todo" | "marcas" | "silencio"; cartel, dorada y
-- fantasma, encendidos salvo que se apaguen (false)
local CFG = { avisos = "todo", cartel = true, dorada = true, fantasma = true, libre = false, sonidos = true, musica = true }
function Carrera.Cfg(key, set)
    if not OroborosDB then return CFG[key] end
    OroborosDB.carreraCfg = OroborosDB.carreraCfg or {}
    local c = OroborosDB.carreraCfg
    if set ~= nil then c[key] = set end
    if c[key] == nil then return CFG[key] end
    return c[key]
end

-- Un aviso en el chat. kind: "marca" (la meta, el último tramo: lo que cuenta) o "color" (el fantasma, el sector
-- maldito, la dorada, los racimos). Con avisos en «marcas» solo salen los primeros; en «silencio», ninguno.
-- Lo que contesta a un comando tuyo no pasa por aquí: sale siempre.
local function say(kind, msg)
    local lv = Carrera.Cfg("avisos")
    if lv == "silencio" or (lv == "marcas" and kind ~= "marca") then return end
    ns.Print(msg)
end

local function plantas(n) return ("%d %s"):format(n, n == 1 and "planta" or "plantas") end

-- ¿La recogida es una planta? Un nodo que dio hierba o mineral. Farm.lua apunta como nodo cualquier objeto del
-- mundo (cofres incluidos): si el juego dice de qué clase es todo lo que dio y nada es hierba ni mineral, no cuenta.
function Carrera.IsPlant(p)
    if not p or p.k ~= "n" then return false end
    local fn = (C_Item and C_Item.GetItemInfoInstant) or GetItemInfoInstant
    if not fn then return true end
    local known = false
    for id in pairs(p.it or {}) do
        local ok, _, _, _, _, _, class, sub = pcall(fn, id)
        if not ok or class == nil then return true end          -- el juego no lo dice: cuenta
        if class == 7 and (sub == HERB or sub == ORE) then return true end
        known = true
    end
    return not known
end

local function pickCopper(p)
    local c = p.cu or 0
    for id, q in pairs(p.it or {}) do c = c + q * ((ns.Inventory.UnitValue(id)) or 0) end
    return c
end

-- Plantas y cobre de lo recogido en el mapa desde t0 (incluida) hasta t1 (sin incluir; nil = hasta ahora), y el
-- reparto por parada: cada planta va, por su hora, a la última parada apuntada que no sea posterior a ella. Se suma
-- al leer y no al recoger, porque la corrección de bolsas de Farm.lua llega después de cerrar el botín.
function Carrera.Tally(map, t0, t1, stops)
    local n, c, per = 0, 0, {}
    for k = 1, #(stops or {}) do per[k] = { n = 0, c = 0 } end
    local list = OroborosDB and OroborosDB.farm and OroborosDB.farm.picks or {}
    for j = #list, math.max(1, #list - SCAN + 1), -1 do
        local p = list[j]
        local t = p.t or 0
        if p.m == map and t >= t0 and (not t1 or t < t1) and Carrera.IsPlant(p) then
            local v = pickCopper(p)
            n, c = n + 1, c + v
            local at = per[1] and 1 or nil
            for k = #per, 1, -1 do
                if stops[k].t <= t then at = k break end
            end
            if at then per[at].n, per[at].c = per[at].n + 1, per[at].c + v end
        end
    end
    return n, c, per
end

-- Unidades de hierba o mineral que dio una recogida, y el objeto del que más dio. Lo que el juego no sabe
-- clasificar cuenta; lo demás que salga del nodo (piedras, gemas, lo de un cofre) no.
function Carrera.Units(p)
    local fn = (C_Item and C_Item.GetItemInfoInstant) or GetItemInfoInstant
    local u, top, topQ = 0, nil, 0
    for id, q in pairs(p and p.it or {}) do
        local yes = true
        if fn then
            local ok, _, _, _, _, _, class, sub = pcall(fn, id)
            if ok and class ~= nil then yes = class == 7 and (sub == HERB or sub == ORE) end
        end
        if yes then
            u = u + q
            if q > topQ then top, topQ = id, q end
        end
    end
    return u, top
end

-- La suerte de un tramo de tiempo en un mapa: las plantas son las mismas que cuenta Tally, pero aquí se miran las
-- unidades que dieron. Cada nodo se compara con lo que suele dar ese mismo nodo (su media en lo apuntado desde que
-- el juego cuenta bien las cantidades, farm.qfix; hacen falta LUCK_MIN recogidas suyas).
-- Devuelve { n = plantas, u = unidades, lk = unidades / lo normal (nil si hay pocas plantas con media conocida),
--            best = { q, id }, worst = { q, id } = el nodo que más dio y el que menos }.
function Carrera.Luck(map, t0, t1)
    local farm = OroborosDB and OroborosDB.farm or {}
    local list, cut = farm.picks or {}, farm.qfix and farm.qfix.t or 0
    local base = {}
    for _, p in ipairs(list) do
        if (p.t or 0) >= cut and Carrera.IsPlant(p) then
            local b = base[p.id or 0]
            if not b then b = { n = 0, u = 0 }; base[p.id or 0] = b end
            b.n, b.u = b.n + 1, b.u + (Carrera.Units(p))
        end
    end
    local out = { n = 0, u = 0 }
    local got, exp, cnt = 0, 0, 0
    for j = #list, math.max(1, #list - SCAN + 1), -1 do
        local p = list[j]
        local t = p.t or 0
        if p.m == map and t >= t0 and (not t1 or t < t1) and Carrera.IsPlant(p) then
            local q, id = Carrera.Units(p)
            out.n, out.u = out.n + 1, out.u + q
            local b = base[p.id or 0]
            if b and b.n >= LUCK_MIN and b.u > 0 then got, exp, cnt = got + q, exp + b.u / b.n, cnt + 1 end
            if not out.best or q > out.best.q then out.best = { q = q, id = id } end
            if not out.worst or q < out.worst.q then out.worst = { q = q, id = id } end
        end
    end
    if cnt >= LUCK_PICKS and exp > 0 then out.lk = math.floor(got / exp * 100 + 0.5) / 100 end
    return out
end

-- Todo lo de una visita, en cobre a precio de ahora (plantas, criaturas y monedas)
local function visitCopper(v)
    local c = 0
    for _, s in pairs(v.subs or {}) do
        c = c + (s.copper or 0)
        for id, q in pairs(s.items or {}) do c = c + q * ((ns.Inventory.UnitValue(id)) or 0) end
        for _, m in pairs(s.mobs or {}) do
            for id, q in pairs(m.items or {}) do c = c + q * ((ns.Inventory.UnitValue(id)) or 0) end
        end
    end
    return c
end

-- La visita abierta, lo que dura y su ritmo en cobre por hora (nil hasta los 5 minutos)
local function sessionNow()
    local v = ns.Farm and ns.Farm.Current and ns.Farm.Current()
    if not v or v.inst then return nil end
    ns.Farm.Touch()
    local secs = v.secs or 0
    if secs < PACE_MIN then return v, secs, nil end
    return v, secs, visitCopper(v) * 3600 / secs
end

----------------------------------------------------------------------
-- Marcas
----------------------------------------------------------------------
-- Coloca e en la lista de una marca (f = campo, desc = gana el mayor). Empate: gana la más antigua. Si la misma
-- vuelta o sesión (misma hora de inicio) ya estaba, se sustituye. Devuelve el puesto, o nil si no entra.
local function place(list, e, f, desc)
    for k = #list, 1, -1 do
        if list[k].t == e.t then table.remove(list, k) end
    end
    local at = #list + 1
    for k = 1, #list do
        local better
        if desc then better = e[f] > list[k][f] else better = e[f] < list[k][f] end
        if better then at = k break end
    end
    if at > PODIO then return nil end
    table.insert(list, at, e)
    while #list > PODIO do table.remove(list) end
    return at
end
Carrera._place = place

-- Una vuelta entera, en sus marcas: { pl, oro, rap, len, mis, sec = puesto o nil }
function Carrera.Rank(d, lap)
    local T = d.top
    for _, k in ipairs({ "pl", "oro", "rap", "len", "mis", "sec", "lk", "gaf" }) do T[k] = T[k] or {} end
    return {
        pl = place(T.pl, lap, "n", true), oro = place(T.oro, lap, "c", true),
        rap = place(T.rap, lap, "secs"), len = place(T.len, lap, "secs", true),
        mis = place(T.mis, lap, "c"),
        sec = (lap.dry or 0) >= DRY_MIN and place(T.sec, lap, "dry", true) or nil,
        lk = lap.lk and place(T.lk, lap, "lk", true) or nil,       -- más unidades de lo normal en sus nodos
        gaf = lap.lk and place(T.gaf, lap, "lk") or nil,           -- y la del gafe
    }
end

-- La sesión (la visita v) en el tablón de su circuito: solo si lleva dentro una vuelta entera. Se apunta por su
-- hora de inicio: la visita se cierra en cada cambio de zona y se retoma, así que se actualiza, no se duplica.
function Carrera.Session(v)
    if not OroborosDB or not v or v.inst or not v.map then return nil end
    local d = peek(v.map)
    if not d or not d.laps then return nil end
    local laps = 0
    for _, l in ipairs(d.laps) do
        if l.full and l.t >= (v.t0 or 0) then laps = laps + 1 end
    end
    local secs = v.secs or 0
    if laps == 0 or secs <= 0 then return nil end
    local c = visitCopper(v)
    local e = { t = v.t0, secs = secs, c = c, n = v.nodes or 0, g = math.floor(c * 3600 / secs + 0.5) }
    d.ses, d.top = d.ses or {}, d.top or {}
    for k = #d.ses, 1, -1 do
        if d.ses[k].t == e.t then table.remove(d.ses, k) end
    end
    d.ses[#d.ses + 1] = e
    while #d.ses > KEEP do table.remove(d.ses, 1) end
    d.top.gph, d.top.tot = d.top.gph or {}, d.top.tot or {}
    place(d.top.tot, e, "c", true)
    if secs >= SES_MIN then place(d.top.gph, e, "g", true) end
    return e
end

-- La mejor sesión del circuito, en cobre por hora (o nil): es el «tu mejor aquí» de la barra
function Carrera.BestSession(map)
    local d = peek(map)
    local b = d and d.top and d.top.gph and d.top.gph[1]
    return b and b.g or nil
end

----------------------------------------------------------------------
-- Titular
----------------------------------------------------------------------
-- Qué caso es la vuelta: "record", "casi", "normal", "mala" o "peor". Decide el tono de la meta.
--   lap = { n = plantas, c = cobre, secs, dry = racha seca, st = paradas hechas, N = paradas del circuito }
--   ctx = { rank   = { pl, oro, rap, len, mis, sec = puesto (1 a 3) o nil },
--           antes  = { pl = récord de plantas anterior, oro = récord de cobre anterior, mis = la de menos cobre },
--           media  = { pl, oro } de las vueltas enteras anteriores (nil si no había),
--           vueltas = cuántas vueltas enteras había antes de esta,
--           suerte = { u = unidades, lk = unidades frente a lo normal (1 = lo normal; nil si no se sabe),
--                      best = { q, id }, worst = { q, id } } }
-- Los cortes (Carrera.CASO): hasta `min` vueltas enteras no hay con qué comparar y todo lo que no sea récord es
-- normal; «casi» es quedarse a menos de un 10 % del récord de oro; «peor», la de menos oro de todas; «mala», no
-- llegar al 70 % de tu media de oro.
Carrera.CASO = { min = 3, casi = 0.9, mala = 0.7 }
function Carrera.Caso(lap, ctx)
    local K = Carrera.CASO
    local rank, antes, media = ctx.rank or {}, ctx.antes or {}, ctx.media
    if rank.pl == 1 or rank.oro == 1 then return "record" end
    if (ctx.vueltas or 0) < K.min then return "normal" end
    local c = lap.c or 0
    if antes.oro and antes.oro > 0 and c >= antes.oro * K.casi then return "casi" end
    if rank.mis == 1 or (antes.mis and c < antes.mis) then return "peor" end
    if media and media.oro and media.oro > 0 and c < media.oro * K.mala then return "mala" end
    return "normal"
end

-- La frase de la meta: una del caso, rotando para que no se repita
function Carrera.Titular(lap, ctx, d)
    local ok, caso = pcall(Carrera.Caso, lap, ctx)
    local list = ok and Carrera.FRASES[caso] or nil
    if not list or #list == 0 then caso, list = "normal", Carrera.FRASES.normal end
    d.ti = (d.ti or 0) + 1
    local s = list[(d.ti - 1) % #list + 1]
    s = s:gsub("{n}", tostring(lap.n)):gsub("{oro}", oro(lap.c))
    return s, caso
end

----------------------------------------------------------------------
-- Cartel (último tramo y meta)
----------------------------------------------------------------------
-- El cartel: arriba, pequeño y algo transparente. Mide lo que mide su texto (CARTEL_MIN a CARTEL_MAX de ancho) y
-- se puede arrastrar; recuerda dónde lo dejas (OroborosDB.ruta.pos.cartel).
local CARTEL_MIN, CARTEL_MAX, CARTEL_PAD, CARTEL_LINE, CARTEL_BG = 140, 520, 12, 15, 0.6
local queue, busy = {}, false
local paint
local function buildCartel()
    local S = ns.Style
    local f = CreateFrame("Button", "OroborosCarreraCartel", UIParent, "BackdropTemplate")
    f:SetSize(CARTEL_MIN, 2 * CARTEL_LINE + 10)
    local pos = ns.Ruta and ns.Ruta.DB().pos and ns.Ruta.DB().pos.cartel
    if pos and pos[1] then f:SetPoint(pos[1], UIParent, pos[1], pos[2] or 0, pos[3] or 0)
    else f:SetPoint("TOP", UIParent, "TOP", 0, -36) end
    f:SetFrameStrata("HIGH")
    local bg = S.C.bg
    S.Backdrop(f, { bg[1], bg[2], bg[3], CARTEL_BG }, { S.C.border[1], S.C.border[2], S.C.border[3], CARTEL_BG })
    f.t = {}
    for k, role in ipairs({ "title", "small", "muted", "muted" }) do
        local fs = S.Text(f, role)
        fs:SetPoint("TOP", 0, -5 - (k - 1) * CARTEL_LINE)
        fs:SetJustifyH("CENTER")
        if fs.SetWordWrap then fs:SetWordWrap(false) end
        f.t[k] = fs
    end
    S.Color(f.t[1], "accent")
    f:SetMovable(true); f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart", f.StartMoving)
    f:SetScript("OnDragStop", function(self)
        self:StopMovingOrSizing()
        local p, _, _, x, y = self:GetPoint(1)
        if type(p) == "string" and ns.Ruta then
            local d = ns.Ruta.DB()
            d.pos = d.pos or {}
            d.pos.cartel = { p, x, y }
        end
    end)
    f:SetScript("OnClick", function()           -- un clic lo quita y pasa al siguiente de la cola
        f:Hide()
        busy = false
        token = token + 1
        local nx = table.remove(queue, 1)
        if nx then paint(nx[1], nx[2]) end
    end)
    f:Hide()
    cartel = f
end

-- Lo que ocupa una línea: lo que diga el juego, o a ojo por las letras (sin los códigos de color)
local function textWidth(fs, text, size)
    local w = fs.GetStringWidth and fs:GetStringWidth() or nil
    if type(w) == "number" and w > 0 then return w end
    local plain = tostring(text):gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", "")
    return #plain * size * 0.55
end

-- Los carteles salen de uno en uno: si hay uno en pantalla, el siguiente espera a que se quite. Con replace, el
-- nuevo sustituye al que está (dos avisos de la misma parada comparten cartel).
paint = function(lines, secs)
    local n, w = 0, 0
    for k = 1, 4 do
        local fs, text = cartel.t[k], lines[k] or ""
        fs:SetWidth(0)                          -- sin ancho fijo: que diga lo que mide de verdad
        fs:SetText(text)
        if text ~= "" then
            n = k
            w = math.max(w, textWidth(fs, text, k == 1 and 13 or k == 2 and 11 or 10))
        end
    end
    w = math.max(CARTEL_MIN, math.min(CARTEL_MAX, math.floor(w + 0.5) + 2 * CARTEL_PAD))
    for k = 1, 4 do cartel.t[k]:SetWidth(w - CARTEL_PAD) end
    cartel.w, cartel.h = w, 10 + math.max(1, n) * CARTEL_LINE
    cartel:SetSize(cartel.w, cartel.h)
    cartel:Show()
    busy = true
    token = token + 1
    local mine = token
    if C_Timer and C_Timer.After then
        C_Timer.After(secs, function()
            if token ~= mine or not cartel then return end
            cartel:Hide()
            busy = false
            local nx = table.remove(queue, 1)
            if nx then paint(nx[1], nx[2]) end
        end)
    end
end

local function show(lines, secs, replace)
    Carrera.shown = lines
    if Carrera.Cfg("cartel") == false then return end
    if not cartel then pcall(buildCartel) end
    if not cartel then return end
    if busy and not replace and cartel.IsShown and cartel:IsShown() then
        queue[#queue + 1] = { lines, secs }
        while #queue > 3 do table.remove(queue, 1) end
        Carrera.queued = #queue
        return
    end
    paint(lines, secs)
end

function Carrera.Cartel() return cartel end
Carrera._show, Carrera._say = show, say          -- para las pruebas

----------------------------------------------------------------------
-- La vuelta: lo que avisa Ruta.lua
----------------------------------------------------------------------
-- Se abre una vuelta (l = la vuelta de Ruta.lua)
function Carrera.Open(l)
    cur = nil
    if not Carrera.Active() or not l then return end
    cur = { map = l.map, t0 = l.t0, stops = {}, has = {}, dry = 0 }
    local ok, mal = pcall(Carrera.Cursed, l.map)        -- la maldición no se muda a media vuelta
    cur.mal = ok and mal or nil
    cur.bet, Carrera.pending = Carrera.pending, nil
    local _, _, gph = sessionNow()
    cur.gph0 = gph
end

-- La vuelta se deja (15 minutos sin visitar nada, otro mapa, ruta rehecha): no puntúa
function Carrera.Drop() cur = nil end

function Carrera.State() return cur end

-- Lo que llevas en la vuelta en curso: plantas, cobre y paradas hechas
function Carrera.Now()
    if not cur then return nil end
    local n, c = Carrera.Tally(cur.map, cur.t0, nil)
    return n, c, #cur.stops
end

-- Las plantas que llevaba una vuelta guardada tras sus k primeras paradas
local function cumAt(lap, k)
    local at = 0
    for j = 1, math.min(k, #(lap.by or {})) do at = at + (lap.by[j].n or 0) end
    return at
end

-- Las plantas que llevaba tu mejor vuelta tras k paradas (o nil si no hay récord)
function Carrera.BestAt(map, k)
    local d = peek(map)
    local best = d and d.top and d.top.pl and d.top.pl[1]
    if not best then return nil end
    return cumAt(best, k), best
end

----------------------------------------------------------------------
-- Fantasma: tu peor vuelta te persigue
----------------------------------------------------------------------
-- La vuelta entera con menos plantas de las guardadas (a igualdad, la de menos oro). Hacen falta dos vueltas
-- enteras, y que no sea a la vez tu récord.
function Carrera.Ghost(map)
    local d = peek(map)
    if not d or Carrera.Cfg("fantasma") == false then return nil end
    local g, full = nil, 0
    for _, l in ipairs(d.laps or {}) do
        if l.full then
            full = full + 1
            if not g or l.n < g.n or (l.n == g.n and (l.c or 0) < (g.c or 0)) then g = l end
        end
    end
    if full < 2 then return nil end
    local best = d.top and d.top.pl and d.top.pl[1]
    if best and best.t == g.t then return nil end
    return g
end

-- Al apuntar una parada nueva: ¿te ha adelantado el fantasma? Se compara lo recogido antes de llegar a esta parada
-- con lo que él llevaba tras las mismas paradas completas. Un aviso por vuelta.
ghostStop = function(t)
    if cur.ghosted then return end
    local k = #cur.stops - 1
    if k < GHOST_MIN then return end
    local g = Carrera.Ghost(cur.map)
    if not g then return end
    local n = Carrera.Tally(cur.map, cur.t0, t)
    local his = cumAt(g, k)
    if n >= his then return end
    cur.ghosted = true
    Carrera.lastGhost = ("El fantasma de tu peor vuelta te ha adelantado: tras %d paradas llevas %s y él llevaba %d.")
        :format(k, plantas(n), his)
    say("color", Carrera.lastGhost)
end

----------------------------------------------------------------------
-- Sector maldito: la parada que peor se te da, con nombre, y su venganza
----------------------------------------------------------------------
local function coma(x) return (("%.1f"):format(x):gsub("%.", ",")) end

-- A qué parada de hoy (fila de `out`) va un paso guardado b: la más cercana a su centro, o por número si no lo trae
local function sectorOf(r, out, at, b)
    if not (b.x and b.y) then return at[b.i] end
    local s, near
    for _, o in ipairs(out) do
        local g = r.g[o.i]
        local yd = ns.Ruta.Yards(r, b.x, b.y, g.x, g.y)
        if yd <= SEC_NEAR and (not near or yd < near) then s, near = o, yd end
    end
    return s
end

-- Las paradas del circuito de hoy con lo que han dado en las vueltas guardadas:
-- { { i, pos = puesto, v = pasos, n = plantas, dry = pasos en blanco, avg = plantas por paso } } en orden de circuito.
-- Un paso guardado va a la parada de hoy más cercana a su centro (hasta SEC_NEAR yardas): los números de grupo
-- cambian cuando el panel rehace la ruta. Los pasos de la entrega 1, sin centro, van por número.
function Carrera.Sectors(map)
    local d, r, circ = peek(map), ns.Ruta.Map(map), ns.Ruta.Circuit(map)
    local out, at = {}, {}
    if not d or not r or not circ then return out end
    for k, i in ipairs(circ.ord) do
        out[k] = { i = i, pos = k, v = 0, n = 0, dry = 0, avg = 0 }
        at[i] = out[k]
    end
    for _, l in ipairs(d.laps or {}) do
        for _, b in ipairs(l.by or {}) do
            local s = sectorOf(r, out, at, b)
            if s then
                s.v, s.n = s.v + 1, s.n + (b.n or 0)
                if (b.n or 0) == 0 then s.dry = s.dry + 1 end
            end
        end
    end
    for _, s in ipairs(out) do s.avg = s.v > 0 and s.n / s.v or 0 end
    return out
end

-- El sector maldito del circuito: la parada juzgable (SEC_MIN pasos) con menos plantas por paso, si queda por debajo
-- de la media de las juzgables. Devuelve su fila de Carrera.Sectors con name, mean (la media del circuito) y ven
-- (venganzas), o nil. El nombre se queda con la parada mientras siga maldita.
function Carrera.Cursed(map)
    local d, r = peek(map), ns.Ruta.Map(map)
    if not d or not r then return nil end
    local sum, cnt, worst = 0, 0, nil
    for _, s in ipairs(Carrera.Sectors(map)) do
        if s.v >= SEC_MIN then
            sum, cnt = sum + s.avg, cnt + 1
            if not worst or s.avg < worst.avg or (s.avg == worst.avg and s.dry > worst.dry) then worst = s end
        end
    end
    if not worst or cnt < SEC_STOPS or worst.avg >= sum / cnt then return nil end
    local g, m = r.g[worst.i], d.mal
    if not (m and m.x and ns.Ruta.Yards(r, m.x, m.y, g.x, g.y) <= SEC_NEAR) then
        d.mk = (d.mk or 0) + 1
        m = { name = Carrera.MALDITOS[(d.mk - 1) % #Carrera.MALDITOS + 1], ven = 0 }
        d.mal = m
    end
    m.i, m.x, m.y = worst.i, g.x, g.y
    worst.name, worst.mean, worst.ven = m.name, sum / cnt, m.ven or 0
    return worst
end

-- ¿Es una venganza? n = plantas que acaba de dar el sector maldito en esta vuelta;
-- sec = { avg = lo que suele dar por paso, mean = la media de las paradas del circuito, v = pasos, dry = en blanco }.
-- Corte de arranque (cámbialo a tu gusto, Zartch): rendir como una parada normal del circuito.
function Carrera.Venganza(n, sec)
    return n >= math.max(1, math.ceil(sec.mean)) and n > sec.avg
end

-- Un aviso de cartel dentro de una parada: si ya hay otro de esta misma parada, comparten cartel
local function flash(c, title, msg)
    local had = c.flash and true or false
    if c.flash then c.flash = { c.flash[1], c.flash[2], title .. ": " .. msg }
    else c.flash = { title, msg } end
    show(c.flash, 6, had)
end

-- El sector maldito de esta vuelta se acaba (se apunta la parada siguiente o se cierra la vuelta): lo que dio
sectorEnd = function(c, n)
    local m = c.mal
    if not m or c.malDone then return end
    c.malDone = true
    local ok, yes = pcall(Carrera.Venganza, n, m)
    if ok and yes then
        local d = db(c.map)
        if d.mal then d.mal.ven = (d.mal.ven or 0) + 1 end
        local msg = ("%s donde sueles sacar %s"):format(plantas(n), coma(m.avg))
        Carrera.lastSector = "Venganza en " .. m.name .. ": " .. msg .. "."
        say("color", Carrera.lastSector)
        flash(c, "Venganza en " .. m.name, msg)
    elseif n == 0 then
        Carrera.lastSector = ("%s se cobra otra: en blanco."):format(m.name)
        say("color", Carrera.lastSector)
    else
        Carrera.lastSector = nil
    end
end

-- Al apuntar una parada nueva: cierra el sector maldito si era la anterior y avisa al entrar en él
sectorStop = function(i, t)
    local prev = cur.stops[#cur.stops - 1]
    if prev then legEnd(cur, prev, t) end
    local m = cur.mal
    if not m then return end
    if i == m.i and not cur.malIn then
        cur.malIn = true
        Carrera.lastEnter = ("Entras en %s (parada %d): en blanco %d de %d veces."):format(m.name, m.pos, m.dry, m.v)
        say("color", Carrera.lastEnter)
    end
end

-- Último tramo: quedan TRAMO puestos o menos del circuito hasta la parada de salida. Se cuenta por puestos y no por
-- paradas vistas, porque la ruta se salta las que aún no tocan. Un aviso por vuelta.
local function lastLeg(i)
    if cur.warned then return end
    local c = ns.Ruta.Circuit(cur.map)
    if not c then return end
    local N = #c.ord
    local p0, pc = c.pos[cur.stops[1].i], c.pos[i]
    if N < TRAMO_MIN or not p0 or not pc or #cur.stops < math.max(3, math.floor(N / 2)) then return end
    local dir = ns.Ruta.DB().dir == -1 and -1 or 1
    local rem = ((p0 - pc) * dir) % N
    if rem == 0 or rem > TRAMO then return end
    cur.warned = true
    local d = peek(cur.map)
    local bp, bo = d and d.top and d.top.pl and d.top.pl[1], d and d.top and d.top.oro and d.top.oro[1]
    if not bp then return end                   -- la primera vuelta: todo será récord
    local n, cop = Carrera.Tally(cur.map, cur.t0, nil)
    local msg
    if n > bp.n then msg = ("récord de plantas batido: llevas %d, antes %d"):format(n, bp.n)
    else msg = ("te faltan %s para el récord (%d)"):format(plantas(bp.n - n + 1), bp.n) end
    if bo then
        if cop > bo.c then msg = msg .. "; el de oro ya es tuyo"
        else msg = msg .. ("; para el de oro faltan %s"):format(oro(bo.c - cop + 1)) end
    end
    Carrera.lastLeg = msg
    say("marca", "Último tramo: " .. msg .. ".")
    -- si en esta misma parada se acaba de celebrar una venganza, los dos avisos comparten cartel
    if cur.flash then
        local lines = {}
        for k, v in ipairs(cur.flash) do lines[k] = v end
        lines[#lines + 1] = "Último tramo: " .. msg
        show(lines, 8, true)
    else show({ "Último tramo", msg }, 6) end
end

-- Una parada apuntada en la vuelta (con algo o vacía)
function Carrera.Stop(l, i, t, empty)
    if not cur or not l or cur.map ~= l.map or cur.t0 ~= l.t0 then return end
    if not Carrera.Active() then cur = nil return end
    if not cur.has[i] then
        local r = ns.Ruta.Map(cur.map)
        local g = r and r.g and r.g[i]
        cur.stops[#cur.stops + 1] = { i = i, t = t, x = g and g.x, y = g and g.y }
        cur.has[i] = #cur.stops
        if #cur.stops == 1 then pcall(pickGold) end
        pcall(sectorStop, i, t)
        pcall(ghostStop, t)
        pcall(rivalStop, empty)
        if ns.GP and ns.GP.OnStop then pcall(ns.GP.OnStop, cur.map, i, t, empty) end
    end
    cur.dry = math.max(cur.dry, l.run or 0)
    lastLeg(i)
    cur.flash = nil
end

----------------------------------------------------------------------
-- Entrega 3: parada dorada, racimos como cajas sorpresa y apuesta de salida
----------------------------------------------------------------------
-- El azar, aparte para poder fijarlo en las pruebas
function Carrera.Random(n) return math.random(n) end

-- Al apuntar la primera parada de la vuelta: una parada del circuito, que no sea la de salida, es la dorada
pickGold = function()
    local circ = ns.Ruta.Circuit(cur.map)
    if not circ or #circ.ord < GOLD_MIN or Carrera.Cfg("dorada") == false then return end
    local pool = {}
    for _, i in ipairs(circ.ord) do
        if i ~= cur.stops[1].i then pool[#pool + 1] = i end
    end
    cur.gold = pool[Carrera.Random(#pool)]
    Carrera.lastGold = ("Parada dorada de esta vuelta: la %d."):format(circ.pos[cur.gold])
    say("color", Carrera.lastGold)
end

-- La parada dorada de la vuelta en curso en ese mapa, mientras no se haya resuelto (para pintarla en el mapa)
function Carrera.Dorada(map)
    if cur and cur.map == map and cur.gold and cur.goldN == nil then return cur.gold end
    return nil
end

local function goldEnd(c, n)
    local d = db(c.map)
    local g = d.gold or { hit = 0, miss = 0, run = 0, best = 0 }
    d.gold, c.goldN = g, n
    if n > 0 then
        g.hit, g.run = g.hit + 1, g.run + 1
        g.best = math.max(g.best, g.run)
        local msg = ("premio, %s"):format(plantas(n)) .. (g.run > 1 and (" · racha de %d"):format(g.run) or "")
        Carrera.lastGold = "Parada dorada: " .. msg .. "."
        say("color", Carrera.lastGold)
        flash(c, "Parada dorada", msg)
    else
        g.miss, g.run = g.miss + 1, 0
        Carrera.lastGold = "Drama: la parada dorada, vacía."
        say("color", Carrera.lastGold)
    end
end

-- Un racimo es una caja sorpresa: al dejarlo, se dice si salió lleno o vacío (lo de en medio no hace ruido)
local function boxEnd(c, prev, n)
    local r, circ = ns.Ruta.Map(c.map), ns.Ruta.Circuit(c.map)
    local g = r and r.g and r.g[prev.i]
    if not g or g.t ~= "c" or (g.n or 2) < 2 then return end
    local of = g.n or 2
    Carrera.lastBox = nil
    if n >= of then Carrera.lastBox = ("Racimo de la parada %d: lleno, %d de %d."):format(circ and circ.pos[prev.i] or 0, n, of)
    elseif n == 0 then Carrera.lastBox = ("Racimo de la parada %d: vacío, 0 de %d."):format(circ and circ.pos[prev.i] or 0, of) end
    if Carrera.lastBox then say("color", Carrera.lastBox) end
end

-- Se acaba el tramo de una parada (se apunta la siguiente o se cierra la vuelta): lo que dio, a quien le importe
legEnd = function(c, prev, t1)
    local n = Carrera.Tally(c.map, prev.t, t1)
    if c.mal and prev.i == c.mal.i then sectorEnd(c, n) end
    if c.gold == prev.i and c.goldN == nil then goldEnd(c, n) end
    boxEnd(c, prev, n)
end

-- /oro carrera apuesta N: cuántas plantas sacarás. Entra en la vuelta en curso si acaba de empezar; si no, en la
-- siguiente. Una por vuelta, y hay que volver a decirla.
function Carrera.Bet(n)
    n = tonumber(n)
    if not n or n < 1 or n ~= math.floor(n) then
        ns.Print("Apuesta: /oro carrera apuesta <plantas>, antes de la vuelta o en sus dos primeras paradas.")
        return nil
    end
    if cur and #cur.stops <= BET_STOPS then
        cur.bet = n
        ns.Print(("Apuesta apuntada para esta vuelta: %s."):format(plantas(n)))
    else
        Carrera.pending = n
        ns.Print(("Apuesta apuntada para la próxima vuelta: %s."):format(plantas(n)))
    end
    return n
end

-- El resultado de la apuesta de una vuelta entera. Apostar por debajo de tu media no cuenta: es de cobardes.
local function betEnd(c, d, lap, ctx)
    if not c.bet then return nil end
    lap.bet = c.bet
    local media = ctx.media and ctx.media.pl
    if media and c.bet < math.floor(media) then
        return ("Apuesta cobarde: %d con una media de %s no cuenta."):format(c.bet, coma(media))
    end
    local b = d.bet or { n = 0, hit = 0, run = 0, best = 0 }
    d.bet = b
    b.n = b.n + 1
    local diff = lap.n - c.bet
    if diff == 0 then
        b.hit, b.run = b.hit + 1, b.run + 1
        b.best = math.max(b.best, b.run)
        return ("Apuesta clavada: dijiste %d y han sido %d (racha de %d)."):format(c.bet, lap.n, b.run)
    end
    b.run = 0
    return ("Apuesta fallada: dijiste %d y han sido %d (te %s %d)."):format(c.bet, lap.n,
        diff < 0 and "faltaron" or "sobraron", math.abs(diff))
end

----------------------------------------------------------------------
-- Entrega 4: rivales (apuntados a mano, privados) y copas (varios circuitos seguidos)
----------------------------------------------------------------------
local function rivals()
    OroborosDB.rivales = OroborosDB.rivales or {}
    return OroborosDB.rivales
end

-- Tu némesis: el rival con más cruces (dos como poco); a igualdad, el que más paradas te ha dejado en blanco
function Carrera.Nemesis()
    local best, bn
    for name, rec in pairs(OroborosDB and OroborosDB.rivales or {}) do
        if rec.n >= 2 and (not best or rec.n > best.n or (rec.n == best.n and (rec.dry > best.dry
            or (rec.dry == best.dry and name < bn)))) then
            best, bn = rec, name
        end
    end
    return bn, best
end

-- /oro carrera rival [nombre]: apunta un cruce con ese jugador (sin nombre, el que tengas seleccionado). El juego
-- no deja saber quién se lleva las plantas: esto es lo que tú ves. No sale del juego ni va al archivo.
function Carrera.Rival(name)
    name = (name or ""):match("^%s*(.-)%s*$")
    if name == "" and UnitName then
        local isP = true
        if UnitIsPlayer then
            local ok, v = pcall(UnitIsPlayer, "target")
            isP = ok and v and true or false
        end
        if isP and UnitExists then
            local ok, v = pcall(UnitExists, "target")
            isP = ok and v and true or false
        end
        local ok, nm = pcall(UnitName, "target")
        local okMe, me = pcall(UnitName, "player")
        if isP and ok and type(nm) == "string" and not (issecretvalue and issecretvalue(nm))
            and not (okMe and nm == me) then                    -- tú no eres tu rival
            name = nm
        end
    end
    if name == "" then
        ns.Print("Rival: selecciona al jugador y escribe /oro carrera rival, o /oro carrera rival <nombre>.")
        return nil
    end
    local rec = rivals()[name] or { n = 0, dry = 0 }
    rivals()[name] = rec
    rec.n, rec.t = rec.n + 1, time()
    if ns.RutaCapa then pcall(ns.RutaCapa.Spot, name, nil, true) end         -- y queda apuntado en la capa en que estás
    if cur then cur.riv = { name = name, left = RIVAL_STOPS, seen = 0, dry = 0 } end
    ns.Print(("Rival apuntado: %s (%d %s)%s."):format(name, rec.n, rec.n == 1 and "cruce" or "cruces",
        Carrera.Nemesis() == name and " · es tu némesis" or ""))
    return rec
end

-- Las paradas que siguen a un cruce: si salen vacías, se le apuntan al rival
rivalStop = function(empty)
    local rv = cur.riv
    if not rv or rv.left <= 0 then return end
    rv.left, rv.seen = rv.left - 1, rv.seen + 1
    if empty then
        rv.dry = rv.dry + 1
        local rec = rivals()[rv.name]
        if rec then rec.dry = (rec.dry or 0) + 1 end
    end
end

local function cname(map)
    local d = peek(map)
    return d and d.name or ("mapa " .. tostring(map))
end

-- La copa abierta, o nil. Una copa sin vueltas nuevas en tres horas se da por dejada.
function Carrera.Copa()
    local k = OroborosDB and OroborosDB.copa
    if k and time() - (k.last or k.t or 0) > COPA_IDLE then
        OroborosDB.copa = nil
        return nil
    end
    return k
end

-- Una vuelta entera con la copa abierta: cuenta la mejor en oro de cada circuito
local function copaAdd(map, lap, t1)
    local k = Carrera.Copa()
    if not k then return nil end
    k.laps = k.laps or {}
    local old = k.laps[map]
    k.last = t1
    if old and (old.c or 0) >= lap.c then return nil end
    k.laps[map] = { n = lap.n, c = lap.c, secs = lap.secs, t = lap.t }
    k.first = math.min(k.first or lap.t, lap.t)
    local cnt = 0
    for _ in pairs(k.laps) do cnt = cnt + 1 end
    return ("Copa: %s suma %s y %s (%d %s)."):format(cname(map), plantas(lap.n), oro(lap.c), cnt,
        cnt == 1 and "circuito" or "circuitos")
end

-- /oro carrera copa: abre una copa o, con dos circuitos o más, la cierra y da el resultado conjunto.
-- /oro carrera copa cancelar la deja.
function Carrera.CopaCmd(arg)
    local k = Carrera.Copa()
    if arg == "cancelar" then
        OroborosDB.copa = nil
        ns.Print(k and "Copa cancelada." or "No hay ninguna copa abierta.")
        return nil
    end
    if not k then
        OroborosDB.copa = { t = time(), laps = {} }
        ns.Print("Copa abierta: da una vuelta entera en dos circuitos o más y ciérrala con /oro carrera copa.")
        return nil
    end
    local maps = {}
    for m in pairs(k.laps or {}) do maps[#maps + 1] = m end
    table.sort(maps)
    if #maps < 2 then
        ns.Print(("Copa abierta: llevas %d %s y hacen falta dos. /oro carrera copa cancelar la deja."):format(#maps,
            #maps == 1 and "circuito" or "circuitos"))
        return nil
    end
    local e = { t = k.first, secs = (k.last or k.first) - k.first, n = 0, c = 0, maps = maps, key = table.concat(maps, "-") }
    local names = {}
    for j, m in ipairs(maps) do
        e.n, e.c = e.n + k.laps[m].n, e.c + k.laps[m].c
        names[j] = cname(m)
    end
    OroborosDB.copas = OroborosDB.copas or {}
    table.insert(OroborosDB.copas, e)
    while #OroborosDB.copas > COPAS_KEEP do table.remove(OroborosDB.copas, 1) end
    OroborosDB.copaTop = OroborosDB.copaTop or {}
    local old = OroborosDB.copaTop[e.key]
    local msg = ("Copa de %d circuitos (%s): %s · %s · %s"):format(#maps, table.concat(names, ", "), plantas(e.n),
        oro(e.c), clock(e.secs))
    if not old then msg = msg .. " · la primera de estos circuitos"
    elseif e.c > old.c then msg = msg .. (" · récord de esta copa (antes %s)"):format(oro(old.c))
    else msg = msg .. (" · el récord sigue en %s"):format(oro(old.c)) end
    if not old or e.c > old.c then OroborosDB.copaTop[e.key] = e end
    OroborosDB.copa = nil
    Carrera.lastCopa = msg
    ns.Print(msg .. ".")
    show({ "Copa", msg }, CARTEL)
    return e
end

-- La mejor copa en la que entra un circuito
function Carrera.BestCopa(map)
    local best
    for _, e in pairs(OroborosDB and OroborosDB.copaTop or {}) do
        for _, m in ipairs(e.maps or {}) do
            if m == map and (not best or e.c > best.c) then best = e end
        end
    end
    return best
end

-- Número de la vuelta dentro de la sesión
local function lapNumber(d)
    local v = ns.Farm and ns.Farm.Current and ns.Farm.Current()
    if not v then return 1 end
    local k = 1
    for _, l in ipairs(d.laps) do
        if l.t >= (v.t0 or 0) then k = k + 1 end
    end
    return k
end

local function ordinal(k) return ("%d.º"):format(k) end
local function coma2(x) return (("%.2f"):format(x):gsub("%.", ",")) end

-- La meta: titular, resumen de la vuelta y lo que le ha hecho a la sesión. En el chat y en el cartel.
local function finish(c, d, lap, num, ranks, antes, ctx)
    local head = Carrera.Titular(lap, ctx, d)
    local function tag(rank, old, fmt)
        if rank == 1 then return old and (" (récord, antes %s)"):format(fmt(old)) or " (récord)" end
        return rank and (" (%s)"):format(ordinal(rank)) or ""
    end
    local l2 = ("Vuelta %d de %s · %s%s · %s%s · %s"):format(num, d.name or ("mapa " .. tostring(c.map)),
        plantas(lap.n), tag(ranks.pl, antes.pl, tostring), oro(lap.c), tag(ranks.oro, antes.oro, oro), clock(lap.secs))
    local anti = {}
    if ctx.vueltas > 0 then                     -- con una sola vuelta, el antipodio es ella entera: no se dice
        if ranks.rap == 1 then anti[#anti + 1] = "Correr para nada" end
        if ranks.len == 1 then anti[#anti + 1] = "Paseo dominical" end
        if ranks.mis == 1 then anti[#anti + 1] = "Vuelta de la miseria" end
        if ranks.sec == 1 then anti[#anti + 1] = "Racha seca" end
        if ranks.gaf == 1 and (lap.lk or 1) < 1 then anti[#anti + 1] = "Gafe" end
    end
    local _, _, gph = sessionNow()
    local l3
    if gph then
        l3 = ("La sesión va a %d oro/h"):format(math.floor(gph / 10000 + 0.5))
        if c.gph0 then
            local delta = math.floor((gph - c.gph0) / 10000 + 0.5)
            l3 = l3 .. (delta > 0 and (" (esta vuelta la sube %d)"):format(delta)
                or delta < 0 and (" (esta vuelta le resta %d)"):format(-delta) or " (esta vuelta la deja igual)")
        end
    else
        l3 = "La sesión aún no tiene ritmo (menos de 5 minutos)"
    end
    if #anti > 0 then l3 = l3 .. " · antipodio: " .. table.concat(anti, ", ") end
    local lines = { "«" .. head .. "»", l2, l3 }
    local su, chat = ctx.suerte, nil
    if su and su.n > 0 then
        -- la cuarta línea: cuánto salió de cada nodo. En el cartel, corta; en el chat, con el nombre de la planta.
        local l4 = ("%d unidades en %s"):format(su.u, plantas(su.n))
        if su.lk then
            l4 = ("Suerte ×%s: "):format(coma2(su.lk)) .. l4
            if ranks.lk == 1 and ctx.vueltas > 0 and su.lk > 1 then l4 = l4 .. " (récord de suerte)" end
        end
        chat = l4
        if su.best and su.worst and su.n > 1 then
            l4 = l4 .. (" · mejor nodo %d · peor %d"):format(su.best.q, su.worst.q)
            local function nm(e) return e.id and ns.DB and ns.DB.ItemName and ns.DB.ItemName(e.id) or "unidades" end
            chat = chat .. (" · el mejor nodo, %d de %s · el peor, %d de %s"):format(su.best.q, nm(su.best), su.worst.q, nm(su.worst))
        end
        lines[4] = l4
    end
    Carrera.lastFinish = lines
    for k, s in ipairs(lines) do say("marca", k == 4 and chat or s) end
    Carrera.lastLuck = chat
    show(lines, CARTEL)
    local g = Carrera.Ghost(c.map)
    Carrera.lastNewGhost = nil
    if g and g.t == lap.t then
        Carrera.lastNewGhost = ("Esta vuelta es ahora tu fantasma: la peor que guardas (%s)."):format(plantas(lap.n))
        say("color", Carrera.lastNewGhost)
    end
end

-- El mayor hueco, en puestos del circuito, entre dos paradas visitadas seguidas. Dar tres paradas y volver atrás
-- también cierra en la segunda de la vuelta: lo que la delata es el medio circuito que se ha quedado sin pisar.
local function hole(circ, has)
    local N, ps = #circ.ord, {}
    for i in pairs(has) do
        if circ.pos[i] then ps[#ps + 1] = circ.pos[i] end
    end
    if #ps == 0 then return N end
    table.sort(ps)
    local g = ps[1] + N - ps[#ps]
    for k = 2, #ps do g = math.max(g, ps[k] - ps[k - 1]) end
    return g
end

-- La vuelta se cierra al llegar a la parada i (ya visitada) a la hora t
function Carrera.Close(l, i, t)
    local c = cur
    cur = nil
    if not c or not l or c.map ~= l.map or c.t0 ~= l.t0 or not Carrera.Active() then return nil end
    local circ = ns.Ruta.Circuit(c.map)
    local n, cop, per = Carrera.Tally(c.map, c.t0, t, c.stops)
    local k = c.has[i]
    local lap = { t = c.t0, secs = t - c.t0, N = circ and #circ.ord or #c.stops, st = #c.stops, n = n, c = cop,
                  dry = c.dry, by = {} }
    local okL, su = pcall(Carrera.Luck, c.map, c.t0, t)
    su = okL and su or nil
    if su then lap.u, lap.lk = su.u, su.lk end
    lap.full = (k ~= nil and k <= META and circ ~= nil and hole(circ, c.has) * 2 < #circ.ord) or nil
    local racing = ns.GP and ns.GP.Racing(c.map) and l.gp
    if racing then lap.full, lap.gp = true, ns.GP.Current(c.map).t end      -- en carrera, cruzar la salida es la vuelta
    for j, s in ipairs(c.stops) do
        lap.by[j] = { i = s.i, s = s.t - c.t0, n = per[j].n, c = per[j].c, x = s.x, y = s.y }
        local g = circ and circ.r and circ.r.g and circ.r.g[s.i]
        if g and g.t == "c" and (g.n or 2) >= 2 then lap.by[j].of = g.n or 2 end      -- racimo: de cuántas
    end
    local last = c.stops[#c.stops]
    if last and i ~= last.i then pcall(legEnd, c, last, t) end
    if c.gold then lap.gold = c.goldN or -1 end        -- lo que dio la dorada; -1, no se llegó a pasar por ella
    local d = db(c.map)
    local v = ns.Farm and ns.Farm.Current and ns.Farm.Current()
    if v and v.zone and v.map == c.map then d.name = v.zone end
    local num = lapNumber(d)
    local before, sum = 0, { pl = 0, oro = 0 }
    for _, o in ipairs(d.laps) do
        if o.full then before, sum.pl, sum.oro = before + 1, sum.pl + o.n, sum.oro + o.c end
    end
    d.laps[#d.laps + 1] = lap
    while #d.laps > KEEP do table.remove(d.laps, 1) end
    if not lap.full then
        Carrera.lastFinish = nil
        say("marca", ("Media vuelta (%s, %s): no vuelve a la salida y no puntúa%s."):format(plantas(n), oro(cop),
            c.bet and "; la apuesta tampoco" or ""))
        return lap
    end
    local T = d.top
    local antes = { pl = T.pl and T.pl[1] and T.pl[1].n, oro = T.oro and T.oro[1] and T.oro[1].c,
                    mis = T.mis and T.mis[1] and T.mis[1].c }
    local ranks = Carrera.Rank(d, lap)
    local ctx = { rank = ranks, antes = antes, vueltas = before, suerte = su,
                  media = before > 0 and { pl = sum.pl / before, oro = sum.oro / before } or nil }
    if v then
        ns.Farm.Touch()
        pcall(Carrera.Session, v)               -- la sesión entra en el tablón sin esperar a salir de la zona
    end
    pcall(finish, c, d, lap, num, ranks, antes, ctx)
    -- lo demás de la meta, solo en el chat: la apuesta, el rival de la vuelta y la copa abierta
    local extras = {}
    local okB, bet = pcall(betEnd, c, d, lap, ctx)
    if okB and bet then extras[#extras + 1] = bet end
    if c.riv then
        extras[#extras + 1] = ("Rival: %s%s · tras cruzártelo, %d de %d paradas en blanco."):format(c.riv.name,
            Carrera.Nemesis() == c.riv.name and " (tu némesis)" or "", c.riv.dry, c.riv.seen)
    end
    local okC, cup = pcall(copaAdd, c.map, lap, t)
    if okC and cup then extras[#extras + 1] = cup end
    Carrera.lastExtras = extras
    for _, e in ipairs(extras) do say("marca", e) end
    if racing then pcall(ns.GP.Lap, c.map, lap) end
    if frame and frame:IsShown() then pcall(Carrera.Refresh) end
    return lap, ranks
end

-- La cuarta línea de la barra: la vuelta en curso frente a tu mejor vuelta, a la misma altura (por paradas hechas)
function Carrera.Line()
    if not cur or not Carrera.Active() then return nil end
    local n, c, k = Carrera.Now()
    local d = db(cur.map)
    local s = ("Vuelta %d · %s · %s"):format(lapNumber(d), plantas(n), oro(c))
    local at = Carrera.BestAt(cur.map, k)
    if not at then return s .. " · sin récord todavía" end
    local diff = n - at
    local tras = (" (tras %d %s)"):format(k, k == 1 and "parada" or "paradas")
    if diff > 0 then s = s .. (" · +%d sobre tu récord"):format(diff)
    elseif diff < 0 then s = s .. (" · %d bajo tu récord"):format(-diff)
    else s = s .. " · igual que tu récord" end
    local g = Carrera.Ghost(cur.map)
    if g then
        local gd = n - cumAt(g, k)
        s = s .. (gd > 0 and (" · le sacas %d al fantasma"):format(gd)
            or gd < 0 and (" · el fantasma te saca %d"):format(-gd) or " · el fantasma te alcanza")
    end
    return s .. tras
end

-- La tabla de la barra: cómo va esta vuelta frente a las tuyas de este circuito. Seis columnas (plantas, oro,
-- tiempo, unidades por planta, paradas y sesión) y, de cada una, lo de ahora con su diferencia y tu récord, tu
-- media y tu peor marca. Devuelve { live, lap = número de la vuelta, laps = vueltas enteras,
--   cols = { { label, now, diff, tone, rec, avg, worst } } }, o nil sin vuelta en curso ni vueltas guardadas.
function Carrera.Table(map)
    if not OroborosDB then return nil end
    local live = cur and Carrera.Active() and true or false
    map = live and cur.map or map
    local d = peek(map)
    -- de cada magnitud: suma, cuántas, la mayor y la menor de las vueltas enteras
    local function acc() return { s = 0, n = 0 } end
    local function add(a, v)
        if v == nil then return end
        a.s, a.n = a.s + v, a.n + 1
        if not a.hi or v > a.hi then a.hi = v end
        if not a.lo or v < a.lo then a.lo = v end
    end
    local pl, au, ti, pp, dr, se = acc(), acc(), acc(), acc(), acc(), acc()
    local full, sumU, sumUN, laps = 0, 0, 0, {}
    for _, l in ipairs(d and d.laps or {}) do
        if l.full then
            full = full + 1
            laps[#laps + 1] = l
            add(pl, l.n or 0); add(au, l.c or 0); add(ti, l.secs or 0); add(dr, l.dry or 0)
            if l.u and (l.n or 0) > 0 then
                add(pp, l.u / l.n)
                sumU, sumUN = sumU + l.u, sumUN + l.n
            end
        end
    end
    for _, e in ipairs(d and d.ses or {}) do add(se, e.g) end
    if not live and full == 0 then return nil end
    local usual = sumUN > 0 and sumU / sumUN or nil
    local function gph(x) return ("%d o/h"):format(math.floor(x / 10000 + 0.5)) end
    local function int(x) return tostring(math.floor(x + 0.5)) end
    -- best: qué extremo es el récord ("hi" o "lo"); el peor es el otro y pide dos datos
    local function col(label, a, fmt, best, favg)
        local worst = best == "hi" and "lo" or "hi"
        return { label = label, now = "—", diff = "",
                 rec = a.n > 0 and fmt(a[best]) or "—", avg = a.n > 0 and (favg or fmt)(a.s / a.n) or "—",
                 worst = a.n > 1 and fmt(a[worst]) or "—" }
    end
    local P = col("PLANTAS", pl, int, "hi", coma)
    local O = col("ORO", au, oro, "hi")
    local T = col("TIEMPO", ti, clock, "lo")
    local U = col("POR PLANTA", pp, coma, "hi")
    if usual then U.avg = coma(usual) end
    local function secas(x) x = math.floor(x + 0.5); return x == 1 and "1 seca" or ("%d secas"):format(x) end
    local D = col("PARADAS", dr, secas, "lo", function(x) return coma(x) .. " secas" end)
    local S = col("SESIÓN", se, gph, "hi")
    local out = { live = live, laps = full, cols = { P, O, T, U, D, S } }
    local _, _, rate = sessionNow()
    if rate then
        S.now = gph(rate)
        if se.hi then
            local df = math.floor((rate - se.hi) / 10000 + (rate >= se.hi and 0.5 or -0.5))
            S.diff, S.tone = df == 0 and "=" or ("%+d"):format(df), df >= 0 and "good" or (se.n > 1 and rate < se.lo) and "bad" or "soon"
        end
    end
    if not live then return out end
    local n, c, k = Carrera.Now()
    local secs = time() - cur.t0
    out.lap = lapNumber(db(map))
    -- plantas: frente al récord a la misma altura, y dónde acabas si lo que queda da lo de siempre
    P.now = tostring(n)
    local at, best = Carrera.BestAt(map, k)
    local okG, g = pcall(Carrera.Ghost, map)
    if at then
        local df = n - at
        P.diff = df == 0 and "=" or ("%+d"):format(df)
        P.tone = df >= 0 and "good" or (okG and g and n < cumAt(g, k)) and "bad" or "soon"
        local rest = 0
        for _, l in ipairs(laps) do rest = rest + math.max(0, (l.n or 0) - cumAt(l, k)) end
        out.fin = math.floor(n + rest / #laps + 0.5)
        P.diff = P.diff .. (" · fin ~%d"):format(out.fin)
    end
    -- oro: frente a tu vuelta de más oro, a la misma altura
    O.now = oro(c)
    local bo = d and d.top and d.top.oro and d.top.oro[1]
    if bo then
        local was = 0
        for j = 1, math.min(k, #(bo.by or {})) do was = was + (bo.by[j].c or 0) end
        local df = c - was
        O.diff, O.tone = df == 0 and "=" or ((df > 0 and "+" or "-") .. oro(math.abs(df))), df >= 0 and "good" or "soon"
    end
    -- tiempo: frente a lo que tardó tu mejor vuelta en llegar a esta parada
    T.now = clock(secs)
    local bs = best and best.by and best.by[k] and best.by[k].s
    if bs and k > 0 then
        local dt = secs - bs
        T.diff, T.tone = math.abs(dt) < 1 and "=" or ((dt > 0 and "+" or "-") .. clock(math.abs(dt))), dt <= 0 and "good" or "soon"
    end
    -- unidades por planta, y la suerte: lo que dan los nodos frente a lo que suelen dar
    local okL, su = pcall(Carrera.Luck, map, cur.t0, nil)
    if okL and su and su.n > 0 then
        local mine = su.u / su.n
        U.now = coma(mine)
        if usual then U.tone = mine > usual * 1.05 and "good" or mine < usual * 0.95 and "bad" or nil end
        if su.lk then
            local pc = math.floor((su.lk - 1) * 100 + 0.5)
            U.diff = ("suerte %+d %%"):format(pc)
            U.tone = pc >= 10 and "good" or pc <= -10 and "bad" or nil
        elseif usual then
            local df = mine - usual
            U.diff = (df >= 0 and "+" or "-") .. coma(math.abs(df))
        end
    end
    -- paradas: las hechas y la racha en blanco más larga de la vuelta
    local circ = ns.Ruta.Circuit and ns.Ruta.Circuit(map)
    local total = circ and circ.ord and #circ.ord or nil
    D.now = total and ("%d/%d"):format(k, total) or tostring(k)
    local dry = cur.dry or 0
    D.diff = dry == 1 and "1 seca" or ("%d secas"):format(dry)
    D.tone = dry == 0 and "good" or (dr.hi and dr.n > 1 and dry > dr.hi) and "bad" or nil
    return out
end

----------------------------------------------------------------------
-- Tablón (/oro carrera)
----------------------------------------------------------------------
local function mapName(map)
    local d = peek(map)
    if d and d.name then return d.name end
    if C_Map and C_Map.GetMapInfo then
        local ok, info = pcall(C_Map.GetMapInfo, map)
        if ok and info and info.name then return info.name end
    end
    return "mapa " .. tostring(map)
end

-- Los circuitos con alguna vuelta guardada, por nombre
function Carrera.Maps()
    local out = {}
    for map, d in pairs(OroborosDB and OroborosDB.carrera or {}) do
        if #(d.laps or {}) > 0 then out[#out + 1] = map end
    end
    table.sort(out, function(a, b) return mapName(a) < mapName(b) end)
    return out
end

-- El tablón de un circuito: { name, laps = vueltas enteras, ses, podio = { filas }, anti = { filas } }, o nil.
-- Cada fila: { label, text = los puestos, tip = { una línea por puesto, con su fecha } }.
function Carrera.Board(map)
    local d = peek(map)
    if not d or #(d.laps or {}) == 0 then return nil end
    local T = d.top or {}
    -- lo último con lo que comparar: la última vuelta entera y la última sesión
    local lastLap, lastSes = nil, d.ses and d.ses[#d.ses] or nil
    for k = #d.laps, 1, -1 do if d.laps[k].full then lastLap = d.laps[k] break end end
    -- f = campo que se compara, dfmt = cómo se escribe la diferencia, up = más es mejor (podio); en el antipodio
    -- la diferencia va sin color. fresh: la última vuelta (o sesión) es la que tiene la marca.
    local function row(label, key, fmt, f, dfmt, up)
        local vals, tip = {}, {}
        for k, e in ipairs(T[key] or {}) do
            vals[k] = fmt(e)
            tip[k] = ("%s %s — %s"):format(ordinal(k), vals[k], date("%d/%m %H:%M", e.t or 0))
        end
        local out = { label = label, text = #vals > 0 and table.concat(vals, " · ") or "—", tip = tip }
        local best = T[key] and T[key][1]
        local last = (key == "gph" or key == "tot") and lastSes or lastLap
        if best then out.when = date("%d/%m", best.t or 0) end
        if best and last and f and last[f] ~= nil and best[f] ~= nil then
            out.last = fmt(last)
            local df = last[f] - best[f]
            out.fresh = last.t == best.t or nil
            if out.fresh then out.diff = "la marca"
            else out.diff = dfmt(df) end
            if up ~= nil then out.tone = out.fresh and "accent" or ((up and df >= 0) or (not up and df <= 0)) and "good" or "bad"
            else out.tone = out.fresh and "bad" or "muted" end
        end
        return out
    end
    local function dInt(x) return ("%+d"):format(x) end
    local function dOro(x) return x == 0 and "=" or (x > 0 and "+" or "-") .. oro(math.abs(x)) end
    local function dSecs(x) return x == 0 and "=" or (x > 0 and "+" or "-") .. clock(math.abs(x)) end
    local function dLk(x) return (("%+.2f"):format(x):gsub("%.", ",")) end
    local function dGph(x) return ("%+d oro/h"):format(math.floor(x / 10000 + (x >= 0 and 0.5 or -0.5))) end
    local full = 0
    for _, l in ipairs(d.laps) do if l.full then full = full + 1 end end
    local okG, g = pcall(Carrera.Ghost, map)
    local ghost = { label = "Tu fantasma", text = "—", tip = { "Tu peor vuelta entera: hacen falta dos" } }
    if okG and g then
        ghost.text = plantas(g.n) .. " · " .. oro(g.c)
        ghost.tip = { ("Tu peor vuelta guardada — %s"):format(date("%d/%m %H:%M", g.t or 0)) }
    end
    local okM, m = pcall(Carrera.Cursed, map)
    local mal = { label = "Sector maldito", text = "—",
                  tip = { ("Hacen falta %d pasos por %d paradas"):format(SEC_MIN, SEC_STOPS) } }
    if okM and m then
        mal.text = ("%s · parada %d · %s de media"):format(m.name, m.pos, coma(m.avg))
        mal.tip = { ("En blanco %d de %d pasos"):format(m.dry, m.v),
                    ("La media del circuito: %s por parada"):format(coma(m.mean)),
                    ("Venganzas: %d"):format(m.ven) }
    end
    local function plain(label, text, tip) return { label = label, text = text or "—", tip = tip or {} } end
    local gd, bt = d.gold, d.bet
    local dorada = plain("Parada dorada", gd and ("%d premios de %d · racha %d"):format(gd.hit, gd.hit + gd.miss, gd.run),
        gd and { ("Mejor racha: %d"):format(gd.best) } or { "Una parada al azar por vuelta: si da planta, premio" })
    local apuestas = plain("Apuestas", bt and ("%d %s de %d · racha %d"):format(bt.hit, bt.hit == 1 and "clavada" or "clavadas", bt.n, bt.run),
        bt and { ("Mejor racha: %d"):format(bt.best) } or { "/oro carrera apuesta <plantas>, al empezar la vuelta" })
    local nn, nrec = Carrera.Nemesis()
    local nemesis = plain("Némesis", nn and ("%s · %d cruces"):format(nn, nrec.n),
        nn and { ("Paradas en blanco tras cruzártelo: %d"):format(nrec.dry or 0) }
            or { "/oro carrera rival, con el jugador seleccionado: dos cruces hacen un némesis" })
    local bc = Carrera.BestCopa(map)
    local copa = plain("Copa", bc and ("%s · %s · %d circuitos"):format(oro(bc.c), plantas(bc.n), #bc.maps),
        bc and { ("La mejor copa con este circuito — %s"):format(date("%d/%m %H:%M", bc.t or 0)) }
            or { "/oro carrera copa: varios circuitos seguidos y un resultado conjunto" })
    return {
        name = mapName(map), laps = full, ses = #(d.ses or {}),
        podio = {
            row("Plantas", "pl", function(e) return tostring(e.n) end, "n", dInt, true),
            row("Oro", "oro", function(e) return oro(e.c) end, "c", dOro, true),
            row("Sesión", "gph", function(e) return ("%d oro/h"):format(math.floor(e.g / 10000 + 0.5)) end, "g", dGph, true),
            row("La de más oro", "tot", function(e) return oro(e.c) end, "c", dOro, true),
            ghost,
            row("Más suerte", "lk", function(e) return "×" .. coma2(e.lk) end, "lk", dLk, true),
            dorada, apuestas,
        },
        anti = {
            row("Correr para nada", "rap", function(e) return clock(e.secs) .. " · " .. plantas(e.n) end, "secs", dSecs),
            row("Paseo dominical", "len", function(e) return clock(e.secs) end, "secs", dSecs),
            row("Vuelta de la miseria", "mis", function(e) return oro(e.c) end, "c", dOro),
            row("Racha seca", "sec", function(e) return ("%d paradas"):format(e.dry) end, "dry", dInt),
            mal,
            row("Gafe", "gaf", function(e) return "×" .. coma2(e.lk) end, "lk", dLk),
            nemesis, copa,
        },
    }
end

-- De rojo (no da nada) a verde (el doble de la media del circuito); gris, pocos pasos para juzgarla
local function hue(s, mean)
    if not s or s.v < SEC_MIN then return { 0.55, 0.55, 0.55 } end
    local f = math.min(1, s.avg / (2 * (mean > 0 and mean or 1)))
    return { f < 0.5 and 1 or 2 * (1 - f), f < 0.5 and 2 * f or 1, 0.15 }
end

-- El resumen por parada de un circuito: su dibujo coloreado por lo que suele dar cada parada, y lo que dio cada
-- una en la última vuelta. { rows = { { i, pos, x, y, v, avg, col, mal, meta, n = plantas en la última vuelta (nil
-- si no se pasó), of = de cuántas si es racimo, gold } }, mean, text = la última vuelta en una línea, boxes }
function Carrera.Resumen(map)
    local d, r, circ = peek(map), ns.Ruta.Map(map), ns.Ruta.Circuit(map)
    if not d or not r or not circ or #(d.laps or {}) == 0 then return nil end
    local rows, at = Carrera.Sectors(map), {}
    local sum, cnt = 0, 0
    for _, s in ipairs(rows) do
        at[s.i] = s
        if s.v >= SEC_MIN then sum, cnt = sum + s.avg, cnt + 1 end
    end
    local mean = cnt > 0 and sum / cnt or 0
    local okM, mal = pcall(Carrera.Cursed, map)
    for _, s in ipairs(rows) do
        local g = r.g[s.i]
        s.x, s.y, s.col = g.x, g.y, hue(s, mean)
        s.mal = okM and mal and mal.i == s.i or nil
    end
    local lap = d.laps[#d.laps]
    for j, b in ipairs(lap.by or {}) do
        local s = sectorOf(r, rows, at, b)
        if s then
            s.n, s.of = (s.n2 or 0) + (b.n or 0), b.of
            s.n2 = s.n
            if j == 1 then s.meta = true end
        end
    end
    local parts, boxes = {}, {}
    for _, s in ipairs(rows) do
        local n = s.n2
        s.n, s.n2 = n, nil
        if n then
            parts[#parts + 1] = ("|cff%02x%02x%02x%d|r·%d"):format(s.col[1] * 255, s.col[2] * 255, s.col[3] * 255, s.pos, n)
            if s.of then boxes[#boxes + 1] = ("parada %d, %d de %d"):format(s.pos, n, s.of) end
        end
    end
    local text = "Última vuelta, parada·plantas: " .. (#parts > 0 and table.concat(parts, "  ") or "—")
    if lap.u then text = text .. ("  (%d unidades)"):format(lap.u) end
    if #boxes > 0 then text = text .. "\nRacimos: " .. table.concat(boxes, " · ") end
    if lap.gold then
        text = text .. "\nParada dorada: " .. (lap.gold > 0 and plantas(lap.gold) or lap.gold == 0 and "vacía" or "sin pasar por ella")
    end
    if lap.bet then text = text .. ("\nApuesta: %d · salieron %d"):format(lap.bet, lap.n) end
    return { rows = rows, mean = mean, text = text, boxes = boxes, full = lap.full and true or false }
end

local W, PAD, ROW_H, TOP, ROWS, SCH = 660, 12, 20, 84, 8, 220
-- columnas de la tabla: dónde empieza cada una y lo que mide
local COLS = { { "MARCA", 2, 132 }, { "PODIO", 136, 212 }, { "CUÁNDO", 350, 52 }, { "ÚLTIMA", 404, 128 }, { "DIFERENCIA", 534, 110 } }

local function makeRow(f, col, k)
    local S = ns.Style
    local r = CreateFrame("Frame", nil, f.tabla)
    r:SetSize(W - 2 * PAD, ROW_H)
    r:SetPoint("TOPLEFT", 0, -(col - 1) * (ROWS + 1) * ROW_H - k * ROW_H)
    r:EnableMouse(true)
    r.bg = r:CreateTexture(nil, "BACKGROUND")           -- la marca que acabas de hacer va resaltada
    r.bg:SetAllPoints(r)
    r.bg:SetColorTexture(0.90, 0.72, 0.30, 0.16)
    r.bg:Hide()
    r.label = S.Text(r, "label")
    r.value = S.Text(r, "small")
    r.when = S.Text(r, "muted")
    r.last = S.Text(r, "small")
    r.diff = S.Text(r, "small")
    for j, fs in ipairs({ r.label, r.value, r.when, r.last, r.diff }) do
        fs:SetPoint("LEFT", COLS[j][2], 0); fs:SetWidth(COLS[j][3])
        if fs.SetWordWrap then fs:SetWordWrap(false) end
    end
    r:SetScript("OnEnter", function(self)
        if not GameTooltip or not self.tip or #self.tip == 0 then return end
        GameTooltip:SetOwner(self, "ANCHOR_CURSOR")
        GameTooltip:AddLine(self.name or "")
        for _, line in ipairs(self.tip) do GameTooltip:AddLine(line, 1, 1, 1) end
        GameTooltip:Show()
    end)
    r:SetScript("OnLeave", function() if GameTooltip then GameTooltip:Hide() end end)
    return r
end

local function build()
    if frame then return frame end
    local S = ns.Style
    local f = CreateFrame("Frame", "OroborosCarreraFrame", UIParent, "BackdropTemplate")
    f:SetSize(W, TOP + (2 * ROWS + 2) * ROW_H + 40)
    f:SetPoint("CENTER")
    f:SetFrameStrata("HIGH")
    f:SetMovable(true)
    f:EnableMouse(true)
    f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart", f.StartMoving)
    f:SetScript("OnDragStop", f.StopMovingOrSizing)
    f:SetClampedToScreen(true)
    f:Hide()
    table.insert(UISpecialFrames, "OroborosCarreraFrame")
    S.Panel(f, "Circuitos")
    -- dos pestañas: la tabla de récords y la última vuelta, parada a parada
    f.tabs = {}
    for k, name in ipairs({ "Récords", "Última vuelta", "Grandes premios" }) do
        local b = S.Button(f, name, 110, 22, "neutral")
        b:SetPoint("TOPLEFT", PAD + (k - 1) * 114, -34)
        b:SetScript("OnClick", function() Carrera.Tab(k) end)
        b.line = b:CreateTexture(nil, "OVERLAY")            -- la pestaña en la que estás, subrayada
        b.line:SetPoint("BOTTOMLEFT", 1, 1); b.line:SetPoint("BOTTOMRIGHT", -1, 1); b.line:SetHeight(2)
        b.line:SetColorTexture(0.90, 0.72, 0.30, 1)
        f.tabs[k] = b
    end
    f.tabla = CreateFrame("Frame", nil, f)
    f.tabla:SetPoint("TOPLEFT", PAD, -TOP + ROW_H + 2)
    f.tabla:SetSize(W - 2 * PAD, (2 * ROWS + 2) * ROW_H)
    f.heads = {}
    for sec, title in ipairs({ "PODIO", "ANTIPODIO" }) do
        local y = -(sec - 1) * (ROWS + 1) * ROW_H
        f.heads[sec] = {}
        for j, c in ipairs(COLS) do
            local h = S.Text(f.tabla, "label")
            h:SetPoint("TOPLEFT", c[2], y - 4)
            h:SetText(j == 1 and title or j == 2 and (sec == 1 and "LOS TRES MEJORES" or "LOS TRES PEORES") or c[1])
            S.Color(h, j == 1 and (sec == 1 and "accent" or "bad") or "muted")
            f.heads[sec][j] = h
        end
    end
    f.h1, f.h2 = f.heads[1][1], f.heads[2][1]
    f.rows = { {}, {} }
    for col = 1, 2 do
        for k = 1, ROWS do f.rows[col][k] = makeRow(f, col, k) end
    end
    -- la otra pestaña: el dibujo del circuito, coloreado por tramos, y la última vuelta por parada
    f.vuelta = CreateFrame("Frame", nil, f)
    f.vuelta:SetPoint("TOPLEFT", PAD, -TOP + ROW_H + 2)
    f.vuelta:SetSize(W - 2 * PAD, (2 * ROWS + 2) * ROW_H)
    f.sch = CreateFrame("Frame", nil, f.vuelta)
    f.sch:SetSize(SCH + 40, SCH)
    f.sch:SetPoint("TOPLEFT", 0, -6)
    f.sch.dots, f.sch.lines = {}, {}
    f.sum = S.Text(f.vuelta, "small")
    f.sum:SetPoint("TOPLEFT", SCH + 52, -8)
    f.sum:SetWidth(W - SCH - 2 * PAD - 56)
    f.sum:SetJustifyH("LEFT")
    if f.sum.SetJustifyV then f.sum:SetJustifyV("TOP") end
    -- la tercera: los grandes premios (GranPremio.lua): circuito, récords por vueltas, sectores y lo corrido por días
    f.gps = CreateFrame("Frame", nil, f)
    f.gps:SetPoint("TOPLEFT", PAD, -TOP + ROW_H + 2)
    f.gps:SetSize(W - 2 * PAD, (2 * ROWS + 2) * ROW_H)
    f.gpText = S.Text(f.gps, "small")
    f.gpText:SetPoint("TOPLEFT", 2, -6)
    f.gpText:SetWidth(W - 2 * PAD - 4)
    f.gpText:SetJustifyH("LEFT")
    if f.gpText.SetJustifyV then f.gpText:SetJustifyV("TOP") end
    if f.gpText.SetSpacing then f.gpText:SetSpacing(3) end
    f.info = S.Text(f, "muted"); f.info:SetPoint("BOTTOMLEFT", PAD, 10)
    f.prev = S.Button(f, "<", 24, 20, "neutral"); f.prev:SetPoint("BOTTOMRIGHT", -PAD - 28, 6)
    f.next = S.Button(f, ">", 24, 20, "neutral"); f.next:SetPoint("BOTTOMRIGHT", -PAD, 6)
    f.prev:SetScript("OnClick", function() Carrera.Step(-1) end)
    f.next:SetScript("OnClick", function() Carrera.Step(1) end)
    frame = f
    return f
end

function Carrera.Frame() return frame end

-- Cambia de pestaña: 1, los récords; 2, la última vuelta
function Carrera.Tab(k)
    Carrera.tab = (k == 2 or k == 3) and k or 1
    local f = frame
    if not f then return end
    for j, pane in ipairs({ f.tabla, f.vuelta, f.gps }) do
        if j == Carrera.tab then pane:Show() else pane:Hide() end
    end
    for j, b in ipairs(f.tabs) do
        if j == Carrera.tab then b.line:Show() else b.line:Hide() end
    end
end

function Carrera.Refresh()
    local f = frame
    if not f then return end
    local S = ns.Style
    Carrera.Tab(Carrera.tab or 1)
    local b = Carrera.map and Carrera.Board(Carrera.map)
    Carrera.board = b
    local gmap = Carrera.map or (ns.Farm and ns.Farm.Position and (ns.Farm.Position()))
    local okG, gtxt = pcall(function() return ns.GP and gmap and ns.GP.Text(gmap) or "" end)
    Carrera.gpText = okG and gtxt or ""
    f.gpText:SetText(Carrera.gpText)
    if not b then
        f.header.title:SetText("Circuitos")
        for col = 1, 2 do for k = 1, ROWS do f.rows[col][k]:Hide() end end
        f.sum:SetText("")
        pcall(Carrera.Sketch, nil)
        f.info:SetText("Aún no hay vueltas: enciende la ruta (/oro ruta) y da una vuelta entera a tu circuito.")
        return
    end
    f.header.title:SetText(b.name .. "  " .. S.Hex("muted", ("%d %s · %d %s"):format(
        b.laps, b.laps == 1 and "vuelta" or "vueltas", b.ses, b.ses == 1 and "sesión" or "sesiones")))
    for col, rows in ipairs({ b.podio, b.anti }) do
        for k = 1, ROWS do
            local r, d = f.rows[col][k], rows[k]
            r.label:SetText(d.label); r.value:SetText(d.text)
            r.when:SetText(d.when or ""); r.last:SetText(d.last or ""); r.diff:SetText(d.diff or "")
            S.Color(r.diff, d.tone or "muted")
            if d.fresh then r.bg:Show() else r.bg:Hide() end
            r.name, r.tip = d.label, d.tip
            r:Show()
        end
    end
    local okR, res = pcall(Carrera.Resumen, Carrera.map)
    res = okR and res or nil
    Carrera.resumen = res
    f.sum:SetText(res and (res.text .. "\n\n|cff9d9d9dPunto: lo que suele dar la parada (rojo, nada; verde, mucho; gris, pocos pasos). "
        .. "Aro blanco: la salida. Aro rojo: el sector maldito.|r") or "")
    Carrera.sketched = select(2, pcall(Carrera.Sketch, res))
    local maps = Carrera.Maps()
    f.info:SetText(#maps > 1 and ("%d circuitos · < y > para cambiar · las fechas de cada puesto, al pasar el ratón"):format(#maps)
        or "Las fechas de cada puesto, al pasar el ratón")
end

-- El dibujo del circuito en el tablón: cada parada, un punto del color de lo que suele dar; aro blanco en la salida
-- de la última vuelta y rojo en el sector maldito
local DOT_TEX = "Interface\\CHARACTERFRAME\\TempPortraitAlphaMaskSmall"
function Carrera.Sketch(res)
    local sch = frame and frame.sch
    if not sch then return 0 end
    for _, t in ipairs(sch.dots) do t:Hide() end
    for _, l in ipairs(sch.lines) do l:Hide() end
    local rows = res and res.rows or {}
    if #rows < 2 then return 0 end
    local r = ns.Ruta.Map(Carrera.map)
    local w, h = r and r.w or 1, r and r.h or 1
    local x0, x1, y0, y1
    for _, s in ipairs(rows) do
        local x, y = s.x * w, s.y * h
        x0, x1, y0, y1 = math.min(x0 or x, x), math.max(x1 or x, x), math.min(y0 or y, y), math.max(y1 or y, y)
    end
    local W2, H2, M = SCH + 40, SCH, 12
    local k = math.min((W2 - 2 * M) / math.max(x1 - x0, 1), (H2 - 2 * M) / math.max(y1 - y0, 1))
    local function pt(s) return M + (s.x * w - x0) * k, -(M + (s.y * h - y0) * k) end
    local nd, nl = 0, 0
    local function dot(s, size, c)
        nd = nd + 1
        local t = sch.dots[nd] or sch:CreateTexture(nil, "ARTWORK")
        sch.dots[nd] = t
        t:SetTexture(DOT_TEX)
        t:SetVertexColor(c[1], c[2], c[3], 1)
        t:SetSize(size, size)
        t:ClearAllPoints()
        local x, y = pt(s)
        t:SetPoint("CENTER", sch, "TOPLEFT", x, y)
        t:Show()
    end
    if sch.CreateLine then
        for j, s in ipairs(rows) do
            local nx = rows[j % #rows + 1]
            nl = nl + 1
            local l = sch.lines[nl] or sch:CreateLine(nil, "BACKGROUND")
            sch.lines[nl] = l
            l:SetColorTexture(0.35, 0.8, 1, 0.6)
            l:SetThickness(1.5)
            local ax, ay = pt(s)
            local bx, by = pt(nx)
            l:SetStartPoint("TOPLEFT", sch, ax, ay)
            l:SetEndPoint("TOPLEFT", sch, bx, by)
            l:Show()
        end
    end
    for _, s in ipairs(rows) do
        if s.meta then dot(s, 18, { 1, 1, 1 }) end
        if s.mal then dot(s, 16, { 1, 0.2, 0.15 }) end
        dot(s, 10, s.col)
    end
    return nd
end

-- Al circuito anterior o siguiente con vueltas
function Carrera.Step(dir)
    local maps = Carrera.Maps()
    if #maps == 0 then return end
    local at = 0
    for k, m in ipairs(maps) do if m == Carrera.map then at = k end end
    Carrera.map = maps[(at - 1 + dir) % #maps + 1]
    Carrera.Refresh()
end

function Carrera.Toggle()
    local f = build()
    if f:IsShown() then f:Hide() return end
    local here = ns.Farm and ns.Farm.Position and ns.Farm.Position()
    if here and Carrera.Board(here) then Carrera.map = here
    elseif not (Carrera.map and Carrera.Board(Carrera.map)) then Carrera.map = Carrera.Maps()[1] end
    f:Show()
    Carrera.Refresh()
end

-- /oro carrera · apuesta <n> · rival [nombre] · rival olvidar <nombre> · rivales · copa · copa cancelar
function Carrera.Command(rest)
    rest = (rest or ""):match("^%s*(.-)%s*$")
    local cmd, arg = rest:match("^(%S+)%s*(.*)$")
    cmd = cmd and cmd:lower() or ""
    if cmd == "" then Carrera.Toggle()
    elseif cmd == "apuesta" then Carrera.Bet(arg)
    elseif cmd == "rival" then
        local who = arg:match("^olvidar%s+(.+)$")
        if who then
            local had = OroborosDB.rivales and OroborosDB.rivales[who]
            if had then OroborosDB.rivales[who] = nil end
            ns.Print(had and ("Rival olvidado: %s."):format(who) or ("No tengo apuntado a %s."):format(who))
        else Carrera.Rival(arg) end
    elseif cmd == "rivales" then
        local list = {}
        for name, rec in pairs(OroborosDB.rivales or {}) do list[#list + 1] = { name = name, rec = rec } end
        table.sort(list, function(a, b) return a.rec.n > b.rec.n or (a.rec.n == b.rec.n and a.name < b.name) end)
        if #list == 0 then ns.Print("Rivales: ninguno apuntado. /oro carrera rival, con el jugador seleccionado.") end
        local nem = Carrera.Nemesis()
        for _, e in ipairs(list) do
            ns.Print(("  %s: %d %s, %d paradas en blanco tras cruzártelo%s"):format(e.name, e.rec.n,
                e.rec.n == 1 and "cruce" or "cruces", e.rec.dry or 0, e.name == nem and " · némesis" or ""))
        end
    elseif cmd == "copa" then Carrera.CopaCmd(arg:lower())
    elseif cmd == "avisos" then
        local a = arg:lower()
        if a ~= "todo" and a ~= "marcas" and a ~= "silencio" then
            local now = Carrera.Cfg("avisos")
            a = now == "todo" and "marcas" or now == "marcas" and "silencio" or "todo"       -- sin decir cuál, al siguiente
        end
        Carrera.Cfg("avisos", a)
        ns.Print(a == "todo" and "Carrera: avisos de todo (la meta, el fantasma, el sector maldito, la dorada, los racimos)."
            or a == "marcas" and "Carrera: solo los avisos de la meta y del último tramo."
            or "Carrera: sin avisos en el chat. El tablón y la barra siguen contando.")
    else
        ns.Print("uso: /oro carrera (tablón) · apuesta <plantas> · rival [nombre] · rival olvidar <nombre> · rivales · copa · copa cancelar · avisos [todo|marcas|silencio]")
    end
end
