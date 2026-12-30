-- Oroboros: la ruta en el mapa grande. Solo pinta: lo que hay que saber de cada parada lo da Ruta.lua.
-- Pocas letras y todo algo transparente, para que se vea el mapa de debajo: cada parada es un punto del color de
-- su estado con un borde oscuro fino, con su número de orden dentro si está entre las siguientes, y debajo la cuenta
-- atrás como en un reloj («3:01»; «<3:01» si ya puede haber salido) sobre una pastilla oscura. El resto sale al
-- pasar el ratón por el punto.
--   verde: lista · ámbar: reaparece en menos de dos minutos · gris: le falta · rojo: expoliada · dorado: aún no
--   has pasado · gris oscuro: sin datos tuyos · cuadros: la línea de meta · estrella: la parada dorada
-- OroborosDB.ruta: mapMode = "todo" (por defecto) o "vuelta" (solo la línea de la vuelta y los puntos),
--   mapCount = false quita la cuenta atrás, mapAlpha = su transparencia (0,3 a 1), mapShapes = círculos y sitios de
--   todas las paradas y no solo de la siguiente.
local _, ns = ...
local Ruta = ns.Ruta
local S = ns.Style
local SEM = S.Sem

local GOLD = { 1, 0.82, 0 }
local LAP_C, LAP_HEAD = SEM.lap, 13         -- color del borde de la pista y yardas de sus flechas de sentido
local WHITE = { 1, 1, 1 }
local DOT = "Interface\\CHARACTERFRAME\\TempPortraitAlphaMaskSmall"     -- un círculo blanco: se tiñe
local STAR = "Interface\\Cooldown\\star4"
local SOON = 120                            -- s: «reaparece pronto»
local ALPHA = 0.7                           -- transparencia de la cuenta atrás si no se ha elegido otra
-- El aspecto, junto: transparencias y gruesos (en unidades del lienzo) de cada cosa
local LOOK = {
    -- La vuelta, como el plano de un circuito: una banda de asfalto oscuro con un borde fino del color de la vuelta,
    -- flechas blancas de sentido encima y, por lo siguiente, la trazada en dorado. Grueso y transparencia de cada una.
    kerb = { 5.2, 0.55 }, road = { 3.6, 0.6 }, head = { 1.1, 0.85 }, nextLine = { 1.5, 0.9 },
    asphalt = { 0.09, 0.10, 0.13 },
    flagCell = 2.4, flagCols = 6,               -- la línea de meta: dos filas de cuadros, de lado a lado de la pista
    zone = { 1, 0.3 },                                                      -- el círculo de una zona
    dot = 0.85, idle = 0.7, done = 0.3,         -- un punto: de las siguientes, de las demás y de las ya hechas
    rim = 0.55,                                 -- el borde oscuro de un punto
    big = 15, small = 8, rimPx = 2.5,           -- tamaños de los puntos y lo que asoma el borde
    num = 10, count = 10,                       -- tamaño de letra del orden y de la cuenta atrás
    pill = 0.45,                                -- la pastilla de detrás de la cuenta atrás (por su transparencia)
}
Ruta.mapLook = LOOK

local overlay
local pool = { tex = {}, txt = {}, line = {}, hit = {} }
local used = { tex = 0, txt = 0, line = 0, hit = 0 }

local function db() return Ruta.DB() end

local function get(kind, make)
    used[kind] = used[kind] + 1
    local o = pool[kind][used[kind]]
    if not o then o = make(); pool[kind][used[kind]] = o end
    o:Show()
    return o
end

local function dot(cw, ch, g, size, c, alpha, tex, level)
    local t = get("tex", function() return overlay:CreateTexture(nil, "ARTWORK") end)
    if t.SetDrawLayer then t:SetDrawLayer("ARTWORK", level or 0) end
    t:SetTexture(tex or DOT)
    t:SetVertexColor(c[1], c[2], c[3], alpha or 1)
    t:SetSize(size, size)
    t:ClearAllPoints()
    t:SetPoint("CENTER", overlay, "TOPLEFT", g.x * cw, -g.y * ch)
    return t
end

