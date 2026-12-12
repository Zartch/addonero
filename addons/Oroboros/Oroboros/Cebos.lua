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
-- apilables con cebo en OroborosDB.cebos.escaneo[mk].
function C.FromScan(byItem, mk)
    local s = store()
    if not s or type(byItem) ~= "table" then return end
    mk = mk or ns.MarketKey()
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
        for id, str in pairs(a.items or {}) do items[id] = parseItem(str) end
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

-- Personaje que hace de banco de cebos (compra para revender)
function C.IsBank()
    local s = OroborosDB and OroborosDB.cebos
    return (s and s.banco and s.banco[ns.CharKey()]) == true
end

function C.SetBank(on)
    local s = store()
    if s then s.banco[ns.CharKey()] = on and true or nil end
end
