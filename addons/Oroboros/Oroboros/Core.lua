-- Oroboros: núcleo, utilidades, eventos y comandos
local ADDON, ns = ...
ns.name = ADDON
ns.version = "0.9.0"

local DEFAULTS = {
    historyDays   = 14,     -- días de histórico diario en el juego (el completo vive en work/archivo.sqlite)
    mvPercent     = 0.15,   -- % más barato de la cantidad usado para el "valor de mercado"
    postDuration  = 3,      -- código del juego; en Forever 1 = 2 h, 2 = 8 h, 3 = 24 h (el máximo)
    undercut      = 1,      -- cobre que se rebaja respecto al más barato ajeno
    ahCut         = 0.05,   -- comisión de la casa de subastas
    autoscan      = 1,      -- 1 = escaneo completo automático al abrir la subasta (si han pasado 15 min)
    avisoCebos    = 1,      -- 1 = aviso de cebos al entrar con el banco (0 lo quita)
    avisoVigilar  = 1,      -- 1 = aviso de vigilados al entrar (0 lo quita)
}

----------------------------------------------------------------------
-- Utilidades
----------------------------------------------------------------------
function ns.Print(...)
    local msg = strjoin(" ", tostringall(...))
    DEFAULT_CHAT_FRAME:AddMessage("|cffe6b800Oroboros|r: " .. msg)
end

-- Línea de chat sin el nombre del addon delante: para listas, donde la cabecera va una sola vez.
function ns.PrintPlain(msg)
    DEFAULT_CHAT_FRAME:AddMessage(msg)
end

-- La ayuda de /oro: una cabecera y los comandos por grupos, cada uno en una línea corta.
ns.HELP = {
    { "Ventanas", {
        { "show", "la ventana de la subasta" },
        { "inventario", "lo que tienes en todos tus personajes" },
        { "banco", "lo que hay en el banco (el último visto)" },
        { "precio <id o enlace>", "historial de precios (o Alt+clic)" },
        { "farmear", "dónde farmear a tu nivel" },
        { "ruta", "ruta de reaparición en el mapa (enciende o apaga)" },
        { "ruta vacio", "la siguiente parada no tiene nada" },
        { "ruta reves", "la vuelta, en el otro sentido" },
        { "ruta vuelta", "lo que mide la vuelta y cómo vas de ritmo" },
        { "ruta modo", "en vuelta fija o a lo mejor de cada momento" },
        { "carrera", "tus circuitos: tablón · apuesta · rival · copa" },
        { "capa", "capas del mapa y competidores: rival · olvidar · reset" },
        { "gp", "gran premio: /oro gp 5 · parar · zona · planta · lista" },
        { "opciones", "todas las opciones (también en Ajustes → Addons)" },
        { "ruta externos", "con o sin los grupos de GatherMate2" },
        { "ruta medir", "mide con PathLab el camino real entre paradas" },
        { "destellos", "brillo sobre la planta o veta que tienes al lado" },
        { "nodos", "enciende o apaga la ruta (los destellos no)" },
        { "nodos boton", "quita o pone el botón de los nodos" },
        { "ruta alcance <yardas>", "distancia a la que ves un grupo" },
        { "cebos", "cebos y muros de la subasta" },
        { "vaciadas", "qué publicar, qué día y a qué hora" },
        { "vigilar", "recetas y objetos a su precio objetivo" },
        { "vigilar <objeto> <oros>", "avisa cuando baje de ese precio" },
        { "import", "pegar una ruta hecha fuera del juego" },
    } },
    { "Subasta", {
        { "scan", "escaneo completo, con la subasta abierta" },
        { "scan forzar", "escaneo propio aunque Auctionator escanee" },
        { "price <id o enlace>", "precio guardado, en el chat" },
        { "compras", "últimas compras y ventas" },
    } },
    { "Personajes", {
        { "prof", "profesiones de todos tus personajes" },
        { "quien <id o enlace>", "qué personaje lo fabrica" },
        { "banquero", "este personaje compra y vende" },
        { "cocinero <0-5>", "puntos en Maestro cocinero" },
    } },
    { "Ajustes y datos", {
        { "set <clave> <valor>", "cambiar la configuración" },
        { "stats", "tamaño de la base de datos" },
        { "cliente", "versión, reino y clave de mercado" },
    } },
}

