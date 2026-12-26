-- ===========================================================================
-- Game Data Recorder (对局数据记录)
--
-- Writes per-turn game data as comma-separated lines that start with "BLOG,".
-- 查看数据.html shows them; parse_blog.py turns them into CSV tables.
--
-- Civ6 Lua has no file I/O. The plugin GameDataRecorder.dll of this mod (loaded by
-- Civ6DllLoader) adds the global GameDataFile, and the lines go to
--   <Documents>\My Games\Sid Meier's Civilization VI\GameDataLogs\GameData_<game seed>.log
-- one file per game, appended to in every play session. Without the plugin, or when
-- the file cannot be written, the lines are printed to Lua.log instead.
--
-- Runs in a UI context, not as a gameplay script:
--   * City:GetTrade():GetIncomingRoutes() and the end-of-game graph data
--     (GameSummary.*) only exist in UI contexts.
--   * print() from a UI context lands in the same Lua.log, prefixed with the
--     context name ("GameDataRecorder: BLOG,..."); the parser reads both forms.
-- It only reads game state. Nothing here changes the game.
--
-- Line kinds (FORMAT.md in the source repository describes every field):
--   LOAD   once per game load / new game, marks where a play session starts
--   NAME   type id, its name in the game's language; once per load for every id that occurs in the other lines
--   CONT   the file could not be written any more: the session of that LOAD goes on in Lua.log
--   P      per major player, per turn (the AI lines are only a comparison)
--   C      per city of the local human player, per turn
--   Y      per city of the human player, per yield: total and the game's own tooltip breakdown
--   LBL    id, text of a tooltip line, "D" if it is a per-building or per-district detail line;
--          printed once per load; Y lines refer to it by number
--   CG     per city of the human player: database base great person points by class
--   GPP    human player, per great person class: points, points per turn, recruit cost
--   MOD    human player: coefficient-type modifiers that became active (+) or stopped (-)
--   GE / API  once per load: modifier counts, names of available game functions
--   ROME   per Rome player (Rome rework mod active), per turn
--   E      events: TECH, CIVIC, TBOOST, CBOOST, GP, CITY, GOV (human player only),
--          WONDER (everyone), PROJECT (human; space race for everyone), ERA
--   GDS / G  the game's own replay graph data, dumped at load and every N turns
-- ===========================================================================

local BLOG_VERSION = 4;

-- Dump the game's replay graph data (GameSummary) every N turns, in addition to
-- once at every load. 0 = only at load.
local REPLAY_DUMP_EVERY = 10;
-- Turns per G line, to keep each printed line short.
local REPLAY_CHUNK = 30;

-- ---------------------------------------------------------------------------
-- Output helpers
-- ---------------------------------------------------------------------------
local function Fmt(v)
    local t = type(v);
    if v == nil then return ""; end
    if t == "boolean" then return v and "1" or "0"; end
    if t == "number" then
        if v ~= v then return ""; end                    -- NaN
        if v == math.floor(v) then return string.format("%.0f", v); end
        return string.format("%.2f", v);
    end
    -- strings: no field separator or line break inside a field.
    -- ";" is kept: list fields (dedications, laws, replay values) use it.
    return (string.gsub(tostring(v), "[,\r\n]", " "));
end

-- Where the lines go. g_FileOpen is true while GameDataFile (the plugin) takes them.
-- Lines written before the file is opened are also kept in g_Early and copied to the file.
local g_FileOpen = false;
local g_FileName = nil;
local g_Early    = {};
local g_LoadKey  = "";     -- "turn,game seed,session" of this session's LOAD line

