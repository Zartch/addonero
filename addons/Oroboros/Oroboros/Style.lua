-- Oroboros: estilo común de las ventanas (oscuro y plano; docs/rediseno-ventanas.md)
local _, ns = ...
local Style = {}
ns.Style = Style

local C = {
    bg      = { 0.06, 0.07, 0.09, 0.92 },
    header  = { 0.10, 0.11, 0.14, 0.98 },
    section = { 0.09, 0.10, 0.13, 0.95 },
    border  = { 0.22, 0.24, 0.28, 1 },
    label   = { 0.58, 0.60, 0.65, 1 },
    value   = { 0.94, 0.94, 0.96, 1 },
    muted   = { 0.45, 0.47, 0.52, 1 },
    accent  = { 0.90, 0.72, 0.30, 1 },
    good    = { 0.35, 0.82, 0.45, 1 },
    bad     = { 0.95, 0.40, 0.38, 1 },
    grid    = { 1, 1, 1, 0.07 },
    ref     = { 0.58, 0.60, 0.65, 0.85 },
    alt     = { 0.25, 0.72, 0.66, 1 },     -- segunda serie de las gráficas (Aguasnegras)
}
Style.C = C

local FONT = STANDARD_TEXT_FONT or "Fonts\\FRIZQT__.TTF"
-- papel → tamaño y color
local ROLES = {
    label = { 10, C.label }, value = { 14, C.value }, big = { 22, C.value }, mid = { 17, C.value },
    small = { 11, C.value }, title = { 13, C.value }, muted = { 10, C.muted },
}

function Style.Text(parent, role, layer)
    local r = ROLES[role] or ROLES.value
    local fs = parent:CreateFontString(nil, layer or "OVERLAY")
    fs:SetFont(FONT, r[1], "")
    fs:SetTextColor(unpack(r[2]))
    fs:SetJustifyH("LEFT")
    if fs.SetWordWrap then fs:SetWordWrap(true) end
    return fs
end

function Style.Color(fs, key)
    if fs and C[key] then fs:SetTextColor(unpack(C[key])) end
end

function Style.Hex(key, text)
    local c = C[key] or C.value
    return string.format("|cff%02x%02x%02x%s|r", math.floor(c[1] * 255), math.floor(c[2] * 255), math.floor(c[3] * 255), text)
end

local BACKDROP = { bgFile = "Interface\\Buttons\\WHITE8x8", edgeFile = "Interface\\Buttons\\WHITE8x8", edgeSize = 1 }

function Style.Backdrop(f, bg, border)
    if not f.SetBackdrop and BackdropTemplateMixin and Mixin then Mixin(f, BackdropTemplateMixin) end
    if f.SetBackdrop then
        f:SetBackdrop(BACKDROP)
        f:SetBackdropColor(unpack(bg or C.bg))
        f:SetBackdropBorderColor(unpack(border or C.border))
    end
end

-- Fondo, borde y cabecera con título y «×». Devuelve la cabecera (f.header).
function Style.Panel(f, title)
    Style.Backdrop(f)
    local h = CreateFrame("Frame", nil, f, "BackdropTemplate")
    h:SetPoint("TOPLEFT", 1, -1)
    h:SetPoint("TOPRIGHT", -1, -1)
    h:SetHeight(28)
    Style.Backdrop(h, C.header, C.header)
    h.title = Style.Text(h, "title")
    h.title:SetPoint("LEFT", 10, 0)
    h.title:SetPoint("RIGHT", -30, 0)
    h.title:SetText(title or "")
    local x = CreateFrame("Button", nil, h)
    x:SetSize(24, 24)
    x:SetPoint("RIGHT", -3, 0)
    x.t = Style.Text(x, "title")
    x.t:SetPoint("CENTER")
    x.t:SetText("×")
    Style.Color(x.t, "label")
    x:SetScript("OnEnter", function() Style.Color(x.t, "value") end)
    x:SetScript("OnLeave", function() Style.Color(x.t, "label") end)
    x:SetScript("OnClick", function() f:Hide() end)
    h.close = x
    f.header = h
    return h
end

-- Botón plano. kind: "accent" (dorado) o "neutral". Se ve pulsado y desactivado.
function Style.Button(parent, text, w, h, kind)
    local b = CreateFrame("Button", nil, parent, "BackdropTemplate")
    b:SetSize(w, h or 26)
    local fs = Style.Text(b, "small")
    fs:SetPoint("CENTER")
    fs:SetJustifyH("CENTER")
    b:SetFontString(fs)
    b:SetText(text)
    local accent = kind == "accent"
    local function paint(state)
        local bg = accent and { 0.36, 0.27, 0.08, 0.95 } or { 0.14, 0.15, 0.19, 0.95 }
        if state == "hover" then bg = accent and { 0.48, 0.37, 0.12, 1 } or { 0.20, 0.22, 0.27, 1 }
        elseif state == "down" then bg = accent and { 0.26, 0.19, 0.05, 1 } or { 0.08, 0.09, 0.12, 1 }
        elseif state == "off" then bg = { 0.10, 0.11, 0.14, 0.9 } end
        Style.Backdrop(b, bg, (accent and state ~= "off") and C.accent or C.border)
        fs:SetTextColor(unpack(state == "off" and C.muted or (accent and C.accent or C.value)))
    end
    paint("normal")
    local function enabled() return not b.IsEnabled or b:IsEnabled() end
    b:SetScript("OnEnter", function() if enabled() then paint("hover") end end)
    b:SetScript("OnLeave", function() paint(enabled() and "normal" or "off") end)
    b:SetScript("OnMouseDown", function() if enabled() then paint("down") end end)
    b:SetScript("OnMouseUp", function() if enabled() then paint("hover") end end)
    b:SetScript("OnDisable", function() paint("off") end)
    b:SetScript("OnEnable", function() paint("normal") end)
    b.paint = paint
    return b
