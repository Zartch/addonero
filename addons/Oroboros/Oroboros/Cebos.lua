-- Oroboros: muros y cebos (docs/cebos.md). Lógica y datos, sin ventana.
-- Un «muro» es el precio donde empieza el volumen en la lista de la subasta; un «cebo» es una publicación
-- mucho más barata que el muro (error de precio de otro jugador). La regla repite tools/oroboros_cebos.py
-- con las mismas constantes.
local _, ns = ...
local C = {}
ns.Cebos = C

local NEAR_LOW, NEAR_HIGH = 0.80, 1.25   -- el muro, entre el habitual × 0,80 y × 1,25
local BAIT_GAP = 0.25                    -- cebo: a un 25 % o más por debajo del muro
local MIN_UNITS = 100                    -- con menos unidades no hay muro fiable
local MIN_WALL = 10                      -- muro por debajo de 10 cobres: nada
local FLOOR_SHARE = 0.01                 -- lo de debajo del 1 % de lo publicado (o de una hora de ventas) son sueltas

-- Datos guardados en SavedVariables (no existen en las antiguas: se crean al primer uso)
local function store()
    local db = OroborosDB
    if not db then return nil end
    db.cebos = db.cebos or {}
    local s = db.cebos
    s.escaneo = s.escaneo or {}
    s.blanca = s.blanca or {}
    s.negra = s.negra or {}
    s.banco = s.banco or {}
    return s
end

