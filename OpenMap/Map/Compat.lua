--------------------------------------------------------------------------------
-- Other world map addons, side by side with OpenMap. On the stitched map the map art and the
-- view are OpenMap's; everything else of theirs keeps working.
--   * their map art there is hidden while the stitched map shows, and back on other maps
--     (dungeons, battlegrounds): High Fidelity World Map's minimap tiles and its blend button,
--     BetterMaps' terrain and caves (under the stitched art: drawn for nothing), HiddenMaps'
--     approach and dungeon maps (over it, catching clicks)
--   * Leatrix Maps' icons (its points of interest: dungeons, flight points, boats, portals ...) are
--     lifted above the stitched art (they're made at a fixed low frame level on the canvas, under it);
--     so are Azeroth Tripview's live ships and docks, should the art reach their levels, Books on
--     Map Forever's book icons (made under it each time it draws them), Forever City Labels' service
--     pins (fixed low levels) and RareScanner's rare icons; NeedRoll's map markers (its dungeon quest
--     givers, books and portals), the dice that picks what they show and its own pin, over OpenMap's
--     icons too, as Questie's quests are (given back NeedRoll's own levels as the stitched map goes);
--     in combat they wait (a frame level change on the map is restricted then: PR #22, Ironship's)
--     and are lifted as it ends
--   * their view changes (zoom remembered per map, keep centred, a jump into a cave) and their
--     zoom steps past OpenMap's deepest don't apply there (WorldMap.lua)
--   * the zone label, the coordinates CVars and the game's map fade are set again after theirs:
--     Leatrix Maps and OpenMap both replace the label's script at login (theirs reads the map
--     underneath, not the view), and either may turn Blizzard's coordinates or fade back on
--   * Move Any and BlizzMove: the map window is theirs to move and scale; OpenMap's title bar and
--     saved place stand down (Window.lua; for BlizzMove only while it has the map window)
--   * what still clashes, their window options, is named once at login, in their own words
--------------------------------------------------------------------------------

local _, ns = ...
local S = ns.MapStitch
local mod = ns:GetModule("worldmap")
local L = ns.L

