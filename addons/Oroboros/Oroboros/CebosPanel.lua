-- Oroboros: ventana de cebos y muros (/oro cebos, docs/cebos.md). Los datos y la regla están en Cebos.lua;
-- aquí solo se enseñan, se clasifican en lista blanca o negra y se manda un cebo a la cola con «Comprar»
-- (que solo añade una línea: comprar de verdad sigue siendo un clic en «Siguiente»).
local _, ns = ...
local CP = {}
ns.CebosPanel = CP

local W, PAD, ROW_H, VISIBLE, TOP = 700, 12, 36, 11, 58
local BTN_W = 64
CP.negraOpen = false              -- la lista negra empieza plegada

-- ¿El dato es lo bastante reciente (ALERT_MAX_AGE) para comprar? Con dato antiguo no se enseña Comprar.
function CP.CanBuy(mk)
    local cur = ns.Cebos.Current(mk)
    return cur ~= nil and time() - cur.t <= ns.Cebos.ALERT_MAX_AGE
end

function CP.SourceText(mk)
    local cur = ns.Cebos.Current(mk)
    if not cur then
        return "Sin datos: hace falta el resumen del panel de escritorio (Resumen.lua); con él, también vale un escaneo completo."
    end
    local old = time() - cur.t > ns.Cebos.ALERT_MAX_AGE
    local when = old and date("del %d/%m a las %H:%M", cur.t) or date("de las %H:%M", cur.t)
    local text = (cur.src == "escaneo" and "tu escaneo " or "foto de la API ") .. when
    if old then text = text .. " (dato antiguo)" end
    return text
end

