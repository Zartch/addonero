-- Oroboros: las opciones, en Ajustes → Addons del juego (y en /oro opciones).
-- Una sola lista (Opciones.LIST) dice qué opciones hay: cada una lee y cambia lo mismo que su comando, así que los
-- comandos siguen valiendo. La lista se registra en los ajustes del juego si el cliente tiene esa parte
-- (Settings.RegisterVerticalLayoutCategory); si no, o si algo falla, /oro opciones abre una ventana propia con lo
-- mismo. /oro opciones ventana abre siempre la propia.
--   tipos: "check" (sí o no), "choice" (una de varias: choices = { { valor, texto } }) y "range" (min, max, step)
local _, ns = ...
local O = {}
ns.Opciones = O

-- Lo que va encendido salvo que se apague se guarda como false (apagado) o nada (encendido)
local function off(v) if v then return nil end return false end
local function ruta() return ns.Ruta.DB() end
local function redo() pcall(ns.Ruta.Tick, true); pcall(ns.Ruta.Draw) end
local function cfg(key) return ns.Cfg(key) end
local function setCfg(key, v) OroborosDB.config = OroborosDB.config or {}; OroborosDB.config[key] = v end
local function dest() OroborosDB.destellos = OroborosDB.destellos or {}; return OroborosDB.destellos end
local function kind(k)
    return {
        get = function() local d = dest(); return not (d.kinds and d.kinds[k] == false) end,
        set = function(v) local d = dest(); d.kinds = d.kinds or {}; d.kinds[k] = off(v); pcall(ns.Destellos.Update) end,
    }
end
local function car(key)
    return { get = function() return ns.Carrera.Cfg(key) ~= false end, set = function(v) ns.Carrera.Cfg(key, v and true or false) end }
end
local function flag(key)       -- una clave de /oro set que vale 1 o 0
    return { get = function() return cfg(key) ~= 0 end, set = function(v) setCfg(key, v and 1 or 0) end }
end
local function pct(key)        -- una clave de /oro set que es una proporción: se enseña en %
    return { get = function() return math.floor((cfg(key) or 0) * 100 + 0.5) end, set = function(v) setCfg(key, v / 100) end }
end

local function opt(sec, id, type_, label, tip, acc, extra)
    local o = { sec = sec, id = id, type = type_, label = label, tip = tip, get = acc.get, set = acc.set }
    for k, v in pairs(extra or {}) do o[k] = v end
    return o
end

