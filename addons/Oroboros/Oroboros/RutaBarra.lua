-- Oroboros: el panel de la ruta (la barra) y su icono. Solo pinta: los datos salen de Ruta.Info (la siguiente
-- parada) y de Carrera.Table (la vuelta en curso frente a las tuyas).
--   · arriba, la parada: número y nombre; debajo, tres datos (yardas, lo que tardas y lo probable que es que haya
--     algo, en verde, ámbar o rojo) y, a su derecha, una insignia por cada cosa que conviene saber (PathLab, rodeo,
--     expoliado, a la vista…), con su explicación al pasar el ratón;
--   · a la derecha, seis botones de icono con su explicación;
--   · abajo, una tabla (Carrera.Table): plantas, oro, tiempo, unidades por planta, paradas y sesión; de cada una,
--     lo de ahora en grande y de color, su diferencia, y tu récord, tu media y tu peor vuelta.
-- El panel y el icono recuerdan dónde los dejaste (OroborosDB.ruta.pos).
local _, ns = ...
local Ruta = ns.Ruta
local S = ns.Style

local W, H, H_TABLE = 540, 66, 84
local PAD = 12                      -- aire a los lados
local TEXT_X = PAD + 42
local TEXT_W = W - TEXT_X - PAD - 4 * 27 - 8        -- lo que queda para el texto entre la flecha y los botones
local GUT = 40                      -- la columna de los nombres de fila de la tabla
local COL_W = (W - 2 * PAD - GUT) / 6
local ROW_Y = { head = 0, now = -11, diff = -30, rec = -42, avg = -54, worst = -66 }
local I = "Interface\\Icons\\"
local TEX = {
    empty = I .. "Spell_ChargeNegative", rev = "Interface\\Buttons\\UI-RefreshButton", watch = I .. "INV_Misc_Spyglass_03",
    board = I .. "INV_Misc_Note_01", gp = I .. "INV_Misc_PocketWatch_01", nodos = I .. "Trade_Herbalism", fold = I .. "Ability_Vanish",
    out = I .. "Spell_ChargePositive", other = I .. "INV_Misc_QuestionMark",
    pathlab = I .. "Ability_Hunter_Pathfinding", rodeo = I .. "Ability_Rogue_Sprint", robbed = I .. "Ability_Stealth",
    nodata = I .. "INV_Misc_QuestionMark", seen = I .. "Spell_Nature_FarSight", caro = I .. "INV_Misc_Coin_01",
    foot = I .. "Ability_Druid_TravelForm", mount = I .. "Ability_Mount_RidingHorse",
    c = I .. "INV_Misc_Herb_07", z = I .. "INV_Misc_Map_01", f = I .. "INV_Misc_Flower_02",
}
Ruta.barTex = TEX
-- las insignias de la segunda línea, en el orden en que salen (de derecha a izquierda), con su explicación
local FLAGS = {
    { "shape", nil, "Forma de la parada" },
    { "pathlab", TEX.pathlab, "PathLab", { "El camino y las yardas son los reales, por el terreno." } },
    { "rodeo", TEX.rodeo, "Con rodeo", { "El tramo rodea una zona por la que no se pasa." } },
    { "robbed", TEX.robbed, "Expoliado", { "La última vez no había nada antes de tiempo: alguien se la llevó." } },
    { "nodata", TEX.nodata, "Sin datos tuyos", { "Este grupo solo viene de GatherMate2: aún no has recogido aquí." } },
    { "seen", TEX.seen, "A la vista", { "El minimapa enseña algo aquí ahora mismo." } },
    { "mode", TEX.foot, "Cómo ir" },
    { "caro", TEX.caro, "Se llevan lo caro", { "Aquí suelen dejar lo barato: cuenta con menos." } },
}
local SHAPE = { c = { "Racimo", "Varias plantas juntas: se recogen todas antes de seguir." },
                z = { "Zona", "La planta sale en varios sitios de la zona." }, f = { "Punto fijo", "Sale siempre en el mismo sitio." } }