-- Líneas de la ventana: cabeceras ({ head, toggle }) y objetos ({ d, list })
function CP.Entries(mk)
    local rows = ns.Cebos.Rows(mk)
    local e = {}
    e[#e + 1] = { head = "LISTA BLANCA" }
    if #rows.blanca == 0 then e[#e + 1] = { note = "Vacía: pulsa «Blanca» en un objeto de abajo para vigilarlo siempre." } end
    for _, d in ipairs(rows.blanca) do e[#e + 1] = { d = d, list = "blanca" } end
    e[#e + 1] = { head = "SIN CLASIFICAR" }
    if #rows.resto == 0 then e[#e + 1] = { note = "Ningún cebo sin clasificar ahora." } end
    for _, d in ipairs(rows.resto) do e[#e + 1] = { d = d, list = nil } end
    e[#e + 1] = { head = string.format("%s LISTA NEGRA (%d)", CP.negraOpen and "[-]" or "[+]", #rows.negra), toggle = true }
    if CP.negraOpen then
        for _, d in ipairs(rows.negra) do e[#e + 1] = { d = d, list = "negra" } end
    end
    return e
end

local function detail(d)
    local S = ns.Style
    local parts = {}
    if (d.units or 0) > 0 then
        parts[#parts + 1] = string.format("cebo %s × %d", ns.Coin(d.ceboMax), d.units)
        parts[#parts + 1] = "ahorras " .. ns.Coin(d.ahorro)
    else
        parts[#parts + 1] = S.Hex("muted", "sin cebo ahora")
    end
    if d.freq then parts[#parts + 1] = string.format("con cebo el %d %% de las horas", d.freq) end
    return table.concat(parts, "  ·  ")
end

local function act(what, id)
    if what == "buy" then
        if not ns.Cebos.Buy(id) then ns.Print("cebos: ya está en la cola o ya no hay cebo") end
    else
        ns.Cebos.SetList(id, what)         -- "blanca", "negra" o nil (quitar)
    end
    CP.Refresh()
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
    local textW = W - 2 * PAD - 40 - 3 * (BTN_W + 4)
    r.t1 = S.Text(r, "small"); r.t1:SetPoint("TOPLEFT", 36, -4); r.t1:SetWidth(textW)
    r.t2 = S.Text(r, "muted"); r.t2:SetPoint("TOPLEFT", 36, -20); r.t2:SetWidth(textW)
    for _, fs in ipairs({ r.t1, r.t2 }) do if fs.SetWordWrap then fs:SetWordWrap(false) end end
    r.buy = S.Button(r, "Comprar", BTN_W, 22, "accent")
    r.buy:SetPoint("TOPRIGHT", -4, -7)
    r.b1 = S.Button(r, "", BTN_W, 22)
    r.b1:SetPoint("TOPRIGHT", -4 - (BTN_W + 4), -7)
    r.b2 = S.Button(r, "", BTN_W, 22)
    r.b2:SetPoint("TOPRIGHT", -4 - 2 * (BTN_W + 4), -7)
    r.buy:SetScript("OnClick", function() if r.d and CP.CanBuy() then act("buy", r.d.itemID) end end)
    r.b1:SetScript("OnClick", function() if r.d then act(r.act1, r.d.itemID) end end)
    r.b2:SetScript("OnClick", function() if r.d then act(r.act2, r.d.itemID) end end)
    r:SetScript("OnMouseUp", function()
        if r.toggle then CP.negraOpen = not CP.negraOpen; CP.Refresh() end
    end)
    return r
end

local function build()
    if CP.frame then return CP.frame end
    local S = ns.Style
    local f = CreateFrame("Frame", "OroborosCebosFrame", UIParent, "BackdropTemplate")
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
    table.insert(UISpecialFrames, "OroborosCebosFrame")
    S.Panel(f, "Cebos")
    f.source = S.Text(f, "muted"); f.source:SetPoint("TOPLEFT", PAD, -36); f.source:SetWidth(W - 2 * PAD)
    f.rows = {}
    for k = 1, VISIBLE do f.rows[k] = makeRow(f, k) end
    f.bank = CreateFrame("CheckButton", nil, f, "UICheckButtonTemplate")
    f.bank:SetSize(22, 22)
    f.bank:SetPoint("BOTTOMLEFT", PAD, 6)
    f.bankLabel = S.Text(f, "small"); f.bankLabel:SetPoint("LEFT", f.bank, "RIGHT", 2, 0)
    f.bankLabel:SetText("Este es mi banco (avisa al entrar)")
    f.bank:SetScript("OnClick", function(self) ns.Cebos.SetBank(self:GetChecked() and true or false) end)
    f.info = S.Text(f, "muted"); f.info:SetPoint("BOTTOMRIGHT", -PAD, 10)
    f.info:SetText("rueda del ratón para ver más")
    f:EnableMouseWheel(true)
    f:SetScript("OnMouseWheel", function(_, delta)
        CP.offset = math.max(0, math.min((CP.count or 0) - VISIBLE, (CP.offset or 0) - delta * 3))
        CP.Refresh()
    end)
    CP.frame = f
    return f
end

local QUESTION = "Interface\\Icons\\INV_Misc_QuestionMark"

function CP.Refresh()
    local f = CP.frame
    if not f then return end
    local S = ns.Style
    local mk = ns.MarketKey()
    f.source:SetText(CP.SourceText(mk))
    if f.bank.SetChecked then f.bank:SetChecked(ns.Cebos.IsBank()) end
    local canBuy = CP.CanBuy(mk)
    local entries = CP.Entries(mk)
    CP.count = #entries
    CP.offset = math.max(0, math.min(CP.offset or 0, math.max(0, #entries - VISIBLE)))
    for k = 1, VISIBLE do
        local r, e = f.rows[k], entries[CP.offset + k]
        r.d, r.toggle = nil, nil
        if not e then
            r:Hide()
        else
            r.buy:Hide(); r.b1:Hide(); r.b2:Hide(); r.icon:Hide()
            if e.head then
                r.bg:SetColorTexture(S.C.section[1], S.C.section[2], S.C.section[3], 0.9)
                r.t1:SetText(S.Hex("accent", e.head)); r.t2:SetText("")
                r.toggle = e.toggle
            elseif e.note then
                r.bg:SetColorTexture(1, 1, 1, 0)
                r.t1:SetText(S.Hex("muted", e.note)); r.t2:SetText("")
            else
                local d = e.d
                r.d = d
                r.bg:SetColorTexture(1, 1, 1, (CP.offset + k) % 2 == 0 and 0.03 or 0)
                local icon = C_Item and C_Item.GetItemIconByID and C_Item.GetItemIconByID(d.itemID) or (GetItemIcon and GetItemIcon(d.itemID))
                r.icon:SetTexture(icon or QUESTION)
                r.icon:Show()
                r.t1:SetText(ns.DB.ItemName(d.itemID) .. "  " .. S.Hex("muted", "muro " .. (d.muro and ns.Coin(d.muro) or "?")))
                r.t2:SetText(detail(d))
                if canBuy and (d.units or 0) > 0 then r.buy:Show() end
                if e.list == nil then
                    r.act1, r.act2 = "blanca", "negra"
                    r.b1:SetText("Blanca"); r.b2:SetText("Negra")
                    r.b1:Show(); r.b2:Show()
                else
                    r.act1 = nil                       -- «Quitar» saca el objeto de su lista
                    r.b1:SetText("Quitar"); r.b1:Show()
                end
            end
            r:Show()
        end
    end
end

function CP.IsShown()
    return CP.frame ~= nil and CP.frame:IsShown() == true
end

function CP.Show()
    local f = build()
    f:Show()
    CP.Refresh()
end

function CP.Toggle()
    local f = build()
    if f:IsShown() then f:Hide() return end
    CP.offset = 0
    CP.Show()
end