local map
local owner = {}                -- (our event handlers' key)
local held = {}                 -- frame -> shown again when the stitched map goes
-- their art frames, by name, and whether to show them again ourselves (HiddenMaps shows its own on
-- its next refresh: shown by us, a dungeon overlay could linger on a map it's not for)
local FRAMES = {
	HFWMForeverOverlay = true, HFWMForeverToggleButton = true,                 -- High Fidelity World Map
	BetterMapsTerrain = true, BetterMapsCaves = true,                          -- BetterMaps
	HiddenMapsFullCanvasBackground = false, HiddenMapsWorldMapHost = false,    -- HiddenMaps
	HiddenMapsAdaptivePresentationHost = false, HiddenMapsMapInteractionLayer = false,
}

local function Stitched() return mod.IsStitched() and map and map:IsShown() end

local function Hold(f, reshow)
	if not f.omHeld then
		f.omHeld = true
		f:HookScript("OnShow", function(self)
			if Stitched() then held[self] = reshow self:Hide() end
		end)
	end
	if f:IsShown() then held[f] = reshow f:Hide() end
end

-- Leatrix Maps', Azeroth Tripview's and RareScanner's canvas pins/layers, lifted above the stitched
-- art in a single pass over the canvas children (#285).
local function LiftCanvasAddons(wantLeatrix, wantTripview, wantRareScanner)
	local top = S.artTop
	if not top or InCombatLockdown() then return end   -- (frame levels: restricted in combat, lifted when it ends)
	local canvas = map:GetCanvas()
	local made = wantRareScanner and (canvas:GetFrameLevel() + 10)
	for _, f in ipairs({ canvas:GetChildren() }) do
		if wantLeatrix and f.isLeaMapsPin and f:GetFrameLevel() <= top then
			f:SetFrameLevel(top + 2)
		elseif wantTripview then
			local lvl = f:GetFrameLevel()
			if (lvl == 2400 or lvl == 2500) and lvl <= top + 2 then
				local first = f:GetNumChildren() > 0 and (f:GetChildren())
				if first and first.face and (first.arrow or first.label) then f:SetFrameLevel(top + (lvl == 2500 and 3 or 2)) end
			end
		end
		if wantRareScanner and not f:GetName() and not f.isLeaMapsPin and f:GetFrameLevel() == made then
			f:SetFrameLevel(top + 3)
			for _, p in ipairs({ f:GetChildren() }) do
				if p:GetFrameLevel() <= top then p:SetFrameLevel(top + 4) end
			end
		end
	end
end

-- Books on Map Forever's book icons: buttons on the canvas (each with its .book and .loc), set to the
-- canvas's level + 2000 (under the stitched art) every time it draws them: as the map changes, opens
-- and zooms. Lifted after each of those, once its own hooks have run; the ones seen are kept, so a
-- zoom (the same icons again) needn't look through the canvas. (Its route lines are drawn on the
-- canvas itself, under the art: they don't show.) Which books it shows is its own doing: those on
-- the map underneath, or a continent's (docs/api.md)
local books = setmetatable({}, { __mode = "k" })
local booksLoaded               -- (SetupCompat)
local function LiftBooks(scan)
	local top = S.artTop
	if not top or not Stitched() or InCombatLockdown() then return end
	if scan then
		for _, f in ipairs({ map:GetCanvas():GetChildren() }) do
			if f.book and f.loc then books[f] = true end
		end
	end
	for f in pairs(books) do
		if f:GetFrameLevel() <= top then f:SetFrameLevel(top + 2) end
	end
end
local booksQueued               -- nil, "lift" or "scan": one pass on the next frame, however many asked
local function RunBooks()
	local scan = booksQueued == "scan"
	booksQueued = nil
	LiftBooks(scan)
end
local function QueueBooks(scan)
	if not booksQueued then C_Timer.After(0, RunBooks) end
	if scan or not booksQueued then booksQueued = scan and "scan" or "lift" end
end

-- Forever City Labels' service pins: plain frames on the canvas at PIN_FRAME_LEVEL_AREA_POI (fixed,
-- under the stitched art), each with its .location, .Marker and .Label: lifted above it as Books' are,
-- found as the map changes or opens, and waited out in combat (PR #22)
local fclPins = setmetatable({}, { __mode = "k" })
local fclLoaded               -- (SetupCompat)
local function LiftFCL()
	local top = S.artTop
	if not top or not Stitched() or InCombatLockdown() then return end
	for _, f in ipairs({ map:GetCanvas():GetChildren() }) do
		if f.location and f.Marker and f.Label then fclPins[f] = true end
	end
	for f in pairs(fclPins) do
		if f.SetFixedFrameLevel and f:GetFrameLevel() <= top then
			f:SetFixedFrameLevel(false)
			f:SetFrameLevel(top + 2)
			f:SetFixedFrameLevel(true)
		end
	end
end
local fclQueued
local function RunFCL()
	fclQueued = nil
	LiftFCL()
end
local function QueueFCL()
	if not fclQueued then
		fclQueued = true
		C_Timer.After(0, RunFCL)
	end
end

-- NeedRoll's layers on the map's scroll frame (UI/WorldMapMarkers.lua and WorldMapOverlay.lua's pin: no
-- names, found by their fields), 30 and 50 levels over Blizzard's canvas: under the stitched art, which
-- hid its quest givers (their click opens the quest in NeedRoll) and the dice. Lifted over the art and over
-- OpenMap's icons, as Questie's quests are (a "!" under a flight master: #92), each kept in NeedRoll's own
-- order (the layer, its clip, its canvas, what's on that, the dice over it); the pin over the markers, as
-- NeedRoll has it. NeedRoll makes a marker at its canvas's level + 1, so the ones it makes later follow.
-- Its dungeon map over the game's (a layer with a .pane) is left alone: OpenMap steps aside for that
local ICONS_ABOVE = 5           -- OpenMap's icon sets' levels over S.iconLevel, at the most (S.PinSet, as Extras.lua's)
local NEEDROLL_UP = { markers = 1, pin = 6 }   -- each layer's level over the top of OpenMap's (the dice: + 4 more)
local needRoll = setmetatable({}, { __mode = "k" })   -- NeedRoll's layer -> { level = its own, up = NEEDROLL_UP's }
local needRollLoaded            -- (SetupCompat)
local needRollLifted = false    -- (lifted since the stitched map last went: given back then)

local function NeedRollKind(f)
	if not (f.clip and f.canvas) or f.pane then return nil end
	if f.markerPool and f.modeButton and f.anchors then return "markers" end
	if f.pin then return "pin" end
end

local function StackNeedRoll(f, level)
	f:SetFrameLevel(level)
	f.clip:SetFrameLevel(level + 1)
	f.canvas:SetFrameLevel(level + 2)
	for _, child in ipairs({ f.canvas:GetChildren() }) do child:SetFrameLevel(level + 3) end
	if f.modeButton then f.modeButton:SetFrameLevel(level + 4) end
end

local function LiftNeedRoll()
	local top = S.artTop
	if not top or not Stitched() or InCombatLockdown() then return end
	if S.iconLevel then top = math.max(top, S.iconLevel + ICONS_ABOVE) end
	local sc = map.ScrollContainer
	if not sc then return end
	local found = false
	for _, f in ipairs({ sc:GetChildren() }) do
		local kind = not needRoll[f] and NeedRollKind(f)
		if kind then
			needRoll[f] = { level = f:GetFrameLevel(), up = NEEDROLL_UP[kind] }
			found = true
		end
	end
	for f, was in pairs(needRoll) do
		if f:GetFrameLevel() ~= top + was.up then StackNeedRoll(f, top + was.up) end
	end
	needRollLifted = next(needRoll) ~= nil
	-- (the dice in the bottom-left corner: the OpenMap button's row there goes past it, Panel.lua)
	if found and mod.PlaceMapButton then mod.PlaceMapButton() end
end

local function LowerNeedRoll()
	if not needRollLifted or InCombatLockdown() then return end   -- (in a fight: as it ends)
	needRollLifted = false
	for f, was in pairs(needRoll) do StackNeedRoll(f, was.level) end
end

local needRollQueued
local function RunNeedRoll()
	needRollQueued = nil
	LiftNeedRoll()
end
-- (NeedRoll makes its markers' layer as the map first opens, from its own OnShow hook, and its pin when one
-- is first wanted: looked for on the next frame, once its hooks have run)
local function QueueNeedRoll()
	if not needRollQueued then
		needRollQueued = true
		C_Timer.After(0, RunNeedRoll)
	end
end

-- for Panel.lua: NeedRoll's dice, where it shows (in the map's bottom-left corner)
function mod.CornerFrames()
	local out = {}
	for f in pairs(needRoll) do
		if f.modeButton and f:IsShown() then out[#out + 1] = f.modeButton end
	end
	return out
end

local function HoldAll()
	if not Stitched() then return end
	for name, reshow in pairs(FRAMES) do
		local f = _G[name]
		if type(f) == "table" and f.HookScript then Hold(f, reshow) end
	end
	if fclLoaded then LiftFCL() end
	if needRollLoaded then LiftNeedRoll() end
	local loaded = C_AddOns and C_AddOns.IsAddOnLoaded or IsAddOnLoaded
	local wantLeatrix = _G.LeaMapsDB ~= nil
	local wantTripview = _G.AzerothTripview ~= nil
	local wantRareScanner = loaded and loaded("RareScanner") and true or false
	if wantLeatrix or wantTripview or wantRareScanner then
		LiftCanvasAddons(wantLeatrix, wantTripview, wantRareScanner)
	end
end

local function Release()
	for f, reshow in pairs(held) do
		held[f] = nil
		if reshow then f:Show() end
	end
	LowerNeedRoll()
end

function mod.OnStitchedChanged(on)
	if not map then return end
	if on then HoldAll() else Release() end
	if on and booksLoaded then QueueBooks(true) end   -- (stitched with the window open: no map change of its own)
	if on and fclLoaded then QueueFCL() end
	if on and needRollLoaded then QueueNeedRoll() end
	if mod.DrawQuestiePaths then mod.DrawQuestiePaths() end   -- (Questie's mob paths: ours while stitched, Extras.lua)
end

-- (their art comes back as the map changes underneath, from their own map-change hooks: once
-- theirs have run)
function mod.OnHostMapChanged()
	if map and mod.IsStitched() then C_Timer.After(0, HoldAll) end
end

-- the label script, the coordinates and the fade again, after theirs
local function Reassert()
	if mod.RefreshExtras then mod.RefreshExtras() end
end

local function OnCVar(_, _, name, value)
	if type(name) ~= "string" then return end
	name = name:lower()
	if name == "mapfade" and value ~= "0" then Reassert()
	elseif (name == "worldmapshowplayercoords" or name == "worldmapshowcursorcoords") and value ~= "0" and mod.db.coords then Reassert() end
end

-- once, at login: the options of theirs that still fight OpenMap's window or coordinates
local function Warn()
	local loaded = C_AddOns and C_AddOns.IsAddOnLoaded or IsAddOnLoaded
	if not loaded then return end
	local lea = loaded("Leatrix_Maps") and _G.LeaMapsDB
	if type(lea) == "table" then
		local names = {}
		for _, o in ipairs({ { "UnlockMap", "Unlock map frame" }, { "ScaleWorldMap", "Scale the map" }, { "SimpleMapFrame", "Use simple map frame" } }) do
			if lea[o[1]] == "On" then names[#names + 1] = o[2] end
		end
		if lea.ShowCoords == "On" and mod.db.coords then names[#names + 1] = "Show coordinates" end
		if #names > 0 then
			ns:Print(L["Leatrix Maps: turn off %s there; OpenMap does the same for its map."]:format(table.concat(names, ", ")))
		end
	end
	-- (not checked against OpenMap yet: both change the map's zoom)
	for addon, title in pairs({ Mapster = "Mapster", Magnify = "Magnify" }) do
		if loaded(addon) then
			ns:Print(L["%s is also changing the world map. Turn off its world map options (or the addon) so the two don't fight."]:format(title))
		end
	end
end

function mod:SetupCompat(worldMap)
	map = worldMap
	map:HookScript("OnShow", function() HoldAll() end)
	-- (after every addon's own login setup: they replace the label and set the CVars then)
	local first = true
	map:HookScript("OnShow", function() if first then first = false Reassert() end end)
	C_Timer.After(1, Reassert)
	ns.RegisterEvent(owner, "CVAR_UPDATE", OnCVar)
	-- (the lifts wait out combat: done as it ends)
	ns.RegisterEvent(owner, "PLAYER_REGEN_ENABLED", function()
		if not Stitched() then
			-- (the stitched map went in the fight: NeedRoll's levels back now; only closed, they stay)
			if not mod.IsStitched() then LowerNeedRoll() end
			return
		end
		HoldAll()
		if booksLoaded then QueueBooks(true) end
	end)
	C_Timer.After(3, Warn)
	-- (Books on Map Forever redraws its icons from these: lifted once it has)
	local loaded = C_AddOns and C_AddOns.IsAddOnLoaded or IsAddOnLoaded
	if loaded and loaded("Books_on_map_Forever") then
		booksLoaded = true
		hooksecurefunc(map, "OnMapChanged", function() QueueBooks(true) end)
		map:HookScript("OnShow", function() QueueBooks(true) end)
		if map.OnCanvasScaleChanged then hooksecurefunc(map, "OnCanvasScaleChanged", function() QueueBooks(false) end) end
		QueueBooks(true)
	end
	-- (Forever City Labels makes its pins on each map refresh: lifted once it has)
	if loaded and loaded("ForeverCityLabels") then
		fclLoaded = true
		hooksecurefunc(map, "OnMapChanged", function() QueueFCL() end)
		map:HookScript("OnShow", function() QueueFCL() end)
		QueueFCL()
	end
	-- (NeedRoll's layers: lifted once its own hooks have made them)
	if loaded and loaded("NeedRoll") then
		needRollLoaded = true
		hooksecurefunc(map, "OnMapChanged", function() QueueNeedRoll() end)
		map:HookScript("OnShow", function() QueueNeedRoll() end)
		QueueNeedRoll()
	end
end
