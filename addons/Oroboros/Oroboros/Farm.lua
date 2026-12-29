-- Oroboros: medición del farmeo (docs/farmeo.md, sección 5). Lo medido es la base de las propuestas.
-- Visitas: al entrar en una zona se apunta la hora (t0) y al salir, otra (t1). El tiempo se reparte por subzona y
-- todo lo que cae (criaturas, plantas, minerales) se guarda en cantidades: se valora después, a precio de hoy.
-- OroborosDB.farm.visits = { { c, mk, zone, map, t0, t1, secs, kills, nodes, subs = { [subzona] =
--     { secs, kills, nodes, copper, mobs = { [npc] = { kills, copper, items } }, items = { lo recogido } } } } }
-- farm.mobs y farm.gather son del método anterior al 16/12 (sin entrada ni salida): ya no se tocan.
-- farm.picks (21/12): dónde y cuándo fue cada nodo y cada criatura, para la ruta de reaparición (ver más abajo).
-- Mazmorras (19/12): dentro no se puede saber de qué criatura sale cada cosa (valores secretos), así que una pasada
-- es una visita con inst = true: el tiempo va de la entrada a la salida y el botín es lo que hay de más en bolsas y
-- dinero al salir. Cada pasada es una visita: reiniciar la mazmorra (o tardar más de 30 min en volver) empieza otra;
-- salir y volver a entrar sin reiniciarla (morir, vaciar bolsas) sigue la misma, y ese rato de fuera también cuenta.
-- Una muerte = un cadáver de criatura que despojas. No se usa el registro de combate
-- (COMBAT_LOG_EVENT_UNFILTERED): en la API de Midnight registrarlo es una acción reservada a Blizzard
-- y el juego bloquea el addon. Lo que no suelta nada no cuenta como muerte.
local _, ns = ...
local Farm = {}
ns.Farm = Farm

local RESUME = 300          -- volver a la misma zona antes de 5 min (o /reload) sigue la misma visita
local VISITS_MAX = 150      -- visitas que guarda el juego; todas quedan en work/archivo.sqlite
local SEEN_MAX = 600        -- botines ya contados que se recuerdan (para no contar dos veces al reabrir)
local LOOT_MONEY = 2        -- tipo de hueco de botín: dinero

local cur, at, lastT        -- visita abierta, subzona donde estás y hasta cuándo está contado el tiempo
local away = false          -- ausente (AFK): ese rato no cuenta
local seen, seenList = {}, {}