local function line(cw, ch, a, b, thick, c, alpha, level)
    local l = get("line", function() return overlay:CreateLine(nil, "BACKGROUND") end)
    if l.SetDrawLayer then l:SetDrawLayer("BACKGROUND", level or 3) end
    l:SetColorTexture(c[1], c[2], c[3], alpha)
    l:SetThickness(thick)
    l:SetStartPoint("TOPLEFT", overlay, a.x * cw, -a.y * ch)
    l:SetEndPoint("TOPLEFT", overlay, b.x * cw, -b.y * ch)
end

-- Qué se pinta: "todo" o "vuelta"
function Ruta.MapMode(set)
    local d = db()
    if set ~= nil then
        d.mapMode = set == "vuelta" and "vuelta" or nil
        pcall(Ruta._drawMap)
    end
    return d.mapMode or "todo"
end

local LEGEND = {
    "Pista oscura con borde azul: la vuelta. Flechas blancas: su sentido.",
    "Línea dorada: la trazada hasta las siguientes paradas.",
    "Con salida puesta, el borde va por sectores: rojo, azul y amarillo.",
    "Contorno blanco: la zona de carrera (botón del mapa, a la derecha).",
    "Punto verde: lista. Ámbar: reaparece en menos de 2 minutos.",
    "Gris: le falta. Rojo: te la quitaron. Dorado: aún no has pasado.",
    "El número de dentro es el orden de las siguientes paradas.",
    "Debajo, lo que falta para que salga: 3:01. Con «<», ya puede haber salido.",
    "Cuadros blancos y negros: la línea de meta. Estrella: la parada dorada.",
    "Pasa el ratón por un punto para ver el detalle.",
}

-- Los botones del mapa grande: fuera del lienzo, para que no cambien de tamaño al acercar el mapa
local mapBtn, helpBtn, zoneBtn, capture
-- El borde de la pista, por sectores (los tres tercios del circuito desde la salida), como en un plano de carreras
local SECTOR_C = { { 1.00, 0.36, 0.36 }, { 0.35, 0.80, 1.00 }, { 1.00, 0.85, 0.30 } }
Ruta.mapSectorColors = SECTOR_C

-- Dónde está el ratón sobre el mapa, de 0 a 1 (x al este, y al sur)
local function cursorOnMap(canvas)
    local sc = WorldMapFrame and WorldMapFrame.ScrollContainer
    if sc and sc.GetNormalizedCursorPosition then
        local ok, x, y = pcall(sc.GetNormalizedCursorPosition, sc)
        if ok and type(x) == "number" and type(y) == "number" then return x, y end
    end
    if not (GetCursorPosition and canvas and canvas.GetLeft) then return nil end
    local cx, cy = GetCursorPosition()
    local s, l, t, w, h = canvas:GetEffectiveScale(), canvas:GetLeft(), canvas:GetTop(), canvas:GetWidth(), canvas:GetHeight()
    if not (type(s) == "number" and type(l) == "number" and type(t) == "number" and type(w) == "number" and type(h) == "number") or w <= 0 or h <= 0 then return nil end
    return (cx / s - l) / w, (t - cy / s) / h
