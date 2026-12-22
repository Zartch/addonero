-- Oroboros: PRUEBA de usar y tirar (21/12). /oro ruta mirar comprueba si en este cliente se puede saber si hay un
-- nodo en un grupo conocido sin llegar a él.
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
    pcall(function()
        call("ClearAllPoints")
        for _, p in ipairs(h.points) do call("SetPoint", unpack(p)) end
        call("SetSize", h.w, h.h)
        call("SetAlpha", h.alpha)
        Minimap:SetFrameStrata(h.strata)
        call("SetClampedToScreen", h.clamped)
        Minimap:SetMouseClickEnabled(h.clicks)
        Minimap:EnableMouseWheel(h.wheel)
        if Minimap.UpdateBlips then Minimap:UpdateBlips() end
    end)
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

local function say(what, res, err)
    if not res then ns.Print(("Mirar, %s: no vale (%s)."):format(what, err)) return end
    local extra = ""
    if res.hidden > 0 then extra = (" (%d en secreto)"):format(res.hidden) end
    if #res.names > 0 then extra = extra .. ": " .. table.concat(res.names, ", ") end
    ns.Print(("Mirar, %s: %d cosas%s."):format(what, res.n, extra))
end

-- Cada lectura: un fotograma para colocar, otro para que el juego aplique el tamaño y al tercero se pregunta
local function step()
    job.f = job.f + 1
    local s = job.steps[job.i]
    if not s then
        frame:Hide()
        Mirar.Restore()
        ns.Print("Mirar: hecho. Si el minimapa no ha quedado como estaba, escribe /reload y dímelo.")
        job = nil
        return
    end
    if job.f == 1 or job.f == 2 then
        place(s.px, s.east, s.north)
    else
        say(s.what, read())
        job.i, job.f = job.i + 1, 0
    end
end

Mirar._step = step      -- para las pruebas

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
            steps[#steps + 1] = { what = ("grupo %d, a %d yardas"):format(best.i, bd), px = px, east = best.east, north = best.north }
        elseif best then
            ns.Print(("Mirar: el grupo más cercano (%d) está a %d yardas; el rastreo llega a unas %d. Solo miro el alcance entero.")
                :format(best.i, bd, reach))
        end
    else
        ns.Print("Mirar: no hay ruta para este mapa. Solo miro el alcance entero.")
    end
    ns.Print("Mirar: no muevas el ratón ni pulses nada un segundo…")
    job = { steps = steps, i = 1, f = 0 }
    local ok, err = pcall(take)
    if not ok then
        Mirar.Restore()
        job = nil
        ns.Print("Mirar: no he podido mover el minimapa (" .. tostring(err) .. ").")
        return
    end
    frame = frame or CreateFrame("Frame")
    frame:SetScript("OnUpdate", function()
        local good, e = pcall(step)
        if not good then
            frame:Hide()
            Mirar.Restore()
            job = nil
            ns.Print("Mirar: error (" .. tostring(e) .. "). El minimapa vuelve a su sitio.")
        end
    end)
    frame:Show()
end