local hud, icon, menu

local function db() return Ruta.DB() end

-- Coloca un marco donde lo dejaste, o en su sitio de siempre
local function place(f, key, x, y)
    f:ClearAllPoints()
    local p = OroborosDB and db().pos and db().pos[key]
    if p and p[1] then f:SetPoint(p[1], UIParent, p[1], p[2] or 0, p[3] or 0)
    else f:SetPoint("TOP", UIParent, "TOP", x, y) end
end

local function movable(f, key)
    f:SetMovable(true); f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart", f.StartMoving)
    f:SetScript("OnDragStop", function(self)
        self:StopMovingOrSizing()
        local p, _, _, x, y = self:GetPoint(1)
        if type(p) == "string" and OroborosDB then
            local d = db()
            d.pos = d.pos or {}
            d.pos[key] = { p, x, y }
        end
    end)
end

-- El menú corto del icono y de la barra (clic derecho): lo que más se cambia, sin escribir comandos
local function openMenu(anchor)
    if not menu then
        menu = CreateFrame("Frame", "OroborosRutaMenu", UIParent, "BackdropTemplate")
        menu:SetSize(250, 6 + 8 * 26)
        menu:SetFrameStrata("DIALOG")
        S.Backdrop(menu)
        menu.items = {}
        local defs = {
            { function() return db().mode == "mejor" and "Modo: lo mejor de cada momento" or "Modo: vuelta" end,
              function() Ruta.Command("modo") end },
            -- el circuito de este mapa: cada clic pasa al siguiente (entero, solo una planta, una zona dibujada)
            { function()
                  local map = ns.Farm and ns.Farm.Position()
                  local now = ns.GP and ns.GP.Choice(map)
                  for _, c in ipairs(ns.GP and ns.GP.Choices(map) or {}) do
                      if c[1] == now then return "Circuito: " .. c[2] end
                  end
                  return "Circuito: el mapa entero"
              end,
              function()
                  local o = ns.Opciones and ns.Opciones.Find("circuito")
                  if o then ns.Opciones.Step(o, 1); pcall(Ruta.Draw) end
              end, true },
            { function() return "Dar la vuelta del revés" end, function() Ruta.Reverse() end },
            { function() return "Avisos: " .. tostring(ns.Carrera and ns.Carrera.Cfg("avisos") or "todo") end,
              function() if ns.Carrera then ns.Carrera.Command("avisos") end end },
            { function() return "Apuntar competidor (el seleccionado)" end, function() if ns.RutaCapa then ns.RutaCapa.AddRival("") end end },
            { function() return "Capas de este mapa" end, function() if ns.RutaCapa then ns.RutaCapa.Command("") end end },
            { function() return "Tablón de récords" end, function() if ns.Carrera then ns.Carrera.Toggle() end end },
            { function() return "Opciones" end, function() if ns.Opciones then ns.Opciones.Open() end end },
        }
        for k, def in ipairs(defs) do
            local b = S.Button(menu, "", 242, 24, "neutral")
            b:SetPoint("TOPLEFT", 4, -4 - (k - 1) * 26)
            b.label, b.run, b.stay = def[1], def[2], def[3]
            -- los que van pasando de una opción a otra dejan el menú abierto y cambian su texto
            b:SetScript("OnClick", function(self)
                pcall(self.run)
                if self.stay then self:SetText(self.label()) else menu:Hide() end
            end)
            menu.items[k] = b
        end
        menu:Hide()
        table.insert(UISpecialFrames, "OroborosRutaMenu")
    end
    if menu:IsShown() then menu:Hide() return menu end
    for _, b in ipairs(menu.items) do b:SetText(b.label()) end
    menu:ClearAllPoints()
    menu:SetPoint("TOP", anchor, "BOTTOM", 0, -2)
    menu:Show()
    return menu