end
local function mapButton()
    if not mapBtn then
        local host = WorldMapFrame.ScrollContainer or WorldMapFrame
        mapBtn = CreateFrame("Button", "OroborosRutaMapa", host)
        mapBtn:SetSize(28, 28)
        mapBtn:SetPoint("BOTTOMLEFT", host, "BOTTOMLEFT", 10, 10)
        mapBtn:SetFrameStrata("HIGH")
        mapBtn.tex = mapBtn:CreateTexture(nil, "ARTWORK")
        mapBtn.tex:SetAllPoints(mapBtn)
        mapBtn.tex:SetTexture("Interface\\Icons\\Trade_Herbalism")
        if mapBtn.RegisterForClicks then mapBtn:RegisterForClicks("LeftButtonUp", "RightButtonUp") end
        mapBtn:SetScript("OnClick", function(_, button)
            if button == "RightButton" then Ruta.MapMode(Ruta.MapMode() == "todo" and "vuelta" or "todo")
            else Ruta.MapToggle() end
        end)
        mapBtn:SetScript("OnEnter", function(self)
            if not GameTooltip then return end
            GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
            GameTooltip:AddLine("Ruta de Oroboros en el mapa")
            GameTooltip:AddLine(Ruta.MapShown() and "Clic: quitarla del mapa." or "Clic: pintarla en el mapa.", 1, 1, 1)
            GameTooltip:AddLine(Ruta.MapMode() == "todo" and "Clic derecho: dejar solo la vuelta." or "Clic derecho: pintarlo todo.", 1, 1, 1)
            GameTooltip:AddLine("Se quita sola a los 30 min sin recoger y vuelve al recoger.", 0.7, 0.7, 0.7)
            GameTooltip:Show()
        end)
        mapBtn:SetScript("OnLeave", function() if GameTooltip then GameTooltip:Hide() end end)
        helpBtn = S.IconButton(host, "Interface\\Icons\\INV_Misc_QuestionMark", 20, "Ruta de Oroboros: qué es cada cosa", LEGEND)
        helpBtn:SetPoint("LEFT", mapBtn, "RIGHT", 4, 0)
        helpBtn:SetFrameStrata("HIGH")
        -- la zona de carrera: dibujarla (un clic por esquina), cerrarla o borrarla
        zoneBtn = S.IconButton(host, "Interface\\Icons\\INV_Misc_Map_01", 20, "Zona de carrera", function()
            local G = ns.GP
            if not G then return {} end
            if G.Drawing() then return { ("Dibujando: llevas %d esquinas."):format(#G.Drawing().pts), "Clic en el mapa: otra esquina.", "Clic aquí o clic derecho en el mapa: cerrarla y guardarla." } end
            local z = G.Zone(WorldMapFrame:GetMapID())
            return { z and "Hay una zona dibujada: el circuito son solo las paradas de dentro." or "Sin zona: el circuito es el mapa entero.",
                "Clic: dibujar una zona nueva (un clic por esquina).", z and "Clic derecho: borrarla." or nil }
        end, function(_, btn)
            local G = ns.GP
            if not G then return end
            local m = WorldMapFrame:GetMapID()
            if G.Drawing() then G.DrawEnd(btn ~= "RightButton")
            elseif btn == "RightButton" then
                if G.ClearZone(m) then ns.Print("Zona de carrera borrada: el circuito vuelve a ser el mapa entero.") end
                pcall(Ruta._drawMap)
            else G.DrawStart(m) end
        end)
        if zoneBtn.RegisterForClicks then zoneBtn:RegisterForClicks("LeftButtonUp", "RightButtonUp") end
        zoneBtn:SetPoint("LEFT", helpBtn, "RIGHT", 4, 0)
        zoneBtn:SetFrameStrata("HIGH")
    end
    local on = OroborosDB and db().on
    if on then mapBtn:Show() else mapBtn:Hide() end
    local shown = Ruta.MapShown()
    if on and shown then helpBtn:Show() else helpBtn:Hide() end
    if zoneBtn then
        if on and shown and db().mode ~= "mejor" then zoneBtn:Show() else zoneBtn:Hide() end
        zoneBtn:SetOn(ns.GP and (ns.GP.Drawing() or ns.GP.Zone(WorldMapFrame:GetMapID())) and true or false)
    end
    if mapBtn.tex.SetDesaturated then mapBtn.tex:SetDesaturated(not shown) end
    mapBtn:SetAlpha(shown and 1 or 0.6)
    Ruta.mapBtnOn = on and shown or false
    return mapBtn
end
function Ruta.MapButton() return mapBtn end
Ruta.mapLegend = LEGEND

-- El color de una parada por su estado
local function stateOf(map, i, g, left, robbed, ready, first, now)
    if ready or first then return "ready" end
    if robbed then return "robbed" end
    if left then
        local due = Ruta.Due(map, i)
        return due and due - now <= SOON and "soon" or "far"
    end
    return g.o == "gm" and "ext" or "unknown"
end

-- El mapa grande: cada grupo con su estado, la vuelta entera y las paradas siguientes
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
    pcall(mapButton)
    -- dibujando la zona, un marco encima del mapa recoge los clics: izquierdo, otra esquina; derecho, cerrar
    if ns.GP and ns.GP.Drawing() then
        if not capture then
            capture = CreateFrame("Frame", nil, overlay)
            capture:SetAllPoints(overlay)
            capture:SetFrameLevel((overlay:GetFrameLevel() or 1) + 50)
            capture:EnableMouse(true)
            capture:SetScript("OnMouseUp", function(_, button)
                if button == "RightButton" then ns.GP.DrawEnd(true) return end
                local x, y = cursorOnMap(canvas)
                if x then ns.GP.DrawClick(x, y) end
            end)
        end
        capture:Show()
    elseif capture then capture:Hide() end
    Ruta.mapLabels, Ruta.mapDots, Ruta.mapCounts, Ruta.mapTexts = {}, {}, 0, {}
    local d = OroborosDB and db()
    local r = d and d.on and Ruta.MapShown() and Ruta.Map(map)
    if not r then overlay:Hide() return end
    overlay:Show()
    local cw, ch = canvas:GetWidth() or 0, canvas:GetHeight() or 0
    if cw <= 0 or ch <= 0 then return end
    local unit = cw / 1000      -- los tamaños van con el lienzo, que mide unas 1.000 unidades de ancho
    local now = time()
    local chain, chainMap = Ruta.Chain()
    local lapS = Ruta.LapState()
    local full = Ruta.MapMode() == "todo"
    if overlay.CreateLine then
        -- La vuelta entera, en azul claro y con sus rodeos, con una punta de flecha en cada tramo que dice el
        -- sentido. Solo en modo vuelta: en el modo «mejor» no hay circuito que seguir.
        local loop, c = {}, d.mode ~= "mejor" and Ruta.Circuit(map) or nil
        for _, i in ipairs(c and c.ord or {}) do loop[#loop + 1] = r.g[i] end
        Ruta.mapVia, Ruta.mapLap, Ruta.mapHeads, Ruta.mapSectors = 0, 0, 0, 0   -- rodeos, tramos, puntas y tramos con sector
        -- la zona de carrera: su contorno, fino y blanco; mientras se dibuja, en dorado y con sus esquinas
        local G = ns.GP
        local drawing = G and G.Drawing()
        if drawing and drawing.map ~= map then drawing = nil end
        local zone = drawing or (G and G.Zone(map))
        if zone and not zone.pts then zone = nil end       -- una zona de una sola planta no tiene contorno
        Ruta.mapZone = zone and #zone.pts or 0
        if zone then
            local zc = drawing and GOLD or WHITE
            local n = #zone.pts
            for k = 1, n do
                local a, b = zone.pts[k], zone.pts[k % n + 1]
                if n > 1 and (not drawing or k < n or n > 2) then
                    line(cw, ch, { x = a[1], y = a[2] }, { x = b[1], y = b[2] }, 1.2 * unit, zc, drawing and (k == n and 0.35 or 0.9) or 0.4, 3)
                end
                if drawing then dot(cw, ch, { x = a[1], y = a[2] }, 6 * unit, GOLD, 1, nil, 7) end
            end
        end
        local back = d.dir == -1
        local function head(a, b)                       -- la punta, en mitad del trozo a → b (o b → a del revés)
            if back then a, b = b, a end
            local dx, dy = (b.x - a.x) * r.w, (b.y - a.y) * r.h
            local len = math.sqrt(dx * dx + dy * dy)
            if len < LAP_HEAD * 3 then return false end
            local ux, uy = dx / len, dy / len
            local mx, my = (a.x + b.x) / 2 * r.w + ux * LAP_HEAD / 2, (a.y + b.y) / 2 * r.h + uy * LAP_HEAD / 2
            local tip = { x = mx / r.w, y = my / r.h }
            for _, sgn in ipairs({ 1, -1 }) do
                local wx, wy = mx - ux * LAP_HEAD - uy * LAP_HEAD * 0.6 * sgn, my - uy * LAP_HEAD + ux * LAP_HEAD * 0.6 * sgn
                line(cw, ch, tip, { x = wx / r.w, y = wy / r.h }, LOOK.head[1] * unit, WHITE, LOOK.head[2], 2)
            end
            Ruta.mapHeads = Ruta.mapHeads + 1
            return true
        end
        for k = 1, #loop do
            if #loop > 1 then
                local pts = { loop[k] }
                -- con salida puesta, el borde lleva el color de su sector; el tramo es del sector de donde sale
                local sk = ns.GP and ns.GP.SectorOf(map, c.ord[back and (k % #loop + 1) or k])
                local kerbC = sk and SECTOR_C[sk] or LAP_C
                if sk then Ruta.mapSectors = (Ruta.mapSectors or 0) + 1 end
                for _, q in ipairs(Ruta.Via(map, c.ord[k], c.ord[k % #loop + 1]) or {}) do
                    pts[#pts + 1] = q
                    Ruta.mapVia = Ruta.mapVia + 1
                end
                pts[#pts + 1] = loop[k % #loop + 1]
                local longest, la, lb = 0, nil, nil
                for j = 2, #pts do
                    line(cw, ch, pts[j - 1], pts[j], LOOK.kerb[1] * unit, kerbC, LOOK.kerb[2], 0)       -- el borde
                    line(cw, ch, pts[j - 1], pts[j], LOOK.road[1] * unit, LOOK.asphalt, LOOK.road[2], 1) -- el asfalto
                    if j < #pts then        -- en la esquina de un rodeo, un punto que la redondea
                        dot(cw, ch, pts[j], LOOK.road[1] * unit, LOOK.asphalt, LOOK.road[2], nil, -1)
                    end
                    local yd = Ruta.Yards(r, pts[j - 1].x, pts[j - 1].y, pts[j].x, pts[j].y)
                    if yd > longest then longest, la, lb = yd, pts[j - 1], pts[j] end
                end
                if la then head(la, lb) end             -- una punta por tramo, en su trozo más largo
                Ruta.mapLap = Ruta.mapLap + 1
            end
        end
        -- Lo siguiente, en dorado y más grueso, desde donde estás: también el primer tramo aunque guíe PathLab,
        -- porque la línea de PathLab va derecha y esta es la que sigue la vuelta.
        if chainMap == map and Ruta.pos and Ruta.pos.map == map then
            local prev = Ruta.pos
            for _, c2 in ipairs(chain) do
                local g = r.g[c2.i]
                for _, q in ipairs(c2.path or {}) do
                    line(cw, ch, prev, q, LOOK.nextLine[1] * unit, GOLD, LOOK.nextLine[2], 2)
                    prev = q
                end
                line(cw, ch, prev, g, LOOK.nextLine[1] * unit, GOLD, LOOK.nextLine[2], 2)
                prev = g
            end
        end
    end
    -- Los textos, siempre del mismo tamaño en pantalla aunque acerques el mapa (el lienzo cambia de escala)
    local zoom = tonumber(canvas.GetScale and canvas:GetScale()) or 1
    if zoom <= 0 then zoom = 1 end
    -- Letra estrecha y sin contorno grueso: el contorno hace ilegible un número pequeño. flags = "" o "OUTLINE".
    local function text(str, size, c, anchor, x, y, alpha, flags)
        local f = get("txt", function() return overlay:CreateFontString(nil, "OVERLAY") end)
        if f.SetFont then f:SetFont(S.NUM_FONT, size / zoom, flags or "") end
        if f.SetShadowOffset then f:SetShadowOffset(0, 0) end
        f:SetText(str)
        if f.SetTextColor then f:SetTextColor(c[1], c[2], c[3]) end
        if f.SetAlpha then f:SetAlpha(alpha or 1) end
        f:ClearAllPoints()
        f:SetPoint(anchor, overlay, "TOPLEFT", x, y)
        return f
    end
    local order, etas = {}, {}
    if chainMap == map then for n, c in ipairs(chain) do order[c.i], etas[c.i] = n, c.eta end end
    Ruta.mapSpots = 0
    -- la meta de la vuelta en curso (la parada de salida) y las paradas que ya llevas hechas
    local meta = d.mode ~= "mejor" and Ruta.Meta(map) or nil
    local done = meta and lapS and lapS.seen or {}
    Ruta.mapMeta = meta
    local gold = ns.Carrera and ns.Carrera.Dorada and ns.Carrera.Dorada(map) or nil      -- la parada dorada de la vuelta
    local count = full and d.mapCount ~= false
    local alpha = tonumber(d.mapAlpha) or ALPHA
    for i, g in ipairs(r.g) do if Ruta.Usable(g) then
        local left, robbed, ready = Ruta.Left(map, i, now)
        local state = stateOf(map, i, g, left, robbed, ready, order[i] == 1, now)
        local col = SEM[state]
        -- lo que se sabe de la parada, en palabras: sale al pasar el ratón (y lo miran las pruebas)
        local up, down = nil, nil
        if order[i] then up = ("%dº · llegas en %s"):format(order[i], Ruta.Clock(etas[i])) end
        if i == gold then up = "DORADA" .. (up and " · " .. up or "") end
        if i == meta then up = "META" .. (up and " · " .. up or "")
        elseif done[i] and not order[i] then up = "hecha" end
        if left then down = (robbed and "expoliado · " or "") .. "sale en " .. left
        elseif ready then down = "listo" end
        local kind = g.t == "c" and ("racimo ×%d"):format(g.n or 2) or g.t == "z" and "zona" or g.t == "f" and "fijo" or nil
        if kind then down = kind .. (down and " · " .. down or "") end
        Ruta.mapLabels[i] = { up = up, down = down }
        Ruta.mapDots[i] = state
        -- la forma del grupo (círculo con su radio y un punto por sitio conocido): solo en la siguiente parada,
        -- salvo que se pidan todas
        local shapes = full and (d.mapShapes or order[i] == 1)
        if shapes and (g.t == "z" or g.t == "c") and overlay.CreateLine and (g.rad or 0) > 0 then
            local rx, ry, prevp = g.rad / r.w, g.rad / r.h, nil
            for k = 0, 32 do
                local a = 2 * math.pi * k / 32
                local pt = { x = g.x + math.cos(a) * rx, y = g.y + math.sin(a) * ry }
                if prevp then line(cw, ch, prevp, pt, LOOK.zone[1] * unit, col, LOOK.zone[2]) end
                prevp = pt
            end
        end
        if shapes and (g.t == "c" or g.t == "z") then
            for _, sp in ipairs(g.pts or {}) do
                local ps = ns.RutaNodos and ns.RutaNodos.PointState(map, i, sp[1], sp[2])
                dot(cw, ch, { x = sp[1], y = sp[2] }, 5 * unit, ps == "here" and SEM.ready or ps == "empty" and SEM.far or GOLD,
                    ps == "empty" and 0.45 or 0.8, nil, 1)
                Ruta.mapSpots = Ruta.mapSpots + 1
            end
        end
        local size = order[i] and LOOK.big or LOOK.small
        local faded = done[i] and not order[i]
        local a = faded and LOOK.done or order[i] and LOOK.dot or LOOK.idle
        if i == gold then dot(cw, ch, g, (size + 16) * unit, GOLD, 0.8, STAR, 2) end
        if i == meta then        -- la línea de meta: cuadros blancos y negros, atravesada en la pista
            local c = Ruta.Circuit(map)
            local k = c and c.pos[i]
            local nx = k and r.g[c.ord[k % #c.ord + 1]] or nil
            local via = k and Ruta.Via(map, i, c.ord[k % #c.ord + 1]) or nil
            if via and via[1] then nx = via[1] end
            local ang = 0
            if nx and nx ~= g then ang = math.atan2(-(nx.y - g.y) * r.h, (nx.x - g.x) * r.w) end    -- rumbo de la pista en pantalla
            Ruta.mapFlag = Ruta.Checker(function(px, py, cell, white)
                local t = get("tex", function() return overlay:CreateTexture(nil, "ARTWORK") end)
                if t.SetDrawLayer then t:SetDrawLayer("ARTWORK", 3) end
                t:SetTexture("Interface\\Buttons\\WHITE8X8")
                local w = white and 0.95 or 0.06
                t:SetVertexColor(w, w, w, 0.9)
                t:SetSize(cell, cell)
                if t.SetRotation then t:SetRotation(ang) end
                t:ClearAllPoints()
                t:SetPoint("CENTER", overlay, "TOPLEFT", g.x * cw + px, -g.y * ch + py)
            end, ang, LOOK.flagCell * unit, LOOK.flagCols, (size / 2 + LOOK.rimPx + LOOK.flagCell) * unit)
        end
        dot(cw, ch, g, (size + 2 * LOOK.rimPx) * unit, { 0, 0, 0 }, faded and LOOK.done or LOOK.rim, nil, 4)   -- borde oscuro
        dot(cw, ch, g, size * unit, col, a, nil, 5)
        if order[i] then text(tostring(order[i]), LOOK.num, { 0.05, 0.05, 0.05 }, "CENTER", g.x * cw, -g.y * ch) end
        local cnt = count and left and Ruta.Count(map, i, now) or nil
        if cnt then
            -- la cuenta atrás, sobre una pastilla oscura del tamaño del texto: se lee sin contorno y tapa poco
            local ty = -g.y * ch - (size / 2 + LOOK.rimPx + 1.5) * unit
            local f = text(cnt, LOOK.count, { col[1] * 0.5 + 0.5, col[2] * 0.5 + 0.5, col[3] * 0.5 + 0.5 }, "TOP", g.x * cw, ty - 1 / zoom, alpha)
            local w = f.GetStringWidth and f:GetStringWidth()
            if type(w) ~= "number" or w <= 0 then w = #cnt * LOOK.count * 0.5 / zoom end
            local p = get("tex", function() return overlay:CreateTexture(nil, "ARTWORK") end)
            if p.SetDrawLayer then p:SetDrawLayer("ARTWORK", 6) end
            p:SetTexture("Interface\\Buttons\\WHITE8X8")
            p:SetVertexColor(0, 0, 0, LOOK.pill * alpha)
            p:SetSize(w + 6 / zoom, (LOOK.count + 3) / zoom)
            p:ClearAllPoints()
            p:SetPoint("TOP", overlay, "TOPLEFT", g.x * cw, ty)
            Ruta.mapCounts = Ruta.mapCounts + 1
            Ruta.mapTexts = Ruta.mapTexts or {}
            Ruta.mapTexts[i] = cnt
        end
        -- el detalle, al pasar el ratón por el punto
        local h = get("hit", function()
            local f = CreateFrame("Frame", nil, overlay)
            S.Tip(f, "", function(self) return self.lines end)
            -- que el punto no se coma los clics del mapa (si el cliente lo permite)
            if f.SetPropagateMouseClicks then pcall(f.SetPropagateMouseClicks, f, true) end
            return f
        end)
        h:SetSize(16 * unit, 16 * unit)
        h:ClearAllPoints()
        h:SetPoint("CENTER", overlay, "TOPLEFT", g.x * cw, -g.y * ch)
        h.tipTitle = ("%d. %s"):format(i, Ruta.Names(g))
        h.lines = {}
        if up then h.lines[#h.lines + 1] = up end
        if down then h.lines[#h.lines + 1] = down end
        if g.o == "gm" then h.lines[#h.lines + 1] = "sin datos tuyos" end
    end end
end
Ruta._drawMap = drawMap

-- La ruta del mapa grande se pinta en el momento de abrirlo o de cambiar de mapa, sin esperar al repaso. El mapa
-- puede no existir todavía cuando carga el addon, así que el enganche se intenta cada vez que se enciende la ruta.
local mapHooked
function Ruta.HookMap()
    if mapHooked or not WorldMapFrame then return mapHooked end
    local function now() pcall(drawMap) end
    if WorldMapFrame.HookScript then pcall(WorldMapFrame.HookScript, WorldMapFrame, "OnShow", now); mapHooked = true end
    if hooksecurefunc and WorldMapFrame.OnMapChanged then
        pcall(hooksecurefunc, WorldMapFrame, "OnMapChanged", now); mapHooked = true
    end
    return mapHooked
end
Ruta.HookMap()