O.LIST = {
    -- Ruta
    opt("Ruta de nodos", "panel", "check", "Panel abierto (este personaje)",
        "Con el panel cerrado no se lee el minimapa ni se pinta nada. Se recuerda por personaje.",
        { get = function() return ns.Ruta.On() end, set = function(v) if v then ns.Ruta.Unfold() else ns.Ruta.Fold(true) end end }),
    opt("Ruta de nodos", "modo", "choice", "Cómo se elige la siguiente parada",
        "Vuelta: siempre por el mismo circuito. Lo mejor: salta de un lado a otro si compensa (sin carrera).",
        { get = function() return ruta().mode == "mejor" and "mejor" or "vuelta" end,
          set = function(v) ruta().mode = v == "mejor" and "mejor" or nil; redo() end },
        { choices = { { "vuelta", "Vuelta" }, { "mejor", "Lo mejor de cada momento" } } }),
    opt("Ruta de nodos", "alcance", "range", "Alcance del rastreo (yardas)",
        "A qué distancia una parada se da por vista: lo que alcanza tu rastreo en el minimapa.",
        { get = function() return ns.Ruta.Reach() end, set = function(v) ruta().reach = v; redo() end }, { min = 20, max = 300, step = 10 }),
    opt("Ruta de nodos", "auto", "check", "Leer el minimapa solo",
        "Lee el minimapa cuando tienes el ratón quieto, para saber si hay algo sin acercarte. El minimapa parpadea al leer.",
        { get = function() return ruta().auto ~= false end, set = function(v) ruta().auto = off(v) end }),
    opt("Ruta de nodos", "capaAuto", "check", "Seguir los cambios de capa",
        "Al notar que estás en otra capa del mapa, guarda cuándo recogiste cada parada en la que dejas y recupera lo de la capa a la que llegas (a cero si es nueva). Las capas y sus competidores: /oro capa.",
        { get = function() return ruta().capaAuto ~= false end, set = function(v) ruta().capaAuto = off(v) end }),
    opt("Ruta de nodos", "pathlab", "check", "Usar PathLab si está instalado",
        "La siguiente parada se le pasa como destino y el camino es el real, por el terreno.",
        { get = function() return ruta().pathlab ~= false end, set = function(v) ruta().pathlab = off(v); redo() end }),
    opt("Ruta de nodos", "externos", "check", "Grupos de GatherMate2 sin datos tuyos",
        "Mete en la ruta también los sitios donde aún no has recogido nada.",
        { get = function() return ruta().ext and true or false end,
          set = function(v) ruta().ext = v and true or nil; pcall(ns.Ruta.Rebuild); redo() end }),
    opt("Ruta de nodos", "barStats", "check", "Tabla de la vuelta en el panel",
        "Plantas, oro, tiempo, unidades por planta, paradas y sesión: lo de ahora frente a tu récord, tu media y tu peor vuelta.",
        { get = function() return ruta().barStats ~= false end, set = function(v) ruta().barStats = off(v); redo() end }),
    opt("Ruta de nodos", "icono", "check", "Icono con el panel cerrado",
        "El icono para abrir el panel de un clic. Sin él, se abre con /oro ruta.",
        { get = function() return not (OroborosDB.nodos and OroborosDB.nodos.hide) end,
          set = function(v) OroborosDB.nodos = OroborosDB.nodos or {}; OroborosDB.nodos.hide = (not v) and true or nil; ns.Nodos.Paint() end }),
    opt("Ruta de nodos", "miniLap", "check", "Vuelta y meta en el minimapa",
        "La vuelta como la pista de un circuito y la línea de meta de cuadros.",
        { get = function() return ruta().miniLap ~= false end, set = function(v) ruta().miniLap = off(v); pcall(ns.Ruta.MiniCheck, true) end }),
    -- Mapa
    opt("Mapa grande", "mapOn", "check", "Pintar la ruta en el mapa",
        "Se quita sola a los 30 minutos sin recoger y vuelve al recoger.",
        { get = function() return ruta().mapOff ~= true end, set = function(v) ns.Ruta.MapToggle(v and true or false) end }),
    opt("Mapa grande", "mapMode", "choice", "Qué se pinta",
        "Todo: puntos, números, cuenta atrás y la forma de la siguiente parada. Solo la vuelta: la línea y los puntos.",
        { get = function() return ns.Ruta.MapMode() end, set = function(v) ns.Ruta.MapMode(v) end },
        { choices = { { "todo", "Todo" }, { "vuelta", "Solo la vuelta" } } }),
    opt("Mapa grande", "mapCount", "check", "Cuenta atrás en cada parada",
        "Lo que falta para que reaparezca, debajo de su punto.",
        { get = function() return ruta().mapCount ~= false end, set = function(v) ruta().mapCount = off(v); pcall(ns.Ruta._drawMap) end }),
    opt("Mapa grande", "mapAlpha", "range", "Opacidad de la cuenta atrás (%)",
        "Más baja, tapa menos el mapa.",
        { get = function() return math.floor((tonumber(ruta().mapAlpha) or 0.7) * 100 + 0.5) end,
          set = function(v) ruta().mapAlpha = v / 100; pcall(ns.Ruta._drawMap) end }, { min = 30, max = 100, step = 10 }),
    opt("Mapa grande", "mapShapes", "check", "Forma de todas las paradas",
        "El círculo de cada zona y un punto por sitio conocido, en todas las paradas y no solo en la siguiente.",
        { get = function() return ruta().mapShapes and true or false end, set = function(v) ruta().mapShapes = v and true or nil; pcall(ns.Ruta._drawMap) end }),
    -- Destellos
    opt("Destellos", "destellos", "check", "Destellos sobre lo que tienes al lado",
        "Brilla lo que el juego elige para interactuar. Cambia cuatro ajustes del juego y los devuelve al apagar.",
        { get = function() return ns.Destellos.On() end, set = function(v) if ns.Destellos.On() ~= (v and true or false) then ns.Destellos.Toggle(v and true or false) end end }),
    opt("Destellos", "dHerb", "check", "Plantas", "Solo si tu personaje tiene herboristería.", kind("herb")),
    opt("Destellos", "dMine", "check", "Vetas", "Solo si tu personaje tiene minería.", kind("mine")),
    opt("Destellos", "dQuest", "check", "Objetos de misión", "Lo que el juego marca con el icono de misión.", kind("quest")),
    opt("Destellos", "dLoot", "check", "Cosas que se cogen", "Botín suelto y objetos que se recogen del suelo.", kind("loot")),
    -- Carrera
    opt("Circuitos (la carrera)", "avisos", "choice", "Avisos en el chat",
        "Todo: también el fantasma, el sector maldito, la dorada y los racimos. Solo marcas: la meta y el último tramo.",
        { get = function() return ns.Carrera.Cfg("avisos") end, set = function(v) ns.Carrera.Cfg("avisos", v) end },
        { choices = { { "todo", "Todo" }, { "marcas", "Solo marcas" }, { "silencio", "Silencio" } } }),
    opt("Circuitos (la carrera)", "libre", "check", "Contar también fuera de un gran premio",
        "Apagado, solo cuentan las vueltas de un gran premio (/oro gp). Encendido, toda vuelta cuenta, como antes.", car("libre")),
    opt("Circuitos (la carrera)", "circuito", "choice", "Circuito de este mapa",
        "El mapa entero, solo una planta (con su propia vuelta y sus récords; lo demás se coge si pilla de camino) o una zona dibujada. Es del mapa en que estás. Con un gran premio en marcha no se cambia.",
        { get = function() return ns.GP.Choice((ns.Farm.Position())) end,
          set = function(v)
              local map = ns.Farm.Position()
              if ns.GP.Choice(map) == v then return end
              local n, why = ns.GP.Choose(map, v)
              if n then ns.Print("Circuito: " .. ns.GP.ZoneName(ns.GP.Zone(map)) .. ".")
              else ns.Print("Circuito: no se ha cambiado (" .. tostring(why) .. ").") end
          end },
        { choices = function() return ns.GP.Choices((ns.Farm.Position())) end }),
    opt("Circuitos (la carrera)", "sonidos", "check", "Efectos de sonido en los grandes premios",
        "El semáforo, lo que da cada planta, la campana de última vuelta y la meta. Solo suenan en carrera.",
        { get = function() return ns.Carrera.Cfg("sonidos") ~= false end, set = function(v) ns.Carrera.Cfg("sonidos", v and true or false) end }),
    opt("Circuitos (la carrera)", "musica", "check", "Música en los grandes premios",
        "Una pista en bucle mientras corres, y otra más rápida en la última vuelta. Va por el volumen de música del juego.",
        { get = function() return ns.Carrera.Cfg("musica") ~= false end,
          set = function(v) ns.Carrera.Cfg("musica", v and true or false); if ns.Sonido then pcall(ns.Sonido.Sync) end end }),
    opt("Circuitos (la carrera)", "cartel", "check", "Carteles en pantalla", "El cartel de la meta, del último tramo y de los premios.", car("cartel")),
    opt("Circuitos (la carrera)", "dorada", "check", "Parada dorada", "Una parada al azar por vuelta: si da planta, premio.", car("dorada")),
    opt("Circuitos (la carrera)", "fantasma", "check", "Fantasma", "Tu peor vuelta te persigue en la barra y avisa si te adelanta.", car("fantasma")),
    -- General
    opt("Subasta y avisos", "autoscan", "check", "Escanear al abrir la subasta", "Escaneo completo automático si han pasado 15 minutos.", flag("autoscan")),
    opt("Subasta y avisos", "postDuration", "choice", "Duración al publicar", "Lo que duran las subastas que publicas desde la cola.",
        { get = function() return tonumber(cfg("postDuration")) or 3 end, set = function(v) setCfg("postDuration", tonumber(v) or 3) end },
        { choices = { { 1, "2 horas" }, { 2, "8 horas" }, { 3, "24 horas" } } }),
    opt("Subasta y avisos", "undercut", "range", "Rebaja al publicar (cobre)", "Lo que se baja respecto al más barato de otro.",
        { get = function() return tonumber(cfg("undercut")) or 1 end, set = function(v) setCfg("undercut", v) end }, { min = 0, max = 100, step = 1 }),
    opt("Subasta y avisos", "historyDays", "range", "Días de histórico en el juego", "El histórico completo vive fuera del juego, en el archivo.",
        { get = function() return tonumber(cfg("historyDays")) or 14 end, set = function(v) setCfg("historyDays", v) end }, { min = 7, max = 60, step = 1 }),
    opt("Subasta y avisos", "mvPercent", "range", "Valor de mercado: % más barato", "Qué parte de la cantidad, la más barata, hace el «valor de mercado».",
        pct("mvPercent"), { min = 5, max = 50, step = 5 }),
    opt("Subasta y avisos", "ahCut", "range", "Comisión de la subasta (%)", "Lo que se queda la casa al vender.", pct("ahCut"), { min = 0, max = 15, step = 1 }),
    opt("Subasta y avisos", "avisoCebos", "check", "Aviso de cebos al entrar", "Con el personaje banco: la línea del chat y la ventana de cebos.", flag("avisoCebos")),
    opt("Subasta y avisos", "avisoVigilar", "check", "Aviso de vigilados al entrar", "Una línea en el chat si algo vigilado está a su precio.", flag("avisoVigilar")),
}

