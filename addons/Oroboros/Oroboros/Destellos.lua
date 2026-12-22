-- Oroboros: destellos sobre la planta o la veta que tienes al lado (/oro destellos).
-- El juego tiene una «tecla de interacción» que elige sola el objeto más cercano con el que puedes interactuar
-- (unidad "softinteract") y le pone una placa con el icono de lo que es. Aquí se mira ese icono: si es de recoger
-- hierbas o de picar, se dibujan destellos sobre su placa. Solo se usan funciones normales del juego.
-- Límites del juego: brilla un solo objeto a la vez, y las plantas no se eligen a más de unas 15 yardas.
-- Para que el juego elija objetos en todo tu alrededor hay que cambiar cuatro ajustes suyos: se guarda lo que
-- había (OroborosDB.destellos.saved) y se devuelve al apagar. No se toca la placa de los cadáveres ni la de los PNJ.
local _, ns = ...
local D = {}
ns.Destellos = D

local RANGE = 30
-- { ajuste, valor, mínimo que ya vale }
local WANTED = {
    { "softTargetInteract", "3" },              -- la tecla de interacción, encendida
    { "SoftTargetIconGameObject", "1" },        -- con icono sobre los objetos: es lo que dice si es hierba o veta
    { "SoftTargetInteractArc", "2" },           -- en todo tu alrededor, no solo delante
    { "SoftTargetInteractRange", tostring(RANGE), 15 },
}
local STAR = "Interface\\Cooldown\\star4"
local COLOR = { herb = { 0.55, 1, 0.45 }, mine = { 1, 0.85, 0.4 } }
-- dónde va cada destello respecto al centro de la placa, su tamaño y cuánto tarda su parpadeo
local SPOTS = { { 0, 6, 34, 0.9 }, { -16, -4, 20, 0.7 }, { 15, 0, 22, 1.1 }, { -6, 18, 16, 0.6 }, { 8, -12, 16, 0.8 } }

local frames = {}           -- [placa] = marco con los destellos
local pending               -- hay ajustes por cambiar al salir de combate

local function secret(v) return issecretvalue and issecretvalue(v) or false end

local function db()
    OroborosDB.destellos = OroborosDB.destellos or {}
    local d = OroborosDB.destellos
    d.saved = d.saved or {}
    return d
end

function D.On() return OroborosDB and db().on and true or false end

local function same(a, b) return a == b or (tonumber(a) ~= nil and tonumber(a) == tonumber(b)) end

-- Pone los ajustes que hacen falta (guardando los tuyos) o los devuelve. En combate espera.
function D.Setup()
    if not (C_CVar and C_CVar.GetCVar and C_CVar.SetCVar) then return false end
    if InCombatLockdown and InCombatLockdown() then pending = true return false end
    pending = nil
    local d = db()
    for _, w in ipairs(WANTED) do
        local cvar, value, least = w[1], w[2], w[3]
        local now = C_CVar.GetCVar(cvar)
        if now ~= nil then
            if d.on then
                if not same(now, value) and not (least and (tonumber(now) or 0) >= least) then
                    C_CVar.SetCVar(cvar, value)
                    if same(C_CVar.GetCVar(cvar), value) and d.saved[cvar] == nil then d.saved[cvar] = now end
                end
            elseif d.saved[cvar] ~= nil then
                if same(now, value) then C_CVar.SetCVar(cvar, d.saved[cvar]) end    -- si lo cambiaste tú después, se queda
                d.saved[cvar] = nil
            end
        end
    end
    return true
end

-- "herb", "mine" o nil, por el nombre del icono que el juego pone sobre lo que ha elegido
function D.Kind(icon)
    if not icon or not icon.IsShown or not icon:IsShown() then return nil end
    -- el icono puede venir como textura o como atlas; cualquiera de los dos puede faltar
    local function kindOf(name)
        if secret(name) or type(name) ~= "string" then return nil end
        name = name:lower()
        if name:find("herb", 1, true) then return "herb" end
        if name:find("mine", 1, true) or name:find("mining", 1, true) then return "mine" end
        return nil
    end
    return kindOf(icon.GetTexture and icon:GetTexture()) or kindOf(icon.GetAtlas and icon:GetAtlas())
