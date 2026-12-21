-- Oroboros: ruta de reaparición (docs/planes/2026-12-21-ruta-de-reaparicion.md).
-- Los grupos de nodos y criaturas de cada mapa vienen hechos de fuera del juego (OroborosFarmeo.ruta, que escribe
-- tools/oroboros_ruta.py con los mapas de GatherMate2 y lo apuntado en Farm.lua). Aquí se lleva la hora de la última
-- recogida de cada grupo, se elige la siguiente parada y se dibuja. Solo enseña información: no actúa por ti.
-- OroborosDB.ruta = { on, marks = { { m, x, y, t, e = vacío } }, speed = { [personaje] = yardas por segundo montado } }
local _, ns = ...
local Ruta = {}
ns.Ruta = Ruta

local FOOT = 7              -- yardas por segundo a pie
local MOUNT = 11.2          -- montura normal (60 %), hasta que se te vea montado; la épica (100 %) son 14
local MOUNT_CAST = 3        -- s que cuesta montar: en tramos cortos sale mejor ir a pie
local SPEED_MAX = 20        -- por encima de esto no es una montura de suelo (vuelo, transporte)
local UNSEEN = 0.6          -- probabilidad de un grupo que no se ha tocado en esta sesión
local HANDLE = { n = 6, k = 35 }    -- s que se pasa en un grupo de nodos y en uno de criaturas
local CHAIN = 5             -- paradas que se encadenan
local NEAR = 120            -- yardas: una recogida a esta distancia del centro es de ese grupo
local ARRIVE, LEAVE = 40, 100       -- llegar a un grupo y salir de él sin recoger nada lo marca vacío
local MARK_KEEP = 7200      -- s que se recuerda una recogida
local TICK = 2

local last = {}             -- [mapa] = { [grupo] = hora de la última recogida o del último «vacío» }
local chain, chainMap = {}, nil
local inside                -- { map, i, t, picked }: grupo al que has llegado

local function db()
    OroborosDB.ruta = OroborosDB.ruta or {}
    local d = OroborosDB.ruta
    d.marks = d.marks or {}
    d.speed = d.speed or {}
    return d
end

function Ruta.Map(map)
    local f = OroborosFarmeo
    return f and f.ruta and map and f.ruta[map] or nil
end

-- ¿Le sirve el grupo a este personaje? Los de hierbas o minerales, solo si tiene la profesión
function Ruta.Usable(g)
    if not g.p then return true end
    local c = OroborosFarmeo and OroborosFarmeo.chars and OroborosFarmeo.chars[ns.CharKey()]
    if not c or not c.gather then return true end
    return c.gather[g.p] ~= nil
end

function Ruta.Yards(r, x1, y1, x2, y2)
    local dx, dy = (x1 - x2) * r.w, (y1 - y2) * r.h
    return math.sqrt(dx * dx + dy * dy)
end

-- Grupo más cercano a un punto del mapa: índice y yardas
function Ruta.Nearest(map, x, y)
    local r = Ruta.Map(map)
    if not r then return nil end
    local best, bd
    for i, g in ipairs(r.g) do
        local d = Ruta.Yards(r, x, y, g.x, g.y)
        if not bd or d < bd then best, bd = i, d end
    end
    return best, bd
end

local function setLast(map, x, y, t)
    local i, d = Ruta.Nearest(map, x, y)
    if not i or d > NEAR then return nil end
    last[map] = last[map] or {}
    if t > (last[map][i] or 0) then last[map][i] = t end
    return i
end

