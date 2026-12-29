-- Oroboros: cambio de capa. Al pasar a otra capa del mismo mapa (entrar en un grupo, o porque el juego te mueve),
-- las plantas son otras: lo apuntado de cada parada (cuándo la recogiste, cuándo la viste vacía) ya no vale.
-- Aquí se nota el cambio y se ponen a cero los contadores.
--
-- El juego no avisa del cambio. Se deduce del identificador de las criaturas, cuyo quinto trozo es el de la zona en
-- la que viven, distinto en cada capa:  Creature-0-3110-0-12345-1234-0000ABCDEF  →  12345
-- Se miran las del objetivo, las del ratón y las placas que aparecen. Para no reiniciar por una criatura suelta
-- (una invocada, una de otra fase), el cambio solo se da por bueno cuando dos criaturas distintas seguidas traen el
-- mismo número nuevo. Cada mapa lleva su número: pasar a otra zona no es cambiar de capa.
--
-- No se borra lo aprendido (horquillas de reaparición, tramos medidos, marcas de la carrera): solo las horas.
-- Por validar en el juego: que el número sea el mismo para todas las criaturas de un mapa. Si no lo es, los
-- reinicios saldrán solos sin motivo: quedan apuntados en OroborosDB.ruta.capas y se apaga con /oro ruta capa auto.
local _, ns = ...
local Ruta = ns.Ruta
local Capa = {}
ns.RutaCapa = Capa

local KEEP = 30             -- cambios que se guardan en OroborosDB.ruta.capas
local cur = {}              -- [mapa] = número de la capa en la que se está
local cand                  -- { map, id, guid }: un número nuevo visto en una sola criatura

local function secret(v) return issecretvalue and issecretvalue(v) or false end

-- El número de la zona de una criatura; nil si no es una criatura (jugadores, mascotas, vehículos) o no se puede leer
function Capa.ZoneOf(guid)
    if secret(guid) or type(guid) ~= "string" then return nil end
    local kind, zone = guid:match("^(%a+)%-[^-]*%-[^-]*%-[^-]*%-(%d+)%-")
    if kind ~= "Creature" then return nil end
    zone = tonumber(zone)
    if not zone or zone == 0 then return nil end
    return zone
end

function Capa.Auto() return OroborosDB and Ruta.DB().capaAuto ~= false or false end
function Capa.Current(map) return cur[map] end
function Capa._forget() cur, cand = {}, nil end      -- para las pruebas

-- Pone a cero los contadores de reaparición de todas las paradas. why: "auto" o "mano". Devuelve cuántas marcas borra.
function Capa.Reset(why, map, from, to)
    if not OroborosDB then return 0 end
    local d = Ruta.DB()
    local n = #(d.marks or {}) + #(d.nmarks or {})
    d.marks, d.nmarks = {}, {}
    d.sel, d.selRun = nil, nil                  -- «alguien se lleva lo caro» era de la otra capa
    d.capas = d.capas or {}
    while #d.capas >= KEEP do table.remove(d.capas, 1) end
    d.capas[#d.capas + 1] = { t = time(), m = map, a = from, b = to, w = why }
    Ruta.Rebuild()                              -- vacía las horas y suelta la vuelta en curso: no puntúa a medias
    if d.on then
        pcall(Ruta.Tick, true)
        ns.Print(why == "auto"
            and "Ruta: has cambiado de capa. Contadores de reaparición a cero; la vuelta en curso no puntúa."
            or "Ruta: contadores de reaparición a cero; la vuelta en curso no puntúa.")
    end
    return n
end

-- Una criatura a la vista. Devuelve true si con ella se da por cambiada la capa.
function Capa.See(guid)
    if not OroborosDB then return false end
    local zone = Capa.ZoneOf(guid)
    if not zone then return false end
    if ns.Farm and ns.Farm.InInstance and ns.Farm.InInstance() then return false end
    local map = C_Map and C_Map.GetBestMapForUnit and C_Map.GetBestMapForUnit("player")
    if not map then return false end
    local known = cur[map]
    if not known then cur[map] = zone return false end
    if zone == known then cand = nil return false end
    if not cand or cand.map ~= map or cand.id ~= zone then
        cand = { map = map, id = zone, guid = guid }
        return false
    end
    if cand.guid == guid then return false end  -- la misma criatura otra vez no confirma nada
    cur[map], cand = zone, nil
    if not Capa.Auto() then return false end
    Capa.Reset("auto", map, known, zone)
    return true
end

local function unit(u)
    if not UnitGUID then return end
    local ok, guid = pcall(UnitGUID, u)
    if ok then pcall(Capa.See, guid) end
end

ns.On("PLAYER_TARGET_CHANGED", function() unit("target") end)
ns.On("UPDATE_MOUSEOVER_UNIT", function() unit("mouseover") end)
ns.On("NAME_PLATE_UNIT_ADDED", function(u) if u then unit(u) end end)

function Capa.Command(rest)
    if rest == "capa auto" then
        local d = Ruta.DB()
        if Capa.Auto() then d.capaAuto = false else d.capaAuto = nil end
        ns.Print(Capa.Auto() and "Ruta: al notar un cambio de capa, los contadores se ponen a cero solos."
            or "Ruta: ya no reinicio los contadores solo; a mano con /oro ruta capa.")
    else
        Capa.Reset("mano", C_Map and C_Map.GetBestMapForUnit and C_Map.GetBestMapForUnit("player") or nil)
    end
end
