-- Oroboros: desglose de la receta seleccionada, debajo de la ventana de profesiones, comprando y vendiendo
-- en tu casa y en Aguasnegras. Solo muestra: los números los calcula el plan fuera del juego
-- (tools/oroboros_plan.py → Recetas.lua), los mismos que la pestaña Recetas de la página.
local _, ns = ...
local RP = {}
ns.RecipePanel = RP

local W, PAD = 300, 10

local function data(recipeID)
    local r = OroborosRecetas
    return type(r) == "table" and type(r.recipes) == "table" and r.recipes[recipeID] or nil
end

local function num(x)
    if x >= 10 then return tostring(math.floor(x + 0.5)) end
    return (string.format("%.1f", x):gsub("%.0$", ""))
end

-- dinero con signo y color: verde si gana, rojo si pierde
local function signed(c)
    local S = ns.Style
    if not c then return "—" end
    if c < 0 then return S.Hex("bad", "-" .. ns.Coin(-c)) end
    return S.Hex("good", "+" .. ns.Coin(c))
end

-- Maestro cocinero (talento de legado): lo que ganaría la receta con otros puntos. cook viene de Recetas.lua.
local function cookLine(cook)
    if type(cook) ~= "table" then return nil end
    local now, L = cook.now or 0, {}
    if now == 0 then
        L[1] = "1 punto " .. signed(cook.p1)
    else
        L[1] = "sin él " .. signed(cook.p0)
    end
    if now < 5 then L[#L + 1] = "5 puntos " .. signed(cook.p5) end
    return (now == 0 and "Con Maestro cocinero: " or ("Maestro cocinero (tienes " .. now .. "): ")) .. table.concat(L, " · ")
        .. (cook.sure and "" or ns.Style.Hex("muted", " (sin confirmar: no es comida)"))
end

-- Texto de un lado (tu casa o Aguasnegras), una línea por material y luego producir, vender y ventas.
-- cook, solo en tu casa y en recetas de cocina: la línea de Maestro cocinero
function RP.SideText(c, cook)
    local S = ns.Style
    if not c then return nil end
    if not c.cost then
        return S.Hex("label", "No se puede hacer allí: falta " .. (c.missing or "algún material") .. ".")
    end
    local L = {}
    for _, p in ipairs(c.parts or {}) do
        local line = "- " .. num(p.n) .. "× " .. p.name .. ": " .. ns.Coin(p.unit * p.n)
        if p.n ~= 1 then line = line .. S.Hex("muted", " (" .. ns.Coin(p.unit) .. "/u)") end
        if p.how and p.how ~= "" then line = line .. S.Hex("muted", " " .. p.how) end
        L[#L + 1] = line
    end
    L[#L + 1] = "Producir: " .. ns.Coin(c.cost) .. S.Hex("muted", " por fabricación")
    local dep = c.deposit and c.deposit >= 1 and (", depósito " .. ns.Coin(c.deposit)) or ""
    L[#L + 1] = "Vender: " .. (c.sell and ns.Coin(c.sell) or "—") .. "/u"
        .. S.Hex("muted", " (" .. (c.net and ns.Coin(c.net) or "—") .. " tras la comisión" .. dep .. ")")
    local v
    if c.vol and c.vol > 0 then
        v = "Se venden ~" .. num(c.vol) .. " al día" .. (c.volTxt and (" (" .. c.volTxt .. ")") or "")
        if c.units then v = v .. " · tus " .. num(c.units) .. " en ~" .. math.max(1, math.floor(c.units / c.vol * 24 + 0.5)) .. " h" end
    else
        v = "Ventas al día sin medir"
    end
    if c.band then v = v .. " · se vende más de " .. (c.band * 4) .. " a " .. (c.band * 4 + 4) .. " h" end
    L[#L + 1] = S.Hex("label", v)
    -- solo el resultado: el total de la tanda va entre paréntesis en la cabecera y el depósito perdido, en Vender
    L[#L + 1] = "Ganancia: " .. signed(c.profit) .. S.Hex("muted", " por fabricación")
    L[#L + 1] = cookLine(cook)
    return table.concat(L, "\n")
end

local function build()
    if RP.frame then return RP.frame end
    local S = ns.Style
    local parent = ProfessionsFrame or UIParent
    local f = CreateFrame("Frame", "OroborosRecipeFrame", parent, "BackdropTemplate")
    f:SetSize(W, 200)
    f:SetFrameStrata("HIGH")
    f:SetClampedToScreen(true)
    f:Hide()
    S.Panel(f, "Oroboros")
    f.homeTitle = S.Text(f, "title")
    f.home = S.Text(f, "small")
    f.anTitle = S.Text(f, "title")
    f.an = S.Text(f, "small")
    f.foot = S.Text(f, "muted")
    RP.frame = f
    return f
end

-- Texto que puede ocupar varias líneas: se coloca en (x, y) con ese ancho, se escribe y se mide.
-- Devuelve la posición vertical justo debajo.
local function put(f, fs, x, y, w, text, gap)
    fs:ClearAllPoints()
    fs:SetPoint("TOPLEFT", f, "TOPLEFT", x, y)
    fs:SetWidth(w)
    fs:SetText(text)
    fs:Show()
    local h = fs.GetStringHeight and fs:GetStringHeight() or 0
    if not h or h <= 0 then h = 14 end
    return y - math.ceil(h) - (gap or 6)
end

local function title(name, c)
    if not c then return name end
    if not c.cost then return name .. "  " .. ns.Style.Hex("muted", "no se puede") end
    -- arriba lo que gana cada fabricación; el total de la tanda, entre paréntesis
    local tot = (c.total and (c.crafts or 1) > 1) and ns.Style.Hex("muted", " (") .. signed(c.total)
        .. ns.Style.Hex("muted", " ×" .. c.crafts .. ")") or ""
    return name .. "  " .. signed(c.profit) .. ns.Style.Hex("muted", " c/u") .. tot
end

RP.COLUMNS_MIN = 560    -- con menos ancho, tu casa y Aguasnegras van una debajo de otra

function RP.Show(recipeID)
    local f = build()
    local d = data(recipeID)
    local pf = ProfessionsFrame
    -- debajo de la ventana de profesiones y con su ancho (a la derecha están sus pestañas)
    local width = pf and pf.GetWidth and pf:GetWidth() or nil
    if not width or width < W then width = W end
    f:ClearAllPoints()
    if pf then f:SetPoint("TOPLEFT", pf, "BOTTOMLEFT", 0, -4) else f:SetPoint("CENTER") end
    f:SetWidth(width)
    local inner = width - 2 * PAD
    local home = ns.MarketKey and ns.MarketKey():match("%-(%a+)$")
    local homeName = ({ Alliance = "Alianza", Horde = "Horda", Neutral = "Aguasnegras" })[home or ""] or "Tu casa"
    local top = -36
    RP.current = recipeID
    if not d then
        f.header.title:SetText("Oroboros")
        f.homeTitle:Hide(); f.anTitle:Hide(); f.an:Hide(); f.foot:Hide()
        local y = put(f, f.home, PAD, top, inner, ns.Style.Hex("label", "Sin desglose para esta receta: el plan solo calcula "
            .. "las que sabe alguno de tus personajes y dan un objeto que se vende en subasta. Genera el plan y haz /reload."))
        f:SetHeight(-y + PAD)
        f:Show()
        return
    end
    f.header.title:SetText("Oroboros · " .. (d.name or ""))
    local cols = d.an and width >= RP.COLUMNS_MIN
    local colW = cols and (inner - PAD) / 2 or inner
    local y = put(f, f.homeTitle, PAD, top, colW, title(homeName, d.home), 4)
    y = put(f, f.home, PAD, y, colW, RP.SideText(d.home, d.cook) or "", 10)
    if d.an then
        local x, y2 = PAD, y
        if cols then x, y2 = PAD * 2 + colW, top end
        y2 = put(f, f.anTitle, x, y2, colW, title("Aguasnegras", d.an), 4)
        y2 = put(f, f.an, x, y2, colW, RP.SideText(d.an), 10)
        y = math.min(y, y2)
    else
        f.anTitle:Hide(); f.an:Hide()
    end
    local when = OroborosRecetas.t and date and date("%d/%m %H:%M", OroborosRecetas.t) or "?"
    y = put(f, f.foot, PAD, y, inner, "Entre paréntesis, la tanda que propone el plan (" .. (d.char or "?") .. "). Aguasnegras es "
        .. "solo para comparar: no cuenta el viaje (7:20 y 11s 34c). Plan del " .. when .. ".", 0)
    f:SetHeight(-y + PAD)
    f:Show()
end

-- Enganche a la ventana de profesiones (se carga aparte, Blizzard_Professions). Cada camino, protegido:
-- en Forever puede faltar alguno.
-- Clic en un material o en lo que sale de la receta: su historial, igual que con Alt+clic.
-- No se busca cada botón por su nombre (cambian entre versiones y en Forever pueden faltar): se engancha todo lo
-- que hay en la receta y, al soltar el clic, el objeto es el que enseña el tooltip de ese botón.
function RP.ItemUnder(btn)
    local tt = GameTooltip
    if not (tt and tt.IsOwned and tt.GetItem and tt:IsOwned(btn)) then return nil end
    local _, link = tt:GetItem()
    return type(link) == "string" and tonumber(link:match("item:(%d+)")) or nil
end

local function onMouseUp(btn, button)
    -- con Mayús/Ctrl/Alt manda lo del juego (enlazar, probarse…); Alt+clic ya abre el historial por su lado
    if button ~= "LeftButton" or (IsModifierKeyDown and IsModifierKeyDown()) then return end
    local id = RP.ItemUnder(btn)
    if id and ns.PriceHistory then ns.PriceHistory.ShowItem(id) end
end

RP.clickHooked = setmetatable({}, { __mode = "k" })
function RP.HookClicks(frame, depth)
    depth = depth or 0
    if not frame or depth > 8 or not frame.GetChildren then return end
    if InCombatLockdown and InCombatLockdown() then return end
    -- lo protegido (el botón de fabricar) ni se toca: el clic de fabricar es del jugador y de nadie más
    for _, ch in ipairs({ frame:GetChildren() }) do
        if not RP.clickHooked[ch] and ch.HookScript and ch.IsMouseEnabled and ch:IsMouseEnabled()
                and not (ch.IsProtected and ch:IsProtected()) then
            if pcall(ch.HookScript, ch, "OnMouseUp", onMouseUp) then RP.clickHooked[ch] = true end
        end
        RP.HookClicks(ch, depth + 1)
    end
end

local function onSelect(_, info)
    if type(info) == "table" and info.recipeID then RP.Show(info.recipeID) end
    -- los huecos de materiales se crean al elegir la receta: se repasa cada vez (los ya enganchados se saltan)
    local pf = ProfessionsFrame
    RP.HookClicks(pf and pf.CraftingPage and pf.CraftingPage.SchematicForm)
end

function RP.Hook()
    local pf = ProfessionsFrame
    if RP.hooked or not pf then return end
    local form = pf.CraftingPage and pf.CraftingPage.SchematicForm
    if form and type(form.Init) == "function" then
        hooksecurefunc(form, "Init", onSelect)
        RP.hooked = true
    elseif EventRegistry and EventRegistry.RegisterCallback then
        RP.hooked = pcall(EventRegistry.RegisterCallback, EventRegistry,
            "ProfessionsRecipeListMixin.Event.OnRecipeSelected", onSelect, RP)
    end
    if RP.hooked and pf.HookScript then
        pf:HookScript("OnHide", function() if RP.frame then RP.frame:Hide() end end)
    end
end

ns.On("ADDON_LOADED", function(name)
    if name == "Blizzard_Professions" then RP.Hook() end
end)
ns.On("TRADE_SKILL_SHOW", function() RP.Hook() end)
