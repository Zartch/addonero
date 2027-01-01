-- Oroboros: capas. Al pasar a otra capa del mismo mapa (entrar en un grupo, LayerSwap, o porque el juego te
-- mueve), las plantas son otras y los jugadores también. Aquí se nota el cambio, se guarda lo apuntado de la capa
-- que dejas (las horas de cada parada) por si vuelves, y se lleva la cuenta de qué competidores hay en cada una.
--
-- Cómo se sabe la capa. El identificador de una criatura es  Creature-0-46773-0-3405662-1234-0000ABCDEF.
-- El tercer trozo (46773) es el del servidor que lleva la capa: es el mismo para todas las criaturas de la capa y
-- cambia al cambiar de capa. (Hasta el 30/12 se miraba el quinto, que en Forever cambia de una criatura a otra: por
-- eso nunca se confirmaba un cambio. LayerSwap usa también el tercero.) Se miran el objetivo, el ratón y las placas.
-- Un cambio se da por bueno cuando dos criaturas distintas seguidas traen el mismo número nuevo; si el juego acaba
-- de avisar del traslado (SHARD_TRANSFER), basta una.
--
-- Qué se hace al cambiar:
--   · las horas de las paradas de ese mapa se guardan en la capa que dejas y se recuperan las de la capa a la que
--     llegas si ya habías estado (lo de hace más de dos horas no vale);
--   · la vuelta en curso se suelta (no puntúa a medias);
--   · se dice en qué capa estás y qué competidores tenías vistos en ella.
-- No se borra lo aprendido (horquillas de reaparición, tramos medidos, marcas de la carrera).
--
-- Competidores: se apuntan a mano (/oro capa rival, con el jugador seleccionado). Son los mismos «rivales» de la
-- carrera (OroborosDB.rivales). Cuando uno apuntado vuelve a aparecer (objetivo, ratón o placa), se anota en la capa
-- en que estás; de paso se mira a qué velocidad va: 14 yardas por segundo es montura épica. Con eso cada capa tiene
-- una competencia (cada rival visto en las últimas tres horas cuenta 1; 2 con montura épica) y /oro capa dice cuál
-- es la más tranquila. Los números de las capas son de Oroboros (1, 2, 3… por mapa), no las letras de LayerSwap.
--
-- Por validar en el juego: todo. Los cambios quedan en OroborosDB.ruta.capas; se apaga con /oro capa auto.
local _, ns = ...
local Ruta = ns.Ruta
local Capa = {}
ns.RutaCapa = Capa

local KEEP = 30                 -- cambios que se guardan en OroborosDB.ruta.capas
local STASH_KEEP = 2 * 3600     -- las horas apuntadas de una capa valen esto al volver a ella
local LAYER_KEEP = 24 * 3600    -- una capa que no se ve en este tiempo se olvida (los números cambian con los reinicios)
local RIVAL_FRESH = 3 * 3600    -- un rival visto en una capa cuenta como competencia durante este tiempo
local SHARD_FOR = 30            -- segundos tras el aviso de traslado en los que basta una criatura
local LOOK_FOR = 20 * 60        -- la ocupación en vivo de una capa sale de lo mirado en este rato
local LOOK_MIN = 12             -- miradas que hacen falta para darla
local LOOK_AGAIN = 240          -- un mismo nodo cuenta una vez cada tanto
local LOOK_GAP = 0.05           -- dos capas que difieren menos que esto en ocupación se dan por iguales
local EPIC = 13.5               -- yardas por segundo a partir de las que la montura es épica (14; la normal, 11,2)
Capa.STASH_KEEP, Capa.RIVAL_FRESH, Capa.LAYER_KEEP = STASH_KEEP, RIVAL_FRESH, LAYER_KEEP

