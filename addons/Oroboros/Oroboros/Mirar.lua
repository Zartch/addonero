-- Oroboros: lectura del minimapa. Sirve para saber si hay un nodo en un punto conocido sin llegar a él.
-- /oro ruta mirar hace una lectura a mano y la cuenta en el chat; con la ruta encendida, Mirar.Auto lee solo cada
-- nodo que entra en el alcance del rastreo (25/12; /oro ruta mirar auto lo apaga) y se lo dice a RutaNodos.lua.
-- El juego solo dice qué hay en el minimapa bajo el puntero real del ratón (C_TooltipInfo.GetMinimapMouseover), y
-- desde el cliente 70938 ni siquiera el nombre: solo que hay algo. La idea (la usan NodeRadar y Nodeworthy): hacer
-- invisible el minimapa, ponerlo unos fotogramas de modo que el punto que interesa quede bajo el ratón, preguntar y
-- devolverlo a su sitio. Aquí se hacen dos lecturas y se escribe en el chat lo que contesta el juego:
--   1. todo lo que alcanza el rastreo (el minimapa encogido a 21 píxeles cabe entero bajo el puntero);
--   2. solo el grupo de la ruta más cercano.
-- No actúa por ti: solo lee. Hay que tener el ratón quieto, sin botones pulsados y fuera de combate.
local _, ns = ...
local Mirar = {}
ns.Mirar = Mirar

local HIT_PX = 16           -- lado, en píxeles de pantalla, de la zona que contesta alrededor del puntero
local ALL_PX = 21           -- con el minimapa así de pequeño, una lectura lo cubre entero (medido por NodeRadar)
local GROUP_YARDS = 80      -- lo que debe cubrir la lectura de un grupo, a cada lado de su centro
local SIGHT = 185           -- yardas a las que el juego enseña un nodo en el minimapa
local DRIFT_PX = 2          -- si el ratón se mueve más que esto, la lectura no vale
-- Radio en yardas que enseña el minimapa al aire libre con cada zoom, si el juego no lo dice
local RADIUS = { [0] = 233.3, 200, 166.7, 133.3, 100, 66.7 }

local held, job, frame

local function secret(v) return issecretvalue and issecretvalue(v) or false end

-- Los métodos del tipo de marco, sin pasar por los ganchos que otros addons ponen en el minimapa
local function call(method, ...)
    return getmetatable(Minimap).__index[method](Minimap, ...)
end

local function radius()
    if C_Minimap and C_Minimap.GetViewRadius then
        local ok, r = pcall(C_Minimap.GetViewRadius)
        if ok and type(r) == "number" and not secret(r) and r > 0 then return r end
    end
    return RADIUS[call("GetZoom") or 0] or RADIUS[0]
end

local function take()
    held = { points = {}, w = Minimap:GetWidth(), h = Minimap:GetHeight(), alpha = Minimap:GetAlpha(),
             strata = Minimap:GetFrameStrata(), clamped = Minimap:IsClampedToScreen(),
             clicks = Minimap:IsMouseClickEnabled(), wheel = Minimap:IsMouseWheelEnabled() }
    for i = 1, Minimap:GetNumPoints() do held.points[i] = { Minimap:GetPoint(i) } end
    if ns.Crumb then ns.Crumb("mirar: mover el minimapa") end
    call("SetAlpha", 0)
    Minimap:SetFrameStrata("TOOLTIP")
    call("SetClampedToScreen", false)
    Minimap:SetMouseClickEnabled(false)
    Minimap:EnableMouseWheel(false)
end

-- Deja el minimapa exactamente como estaba. Se llama siempre, también si algo falla.
function Mirar.Restore()
    if not held then return end
    local h = held
    held = nil
    if ns.Crumb then ns.Crumb("mirar: devolver el minimapa") end
    -- cada paso por separado: si uno falla, los demás se hacen igual. Lo primero, que se vuelva a ver.
    pcall(function() call("SetAlpha", h.alpha) end)
    pcall(function() Minimap:SetFrameStrata(h.strata) end)
    pcall(function()
        call("ClearAllPoints")
        for _, p in ipairs(h.points) do call("SetPoint", unpack(p)) end
    end)
    pcall(function() call("SetSize", h.w, h.h) end)
    pcall(function() call("SetClampedToScreen", h.clamped) end)
    pcall(function() Minimap:SetMouseClickEnabled(h.clicks) end)
    pcall(function() Minimap:EnableMouseWheel(h.wheel) end)
    pcall(function() if Minimap.UpdateBlips then Minimap:UpdateBlips() end end)