-- Las opciones de una de varias: una lista fija o, si dependen de dónde estás (el circuito del mapa), una función
function O.Choices(o)
    if type(o.choices) == "function" then
        local ok, list = pcall(o.choices)
        return ok and type(list) == "table" and list or {}
    end
    return o.choices or {}
end

function O.Find(id)
    for _, o in ipairs(O.LIST) do if o.id == id then return o end end
end

-- El valor de una opción, en palabras
function O.Text(o)
    local v = o.get()
    if o.type == "check" then return v and "Sí" or "No" end
    if o.type == "choice" then
        for _, c in ipairs(O.Choices(o)) do if c[1] == v then return c[2] end end
        return tostring(v)
    end
    return tostring(v)
end

-- Pasa al valor siguiente (dir = -1, al anterior): es lo que hace un clic en la ventana propia
function O.Step(o, dir)
    dir = dir == -1 and -1 or 1
    local v = o.get()
    if o.type == "check" then o.set(not v)
    elseif o.type == "choice" then
        local list, at = O.Choices(o), 1
        for k, c in ipairs(list) do if c[1] == v then at = k end end
        if #list > 0 then o.set(list[(at - 1 + dir) % #list + 1][1]) end
    else
        local n = (tonumber(v) or o.min) + dir * o.step
        if n > o.max then n = o.max elseif n < o.min then n = o.min end
        o.set(n)
    end
    if O.frame and O.frame:IsShown() then O.Refresh() end
    return o.get()