function ns.PrintHelp()
    ns.Print("v" .. ns.version .. " · comandos (/oro o /oroboros)")
    for _, g in ipairs(ns.HELP) do
        ns.PrintPlain("|cffe6b800" .. g[1] .. "|r")
        for _, c in ipairs(g[2]) do
            ns.PrintPlain("  |cffffffff/oro " .. c[1] .. "|r |cff9d9d9d– " .. c[2] .. "|r")
        end
    end
    ns.PrintPlain("|cff9d9d9dLos datos se guardan al hacer /reload o al salir.|r")
end

function ns.Money(copper)
    if not copper then return "?" end
    copper = math.floor(copper + 0.5)
    local g = math.floor(copper / 10000)
    local s = math.floor((copper % 10000) / 100)
    local c = copper % 100
    if g > 0 then return string.format("%dg %02ds %02dc", g, s, c) end
    if s > 0 then return string.format("%ds %02dc", s, c) end
    return string.format("%dc", c)
end

-- Dinero con los iconos de oro, plata y cobre del juego (para ventanas y tooltips; el chat usa ns.Money).
-- Las unidades a cero se omiten, salvo que todo sea cero.
local COIN = "|TInterface\\MoneyFrame\\UI-%sIcon:0:0:2:0|t"
local COIN_ICON = { g = COIN:format("Gold"), s = COIN:format("Silver"), c = COIN:format("Copper") }
ns.COIN_ICON = COIN_ICON

