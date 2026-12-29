-- Oroboros: el botón «Nodos» enciende o apaga la ruta. Los destellos no los apaga nunca (solo /oro destellos);
-- la primera vez que se enciende, enciende también los destellos.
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
    return OroborosDB and ns.Ruta.On and ns.Ruta.On() and true or false
end

function N.Paint()
    if not OroborosDB then return end
    local hud = ns.Ruta.Hud()
    button = hud and hud.nodos or nil
    local on = N.On()
    N.label = on and "Nodos: sí" or "Nodos: no"
    if button and button.SetOn then        -- un icono: a color con la ruta encendida, gris apagada
        button:SetOn(on)
        button.tipTitle = on and "Ruta: encendida" or "Ruta: apagada"
    end
    ns.Ruta.Draw()          -- la barra se encoge o se quita según lo que quede encendido
end

-- Apaga la ruta si está encendida; si no, la enciende (y, la primera vez, también los destellos)
function N.Toggle()
    local d = db()
    if ns.Ruta.On() then
        ns.Ruta.Toggle(false)
    else
        if not d.prev and not ns.Destellos.On() then ns.Destellos.Toggle(true) end
        ns.Ruta.Toggle(true)
    end
    d.prev = { ruta = true }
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
