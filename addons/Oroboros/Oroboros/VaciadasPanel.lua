-- Oroboros: ventana de vaciadas (/oro vaciadas, docs/vaciadas.md). Qué publicar, qué día y a qué hora.
-- Los datos se calculan fuera del juego (bloque `vaciadas` de Resumen.lua) y las reglas están en PriceHistory.lua;
-- aquí solo se ordenan y se enseñan. No publica nada: publicar sigue siendo un clic tuyo en la subasta.
local _, ns = ...
local VP = {}
ns.VaciadasPanel = VP

local W, PAD, ROW_H, VISIBLE, TOP = 700, 12, 36, 11, 58
VP.TOP_REST = 40          -- de lo que no llevas, solo las que más dejan
VP.AH_CUT = 0.05          -- comisión de la subasta

-- Cuánto llevas (bolsas y banco de este personaje); 0 si el juego no lo dice
function VP.Have(itemID)
    local fn = (C_Item and C_Item.GetItemCount) or GetItemCount
    if not fn then return 0 end
    local ok, n = pcall(fn, itemID, true)
    return ok and tonumber(n) or 0
end

-- Día de la semana de un momento, con lunes = 0 (como fuera del juego), y su hora
function VP.Now(now)
    local t = date("*t", now or time())
    return (t.wday + 5) % 7, t.hour
end

-- Lo que deja de más una vaciada sobre vender a la base: la subida tras la comisión, pesada por las veces que la
-- orden entra (una menos de las vistas) y contando como mucho la cuarta parte de lo que se llevan
function VP.Gain(d, have)
    local PH = ns.PriceHistory
    local units = (d.gone or 0) * PH.DRAIN_SHARE
    if have and have > 0 then units = math.min(units, have) end
    local f = d.days > 0 and math.max(d.fill - 1, 0) / d.days or 0
    return (d.order * (1 - VP.AH_CUT) - d.base) * f * units
end