local cur = {}              -- [mapa] = número de servidor de la capa en la que se está
local cand                  -- { map, id, guid }: un número nuevo visto en una sola criatura
local shardAt               -- cuándo avisó el juego de un traslado
local told = {}             -- [mapa:capa:nombre] = true: rivales ya anunciados en esta estancia
local SUSPECT_BEFORE, SUSPECT_AFTER = 45, 30    -- s antes y después de desaparecer una planta en los que quien veas es sospechoso
local recent = {}           -- [nombre] = { t, spd, lvl, cls }: jugadores vistos hace poco (objetivo, ratón o placa)
local suspectTill           -- hasta cuándo quien aparezca queda apuntado

local function secret(v) return issecretvalue and issecretvalue(v) or false end
local function here() return C_Map and C_Map.GetBestMapForUnit and C_Map.GetBestMapForUnit("player") or nil end

-- El número de la capa que trae una criatura; nil si no es una criatura (jugadores, mascotas) o no se puede leer
function Capa.LayerOf(guid)
    if secret(guid) or type(guid) ~= "string" then return nil end
    local kind, server = guid:match("^(%a+)%-[^-]*%-(%d+)%-[^-]*%-%d+%-")
    if kind ~= "Creature" and kind ~= "Vehicle" then return nil end
    server = tonumber(server)
    if not server or server == 0 then return nil end
    return server
end
Capa.ZoneOf = Capa.LayerOf      -- nombre de antes

function Capa.Auto() return OroborosDB and Ruta.DB().capaAuto ~= false or false end
function Capa.Current(map) return cur[map] end
function Capa._forget() cur, cand, shardAt, told, recent, suspectTill = {}, nil, nil, {}, {}, nil end      -- para las pruebas

-- Lo guardado de las capas de un mapa: { n = cuántas se han numerado, L = { [número de servidor] = capa } }
-- capa = { n = su número, first, last, marks, nmarks, at (cuándo se guardaron), riv = { [nombre] = visto } }
local function book(map)
    local d = Ruta.DB()
    d.capaDB = d.capaDB or {}
    d.capaDB[map] = d.capaDB[map] or { n = 0, L = {} }
    return d.capaDB[map]
end

local function layer(map, id, now)
    local b = book(map)
    for k, l in pairs(b.L) do                   -- las que hace un día que no se ven ya no existen
        if k ~= id and (l.last or 0) < now - LAYER_KEEP then b.L[k] = nil end
    end
    if next(b.L) == nil then b.n = 0 end
    local l, fresh = b.L[id], false
    if not l then
        b.n = b.n + 1
        l, fresh = { n = b.n, first = now, riv = {} }, true
        b.L[id] = l
    end
    l.last = now
    l.riv = l.riv or {}
    return l, fresh
end

function Capa.Number(map, id)
    map = map or here()
    id = id or (map and cur[map])
    local d = OroborosDB and Ruta.DB().capaDB
    local l = d and map and d[map] and d[map].L[id]
    return l and l.n or nil
end

