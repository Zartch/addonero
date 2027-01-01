-- Oroboros: panel de historial de precios al estilo CamelCamelCamel (fase 2, docs/hoja-de-ruta.md)
-- Los datos vienen de Resumen.lua (OroborosResumen), generado fuera del juego por tools/oroboros_summary.py.
-- Solo se leen: el panel no escribe nada en Oroboros.lua.
local _, ns = ...
local PH = {}
ns.PriceHistory = PH

local WEEKS, DAYS = 13, 14

----------------------------------------------------------------------
-- Datos
----------------------------------------------------------------------
local function split(s, sep)
    local out, i = {}, 1
    while true do
        local j = string.find(s, sep, i, true)
        if not j then out[#out + 1] = string.sub(s, i); return out end
        out[#out + 1] = string.sub(s, i, j - 1)
        i = j + 1
    end
end

local function list(s, n)
    local out, parts = {}, split(s or "", ",")
    for k = 1, n do out[k] = tonumber(parts[k] or "") end
    return out
end

-- hoy;med7;med30;med90;min;diaMin;max;diaMax;franjaVenta;franjaBarata;semanas;dias;ultimoDia;vendidasDia;fuente
-- (vendidasDia y su fuente, calculadas fuera del juego, pueden faltar en resúmenes antiguos; fuente: «alta» o
-- «media» = API con esa confianza, «bajadas» = lo que baja cada día lo publicado, «baja» = API con pocos días)
function PH.Parse(s)
    if type(s) ~= "string" then return nil end
    local f = split(s, ";")
    return {
        today = tonumber(f[1] or ""), avg7 = tonumber(f[2] or ""), avg30 = tonumber(f[3] or ""), avg90 = tonumber(f[4] or ""),
        low = tonumber(f[5] or ""), lowDay = tonumber(f[6] or ""), high = tonumber(f[7] or ""), highDay = tonumber(f[8] or ""),
        sellBand = tonumber(f[9] or ""), cheapBand = tonumber(f[10] or ""),
        weeks = list(f[11], WEEKS), days = list(f[12], DAYS), lastDay = tonumber(f[13] or ""),
        soldDay = tonumber(f[14] or ""), soldSrc = (f[15] ~= "" and f[15]) or nil,
    }
end

function PH.Get(itemID)
    local r = OroborosResumen
    local m = type(r) == "table" and type(r.markets) == "table" and r.markets[ns.MarketKey()]
    if not m or not itemID then return nil end
    return PH.Parse(m[itemID])
end

-- Aguasnegras (subasta neutral de tu reino), para comparar: nil si ya es tu mercado o no hay resumen
function PH.NeutralKey()
    return ns.Realm() .. "-Neutral"
end

function PH.GetNeutral(itemID)
    local key = PH.NeutralKey()
    if key == ns.MarketKey() then return nil end
    local r = OroborosResumen
    local m = type(r) == "table" and type(r.markets) == "table" and r.markets[key]
    if not m or not itemID then return nil end
    return PH.Parse(m[itemID])
end

local function ddmm(d)
    if not d then return "?" end
    return string.format("%02d/%02d", d % 100, math.floor(d / 100) % 100)
end

local function soldNum(n)
    return n >= 10 and tostring(math.floor(n + 0.5)) or (string.format("%.1f", n):gsub("%.0$", ""))
end

-- ¿Nos fiamos de las vendidas? Solo de la demanda de la API con confianza media o alta
local function soldTrusted(src)
    return src == "alta" or src == "media"
end

local SOLD_SRC = {
    alta = "API, confianza alta", media = "API, confianza media",
    bajadas = "por lo que baja cada día lo publicado", baja = "sin confianza",
}

local function soldTxt(n, src)
    return "Unas " .. soldNum(n) .. " vendidas al día (" .. (SOLD_SRC[src] or "estimado con la API") .. ")"
end

local function bandTxt(b)
    return string.format("de %d a %d h", b * 4, b * 4 + 4)
end

-- Una línea con lo de Aguasnegras: precio de hoy, vendidas al día y franja en la que más se vende
local function neutralTxt(a)
    if not a then return nil end
    local parts = { "Aguasnegras: hoy " .. (a.today and ns.Money(a.today) or "sin precio") }
    if a.soldDay then
        parts[#parts + 1] = "unas " .. soldNum(a.soldDay) .. " vendidas al día"
            .. (soldTrusted(a.soldSrc) and "" or " (sin confianza)")
    end
    if a.sellBand then parts[#parts + 1] = "se vende más " .. bandTxt(a.sellBand) end
    return table.concat(parts, " · ")
end

----------------------------------------------------------------------
-- Vaciadas (docs/vaciadas.md): cuándo se llevan lo barato, hasta dónde sube y a qué precio poner la orden.
-- Se calculan fuera del juego (tools/oroboros_vaciadas.py, bloque `vaciadas` de Resumen.lua); aquí solo se
-- compara el precio en vivo con su base para decir si hay una en curso.
----------------------------------------------------------------------
PH.DRAIN_RISE = 1.20     -- en vivo a un 20 % sobre la base: vaciada en curso (la misma regla que fuera)
PH.DRAIN_CHEAP = 0.90    -- un 10 % bajo el precio de compra: hoy está barato para guardar…
PH.DRAIN_SHARE = 0.25    -- de lo que se llevan en una vaciada, cuento con la cuarta parte (como fuera)
PH.DRAIN_BET = 10000     -- …si la apuesta deja al menos 1 oro con esa parte
PH.DRAIN_LEAD = 2        -- la orden se publica 2 h antes de la franja en que se vacía, para que ya esté puesta
local WEEKDAY = { [0] = "lun", "mar", "mié", "jue", "vie", "sáb", "dom" }
PH.WEEKDAY = WEEKDAY

-- Cuándo publicar la orden de 24 h: los días (lunes = 0) y la hora. Es DRAIN_LEAD horas antes de la franja;
-- si la franja es la de madrugada, toca la noche del día anterior. Sin franja no hay hora.
function PH.PostWhen(d)
    local days, hour, back = {}, nil, 0
    if d.band then
        hour = d.band * 4 - PH.DRAIN_LEAD
        if hour < 0 then hour, back = hour + 24, 1 end
    end
    for _, w in ipairs(d.wd or {}) do days[#days + 1] = (w - back) % 7 end
    return days, hour
end

-- «dom y lun a las 14 h»; sin días habituales, «cualquier día a las 14 h»; nil si no se sabe ni día ni hora
function PH.PostText(d)
    local days, hour = PH.PostWhen(d)
    if #days == 0 and not hour then return nil end
    local names = {}
    for _, w in ipairs(days) do names[#names + 1] = WEEKDAY[w] end
    local txt = #names > 0 and table.concat(names, " y ") or "cualquier día"
    return txt .. (hour and string.format(" a las %d h", hour) or "")
end

-- base;orden;entra;días;vaciadas;subida %;se llevan;había;días de la semana;franja;último día;compra
function PH.ParseDrain(s)
    if type(s) ~= "string" then return nil end
    local f = split(s, ";")
    local d = {
        base = tonumber(f[1] or ""), order = tonumber(f[2] or ""), fill = tonumber(f[3] or ""), days = tonumber(f[4] or ""),
        n = tonumber(f[5] or ""), up = tonumber(f[6] or ""), gone = tonumber(f[7] or ""), stock = tonumber(f[8] or ""),
        wd = {}, band = tonumber(f[10] or ""), lastDay = tonumber(f[11] or ""), buy = tonumber(f[12] or ""),
    }
    for c in string.gmatch(f[9] or "", "%d") do d.wd[#d.wd + 1] = tonumber(c) end
    if not (d.base and d.order and d.fill and d.days and d.n) then return nil end
    return d
end

function PH.Drain(itemID)
    local r = OroborosResumen
    local m = type(r) == "table" and type(r.vaciadas) == "table" and r.vaciadas[ns.MarketKey()]
    if not m or not itemID then return nil end
    return PH.ParseDrain(m[itemID])
end

-- Las líneas de las vaciadas de un objeto y si hay una en curso (con el precio en vivo); nil si no tiene
function PH.DrainLines(itemID, live)
    local d = PH.Drain(itemID)
    if not d then return nil end
    local L, now = {}, false
    if live and d.base > 0 and live >= d.base * PH.DRAIN_RISE then
        now = true
        L[#L + 1] = string.format("Vaciada en curso: un %d %% sobre su base (%s). Vende ahora.",
            math.floor((live / d.base - 1) * 100 + 0.5), ns.Money(d.base))
    end
    local when = {}
    for _, w in ipairs(d.wd) do when[#when + 1] = WEEKDAY[w] end
    local txt = string.format("Vaciadas: %d en 60 días", d.n)
    if d.up and d.gone then
        txt = txt .. string.format(" · sube un %d %% y se llevan unas %d", d.up, d.gone)
            .. (d.stock and string.format(" de %d", d.stock) or "")
    end
    if #when > 0 or d.band then
        txt = txt .. " · " .. table.concat(when, " y ") .. (d.band and ((#when > 0 and ", " or "") .. bandTxt(d.band)) or "")
    end
    L[#L + 1] = txt
    L[#L + 1] = string.format("Orden de 24 h: %s · habría entrado %d de %d días (si no entra, pierdes el depósito)",
        ns.Money(d.order), d.fill, d.days)
    local post = PH.PostText(d)
    if post then L[#L + 1] = "Publícala " .. post .. " (2 h antes de que se vacíe)" end
    if d.buy then
        -- barato o no se mira con el valor de mercado de hoy, como la base: el mínimo siempre va algo por debajo
        local s = PH.Get(itemID)
        local ref = (s and s.today) or live
        L[#L + 1] = "Para revender en la vaciada: compra solo por debajo de " .. ns.Money(d.buy)
            .. ((ref and ref <= d.buy * PH.DRAIN_CHEAP and (d.buy - ref) * (d.gone or 0) * PH.DRAIN_SHARE >= PH.DRAIN_BET)
                and " (hoy lo está; es una apuesta)" or "")
    end
    return L, now
end

-- Textos del panel (sin dibujar): nombre, hoy, mínimo/máximo, medias y franjas
function PH.Lines(itemID, live)
    local L = { ns.DB.ItemName(itemID) }
    local s = PH.Get(itemID)
    local now = live or (s and s.today)
    if not s then
        if now then L[#L + 1] = "Hoy " .. ns.Money(now) end
        L[#L + 1] = "Sin historial: genera el plan."
        return L
    end
    local today = "Hoy " .. ns.Money(now)
    if now and s.avg30 and s.avg30 > 0 then
        local d = (now / s.avg30 - 1) * 100
        if math.abs(d) < 2 then
            today = today .. " · en su media de 30 días"
        else
            today = today .. string.format(" · un %d %% por %s de su media de 30 días",
                math.floor(math.abs(d) + 0.5), d < 0 and "debajo" or "encima")
        end
    end
    L[#L + 1] = today
    L[#L + 1] = string.format("Mínimo %s (%s) · Máximo %s (%s)", ns.Money(s.low), ddmm(s.lowDay), ns.Money(s.high), ddmm(s.highDay))
    L[#L + 1] = string.format("Media 7 d %s · 30 d %s · 90 d %s", ns.Money(s.avg7), ns.Money(s.avg30), ns.Money(s.avg90))
    local bands = {}
    if s.sellBand then bands[#bands + 1] = "Se vende más " .. bandTxt(s.sellBand) end
    if s.cheapBand then bands[#bands + 1] = (#bands > 0 and "más barato " or "Más barato ") .. bandTxt(s.cheapBand) end
    if #bands > 0 then L[#L + 1] = table.concat(bands, " · ") end
    if s.soldDay then L[#L + 1] = soldTxt(s.soldDay, s.soldSrc) end
    local an = neutralTxt(PH.GetNeutral(itemID))
    if an then L[#L + 1] = an end
    for _, t in ipairs(PH.DrainLines(itemID, now) or {}) do L[#L + 1] = t end
    return L
end

----------------------------------------------------------------------
-- Modelo del panel (lo que se dibuja, sin dibujarlo)
----------------------------------------------------------------------
local function dayTime(d)    -- AAAAMMDD → hora (mediodía) de ese día
    if not d then return nil end
    return time({ year = math.floor(d / 10000), month = math.floor(d / 100) % 100, day = d % 100, hour = 12 })
end

function PH.Model(itemID, live)
    local s = PH.Get(itemID)
    local it = OroborosDB and OroborosDB.items and OroborosDB.items[itemID] or {}
    local m = { name = ns.DB.ItemName(itemID), quality = it.q, hasHistory = s ~= nil }
    m.today = live or (s and s.today)
    if not s then return m end
    if m.today and s.avg30 and s.avg30 > 0 then
        local d = (m.today / s.avg30 - 1) * 100
        m.diffPct = d >= 0 and math.floor(d + 0.5) or -math.floor(-d + 0.5)
        m.tone = (m.diffPct <= -2 and "good") or (m.diffPct >= 2 and "bad") or "neutral"
    end
    m.stats = {
        { label = "MEDIA 7 D", value = ns.Coin(s.avg7) },
        { label = "MEDIA 30 D", value = ns.Coin(s.avg30) },
        { label = "MEDIA 90 D", value = ns.Coin(s.avg90) },
        { label = "MÍNIMO", value = ns.Coin(s.low), sub = ddmm(s.lowDay) },
        { label = "MÁXIMO", value = ns.Coin(s.high), sub = ddmm(s.highDay) },
    }
    local last = dayTime(s.lastDay)
    m.days, m.weeks = {}, {}
    for k = 1, DAYS do
        m.days[k] = { label = last and date("%d/%m", last - (DAYS - k) * 86400) or "", value = s.days[k] }
    end
    local monday = last and (last - ((tonumber(date("%w", last)) + 6) % 7) * 86400)
    for k = 1, WEEKS do
        m.weeks[k] = { label = monday and ("semana del " .. date("%d/%m", monday - (WEEKS - k) * 7 * 86400)) or "", value = s.weeks[k] }
    end
    local bands = {}
    if s.sellBand then bands[#bands + 1] = "Se vende más " .. bandTxt(s.sellBand) end
    if s.cheapBand then bands[#bands + 1] = (#bands > 0 and "más barato " or "Más barato ") .. bandTxt(s.cheapBand) end
    if s.soldDay then bands[#bands + 1] = soldTxt(s.soldDay, s.soldSrc) end
    m.bandsText = #bands > 0 and table.concat(bands, " · ") or nil
    m.avg30 = s.avg30
    local dl, dnow = PH.DrainLines(itemID, m.today)
    if dl then m.drainText, m.drainNow = table.concat(dl, "\n"), dnow end
    local a = PH.GetNeutral(itemID)
    if a then
        m.anDays = {}
        for k = 1, DAYS do m.anDays[k] = { value = a.days[k] } end
        m.anText = neutralTxt(a)
    end
    return m
end

----------------------------------------------------------------------
-- Ventana
----------------------------------------------------------------------
local W, PAD = 330, 12

local function build()
    if PH.frame then return PH.frame end
    local S = ns.Style
    local f = CreateFrame("Frame", "OroborosPriceFrame", UIParent, "BackdropTemplate")
    f:SetSize(W, 200)
    f:SetFrameStrata("HIGH")
    f:SetMovable(true)
    f:EnableMouse(true)
    f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart", f.StartMoving)
    f:SetScript("OnDragStop", f.StopMovingOrSizing)
    f:SetClampedToScreen(true)
    f:Hide()
    table.insert(UISpecialFrames, "OroborosPriceFrame")   -- se cierra con Escape
    local h = S.Panel(f, "")
    f.icon = h:CreateTexture(nil, "ARTWORK")
    f.icon:SetSize(18, 18)
    f.icon:SetPoint("LEFT", 8, 0)
    h.title:ClearAllPoints()
    h.title:SetPoint("LEFT", f.icon, "RIGHT", 6, 0)
    h.title:SetPoint("RIGHT", -30, 0)

    f.todayLabel = S.Text(f, "label"); f.todayLabel:SetText("HOY")
    f.today = S.Text(f, "big")
    f.diff = S.Text(f, "small")
    f.stat = {}
    for k = 1, 5 do
        f.stat[k] = { label = S.Text(f, "label"), value = S.Text(f, "value"), sub = S.Text(f, "muted") }
    end
    f.div1 = S.Divider(f)
    f.dayTitle = S.Text(f, "label"); f.dayTitle:SetText("PRECIO · 14 DÍAS")
    f.legend = S.Text(f, "muted")
    f.legend:SetText(S.Hex("accent", "— precio") .. "   " .. S.Hex("label", "- - media 30 d"))
    f.legend:SetJustifyH("RIGHT")
    f.dayChart = ns.Chart.New(f, W - 2 * PAD, 96, "line")
    f.weekTitle = S.Text(f, "label"); f.weekTitle:SetText("PRECIO · 13 SEMANAS")
    f.weekChart = ns.Chart.New(f, W - 2 * PAD, 76, "bar")
    f.bands = S.Text(f, "small")
    f.anBands = S.Text(f, "small")
    f.drain = S.Text(f, "small")
    f.noHistory = S.Text(f, "small")
    f.noHistory:SetText("Sin historial todavía: genera el plan (o deja que lo haga el vigilante) y haz /reload.")
    S.Color(f.noHistory, "label")
    PH.frame = f
    return f
end

-- Coloca un elemento debajo del anterior; devuelve la nueva posición vertical
local function place(f, region, y, x, h)
    region:ClearAllPoints()
    region:SetPoint("TOPLEFT", f, "TOPLEFT", x or PAD, y)
    if region.SetWidth and not region.SetData then region:SetWidth(W - 2 * PAD - (x and x - PAD or 0)) end
    region:Show()
    return y - (h or 16)
end

-- Texto que puede ocupar varias líneas: se coloca, se escribe y se mide; el siguiente va justo debajo
local function placeText(f, fs, y, text)
    place(f, fs, y)
    fs:SetText(text)
    local h = fs.GetStringHeight and fs:GetStringHeight() or 0
    if not h or h <= 0 then h = 14 end
    return y - math.ceil(h) - 4
end

local function render(f, m)
    local S = ns.Style
    f.header.title:SetText(m.name or "")
    local r, g, b = 1, 1, 1
    if m.quality and C_Item and C_Item.GetItemQualityColor then
        local ok, qr, qg, qb = pcall(C_Item.GetItemQualityColor, m.quality)
        if ok and qr then r, g, b = qr, qg, qb end
    elseif m.quality and ITEM_QUALITY_COLORS and ITEM_QUALITY_COLORS[m.quality] then
        local q = ITEM_QUALITY_COLORS[m.quality]; r, g, b = q.r, q.g, q.b
    end
    f.header.title:SetTextColor(r, g, b)
    local icon = C_Item and C_Item.GetItemIconByID and C_Item.GetItemIconByID(PH.current) or (GetItemIcon and GetItemIcon(PH.current))
    if icon then f.icon:SetTexture(icon); f.icon:Show() else f.icon:Hide() end

    local y = -38
    y = place(f, f.todayLabel, y, nil, 14)
    f.today:ClearAllPoints(); f.today:SetPoint("TOPLEFT", PAD, y)
    f.today:SetText(m.today and ns.Coin(m.today) or "sin precio")
    S.Color(f.today, m.tone == "good" and "good" or (m.tone == "bad" and "bad" or "value"))
    f.diff:ClearAllPoints(); f.diff:SetPoint("BOTTOMLEFT", f.today, "BOTTOMRIGHT", 10, 2)
    if m.diffPct then
        f.diff:SetText(string.format("%s%d %% frente a su media de 30 días", m.diffPct > 0 and "+" or "", m.diffPct))
        S.Color(f.diff, m.tone == "good" and "good" or (m.tone == "bad" and "bad" or "label"))
        f.diff:Show()
    else
        f.diff:Hide()
    end
    y = y - 32

    local parts = { f.div1, f.dayTitle, f.legend, f.dayChart, f.weekTitle, f.weekChart, f.bands, f.anBands, f.drain }
    if not m.hasHistory then
        for _, s in ipairs(f.stat) do s.label:Hide(); s.value:Hide(); s.sub:Hide() end
        for _, p in ipairs(parts) do p:Hide() end
        y = place(f, f.noHistory, y - 4, nil, 34)
        f:SetHeight(-y + PAD)
        return
    end
    f.noHistory:Hide()

    -- Cifras: 3 columnas (medias) y 2 columnas (mínimo y máximo)
    local colW3, colW2 = (W - 2 * PAD) / 3, (W - 2 * PAD) / 2
    for k, st in ipairs(m.stats) do
        local cell = f.stat[k]
        local row, col, cw = (k <= 3) and 0 or 1, (k <= 3) and (k - 1) or (k - 4), (k <= 3) and colW3 or colW2
        local cx, cy = PAD + col * cw, y - row * 38
        cell.label:ClearAllPoints(); cell.label:SetPoint("TOPLEFT", f, "TOPLEFT", cx, cy); cell.label:SetText(st.label); cell.label:Show()
        cell.value:ClearAllPoints(); cell.value:SetPoint("TOPLEFT", f, "TOPLEFT", cx, cy - 13); cell.value:SetText(st.value); cell.value:Show()
        cell.sub:ClearAllPoints(); cell.sub:SetPoint("BOTTOMLEFT", cell.value, "BOTTOMRIGHT", 6, 1)
        cell.sub:SetText(st.sub or ""); cell.sub:Show()
    end
    y = y - 82

    f.div1:ClearAllPoints(); f.div1:SetPoint("TOPLEFT", PAD, y); f.div1:SetPoint("TOPRIGHT", -PAD, y); f.div1:Show()
    y = y - 10
    f.dayTitle:ClearAllPoints(); f.dayTitle:SetPoint("TOPLEFT", PAD, y); f.dayTitle:Show()
    f.legend:ClearAllPoints(); f.legend:SetPoint("TOPRIGHT", -PAD, y); f.legend:Show()
    y = y - 16
    local money = function(p) return p.label, p.value and ns.Coin(p.value) or "sin datos" end
    local money2 = function(p, q)
        return p.label, (p.value and ns.Coin(p.value) or "sin datos") .. (m.anDays and " (tu casa)" or ""),
            q and ("Aguasnegras " .. (q.value and ns.Coin(q.value) or "sin datos")) or nil
    end
    f.legend:SetText(S.Hex("accent", "— tu casa") .. (m.anDays and ("   " .. S.Hex("alt", "— Aguasnegras")) or "")
        .. "   " .. S.Hex("label", "- - media 30 d"))
    f.dayChart:ClearAllPoints(); f.dayChart:SetPoint("TOPLEFT", PAD, y); f.dayChart:Show()
    f.dayChart:SetData(m.days, m.avg30, money2, m.anDays)
    y = y - 96 - 10
    f.weekTitle:ClearAllPoints(); f.weekTitle:SetPoint("TOPLEFT", PAD, y); f.weekTitle:Show()
    y = y - 16
    f.weekChart:ClearAllPoints(); f.weekChart:SetPoint("TOPLEFT", PAD, y); f.weekChart:Show()
    f.weekChart:SetData(m.weeks, m.avg30, money)
    y = y - 76 - 8
    if m.bandsText then
        y = placeText(f, f.bands, y, "Franjas: " .. m.bandsText)
    else
        f.bands:Hide()
    end
    if m.anText then
        y = placeText(f, f.anBands, y, m.anText)
        S.Color(f.anBands, "alt")
    else
        f.anBands:Hide()
    end
    if m.drainText then
        y = placeText(f, f.drain, y, m.drainText)
        S.Color(f.drain, m.drainNow and "good" or "value")
    else
        f.drain:Hide()
    end
    f:SetHeight(-y + PAD)
end

-- Debajo de la ventana de Oroboros si está abierta (las dos van a la derecha de la subasta);
-- si no, a la derecha de la subasta; si tampoco, en el centro.
function PH.AnchorTarget()
    if ns.Inventory and ns.Inventory.frame and ns.Inventory.frame:IsShown() then return "OroborosInventoryFrame" end
    if ns.UI and ns.UI.frame and ns.UI.frame:IsShown() then return "OroborosFrame" end
    if AuctionHouseFrame and AuctionHouseFrame.IsShown and AuctionHouseFrame:IsShown() then return "AuctionHouseFrame" end
    if ProfessionsFrame and ProfessionsFrame.IsShown and ProfessionsFrame:IsShown() then return "ProfessionsFrame" end
    return nil
end

PH.PROF_GAP = 40      -- px a la derecha de la ventana de profesiones (sus pestañas asoman por ahí)

local function anchor(f)
    f:ClearAllPoints()
    local target = PH.AnchorTarget()
    if target == "OroborosInventoryFrame" then
        f:SetPoint("TOPLEFT", ns.Inventory.frame, "TOPRIGHT", 4, 0)
    elseif target == "OroborosFrame" then
        f:SetPoint("TOPLEFT", ns.UI.frame, "BOTTOMLEFT", 0, -4)
    elseif target == "AuctionHouseFrame" then
        f:SetPoint("TOPLEFT", AuctionHouseFrame, "TOPRIGHT", 4, 0)
    elseif target == "ProfessionsFrame" then
        -- a la derecha, dejando sitio a las pestañas que asoman por ese lado
        f:SetPoint("TOPLEFT", ProfessionsFrame, "TOPRIGHT", PH.PROF_GAP, 0)
    else
        f:SetPoint("CENTER")
    end
end

function PH.Show(itemID, live)
    if not itemID then return end
    local f = build()
    PH.current, PH.live = itemID, live
    render(f, PH.Model(itemID, live))
    anchor(f)
    f:Show()
end

-- Qué profesiones usan el objeto como componente (de ProfessionDB, vía Resumen.lua): "Herrería (3), …"
function PH.Uses(itemID)
    local r = OroborosResumen
    return type(r) == "table" and type(r.uses) == "table" and r.uses[itemID] or nil
end

-- Líneas que Oroboros añade al tooltip. La primera, en corto: valor por unidad (compra directa de este objeto)
-- ±% frente a la media de 30 días y fecha; si es una pila (count > 1), lo que vale entera.
-- Ej.: «Oroboros c/u   38s 24c (1g) +161 %  21/11 · ×20 = 7g 64s». Después, «Lo usan: …». { {izq, der}, … }
function PH.TooltipLines(itemID, name, count)
    local L = {}
    local info = PH.TooltipInfo(itemID, name)
    local S = ns.Style
    if info then
        local right = info.price
        if info.buy and ns.Coin(info.buy) ~= info.price then right = right .. " (" .. ns.Coin(info.buy) .. ")" end
        if info.diffPct then
            right = right .. " " .. S.Hex(info.tone == "good" and "good" or (info.tone == "bad" and "bad" or "label"),
                string.format("%s%d %%", info.diffPct > 0 and "+" or "", info.diffPct))
        end
        if info.t then right = right .. " " .. S.Hex("muted", date("%d/%m", info.t)) end
        if count and count > 1 and info.value then
            right = right .. S.Hex("label", " · ×" .. count .. " = ") .. ns.Coin(info.value * count)
        end
        L[#L + 1] = { "Oroboros c/u", right }
    end
    local uses = PH.Uses(itemID)
    if uses then L[#L + 1] = { "Lo usan", uses } end
    return L
end

-- El historial de un objeto con su precio en vivo si lo hay (Alt+clic y clic en los materiales de una receta)
function PH.ShowItem(id)
    if not id then return end
    local p = ns.DB.GetPrice(id)
    PH.Show(id, p and (p.qty or 0) > 0 and p.min or nil)
end

function PH.Hide()
    if PH.frame then PH.frame:Hide() end
end

-- Para el tooltip del objeto: precio guardado, diferencia con su media de 30 días y compra directa.
-- name: el nombre del objeto que se está viendo (con su sufijo); si hay precio de esa variante, manda.
function PH.TooltipInfo(itemID, name)
    local p = ns.DB.GetPrice(itemID)
    local s = PH.Get(itemID)
    local v = ns.DB.GetVariant(name, itemID)
    local live = p and (p.qty or 0) > 0
    local now = (live and (p.mv or p.min)) or (s and s.today) or (v and v.min)
    if not now then return nil end
    local info = { price = ns.Coin(now), value = now }
    if v then
        info.buy, info.bid, info.t, info.variant = v.min, v.bid, v.t, true
    elseif live then
        info.buy, info.bid, info.t = p.min, p.bid, p.t
    end
    if s and s.avg30 and s.avg30 > 0 then
        local d = (now / s.avg30 - 1) * 100
        info.diffPct = d >= 0 and math.floor(d + 0.5) or -math.floor(-d + 0.5)
        info.tone = (info.diffPct <= -2 and "good") or (info.diffPct >= 2 and "bad") or "neutral"
    end
    return info
end

-- Alt + clic en cualquier objeto (bolsas, banco, enlaces del chat…): su historial, sin estar en la subasta
if hooksecurefunc and HandleModifiedItemClick then
    hooksecurefunc("HandleModifiedItemClick", function(link)
        if not (IsAltKeyDown and IsAltKeyDown()) or type(link) ~= "string" then return end
        PH.ShowItem(tonumber(link:match("item:(%d+)")))
    end)
end

----------------------------------------------------------------------
-- Se abre al seleccionar un objeto en la subasta (la búsqueda que lanza el juego o Auctionator)
----------------------------------------------------------------------
-- Precio en vivo: el más barato de otros vendedores (la primera fila puede ser una subasta propia)
-- rows: { {unitPrice, qty, mine} }
function PH.LivePrice(rows)
    local best
    for _, r in ipairs(rows or {}) do
        if r[1] and r[1] > 0 and (r[2] or 0) > 0 and not r[3] and (not best or r[1] < best) then best = r[1] end
    end
    return best
end

local function remember(rows)
    PH.lastRows = {}
    for i = 1, math.min(5, #rows) do PH.lastRows[i] = rows[i] end
end

PH.lastRaw = nil

-- /oro precio debug: lo que devolvió el juego en la última búsqueda (con puja y compra directa de cada subasta)
function PH.Debug()
    if not PH.lastRows or #PH.lastRows == 0 then ns.Print("sin búsquedas todavía: selecciona un objeto en la subasta.") return end
    ns.Print(string.format("última búsqueda: %s (en vivo %s)", ns.DB.ItemName(PH.current or 0), ns.Money(PH.live)))
    for i, r in ipairs(PH.lastRows) do
        ns.Print(string.format("  %d. %s × %s%s", i, tostring(r[1]), tostring(r[2]), r[3] and " (propia)" or ""))
    end
    for i, r in ipairs(PH.lastRaw or {}) do
        ns.Print(string.format("  subasta %d: ×%s · puja mínima %s · puja actual %s · compra directa %s", i, tostring(r.quantity),
            tostring(r.minBid), tostring(r.bidAmount), tostring(r.buyoutAmount)))
    end
end

ns.On("COMMODITY_SEARCH_RESULTS_UPDATED", function(itemID)
    if not (ns.Scanner and ns.Scanner.ahOpen) or not itemID then return end
    local rows = {}
    for i = 1, C_AuctionHouse.GetNumCommoditySearchResults(itemID) do
        local r = C_AuctionHouse.GetCommoditySearchResultInfo(itemID, i)
        if r then
            rows[#rows + 1] = { r.unitPrice, r.quantity, (r.numOwnerItems or 0) > 0 and r.numOwnerItems == r.quantity }
        end
    end
    remember(rows)
    PH.Show(itemID, PH.LivePrice(rows))
end)

ns.On("ITEM_SEARCH_RESULTS_UPDATED", function(itemKey)
    if not (ns.Scanner and ns.Scanner.ahOpen) or not itemKey or not itemKey.itemID then return end
    local rows, raw = {}, {}
    for i = 1, C_AuctionHouse.GetNumItemSearchResults(itemKey) do
        local r = C_AuctionHouse.GetItemSearchResultInfo(itemKey, i)
        if r and #raw < 8 then
            raw[#raw + 1] = { quantity = r.quantity, minBid = r.minBid, bidAmount = r.bidAmount, buyoutAmount = r.buyoutAmount }
        end
        if r and r.buyoutAmount and r.buyoutAmount > 0 then
            rows[#rows + 1] = { r.buyoutAmount / (r.quantity or 1), r.quantity or 1, r.containsOwnerItem and true or false }
        end
    end
    PH.lastRaw = raw
    if OroborosDB then OroborosDB.searchSample = { t = time(), itemID = itemKey.itemID, rows = raw } end
    -- compra directa y puja más baratas de cada nombre (sufijo) que ha salido, sin contar las tuyas
    local byName = {}
    for i = 1, C_AuctionHouse.GetNumItemSearchResults(itemKey) do
        local r = C_AuctionHouse.GetItemSearchResultInfo(itemKey, i)
        local name = r and type(r.itemLink) == "string" and r.itemLink:match("%[(.-)%]")
        if name and not r.containsOwnerItem then
            local q = r.quantity or 1
            local v = byName[name] or { id = itemKey.itemID, n = 0 }
            byName[name] = v
            if r.buyoutAmount and r.buyoutAmount > 0 and (not v.min or r.buyoutAmount / q < v.min) then v.min = r.buyoutAmount / q end
            if r.minBid and r.minBid > 0 and (not v.bid or r.minBid / q < v.bid) then v.bid = r.minBid / q end
            v.n = v.n + q
        end
    end
    if OroborosDB then for name, v in pairs(byName) do ns.DB.SetVariant(name, v) end end
    table.sort(rows, function(a, b) return a[1] < b[1] end)
    remember(rows)
    PH.Show(itemKey.itemID, PH.LivePrice(rows))
end)

ns.On("AUCTION_HOUSE_CLOSED", PH.Hide)