end

-- Separador horizontal fino
function Style.Divider(parent)
    local t = parent:CreateTexture(nil, "ARTWORK")
    t:SetColorTexture(unpack(C.border))
    t:SetHeight(1)
    return t
end

----------------------------------------------------------------------
-- Colores por significado: los mismos en la barra de la ruta, el mapa, el minimapa y el tablón
----------------------------------------------------------------------
Style.Sem = {
    ready   = { 0.30, 0.95, 0.35 },     -- lista: hay algo ahora
    soon    = { 1.00, 0.70, 0.20 },     -- reaparece pronto
    far     = { 0.62, 0.64, 0.70 },     -- le falta
    robbed  = { 1.00, 0.32, 0.30 },     -- te la quitaron
    unknown = { 1.00, 0.82, 0.00 },     -- aún no has pasado
    ext     = { 0.45, 0.45, 0.48 },     -- sin datos tuyos
    lap     = { 0.35, 0.80, 1.00 },     -- la vuelta
    mark    = { 0.90, 0.72, 0.30 },     -- una marca
}
C.ready, C.soon, C.far, C.robbed = Style.Sem.ready, Style.Sem.soon, Style.Sem.far, Style.Sem.robbed

-- Un rato, corto: «45s», «3m»
function Style.Clock(secs)
    secs = secs or 0
    if secs < 60 then return ("%ds"):format(math.max(0, secs)) end
    return ("%dm"):format(math.floor(secs / 60 + 0.5))
end

Style.NUM_FONT = "Fonts\\ARIALN.TTF"       -- estrecha y limpia: para números pequeños encima de un mapa

-- Una cuenta atrás, como en un reloj y sin letras: «0:45», «3:01»; de dos horas en adelante, «2h»
function Style.Time(secs)
    secs = math.max(0, math.floor((secs or 0) + 0.5))
    if secs >= 7200 then return ("%dh"):format(math.floor(secs / 3600 + 0.5)) end
    return ("%d:%02d"):format(math.floor(secs / 60), secs % 60)
end

-- Color de una probabilidad (0 a 1): verde, ámbar o rojo
function Style.ProbKey(p)
    return p >= 0.7 and "ready" or p >= 0.4 and "soon" or "robbed"
end

-- Explicación al pasar el ratón: f.tipTitle y f.tipLines (lista o función que la da)
function Style.Tip(f, title, lines)
    f.tipTitle, f.tipLines = title, lines
    if f.EnableMouse then f:EnableMouse(true) end
    f:SetScript("OnEnter", function(self)
        if not GameTooltip or not self.tipTitle then return end
        GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
        GameTooltip:SetText(self.tipTitle)
        local ls = self.tipLines
        if type(ls) == "function" then ls = ls(self) end
        for _, l in ipairs(type(ls) == "table" and ls or {}) do GameTooltip:AddLine(l, 0.85, 0.85, 0.85, true) end
        GameTooltip:Show()
    end)
    f:SetScript("OnLeave", function() if GameTooltip then GameTooltip:Hide() end end)
    return f
end

-- Botón (o insignia, sin onClick) que es solo un icono, con su explicación. b.icon es la textura.
function Style.IconButton(parent, tex, size, title, lines, onClick)
    local b = CreateFrame(onClick and "Button" or "Frame", nil, parent)
    b:SetSize(size, size)
    b.icon = b:CreateTexture(nil, "ARTWORK")
    b.icon:SetAllPoints(b)
    b.icon:SetTexture(tex)
    if b.icon.SetTexCoord then b.icon:SetTexCoord(0.08, 0.92, 0.08, 0.92) end     -- sin el borde del icono
    Style.Tip(b, title, lines)
    if onClick then
        local hl = b:CreateTexture(nil, "HIGHLIGHT")
        hl:SetAllPoints(b)
        hl:SetColorTexture(1, 1, 1, 0.18)
        b:SetScript("OnClick", onClick)
    end
    -- encendido o apagado a la vista: apagado va gris y más tenue
    function b:SetOn(on)
        self.on = on and true or false
        if self.icon.SetDesaturated then self.icon:SetDesaturated(not on) end
        self.icon:SetAlpha(on and 1 or 0.55)
    end
    return b
end