end

-- Pone el minimapa, de `pixels` de ancho, con el punto (east, north) yardas desde ti bajo el puntero
local function place(pixels, east, north)
    local scale = Minimap:GetEffectiveScale()
    local size = pixels / scale
    call("SetSize", size, size)
    local k = size / (2 * radius())             -- unidades del minimapa por yarda
    local sx, sy = east, north
    if GetCVar and GetCVar("rotateMinimap") == "1" and GetPlayerFacing then
        local f = GetPlayerFacing()
        if type(f) == "number" and not secret(f) then
            sx, sy = east * math.cos(f) + north * math.sin(f), north * math.cos(f) - east * math.sin(f)
        end
    end
    local cx, cy = GetCursorPosition()
    if ns.Crumb then ns.Crumb("mirar: colocar el minimapa") end
    call("ClearAllPoints")
    call("SetPoint", "CENTER", UIParent, "BOTTOMLEFT", cx / scale - sx * k, cy / scale - sy * k)
    if Minimap.UpdateBlips then Minimap:UpdateBlips() end
    job.cx, job.cy = cx, cy
end

-- Lo que contesta el juego: número de líneas, cuántas vienen en secreto y los nombres que deje ver
local function read()
    if (IsMouselooking and IsMouselooking()) or (IsMouseButtonDown and IsMouseButtonDown()) then return nil, "hay un botón del ratón pulsado" end
    local cx, cy = GetCursorPosition()
    if math.abs(cx - job.cx) > DRIFT_PX or math.abs(cy - job.cy) > DRIFT_PX then return nil, "el ratón se ha movido" end
    local data = C_TooltipInfo.GetMinimapMouseover()
    if data == nil then return { n = 0, hidden = 0, names = {} } end
    if secret(data) or type(data) ~= "table" or secret(data.lines) then return nil, "la respuesta entera viene en secreto" end
    local out = { n = 0, hidden = 0, names = {} }
    for _, line in ipairs(type(data.lines) == "table" and data.lines or {}) do
        local text = type(line) == "table" and line.leftText or nil
        if secret(text) then
            out.n, out.hidden = out.n + 1, out.hidden + 1
        elseif type(text) == "string" then
            for row in text:gmatch("[^\n]+") do
                out.n = out.n + 1
                out.names[#out.names + 1] = (row:gsub("|T.-|t", ""):gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", ""))
            end
        end
    end
    return out
end

-- Cada lectura queda apuntada en OroborosDB.mirar (las últimas 60) para poder ver después, fuera del juego, cuándo
-- acierta y cuándo no: dónde estabas, qué se miró, el zoom y lo que contestó el juego.
local LOG_KEEP = 60
local function note(s, res, err)
    if not OroborosDB then return end
    OroborosDB.mirar = OroborosDB.mirar or {}
    local log = OroborosDB.mirar
    local fps = GetFramerate and GetFramerate() or nil
    log[#log + 1] = { t = time(), m = job.map, x = job.x, y = job.y, what = s.what, g = s.g, yd = s.yd, px = s.px,
        n = res and res.n or nil, hid = res and res.hidden or nil, err = err, rad = radius(), auto = job.auto and 1 or nil,
        zoom = call("GetZoom"), fps = type(fps) == "number" and math.floor(fps) or nil,
        rot = GetCVar and GetCVar("rotateMinimap") or nil }
    while #log > LOG_KEEP do table.remove(log, 1) end
end

-- Hasta dónde enseña el juego un nodo en el minimapa. No lo dice: se aprende. Cada lectura automática se apunta por
-- su distancia (tramos de 10 yardas) en OroborosDB.mirarYd = { a = { [tramo] = veces con algo }, v = { vacías } }.
-- El tramo más lejano en el que ya se ha visto algo tres veces marca el alcance: de ahí para dentro, «no hay
-- nada» es que el nodo está vacío. Hasta entonces vale el alcance del rastreo (/oro ruta alcance, 80 yardas),
-- y si lo has puesto tú a mano, manda el tuyo.
local BAND, SIGHT_SURE, SIGHT_MAX = 10, 3, 180
local function learn(yd, present)
    if not OroborosDB or type(yd) ~= "number" then return end
    OroborosDB.mirarYd = OroborosDB.mirarYd or { a = {}, v = {} }
    local h = OroborosDB.mirarYd
    local t = present and h.a or h.v
    local b = math.floor(yd / BAND)
    t[b] = (t[b] or 0) + 1
end

function Mirar.Sight()
    local base = ns.Ruta.Reach()
    if not OroborosDB or (OroborosDB.ruta and OroborosDB.ruta.reach) then return base end
    local h, far = OroborosDB.mirarYd, nil
    for b, n in pairs(h and h.a or {}) do
        if n >= SIGHT_SURE and (not far or b > far) then far = b end
    end
    return far and math.max(base, math.min(SIGHT_MAX, far * BAND)) or base
end

local function say(what, res, err)
    if not res then ns.Print(("Mirar, %s: no vale (%s)."):format(what, err)) return end
    local extra = ""
    if res.hidden > 0 then extra = (" (%d en secreto)"):format(res.hidden) end
    if #res.names > 0 then extra = extra .. ": " .. table.concat(res.names, ", ") end
    ns.Print(("Mirar, %s: %d cosas%s."):format(what, res.n, extra))
end

-- Cada lectura: un fotograma para colocar, otro para que el juego aplique el tamaño y al tercero se pregunta
local function step()
    if InCombatLockdown and InCombatLockdown() then Mirar.Abort() return end      -- por si el aviso de combate no llegó
    job.f = job.f + 1
    local s = job.steps[job.i]
    if not s then
        frame:Hide()
        Mirar.Restore()
        if not job.auto then ns.Print("Mirar: hecho. Si el minimapa no ha quedado como estaba, escribe /reload y dímelo.") end
        job = nil
        return
    end
    if job.f == 1 or job.f == 2 then
        place(s.px, s.east, s.north)
    else
        local res, err = read()
        -- el juego tarda a veces un fotograma más en repintar los puntos: una respuesta vacía se pregunta otra vez
        if job.auto and res and res.n == 0 and not s.again then
            s.again = true
            job.f = 2
            return
        end
        pcall(note, s, res, err)
        if job.auto then
            if res then
                local far = s.yd > Mirar.Sight()        -- antes de apuntar esta: no se da la razón a sí misma
                pcall(learn, s.yd, res.n > 0)
                pcall(ns.RutaNodos.Read, job.map, s.g, s.k, s.pi, res.n > 0, time(), far, s.yd)
            else
                job.i = #job.steps      -- el ratón se ha movido o hay un botón pulsado: se deja para la próxima
            end
        else
            say(s.what, res, err)
        end
        job.i, job.f = job.i + 1, 0
    end
end

Mirar._step = step      -- para las pruebas

local function run()
    local ok, err = pcall(take)
    if not ok then
        Mirar.Restore()
        job = nil
        return false, err
    end
    frame = frame or CreateFrame("Frame")
    frame:SetScript("OnUpdate", function()
        local good, e = pcall(step)
        if not good then
            local auto = job and job.auto
            frame:Hide()
            Mirar.Restore()
            job = nil
            if not auto then ns.Print("Mirar: error (" .. tostring(e) .. "). El minimapa vuelve a su sitio.") end
        end
    end)
    frame:Show()
    return true
end

-- Lectura automática (la llama RutaNodos cada segundo con la ruta encendida): los puntos de los nodos que tienes al
-- alcance del rastreo, de uno en uno. El juego solo contesta con el ratón quieto, sin botones pulsados y sobre el
-- mundo (no sobre una ventana): si no se cumple, no se lee y vale la regla de pasar de largo.
local POINT_YARDS = 12      -- lo que cubre la lectura de un punto, a cada lado
local AUTO_EVERY = 2        -- s mínimos entre dos tandas de lecturas
local STILL_SECS = 0.3      -- s que el ratón tiene que llevar quieto para leer (una lectura dura 3 o 4 fotogramas)
local still = { n = 0 }

-- Cuánto lleva quieto el ratón. Antes se pedía un repaso entero (1 s) sin moverlo y casi nunca se cumplía yendo
-- montado; se mira cada fotograma (es una resta) y basta una pausa corta.
local mouse = { t = 0 }
local watcher = CreateFrame and CreateFrame("Frame") or nil
if watcher and watcher.SetScript then
    watcher:SetScript("OnUpdate", function()
        if not (GetCursorPosition and GetTime) then return end
        local cx, cy = GetCursorPosition()
        if cx ~= mouse.x or cy ~= mouse.y then mouse.x, mouse.y, mouse.t = cx, cy, GetTime() end
    end)
end
Mirar._watch = watcher      -- para las pruebas
function Mirar.StillFor()
    if not (mouse.x and GetTime) then return nil end
    return GetTime() - mouse.t
end

-- Hasta dónde ves tú un nodo en el minimapa: lo que el juego enseña (aprendido) sin pasar de lo que cabe con tu zoom
function Mirar.View()
    local ok, rad = pcall(radius)
    return math.min(Mirar.Sight(), (ok and rad or RADIUS[0]) * 0.9)
end

-- Por qué no se ha podido leer cuando había algo que leer: OroborosDB.mirarNo = { [motivo] = veces }, una cada 5 s.
-- Sirve para saber, fuera del juego, qué es lo que más estorba (el ratón moviéndose, un botón pulsado, una ventana).
local function blocked(why, map, x, y, now)
    if not OroborosDB or (still.no and now - still.no < 5) then return false end
    still.no = now
    local ok, wants = pcall(ns.RutaNodos.Wants, map, x, y, now, Mirar.View(), 1)
    if ok and wants and #wants > 0 then
        OroborosDB.mirarNo = OroborosDB.mirarNo or {}
        OroborosDB.mirarNo[why] = (OroborosDB.mirarNo[why] or 0) + 1
    end
    return false
end

local function overWorld()
    if GetMouseFoci then
        local ok, foci = pcall(GetMouseFoci)
        if ok and type(foci) == "table" then
            for _, f in ipairs(foci) do if f ~= WorldFrame then return false end end
        end
        return true
    end
    if GetMouseFocus then
        local ok, f = pcall(GetMouseFocus)
        return not ok or f == nil or f == WorldFrame
    end
    return true
end

function Mirar.Auto(map, x, y, now)
    if job or not (C_TooltipInfo and C_TooltipInfo.GetMinimapMouseover and Minimap and GetCursorPosition) then return false end
    local cx, cy = GetCursorPosition()
    if still.x == cx and still.y == cy then still.n = still.n + 1 else still.x, still.y, still.n = cx, cy, 0 end
    if still.t and now - still.t < AUTO_EVERY then return false end
    if InCombatLockdown and InCombatLockdown() then return false end
    if (IsMouselooking and IsMouselooking()) or (IsMouseButtonDown and IsMouseButtonDown()) then return blocked("boton", map, x, y, now) end
    -- el ratón quieto: una pausa corta medida fotograma a fotograma o, si no se puede medir, un repaso entero
    local quiet = Mirar.StillFor()
    if quiet then
        if quiet < STILL_SECS then return blocked("raton", map, x, y, now) end
    elseif still.n < 1 then
        return blocked("raton", map, x, y, now)
    end
    if WorldMapFrame and WorldMapFrame.IsShown and WorldMapFrame:IsShown() then return false end
    if not overWorld() then return blocked("ventana", map, x, y, now) end
    local r = ns.Ruta.Map(map)
    if not r then return false end
    local w, h = r.w, r.h
    if C_Map and C_Map.GetMapWorldSize then
        local ok, mw, mh = pcall(C_Map.GetMapWorldSize, map)
        if ok and type(mw) == "number" and type(mh) == "number" and not secret(mw) and mw > 0 and mh > 0 then w, h = mw, mh end
    end
    local rad = radius()
    local wants = ns.RutaNodos.Wants(map, x, y, now, math.min(SIGHT, rad * 0.97), 3)
    if #wants == 0 then return false end
    local steps = {}
    for _, q in ipairs(wants) do
        steps[#steps + 1] = { what = "nodo", px = math.max(ALL_PX, HIT_PX * rad / POINT_YARDS), east = (q.x - x) * w,
            north = (y - q.y) * h, g = q.i, k = q.k, pi = q.pi, yd = math.floor(q.yd) }
    end
    still.t = now
    job = { steps = steps, i = 1, f = 0, map = map, x = x, y = y, auto = true }
    return (run())
end

Mirar._job = function() return job end

-- Una lectura dura varios fotogramas y el combate puede empezar a medias (el bicho que te ve al coger la planta).
-- En combate el juego puede bloquear que se mueva el minimapa, y se quedaría descolocado. PLAYER_REGEN_DISABLED
-- llega justo antes del bloqueo: ahí todavía se puede devolver a su sitio, y la lectura se deja para otra vez.
function Mirar.Abort()
    if not job and not held then return false end
    if ns.Crumb then ns.Crumb("mirar: dejar la lectura al entrar en combate") end
    if frame then frame:Hide() end
    Mirar.Restore()
    job = nil
    return true
end
ns.On("PLAYER_REGEN_DISABLED", function() Mirar.Abort() end)

function Mirar.Run()
    if job then ns.Print("Mirar: ya hay una lectura en marcha.") return end
    if not (C_TooltipInfo and C_TooltipInfo.GetMinimapMouseover and Minimap and GetCursorPosition) then
        ns.Print("Mirar: este cliente no tiene la función para preguntar al minimapa.")
        return
    end
    if InCombatLockdown and InCombatLockdown() then ns.Print("Mirar: en combate no.") return end
    local map, x, y = ns.Farm.Position()
    local r = ns.Ruta.Map(map)
    local steps = { { what = "todo el alcance del rastreo", px = ALL_PX, east = 0, north = 0 } }
    if r then
        local w, h = r.w, r.h
        if C_Map and C_Map.GetMapWorldSize then
            local ok, mw, mh = pcall(C_Map.GetMapWorldSize, map)
            if ok and type(mw) == "number" and type(mh) == "number" and mw > 0 and mh > 0 then w, h = mw, mh end
        end
        local best, bd
        for i, g in ipairs(r.g) do
            if ns.Ruta.Usable(g) then
                local east, north = (g.x - x) * w, (y - g.y) * h
                local d = math.sqrt(east * east + north * north)
                if not bd or d < bd then best, bd = { i = i, east = east, north = north }, d end
            end
        end
        local reach = math.min(SIGHT, radius() * 0.97)
        if best and bd <= reach then
            -- el minimapa, tan ancho que la zona que contesta cubra el grupo entero
            local px = math.max(ALL_PX, HIT_PX * 2 * radius() / (2 * GROUP_YARDS))
            steps[#steps + 1] = { what = ("grupo %d, a %d yardas"):format(best.i, bd), px = px, east = best.east, north = best.north,
                g = best.i, yd = math.floor(bd) }
        elseif best then
            ns.Print(("Mirar: el grupo más cercano (%d) está a %d yardas; el rastreo llega a unas %d. Solo miro el alcance entero.")
                :format(best.i, bd, reach))
        end
    else
        ns.Print("Mirar: no hay ruta para este mapa. Solo miro el alcance entero.")
    end
    ns.Print("Mirar: no muevas el ratón ni pulses nada un segundo…")
    job = { steps = steps, i = 1, f = 0, map = map, x = x, y = y }
    local ok, err = run()
    if not ok then ns.Print("Mirar: no he podido mover el minimapa (" .. tostring(err) .. ").") end
end