end

----------------------------------------------------------------------
-- En los ajustes del juego
----------------------------------------------------------------------
function O.Register()
    if O.category then return true end
    local St = Settings
    if type(St) ~= "table" or not (St.RegisterVerticalLayoutCategory and St.RegisterProxySetting and St.RegisterAddOnCategory
        and St.CreateCheckbox and St.VarType) then return false end
    local category, layout = St.RegisterVerticalLayoutCategory("Oroboros")
    if not category then return false end
    local sec, done, failed = nil, 0, 0
    for _, o in ipairs(O.LIST) do
        if o.sec ~= sec then
            sec = o.sec
            pcall(function() layout:AddInitializer(CreateSettingsListSectionHeaderInitializer(sec)) end)
        end
        -- cada opción por separado: si una no entra en este cliente, las demás sí
        local ok = pcall(function()
            local var = "Oroboros_" .. o.id
            if o.type == "check" then
                local st = St.RegisterProxySetting(category, var, St.VarType.Boolean, o.label, o.get() and true or false,
                    function() return o.get() and true or false end, function(v) o.set(v and true or false) end)
                St.CreateCheckbox(category, st, o.tip)
            elseif o.type == "range" then
                local st = St.RegisterProxySetting(category, var, St.VarType.Number, o.label, tonumber(o.get()) or o.min,
                    function() return tonumber(o.get()) or o.min end, function(v) o.set(v) end)
                local opts = St.CreateSliderOptions(o.min, o.max, o.step)
                if opts and opts.SetLabelFormatter and MinimalSliderWithSteppersMixin then
                    opts:SetLabelFormatter(MinimalSliderWithSteppersMixin.Label.Right)
                end
                St.CreateSlider(category, st, opts, o.tip)
            else
                local first = O.Choices(o)[1]
                local num = first ~= nil and type(first[1]) == "number"
                local st = St.RegisterProxySetting(category, var, num and St.VarType.Number or St.VarType.String, o.label, o.get(),
                    function() return o.get() end, function(v) o.set(v) end)
                St.CreateDropdown(category, st, function()
                    local c = St.CreateControlTextContainer()
                    for _, ch in ipairs(O.Choices(o)) do c:Add(ch[1], ch[2]) end
                    return c:GetData()
                end, o.tip)
            end
        end)
        if ok then done = done + 1 else failed = failed + 1 end
    end
    St.RegisterAddOnCategory(category)
    O.category, O.registered, O.failed = category, done, failed
    return true
end

----------------------------------------------------------------------
-- La ventana propia (/oro opciones cuando el juego no tiene la página, y /oro opciones ventana)
----------------------------------------------------------------------
local W, ROW, PAD, COLW = 720, 22, 12, 344

