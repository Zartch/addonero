-- Oroboros: medición del farmeo (docs/farmeo.md, sección 5). Lo medido es la base de las propuestas.
-- Visitas: al entrar en una zona se apunta la hora (t0) y al salir, otra (t1). El tiempo se reparte por subzona y
-- todo lo que cae (criaturas, plantas, minerales) se guarda en cantidades: se valora después, a precio de hoy.
-- OroborosDB.farm.visits = { { c, mk, zone, map, t0, t1, secs, kills, nodes, subs = { [subzona] =
--     { secs, kills, nodes, copper, mobs = { [npc] = { kills, copper, items } }, items = { lo recogido } } } } }
-- farm.mobs y farm.gather son del método anterior al 16/12 (sin entrada ni salida): ya no se tocan.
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
-- error («attempt to perform string conversion on a secret string value»). El farmeo es de mundo abierto:
-- dentro de una instancia no se mide nada, y fuera se comprueba cada valor antes de tocarlo.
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

-- Salida. Una visita sin botín (ciudad, de paso) no se guarda.
function Farm.Close()
    if not cur then return end
    Farm.Touch()
    local list = data().visits
    if cur.kills + cur.nodes == 0 and list[#list] == cur then table.remove(list) end
    cur, at, lastT = nil, nil, nil
end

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
    if Farm.InInstance() then Farm.Close() return end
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

local function add(guid, id, qty)
    local npc = Farm.NpcFromGUID(guid)
    local node = not npc and guid:match("^GameObject")
    if not npc and not node then return end
    local s = subOf(cur, at)
    local _, first = fresh(guid, 1)
    local n = fresh(guid .. ":" .. (id or "money"), qty)
    if npc then
        local m = mobOf(s, npc)
        if first then m.kills, s.kills, cur.kills = m.kills + 1, s.kills + 1, cur.kills + 1 end
        if id then m.items[id] = n > 0 and (m.items[id] or 0) + n or m.items[id]
        else m.copper, s.copper = m.copper + n, s.copper + n end
    else
        if first then s.nodes, cur.nodes = s.nodes + 1, cur.nodes + 1 end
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
    local sums, order = {}, {}
    for slot = 1, GetNumLootItems() do
        local money = GetLootSlotType and GetLootSlotType(slot) == LOOT_MONEY
        local link = not money and GetLootSlotLink(slot) or nil
        local id = link and not secret(link) and tonumber((link:match("item:(%d+)"))) or nil
        local src = { GetLootSourceInfo(slot) }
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
