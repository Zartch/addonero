-- Sonido de los grandes premios (29/12): música de carrera y efectos, solo mientras corre uno (/oro gp).
-- Los archivos están en Oroboros/Sonidos/ y los fabrica tools/oroboros_sonidos.py. Para cambiar uno, se pone otro
-- .ogg con el mismo nombre y se reinicia el juego (/reload no ve archivos nuevos).
-- Dos opciones (Carrera.Cfg): «sonidos» (los efectos) y «musica». La música va por el canal de música del juego:
-- si la tienes apagada en el juego, no suena.
local _, ns = ...
local Sonido = {}
ns.Sonido = Sonido

Sonido.DIR = "Interface\\AddOns\\Oroboros\\Sonidos\\"
Sonido.CANAL = "SFX"            -- canal de los efectos: sigue el volumen de efectos del juego

-- clave → archivo. Las mismas claves que EFFECTS y MUSIC de tools/oroboros_sonidos.py.
Sonido.ARCHIVOS = {
    calentamiento = "calentamiento.ogg",    -- se abre el gran premio
    salida = "salida.ogg",                  -- el semáforo, al cruzar la salida
    fallo = "fallo.ogg", poco = "poco.ogg", notbad = "notbad.ogg", wow = "wow.ogg",     -- lo que da cada planta
    vuelta = "vuelta.ogg",                  -- vuelta cerrada
    rapida = "rapida.ogg",                  -- la mejor vuelta del gran premio hasta ahora
    ultima = "ultima.ogg",                  -- empieza la última vuelta
    meta = "meta.ogg", record = "record.ogg", abandono = "abandono.ogg",
    sector_morado = "sector_morado.ogg", sector_verde = "sector_verde.ogg", sector_amarillo = "sector_amarillo.ogg",
    combo2 = "combo2.ogg", combo3 = "combo3.ogg", combo4 = "combo4.ogg", combo5 = "combo5.ogg",    -- paradas seguidas con planta
    combo_roto = "combo_roto.ogg",
    musica = "musica.ogg", musica_final = "musica_final.ogg",
}

-- Lo que suena según las unidades que da una planta: la primera fila cuyo mínimo se alcanza.
-- Una planta da como poco 1, y eso es el fallo.
Sonido.CORTES = {
    { 6, "wow" },
    { 4, "notbad" },
    { 2, "poco" },
    { 1, "fallo" },
}

local RECENT = 6        -- s: una recogida más vieja ya no se juzga
local WAIT = 0.4        -- s tras cerrar el botín: deja que la bolsa corrija la cantidad (Farm.lua)

local function on(key)
    return not (ns.Carrera and ns.Carrera.Cfg) or ns.Carrera.Cfg(key) ~= false
end

-- Toca un efecto. Devuelve true si se ha pedido al juego.
function Sonido.Play(key)
    local file = Sonido.ARCHIVOS[key]
    if not file or not on("sonidos") then return false end
    Sonido.last = key
    if not PlaySoundFile then return false end
    return (pcall(PlaySoundFile, Sonido.DIR .. file, Sonido.CANAL))
end

function Sonido.Verdict(units)
    for _, c in ipairs(Sonido.CORTES) do
        if units >= c[1] then return c[2] end
    end
    return nil
end

-- La música que toca ahora: nil fuera de carrera y en el calentamiento; la del final en la última vuelta
function Sonido.Wanted()
    local g = OroborosDB and OroborosDB.gp
    if not g or g.state ~= "run" or not on("musica") then return nil end
    if ns.Ruta and ns.Ruta.On and not ns.Ruta.On() then return nil end          -- panel cerrado, todo en silencio
    if g.laps > 1 and #(g.done or {}) + 1 >= g.laps then return "musica_final" end
    return "musica"
end

-- Pone la música donde debe estar. Se llama sola cada poco y tras cada cambio del gran premio: así sobrevive a
-- un /reload y se calla al acabar, al cerrar el panel o al apagar la opción.
function Sonido.Sync()
    local want = Sonido.Wanted()
    if want == Sonido.music then return want end
    Sonido.music = want
    if want then
        if PlayMusic then pcall(PlayMusic, Sonido.DIR .. Sonido.ARCHIVOS[want]) end
    elseif StopMusic then
        pcall(StopMusic)
    end
    return want
end

-- Las plantas recién recogidas en carrera que aún no han sonado: una nota por planta, según lo que dio
local judged = setmetatable({}, { __mode = "k" })
function Sonido.Judge()
    local picks = OroborosDB and OroborosDB.farm and OroborosDB.farm.picks
    if not picks or not (ns.GP and ns.Carrera) then return nil end
    local now, key = time(), nil
    for i = #picks, 1, -1 do
        local p = picks[i]
        if now - (p.t or 0) > RECENT then break end
        if not judged[p] then
            judged[p] = true
            if ns.GP.Racing(p.m) and ns.Carrera.IsPlant(p) then
                local units = 0
                for _, n in pairs(p.it or {}) do units = units + n end
                key = key or (units > 0 and Sonido.Verdict(units)) or nil
            end
        end
    end
    if key then
        Sonido.lastUnits = key
        Sonido.Play(key)
    end
    return key
end

ns.On("LOOT_CLOSED", function()
    if not (OroborosDB and OroborosDB.gp) then return end
    if C_Timer and C_Timer.After then C_Timer.After(WAIT, Sonido.Judge) else Sonido.Judge() end
end)

ns.On("PLAYER_LOGIN", function()
    if C_Timer and C_Timer.NewTicker then pcall(C_Timer.NewTicker, 2, function() pcall(Sonido.Sync) end) end
end)