-- Precio donde empieza el volumen en `lad` = { {precio, unidades}, … } de barato a caro: el primer escalón
-- en el que lo acumulado llega a lo que se vende en una hora o al 1 % de lo publicado (y al menos 1 unidad).
-- Devuelve precio, unidades sueltas por debajo (nil, 0 sin lista).
function C.Floor(lad, perHour)
    if type(lad) ~= "table" or #lad == 0 then return nil, 0 end
    local total = 0
    for _, r in ipairs(lad) do total = total + r[2] end
    local need = math.max(1, perHour or 0, FLOOR_SHARE * total)
    local acc = 0
    for _, r in ipairs(lad) do
        if acc + r[2] >= need then return r[1], acc end
        acc = acc + r[2]
    end
    local last = lad[#lad]
    return last[1], acc - last[2]
end

-- Muro y cebos de `lad` (de barato a caro) con `usual` = precio habitual (media de 7 días).
-- nil si no hay muro fiable; si lo hay, { muro, ceboMin, ceboMax, units, ahorro } (sin cebos: units 0, ahorro 0).
function C.Detect(lad, usual, perHour)
    if type(lad) ~= "table" or #lad == 0 or not usual or usual == 0 then return nil end
    local total = 0
    for _, r in ipairs(lad) do total = total + r[2] end
    if total < MIN_UNITS then return nil end
    local wall = C.Floor(lad, perHour)
    if not wall or wall < MIN_WALL or wall < usual * NEAR_LOW or wall > usual * NEAR_HIGH then return nil end
    local limit = wall * (1 - BAIT_GAP)
    local lo, hi, units, saved
    units, saved = 0, 0
    for _, r in ipairs(lad) do
        if r[1] <= limit then
            lo = (lo and lo < r[1]) and lo or r[1]
            hi = (hi and hi > r[1]) and hi or r[1]
            units = units + r[2]
            saved = saved + (wall - r[1]) * r[2]
        end
    end
    return { muro = math.floor(wall), ceboMin = lo and math.floor(lo), ceboMax = hi and math.floor(hi),
             units = math.floor(units), ahorro = math.floor(saved + 0.5) }
end

-- Precio habitual (avg7) y ventas por hora (vendidasDia / 24, solo con fuente alta o media) del resumen.
-- nil, 0 sin resumen.
function C.Inputs(itemID, mk)
    local r = OroborosResumen
    local m = type(r) == "table" and type(r.markets) == "table" and r.markets[mk or ns.MarketKey()]
    local p = m and itemID and ns.PriceHistory and ns.PriceHistory.Parse(m[itemID])
    if not p then return nil, 0 end
    local perHour = 0
    if (p.soldSrc == "alta" or p.soldSrc == "media") and p.soldDay then perHour = p.soldDay / 24 end
    return p.avg7, perHour
end

-- ¿Se apila? Si la función no existe en este cliente o no sabe, se trata como apilable.
local function stackable(itemID)
    if C_Item and C_Item.GetItemMaxStackSizeByID then
        local ok, n = pcall(C_Item.GetItemMaxStackSizeByID, itemID)
        if ok and type(n) == "number" and n <= 1 then return false end
    end
    return true
end

-- Tras un escaneo completo: `byItem[itemID] = { {precio, unidades}, … }` (sin ordenar). Guarda los objetos
-- apilables con cebo en OroborosDB.cebos.escaneo[mk]. Sin resumen de ese mercado no hay precio habitual: no
-- guarda nada (un dato vacío con hora nueva taparía la foto de la API).
function C.FromScan(byItem, mk)
    local s = store()
    if not s or type(byItem) ~= "table" then return end
    mk = mk or ns.MarketKey()
    local r = OroborosResumen
    if not (type(r) == "table" and type(r.markets) == "table" and r.markets[mk]) then return end
    local items = {}
    for itemID, lad in pairs(byItem) do
        local usual, perHour = C.Inputs(itemID, mk)
        if usual and stackable(itemID) then
            table.sort(lad, function(a, b) return a[1] < b[1] end)
            local d = C.Detect(lad, usual, perHour)
            if d and d.units > 0 then items[itemID] = d end
        end
    end
    s.escaneo[mk] = { t = time(), items = items }
end

-- "muro;ceboMin;ceboMax;unidades;ahorro" -> tabla
local function parseItem(str)
    if type(str) ~= "string" then return nil end
    local f = {}
    for v in (str .. ";"):gmatch("([^;]*);") do f[#f + 1] = tonumber(v) end
    if not f[1] or not f[4] then return nil end      -- línea mal formada: se descarta
    return { muro = f[1], ceboMin = f[2], ceboMax = f[3], units = f[4], ahorro = f[5] }
end

-- Lo más reciente entre el escaneo guardado y la foto de la API de Resumen.lua: { t, src, items } o nil.
function C.Current(mk)
    mk = mk or ns.MarketKey()
    local best
    local e = OroborosDB and OroborosDB.cebos and OroborosDB.cebos.escaneo and OroborosDB.cebos.escaneo[mk]
    if e and e.t then best = { t = e.t, src = "escaneo", items = e.items or {} } end
    local r = OroborosResumen
    local a = type(r) == "table" and type(r.cebos) == "table" and r.cebos[mk]
    if type(a) == "table" and a.t and (not best or a.t > best.t) then
        local items = {}
        for id, str in pairs(a.items or {}) do items[id] = parseItem(str) end     -- las mal formadas quedan en nil
        best = { t = a.t, src = "api", items = items }
    end
    return best
end

-- Parte (en %) de las horas de los últimos 7 días con cebos (solo la calcula Python)
function C.Freq(itemID, mk)
    local r = OroborosResumen
    local a = type(r) == "table" and type(r.cebos) == "table" and r.cebos[mk or ns.MarketKey()]
    local f = type(a) == "table" and type(a.freq) == "table" and a.freq[itemID]
    return type(f) == "number" and f or nil
end

-- Listas del usuario: "blanca" (siempre vigilar), "negra" (ignorar) o nil (quitar). Nunca en las dos.
function C.SetList(itemID, lista)
    local s = store()
    if not s or not itemID then return end
    s.blanca[itemID], s.negra[itemID] = nil, nil
    if lista == "blanca" or lista == "negra" then s[lista][itemID] = true end
end

function C.ListOf(itemID)
    local s = OroborosDB and OroborosDB.cebos
    if not s or not itemID then return nil end
    if s.blanca and s.blanca[itemID] then return "blanca" end
    if s.negra and s.negra[itemID] then return "negra" end
    return nil
end

-- Personaje «banco»: el que recibe el aviso de cebos al entrar (los cebos se compran para consumo propio)
function C.IsBank()
    local s = OroborosDB and OroborosDB.cebos
    return (s and s.banco and s.banco[ns.CharKey()]) == true
end

function C.SetBank(on)
    local s = store()
    if s then s.banco[ns.CharKey()] = on and true or nil end
end

----------------------------------------------------------------------
-- Ventana, aviso al entrar y compra (la ventana está en CebosPanel.lua)
----------------------------------------------------------------------
local ALERT_MAX_AGE = 5400                   -- el aviso solo vale con un dato de menos de 90 min
C.ALERT_MAX_AGE = ALERT_MAX_AGE              -- la ventana usa el mismo límite para el «dato antiguo»

local function byAhorro(a, b)
    if (a.ahorro or 0) ~= (b.ahorro or 0) then return (a.ahorro or 0) > (b.ahorro or 0) end
    return a.itemID < b.itemID
end

local function listIDs(name)
    local s = OroborosDB and OroborosDB.cebos
    local out = {}
    for id in pairs((s and s[name]) or {}) do out[#out + 1] = id end
    return out
end

-- Filas de la ventana: { blanca = {…}, resto = {…}, negra = {…} }, cada una { itemID, muro, ceboMin, ceboMax,
-- units, ahorro, freq } y ordenadas por ahorro. La blanca lleva todos sus objetos (sin cebo: units 0 y muro =
-- mínimo del precio guardado); resto y negra, solo los que tienen cebo.
function C.Rows(mk)
    mk = mk or ns.MarketKey()
    local cur = C.Current(mk)
    local items = cur and cur.items or {}
    local function row(id, d)
        return { itemID = id, muro = d.muro, ceboMin = d.ceboMin, ceboMax = d.ceboMax,
                 units = d.units or 0, ahorro = d.ahorro or 0, freq = C.Freq(id, mk) }
    end
    local out = { blanca = {}, resto = {}, negra = {} }
    for _, id in ipairs(listIDs("blanca")) do
        local d = items[id]
        if not d then
            local p = ns.DB.GetPrice(id, mk)
            d = { muro = p and p.min or nil, units = 0, ahorro = 0 }
        end
        out.blanca[#out.blanca + 1] = row(id, d)
    end
    for id, d in pairs(items) do
        if (d.units or 0) > 0 then
            local l = C.ListOf(id)
            if l == "negra" then out.negra[#out.negra + 1] = row(id, d)
            elseif l == nil then out.resto[#out.resto + 1] = row(id, d) end
        end
    end
    for _, t in pairs(out) do table.sort(t, byAhorro) end
    return out
end

local function priceText(d)
    if d.ceboMin and d.ceboMax and d.ceboMin ~= d.ceboMax then
        return ns.Money(d.ceboMin) .. "-" .. ns.Money(d.ceboMax)
    end
    return ns.Money(d.ceboMax)
end

-- Texto del aviso al entrar, o nil. Solo con el banco, un dato de hace como mucho ALERT_MAX_AGE segundos y
-- algún cebo de la lista blanca.
function C.LoginAlert(now)
    if not C.IsBank() then return nil end
    local cur = C.Current()
    if not cur or (now or time()) - cur.t > ALERT_MAX_AGE then return nil end
    local list = {}
    for id, d in pairs(cur.items) do
        if (d.units or 0) > 0 and C.ListOf(id) == "blanca" then list[#list + 1] = { id = id, d = d } end
    end
    if #list == 0 then return nil end
    table.sort(list, function(a, b)
        if (a.d.ahorro or 0) ~= (b.d.ahorro or 0) then return (a.d.ahorro or 0) > (b.d.ahorro or 0) end
        return a.id < b.id
    end)
    local best = list[1]
    local when = string.format("%s de las %s", cur.src == "escaneo" and "escaneo" or "foto", date("%H:%M", cur.t))
    if #list == 1 then
        return string.format("%s a %s (muro %s), %s. /oro cebos", ns.DB.ItemName(best.id), priceText(best.d),
            ns.Money(best.d.muro), when)
    end
    return string.format("%d cebos de tu lista (el mejor: %s a %s), %s. /oro cebos", #list, ns.DB.ItemName(best.id),
        priceText(best.d), when)
end

-- Comprar solo añade una línea a la cola; la compra real es un clic en «Siguiente».
function C.Buy(itemID, mk)
    local cur = C.Current(mk)
    local d = cur and cur.items[itemID]
    if not d or (d.units or 0) <= 0 or not d.ceboMax then return false end
    for _, a in ipairs(ns.Queue.Items()) do          -- ya hay uno pendiente en la cola
        if a.op == "BUY" and a.itemID == itemID and a.done < a.qty then return false end
    end
    ns.Queue.Import(string.format("BUY %d %d %d", itemID, d.units, d.ceboMax), true)
    return true
end

-- A los 5 s de entrar: si hay aviso, al chat y se abre la ventana
function C.ScheduleLoginAlert()
    if not (C_Timer and C_Timer.After) then return end
    C_Timer.After(5, function()
        local ok, text = pcall(C.LoginAlert, time())
        if not ok then ns.Print("cebos: " .. tostring(text)) return end
        if text and ns.Cfg("avisoCebos") ~= 0 then
            ns.Print(text)
            if ns.CebosPanel then
                local ok2, err = pcall(ns.CebosPanel.Show)
                if not ok2 then ns.Print("cebos: " .. tostring(err)) end
            end
        end
    end)
end

ns.On("PLAYER_LOGIN", function() C.ScheduleLoginAlert() end)
