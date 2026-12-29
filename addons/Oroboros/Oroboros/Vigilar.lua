-- Oroboros: vigilados. Objetos con un precio objetivo: avisa al entrar si alguno está a ese precio o menos.
-- La lista sale de dos sitios: los pergaminos de recetas que ganan dinero (los calcula el plan fuera del juego,
-- tools/oroboros_plan.py → Recetas.lua) y los que añades a mano con /oro vigilar. Solo avisa: se compra a mano.
local _, ns = ...
local V = {}
ns.Vigilar = V

local MAX_AGE = 5400                 -- el aviso solo vale con un precio de menos de 90 min
V.MAX_AGE = MAX_AGE

local function store()
    if not OroborosDB then return nil end
    OroborosDB.vigilar = OroborosDB.vigilar or {}          -- { [itemID] = objetivo en cobre }
    return OroborosDB.vigilar
end

local function planned(mk)
    local r = OroborosRecetas
    if type(r) ~= "table" or type(r.vigilar) ~= "table" then return {}, nil end
    if r.market and mk and r.market ~= mk then return {}, nil end      -- el plan es de otra casa
    return r.vigilar, r.t
end

-- Filas: { itemID, target, price, t, src ("foto" o "escaneo"), manual, units, recipe, hit }. Lo que pones a mano
-- manda sobre el objetivo del plan. El precio es el más reciente entre el del plan y tu último escaneo.
function V.Rows(mk)
    mk = mk or ns.MarketKey()
    local auto, t0 = planned(mk)
    local out, seen = {}, {}
    local function add(id, target, w, manual)
        if seen[id] or not target then return end
        seen[id] = true
        local price, t, src = w and w.price, t0, "foto"
        local p = ns.DB.GetPrice(id, mk)
        if p and p.min and (p.t or 0) > (t or 0) then price, t, src = p.min, p.t, "escaneo" end
        out[#out + 1] = { itemID = id, target = target, price = price, t = t, src = src, manual = manual,
                          units = w and w.units, recipe = w and w.recipe,
                          hit = price ~= nil and price <= target }
    end
    for id, target in pairs((OroborosDB and OroborosDB.vigilar) or {}) do add(id, target, auto[id], true) end
    for id, w in pairs(auto) do add(id, w.target, w, false) end
    table.sort(out, function(a, b)
        if a.hit ~= b.hit then return a.hit end
        if a.hit then                                   -- lo más rebajado frente a su objetivo, primero
            local ra, rb = a.price / a.target, b.price / b.target
            if ra ~= rb then return ra < rb end
        end
        return a.itemID < b.itemID
    end)
    return out
end

function V.Set(itemID, target)
    local s = store()
    if s and itemID then s[itemID] = target end
end

-- Los que están a su objetivo con un precio reciente
function V.Hits(now, mk)
    local out = {}
    for _, r in ipairs(V.Rows(mk)) do
        if r.hit and r.t and (now or time()) - r.t <= MAX_AGE then out[#out + 1] = r end
    end
    return out
end

-- Texto del aviso al entrar, o nil
function V.LoginAlert(now)
    local hits = V.Hits(now)
    if #hits == 0 then return nil end
    local b = hits[1]
    local when = string.format("%s de las %s", b.src, date("%H:%M", b.t))
    if #hits == 1 then
        return string.format("%s a %s (objetivo %s), %s. /oro vigilar", ns.DB.ItemName(b.itemID),
            ns.Money(b.price), ns.Money(b.target), when)
    end
    return string.format("%d vigilados a buen precio (el mejor: %s a %s), %s. /oro vigilar", #hits,
        ns.DB.ItemName(b.itemID), ns.Money(b.price), when)
end

local LIST_MAX = 12

function V.Command(rest)
    rest = rest or ""
    local linked = tonumber(rest:match("item:(%d+)"))
    local id = linked or tonumber(rest:match("^%s*(%d+)"))
    if id then
        -- lo que queda tras el objeto: el enlace entero o el número del principio
        local tail = linked and rest:gsub("|c.-|r", "") or rest:gsub("^%s*%d+", "")
        if tail:lower():find("quitar") then
            V.Set(id, nil)
            ns.Print(ns.DB.ItemName(id) .. ": ya no lo vigilo.")
            return
        end
        local txt = (tail:match("([%d%.,]+)") or ""):gsub(",", ".")
        local gold = tonumber(txt)
        if not gold or gold <= 0 then ns.Print("uso: /oro vigilar <objeto> <oros> | <objeto> quitar") return end
        V.Set(id, math.floor(gold * 10000 + 0.5))
        ns.Print(string.format("Vigilo %s: aviso a %s o menos.", ns.DB.ItemName(id), ns.Money(gold * 10000)))
        return
    end
    local rows = V.Rows()
    if #rows == 0 then
        ns.Print("Sin vigilados: salen al generar el plan, o añade uno con /oro vigilar <objeto> <oros>.")
        return
    end
    local hits = 0
    for _, r in ipairs(rows) do if r.hit then hits = hits + 1 end end
    ns.Print(string.format("Vigilados: %d, %d a su objetivo.", #rows, hits))
    for i, r in ipairs(rows) do
        if i > LIST_MAX then ns.PrintPlain(string.format("  … y %d más (en el panel de escritorio).", #rows - LIST_MAX)) break end
        ns.PrintPlain(string.format("  %s%s: %s, objetivo %s%s", r.hit and "» " or "", ns.DB.ItemName(r.itemID),
            r.price and ns.Money(r.price) or "no hay a la venta", ns.Money(r.target),
            r.units and r.price and string.format(" (se paga con %d)", r.units) or ""))
    end
end

-- A los 6 s de entrar (después del aviso de cebos): una línea en el chat si hay algo a su objetivo
function V.ScheduleLoginAlert()
    if not (C_Timer and C_Timer.After) then return end
    C_Timer.After(6, function()
        local ok, text = pcall(V.LoginAlert, time())
        if not ok then ns.Print("vigilar: " .. tostring(text)) return end
        if text and ns.Cfg("avisoVigilar") ~= 0 then ns.Print(text) end
    end)
end

ns.On("PLAYER_LOGIN", function() V.ScheduleLoginAlert() end)