end
function Ruta.Menu(anchor) return openMenu(anchor or icon or hud or UIParent) end

local function buildHud()
    hud = CreateFrame("Frame", "OroborosRutaHUD", UIParent, BackdropTemplateMixin and "BackdropTemplate" or nil)
    hud:SetSize(W, H)
    place(hud, "hud", 0, -120)
    hud:EnableMouse(true)
    movable(hud, "hud")
    hud:SetScript("OnMouseUp", function(self, button) if button == "RightButton" then openMenu(self) end end)
    if hud.SetBackdrop then
        hud:SetBackdrop({ bgFile = "Interface\\Buttons\\WHITE8X8" })
        hud:SetBackdropColor(0, 0, 0, 0.55)
    end
    -- la capa y sus competidores, en pequeño, encima del panel (a la derecha); al pasar el ratón, todas las capas
    hud.capa = CreateFrame("Button", nil, hud)
    hud.capa:SetSize(300, 14)
    hud.capa:SetPoint("BOTTOMRIGHT", hud, "TOPRIGHT", -4, 1)
    hud.capa.text = hud.capa:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
    hud.capa.text:SetPoint("RIGHT", 0, 0); hud.capa.text:SetJustifyH("RIGHT")
    hud.capa:SetScript("OnEnter", function(self)
        if not (GameTooltip and ns.RutaCapa) then return end
        GameTooltip:SetOwner(self, "ANCHOR_TOP")
        GameTooltip:SetText("Capas de este mapa")
        for _, l in ipairs(ns.RutaCapa.Text()) do GameTooltip:AddLine(l, 1, 1, 1, true) end
        GameTooltip:Show()
    end)
    hud.capa:SetScript("OnLeave", function() if GameTooltip then GameTooltip:Hide() end end)
    hud.capa:SetScript("OnClick", function() if ns.RutaCapa then ns.RutaCapa.Command("") end end)
    hud.arrow = hud:CreateTexture(nil, "OVERLAY")          -- apunta a la siguiente parada según hacia dónde miras
    hud.arrow:SetTexture("Interface\\Minimap\\MiniMap-QuestArrow")
    hud.arrow:SetSize(36, 36)
    hud.arrow:SetPoint("TOPLEFT", PAD, -15)
    hud.l1 = hud:CreateFontString(nil, "OVERLAY", "GameFontNormal")              -- la parada
    hud.l1:SetPoint("TOPLEFT", TEXT_X, -8); hud.l1:SetWidth(TEXT_W); hud.l1:SetJustifyH("LEFT"); hud.l1:SetWordWrap(false)
    hud.l2 = hud:CreateFontString(nil, "OVERLAY", "GameFontHighlight")           -- yardas, tiempo y probabilidad
    hud.l2:SetPoint("TOPLEFT", TEXT_X, -26); hud.l2:SetWidth(TEXT_W); hud.l2:SetJustifyH("LEFT"); hud.l2:SetWordWrap(false)
    hud.l3 = hud:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")        -- el ritmo de la sesión
    hud.l3:SetPoint("TOPLEFT", TEXT_X, -45); hud.l3:SetWidth(TEXT_W); hud.l3:SetJustifyH("LEFT"); hud.l3:SetWordWrap(false)
    -- las insignias de la segunda línea
    hud.flags = {}
    for _, fl in ipairs(FLAGS) do
        local b = S.IconButton(hud, fl[2] or TEX.c, 15, fl[3], fl[4])
        b:Hide()
        hud.flags[fl[1]] = b
    end
    -- los botones: dos filas de tres iconos, a la derecha
    local function button(key, col, row, title, lines, fn)
        local b = S.IconButton(hud, TEX[key], 24, title, lines, fn)
        b:SetPoint("TOPRIGHT", -PAD - (3 - col) * 27, -7 - (row - 1) * 27)
        return b
    end
    -- el gran premio: empezar y parar (a la izquierda de los demás)
    hud.gp = button("gp", 0, 1, "Gran premio", function()
        local g = ns.GP and ns.GP.Current()
        if g then return { ns.GP.Line() or "", "Clic: cómo va. Clic derecho: pararlo." } end
        return { "Fuera de un gran premio vas libre: nada cuenta.",
            ("Clic: abrir uno de %d vueltas en este circuito."):format(OroborosDB and OroborosDB.gpLaps or 3),
            "Clic derecho: cambiar las vueltas (3, 5, 7, 10).", "La salida es fija; hasta llegar a ella, calentamiento." }
    end, function(_, btn)
        if not ns.GP then return end
        local g = ns.GP.Current()
        if btn == "RightButton" then
            if g then ns.GP.Stop() else
                local n = OroborosDB.gpLaps or 3
                n = n < 5 and 5 or n < 7 and 7 or n < 10 and 10 or 3
                OroborosDB.gpLaps = n
                ns.Print(("Gran premio: el próximo será de %d vueltas."):format(n))
            end
        elseif g then ns.GP.Command("") else ns.GP.Start() end
        pcall(Ruta.Draw)
    end)
    if hud.gp.RegisterForClicks then hud.gp:RegisterForClicks("LeftButtonUp", "RightButtonUp") end
    hud.empty = button("empty", 1, 1, "Vacío", { "Aquí no hay nada: apunta la parada como vacía y pasa a la siguiente." }, function() Ruta.Empty() end)
    hud.rev = button("rev", 2, 1, "Revés", { "Da la vuelta en el otro sentido." }, function() Ruta.Reverse() end)
    hud.watch = button("watch", 3, 1, "Observar", { "Quédate quieto y apunta cuándo reaparece lo que tienes a la vista." }, function() ns.RutaNodos.Watch() end)
    hud.board = button("board", 1, 2, "Tablón de récords", { "Tus marcas en este circuito y la última vuelta, parada a parada." },
        function() if ns.Carrera then ns.Carrera.Toggle() end end)
    hud.nodos = button("nodos", 2, 2, "Ruta", { "Enciende o apaga la ruta. Los destellos no se tocan." }, function() ns.Nodos.Toggle() end)
    hud.fold = button("fold", 3, 2, "Cerrar el panel", { "Queda el icono. Cerrado no se lee el minimapa ni se pinta nada.", "Clic derecho en la barra: menú." },
        function() Ruta.Fold(true) end)
    -- modo observación: lo que el addon no puede ver se apunta con estos dos (ocupan el sitio de «Vacío» y «Revés»)
    hud.wOut = button("out", 1, 1, "Ha salido", { "Acaba de reaparecer la planta que estabas mirando." }, function() ns.RutaNodos.Manual("a") end)
    hud.wOther = button("other", 2, 1, "Otro", { "Se la ha llevado otro jugador." }, function() ns.RutaNodos.Manual("o") end)
    hud.wOut:Hide(); hud.wOther:Hide()
    -- la tabla: esta vuelta frente a tus vueltas en este circuito (Carrera.Table). Una columna por magnitud y,
    -- de arriba abajo, lo de ahora (grande, de color), su diferencia, el récord, la media y la peor.
    hud.tab = CreateFrame("Frame", nil, hud)
    hud.tab:SetSize(W - 2 * PAD, H_TABLE - 4)
    hud.tab:SetPoint("TOPLEFT", PAD, -H - 4)
    local function cell(role, x, y, w, just)
        local fs = S.Text(hud.tab, role)
        fs:SetPoint("TOPLEFT", x, y); fs:SetWidth(w); fs:SetJustifyH(just)
        if fs.SetWordWrap then fs:SetWordWrap(false) end
        return fs
    end
    hud.rows = {}
    for _, r in ipairs({ { "now", "vuelta", -15 }, { "rec", "récord" }, { "avg", "media" }, { "worst", "peor" } }) do
        hud.rows[r[1]] = cell("muted", 0, r[3] or ROW_Y[r[1]], GUT, "LEFT")
        hud.rows[r[1]]:SetText(r[2])
    end
    hud.cols = {}
    for k = 1, 6 do
        local x = GUT + (k - 1) * COL_W
        local c = { head = cell("muted", x, ROW_Y.head, COL_W, "CENTER"), now = cell("mid", x, ROW_Y.now, COL_W, "CENTER"),
                    diff = cell("label", x, ROW_Y.diff, COL_W, "CENTER"), rec = cell("small", x, ROW_Y.rec, COL_W, "CENTER"),
                    avg = cell("small", x, ROW_Y.avg, COL_W, "CENTER"), worst = cell("small", x, ROW_Y.worst, COL_W, "CENTER") }
        S.Color(c.rec, "accent"); S.Color(c.worst, "label")
        hud.cols[k] = c
    end
    S.Tip(hud.tab, "Esta vuelta frente a las tuyas", function()
        local lines = { "Arriba, lo que llevas y cuánto vas sobre o bajo tu marca a la misma altura.",
                        "Debajo: tu récord, tu media y tu peor vuelta entera en este circuito." }
        if Ruta.hudRace then lines[#lines + 1] = Ruta.hudRace end
        return lines
    end)
    hud.tab:Hide()
    hud.rule = hud:CreateTexture(nil, "ARTWORK")            -- una raya fina sobre los números grandes
    hud.rule:SetColorTexture(1, 1, 1, 0.08); hud.rule:SetSize(W - 2 * PAD, 1)
    hud.rule:Hide()
end

-- Con el panel cerrado queda un icono; un clic lo abre (y enciende la ruta), el derecho abre el menú. Se arrastra.
local function buildIcon()
    icon = CreateFrame("Button", "OroborosRutaIcono", UIParent)
    icon:SetSize(30, 30)
    place(icon, "icon", 0, -120)
    movable(icon, "icon")
    if icon.RegisterForClicks then icon:RegisterForClicks("LeftButtonUp", "RightButtonUp") end
    local t = icon:CreateTexture(nil, "ARTWORK")
    t:SetAllPoints(icon)
    t:SetTexture("Interface\\Icons\\Trade_Herbalism")
    icon.tex = t
    icon:SetScript("OnClick", function(self, button)
        if button == "RightButton" then openMenu(self) else Ruta.Unfold() end
    end)
    icon:SetScript("OnEnter", function(self)
        if not GameTooltip then return end
        GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
        GameTooltip:SetText("Oroboros: ruta de nodos")
        GameTooltip:AddLine("Clic: abrir el panel y encender la ruta. Cerrado no lee el minimapa ni pinta nada.", 1, 1, 1)
        GameTooltip:AddLine("Clic derecho: menú. Arrastrar: mover. /oro nodos boton lo quita.", 0.7, 0.7, 0.7)
        GameTooltip:Show()
    end)
    icon:SetScript("OnLeave", function() if GameTooltip then GameTooltip:Hide() end end)
end
function Ruta.Icon() return icon end

-- La barra, hecha si hace falta (Nodos.lua pinta su botón en ella)
function Ruta.Hud()
    if not hud and OroborosDB then pcall(buildHud) end
    return hud
end

-- La flecha se mueve más a menudo que el resto: al girarte tiene que seguirte
function Ruta.Arrow()
    if not (hud and hud.arrow and hud.IsShown and hud:IsShown()) then return nil end
    if not (OroborosDB and db().on) then hud.arrow:Hide() return nil end
    local chain, chainMap = Ruta.Chain()
    local r, c = Ruta.Map(chainMap), chain[1]
    local facing = GetPlayerFacing and GetPlayerFacing() or nil
    if not r or not c or type(facing) ~= "number" or (issecretvalue and issecretvalue(facing)) then
        hud.arrow:Hide()
        return nil
    end
    local map, x, y = ns.Farm.Position()
    if map ~= chainMap then hud.arrow:Hide() return nil end
    local tx, ty = Ruta.Target(chainMap, c.i, x, y)
    if c.path and c.path[1] then tx, ty = c.path[1].x, c.path[1].y end      -- con rodeo: al punto por el que hay que pasar
    local a = Ruta.Bearing(r, x, y, tx, ty, facing)
    local gd = Ruta.Guided(c.i)
    if gd and gd.cx and UnitPosition then       -- con PathLab: a la siguiente esquina de su camino (x norte, y oeste)
        local wx, wy = UnitPosition("player")
        if type(wx) == "number" and type(wy) == "number" and not (issecretvalue and (issecretvalue(wx) or issecretvalue(wy)))
            and (gd.cx ~= wx or gd.cy ~= wy) then
            a = math.atan2(gd.cy - wy, gd.cx - wx) - facing
        end
    end
    hud.arrow:SetRotation(a)
    hud.arrow:Show()
    return a
end

-- La siguiente parada, pintada: dos líneas y las insignias
local function paintStop(o)
    for _, b in pairs(hud.flags) do b:Hide() end
    Ruta.hudFlags = {}
    if o.msg1 then
        hud.l1:SetText(o.msg1); hud.l2:SetText(o.msg2 or "")
        return
    end
    hud.l1:SetText(S.Hex("accent", o.i .. ".") .. " " .. o.name
        .. (o.pend and S.Hex("label", (" · llevas %d de %d"):format(o.pend, o.n)) or ""))
    hud.l2:SetText(("%d yd  ·  %s  ·  %s"):format(o.yards, Ruta.Clock(o.eta),
        S.Hex(S.ProbKey(o.p), ("%d %%"):format(math.floor(o.p * 100 + 0.5)))))
    local x = -PAD - 4 * 27 - 6
    for _, fl in ipairs(FLAGS) do
        local key, b = fl[1], hud.flags[fl[1]]
        local on = o[key]
        if key == "shape" then
            on = SHAPE[o.shape]
            if on then
                b.icon:SetTexture(TEX[o.shape])
                b.tipTitle = on[1] .. (o.shape == "c" and (" ×%d"):format(o.n) or "")
                b.tipLines = { on[2] }
            end
        elseif key == "mode" and on then
            b.icon:SetTexture(tostring(on):lower():find("mont", 1, true) and TEX.mount or TEX.foot)
            b.tipTitle = "Cómo ir: " .. tostring(on)
            b.tipLines = { "Lo que sale más rápido para este tramo." }
        end
        if on then
            b:ClearAllPoints()
            b:SetPoint("TOPRIGHT", hud, "TOPRIGHT", x, -26)
            b:Show()
            x = x - 17
            Ruta.hudFlags[#Ruta.hudFlags + 1] = key
        end
    end
end

function Ruta.Draw()
    local on = OroborosDB and db().on
    -- con la ruta apagada el panel se cierra y queda el icono, para poder abrirlo (salvo /oro nodos boton)
    local keep = OroborosDB and not (OroborosDB.nodos and OroborosDB.nodos.hide)
    if (on or keep) and not hud then pcall(buildHud) end
    if hud and hud.l2 then
        Ruta.hudState = on and "on" or keep and "off" or "hidden"
        if on then
            local oki, o = pcall(Ruta.Info)
            o = oki and o or { msg1 = "", msg2 = "" }
            Ruta.hudInfo = o
            paintStop(o)
            local okp, pace = pcall(Ruta.Pace)
            Ruta.hudPace = okp and pace or nil
            local okg, gpl = pcall(function() return ns.GP and ns.GP.Line() end)
            Ruta.hudGp = okg and gpl or nil
            hud.l3:SetText(Ruta.hudGp or (ns.GP and ns.GP.Only() and db().mode ~= "mejor" and "Libre: nada cuenta" .. (Ruta.hudPace and " · " .. Ruta.hudPace or ""))
                or Ruta.hudPace or "")
            if hud.gp then hud.gp:SetOn(Ruta.hudGp and true or false) end
            local okl, capa = pcall(function() return ns.RutaCapa and ns.RutaCapa.Line() end)
            Ruta.hudCapa = okl and capa or nil
            if hud.capa then hud.capa.text:SetText(Ruta.hudCapa or "") end
            -- la frase entera de la vuelta en curso: sale al pasar el ratón por la tabla
            local okc, race4 = pcall(function() return ns.Carrera and ns.Carrera.Line() end)
            Ruta.hudRace = okc and race4 or nil
            -- la tabla, por debajo (se quita en las opciones; en modo «lo mejor» no hay carrera)
            local tab
            if db().barStats ~= false and db().mode ~= "mejor" then
                local okt, tb = pcall(function() return ns.Carrera and ns.Carrera.Table((ns.Farm.Position())) end)
                tab = okt and tb or nil
            end
            Ruta.hudTable = tab
            if tab then
                hud.rows.now:SetText(tab.lap and ("vuelta %d"):format(tab.lap) or "ahora")
                for k = 1, 6 do
                    local c, v = hud.cols[k], tab.cols[k]
                    c.head:SetText(v.label); c.now:SetText(v.now); c.diff:SetText(v.diff)
                    c.rec:SetText(v.rec); c.avg:SetText(v.avg); c.worst:SetText(v.worst)
                    S.Color(c.now, v.tone or "value"); S.Color(c.diff, v.tone or "label")
                end
                hud.tab:Show(); hud.rule:ClearAllPoints(); hud.rule:SetPoint("TOPLEFT", hud, "TOPLEFT", PAD, -H - 1); hud.rule:Show()
            else hud.tab:Hide(); hud.rule:Hide() end
            Ruta.hudH = H + (tab and H_TABLE or 0)
            hud:SetHeight(Ruta.hudH)
            local watching = ns.RutaNodos and ns.RutaNodos.Watching() and true or false
            Ruta.hudWatch = watching
            Ruta.hudRev = not watching and db().mode ~= "mejor" and (Ruta.Rival() and "¡Revés!" or "Revés") or nil
            hud.watch.tipTitle = watching and "Terminar" or "Observar"
            hud.watch:SetOn(not watching)
            if watching then
                hud.rev:Hide(); hud.empty:Hide(); hud.wOut:Show(); hud.wOther:Show()
            else
                hud.wOut:Hide(); hud.wOther:Hide(); hud.empty:Show()
                if Ruta.hudRev then
                    hud.rev.tipTitle = Ruta.hudRev
                    -- tres paradas vacías seguidas: el botón se enciende en rojo, por si conviene ir del revés
                    hud.rev.icon:SetVertexColor(1, Ruta.hudRev == "¡Revés!" and 0.35 or 1, Ruta.hudRev == "¡Revés!" and 0.35 or 1)
                    hud.rev:Show()
                else hud.rev:Hide() end
            end
            hud:Show()
        else                        -- apagada: el panel se cierra; queda el icono (salvo /oro nodos boton)
            Ruta.hudPace, Ruta.hudRev, Ruta.hudRace, Ruta.hudTable = nil, nil, nil, nil
            hud:Hide()
        end
        local want = keep and not on
        if want and not icon then pcall(buildIcon) end
        Ruta.iconShown = (want and icon) and true or false
        if icon then if Ruta.iconShown then icon:Show() else icon:Hide() end end
    end
    pcall(Ruta._drawMap)
    pcall(Ruta._drawMini)
    pcall(Ruta.MiniCount)
    pcall(Ruta.Arrow)
end