-- Apunta que el grupo de ese punto se ha recogido (o estaba vacío) a la hora t
function Ruta.Mark(map, x, y, t, empty)
    local d, now = db(), time()
    local marks = d.marks
    while marks[1] and (marks[1].t or 0) < now - MARK_KEEP do table.remove(marks, 1) end
    marks[#marks + 1] = { m = map, x = x, y = y, t = t, e = empty and true or nil }
    return setLast(map, x, y, t)
end

-- Tras cargar (o al cambiar Farmeo.lua): las horas de cada grupo salen de las marcas guardadas
function Ruta.Rebuild()
    last = {}
    if not OroborosDB then return end
    for _, m in ipairs(db().marks) do setLast(m.m, m.x, m.y, m.t) end
end

function Ruta.Last(map, i) return last[map] and last[map][i] or nil end

-- Lo probable que es que el grupo esté a la hora `at`: sube con el tiempo hasta su reaparición
function Ruta.Prob(lastT, respawn, at)
    if not lastT then return UNSEEN end
    local p = (at - lastT) / math.max(1, respawn or 600)
    if p < 0 then return 0 elseif p > 1 then return 1 end
    return p
end

-- Velocidad montado: la última que se te ha visto (montura normal o épica); si no, la normal
function Ruta.Speed()
    return OroborosDB and db().speed[ns.CharKey()] or MOUNT
end

function Ruta.Learn()
    if not (IsMounted and GetUnitSpeed and IsMounted()) then return end
    if UnitOnTaxi and UnitOnTaxi("player") then return end
    local s = GetUnitSpeed("player")
    if type(s) ~= "number" or (issecretvalue and issecretvalue(s)) then return end
    if s > FOOT * 1.2 and s <= SPEED_MAX then db().speed[ns.CharKey()] = math.floor(s * 10 + 0.5) / 10 end
end

-- Segundos de viaje: a pie, o montando (con lo que cuesta montar), lo que sea más rápido
function Ruta.Travel(yards)
    local foot, ride = yards / FOOT, MOUNT_CAST + yards / Ruta.Speed()
    return foot < ride and foot or ride
end

-- Las n paradas siguientes desde (x, y): cada vez, el grupo con más valor esperado por segundo de viaje y de parada.
-- Devuelve { { i = grupo, eta = segundos desde ahora, p = probabilidad al llegar } }.
function Ruta.Next(map, x, y, now, n)
    local r = Ruta.Map(map)
    local out = {}
    if not r then return out end
    local used, px, py, t = {}, x, y, now
    local lasts = last[map] or {}
    for _ = 1, n or CHAIN do
        local best, bs, beta, bp
        for i, g in ipairs(r.g) do
            if not used[i] and Ruta.Usable(g) then
                local eta = Ruta.Travel(Ruta.Yards(r, px, py, g.x, g.y))
                local p = Ruta.Prob(lasts[i], g.r, t + eta)
                local s = (g.v or 0) * p / (eta + (HANDLE[g.k] or HANDLE.n))
                if s > 0 and (not bs or s > bs) then best, bs, beta, bp = i, s, eta, p end
            end
        end
        if not best then break end
        used[best] = true
        local g = r.g[best]
        out[#out + 1] = { i = best, eta = t + beta - now, p = bp }
        px, py, t = g.x, g.y, t + beta + (HANDLE[g.k] or HANDLE.n)
    end
    return out
end

----------------------------------------------------------------------
-- Lo que pasa en el juego: recogidas, vacíos y el repaso cada pocos segundos
----------------------------------------------------------------------
function Ruta.OnPick(p)
    if not OroborosDB or not p or not p.m then return end
    local i = Ruta.Mark(p.m, p.x, p.y, p.t)
    if inside and i and inside.map == p.m and inside.i == i then inside.picked = true end
    if db().on then Ruta.Tick(true) end
end

-- /oro ruta vacio: el grupo donde estás no tiene nada (se lo ha llevado otro)
function Ruta.Empty()
    local map, x, y = ns.Farm.Position()
    if not map then ns.Print("Ruta: el juego no da tu posición ahora.") return end
    local i = Ruta.Mark(map, x, y, time(), true)
    if i then
        if inside and inside.map == map and inside.i == i then inside.picked = true end
        ns.Print(("Ruta: grupo %d marcado como vacío."):format(i))
        Ruta.Tick(true)
    else
        ns.Print("Ruta: no hay ningún grupo cerca de donde estás.")
    end
    return i
end

-- Llegar al centro de un grupo y marcharse sin recoger nada lo da por vacío, sin tener que tocar nada
local function arrivals(map, x, y, now)
    local r = Ruta.Map(map)
    if inside and (inside.map ~= map or not r or not r.g[inside.i]) then inside = nil end
    if inside then
        local g = r.g[inside.i]
        if Ruta.Yards(r, x, y, g.x, g.y) > LEAVE then
            if not inside.picked then Ruta.Mark(map, g.x, g.y, now, true) end
            inside = nil
        end
    end
    if not inside and r then
        local i, d = Ruta.Nearest(map, x, y)
        if i and d <= ARRIVE then inside = { map = map, i = i, t = now } end
    end
end

function Ruta.Tick(force)
    if not OroborosDB or not db().on then return end
    if ns.Farm.InInstance() then chain, chainMap = {}, nil; Ruta.Draw() return end
    Ruta.Learn()
    local map, x, y = ns.Farm.Position()
    if not map then return end
    local now = time()
    if not force then arrivals(map, x, y, now) end
    chain, chainMap = Ruta.Next(map, x, y, now, CHAIN), map
    Ruta.pos = { map = map, x = x, y = y }
    Ruta.Draw()
end

function Ruta.Chain() return chain, chainMap end
function Ruta.Inside() return inside end

----------------------------------------------------------------------
-- Dibujo: aviso en pantalla, mapa grande y minimapa. Por validar en el juego.
----------------------------------------------------------------------
local GOLD, GREY, GREEN = { 1, 0.82, 0 }, { 0.62, 0.62, 0.62 }, { 0.2, 1, 0.2 }
local DOT = "Interface\\CHARACTERFRAME\\TempPortraitAlphaMaskSmall"     -- un círculo blanco: se tiñe
local hud, overlay, mini, miniAt, ticker
local pool = { tex = {}, txt = {}, line = {} }
local used = { tex = 0, txt = 0, line = 0 }

local function clock(secs)
    if secs < 60 then return ("%ds"):format(math.max(0, secs)) end
    return ("%dm"):format(math.floor(secs / 60 + 0.5))
end

local function names(g)
    local out = {}
    for _, id in ipairs(g.it or {}) do out[#out + 1] = ns.DB.ItemName(id) end
    if #out == 0 then return g.k == "k" and "criaturas" or "nodos" end
    return table.concat(out, ", ")
end

-- Texto del aviso: la siguiente parada y lo que viene detrás
function Ruta.Summary()
    local r = Ruta.Map(chainMap)
    if not r then return "Sin ruta para este mapa todavía.", "" end
    local c = chain[1]
    if not c then return "Nada que valga la pena ahora mismo.", "" end
    local g = r.g[c.i]
    local p = Ruta.pos
    local yards = p and Ruta.Yards(r, p.x, p.y, g.x, g.y) or 0
    local line1 = ("%d. %s"):format(c.i, names(g))
    local line2 = ("%d yd · %s · %d %%%s"):format(yards, clock(c.eta), math.floor(c.p * 100 + 0.5),
        g.o == "gm" and " · sin datos tuyos" or "")
    return line1, line2
end

local function buildHud()
    hud = CreateFrame("Frame", "OroborosRutaHUD", UIParent, BackdropTemplateMixin and "BackdropTemplate" or nil)
    hud:SetSize(250, 46)
    hud:SetPoint("TOP", UIParent, "TOP", 0, -120)
    hud:SetMovable(true); hud:EnableMouse(true); hud:RegisterForDrag("LeftButton")
    hud:SetScript("OnDragStart", hud.StartMoving)
    hud:SetScript("OnDragStop", hud.StopMovingOrSizing)
    if hud.SetBackdrop then
        hud:SetBackdrop({ bgFile = "Interface\\Buttons\\WHITE8X8" })
        hud:SetBackdropColor(0, 0, 0, 0.55)
    end
    hud.l1 = hud:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
    hud.l1:SetPoint("TOPLEFT", 8, -7); hud.l1:SetWidth(180); hud.l1:SetJustifyH("LEFT"); hud.l1:SetWordWrap(false)
    hud.l2 = hud:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    hud.l2:SetPoint("TOPLEFT", 8, -24); hud.l2:SetWidth(180); hud.l2:SetJustifyH("LEFT"); hud.l2:SetWordWrap(false)
    local b = CreateFrame("Button", nil, hud, "UIPanelButtonTemplate")
    b:SetSize(52, 22); b:SetPoint("RIGHT", -6, 0); b:SetText("Vacío")
    b:SetScript("OnClick", function() Ruta.Empty() end)
end

local function get(kind, make)
    used[kind] = used[kind] + 1
    local o = pool[kind][used[kind]]
    if not o then o = make(); pool[kind][used[kind]] = o end
    o:Show()
    return o
end

local function dot(cw, ch, g, size, c, alpha)
    local t = get("tex", function() return overlay:CreateTexture(nil, "ARTWORK") end)
    t:SetTexture(DOT)
    t:SetVertexColor(c[1], c[2], c[3], alpha or 1)
    t:SetSize(size, size)
    t:ClearAllPoints()
    t:SetPoint("CENTER", overlay, "TOPLEFT", g.x * cw, -g.y * ch)
    return t
end

local function line(cw, ch, a, b, thick, c, alpha)
    local l = get("line", function() return overlay:CreateLine(nil, "BACKGROUND") end)
    l:SetColorTexture(c[1], c[2], c[3], alpha)
    l:SetThickness(thick)
    l:SetStartPoint("TOPLEFT", overlay, a.x * cw, -a.y * ch)
    l:SetEndPoint("TOPLEFT", overlay, b.x * cw, -b.y * ch)
end

-- El mapa grande: cada grupo con el tiempo que le queda, la vuelta base y las paradas siguientes
local function drawMap()
    if not (WorldMapFrame and WorldMapFrame.IsShown and WorldMapFrame:IsShown() and WorldMapFrame.GetMapID) then return end
    local canvas = WorldMapFrame.GetCanvas and WorldMapFrame:GetCanvas()
    if not canvas then return end
    if not overlay then
        overlay = CreateFrame("Frame", nil, canvas)
        overlay:SetAllPoints(canvas)
        overlay:SetFrameLevel((canvas:GetFrameLevel() or 1) + 3000)
    end
    for kind, list in pairs(pool) do
        for i = 1, #list do list[i]:Hide() end
        used[kind] = 0
    end
    local map = WorldMapFrame:GetMapID()
    local r = OroborosDB and db().on and Ruta.Map(map)
    if not r then overlay:Hide() return end
    overlay:Show()
    local cw, ch = canvas:GetWidth() or 0, canvas:GetHeight() or 0
    if cw <= 0 or ch <= 0 then return end
    local unit = cw / 1000      -- los tamaños van con el lienzo, que mide unas 1.000 unidades de ancho
    local now, lasts = time(), last[map] or {}
    if overlay.CreateLine then
        local loop = {}
        for k = 1, #r.ord do
            local g = r.g[r.ord[k]]
            if g and Ruta.Usable(g) then loop[#loop + 1] = g end
        end
        for k = 1, #loop do
            if #loop > 1 then line(cw, ch, loop[k], loop[k % #loop + 1], 1.2 * unit, { 1, 1, 1 }, 0.22) end
        end
        if chainMap == map and Ruta.pos and Ruta.pos.map == map then
            local prev = Ruta.pos
            for _, c in ipairs(chain) do
                local g = r.g[c.i]
                line(cw, ch, prev, g, 3 * unit, GOLD, 0.9)
                prev = g
            end
        end
    end
    local order = {}
    if chainMap == map then for n, c in ipairs(chain) do order[c.i] = n end end
    for i, g in ipairs(r.g) do if Ruta.Usable(g) then
        local rem = lasts[i] and (lasts[i] + g.r - now) or nil
        local ready = rem and rem <= 0
        if ready or order[i] == 1 then dot(cw, ch, g, 15 * unit, GREEN) end
        dot(cw, ch, g, 10 * unit, g.o == "gm" and GREY or GOLD)
        local label = order[i] and tostring(order[i]) or ""
        if rem and rem > 0 then label = label .. (label ~= "" and " " or "") .. (g.s == 1 and "~" or "") .. clock(rem) end
        if label ~= "" then
            local f = get("txt", function() return overlay:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall") end)
            f:SetText(label)
            f:ClearAllPoints()
            f:SetPoint("TOP", overlay, "TOPLEFT", g.x * cw, -g.y * ch - 7 * unit)
        end
    end end
end

-- El minimapa: una marca en la siguiente parada, que se queda en el borde si está lejos (biblioteca de GatherMate2)
local function drawMini()
    local Pins = LibStub and LibStub("HereBeDragons-Pins-2.0", true)
    if not Pins then return end
    local r, c = Ruta.Map(chainMap), chain[1]
    local on = OroborosDB and db().on and r and c
    local key = on and (chainMap .. ":" .. c.i) or nil
    if key == miniAt then return end
    miniAt = key
    if mini then Pins:RemoveMinimapIcon(Ruta, mini) end
    if not on then return end
    if not mini then
        mini = CreateFrame("Frame", nil, Minimap)
        mini:SetSize(14, 14)
        mini.t = mini:CreateTexture(nil, "OVERLAY")
        mini.t:SetAllPoints()
        mini.t:SetTexture(DOT)
        mini.t:SetVertexColor(GREEN[1], GREEN[2], GREEN[3])
    end
    local g = r.g[c.i]
    Pins:AddMinimapIconMap(Ruta, mini, chainMap, g.x, g.y, true, true)
end

Ruta._drawMap, Ruta._drawMini = drawMap, drawMini     -- para las pruebas: sin pcall, los errores se ven

function Ruta.Draw()
    local on = OroborosDB and db().on
    if on and not hud then pcall(buildHud) end
    if hud and hud.l2 then
        if on then
            local l1, l2 = Ruta.Summary()
            hud.l1:SetText(l1); hud.l2:SetText(l2)
            hud:Show()
        else
            hud:Hide()
        end
    end
    pcall(drawMap)
    pcall(drawMini)
end

local function start()
    if ticker then ticker:Show() return end
    ticker = CreateFrame("Frame")
    local acc = 0
    ticker:SetScript("OnUpdate", function(_, elapsed)
        acc = acc + (elapsed or 0)
        if acc >= TICK then acc = 0; Ruta.Tick() end
    end)
end

function Ruta.Toggle(on)
    local d = db()
    if on == nil then on = not d.on end
    d.on = on and true or false
    if d.on then
        Ruta.Rebuild()
        start()
        local map = ns.Farm.Position()
        local r = Ruta.Map(map)
        if r then
            local n, own = 0, 0
            for _, g in ipairs(r.g) do
                if Ruta.Usable(g) then
                    n = n + 1
                    if g.o ~= "gm" then own = own + 1 end
                end
            end
            ns.Print(("Ruta encendida: %d grupos en este mapa, %d con datos tuyos. Montado vas a %.1f yd/s.")
                :format(n, own, Ruta.Speed()))
        else
            ns.Print("Ruta encendida. Todavía no hay grupos para este mapa: recoge aquí y pasa el vigilante.")
        end
        Ruta.Tick(true)
    else
        if ticker then ticker:Hide() end
        chain, chainMap, inside = {}, nil, nil
        Ruta.Draw()
        ns.Print("Ruta apagada.")
    end
end

function Ruta.Command(rest)
    rest = (rest or ""):lower()
    if rest == "vacio" or rest == "vacío" then Ruta.Empty()
    elseif rest == "" then Ruta.Toggle()
    else ns.Print("uso: /oro ruta (enciende o apaga) · /oro ruta vacio (el grupo donde estás no tiene nada)") end
end

ns.On("PLAYER_ENTERING_WORLD", function()
    if OroborosDB and db().on then Ruta.Rebuild(); start(); Ruta.Tick(true) end
end)
if hooksecurefunc and WorldMapFrame and WorldMapFrame.OnMapChanged then
    hooksecurefunc(WorldMapFrame, "OnMapChanged", function() pcall(drawMap) end)
end