-- Saca de una lista las marcas de un mapa; devuelve las sacadas
local function take(list, map)
    local out, k = {}, 1
    while list[k] do
        if list[k].m == map then out[#out + 1] = table.remove(list, k) else k = k + 1 end
    end
    return out
end

local function give(list, from, now)
    local n = 0
    for _, m in ipairs(from or {}) do
        if (m.t or 0) >= now - STASH_KEEP then list[#list + 1] = m; n = n + 1 end
    end
    if n > 0 then table.sort(list, function(a, b) return (a.t or 0) < (b.t or 0) end) end
    return n
end

----------------------------------------------------------------------
-- La ocupación en vivo: de los nodos mirados en esta capa en los últimos 20 minutos, cuántos tenían planta.
-- La ocupación de un mapa cambia mucho con la competencia (en las Tierras Devastadas, del 9 % por la tarde al 27 %
-- de madrugada): lo que se ve ahora en esta capa dice más que la media del mapa.
----------------------------------------------------------------------
-- Una mirada a un nodo (recogido o visto con planta: alive; visto vacío: no). node: su clave; t: cuándo.
function Capa.Look(map, node, t, alive)
    if not OroborosDB or not map or not cur[map] then return end
    local now = time()
    if math.abs(now - (t or now)) > 10 then return end      -- lo que se repasa al cargar no es una mirada de ahora
    local l = layer(map, cur[map], now)
    l.looks = l.looks or {}
    local L = l.looks
    for k = #L, 1, -1 do
        if L[k].t < now - LOOK_AGAIN then break end
        if L[k].id == node then
            if alive then L[k].a = true end                 -- vacío y luego con planta (o al revés): cuenta que la había
            return
        end
    end
    while L[1] and (L[1].t < now - 2 * LOOK_FOR or #L >= 200) do table.remove(L, 1) end
    L[#L + 1] = { t = now, id = node, a = alive and true or nil }
end

-- La parte de los nodos mirados que tenía planta, y cuántas miradas; nil si son pocas. En la capa en que estás,
-- hasta ahora; en las demás, hasta que la dejaste.
function Capa.Fill(map, id, now)
    local d = OroborosDB and Ruta.DB().capaDB
    local l = d and map and d[map] and d[map].L[id]
    if not l or not l.looks then return nil, 0 end
    local upto = cur[map] == id and (now or time()) or (l.last or 0)
    local n, a = 0, 0
    for _, k in ipairs(l.looks) do
        if k.t >= upto - LOOK_FOR and k.t <= upto then
            n = n + 1
            if k.a then a = a + 1 end
        end
    end
    if n < LOOK_MIN then return nil, n end
    return a / n, n
end

----------------------------------------------------------------------
-- Competidores
----------------------------------------------------------------------
local function rivals()
    OroborosDB.rivales = OroborosDB.rivales or {}
    return OroborosDB.rivales
end

-- Lo duro que es un rival: 2 con montura épica, 1 con la normal, 1,5 si aún no se le ha visto montado
function Capa.Hard(rec)
    if not rec or not rec.spd then return 1.5 end
    return rec.spd >= EPIC and 2 or 1
end

-- Los rivales vistos hace poco en una capa: lista de { name, t, rec, epic } y la competencia que suman
function Capa.Rivals(map, id, now)
    now = now or time()
    local d = OroborosDB and Ruta.DB().capaDB
    local l = d and map and d[map] and d[map].L[id]
    local out, score = {}, 0
    for name, t in pairs(l and l.riv or {}) do
        local rec = OroborosDB.rivales and OroborosDB.rivales[name]
        if rec and t >= now - RIVAL_FRESH then
            out[#out + 1] = { name = name, t = t, rec = rec, epic = rec.spd and rec.spd >= EPIC or false }
            score = score + Capa.Hard(rec)
        end
    end
    table.sort(out, function(a, b) if a.t ~= b.t then return a.t > b.t end return a.name < b.name end)
    return out, score
end

-- Las capas conocidas de un mapa, por su número: { n, id, cur, last, rivals, score, saved (apuntes guardados) }
function Capa.Layers(map, now)
    map, now = map or here(), now or time()
    local out = {}
    local d = OroborosDB and Ruta.DB().capaDB
    for id, l in pairs(d and map and d[map] and d[map].L or {}) do
        if (l.last or 0) >= now - LAYER_KEEP then
            local rv, score = Capa.Rivals(map, id, now)
            local saved = 0
            for _, m in ipairs(l.marks or {}) do if (m.t or 0) >= now - STASH_KEEP then saved = saved + 1 end end
            out[#out + 1] = { n = l.n, id = id, cur = cur[map] == id, last = l.last, rivals = rv, score = score, saved = saved,
                fill = (Capa.Fill(map, id, now)) }
        end
    end
    table.sort(out, function(a, b) return a.n < b.n end)
    return out
end

-- ¿Es la capa a mejor que la b? Primero lo medido: la que más plantas tenía (si las dos se han mirado bastante y
-- difieren de verdad); luego la de menos competencia apuntada; a igualdad, la actual (no merece la pena moverse) y
-- la vista más hace poco.
local function better(a, b)
    if a.fill and b.fill and math.abs(a.fill - b.fill) >= LOOK_GAP then return a.fill > b.fill end
    if a.score ~= b.score then return a.score < b.score end
    if a.cur ~= b.cur then return a.cur end
    return a.last > b.last
end

-- La mejor capa de las vistas en las últimas tres horas (hacen falta dos para comparar)
function Capa.Best(map, now)
    now = now or time()
    local best, n = nil, 0
    for _, l in ipairs(Capa.Layers(map, now)) do
        if l.last >= now - RIVAL_FRESH then
            n = n + 1
            if not best or better(l, best) then best = l end
        end
    end
    if n < 2 then return nil end
    return best
end

local function names(rv)
    local t = {}
    for _, r in ipairs(rv) do t[#t + 1] = r.name .. (r.epic and "*" or "") end
    return table.concat(t, ", ")
end

-- La línea pequeña del panel: «Capa 2 · 2 rivales: Ana*, Luis» (el asterisco, montura épica)
function Capa.Line(map)
    map = map or here()
    local id = map and cur[map]
    local n = id and Capa.Number(map, id)
    if not n then return nil end
    local rv = Capa.Rivals(map, id)
    local fill = Capa.Fill(map, id)
    local f = fill and (" · %d %% con planta"):format(math.floor(fill * 100 + 0.5)) or ""
    if #rv == 0 then return ("Capa %d%s · sin rivales vistos"):format(n, f) end
    return ("Capa %d%s · %d %s: %s"):format(n, f, #rv, #rv == 1 and "rival" or "rivales", names(rv))
end

-- Lo que se cuenta de las capas del mapa (para /oro capa y para el panel al pasar el ratón)
function Capa.Text(map, now)
    map, now = map or here(), now or time()
    local out = {}
    local list = Capa.Layers(map, now)
    if #list == 0 then
        return { "Capas: aún no sé en cuál estás (hace falta ver una criatura: selecciónala o pasa el ratón por encima)." }
    end
    for _, l in ipairs(list) do
        local ago = now - l.last
        out[#out + 1] = ("Capa %d%s · %s%s · %s%s"):format(l.n, l.cur and " (estás aquí)" or "",
            l.cur and "ahora" or (ago < 90 and "hace un momento" or ("hace %d min"):format(math.floor(ago / 60 + 0.5))),
            l.fill and (" · %d %% de los nodos con planta"):format(math.floor(l.fill * 100 + 0.5)) or "",
            #l.rivals == 0 and "sin rivales vistos" or (("competencia %s: %s"):format(tostring(l.score), names(l.rivals))),
            (not l.cur and l.saved > 0) and (" · %d apuntes de paradas guardados"):format(l.saved) or "")
    end
    local best = Capa.Best(map, now)
    if best then
        out[#out + 1] = best.cur and ("La mejor de las que has visto es esta, la %d."):format(best.n)
            or ("La mejor de las que has visto: la capa %d."):format(best.n)
    else
        out[#out + 1] = "Para comparar hacen falta dos capas vistas en las últimas tres horas."
    end
    out[#out + 1] = "El % es lo que tenía planta de lo mirado en 20 min. El asterisco, montura épica. Rivales: /oro capa rival."
    return out
end

-- Un rival apuntado, a la vista: se anota en la capa en la que estás. unit: para mirarle la velocidad, la clase y el nivel
function Capa.Spot(name, unit, quiet)
    if not OroborosDB or type(name) ~= "string" or secret(name) then return false end
    local rec = OroborosDB.rivales and OroborosDB.rivales[name]
    if not rec then return false end
    local now = time()
    rec.seen = now
    if unit then
        if GetUnitSpeed then
            local ok, s = pcall(GetUnitSpeed, unit)
            if ok and type(s) == "number" and not secret(s) and s > 7.5 and s < 30 and s > (rec.spd or 0) then rec.spd = s end
        end
        if UnitLevel then
            local ok, v = pcall(UnitLevel, unit)
            if ok and type(v) == "number" and not secret(v) and v > 0 then rec.lvl = v end
        end
        if UnitClass then
            local ok, v = pcall(UnitClass, unit)
            if ok and type(v) == "string" and not secret(v) then rec.cls = v end
        end
    end
    local map = here()
    local id = map and cur[map]
    if not id or (ns.Farm and ns.Farm.InInstance and ns.Farm.InInstance()) then return true end
    local l = layer(map, id, now)
    l.riv[name] = now
    rec.map, rec.capa = map, l.n
    local key = map .. ":" .. id .. ":" .. name
    if not told[key] and not quiet then
        told[key] = true
        ns.Print(("Capa %d: aquí está tu rival %s%s."):format(l.n, name, rec.spd and rec.spd >= EPIC and " (montura épica)" or ""))
    end
    pcall(Ruta.Draw)
    return true
end

-- Un jugador cualquiera a la vista (no eres tú): se recuerda un rato por si desaparece una planta
local function glimpse(name, unit)
    local now = time()
    local e = recent[name] or {}
    recent[name] = e
    e.t = now
    if GetUnitSpeed then
        local ok, s = pcall(GetUnitSpeed, unit)
        if ok and type(s) == "number" and not secret(s) and s > 7.5 and s < 30 and s > (e.spd or 0) then e.spd = s end
    end
    for k, v in pairs(recent) do if v.t < now - 300 then recent[k] = nil end end
    if suspectTill and now <= suspectTill then Capa.Accuse(name, now) end
end

-- Apunta como competidor a alguien visto junto a una planta que ha desaparecido. Queda marcado como apuntado solo
-- (auto) con las veces que ha pasado (rob); /oro capa olvidar lo quita si no lo es.
function Capa.Accuse(name, now)
    if not OroborosDB or OroborosDB.capaSolo == false then return false end
    local e = recent[name]
    local rec = rivals()[name]
    local new = not rec
    if not rec then rec = { n = 0, dry = 0, auto = true, t = now }; rivals()[name] = rec end
    if rec.robT == suspectTill then return false end        -- ya contado en esta desaparición
    rec.rob, rec.robT = (rec.rob or 0) + 1, suspectTill
    if e and e.spd and e.spd > (rec.spd or 0) then rec.spd = e.spd end
    local map = here()
    told[(map or 0) .. ":" .. tostring(map and cur[map]) .. ":" .. name] = true
    Capa.Spot(name, nil, true)
    ns.Print(new and ("Se han llevado una planta que estaba a la vista: apunto a %s como competidor%s. Si no lo es: /oro capa olvidar %s")
        :format(name, rec.spd and rec.spd >= EPIC and " (montura épica)" or "", name)
        or ("Otra planta que desaparece con %s cerca (van %d)."):format(name, rec.rob))
    return true
end

-- Una planta que estaba ya no está y no la has cogido tú: los jugadores vistos en el último rato, y los que veas en
-- el siguiente medio minuto, quedan apuntados. El juego no dice quién fue ni a qué distancia está nadie: es quien
-- tú has tenido delante (objetivo, ratón o placa).
function Capa.Suspect(t)
    if not OroborosDB or OroborosDB.capaSolo == false then return 0 end
    local now = t or time()
    suspectTill = now + SUSPECT_AFTER
    local n = 0
    for name, e in pairs(recent) do
        if e.t >= now - SUSPECT_BEFORE and Capa.Accuse(name, now) then n = n + 1 end
    end
    return n
end

-- /oro capa rival [nombre]: apunta a ese jugador (sin nombre, el seleccionado) como competidor de la capa actual
function Capa.AddRival(name)
    name = (name or ""):match("^%s*(.-)%s*$")
    local unit
    if name == "" and UnitName then
        local isP = false
        if UnitIsPlayer then
            local ok, v = pcall(UnitIsPlayer, "target")
            isP = ok and v and true or false
        end
        local ok, nm = pcall(UnitName, "target")
        local okMe, me = pcall(UnitName, "player")
        if isP and ok and type(nm) == "string" and not secret(nm) and not (okMe and nm == me) then name, unit = nm, "target" end
        if name == "" and UnitIsPlayer then                 -- sin objetivo: el jugador que tengas bajo el ratón
            local okp, v = pcall(UnitIsPlayer, "mouseover")
            local okn, mn = pcall(UnitName, "mouseover")
            if okp and v and okn and type(mn) == "string" and not secret(mn) and not (okMe and mn == me) then name, unit = mn, "mouseover" end
        end
    end
    if name == "" then
        ns.Print("Capa: selecciona al jugador y escribe /oro capa rival, o /oro capa rival <nombre>.")
        return nil
    end
    local rec = rivals()[name] or { n = 0, dry = 0 }
    rivals()[name] = rec
    rec.t = rec.t or time()
    rec.auto = nil                                          -- apuntado a mano: ya no es una sospecha
    local map = here()
    told[(map or 0) .. ":" .. tostring(map and cur[map]) .. ":" .. name] = true     -- no hace falta decirlo dos veces
    Capa.Spot(name, unit, true)
    local n = map and Capa.Number(map)
    ns.Print(("Competidor apuntado: %s%s%s."):format(name, n and (" en la capa %d"):format(n) or " (aún no sé en qué capa estás)",
        rec.spd and (rec.spd >= EPIC and " · montura épica" or " · montura normal") or ""))
    pcall(Ruta.Draw)
    return rec
end

----------------------------------------------------------------------
-- El cambio de capa
----------------------------------------------------------------------
-- Pone a cero los contadores de reaparición de todas las paradas, a mano (/oro capa reset): no guarda nada.
-- Devuelve cuántas marcas borra.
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
        ns.Print("Ruta: contadores de reaparición a cero; la vuelta en curso no puntúa.")
    end
    return n
end

-- De la capa `from` a la `to` en ese mapa: guarda las horas de la que dejas y recupera las de la que pisas
function Capa.Switch(map, from, to, why)
    if not OroborosDB then return 0 end
    local d, now = Ruta.DB(), time()
    d.marks, d.nmarks = d.marks or {}, d.nmarks or {}
    local old = from and layer(map, from, now)
    local new, fresh = layer(map, to, now)
    local m1, m2 = take(d.marks, map), take(d.nmarks, map)
    if old then old.marks, old.nmarks, old.at = m1, m2, now end
    local back = give(d.marks, new.marks, now)
    give(d.nmarks, new.nmarks, now)
    new.marks, new.nmarks, new.at = nil, nil, nil
    d.sel, d.selRun = nil, nil
    d.capas = d.capas or {}
    while #d.capas >= KEEP do table.remove(d.capas, 1) end
    d.capas[#d.capas + 1] = { t = now, m = map, a = from, b = to, w = why, n = new.n, r = back }
    for k in pairs(told) do told[k] = nil end
    Ruta.Rebuild()
    if d.on then pcall(Ruta.Tick, true) end
    local rv = Capa.Rivals(map, to, now)
    ns.Print(("Ruta: has cambiado de capa: estás en la %d%s. %s%s"):format(new.n,
        fresh and " (nueva)" or "",
        back > 0 and ("Recupero lo apuntado de cuando estuviste (%d apuntes)."):format(back)
            or "Contadores de reaparición a cero.",
        #rv > 0 and (" Rivales vistos aquí: %s."):format(names(rv)) or ""))
    pcall(Ruta.Draw)
    return #m1 + #m2
end

-- Una criatura a la vista. Devuelve true si con ella se da por cambiada la capa.
function Capa.See(guid)
    if not OroborosDB then return false end
    local id = Capa.LayerOf(guid)
    if not id then return false end
    if ns.Farm and ns.Farm.InInstance and ns.Farm.InInstance() then return false end
    local map = here()
    if not map then return false end
    local known = cur[map]
    if not known then
        cur[map] = id
        layer(map, id, time())
        pcall(Ruta.Draw)
        return false
    end
    if id == known then cand = nil return false end
    local sure = shardAt and GetTime and (GetTime() - shardAt) <= SHARD_FOR       -- el juego acaba de avisar
    if not sure then
        if not cand or cand.map ~= map or cand.id ~= id then
            cand = { map = map, id = id, guid = guid }
            return false
        end
        if cand.guid == guid then return false end  -- la misma criatura otra vez no confirma nada
    end
    cur[map], cand, shardAt = id, nil, nil
    if not Capa.Auto() then layer(map, id, time()) pcall(Ruta.Draw) return false end
    Capa.Switch(map, known, id, "auto")
    return true
end

local function unit(u)
    if not UnitGUID then return end
    if UnitIsPlayer then
        local okp, isP = pcall(UnitIsPlayer, u)
        if okp and isP and not secret(isP) then
            local okn, name = pcall(UnitName, u)
            local okMe, me = pcall(UnitName, "player")
            if okn and OroborosDB and type(name) == "string" and not secret(name) and not (okMe and name == me) then
                pcall(glimpse, name, u)
                if OroborosDB.rivales and OroborosDB.rivales[name] then pcall(Capa.Spot, name, u) end
            end
            return
        end
    end
    if UnitPlayerControlled then                -- los guardianes y las mascotas vienen de la capa de su dueño
        local okc, pc = pcall(UnitPlayerControlled, u)
        if okc and pc and not secret(pc) then return end
    end
    local ok, guid = pcall(UnitGUID, u)
    if ok then pcall(Capa.See, guid) end
end
Capa.Unit = unit

ns.On("PLAYER_TARGET_CHANGED", function() unit("target") end)
ns.On("UPDATE_MOUSEOVER_UNIT", function() unit("mouseover") end)
ns.On("NAME_PLATE_UNIT_ADDED", function(u) if u then unit(u) end end)
-- el aviso del juego: te va a mover (o te ha movido) de capa. La primera criatura que se vea dice a cuál.
ns.On("SHARD_TRANSFER", function() shardAt, cand = GetTime and GetTime() or 0, nil end)

-- /oro capa · rival [nombre] · olvidar <nombre> · reset · auto
function Capa.Command(rest)
    rest = (rest or ""):gsub("^capa%s*", "")
    local cmd, arg = rest:match("^(%S*)%s*(.-)%s*$")
    if cmd == "auto" then
        local d = Ruta.DB()
        if Capa.Auto() then d.capaAuto = false else d.capaAuto = nil end
        ns.Print(Capa.Auto() and "Ruta: al notar un cambio de capa, guardo las horas de la que dejas y recupero las de la nueva."
            or "Ruta: ya no toco los contadores al cambiar de capa; a mano con /oro capa reset.")
    elseif cmd == "reset" then
        Capa.Reset("mano", here())
    elseif cmd == "rival" then
        Capa.AddRival(arg)
    elseif cmd == "solo" then
        OroborosDB.capaSolo = OroborosDB.capaSolo == false and nil or false
        ns.Print(OroborosDB.capaSolo == false and "Capa: ya no apunto competidores solo; a mano con /oro capa rival."
            or "Capa: cuando desaparezca una planta que estaba a la vista, apunto como competidor a quien tengas delante.")
    elseif cmd == "olvidar" then
        local had = arg ~= "" and OroborosDB.rivales and OroborosDB.rivales[arg]
        if had then OroborosDB.rivales[arg] = nil end
        ns.Print(had and ("Competidor olvidado: %s."):format(arg) or "Capa: /oro capa olvidar <nombre>, tal como está apuntado.")
        pcall(Ruta.Draw)
    elseif cmd == "" then
        for _, l in ipairs(Capa.Text()) do ns.Print(l) end
    else
        ns.Print("uso: /oro capa (las capas de este mapa) · rival [nombre] · olvidar <nombre> · solo · reset (contadores a cero) · auto")
    end
end
