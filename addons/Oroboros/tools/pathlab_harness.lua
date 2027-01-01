-- Oroboros: arnés para ejecutar PathLab fuera del juego (tools/oroboros_pathlab.py). Simula lo justo de la API de
-- WoW para que el addon PathLab instalado cargue sus mapas y conteste caminos a pie. No copia nada suyo: lo lee de
-- la carpeta del juego cada vez. Lo pinta todo en marcos de mentira; solo interesa PathlabAPI.FindWorldPath.
local DIR = PL_DIR
NOW = 1000.0
local stub
local smt = {}
smt.__index = function(t, k) return stub end
smt.__call = function() return stub end
smt.__newindex = function() end
smt.__concat = function() return "" end
smt.__tostring = function() return "stub" end
stub = setmetatable({}, smt)
STUB = stub
FRAMES = {}
local fmt = {}
fmt.__index = function(t, k)
    local v = rawget(fmt, k); if v then return v end
    return function() return nil end
end
function fmt.SetScript(f, name, fn) f.scripts[name] = fn end
function fmt.GetScript(f, name) return f.scripts[name] end
function fmt.HookScript(f, name, fn) f.scripts[name] = fn end
function fmt.RegisterEvent(f, e) f.events[e] = true end
function fmt.CreateTexture() return setmetatable({scripts={},events={}}, fmt) end
function fmt.CreateFontString() return setmetatable({scripts={},events={}}, fmt) end
function fmt.CreateLine() return setmetatable({scripts={},events={}}, fmt) end
function fmt.CreateAnimationGroup() return setmetatable({scripts={},events={}}, fmt) end
function fmt.CreateAnimation() return setmetatable({scripts={},events={}}, fmt) end
function fmt.IsShown() return true end
function fmt.IsVisible() return true end
function fmt.GetWidth() return 100 end
function fmt.GetHeight() return 100 end
function fmt.GetEffectiveScale() return 1 end
function fmt.GetScale() return 1 end
function fmt.GetCenter() return 0, 0 end
function fmt.GetStringWidth() return 10 end
function fmt.GetName() return nil end
function fmt.GetParent() return nil end
function CreateFrame() local f = setmetatable({scripts={},events={}}, fmt); FRAMES[#FRAMES+1] = f; return f end
UIParent = CreateFrame(); WorldFrame = CreateFrame(); Minimap = CreateFrame()
function GetTime() return NOW end
local clk = os.clock
function debugprofilestop() return clk() * 1000 end
time = os.time; date = os.date
TIMERS = {}
C_Timer = { After = function(d, fn) TIMERS[#TIMERS+1] = {NOW + d, fn} end, NewTicker = function() return stub end, NewTimer = function() return stub end }
wipe = function(t) for k in pairs(t) do t[k] = nil end return t end
table.wipe = wipe
tinsert, tremove, tconcat, sort = table.insert, table.remove, table.concat, table.sort
strsplit = function(sep, s) local out = {} for p in (s..sep):gmatch("(.-)%"..sep) do out[#out+1]=p end return unpack(out) end
strmatch, strfind, strsub, strlen, strlower, strupper, format, gsub, strbyte, strchar, strrep, strtrim = string.match, string.find, string.sub, string.len, string.lower, string.upper, string.format, string.gsub, string.byte, string.char, string.rep, function(s) return (s:gsub("^%s+",""):gsub("%s+$","")) end
floor, ceil, abs, max, min, sqrt, random, huge = math.floor, math.ceil, math.abs, math.max, math.min, math.sqrt, math.random, math.huge
function hooksecurefunc() end
ERRS = {}
function geterrorhandler() return function(e) ERRS[tostring(e)] = (ERRS[tostring(e)] or 0) + 1 end end
function IsControlKeyDown() return false end
function IsShiftKeyDown() return false end
function IsAltKeyDown() return false end
function issecretvalue() return false end
function InCombatLockdown() return false end
function UnitIsGhost() return false end
function UnitIsDeadOrGhost() return false end
function IsSwimming() return false end
function UnitOnTaxi() return false end
function IsFalling() return false end
function IsMounted() return false end
function IsFlying() return false end
function IsIndoors() return false end
function UnitLevel() return 60 end
function GetUnitSpeed() return 0 end
function UnitFactionGroup() return "Alliance", "Alliance" end
function UnitRace() return "Human", "Human", 1 end
function UnitClass() return "Mage", "MAGE", 8 end
function UnitName() return "Probe" end
function UnitGUID() return "Player-1-1" end
function UnitAffectingCombat() return false end
function UnitCastingInfo() return nil end
function UnitExists() return false end
function GetNumShapeshiftForms() return 0 end
function GetRealZoneText() return "x" end
function GetZoneText() return "x" end
function GetSubZoneText() return "" end
function GetBuildInfo() return "1.60.1", "70959", "x", 16001 end
function GetAddOnMemoryUsage() return 0 end
function UpdateAddOnMemoryUsage() end
function collectgarbage_() end
function GetLocale() return "enUS" end
function IsAddOnLoaded() return false end
function IsSpellKnown() return false end
function IsPlayerSpell() return false end
function GetItemCount() return 0 end
function GetFramerate() return 60 end
function GetCVar() return "0" end
function GetCVarBool() return false end
function SetCVar() end
function GetRealmName() return "x" end
function GetTaxiMapID() return nil end
function GetInstanceInfo() return "x", "none", 0, "", 0, 0, false, PMAP or 0 end
function IsInInstance() return false, "none" end
function UnitPosition() return PY or 0, PX or 0, 0, PMAP or 0 end
function GetPlayerFacing() return 0 end
function seterrorhandler() end
function securecallfunction(f, ...) return f(...) end
function xpcall_(f, h, ...) return xpcall(f, h) end
debugstack = function() return debug.traceback() end
C_Map = setmetatable({ GetBestMapForUnit = function() return 1423 end, GetWorldPosFromMapPos = function() return nil end,
    CanSetUserWaypointOnMap = function() return false end, GetUserWaypoint = function() return nil end, GetAreaInfo = function() return "x" end,
    GetPlayerMapPosition = function() return nil end, GetMapInfo = function() return nil end }, {__index = function() return function() return nil end end})
C_AddOns = { GetAddOnMetadata = function() return "3.1.0" end, IsAddOnLoaded = function() return false end }
GetAddOnMetadata = C_AddOns.GetAddOnMetadata
C_TaxiMap = { GetAllTaxiNodes = function() return {} end }
C_Spell = setmetatable({}, {__index = function() return function() return nil end end})
C_Traits = setmetatable({}, {__index = function() return function() return nil end end})
C_SuperTrack = setmetatable({}, {__index = function() return function() return nil end end})
C_Item = setmetatable({}, {__index = function() return function() return nil end end})
SlashCmdList = {}
Settings = stub
setmetatable(_G, { __index = function(t, k)
    if type(k) == "string" and (k:match("^C_") ) then return setmetatable({}, {__index = function() return function() return nil end end}) end
    local m = rawget(t, "MISSING"); if not m then m = {}; rawset(t, "MISSING", m) end
    m[k] = (m[k] or 0) + 1
    return nil end })
local addon = {}
ADDON = addon
function LOADF(path)
    local fh = assert(io.open(path, "rb")); local src = fh:read("*a"); fh:close()
    if src:sub(1,3) == "\239\187\191" then src = src:sub(4) end
    local f, e = loadstring(src, "@" .. path:match("[^/\\]+$"))
    if not f then error(e) end
    return f("Pathlab", addon)
end
function FIRE(ev, ...)
    for _, f in ipairs(FRAMES) do
        if f.events[ev] and f.scripts.OnEvent then f.scripts.OnEvent(f, ev, ...) end
    end
end
function TICK(dt)
    NOW = NOW + dt
    local due = {}
    for i = #TIMERS, 1, -1 do if TIMERS[i][1] <= NOW then due[#due+1] = table.remove(TIMERS, i) end end
    for _, t in ipairs(due) do t[2]() end
    for _, f in ipairs(FRAMES) do if f.scripts.OnUpdate then
        local ok, e = pcall(f.scripts.OnUpdate, f, dt)
        if not ok then ERRS[tostring(e)] = (ERRS[tostring(e)] or 0) + 1 end
    end end
end

-- El suelo de un trozo del mundo, sacado de la malla de PathLab: una rejilla de nx × ny casillas sobre la caja
-- (top, left, w, h en yardas; x norte, y oeste). Devuelve las filas como cadenas: "0" sin suelo por el que andar,
-- "1" tierra, "2" agua (se nada). Se pinta cada triángulo de cada tesela que toca la caja.
function GROUND(inst, top, left, w, h, nx, ny)
    local tiles = PathlabData and PathlabData[inst]
    if not tiles then return nil end
    local SIZE, SPAN, LIM, U = 32000, 67108864, 33554432, 60
    local floor, min, max = math.floor, math.min, math.max
    local grid = {}
    for i = 1, nx * ny do grid[i] = 0 end
    local function put(c, r, v)
        if c < 0 or r < 0 or c >= nx or r >= ny then return end
        local i = r * nx + c + 1
        if v == 1 or grid[i] == 0 then grid[i] = v end
    end
    local read = 0
    for tx = floor((top - h) * U / SIZE), floor(top * U / SIZE) do
        for ty = floor((left - w) * U / SIZE), floor(left * U / SIZE) do
            local key = (31 - ty) * 64 + 31 - tx
            local t = tiles[key]
            local ok, m = false, nil
            if t and t[1] then ok, m = pcall(ADDON.PackReader.read, t[1]) end
            if ok and type(m) == "table" and m.triangles then
                read = read + 1
                local ox, oy = tx * SIZE, ty * SIZE
                local pt, edge, first, swim = m.point, m.edge, m.first, m.swim
                -- cada vértice, ya en casillas (columna, fila)
                local vc, vr = {}, {}
                for i = 1, m.vertices do
                    local q = pt[i]
                    local y = q % SPAN
                    local x = (q - y) / SPAN - LIM
                    y = y - LIM
                    vc[i] = (left - (oy + y) / U) / w * nx
                    vr[i] = (top - (ox + x) / U) / h * ny
                end
                local piece = 1
                for tri = 1, m.triangles do
                    while piece < m.pieces and first[piece + 1] <= tri do piece = piece + 1 end
                    local v = swim and swim[piece] and 2 or 1
                    local b = 3 * (tri - 1)
                    local a1, a2, a3 = edge[b + 1] % SPAN, edge[b + 2] % SPAN, edge[b + 3] % SPAN
                    local c1, r1, c2, r2, c3, r3 = vc[a1], vr[a1], vc[a2], vr[a2], vc[a3], vr[a3]
                    if c1 and c2 and c3 then
                        local cmin, cmax = floor(min(c1, c2, c3)), floor(max(c1, c2, c3))
                        local rmin, rmax = floor(min(r1, r2, r3)), floor(max(r1, r2, r3))
                        if cmax >= 0 and rmax >= 0 and cmin < nx and rmin < ny then
                            put(floor(c1), floor(r1), v); put(floor(c2), floor(r2), v); put(floor(c3), floor(r3), v)
                            put(floor((c1 + c2 + c3) / 3), floor((r1 + r2 + r3) / 3), v)
                            if cmax - cmin > 1 or rmax - rmin > 1 then
                                local area = (c2 - c1) * (r3 - r1) - (c3 - c1) * (r2 - r1)
                                if area ~= 0 then
                                    for r = max(0, rmin), min(ny - 1, rmax) do
                                        for c = max(0, cmin), min(nx - 1, cmax) do
                                            local px, py = c + 0.5, r + 0.5
                                            local w1 = ((c2 - px) * (r3 - py) - (c3 - px) * (r2 - py)) / area
                                            local w2 = ((c3 - px) * (r1 - py) - (c1 - px) * (r3 - py)) / area
                                            if w1 >= 0 and w2 >= 0 and w1 + w2 <= 1 then put(c, r, v) end
                                        end
                                    end
                                end
                            end
                        end
                    end
                end
            end
        end
    end
    local rows = {}
    for r = 0, ny - 1 do rows[r + 1] = table.concat(grid, "", r * nx + 1, r * nx + nx) end
    rows.n = read
    return rows
end
