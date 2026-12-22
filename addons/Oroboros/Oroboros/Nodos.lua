-- Oroboros: un botón para encender o apagar de golpe todo lo de los nodos (la ruta y los destellos).
-- Al apagar recuerda qué estaba encendido y al encender vuelve a eso; la primera vez enciende las dos cosas.
-- El botón va en la barra de la ruta (Ruta.lua), junto a «Vacío»; con la ruta apagada la barra se queda, encogida,
-- para poder encender. /oro nodos boton lo quita o lo pone.
local _, ns = ...
local N = {}
ns.Nodos = N

local button

local function db()
    OroborosDB.nodos = OroborosDB.nodos or {}
    return OroborosDB.nodos
end

function N.On()
    return OroborosDB and ((ns.Ruta.On and ns.Ruta.On()) or ns.Destellos.On()) and true or false
end

function N.Paint()
    if not OroborosDB then return end
    local hud = ns.Ruta.Hud()
    button = hud and hud.nodos or nil
    local on = N.On()
    N.label = on and "Nodos: sí" or "Nodos: no"
    if button then
        button:SetText(N.label)
        local label = button.GetFontString and button:GetFontString()
        if type(label) == "table" then label:SetTextColor(on and 0.45 or 0.6, on and 1 or 0.6, on and 0.45 or 0.6) end
    end
    ns.Ruta.Draw()          -- la barra se encoge o se quita según lo que quede encendido
end

-- Apaga todo si hay algo encendido; si no, enciende lo que había (o las dos cosas)
function N.Toggle()
    local d = db()
    local ruta, dest = ns.Ruta.On(), ns.Destellos.On()
    if ruta or dest then
        d.prev = { ruta = ruta, dest = dest }
        if ruta then ns.Ruta.Toggle(false) end
        if dest then ns.Destellos.Toggle(false) end
    else
        local p = d.prev or { ruta = true, dest = true }
        if p.ruta then ns.Ruta.Toggle(true) end
        if p.dest then ns.Destellos.Toggle(true) end
    end
    N.Paint()
    return N.On()
end

function N.Command(rest)
    if rest == "boton" then
        local d = db()
        d.hide = not d.hide
        N.Paint()
        ns.Print(d.hide and "Botón de nodos quitado: con la ruta apagada no queda nada en pantalla. Vuelve con /oro nodos boton." or "Botón de nodos puesto en la barra de la ruta: clic enciende o apaga.")
    else
        N.Toggle()
    end
end

ns.On("PLAYER_ENTERING_WORLD", function() N.Paint() end)