local function split(s)
    local out = {}
    for part in string.gmatch(s, "[^-]+") do out[#out + 1] = part end
    return out
end

-- En mazmorras y bandas la API de Midnight devuelve «valores secretos» (GUID, nombres…) y operar con ellos da
-- error («attempt to perform string conversion on a secret string value»). Dentro de una instancia no se lee el
-- botín ni el objetivo (solo el reloj, las bolsas y el dinero), y fuera se comprueba cada valor antes de tocarlo.
local function secret(v) return issecretvalue and issecretvalue(v) or false end

function Farm.InInstance()
    if not IsInInstance then return false end
    local inside = IsInInstance()
    return inside and true or false
end

-- Creature-0-3110-0-12345-1234-0000ABCDEF → 1234
function Farm.NpcFromGUID(guid)
    if secret(guid) or type(guid) ~= "string" then return nil end
    local f = split(guid)
    if (f[1] == "Creature" or f[1] == "Vehicle") and f[6] then return tonumber(f[6]) end
    return nil
end

local function where()
    local zone = (GetZoneText and GetZoneText()) or ""
    local sub = (GetSubZoneText and GetSubZoneText()) or ""
    if sub == "" then sub = zone end
    local map = C_Map and C_Map.GetBestMapForUnit and C_Map.GetBestMapForUnit("player") or nil
    return zone, sub, map
end

local function data()
    local f = OroborosDB.farm
    if not f then f = { mobs = {}, gather = {}, npcs = {} }; OroborosDB.farm = f end
    f.visits = f.visits or {}
    f.npcs = f.npcs or {}
    return f
end

----------------------------------------------------------------------
-- Visitas: entrada, salida y tiempo por subzona
----------------------------------------------------------------------
local function subOf(v, name)
    local s = v.subs[name]
    if not s then
        s = { secs = 0, kills = 0, nodes = 0, copper = 0, mobs = {}, items = {} }
        v.subs[name] = s
    end
    return s
end

-- Suma a la visita y a su subzona el tiempo desde la última vez
function Farm.Touch()
    if not cur then return end
    local now = time()
    local d = now - (lastT or now)
    if d > 0 and not away then
        cur.secs = cur.secs + d
        local s = subOf(cur, at)
        s.secs = s.secs + d
    end
    cur.t1, lastT = now, now
end

-- La visita abierta, o nil
function Farm.Current() return cur end

-- Salida. Una visita sin botín (ciudad, de paso) no se guarda. La de una mazmorra se queda pendiente (con su
-- foto de entrada) hasta que estés fuera: ahí se cuenta lo que has sacado.
function Farm.Close()
    if not cur then return end
    Farm.Touch()
    if ns.Carrera and ns.Carrera.Session then pcall(ns.Carrera.Session, cur) end   -- la sesión, al tablón de su circuito
    local list = data().visits
    if not cur.inst and cur.kills + cur.nodes == 0 and list[#list] == cur then table.remove(list) end
    cur, at, lastT = nil, nil, nil
end

----------------------------------------------------------------------
-- Mazmorras: foto de bolsas y dinero al entrar y al salir
----------------------------------------------------------------------
local INST_MIN = 60         -- una pasada de menos de un minuto y sin botín (asomarse) no se guarda
local INST_SAME = 1800      -- sin reiniciarla, volver antes de 30 min es la misma pasada
local lastOut               -- última foto tomada fuera de una instancia: es la de entrada

-- { money, items = { [id] = cantidad } }, o nil si el juego no deja leerlo ahora
local function snap()
    if not C_Container or not GetMoney then return nil end
    local money = GetMoney()
    if secret(money) or type(money) ~= "number" then return nil end
    local items = {}
    for bag = 0, (NUM_BAG_SLOTS or 4) do
        for slot = 1, (C_Container.GetContainerNumSlots(bag) or 0) do
            local info = C_Container.GetContainerItemInfo(bag, slot)
            local id, n = info and info.itemID, info and info.stackCount or 1
            if id then
                if secret(id) or secret(n) then return nil end
                items[id] = (items[id] or 0) + n
            end
        end
    end
    return { money = money, items = items }
end

local function instName()
    local name = GetInstanceInfo and GetInstanceInfo() or nil
    if secret(name) or type(name) ~= "string" or name == "" then name = GetZoneText and GetZoneText() or nil end
    if secret(name) or type(name) ~= "string" or name == "" then return "Mazmorra sin nombre" end
    return name .. " (mazmorra)"
end

-- Ya fuera: lo que hay de más respecto a la entrada es lo que dejó la pasada. Lo gastado (pociones) no resta.
local function settle()
    local list = data().visits
    local v = list[#list]
    if not v or not v.inst or not v.base or v.c ~= ns.CharKey() then return end
    local base, now = v.base, snap()
    v.base = nil
    local got, coin = 0, 0
    if now then
        local s = subOf(v, v.zone)
        for id, n in pairs(now.items) do
            local d = n - (base.items[id] or 0)
            if d > 0 then
                s.items[id] = (s.items[id] or 0) + d
                got = got + d
                ns.DB.SetItemInfo(id)
            end
        end
        coin = math.max(0, now.money - base.money)
        s.copper = s.copper + coin
        v.loot = (v.loot or 0) + got + coin
    end
    if (v.loot or 0) == 0 and v.secs < INST_MIN then table.remove(list) return end
    if now then
        local s, n = subOf(v, v.zone), 0
        for _, q in pairs(s.items) do n = n + q end
        ns.Print(("%s: pasada de %d min. Deja %s en monedas y %d objetos."):format(
            v.zone, math.floor(v.secs / 60 + 0.5), ns.Coin(s.copper), n))
    else
        ns.Print(v.zone .. ": no he podido leer las bolsas al salir; de esta pasada solo queda el tiempo.")
    end
end

local function openInst(zone)
    local list, now, me = data().visits, time(), ns.CharKey()
    local last = list[#list]
    local same = last and last.inst and last.c == me
    if same and last.base then
        cur = last                  -- /reload dentro: la misma pasada
    elseif same and last.zone == zone and (data().instReset or 0) < (last.t1 or 0)
            and now - (last.t1 or 0) <= INST_SAME then
        cur = last                  -- saliste y has vuelto sin reiniciarla: la misma pasada, y el rato de fuera cuenta
        local gap = now - (last.t1 or now)
        cur.secs = cur.secs + gap
        local s = subOf(cur, cur.zone)
        s.secs = s.secs + gap
    else
        cur = { c = me, mk = ns.MarketKey(), zone = zone, inst = true, t0 = now, t1 = now,
                secs = 0, kills = 0, nodes = 0, subs = {} }
        list[#list + 1] = cur
        while #list > VISITS_MAX do table.remove(list, 1) end
    end
    cur.base = cur.base or lastOut or snap()
    at, lastT = cur.zone, now
end

-- Reiniciar las mazmorras (menú del retrato o /script ResetInstances()) cierra la pasada: la siguiente entrada es otra
if hooksecurefunc and ResetInstances then
    hooksecurefunc("ResetInstances", function()
        if OroborosDB then data().instReset = time() end
    end)
end

-- Fuera de instancias, la foto se mantiene al día: vender o comprar antes de entrar no cuenta como botín
local function keepOut()
    if not OroborosDB or Farm.InInstance() then return end
    lastOut = snap() or lastOut
end
ns.On("BAG_UPDATE_DELAYED", keepOut)
ns.On("PLAYER_MONEY", keepOut)

local function open(zone, map)
    local list, now, me = data().visits, time(), ns.CharKey()
    local last = list[#list]
    if last and last.zone == zone and last.c == me and now - (last.t1 or 0) <= RESUME then
        cur = last
    else
        cur = { c = me, mk = ns.MarketKey(), zone = zone, map = map, t0 = now, t1 = now,
                secs = 0, kills = 0, nodes = 0, subs = {} }
        list[#list + 1] = cur
        while #list > VISITS_MAX do table.remove(list, 1) end
    end
    lastT = now
end

-- Dónde estás ahora: abre, sigue o cierra la visita
function Farm.Here()
    if not OroborosDB then return end
    if Farm.InInstance() then
        if cur and cur.inst then Farm.Touch() return end
        Farm.Close()
        openInst(instName())
        return
    end
    if cur and cur.inst then Farm.Close() end
    settle()
    lastOut = snap() or lastOut
    local zone, sub, map = where()
    if secret(zone) or secret(sub) or zone == "" then return end     -- cargando
    if cur and cur.zone == zone then
        Farm.Touch()                -- lo pasado hasta ahora es de la subzona anterior
    else
        Farm.Close()
        open(zone, map)
    end
    at = sub
end

for _, ev in ipairs({ "PLAYER_ENTERING_WORLD", "ZONE_CHANGED", "ZONE_CHANGED_NEW_AREA", "ZONE_CHANGED_INDOORS" }) do
    ns.On(ev, Farm.Here)
end
ns.On("PLAYER_LEAVING_WORLD", Farm.Close)
ns.On("PLAYER_LOGOUT", Farm.Close)
ns.On("PLAYER_FLAGS_CHANGED", function(unit)
    if unit ~= "player" or not UnitIsAFK then return end
    local afk = UnitIsAFK("player")
    if secret(afk) then return end
    Farm.Touch()
    away = afk and true or false
end)

----------------------------------------------------------------------
-- Botín: cada objeto y cada moneda va a la criatura (o al nodo) de donde sale, según GetLootSourceInfo
----------------------------------------------------------------------
-- Cuánto hay de nuevo en `key` respecto a lo ya contado. LOOT_READY y LOOT_OPENED traen el mismo botín, y un
-- cadáver se puede reabrir: solo se suma la diferencia.
local function fresh(key, qty)
    local old = seen[key]
    if not old then
        seenList[#seenList + 1] = key
        if #seenList > SEEN_MAX then seen[table.remove(seenList, 1)] = nil end
    end
    if old and qty <= old then return 0, false end
    seen[key] = qty
    return qty - (old or 0), not old
end

local function mobOf(s, npc)
    local m = s.mobs[npc]
    if not m then m = { kills = 0, copper = 0, items = {} }; s.mobs[npc] = m end
    return m
end

----------------------------------------------------------------------
-- Apuntes para la ruta de reaparición (docs/planes/2026-12-21-ruta-de-reaparicion.md): dónde y cuándo se recoge cada
-- nodo y se saquea cada criatura. farm.picks = { { t, m = mapa, x, y (0 a 1), k = "n" nodo | "k" criatura,
-- id = objeto o criatura, c = personaje, cu = cobre, it = { [objeto] = cantidad } } }. La posición es la del
-- jugador al saquear: para agrupar por cercanía basta.
----------------------------------------------------------------------
local PICKS_MAX = 3000
local PICKS_DAYS = 14
local pickOf, pickList = {}, {}     -- apunte de cada GUID ya visto en esta sesión

-- Posición del jugador en su mapa, de 0 a 1 con 4 decimales; nil si el juego no la da
function Farm.Position()
    if not (C_Map and C_Map.GetBestMapForUnit and C_Map.GetPlayerMapPosition) then return nil end
    local map = C_Map.GetBestMapForUnit("player")
    if secret(map) or type(map) ~= "number" then return nil end
    local pos = C_Map.GetPlayerMapPosition(map, "player")
    if not pos then return nil end
    local x, y = pos.x, pos.y
    if pos.GetXY then x, y = pos:GetXY() end
    if secret(x) or secret(y) or type(x) ~= "number" or type(y) ~= "number" or (x == 0 and y == 0) then return nil end
    return map, math.floor(x * 10000 + 0.5) / 10000, math.floor(y * 10000 + 0.5) / 10000
end

-- Tamaño del mapa en yardas, si el juego lo da: fuera del juego hace falta para medir distancias
local function mapSize(map)
    local f = data()
    f.mapSize = f.mapSize or {}
    if f.mapSize[map] or not (C_Map and C_Map.GetMapWorldSize) then return end
    local ok, w, h = pcall(C_Map.GetMapWorldSize, map)
    if ok and type(w) == "number" and type(h) == "number" and not secret(w) and w > 0 and h > 0 then
        f.mapSize[map] = { w = math.floor(w + 0.5), h = math.floor(h + 0.5) }
    end
end

local function pick(guid, kind, id)
    local p = pickOf[guid]
    if p ~= nil then return p or nil end
    pickList[#pickList + 1] = guid
    if #pickList > SEEN_MAX then pickOf[table.remove(pickList, 1)] = nil end
    local map, x, y = Farm.Position()
    if not map then pickOf[guid] = false return nil end
    local f, now = data(), time()
    f.picks = f.picks or {}
    local list = f.picks
    while list[1] and (#list >= PICKS_MAX or (list[1].t or 0) < now - PICKS_DAYS * 86400) do table.remove(list, 1) end
    p = { t = now, m = map, x = x, y = y, k = kind, id = id, c = ns.CharKey(), cu = 0, it = {} }
    list[#list + 1] = p
    pickOf[guid] = p
    mapSize(map)
    if ns.Ruta and ns.Ruta.OnPick then pcall(ns.Ruta.OnPick, p) end
    return p
end

-- Comprobación por bolsas (26/12): Forever dobla lo que dan las plantas y la cantidad por origen del botín
-- (GetLootSourceInfo) se quedaba en la mitad. De cada objeto recogido de un nodo se guarda cuánto había en las
-- bolsas antes; al cerrar el botín, si ha entrado más de lo contado, la diferencia se suma al mismo nodo.
-- farm.qfix = { t = desde cuándo se cuenta así, slot = unidades que añadió la ventana, bag = las que añadió la bolsa }
local pend, lootClosed, bagged = {}, false, false

local function have(id)
    local fn = (C_Item and C_Item.GetItemCount) or GetItemCount
    if not fn then return nil end
    local ok, n = pcall(fn, id)
    if not ok or secret(n) or type(n) ~= "number" then return nil end
    return n
end

local function qfix()
    local f = data()
    f.qfix = f.qfix or { t = time(), slot = 0, bag = 0 }
    return f.qfix
end

local function settleBags()
    if not (lootClosed and bagged) then return end
    for id, e in pairs(pend) do
        local now = have(id)
        local extra = now and (now - e.before - e.n) or 0
        if extra > 0 then
            e.s.items[id] = (e.s.items[id] or 0) + extra
            if e.p then e.p.it[id] = (e.p.it[id] or 0) + extra end
            qfix().bag = qfix().bag + extra
        end
    end
    pend, lootClosed, bagged = {}, false, false
end
ns.On("LOOT_CLOSED", function() if next(pend) then lootClosed = true; settleBags() end end)
ns.On("BAG_UPDATE_DELAYED", function() if next(pend) then bagged = true; settleBags() end end)

local function add(guid, id, qty)
    local npc = Farm.NpcFromGUID(guid)
    local node = not npc and guid:match("^GameObject")
    if not npc and not node then return end
    local s = subOf(cur, at)
    local _, first = fresh(guid, 1)
    local n = fresh(guid .. ":" .. (id or "money"), qty)
    local p = pick(guid, npc and "k" or "n", npc or tonumber(split(guid)[6]))
    if p and n > 0 then
        if id then p.it[id] = (p.it[id] or 0) + n else p.cu = p.cu + n end
    end
    if npc then
        local m = mobOf(s, npc)
        if first then m.kills, s.kills, cur.kills = m.kills + 1, s.kills + 1, cur.kills + 1 end
        if id then m.items[id] = n > 0 and (m.items[id] or 0) + n or m.items[id]
        else m.copper, s.copper = m.copper + n, s.copper + n end
    else
        if first then s.nodes, cur.nodes = s.nodes + 1, cur.nodes + 1 end
        if id and n > 0 then
            local e = pend[id]
            if not e then
                local before = have(id)
                if before then e = { before = before, n = 0, s = s, p = p }; pend[id] = e end
            end
            if e then e.n = e.n + n end
        end
        if id and n > 0 then s.items[id] = (s.items[id] or 0) + n
        elseif not id then s.copper = s.copper + n end
    end
end

-- Los addons de botín rápido (SpeedyAutoLoot…) vacían los huecos desde LOOT_READY: si solo se leyera en
-- LOOT_OPENED se podrían perder objetos. El mismo objeto puede venir en dos huecos: primero se juntan.
local function onLoot()
    if not OroborosDB or not GetLootSourceInfo or Farm.InInstance() then return end
    Farm.Here()
    if not cur then return end
    if lootClosed then pend, lootClosed, bagged = {}, false, false end     -- un botín anterior que no llegó a las bolsas
    local fix = qfix()
    local sums, order = {}, {}
    for slot = 1, GetNumLootItems() do
        local money = GetLootSlotType and GetLootSlotType(slot) == LOOT_MONEY
        local link = not money and GetLootSlotLink(slot) or nil
        local id = link and not secret(link) and tonumber((link:match("item:(%d+)"))) or nil
        local src = { GetLootSourceInfo(slot) }
        -- lo que enseña la ventana manda si es más que la suma de los orígenes: lo que falta va al primero
        if id and GetLootSlotInfo then
            local _, _, shown = GetLootSlotInfo(slot)
            local total = 0
            for i = 2, #src, 2 do
                if secret(src[i]) or type(src[i]) ~= "number" then total = nil break end
                total = total + src[i]
            end
            if total and #src >= 2 and not secret(shown) and type(shown) == "number" and shown > total then
                -- LOOT_READY y LOOT_OPENED traen lo mismo: el contador solo sube la primera vez
                if type(src[1]) == "string" and not secret(src[1]) and not seen[src[1] .. ":" .. id] then
                    fix.slot = fix.slot + (shown - total)
                end
                src[2] = src[2] + (shown - total)
            end
        end
        for i = 1, #src, 2 do
            local guid, qty = src[i], src[i + 1] or 0
            if (money or id) and not secret(guid) and not secret(qty) and type(guid) == "string" then
                local key = guid .. ":" .. (id or "money")
                if not sums[key] then
                    if id then ns.DB.SetItemInfo(id) end        -- nombre y precio de vendedor
                    sums[key] = { guid, id, 0 }
                    order[#order + 1] = key
                end
                sums[key][3] = sums[key][3] + qty
            end
        end
    end
    for _, key in ipairs(order) do add(unpack(sums[key], 1, 3)) end
end
ns.On("LOOT_READY", onLoot)
ns.On("LOOT_OPENED", onLoot)

-- Nivel y clasificación (normal, elite, rare…) de las criaturas atacables que tienes como objetivo
ns.On("PLAYER_TARGET_CHANGED", function()
    if not OroborosDB or Farm.InInstance() then return end
    local npc = Farm.NpcFromGUID(UnitGUID("target"))
    if npc and UnitCanAttack("player", "target") then
        local name, lvl, cls = UnitName("target"), UnitLevel("target"), UnitClassification("target")
        if secret(name) or secret(lvl) or secret(cls) then return end
        data().npcs[npc] = { name = name, lvl = lvl, cls = cls }
    end
end)