-- Filas de la ventana: cabeceras ({ head }), avisos ({ note }) y objetos ({ d, id, have, today, late, gain })
function VP.Entries(mk, now)
    local PH = ns.PriceHistory
    local r = OroborosResumen
    local m = type(r) == "table" and type(r.vaciadas) == "table" and r.vaciadas[mk or ns.MarketKey()]
    local wd, hour = VP.Now(now)
    local hoy, otro, resto = {}, {}, {}
    for id, s in pairs(m or {}) do
        local d = PH.ParseDrain(s)
        if d and d.order > d.base then
            local have = VP.Have(id)
            local e = { d = d, id = id, have = have, gain = VP.Gain(d, have) }
            local days = PH.PostWhen(d)
            for _, w in ipairs(days) do if w == wd then e.today = true end end
            -- la de hoy ya ha pasado si la franja en que se vacía ha terminado (la de madrugada es de mañana)
            e.late = e.today and d.band ~= nil and d.band > 0 and hour >= d.band * 4 + 4 or false
            if e.gain > 0 then
                local list = have > 0 and (e.today and hoy or otro) or resto
                list[#list + 1] = e
            end
        end
    end
    local function byGain(a, b)
        if a.gain ~= b.gain then return a.gain > b.gain end
        return a.id < b.id
    end
    table.sort(hoy, byGain); table.sort(otro, byGain); table.sort(resto, byGain)
    local E = {}
    E[#E + 1] = { head = "PUBLICAR HOY (" .. PH.WEEKDAY[wd] .. ")" }
    if #hoy == 0 then E[#E + 1] = { note = m and "Nada de lo que llevas toca hoy." or "Sin datos: hace falta el resumen del panel de escritorio (Resumen.lua)." } end
    for _, e in ipairs(hoy) do E[#E + 1] = e end
    E[#E + 1] = { head = "LO QUE LLEVAS, OTRO DÍA" }
    if #otro == 0 then E[#E + 1] = { note = "Nada más de lo que llevas tiene vaciadas." } end
    for _, e in ipairs(otro) do E[#E + 1] = e end
    E[#E + 1] = { head = string.format("PARA RECOGER O COMPRAR (las %d que más dejan)", math.min(#resto, VP.TOP_REST)) }
    for k = 1, math.min(#resto, VP.TOP_REST) do E[#E + 1] = resto[k] end
    return E
end

-- Las dos líneas de un objeto
function VP.RowText(e)
    local PH, S, d = ns.PriceHistory, ns.Style, e.d
    local t1 = ns.DB.ItemName(e.id) .. "  " .. S.Hex("muted", string.format("orden %s (+%d %%) · entra %d de %d días",
        ns.Coin(d.order), math.floor((d.order / d.base - 1) * 100 + 0.5), d.fill, d.days))
    local parts = {}
    local post = PH.PostText(d)
    if post then
        local txt = "Publica " .. post .. ", a 24 h"
        if e.late then txt = S.Hex("muted", txt .. " (la de hoy ya ha pasado)")
        elseif e.today then txt = S.Hex("good", txt) end
        parts[#parts + 1] = txt
    end
    if d.band then parts[#parts + 1] = string.format("se vacía de %d a %d h", d.band * 4, d.band * 4 + 4) end
    if e.have > 0 then parts[#parts + 1] = "llevas " .. e.have end
    parts[#parts + 1] = "hasta " .. ns.Coin(e.gain) .. " de más"
    return t1, table.concat(parts, "  ·  ")
end

local function makeRow(f, k)
    local S = ns.Style
    local r = CreateFrame("Button", nil, f)
    r:SetSize(W - 2 * PAD, ROW_H)
    r:SetPoint("TOPLEFT", PAD, -TOP - (k - 1) * ROW_H)
    r.bg = r:CreateTexture(nil, "BACKGROUND")
    r.bg:SetAllPoints()
    r.icon = r:CreateTexture(nil, "ARTWORK")
    r.icon:SetSize(26, 26)
    r.icon:SetPoint("TOPLEFT", 4, -5)
    r.icon:SetTexCoord(0.07, 0.93, 0.07, 0.93)
    r.t1 = S.Text(r, "small"); r.t1:SetPoint("TOPLEFT", 36, -4); r.t1:SetWidth(W - 2 * PAD - 40)
    r.t2 = S.Text(r, "muted"); r.t2:SetPoint("TOPLEFT", 36, -20); r.t2:SetWidth(W - 2 * PAD - 40)
    for _, fs in ipairs({ r.t1, r.t2 }) do if fs.SetWordWrap then fs:SetWordWrap(false) end end
    -- clic en un objeto: su panel de precios, con el detalle de sus vaciadas
    r:SetScript("OnMouseUp", function()
        if not r.e then return end
        local p = ns.DB.GetPrice(r.e.id)
        ns.PriceHistory.Show(r.e.id, p and p.qty and p.qty > 0 and p.min or nil)
    end)
    return r
end

local function build()
    if VP.frame then return VP.frame end
    local S = ns.Style
    local f = CreateFrame("Frame", "OroborosVaciadasFrame", UIParent, "BackdropTemplate")
    f:SetSize(W, TOP + VISIBLE * ROW_H + 34)
    f:SetPoint("CENTER")
    f:SetFrameStrata("HIGH")
    f:SetMovable(true)
    f:EnableMouse(true)
    f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart", f.StartMoving)
    f:SetScript("OnDragStop", f.StopMovingOrSizing)
    f:SetClampedToScreen(true)
    f:Hide()
    table.insert(UISpecialFrames, "OroborosVaciadasFrame")
    S.Panel(f, "Vaciadas")
    f.source = S.Text(f, "muted"); f.source:SetPoint("TOPLEFT", PAD, -36); f.source:SetWidth(W - 2 * PAD)
    f.source:SetText(string.format("Publica %d h antes de que se vacíe. Si la orden no entra, pierdes el depósito. Clic en un objeto: sus precios.",
        ns.PriceHistory.DRAIN_LEAD))
    f.rows = {}
    for k = 1, VISIBLE do f.rows[k] = makeRow(f, k) end
    f.info = S.Text(f, "muted"); f.info:SetPoint("BOTTOMRIGHT", -PAD, 10)
    f.info:SetText("rueda del ratón para ver más")
    f:EnableMouseWheel(true)
    f:SetScript("OnMouseWheel", function(_, delta)
        VP.offset = math.max(0, math.min(#(VP.entries or {}) - VISIBLE, (VP.offset or 0) - delta * 3))
        VP.Paint()
    end)
    VP.frame = f
    return f
end

local QUESTION = "Interface\\Icons\\INV_Misc_QuestionMark"

-- Pinta las filas visibles de lo ya calculado (la rueda no recalcula)
function VP.Paint()
    local f = VP.frame
    if not f then return end
    local S = ns.Style
    local entries = VP.entries or {}
    VP.offset = math.max(0, math.min(VP.offset or 0, math.max(0, #entries - VISIBLE)))
    for k = 1, VISIBLE do
        local r, e = f.rows[k], entries[VP.offset + k]
        r.e = nil
        if not e then
            r:Hide()
        else
            r.icon:Hide()
            if e.head then
                r.bg:SetColorTexture(S.C.section[1], S.C.section[2], S.C.section[3], 0.9)
                r.t1:SetText(S.Hex("accent", e.head)); r.t2:SetText("")
            elseif e.note then
                r.bg:SetColorTexture(1, 1, 1, 0)
                r.t1:SetText(S.Hex("muted", e.note)); r.t2:SetText("")
            else
                r.e = e
                r.bg:SetColorTexture(1, 1, 1, (VP.offset + k) % 2 == 0 and 0.03 or 0)
                local icon = C_Item and C_Item.GetItemIconByID and C_Item.GetItemIconByID(e.id) or (GetItemIcon and GetItemIcon(e.id))
                r.icon:SetTexture(icon or QUESTION)
                r.icon:Show()
                local t1, t2 = VP.RowText(e)
                r.t1:SetText(t1); r.t2:SetText(t2)
            end
            r:Show()
        end
    end
end

function VP.Refresh()
    VP.entries = VP.Entries()
    VP.Paint()
end

function VP.Show()
    local f = build()
    f:Show()
    VP.Refresh()
end

function VP.Toggle()
    local f = build()
    if f:IsShown() then f:Hide() return end
    VP.offset = 0
    VP.Show()
end
