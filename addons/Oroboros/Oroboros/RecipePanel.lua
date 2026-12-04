-- Oroboros: desglose de la receta seleccionada en la ventana de profesiones, comprando y vendiendo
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

-- Texto de un lado (tu casa o Aguasnegras), una línea por material y luego producir, vender y ventas
function RP.SideText(c)
    local S = ns.Style
    if not c then return nil end
    if not c.cost then
        return S.Hex("label", "No se puede hacer allí: falta " .. (c.missing or "algún material") .. ".")
    end
    local L, sum = {}, {}
    for _, p in ipairs(c.parts or {}) do
        local line = "- " .. num(p.n) .. "× " .. p.name .. ": " .. ns.Coin(p.unit * p.n)
        if p.n ~= 1 then line = line .. S.Hex("muted", " (" .. ns.Coin(p.unit) .. "/u)") end
        if p.how and p.how ~= "" then line = line .. S.Hex("muted", " " .. p.how) end
        L[#L + 1] = line
        sum[#sum + 1] = ns.Coin(p.unit * p.n)
    end
    L[#L + 1] = "Producir: " .. (#sum > 1 and (table.concat(sum, " + ") .. " = ") or "") .. ns.Coin(c.cost)
        .. S.Hex("muted", " por fabricación" .. ((c.crafts or 1) > 1 and (", ×" .. c.crafts) or ""))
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
    L[#L + 1] = signed(c.profit) .. S.Hex("muted", " por fabricación")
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

-- Texto que puede ocupar varias líneas: se coloca, se escribe y se mide; el siguiente va justo debajo
local function put(f, fs, y, text, gap)
    fs:ClearAllPoints()
    fs:SetPoint("TOPLEFT", f, "TOPLEFT", PAD, y)
    fs:SetWidth(W - 2 * PAD)
    fs:SetText(text)
    fs:Show()
    local h = fs.GetStringHeight and fs:GetStringHeight() or 0
    if not h or h <= 0 then h = 14 end
    return y - math.ceil(h) - (gap or 6)
end

local function title(name, c)
    if not c then return name end
    return name .. "  " .. (c.cost and signed(c.total) .. ns.Style.Hex("muted", " total") or ns.Style.Hex("muted", "no se puede"))
end

function RP.Show(recipeID)
    local f = build()
    local d = data(recipeID)
    local pf = ProfessionsFrame
    f:ClearAllPoints()
    if pf then f:SetPoint("TOPLEFT", pf, "TOPRIGHT", 4, 0) else f:SetPoint("CENTER") end
    local home = ns.MarketKey and ns.MarketKey():match("%-(%a+)$")
    local homeName = ({ Alliance = "Alianza", Horde = "Horda", Neutral = "Aguasnegras" })[home or ""] or "Tu casa"
    local y = -36
    RP.current = recipeID
    if not d then
        f.header.title:SetText("Oroboros")
        f.homeTitle:Hide(); f.anTitle:Hide(); f.an:Hide(); f.foot:Hide()
        y = put(f, f.home, y, ns.Style.Hex("label", "Sin desglose para esta receta: el plan solo calcula las que sabe "
            .. "alguno de tus personajes y dan un objeto que se vende en subasta. Genera el plan y haz /reload."))
        f:SetHeight(-y + PAD)
        f:Show()
        return
    end
    f.header.title:SetText(d.name or "Oroboros")
    y = put(f, f.homeTitle, y, title(homeName, d.home), 4)
    y = put(f, f.home, y, RP.SideText(d.home) or "", 10)
    if d.an then
        y = put(f, f.anTitle, y, title("Aguasnegras", d.an), 4)
        y = put(f, f.an, y, RP.SideText(d.an), 10)
    else
        f.anTitle:Hide(); f.an:Hide()
    end
    local when = OroborosRecetas.t and date and date("%d/%m %H:%M", OroborosRecetas.t) or "?"
    y = put(f, f.foot, y, "Ganancia total: la tanda que propone el plan (" .. (d.char or "?") .. "). Aguasnegras es solo "
        .. "para comparar: no cuenta el viaje (7:20 y 11s 34c). Plan del " .. when .. ".", 0)
    f:SetHeight(-y + PAD)
    f:Show()
end

-- Enganche a la ventana de profesiones (se carga aparte, Blizzard_Professions). Cada camino, protegido:
-- en Forever puede faltar alguno.
local function onSelect(_, info)
    if type(info) == "table" and info.recipeID then RP.Show(info.recipeID) end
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