local function build()
    if O.frame then return O.frame end
    local S = ns.Style
    -- dos columnas: se parte por secciones, lo más parejo posible
    local secs, count = {}, {}
    for _, o in ipairs(O.LIST) do
        if not count[o.sec] then secs[#secs + 1] = o.sec; count[o.sec] = 0 end
        count[o.sec] = count[o.sec] + 1
    end
    local total, half, col, used = #O.LIST + #secs, 0, {}, 0
    for _, s in ipairs(secs) do
        col[s] = used * 2 >= total and 2 or 1
        used = used + count[s] + 1
        if col[s] == 1 then half = used end
    end
    local tall = math.max(half, total - half)
    local f = CreateFrame("Frame", "OroborosOpciones", UIParent, "BackdropTemplate")
    f:SetSize(W, 28 + PAD + tall * ROW + 34)
    f:SetPoint("CENTER")
    f:SetFrameStrata("DIALOG")
    f:SetMovable(true); f:EnableMouse(true); f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart", f.StartMoving)
    f:SetScript("OnDragStop", f.StopMovingOrSizing)
    f:SetClampedToScreen(true)
    f:Hide()
    table.insert(UISpecialFrames, "OroborosOpciones")
    S.Panel(f, "Oroboros · opciones")
    f.rows = {}
    local y, sec = { 0, 0 }, nil
    for _, o in ipairs(O.LIST) do
        local c = col[o.sec]
        local x = PAD + (c - 1) * (COLW + 8)
        if o.sec ~= sec then
            sec = o.sec
            local h = S.Text(f, "label")
            h:SetPoint("TOPLEFT", x, -28 - PAD - y[c] * ROW - 5)
            h:SetText(sec:upper())
            S.Color(h, "accent")
            y[c] = y[c] + 1
        end
        local r = CreateFrame("Frame", nil, f)
        r:SetSize(COLW, ROW)
        r:SetPoint("TOPLEFT", x, -28 - PAD - y[c] * ROW)
        r.label = S.Text(r, "small"); r.label:SetPoint("LEFT", 2, 0); r.label:SetWidth(COLW - 150)
        if r.label.SetWordWrap then r.label:SetWordWrap(false) end
        r.btn = S.Button(r, "", 142, ROW - 2, "neutral")
        r.btn:SetPoint("RIGHT", 0, 0)
        if r.btn.RegisterForClicks then r.btn:RegisterForClicks("LeftButtonUp", "RightButtonUp") end
        r.btn:SetScript("OnClick", function(_, button) O.Step(o, button == "RightButton" and -1 or 1) end)
        r.label:SetText(o.label)
        S.Tip(r, o.label, { o.tip, o.type == "check" and "Clic: cambiar." or o.type == "choice" and "Clic: el siguiente."
            or ("Clic: +%d. Clic derecho: -%d."):format(o.step, o.step) })
        r.o = o
        f.rows[#f.rows + 1] = r
        y[c] = y[c] + 1
    end
    f.info = S.Text(f, "muted"); f.info:SetPoint("BOTTOMLEFT", PAD, 10)
    f.info:SetText("Cada opción cambia lo mismo que su comando de /oro. Los números: clic sube, clic derecho baja.")
    O.frame = f
    return f
end

function O.Refresh()
    local f = O.frame
    if not f then return end
    for _, r in ipairs(f.rows) do
        local ok, text = pcall(O.Text, r.o)
        r.btn:SetText(ok and text or "—")
        local label = r.btn.GetFontString and r.btn:GetFontString()
        if type(label) == "table" and r.o.type == "check" then ns.Style.Color(label, ok and text == "Sí" and "good" or "muted") end
    end
end

function O.Window()
    local f = build()
    if f:IsShown() then f:Hide() return f end
    f:Show()
    O.Refresh()
    return f
end

-- Abre la página de los ajustes del juego; si no la hay (o no se puede abrir ahora), la ventana propia
function O.Open(own)
    if not own and O.category and Settings and Settings.OpenToCategory then
        local id = O.category.GetID and O.category:GetID() or O.category.ID
        if id ~= nil and pcall(Settings.OpenToCategory, id) then O.opened = "ajustes" return "ajustes" end
    end
    O.Window()
    O.opened = "ventana"
    return "ventana"
end

function O.Command(rest)
    rest = (rest or ""):lower():match("^%s*(.-)%s*$")
    O.Open(rest == "ventana")
end

ns.On("PLAYER_LOGIN", function() pcall(O.Register) end)