end

local function build(plate)
    local f = CreateFrame("Frame", nil, plate)
    f:SetSize(1, 1)
    f:SetPoint("CENTER", plate, "CENTER", 0, 0)
    f.stars = {}
    for i, s in ipairs(SPOTS) do
        local t = f:CreateTexture(nil, "OVERLAY")
        t:SetTexture(STAR)
        t:SetBlendMode("ADD")
        t:SetSize(s[3], s[3])
        t:SetPoint("CENTER", f, "CENTER", s[1], s[2])
        local ag = t:CreateAnimationGroup()
        ag:SetLooping("BOUNCE")
        local a = ag:CreateAnimation("Alpha")
        a:SetFromAlpha(0.15); a:SetToAlpha(1); a:SetDuration(s[4]); a:SetSmoothing("IN_OUT")
        local r = ag:CreateAnimation("Rotation")
        r:SetDegrees(i % 2 == 0 and 40 or -40); r:SetDuration(s[4])
        t.ag = ag
        f.stars[i] = t
    end
    return f
end

local function show(plate, kind)
    local f = frames[plate]
    if not f then f = build(plate); frames[plate] = f end
    local c = COLOR[kind]
    for _, t in ipairs(f.stars) do
        t:SetVertexColor(c[1], c[2], c[3])
        if not f.on then t.ag:Play() end
    end
    f.on, f.kind = true, kind
    f:Show()
end

local function hide(plate)
    local f = frames[plate]
    if not f or not f.on then return end
    for _, t in ipairs(f.stars) do t.ag:Stop() end
    f.on = false
    f:Hide()
end

-- Lo que el juego ha elegido ahora: si es una planta o una veta que este personaje recoge, brilla; lo demás, no
function D.Update()
    local plate, kind
    if D.On() and UnitExists and C_NamePlate and C_NamePlate.GetNamePlateForUnit then
        local exists = UnitExists("softinteract")
        local object = exists and not secret(exists) and UnitIsGameObject and UnitIsGameObject("softinteract")
        if object and not secret(object) then
            plate = C_NamePlate.GetNamePlateForUnit("softinteract")
            local uf = plate and plate.UnitFrame
            kind = D.Kind(uf and uf.SoftTargetFrame and uf.SoftTargetFrame.Icon)
            if kind and ns.Ruta and not ns.Ruta.Usable({ p = kind }) then kind = nil end
        end
    end
    for p in pairs(frames) do if p ~= plate or not kind then hide(p) end end
    D.shown = nil
    if plate and kind then
        show(plate, kind)
        D.shown = kind
        -- un nodo visto de verdad: el grupo de la ruta donde estás tiene algo seguro
        if ns.Ruta and ns.Ruta.Present then pcall(ns.Ruta.Present) end
    end
    return D.shown
end

function D.Toggle(on)
    local d = db()
    if on == nil then on = not d.on end
    d.on = on and true or false
    local done = D.Setup()
    D.Update()
    if ns.Nodos then ns.Nodos.Paint() end
    if d.on then
        ns.Print("Destellos encendidos: brillará la planta o la veta que tengas al lado (el juego no las elige a más de unas 15 yardas)."
            .. (done and "" or " Los ajustes del juego se cambian al salir de combate."))
    else
        ns.Print("Destellos apagados. Los ajustes del juego vuelven a como los tenías." .. (done and "" or " (Al salir de combate.)"))
    end
end

ns.On("PLAYER_SOFT_INTERACT_CHANGED", function() D.Update() end)
ns.On("NAME_PLATE_UNIT_ADDED", function() D.Update() end)
ns.On("NAME_PLATE_UNIT_REMOVED", function() D.Update() end)
ns.On("PLAYER_REGEN_ENABLED", function() if pending and OroborosDB then D.Setup() end end)
ns.On("PLAYER_ENTERING_WORLD", function() if D.On() then D.Setup(); D.Update() end end)