local function Output(line)
    if g_FileOpen then
        local ok, written = pcall(GameDataFile.Write, line);
        if ok and written == true then return; end
        g_FileOpen = false;
        print("output: writing to GameDataLogs\\" .. g_FileName .. ".log failed, continuing in Lua.log");
        if g_LoadKey ~= "" then print("BLOG,CONT," .. g_LoadKey); end
    elseif g_Early ~= nil and #g_Early < 100 then
        g_Early[#g_Early + 1] = line;
    end
    print(line);
end

-- Choose the output; called once, before the LOAD line. Always says in Lua.log which one is used.
local function OpenOutput(seed)
    local early = g_Early or {};
    g_Early = nil;
    -- [A-Za-z0-9_-] is what the plugin accepts
    local id = string.sub(string.gsub(Fmt(seed), "[^A-Za-z0-9_%-]", "_"), 1, 40);
    if id == "" then id = "noseed"; end
    g_FileName = "GameData_" .. id;
    if type(GameDataFile) ~= "table" then
        print("output: Lua.log (GameDataFile is missing: GameDataRecorder.dll is not loaded)");
        return;
    end
    local ok, opened = pcall(GameDataFile.Open, g_FileName);
    if not ok or opened ~= true then
        print("output: Lua.log (GameDataLogs\\" .. g_FileName .. ".log could not be opened)");
        return;
    end
    g_FileOpen = true;
    print("output: GameDataLogs\\" .. g_FileName .. ".log");
    for _, line in ipairs(early) do Output(line); end
end

local function Emit(...)
    local n = select('#', ...);
    local out = {};
    for i = 1, n do
        out[i] = Fmt((select(i, ...)));
    end
    Output("BLOG," .. table.concat(out, ","));
end

-- Errors are not fatal (the field stays empty), but each distinct message is
-- written once, so a wrong API name shows up in the log instead of hiding.
local g_ErrSeen, g_ErrCount = {}, 0;
-- First line of an error, without the traceback and without folders: "<path>/File.lua:12: text" becomes
-- "File.lua:12: text", because a path can contain the Windows user name and these files are passed on.
local function OneLine(err)
    local s = string.match(tostring(err), "^[^\r\n]*");
    s = string.gsub(s, "[A-Za-z]:[\\/][^:]*[\\/]", "");      -- C:\...\ or C:/.../
    s = string.gsub(s, "[\\/][\\/][^:]*[\\/]", "");           -- \\server\...\
    s = string.gsub(s, "%.%.%.[^:]*[\\/]", "");              -- ...shortened by the Lua VM\
    return s;
end
local function NoteError(err)
    local msg = OneLine(err);
    if g_ErrSeen[msg] or g_ErrCount >= 50 then return; end
    g_ErrSeen[msg] = true;
    g_ErrCount = g_ErrCount + 1;
    Output("api error (shown once): " .. msg);
end

local function CallerLine()
    local ok, info = pcall(function() return debug.getinfo(4, "l"); end);
    if ok and info and info.currentline then return tostring(info.currentline); end
    return "?";
end

-- pcall wrapper returning the first result, or nil on error.
local function Try(fn, ...)
    if type(fn) ~= "function" then
        NoteError("missing API function, called from line " .. CallerLine());
        return nil;
    end
    local ok, r = pcall(fn, ...);
    if ok then return r; end
    NoteError(r);
    return nil;
end

-- pcall wrapper for a block of code; returns true when it ran without error.
local function Guard(fn, ...)
    local ok, err = pcall(fn, ...);
    if not ok then NoteError(err); end
    return ok;
end

local function Turn()
    return Game.GetCurrentGameTurn();
end

-- ---------------------------------------------------------------------------
-- Static data, read once
-- ---------------------------------------------------------------------------
local g_WonderIdx   = {};   -- list of building indices with IsWonder
local g_IsWonder    = {};   -- [buildingIndex] = true
local g_Specialty   = {};   -- [districtIndex] = true for specialty districts (Districts.RequiresPopulation)
local g_SpaceRace   = {};   -- [projectIndex] = true (Projects.SpaceRace)
local g_TechRows    = {};
local g_CivicRows   = {};
local g_IsHD        = false;
local g_BuildingGPP = {};   -- [buildingIndex] = { {classIndex, points}, ... }
local g_DistrictGPP = {};   -- [districtIndex] = { {classIndex, points}, ... }
local g_GPClasses   = {};   -- GreatPersonClasses rows
local g_ModEffect   = {};   -- [ModifierId] = EffectType, coefficient-type effects only
local g_ModSource   = {};   -- [ModifierId] = "Policy:POLICY_X" etc.
local g_ModSourceId = {};   -- [ModifierId] = { type column, type id } of that source

-- Effects that act as coefficients: yield / production percentages, great person points
-- (flat and percent) and boost strength.
local function IsCoefficientEffect(e)
    if type(e) ~= "string" then return false; end
    local pctLike = string.find(e, "MODIFIER") or string.find(e, "PERCENT");
    if pctLike and (string.find(e, "YIELD") or string.find(e, "PRODUCTION") or string.find(e, "GREAT_PERSON")) then return true; end
    if string.find(e, "GREAT_PERSON_POINTS") then return true; end
    if string.find(e, "BOOST") and not string.find(e, "GRANT") then return true; end
    return false;
end

-- Tables that attach modifiers to a source: { table, source column, modifier column }.
local MODIFIER_SOURCES = {
    { "PolicyModifiers", "PolicyType", "ModifierId" },
    { "GovernmentModifiers", "GovernmentType", "ModifierId" },
    { "BuildingModifiers", "BuildingType", "ModifierId" },
    { "DistrictModifiers", "DistrictType", "ModifierId" },
    { "TraitModifiers", "TraitType", "ModifierId" },
    { "BeliefModifiers", "BeliefType", "ModifierID" },
    { "CommemorationModifiers", "CommemorationType", "ModifierId" },
    { "GovernorPromotionModifiers", "GovernorPromotionType", "ModifierId" },
    { "CivicModifiers", "CivicType", "ModifierId" },
    { "TechnologyModifiers", "TechnologyType", "ModifierId" },
    { "ProjectCompletionModifiers", "ProjectType", "ModifierId" },
    { "GreatPersonIndividualActionModifiers", "GreatPersonIndividualType", "ModifierId" },
    { "GreatWorkModifiers", "GreatWorkType", "ModifierID" },
    { "ImprovementModifiers", "ImprovementType", "ModifierID" },
    { "UnitAbilityModifiers", "UnitAbilityType", "ModifierId" },
    { "AllianceEffects", "AllianceType", "ModifierID" },
    { "EmergencyBuffs", "EmergencyType", "ModifierID" },
    { "ResolutionEffects", "ResolutionType", "ModifierId" },
    { "GameModifiers", nil, "ModifierId" },
};

local function InitStatic()
    for row in GameInfo.Buildings() do
        if row.IsWonder then
            g_WonderIdx[#g_WonderIdx + 1] = row.Index;
            g_IsWonder[row.Index] = true;
        end
    end
    for row in GameInfo.Districts() do
        if row.RequiresPopulation then g_Specialty[row.Index] = true; end
    end
    for row in GameInfo.Projects() do
        if row.SpaceRace then g_SpaceRace[row.Index] = true; end
    end
    for row in GameInfo.Technologies() do g_TechRows[#g_TechRows + 1] = row; end
    for row in GameInfo.Civics() do g_CivicRows[#g_CivicRows + 1] = row; end
    -- HD (和而不同) adds this table; used only to label the log.
    g_IsHD = (GameInfo.DistrictCorrespondingYieldType_HD ~= nil);

    for row in GameInfo.GreatPersonClasses() do g_GPClasses[#g_GPClasses + 1] = row; end
    Guard(function()
        for row in GameInfo.Building_GreatPersonPoints() do
            local b, c = GameInfo.Buildings[row.BuildingType], GameInfo.GreatPersonClasses[row.GreatPersonClassType];
            if b and c then
                g_BuildingGPP[b.Index] = g_BuildingGPP[b.Index] or {};
                table.insert(g_BuildingGPP[b.Index], { c.Index, row.PointsPerTurn });
            end
        end
    end);
    Guard(function()
        for row in GameInfo.District_GreatPersonPoints() do
            local d, c = GameInfo.Districts[row.DistrictType], GameInfo.GreatPersonClasses[row.GreatPersonClassType];
            if d and c then
                g_DistrictGPP[d.Index] = g_DistrictGPP[d.Index] or {};
                table.insert(g_DistrictGPP[d.Index], { c.Index, row.PointsPerTurn });
            end
        end
    end);
    Guard(function()
        for row in GameInfo.Modifiers() do
            local dm = GameInfo.DynamicModifiers[row.ModifierType];
            if dm and IsCoefficientEffect(dm.EffectType) then g_ModEffect[row.ModifierId] = dm.EffectType; end
        end
    end);
    for _, src in ipairs(MODIFIER_SOURCES) do
        local tname, typeCol, modCol = src[1], src[2], src[3];
        if GameInfo[tname] ~= nil then
            local prefix = string.gsub(string.gsub(tname, "Modifiers$", ""), "Effects$", "");
            Guard(function()
                for row in GameInfo[tname]() do
                    local id = row[modCol];
                    if id ~= nil and g_ModEffect[id] ~= nil and g_ModSource[id] == nil then
                        g_ModSource[id] = prefix .. ":" .. tostring(typeCol and row[typeCol] or "");
                        if typeCol then g_ModSourceId[id] = { typeCol, row[typeCol] }; end
                    end
                end
            end);
        end
    end
end

-- ---------------------------------------------------------------------------
-- Names. The lines above and below hold type ids (TECH_POTTERY); a NAME line gives the name the game shows
-- for an id, in the language the game runs in. Written once per load, when the id occurs for the first time.
-- Names come only from the game's own tables (GameInfo), so names changed or added by other mods are right too.
-- ---------------------------------------------------------------------------
local NAME_COLUMN = { CommemorationTypes = "CategoryDescription", RRW_Laws = "NameTag" };   -- other tables: "Name"
local TABLE_OF_COLUMN = {      -- the type columns of MODIFIER_SOURCES
    PolicyType = "Policies", GovernmentType = "Governments", BuildingType = "Buildings", DistrictType = "Districts",
    TraitType = "Traits", BeliefType = "Beliefs", CommemorationType = "CommemorationTypes",
    GovernorPromotionType = "GovernorPromotions", CivicType = "Civics", TechnologyType = "Technologies",
    ProjectType = "Projects", GreatPersonIndividualType = "GreatPersonIndividuals", GreatWorkType = "GreatWorks",
    ImprovementType = "Improvements", UnitAbilityType = "UnitAbilities", AllianceType = "Alliances",
    EmergencyType = "EmergencyAlliances", ResolutionType = "Resolutions",
};
local g_Named = {};            -- [id] = true once looked up

-- Writes the NAME line of an id if it has not been written yet; returns the id, so it can be used inside Emit(...).
-- key: what the other lines call it, when that is not the type id itself (ERA:3).
local function Named(tableName, id, key)
    key = key or id;
    if type(key) ~= "string" or key == "" or g_Named[key] then return id; end
    g_Named[key] = true;
    local tbl = GameInfo[tableName];
    local row = tbl ~= nil and Try(function() return tbl[id]; end) or nil;
    local tag = row and row[NAME_COLUMN[tableName] or "Name"];
    if type(tag) == "string" and tag ~= "" then
        local name = Try(Locale.Lookup, tag);
        if type(name) == "string" and name ~= tag then            -- the tag comes back when there is no text
            name = string.gsub(name, "%[[^%]]*%]", " ");          -- [ICON_x] [COLOR_x] [NEWLINE]
            name = string.gsub(name, "[ \t\r\n,]+", " ");
            name = string.match(name, "^ ?(.-) ?$") or "";
            if name ~= "" then Emit("NAME", key, name); end
        end
    end
    return id;
end

-- An era is a number in the other lines; its NAME line has the id "ERA:<number>".
local function NamedEra(n)
    if type(n) == "number" and n >= 0 then Named("Eras", n, "ERA:" .. Fmt(n)); end
    return n;
end

-- ---------------------------------------------------------------------------
-- Rome rework mod (optional). It shares its gameplay functions through
-- ExposedMembers.RRW; every call is guarded so the logger works without it.
-- ---------------------------------------------------------------------------
local function RRW()
    if ExposedMembers == nil then return nil; end
    local r = ExposedMembers.RRW;
    if r == nil or r.IsRome == nil or r.GetCityRankById == nil then return nil; end
    return r;
end

local function IsRome(pid)
    local r = RRW();
    if r == nil then return false; end
    return Try(r.IsRome, pid) == true;
end

-- Domestic trade routes that end in this city, one per origin city
-- (same rules as the Rome mod's RRW_Bridge.UI_CountIncomingDomesticRoutes).
local function CountIncomingDomesticRoutes(city, pid)
    local trade = city:GetTrade();
    if trade == nil or trade.GetIncomingRoutes == nil then return nil; end
    local routes = trade:GetIncomingRoutes();
    if routes == nil then return 0; end
    local cid = city:GetID();
    local seen, n = {}, 0;
    for _, route in ipairs(routes) do
        if route.OriginCityPlayer ~= nil
           and route.OriginCityPlayer == route.DestinationCityPlayer
           and route.DestinationCityPlayer == pid
           and route.DestinationCityID == cid then
            local key = tostring(route.OriginCityID);
            if not seen[key] then seen[key] = true; n = n + 1; end
        end
    end
    return n;
end

-- ---------------------------------------------------------------------------
-- Tech / civic progress cache, to measure how many points a boost added.
-- Refreshed at the start of every turn; a boost's amount is the progress after
-- the boost minus the cached progress. Reliable for boosts the human triggers
-- during their turn; boosts that fire during turn processing (cur=1 in the log)
-- may include that turn's research, and AI boosts are often missed (amount 0).
-- ---------------------------------------------------------------------------
local g_TechProg  = {};   -- [pid][techIndex]  = progress
local g_CivicProg = {};   -- [pid][civicIndex] = progress
local g_BoostAmt  = {};   -- [pid]["T"..idx / "C"..idx] = measured amount

local function RefreshProgress(pid)
    local p = Players[pid];
    if p == nil then return; end
    local techs, culture = p:GetTechs(), p:GetCulture();
    local tp, cp = {}, {};
    Guard(function()
        for _, row in ipairs(g_TechRows) do tp[row.Index] = techs:GetResearchProgress(row.Index); end
    end);
    Guard(function()
        for _, row in ipairs(g_CivicRows) do cp[row.Index] = culture:GetCulturalProgress(row.Index); end
    end);
    g_TechProg[pid] = tp;
    g_CivicProg[pid] = cp;
    g_BoostAmt[pid] = g_BoostAmt[pid] or {};
end

local function MajorIDs()
    return Try(PlayerManager.GetAliveMajorIDs) or {};
end

-- Boost amounts are measured for the human player only.
local function RefreshAllProgress()
    local pid = Game.GetLocalPlayer();
    if pid ~= nil and pid >= 0 then RefreshProgress(pid); end
end

local function IsMajor(pid)
    local p = Players[pid];
    return p ~= nil and Try(p.IsMajor, p) == true;
end

local YIELDS = { "FOOD", "PRODUCTION", "GOLD", "SCIENCE", "CULTURE", "FAITH" };

-- ---------------------------------------------------------------------------
-- Human player only: yield breakdown, great person points, active modifiers
-- ---------------------------------------------------------------------------

local function ToNum(s)
    if s == nil then return nil; end
    return tonumber((string.gsub(s, ",", "")));
end

-- ASCII classes only: in the game's Lua VM %d and %s are locale-dependent and match some
-- UTF-8 continuation bytes (0xA0, 0xB9), which breaks Chinese text.
local NUM = "[+-]?[0-9][0-9,]*%.?[0-9]*";

-- Same cleaning for tooltip labels and for the building / district names they are compared with.
local function CleanLabel(text)
    local label = string.gsub(text, "%[[^%]]*%]", "");
    label = string.gsub(label, NUM .. "%%?", "");
    label = string.gsub(label, "[%(%)|;:]", " ");
    label = string.gsub(label, "[ \t]+", " ");
    return string.match(label, "^[ \t]*(.-)[ \t]*$") or "";
end

-- The flat part of the tooltip has summary lines ("from Buildings", "from Districts") followed by
-- one line per building or district (LOC_CITY_YIELD_FROM_BUILDINGS_TOOLTIP / _DISTRICTS_TOOLTIP,
-- "<value> from <name>"). Those detail lines repeat part of a summary line, so they are marked
-- and the parser leaves them out of the sum.
local g_DetailNames = nil;
local function IsDetailLabel(label)
    if g_DetailNames == nil then
        g_DetailNames = {};
        for _, tbl in ipairs({ GameInfo.Buildings, GameInfo.Districts }) do
            for row in tbl() do
                local name = row.Name and Try(Locale.Lookup, row.Name);
                if type(name) == "string" then
                    name = CleanLabel(name);
                    if name ~= "" then g_DetailNames[#g_DetailNames + 1] = name; end
                end
            end
        end
    end
    local n = #label;
    for _, name in ipairs(g_DetailNames) do
        if #name <= n and string.sub(label, n - #name + 1) == name then return true; end
    end
    return false;
end

-- Tooltip line labels are written once per load as LBL lines (id, text, "D" for a detail line);
-- Y lines refer to them by number.
local g_Labels, g_LabelCount = {}, 0;
local function LabelId(text)
    local id = g_Labels[text];
    if id == nil then
        g_LabelCount = g_LabelCount + 1;
        id = g_LabelCount;
        g_Labels[text] = id;
        Emit("LBL", id, text, IsDetailLabel(text) and "D" or "");
    end
    return id;
end

-- City:GetYieldToolTip(yield) is the game's own breakdown (the yield tooltip of the city panel,
-- CitySupport.lua): flat lines "<value> from <source>" and percent lines
-- "<pct>% (<value>) from Modifiers" / "... from Amenities". The zh text uses full-width brackets.
-- The production bonus lines ("-15 towards districts") are percentages too, but the game writes neither the
-- percent sign nor the amount: they are returned with the percentage and no value.
-- Returns a list of { value or nil, pct or nil, labelId }.
local g_BonusLabels = nil;
local function IsBonusLabel(label)
    if g_BonusLabels == nil then
        g_BonusLabels = {};
        for _, what in ipairs({ "BUILDING", "DISTRICT", "UNIT" }) do
            local tag = "LOC_CITY_YIELD_FROM_" .. what .. "_PRODUCTION_BONUS";
            local text = Try(Locale.Lookup, tag, 0);
            if type(text) == "string" and text ~= tag then
                text = CleanLabel((string.gsub(text, "{[^}]*}", "")));
                if text ~= "" then g_BonusLabels[text] = true; end
            end
        end
    end
    return g_BonusLabels[label] == true;
end

local function ParseYieldTooltip(tt)
    local out = {};
    if type(tt) ~= "string" or tt == "" then return out; end
    local s = string.gsub(tt, "%[NEWLINE%]", "\n");
    s = string.gsub(s, "%[[^%]]*%]", "");                 -- [ICON_x] [COLOR_x] [ENDCOLOR]
    s = string.gsub(s, "（", "(");
    s = string.gsub(s, "）", ")");
    for line in string.gmatch(s, "[^\r\n]+") do
        local pctS, actS = string.match(line, "(" .. NUM .. ")%%[ \t]*%([ \t]*(" .. NUM .. ")[ \t]*%)");
        local val, pct;
        if pctS ~= nil then
            pct = ToNum(pctS);
            val = ToNum(actS);
        else
            val = ToNum(string.match(line, NUM));
        end
        local label = CleanLabel(line);
        if pct == nil and (string.match(line, NUM .. "%%") or IsBonusLabel(label)) then
            pct, val = val, nil;
        end
        if val ~= nil or label ~= "" then
            out[#out + 1] = { val, pct, LabelId(label) };
        end
    end
    return out;
end

local function EmitCityYields(city, turn, cid, totals)
    for i, k in ipairs(YIELDS) do
        local tt = Try(city.GetYieldToolTip, city, YieldTypes[k]);
        local parts = {};
        for _, e in ipairs(ParseYieldTooltip(tt)) do
            parts[#parts + 1] = Fmt(e[1]) .. "|" .. Fmt(e[2]) .. "|" .. e[3];
        end
        Emit("Y", turn, cid, k, totals[i], table.concat(parts, ";"));
    end
end

-- Base great person points of a city, read from the database (Building_GreatPersonPoints,
-- District_GreatPersonPoints) for the buildings it has and its completed districts.
-- These tables hold the values the game uses, HD's changes included. Specialists, projects
-- and modifiers are not in here: the player's real per-turn total is in the GPP line.
local function CityBaseGPP(city)
    local pts = {};
    Guard(function()
        local bl = city:GetBuildings();
        for idx, list in pairs(g_BuildingGPP) do
            if bl:HasBuilding(idx) then
                for _, e in ipairs(list) do pts[e[1]] = (pts[e[1]] or 0) + e[2]; end
            end
        end
    end);
    Guard(function()
        for _, d in city:GetDistricts():Members() do
            local list = d:IsComplete() and g_DistrictGPP[d:GetType()] or nil;
            if list ~= nil then
                for _, e in ipairs(list) do pts[e[1]] = (pts[e[1]] or 0) + e[2]; end
            end
        end
    end);
    return pts;
end

local function ClassName(idx)
    local row = GameInfo.GreatPersonClasses[idx];
    return row and row.GreatPersonClassType or tostring(idx);
end

local function EmitCityGPP(turn, cid, pts)
    local parts = {};
    for idx, v in pairs(pts) do
        Named("GreatPersonClasses", ClassName(idx));
        parts[#parts + 1] = string.gsub(ClassName(idx), "^GREAT_PERSON_CLASS_", "") .. "=" .. Fmt(v);
    end
    table.sort(parts);
    Emit("CG", turn, cid, table.concat(parts, ";"));
end

-- Per class: points so far, points per turn (the game's own numbers, all sources and
-- multipliers included), the recruit cost of the current candidate (great people timeline),
-- and the sum of the cities' database base points.
local function EmitPlayerGPP(pid, turn, baseSum)
    local p = Players[pid];
    local gpp = p:GetGreatPeoplePoints();
    local candidate = {};
    Guard(function()
        for _, e in ipairs(Game.GetGreatPeople():GetTimeline() or {}) do
            if e.Class ~= nil and e.Claimant == nil and candidate[e.Class] == nil then candidate[e.Class] = e; end
        end
    end);
    for _, row in ipairs(g_GPClasses) do
        local total = Try(gpp.GetPointsTotal, gpp, row.Index);
        local per   = Try(gpp.GetPointsPerTurn, gpp, row.Index);
        local e = candidate[row.Index];
        if (total ~= nil and total > 0) or (per ~= nil and per > 0) or e ~= nil or baseSum[row.Index] then
            local ind = (e ~= nil and e.Individual ~= nil) and GameInfo.GreatPersonIndividuals[e.Individual] or nil;
            Emit("GPP", turn, pid, Named("GreatPersonClasses", row.GreatPersonClassType), total, per, e and e.Cost,
                 ind and Named("GreatPersonIndividuals", ind.GreatPersonIndividualType) or "", baseSum[row.Index] or 0);
        end
    end
end

-- Active coefficient-type modifiers of the human player, from the game's own modifier list
-- (GameEffects, as HD's Gameplay/CityYield.lua uses it). Printed as changes: "+" when one
-- becomes active, "-" when it stops; "RESET" and the full list at every load.
-- Only the owner requirements are checked here; subject requirements (e.g. "cities with a
-- campus") are not, so a listed modifier may not apply to every city. The per-city percent
-- total that really applies is in the Y lines.
local g_ModObj = {};      -- [objectId] = false | info table
local g_ModLive = {};     -- [objectId] = info, as last printed

local function ArgOf(args, name)
    if type(args) ~= "table" then return nil; end
    return args[name];
end

local function ModInfo(obj)
    local info = g_ModObj[obj];
    if info ~= nil then return info; end
    info = false;
    local def = Try(GameEffects.GetModifierDefinition, obj);
    local id = def and def.Id;
    if id ~= nil and g_ModEffect[id] ~= nil then
        local args = def.Arguments;
        local target = ArgOf(args, "YieldType") or ArgOf(args, "GreatPersonClassType")
                    or ArgOf(args, "DistrictType") or ArgOf(args, "BuildingType") or "";
        info = { id = id, effect = g_ModEffect[id], source = g_ModSource[id] or "",
                 target = target, amount = ArgOf(args, "Amount") or ArgOf(args, "Percent") or "",
                 owner = Try(GameEffects.GetModifierOwner, obj) };
        info.ownerStr = (info.owner ~= nil) and (Try(GameEffects.GetObjectString, info.owner) or "") or "";
    end
    g_ModObj[obj] = info;
    return info;
end

local TARGET_TABLES = { "Yields", "GreatPersonClasses", "Districts", "Buildings" };
local function EmitMod(turn, sign, info)
    local src = g_ModSourceId[info.id];
    if src ~= nil then Named(TABLE_OF_COLUMN[src[1]], src[2]); end
    if type(info.target) == "string" and info.target ~= "" and not g_Named[info.target] then
        for _, name in ipairs(TARGET_TABLES) do
            if GameInfo[name] ~= nil and Try(function() return GameInfo[name][info.target]; end) then
                Named(name, info.target);
                break;
            end
        end
    end
    Emit("MOD", turn, sign, info.id, info.source, info.effect, info.target, info.amount, info.ownerStr);
end

local function ScanModifiers(pid, turn, full)
    if GameEffects == nil or GameEffects.GetModifiers == nil then
        if full then Emit("GE", turn, "no GameEffects in this context"); end
        return;
    end
    local all = Try(GameEffects.GetModifiers) or {};
    local now, nRelevant = {}, 0;
    for _, obj in ipairs(all) do
        local info = ModInfo(obj);
        if info then
            nRelevant = nRelevant + 1;
            if info.owner ~= nil and Try(GameEffects.GetObjectsPlayerId, info.owner) == pid
               and Try(GameEffects.GetModifierActive, obj) then
                local rs = Try(GameEffects.GetModifierOwnerRequirementSet, obj);
                if not rs or Try(GameEffects.GetRequirementSetState, rs) == "Met" then
                    now[obj] = info;
                end
            end
        end
    end
    if full then
        Emit("GE", turn, #all, nRelevant);
        Emit("MOD", turn, "RESET");
        for _, info in pairs(now) do EmitMod(turn, "+", info); end
    else
        for obj, info in pairs(now) do
            if g_ModLive[obj] == nil then EmitMod(turn, "+", info); end
        end
        for obj, info in pairs(g_ModLive) do
            if now[obj] == nil then EmitMod(turn, "-", info); end
        end
    end
    g_ModLive = now;
end

-- Names of the functions the game exposes on a few objects, printed once per load, so the
-- next version can use per-city APIs that exist but are not used by the game's own UI scripts.
local function ListNames(obj)
    local names, seen = {}, {};
    local function add(t)
        if type(t) ~= "table" then return; end
        for k, _ in pairs(t) do
            if type(k) == "string" and not seen[k] then seen[k] = true; names[#names + 1] = k; end
        end
    end
    add(obj);
    local ok, mt = pcall(getmetatable, obj);
    if ok and type(mt) == "table" then add(mt.__index); end
    table.sort(names);
    return names;
end

local function DumpAPI()
    local pid = Game.GetLocalPlayer();
    local p = Players[pid];
    local city = p and Try(function() return p:GetCities():GetCapitalCity(); end);
    if city == nil then
        -- before the first city: GetCities():Members() gives the first city if there is one
        city = p and Try(function()
            for _, c in p:GetCities():Members() do return c; end
        end);
    end
    local objs = {
        { "GameEffects", function() return GameEffects; end },
        { "Player", function() return p; end },
        { "PlayerGreatPeoplePoints", function() return p:GetGreatPeoplePoints(); end },
        { "GreatPeople", function() return Game.GetGreatPeople(); end },
        { "City", function() return city; end },
        { "CityCitizens", function() return city:GetCitizens(); end },
        { "CityGrowth", function() return city:GetGrowth(); end },
        { "CityDistricts", function() return city:GetDistricts(); end },
    };
    for _, o in ipairs(objs) do
        local cityObj = string.sub(o[1], 1, 4) == "City";
        if cityObj and city == nil then
            Emit("API", o[1], 0, "no city yet");
        else Guard(function()
            local names = ListNames(o[2]());
            local i = 1;
            while i <= #names do
                local chunk = {};
                for j = i, math.min(i + 39, #names) do chunk[#chunk + 1] = names[j]; end
                Emit("API", o[1], i, table.concat(chunk, ";"));
                i = i + 40;
            end
            if #names == 0 then Emit("API", o[1], 0, ""); end
        end); end
    end
end

-- ---------------------------------------------------------------------------
-- Per-turn snapshot
-- ---------------------------------------------------------------------------

local function ProductionOf(city)
    local hash = Try(function() return city:GetBuildQueue():GetCurrentProductionTypeHash(); end);
    if hash == nil or hash == 0 then return "-", ""; end
    local b = GameInfo.Buildings[hash];
    if b ~= nil then return (b.IsWonder and "W" or "B"), Named("Buildings", b.BuildingType); end
    local d = GameInfo.Districts[hash];
    if d ~= nil then return "D", Named("Districts", d.DistrictType); end
    local u = GameInfo.Units[hash];
    if u ~= nil then return "U", Named("Units", u.UnitType); end
    local pr = GameInfo.Projects[hash];
    if pr ~= nil then return "P", Named("Projects", pr.ProjectType); end
    return "?", "";
end

local function SnapshotPlayer(pid, turn, isLocalHuman, rrw, rome)
    local p = Players[pid];
    if p == nil then return; end
    local cfg = PlayerConfigurations[pid];
    local civ    = cfg and Try(cfg.GetCivilizationTypeName, cfg) or "";
    local leader = cfg and Try(cfg.GetLeaderTypeName, cfg) or "";
    local human  = Try(p.IsHuman, p) == true;
    Named("Civilizations", civ);
    Named("Leaders", leader);

    local techs, culture = p:GetTechs(), p:GetCulture();
    local sci     = Try(techs.GetScienceYield, techs);
    local cul     = Try(culture.GetCultureYield, culture);
    local tre     = p:GetTreasury();
    local goldNet = Try(function() return tre:GetGoldYield() - tre:GetTotalMaintenance(); end);
    local goldBal = Try(tre.GetGoldBalance, tre);
    local rel     = p:GetReligion();
    local faith   = Try(rel.GetFaithYield, rel);
    local faithB  = Try(rel.GetFaithBalance, rel);
    local tourism = Try(function() return p:GetStats():GetTourism(); end);

    -- techs / civics completed
    local nTech, nCivic = 0, 0;
    Guard(function()
        for _, row in ipairs(g_TechRows) do if techs:HasTech(row.Index) then nTech = nTech + 1; end end
    end);
    Guard(function()
        for _, row in ipairs(g_CivicRows) do if culture:HasCivic(row.Index) then nCivic = nCivic + 1; end end
    end);
    local curTech, curCivic = "", "";
    Guard(function()
        local t = techs:GetResearchingTech();
        if t ~= nil and t >= 0 and GameInfo.Technologies[t] then curTech = Named("Technologies", GameInfo.Technologies[t].TechnologyType); end
        local c = culture:GetProgressingCivic();
        if c ~= nil and c >= 0 and GameInfo.Civics[c] then curCivic = Named("Civics", GameInfo.Civics[c].CivicType); end
    end);

    -- government
    local gov, tier = "", "";
    Guard(function()
        local g = culture:GetCurrentGovernment();
        local info = (g ~= nil and g >= 0) and GameInfo.Governments[g] or nil;
        if info ~= nil then gov = Named("Governments", info.GovernmentType); tier = info.Tier or ""; end
    end);

    -- eras
    local era, score, darkT, goldT, age, deds = "", "", "", "", "", "";
    Guard(function()
        local eras = Game.GetEras();
        era   = NamedEra(eras:GetCurrentEra());
        score = eras:GetPlayerCurrentScore(pid);
        darkT = eras:GetPlayerDarkAgeThreshold(pid);
        goldT = eras:GetPlayerGoldenAgeThreshold(pid);
        if eras:HasHeroicGoldenAge(pid) then age = "HEROIC";
        elseif eras:HasGoldenAge(pid) then age = "GOLDEN";
        elseif eras:HasDarkAge(pid) then age = "DARK";
        else age = "NORMAL"; end
        local list = {};
        for _, c in ipairs(eras:GetPlayerActiveCommemorations(pid) or {}) do
            local info = GameInfo.CommemorationTypes[c];
            list[#list + 1] = info and Named("CommemorationTypes", info.CommemorationType) or tostring(c);
        end
        deds = table.concat(list, ";");
    end);

    -- trade
    local routes, routeCap = "", "";
    Guard(function()
        local tr = p:GetTrade();
        routes = tr:GetNumOutgoingRoutes();
        routeCap = tr:GetOutgoingRouteCapacity();
    end);

    -- one pass over the cities
    local nCities, pop, prod, food, wonders, spec = 0, 0, 0, 0, 0, 0;
    local rankCount = { 0, 0, 0, 0 };
    local capitalIn, metroRoutes = "", 0;
    local cityLines = {};
    local gppBase = {};
    local function CityPass(city)
        nCities = nCities + 1;
        local cpop = city:GetPopulation() or 0;
        pop  = pop + cpop;
        local y = {};
        for i, k in ipairs(YIELDS) do y[i] = city:GetYield(YieldTypes[k]) or 0; end
        food = food + y[1];
        prod = prod + y[2];

        local nSpec, nDist = 0, 0;
        Guard(function()
            for _, d in city:GetDistricts():Members() do
                if d:IsComplete() then
                    nDist = nDist + 1;
                    if g_Specialty[d:GetType()] then nSpec = nSpec + 1; end
                end
            end
        end);
        spec = spec + nSpec;

        local nWonder = 0;
        local bl = city:GetBuildings();
        for _, idx in ipairs(g_WonderIdx) do
            if bl:HasBuilding(idx) then nWonder = nWonder + 1; end
        end
        wonders = wonders + nWonder;

        local isCap = Try(city.IsCapital, city) == true;

        local rank, inRoutes, pct = "", "", "";
        if rome then
            rank = Try(rrw.GetCityRankById, pid, city:GetID()) or 0;
            inRoutes = CountIncomingDomesticRoutes(city, pid) or "";
            if type(rank) == "number" and rank >= 1 and rank <= 4 then
                rankCount[rank] = rankCount[rank] + 1;
            end
            if type(rank) == "number" and type(inRoutes) == "number" then
                if rank >= 3 then
                    local per = Try(rrw.GetRoutePctPerRoute, pid, rank >= 4) or 0;
                    pct = per * inRoutes;
                    metroRoutes = metroRoutes + inRoutes;
                else
                    pct = 0;
                end
            end
            if isCap then capitalIn = inRoutes; end
        end

        if isLocalHuman then
            local kind, what = ProductionOf(city);
            local surplus = Try(function() return city:GetGrowth():GetFoodSurplus(); end);
            local line = {
                "C", turn, pid, city:GetID(), Try(function() return Locale.Lookup(city:GetName()); end) or "",
                isCap, cpop, y[1], y[2], y[3], y[4], y[5], y[6], surplus,
                nSpec, nDist, nWonder, kind, what, rank, inRoutes, pct };
            line.n = 22;
            cityLines[#cityLines + 1] = line;
            local cid = city:GetID();
            Guard(EmitCityYields, city, turn, cid, y);
            local pts = CityBaseGPP(city);
            for idx, v in pairs(pts) do gppBase[idx] = (gppBase[idx] or 0) + v; end
            EmitCityGPP(turn, cid, pts);
        end
    end
    Guard(function()
        for _, city in p:GetCities():Members() do Guard(CityPass, city); end
    end);

    Emit("P", turn, pid, civ, leader, human,
         sci, cul, goldNet, goldBal, faith, faithB, prod, food, tourism,
         nCities, pop, spec, wonders, nTech, nCivic, curTech, curCivic,
         gov, tier, era, score, darkT, goldT, age, deds, routes, routeCap);

    for _, l in ipairs(cityLines) do Emit(unpack(l, 1, l.n)); end

    if isLocalHuman then
        Guard(EmitPlayerGPP, pid, turn, gppBase);
        Guard(ScanModifiers, pid, turn, false);
    end

    if rome then
        local laws = {};
        Guard(function()
            local n = rrw.LAW_STAGE_COUNT or 0;
            for stage = 0, n - 1 do
                local law = Try(rrw.GetEnactedLaw, pid, stage);
                if law ~= nil then
                    Named("RRW_Laws", law);
                    local lt = Try(rrw.GetLawEnactedTurn, pid, law);
                    laws[#laws + 1] = tostring(stage) .. ":" .. tostring(law) .. "@" .. Fmt(lt);
                end
            end
        end);
        Emit("ROME", turn, pid, rankCount[1], rankCount[2], rankCount[3], rankCount[4],
             capitalIn, metroRoutes, table.concat(laws, ";"));
    end
end

local g_LastSnapTurn = -1;

local function Snapshot()
    local turn = Turn();
    local localPid = Game.GetLocalPlayer();
    local rrw = RRW();
    for _, pid in ipairs(MajorIDs()) do
        local ok, err = pcall(SnapshotPlayer, pid, turn, pid == localPid, rrw, rrw ~= nil and IsRome(pid));
        if not ok then Output("snapshot error for player " .. tostring(pid) .. ": " .. OneLine(err)); end
    end
    g_LastSnapTurn = turn;
end

-- ---------------------------------------------------------------------------
-- The game's own replay graph data (the end-of-game graphs).
-- GameSummary.CoalesceDataSet(i, firstTurn, lastTurn) returns
-- [playerId] = { [turn] = value } (see EndGameReplayLogic.lua).
-- ---------------------------------------------------------------------------
local function DumpReplay(reason)
    if GameSummary == nil or GameSummary.GetDataSetCount == nil then
        Emit("GINFO", Turn(), reason, "no GameSummary in this context");
        return;
    end
    local first = Try(GameConfiguration.GetStartTurn) or 1;
    local last  = Turn();
    local count = Try(GameSummary.GetDataSetCount) or 0;
    Emit("GINFO", last, reason, count, first);
    for i = 0, count - 1 do
        local name = Try(GameSummary.GetDataSetName, i) or ("DS" .. i);
        local has  = Try(GameSummary.HasDataSetValues, i);
        local disp = Try(function() return Locale.Lookup(GameSummary.GetDataSetDisplayName(i)); end) or "";
        Emit("GDS", last, i, name, disp, has);
        if has then
            local data = Try(GameSummary.CoalesceDataSet, i, first, last);
            if type(data) == "table" then
                for pid, turns in pairs(data) do
                    if IsMajor(pid) and type(turns) == "table" then
                        local t0 = first;
                        while t0 <= last do
                            local vals = {};
                            local t1 = math.min(t0 + REPLAY_CHUNK - 1, last);
                            for t = t0, t1 do vals[#vals + 1] = Fmt(turns[t]); end
                            Emit("G", last, name, pid, t0, table.concat(vals, ";"));
                            t0 = t1 + 1;
                        end
                    end
                end
            end
        end
    end
end

-- ---------------------------------------------------------------------------
-- Load marker
-- ---------------------------------------------------------------------------
local g_Ready = false;

local function EmitLoad()
    local localPid = Game.GetLocalPlayer();
    local cfg = (localPid ~= nil and localPid >= 0) and PlayerConfigurations[localPid] or nil;
    local speed = Try(function()
        local s = GameInfo.GameSpeeds[GameConfiguration.GetGameSpeedType()];
        return s and s.GameSpeedType or "";
    end) or "";
    local mapSize = Try(function()
        local s = GameInfo.Maps[Map.GetMapSize()];
        return s and s.MapSizeType or "";
    end) or "";
    local seed = Try(GameConfiguration.GetValue, "GAME_SYNC_RANDOM_SEED");
    -- start time of this session: lets the parser order sessions and drop duplicate copies
    local session = Try(function() return os.time(); end);
    OpenOutput(seed);
    g_LoadKey = table.concat({ Fmt(Turn()), Fmt(seed), Fmt(session) }, ",");
    Emit("LOAD", Turn(), BLOG_VERSION,
         seed,
         Try(MapConfiguration.GetValue, "RANDOM_SEED"),
         localPid,
         cfg and Try(cfg.GetCivilizationTypeName, cfg) or "",
         cfg and Try(cfg.GetLeaderTypeName, cfg) or "",
         speed, mapSize, Try(GameConfiguration.GetStartTurn),
         g_IsHD, RRW() ~= nil, #MajorIDs(), session);
    if cfg then
        Named("Civilizations", Try(cfg.GetCivilizationTypeName, cfg));
        Named("Leaders", Try(cfg.GetLeaderTypeName, cfg));
    end
    Named("GameSpeeds", speed);
    Named("Maps", mapSize);
end

local function OnReady()
    if g_Ready then return; end
    g_Ready = true;
    EmitLoad();
    Guard(DumpAPI);
    local pid = Game.GetLocalPlayer();
    if pid ~= nil and pid >= 0 then Guard(ScanModifiers, pid, Turn(), true); end
    RefreshAllProgress();
    local ok, err = pcall(DumpReplay, "load");
    if not ok then Output("replay dump error: " .. OneLine(err)); end
end

-- ---------------------------------------------------------------------------
-- Turn hooks
-- ---------------------------------------------------------------------------
-- The human's End Turn: the state they played the turn with, before the game
-- processes the turn. One snapshot per turn for every major civ.
local function OnLocalPlayerTurnEnd()
    OnReady();
    Snapshot();
    if REPLAY_DUMP_EVERY > 0 and Turn() % REPLAY_DUMP_EVERY == 0 then
        local ok, err = pcall(DumpReplay, "periodic");
        if not ok then Output("replay dump error: " .. OneLine(err)); end
    end
end

-- No human local player (autoplay / observer): snapshot at the game's turn end instead.
local function OnTurnEnd()
    local localPid = Game.GetLocalPlayer();
    if localPid ~= nil and localPid >= 0 and Players[localPid] ~= nil and Players[localPid]:IsAlive() then
        return;
    end
    OnReady();
    if g_LastSnapTurn ~= Turn() then Snapshot(); end
end

local function OnTurnBegin()
    OnReady();
    RefreshAllProgress();
end

-- ---------------------------------------------------------------------------
-- Events
-- ---------------------------------------------------------------------------
local function OnResearchCompleted(pid, idx, canceled)
    if not g_Ready or pid ~= Game.GetLocalPlayer() then return; end
    local info = GameInfo.Technologies[idx];
    if info == nil then return; end
    local techs = Players[pid]:GetTechs();
    local cost = Try(techs.GetResearchCost, techs, idx);
    local boosted = Try(techs.HasBoostBeenTriggered, techs, idx);
    local amt = g_BoostAmt[pid] and g_BoostAmt[pid]["T" .. idx];
    Emit("E", Turn(), "TECH", pid, Named("Technologies", info.TechnologyType), cost, boosted, amt, canceled);
    if g_TechProg[pid] then g_TechProg[pid][idx] = cost; end
end

local function OnCivicCompleted(pid, idx, canceled)
    if not g_Ready or pid ~= Game.GetLocalPlayer() then return; end
    local info = GameInfo.Civics[idx];
    if info == nil then return; end
    local culture = Players[pid]:GetCulture();
    local cost = Try(culture.GetCultureCost, culture, idx);
    local boosted = Try(culture.HasBoostBeenTriggered, culture, idx);
    local amt = g_BoostAmt[pid] and g_BoostAmt[pid]["C" .. idx];
    Emit("E", Turn(), "CIVIC", pid, Named("Civics", info.CivicType), cost, boosted, amt, canceled);
    if g_CivicProg[pid] then g_CivicProg[pid][idx] = cost; end
end

local function OnTechBoost(pid, idx)
    if not g_Ready or pid ~= Game.GetLocalPlayer() then return; end
    local info = GameInfo.Technologies[idx];
    if info == nil then return; end
    local techs = Players[pid]:GetTechs();
    local cost = Try(techs.GetResearchCost, techs, idx);
    local has  = Try(techs.HasTech, techs, idx) == true;
    local after = has and cost or Try(techs.GetResearchProgress, techs, idx);
    local before = g_TechProg[pid] and g_TechProg[pid][idx];
    local cur = (Try(techs.GetResearchingTech, techs) == idx);
    local amt = (before ~= nil and after ~= nil) and (after - before) or nil;
    g_BoostAmt[pid] = g_BoostAmt[pid] or {};
    g_BoostAmt[pid]["T" .. idx] = amt;
    if g_TechProg[pid] and after ~= nil then g_TechProg[pid][idx] = after; end
    Emit("E", Turn(), "TBOOST", pid, Named("Technologies", info.TechnologyType), cost, before, after, amt, has, cur);
end

local function OnCivicBoost(pid, idx)
    if not g_Ready or pid ~= Game.GetLocalPlayer() then return; end
    local info = GameInfo.Civics[idx];
    if info == nil then return; end
    local culture = Players[pid]:GetCulture();
    local cost = Try(culture.GetCultureCost, culture, idx);
    local has  = Try(culture.HasCivic, culture, idx) == true;
    local after = has and cost or Try(culture.GetCulturalProgress, culture, idx);
    local before = g_CivicProg[pid] and g_CivicProg[pid][idx];
    local cur = (Try(culture.GetProgressingCivic, culture) == idx);
    local amt = (before ~= nil and after ~= nil) and (after - before) or nil;
    g_BoostAmt[pid] = g_BoostAmt[pid] or {};
    g_BoostAmt[pid]["C" .. idx] = amt;
    if g_CivicProg[pid] and after ~= nil then g_CivicProg[pid][idx] = after; end
    Emit("E", Turn(), "CBOOST", pid, Named("Civics", info.CivicType), cost, before, after, amt, has, cur);
end

local g_WonderSeen = {};
local function OnWonderCompleted(x, y, buildingIndex, pid, cityId, pct, pillaged)
    if not g_Ready then return; end
    local info = GameInfo.Buildings[buildingIndex];
    if info == nil then return; end
    local key = tostring(pid) .. "_" .. tostring(buildingIndex);
    if g_WonderSeen[key] then return; end
    g_WonderSeen[key] = true;
    Emit("E", Turn(), "WONDER", pid, Named("Buildings", info.BuildingType), cityId);
end

local function OnGreatPersonCreated(pid, unitId, classId, individualId)
    if not g_Ready or pid ~= Game.GetLocalPlayer() then return; end
    local cls = GameInfo.GreatPersonClasses[classId];
    local ind = GameInfo.GreatPersonIndividuals[individualId];
    Emit("E", Turn(), "GP", pid, cls and Named("GreatPersonClasses", cls.GreatPersonClassType) or classId,
         ind and Named("GreatPersonIndividuals", ind.GreatPersonIndividualType) or individualId);
end

local function OnCityInitialized(pid, cityId)
    if not g_Ready or pid ~= Game.GetLocalPlayer() then return; end
    local city = CityManager.GetCity(pid, cityId);
    local n = Try(function() return Players[pid]:GetCities():GetCount(); end);
    Emit("E", Turn(), "CITY", pid, cityId, city and city:GetX() or "", city and city:GetY() or "", n);
end

local function OnProjectCompleted(pid, cityId, projectId)
    if not g_Ready or not IsMajor(pid) then return; end
    local info = GameInfo.Projects[projectId];
    if info == nil then return; end
    -- every project of the local player; only space race projects for the others
    if pid ~= Game.GetLocalPlayer() and not g_SpaceRace[projectId] then return; end
    Emit("E", Turn(), "PROJECT", pid, Named("Projects", info.ProjectType), cityId, g_SpaceRace[projectId] == true);
end

local function OnGovernmentChanged(pid)
    if not g_Ready or pid == nil or pid ~= Game.GetLocalPlayer() then return; end
    local gov = Try(function()
        local g = Players[pid]:GetCulture():GetCurrentGovernment();
        return (g ~= nil and g >= 0) and Named("Governments", GameInfo.Governments[g].GovernmentType) or "";
    end);
    Emit("E", Turn(), "GOV", pid, gov);
end

local function OnGameEraChanged(prevEra, newEra)
    if not g_Ready then return; end
    Emit("E", Turn(), "ERA", -1, NamedEra(newEra), NamedEra(prevEra));
end

-- ---------------------------------------------------------------------------
-- Init
-- ---------------------------------------------------------------------------
local function Initialize()
    InitStatic();
    Events.LoadScreenClose.Add(OnReady);
    Events.LocalPlayerTurnEnd.Add(OnLocalPlayerTurnEnd);
    Events.TurnEnd.Add(OnTurnEnd);
    Events.TurnBegin.Add(OnTurnBegin);
    Events.ResearchCompleted.Add(OnResearchCompleted);
    Events.CivicCompleted.Add(OnCivicCompleted);
    Events.TechBoostTriggered.Add(OnTechBoost);
    Events.CivicBoostTriggered.Add(OnCivicBoost);
    Events.WonderCompleted.Add(OnWonderCompleted);
    Events.UnitGreatPersonCreated.Add(OnGreatPersonCreated);
    Events.CityInitialized.Add(OnCityInitialized);
    Events.CityProjectCompleted.Add(OnProjectCompleted);
    Events.GovernmentChanged.Add(OnGovernmentChanged);
    if Events.GameEraChanged ~= nil then Events.GameEraChanged.Add(OnGameEraChanged); end
    Output("loaded (BLOG v" .. BLOG_VERSION .. ")");
end
Initialize();