function ns.Coin(copper)
    if not copper then return "?" end
    copper = math.floor(copper + 0.5)
    local g = math.floor(copper / 10000)
    local s = math.floor((copper % 10000) / 100)
    local c = copper % 100
    local parts = {}
    if g > 0 then parts[#parts + 1] = g .. COIN_ICON.g end
    if s > 0 then parts[#parts + 1] = s .. COIN_ICON.s end
    if c > 0 or #parts == 0 then parts[#parts + 1] = c .. COIN_ICON.c end
    return table.concat(parts, " ")
end

-- Horas que dura una subasta según el código de duración del juego (Forever: 2/8/24 h,
-- no 12/24/48 como en el juego normal; Auctionator usa las mismas en Source_Forever/Constants.lua)
local POST_HOURS = { [1] = 2, [2] = 8, [3] = 24 }
function ns.PostHours(code) return POST_HOURS[tonumber(code)] end

function ns.Today()
    return date("%Y-%m-%d")
end

-- Clave de mercado: Forever no tiene reinos clásicos, pero la subasta va por
-- conjunto de reglas (ruleset) y facción. GetNormalizedRealmName devuelve el
-- identificador que use el cliente; lo combinamos con la facción.
-- Reino. El 20/11 Forever lo dio vacío ("") al entrar y los datos fueron a un mercado «-Alliance»: se usa el
-- último reino bueno (OroborosDB.realm). En Lua "" cuenta como valor, así que hay que comprobarlo a mano.
function ns.Realm()
    local r = GetNormalizedRealmName and GetNormalizedRealmName()
    if not r or r == "" then r = GetRealmName and GetRealmName() end
    if r and r ~= "" then
        if OroborosDB then OroborosDB.realm = r end
        return r
    end
    return (OroborosDB and OroborosDB.realm) or "?"
end

function ns.MarketKey()
    local faction = UnitFactionGroup("player") or "Neutral"
    return ns.Realm() .. "-" .. faction
end

-- Casas de subastas neutrales (Bahía del Botín, Gadgetzan, Vista Eterna; «Aguasnegras» en la API). Su mercado es
-- <reino>-Neutral aunque el personaje sea de una facción: hasta el 29/11 un escaneo en Bahía del Botín se guardaba
-- como Alianza. Mapas de Forever: Bahía del Botín dio 1434 (Vega de Tuercespina) el 29/11; 1446 (Tanaris) y 1452
-- (Cuna del Invierno) son los mismos números del clásico, sin comprobar. Si el mapa no cuadra, vale la subzona.
local NEUTRAL_AH_MAPS = { [1434] = true, [1446] = true, [1452] = true }
local NEUTRAL_AH_ZONES = { ["Bahía del Botín"] = true, ["Booty Bay"] = true, ["Gadgetzan"] = true,
                           ["Vista Eterna"] = true, ["Everlook"] = true }

function ns.AtNeutralAH()
    local map = C_Map and C_Map.GetBestMapForUnit and C_Map.GetBestMapForUnit("player")
    if map and NEUTRAL_AH_MAPS[map] then return true end
    local sub = GetSubZoneText and GetSubZoneText()
    return sub ~= nil and NEUTRAL_AH_ZONES[sub] == true
end

-- Mercado de la casa de subastas donde estás (al abrirla): la neutral o la de tu facción
function ns.AHMarketKey()
    if ns.AtNeutralAH() then return ns.Realm() .. "-Neutral" end
    return ns.MarketKey()
end

function ns.CharKey()
    local name = UnitName("player") or "?"
    return name .. "-" .. ns.Realm()
end

function ns.Cfg(key)
    local db = OroborosDB
    if db and db.config and db.config[key] ~= nil then return db.config[key] end
    return DEFAULTS[key]
end

----------------------------------------------------------------------
-- Bus de eventos sencillo: cada módulo registra handlers
----------------------------------------------------------------------
local frame = CreateFrame("Frame")
ns.eventFrame = frame
local handlers = {}

-- Miga: lo último delicado que ha hecho Oroboros (tocar un marco del juego). Si el juego bloquea algo, dice de dónde.
function ns.Crumb(what)
    ns.crumb = { what, GetTime and GetTime() or 0 }
end

-- Si el juego bloquea una acción de Oroboros, se apunta cuál (OroborosDB.blocked, y las diez últimas en
-- OroborosDB.blockedLog, con la pila de llamadas, si había combate y la última miga) y se avisa en el chat.
local BLOCK_QUIET = 60      -- s sin repetir el mismo aviso en el chat
local lastSaid = {}
local function onBlocked(kind)
    return function(addon, func)
        if addon ~= "Oroboros" then return end
        func = tostring(func)
        local combat = InCombatLockdown and InCombatLockdown() and true or false
        local c, now = ns.crumb, GetTime and GetTime() or 0
        local crumb = c and (now - c[2]) < 1 and c[1] or nil
        local ok, stack = pcall(function() return debugstack and debugstack(2, 12, 0) or nil end)
        local e = { t = time(), kind = kind, func = func, combat = combat, crumb = crumb,
                    stack = ok and type(stack) == "string" and stack:sub(1, 1500) or nil }
        if OroborosDB then
            OroborosDB.blocked = e
            local log = OroborosDB.blockedLog or {}
            OroborosDB.blockedLog = log
            log[#log + 1] = e
            while #log > 10 do table.remove(log, 1) end
        end
        if lastSaid[func] and now - lastSaid[func] < BLOCK_QUIET and now >= lastSaid[func] then return end
        lastSaid[func] = now
        ns.Print("el juego ha bloqueado " .. func .. " (" .. kind .. (combat and ", en combate" or "")
            .. (crumb and (", tras " .. crumb) or "") .. "). Avísalo para corregirlo.")
    end
end

function ns.On(event, fn)
    if not handlers[event] then
        -- pcall: si un evento no existe en esta versión del cliente, no rompemos la carga
        if not pcall(frame.RegisterEvent, frame, event) then return false end
        handlers[event] = {}
    end
    table.insert(handlers[event], fn)
end

frame:SetScript("OnEvent", function(_, event, ...)
    local list = handlers[event]
    if not list then return end
    for i = 1, #list do
        local ok, err = pcall(list[i], ...)
        if not ok then ns.Print("|cffff4040error|r en " .. event .. ": " .. tostring(err)) end
    end
end)

ns.On("ADDON_LOADED", function(name)
    if name ~= ADDON then return end
    ns.DB.Init(DEFAULTS)
    ns.DB.FixEmptyRealm()
    ns.Print("v" .. ns.version .. " cargado. Escribe /oro para ver los comandos.")
end)

-- Datos del cliente para decidir la clave de mercado y la interfaz (se leen del
-- SavedVariables). Cada llamada va protegida: alguna función puede no existir en Forever.
function ns.ClientInfo()
    local function try(fn, ...)
        if type(fn) ~= "function" then return nil end
        local ok, a = pcall(fn, ...)
        if ok then return a end
    end
    local info = {
        realm = try(GetRealmName),
        normRealm = try(GetNormalizedRealmName),
        regionalUnique = try(RegionalUniqueNamesEnabled),
        ruleset = try(GetRegionalRulesetName),
        faction = try(UnitFactionGroup, "player"),
        t = time(),
    }
    if type(GetBuildInfo) == "function" then
        local ok, version, build, _, iface = pcall(GetBuildInfo)
        if ok then info.version, info.build, info.interface = version, build, iface end
    end
    local connected = try(GetAutoCompleteRealms)
    if type(connected) == "table" and #connected > 0 then info.connected = connected end
    return info
end

ns.On("PLAYER_LOGIN", function()
    ns.DB.SnapshotCharacter()
    OroborosDB.client = ns.ClientInfo()
end)

ns.On("PLAYER_MONEY", function()
    ns.DB.SnapshotCharacter()
end)

ns.bankOpen = false
local function bankChanged() if ns.bankOpen then ns.DB.SnapshotBank() end end

ns.On("BAG_UPDATE_DELAYED", function()
    ns.DB.SnapshotBags()
    bankChanged()
end)

ns.On("BANKFRAME_OPENED", function() ns.bankOpen = true; ns.DB.SnapshotBank() end)
ns.On("BANKFRAME_CLOSED", function() ns.bankOpen = false end)
ns.On("PLAYERBANKSLOTS_CHANGED", bankChanged)
ns.On("PLAYERREAGENTBANKSLOTS_CHANGED", bankChanged)

----------------------------------------------------------------------
-- Comandos
----------------------------------------------------------------------
SLASH_OROBOROS1 = "/oroboros"
SLASH_OROBOROS2 = "/oro"
SlashCmdList.OROBOROS = function(msg)
    local cmd, rest = (msg or ""):match("^%s*(%S*)%s*(.-)%s*$")
    cmd = (cmd or ""):lower()
    if cmd == "" or cmd == "help" then
        ns.PrintHelp()
    elseif cmd == "show" then
        ns.UI.Toggle()
    elseif cmd == "cliente" then
        local c = ns.ClientInfo()
        OroborosDB.client = c
        ns.Print(string.format("versión %s (%s), interfaz %s", tostring(c.version), tostring(c.build), tostring(c.interface)))
        ns.Print(string.format("reino %s / %s · reglas %s (nombres regionales: %s) · facción %s",
            tostring(c.realm), tostring(c.normRealm), tostring(c.ruleset), tostring(c.regionalUnique), tostring(c.faction)))
        ns.Print("clave de mercado de Oroboros: " .. ns.MarketKey() ..
            (c.connected and (" · reinos conectados: " .. table.concat(c.connected, ", ")) or ""))
    elseif cmd == "scan" then
        ns.Scanner.FullScan(rest:lower() == "forzar")
    elseif cmd == "price" then
        local id = tonumber(rest) or tonumber((rest or ""):match("item:(%d+)"))
        if not id then ns.Print("uso: /oro price <itemID|link>") return end
        local p = ns.DB.GetPrice(id)
        if not p then ns.Print("sin datos para " .. id) return end
        ns.Print(string.format("%s  min %s  valor %s  cantidad %d  (%s)",
            ns.DB.ItemName(id), ns.Money(p.min), ns.Money(p.mv), p.qty or 0,
            date("%d/%m %H:%M", p.t or 0)))
    elseif cmd == "inventario" then
        ns.Inventory.Toggle()
    elseif cmd == "banco" then
        ns.Inventory.Open("bank")
    elseif cmd == "farmear" then
        ns.FarmPanel.Toggle()
    elseif cmd == "ruta" then
        ns.Ruta.Command(rest)
    elseif cmd == "carrera" then
        ns.Carrera.Command(rest)
    elseif cmd == "gp" then
        ns.GP.Command(rest)
    elseif cmd == "capa" then
        ns.RutaCapa.Command(rest)
    elseif cmd == "opciones" then
        ns.Opciones.Command(rest)
    elseif cmd == "destellos" then
        ns.Destellos.Toggle()
    elseif cmd == "nodos" then
        ns.Nodos.Command(rest)
    elseif cmd == "cebos" then
        ns.CebosPanel.Toggle()
    elseif cmd == "vaciadas" then
        ns.VaciadasPanel.Toggle()
    elseif cmd == "vigilar" then
        ns.Vigilar.Command(rest)
    elseif cmd == "precio" and rest:lower() == "debug" then
        ns.PriceHistory.Debug()
    elseif cmd == "precio" then
        local id = tonumber(rest) or tonumber((rest or ""):match("item:(%d+)"))
        if not id then ns.Print("uso: /oro precio <itemID|link>") return end
        local p = ns.DB.GetPrice(id)
        ns.PriceHistory.Show(id, p and p.qty and p.qty > 0 and p.min or nil)
    elseif cmd == "quien" then
        local id = tonumber(rest) or tonumber((rest or ""):match("item:(%d+)"))
        if not id then ns.Print("uso: /oro quien <itemID|link>") return end
        local list = ns.Professions.Crafters(id)
        if #list == 0 then ns.Print("ningún personaje tuyo sabe fabricar " .. ns.DB.ItemName(id) .. ".") end
        for _, c in ipairs(list) do
            ns.Print(string.format("%s lo fabrica %s (%s)", ns.DB.ItemName(id), c.char:match("^([^%-]+)"), c.prof))
        end
    elseif cmd == "banquero" then
        if OroborosDB.config.banker == ns.CharKey() then
            OroborosDB.config.banker = nil
            ns.Print("este personaje ya no es el banquero.")
        else
            OroborosDB.config.banker = ns.CharKey()
            ns.Print("banquero: " .. ns.CharKey() .. ". El planificador le dará todas las compras y ventas.")
        end
    elseif cmd == "cocinero" then
        -- una clave por personaje dentro de config: el exportador ya copia esa tabla
        local key, n = "cocinero:" .. ns.CharKey(), tonumber(rest)
        if n and n >= 0 and n <= 5 and n == math.floor(n) then
            OroborosDB.config[key] = n
            ns.Print("Maestro cocinero: " .. n .. " de 5 puntos en este personaje. El plan los usará tras /reload.")
        else
            ns.Print("Maestro cocinero: " .. (OroborosDB.config[key] or 0) .. " de 5 puntos en este personaje. "
                .. "Para cambiarlos: /oro cocinero <0-5>")
        end
    elseif cmd == "prof" then
        ns.Professions.PrintSummary()
    elseif cmd == "import" then
        ns.UI.ShowImport()
    elseif cmd == "compras" then
        local L = OroborosDB.ledger
        if #L == 0 then ns.Print("todavía no hay compras ni ventas registradas.") end
        for i = math.max(1, #L - 9), #L do
            local e = L[i]
            ns.Print(string.format("%s %s %d× %s a %s", date("%d/%m %H:%M", e.t), e.op == "BUY" and "compra" or "venta",
                e.qty, ns.DB.ItemName(e.item), ns.Money(e.unit)))
        end
    elseif cmd == "stats" then
        ns.DB.PrintStats()
    elseif cmd == "set" then
        local k, v = rest:match("^(%S+)%s+(%S+)$")
        if not k or DEFAULTS[k] == nil then
            ns.Print("claves: historyDays, mvPercent, postDuration, undercut, ahCut, autoscan")
            return
        end
        if k == "postDuration" and not ns.PostHours(v) then
            ns.Print("postDuration: 1 = 2 h, 2 = 8 h, 3 = 24 h (duraciones de Forever).")
            return
        end
        OroborosDB.config[k] = tonumber(v) or v
        ns.Print(k .. " = " .. tostring(OroborosDB.config[k])
            .. (k == "postDuration" and (" (" .. ns.PostHours(v) .. " h)") or ""))
    else
        ns.Print("no conozco «" .. cmd .. "». Escribe /oro para ver los comandos.")
    end
end

ns.On("ADDON_ACTION_FORBIDDEN", onBlocked("prohibida"))
ns.On("ADDON_ACTION_BLOCKED", onBlocked("bloqueada"))
