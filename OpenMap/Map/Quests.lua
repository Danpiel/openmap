--------------------------------------------------------------------------------
-- The quests in your log on the stitched map, from every zone and at any zoom. Blizzard's map
-- shows a zone's quests only on that zone's own map (its QuestDataProvider: MapUtil.
-- ShouldMapTypeShowQuests), so zoomed out, or over the next zone, there were none until the map
-- underneath became theirs. Here every stitched map's quests (C_QuestLog.GetQuestsOnMap) are
-- OpenMap's own icons, in the look of Blizzard's (its map legend's); the map underneath keeps
-- Blizzard's own pins for its quests (and a continent its super-tracked quest's).
--
-- In the controller view (PadView.lua) Blizzard's map is under the view, unseen, and so are its pins:
-- every quest is OpenMap's icon there, the zone Blizzard's map is on too (with "all quests" off, only
-- that zone's). A click on an icon, in either view, zooms to the quest and makes it the focused one if
-- it's tracked: Blizzard's quest log and its list of tracked quests aren't changed from OpenMap's code (Click).
-- The "!" of the quests you can start (C_QuestLine.GetAvailableQuestLines, as Blizzard's own pins for them
-- show) are OpenMap's icons too, from every zone as the quests are: Blizzard shows them only on a zone's own
-- map, so zoomed out to a continent there were none (#523). The zone Blizzard's map is on keeps its own.
--------------------------------------------------------------------------------

local _, ns = ...
local function Gold(line) return ns.GoldKeys and ns.GoldKeys(line) or line end   -- (a tooltip's keys in gold: Panel.lua)
local S = ns.MapStitch
local mod = ns:GetModule("worldmap")
local L = ns.L
-- (the quest log's functions: the game's, looked up as they're used)
local function G(name) return _G[name] end

mod.defaults.allQuests = true   -- the quests in your log from every zone (off: Blizzard's, the zone's own map only)

local BADGE = { atlas = "UI-QuestPoi-QuestNumber", texture = "Interface\\GossipFrame\\ActiveQuestIcon", size = 22 }
local IN_PROGRESS = { atlas = "Quest-In-Progress-Icon-yellow", texture = "Interface\\GossipFrame\\IncompleteQuestIcon", size = 16 }
local TURN_IN = { atlas = "UI-QuestIcon-TurnIn-Normal", texture = "Interface\\GossipFrame\\ActiveQuestIcon", size = 16 }
local FOCUSED = { atlas = "UI-QuestPoi-QuestNumber-SuperTracked", texture = "Interface\\GossipFrame\\ActiveQuestIcon", size = 22 }
local OFFER = { atlas = "QuestNormal", texture = "Interface\\GossipFrame\\AvailableQuestIcon", size = 22 }
local SAME = 0.002              -- world (normalized): one quest's icons this close are one
local EVERY = 0.5               -- seconds: the quest log changes in bursts
local READ_MS = 3               -- ms a frame spent reading the zones' quests (READ_MAPS: zones a frame, with no clock)
local READ_MAPS = 3
local NONE = {}
local set, offerSet, map, maps, events
local dirty = false             -- a refresh is wanted (Soon)
local waiting = false           -- ... and on its timer
local reading                   -- the zones being read: { list, at, found, seen, ids, ... } (RefreshQuests)
local lastRead                  -- the last reading, for /openmap status: { zones, ms, frames, worst }

-- Match the dimensions Blizzard uses for each layer of its quest pins. Dots and
-- turn-in marks have different proportions, even when they share the same badge.
local function SizeFromAtlas(region, look)
	local info = C_Texture and C_Texture.GetAtlasInfo and C_Texture.GetAtlasInfo(look.atlas)
	region:SetSize(info and info.width or look.size, info and info.height or look.size)
end

-- the controller view is the map now (Blizzard's under it, unseen)
-- (and the own view in a fight, OwnView.lua: Blizzard's quest pins under it, unseen)
local function PadView() return (mod.PadViewOn and mod.PadViewOn()) or (mod.OwnViewOn and mod.OwnViewOn()) end

-- the maps the quests are read from: the stitched zones and cities (a city's quests are its zone's
-- too, at the same place: one icon, SAME)
local function Maps()
	if maps then return maps end
	maps = {}
	for _, info in ipairs(C_Map.GetMapChildrenInfo(S.WORLD, Enum.UIMapType.Zone, true) or NONE) do
		if S.Rect(info.mapID) then maps[#maps + 1] = info.mapID end
	end
	return maps
end

local function Enter(pin)
	local q = pin.data
	if not q then return end
	GameTooltip:SetOwner(pin, "ANCHOR_RIGHT")
	local title = C_QuestLog.GetTitleForQuestID and C_QuestLog.GetTitleForQuestID(q.id)
	-- (its level and difficulty colour, "[39+] ", as Blizzard's own quest pins show it: their
	-- QuestPinMixin:OnMouseEnter, WoW Forever's DifficultyUtil)
	local decorate = G("SetQuestTitleLevelAndDifficultyColor")
	if title and decorate then title = decorate(q.id, title) end
	GameTooltip:SetText(title or "?", 1, 0.82, 0)
	local index = C_QuestLog.GetLogIndexForQuestID and C_QuestLog.GetLogIndexForQuestID(q.id)
	if q.complete then
		GameTooltip:AddLine(_G.QUEST_WATCH_QUEST_READY or L["Completed"], 0.5, 0.95, 0.4)
	elseif index and G("GetNumQuestLeaderBoards") and G("GetQuestLogLeaderBoard") then
		for i = 1, G("GetNumQuestLeaderBoards")(index) or 0 do
			local text, _, finished = G("GetQuestLogLeaderBoard")(i, index)
			if text and not finished then GameTooltip:AddLine((_G.QUEST_DASH or "- ") .. text, 1, 1, 1, true) end
		end
	end
	GameTooltip:AddLine(Gold(L["Click: zoom to this quest"]), 0.6, 0.6, 0.6)
	GameTooltip:Show()
	-- (the quest's area, as Blizzard's map shows it for its own icons: PadView.lua)
	if mod.PadQuestArea then mod.PadQuestArea(q.id, q.map) end
end

local function Leave()
	GameTooltip_Hide()
	if mod.PadQuestArea then mod.PadQuestArea(nil) end
end

-- The focused (super-tracked) quest's icon in Blizzard's look for it (gold), and its area shown while
-- no other quest is hovered (PadView.lua), as Blizzard's map shows its own
local focusTint                 -- (a client without the gold atlas: the badge tinted gold instead)
local drawn = {}                -- the quests' icons up now (Draw)
local offered = {}              -- the "!" up now (Draw)
local focusedPin                -- the one of them in the focused look (Focus)

-- Keep the stitched pins ready. Blizzard changes its pins as the host changes, while the
-- quest scan finishes later. Leave the host's pins to Blizzard in the same frame.
-- (Blizzard's "!" pins: QuestOfferPinTemplate; StorylineQuestPinTemplate on a client with the older provider)
local OFFER_TEMPLATES = { "QuestOfferPinTemplate", "StorylineQuestPinTemplate" }
local Focus                     -- (below: UpdateOwnership has the focused area follow its icons)
local function UpdateOwnership()
	if not (drawn[1] or offered[1]) or not map:IsShown() then return end
	local pad = PadView()
	local zoneOnly = pad and mod.db.allQuests == false and map:GetMapID()
	local host = not pad and mod.HostMap() or nil
	local native, nativeOffers, continent, l, r, t, b
	if host then
		local info = C_Map.GetMapInfo(host)
		continent = info and info.mapType == Enum.UIMapType.Continent
		l, r, t, b = S.Rect(host)
		native, nativeOffers = {}, {}
		for pin in map:EnumeratePinsByTemplate("QuestPinTemplate") do
			local id = pin.GetQuestID and pin:GetQuestID() or pin.questID   -- (a client whose pins lack the getter)
			if id then native[id] = true end
		end
		if offered[1] then
			for _, template in ipairs(OFFER_TEMPLATES) do
				for pin in map:EnumeratePinsByTemplate(template) do
					local id = pin.questID
					if id then nativeOffers[id] = true end
				end
			end
		end
	end
	for _, pin in ipairs(drawn) do
		local q = pin.data
		local inHost = l and pin.u >= l and pin.u <= r and pin.v >= t and pin.v <= b
		local owned = host and (q.map == host or native[q.id] and (continent or inHost))
		pin:SetShown(not owned and (not zoneOnly or q.map == zoneOnly))
	end
	-- the "!" likewise: the zone underneath's are Blizzard's, and one of its pins shows (a city's in it, say)
	for _, pin in ipairs(offered) do
		local q = pin.data
		local inHost = l and pin.u >= l and pin.u <= r and pin.v >= t and pin.v <= b
		local owned = host and (q.map == host or nativeOffers[q.id] and inHost)
		pin:SetShown(not owned and (not zoneOnly or q.map == zoneOnly))
	end
	Focus()
end

-- one icon in a look: the badge, or the focused quest's gold one
local function Style(pin, on)
	local look = on and FOCUSED or BADGE
	pin.look = look
	SizeFromAtlas(pin, look)
	S.Look(pin.Icon, look)
	S.Look(pin.Highlight, look)
	if on and focusTint then pin.Icon:SetVertexColor(1, 0.82, 0) else pin.Icon:SetVertexColor(1, 1, 1) end
end

local function HostIsContinent()
	local host = mod.HostMap and mod.HostMap()
	local info = host and C_Map.GetMapInfo(host)
	return info and info.mapType == Enum.UIMapType.Continent or false
end

function Focus()
	if not set then return end
	if focusTint == nil then
		focusTint = not (C_Texture and C_Texture.GetAtlasInfo and C_Texture.GetAtlasInfo(FOCUSED.atlas))
	end
	local tracked = C_SuperTrack and C_SuperTrack.GetSuperTrackedQuestID and C_SuperTrack.GetSuperTrackedQuestID()
	local found
	if tracked then
		for _, pin in ipairs(drawn) do
			if pin.data and pin.data.id == tracked then found = pin break end
		end
	end
	if found ~= focusedPin then
		if focusedPin then Style(focusedPin, false) end
		if found then Style(found, true) end
		focusedPin = found
	end
	-- (its area: in the controller view always; on the usual map only where Blizzard's map draws none for it,
	-- that is where OpenMap's icon is the one up (UpdateOwnership), or on a continent, where Blizzard's has no area)
	local area = found and (PadView() or found:IsShown() or HostIsContinent())
	if mod.PadQuestFocus then mod.PadQuestFocus(area and tracked or nil, area and found.data.map or nil) end
end

-- for PadView.lua: where a quest's icon is (world, normalized) and the map it's from. Its icon up now (the
-- one on `mapID`, the quest log's map for it, if it has one there), else read from that map, as the icons
-- are; nil: no icon (as Blizzard's map shows none)
function mod.QuestWorld(questID, mapID)
	local other
	for _, pin in ipairs(drawn) do
		local q = pin.data
		if q and q.id == questID then
			if q.map == mapID then return pin.u, pin.v, q.map end
			other = other or pin
		end
	end
	if other then return other.u, other.v, other.data.map end
	if not (mapID and S.Rect(mapID) and C_QuestLog.GetQuestsOnMap) then return end
	for _, q in ipairs(C_QuestLog.GetQuestsOnMap(mapID) or NONE) do
		if q.questID == questID and q.x and q.y then
			local u, v = mod.ToWorld(mapID, q.x, q.y)
			return u, v, mapID
		end
	end
end

-- a quest you can start: its name, and the quest line it begins (the game's own words)
local function EnterOffer(pin)
	local q = pin.data
	if not q then return end
	GameTooltip:SetOwner(pin, "ANCHOR_RIGHT")
	GameTooltip:SetText(q.name or "?", 1, 0.82, 0)
	if q.line and q.line ~= "" and q.line ~= q.name then GameTooltip:AddLine(q.line, 0.6, 0.6, 0.6) end
	GameTooltip:Show()
end

-- a click: the view in on the quest, and the quest the focused (super-tracked) one if it's tracked. It used
-- to track the quest and open the quest log too (0.8.13, and deferred out of fights in this version's tests).
-- Both ran Blizzard's code as OpenMap's, and what that code writes stays OpenMap's (#295, #426, #446; sato942's
-- reading of Blizzard's Lua, PR #504):
-- - C_QuestLog.AddQuestWatch sends QUEST_WATCH_LIST_CHANGED inside the call (a synchronous event): the
--   objective tracker marks itself dirty from OpenMap's code, and its next updates are OpenMap's, in a fight
--   or not (the "auras ... secret while tainted by OpenMap" errors, and a tracker that stops updating).
-- - Opening the quest log (HandleUserActionOpenSidePanel) lays Blizzard's map window out from OpenMap's code:
--   the kind of change that blocked Report AFK on the battleground map (#472); and the details it showed held
--   a quest ID OpenMap's code set, which Share passed to a protected call (#426).
-- SUPER_TRACKING_CHANGED isn't synchronous: Blizzard's code answers it as its own. A quest that isn't tracked
-- is left so (Blizzard's own icons track before they super-track): it's tracked from the quest log.
local ZOOM_TO = 6
local function Click(pin)
	local q = pin.data
	if not q then return end
	if C_SuperTrack and C_SuperTrack.SetSuperTrackedQuestID
		and C_QuestLog.GetQuestWatchType and C_QuestLog.GetQuestWatchType(q.id) then
		ns.OutOfCombat("quest", function() pcall(C_SuperTrack.SetSuperTrackedQuestID, q.id) end)
	end
	Focus()                                         -- (at once: the redraw the event asks for comes later)
	if S.GlideToWorld then S.GlideToWorld(pin.u, pin.v, ZOOM_TO) end
end

-- the state mark over a pin's badge (made once: pins are pooled, and this set's are only ever quests)
local function Mark(pin, complete)
	if not pin.questMark then
		pin.questMark = pin:CreateTexture(nil, "OVERLAY")
		pin.questMark:SetPoint("CENTER")
	end
	local m, look = pin.questMark, complete and TURN_IN or IN_PROGRESS
	SizeFromAtlas(m, look)
	S.Look(m, look)
	m:Show()
end

-- one zone's "!" into the reading `r`: the quests you can start there (its quest lines' starts, as
-- Blizzard's pins for them show on its own map); not another floor's, nor a hidden one. Only read, never
-- asked for (C_QuestLine.RequestQuestLinesForMap is Blizzard's map's, for the zone it's on): a zone the
-- game has none for has none here either. The zone underneath's are left to Blizzard (UpdateOwnership)
local function ReadOffers(r, mapID)
	local same = Enum.QuestLineFloorLocation and Enum.QuestLineFloorLocation.Same or 2
	for _, q in ipairs(C_QuestLine.GetAvailableQuestLines(mapID) or NONE) do
		local id = q.questID
		if id and q.x and q.y and not q.isHidden and not q.inProgress
			and (q.floorLocation == nil or q.floorLocation == same) then
			local u, v = mod.ToWorld(mapID, q.x, q.y)
			local key = u and (id .. ":" .. math.floor(u / SAME) .. ":" .. math.floor(v / SAME))
			if key and not r.offerSeen[key] then
				r.offerSeen[key] = true
				r.offers[#r.offers + 1] = { u, v, id, q.questName, q.questLineName, mapID }
			end
		end
	end
end

-- the "!" read: not those in your log (their icons are drawn), nor one done since the game last said
local function DrawOffers(r)
	local done = C_QuestLog.IsQuestFlaggedCompleted
	for _, o in ipairs(r.offers) do
		local id = o[3]
		if not r.ids[id] and not (done and done(id)) then
			local pin = S.AddPin(offerSet, o[1], o[2], OFFER, { id = id, name = o[4], line = o[5], map = o[6] })
			pin:SetScript("OnEnter", EnterOffer)
			pin:SetScript("OnLeave", GameTooltip_Hide)
			offered[#offered + 1] = pin
		end
	end
end

-- Reading the zones' quests is a call into the game for every stitched zone and city (C_QuestLog.
-- GetQuestsOnMap: dozens of them), and it all landed in one frame half a second after every opening of
-- the map, again after each burst of quest log updates while it was open (and once more after it
-- closed, if one was still waiting). So: the zones are read a few a frame (READ_MS), and the icons are
-- put up together once every zone is in, those on the map staying until then; and nothing is read
-- while the map is closed (it's read as it next opens). /openmap status says what the last reading cost.

-- one zone's quests into the reading `r`
local function ReadMap(r, mapID)
	local have = G("HaveQuestData")
	for _, q in ipairs(C_QuestLog.GetQuestsOnMap(mapID) or NONE) do
		local id = q.questID
		if id and q.x and q.y and not q.isMapIndicatorQuest and (not have or have(id)) then
			local u, v = mod.ToWorld(mapID, q.x, q.y)
			local key = u and (id .. ":" .. math.floor(u / SAME) .. ":" .. math.floor(v / SAME))
			if key and not r.seen[key] then
				r.seen[key] = true
				r.ids[id] = true
				r.found[#r.found + 1] = { u, v, id, C_QuestLog.IsComplete and C_QuestLog.IsComplete(id) or false, mapID }
			end
		end
	end
	if r.offers then ReadOffers(r, mapID) end
end

-- every zone read: the icons, all at once
local function Draw(r)
	if offerSet then
		S.ClearPinSet(offerSet)
		S.SetPinSetOn(offerSet, r.offers ~= nil)
	end
	wipe(offered)
	if focusedPin then Style(focusedPin, false) focusedPin = nil end   -- (its tint: AddPin keeps it)
	S.ClearPinSet(set)
	wipe(drawn)
	for _, f in ipairs(r.found) do
		local pin = S.AddPin(set, f[1], f[2], BADGE, { id = f[3], complete = f[4], map = f[5] })
		SizeFromAtlas(pin, BADGE)
		Mark(pin, f[4])
		pin:SetScript("OnEnter", Enter)
		pin:SetScript("OnLeave", Leave)
		pin.OnClick = Click
		drawn[#drawn + 1] = pin
	end
	if r.offers and offerSet then DrawOffers(r) end
	UpdateOwnership()
	Focus()
end

local Soon
local reader = CreateFrame("Frame")
reader:Hide()
reader:SetScript("OnUpdate", function(self)
	local r = reading
	if not r then self:Hide() return end
	local list, n = r.list, 0
	local t0 = debugprofilestop and debugprofilestop()
	while r.at <= #list do
		local mapID = list[r.at]
		r.at, n = r.at + 1, n + 1
		local ok, err = pcall(ReadMap, r, mapID)
		if not ok then                               -- (a client difference: said once, the icons left as they are)
			reading = nil
			self:Hide()
			geterrorhandler()(err)
			return
		end
		if t0 and debugprofilestop() - t0 >= READ_MS or not t0 and n >= READ_MAPS then break end
	end
	r.frames = r.frames + 1
	if t0 then
		local ms = debugprofilestop() - t0
		r.ms, r.worst = r.ms + ms, math.max(r.worst, ms)
	end
	if r.at <= #list then return end
	reading = nil
	self:Hide()
	lastRead = { zones = #list, ms = r.ms, frames = r.frames, worst = r.worst }
	Draw(r)
	if dirty then Soon() end                        -- (the quest log changed while it was read: once more)
end)

-- for /openmap status: what the last reading of the zones' quests cost
function mod.QuestsStatus()
	if not lastRead then return "Quests from every zone: not read yet." end
	return ("Quests from every zone: %d zones read in %.0f ms over %d frames (the longest %.1f ms)%s."):format(
		lastRead.zones, lastRead.ms, lastRead.frames, lastRead.worst, reading and "; reading again now" or "")
end

-- for /openmap padview: where the controller view's quest icons stand (none up: which step stopped them)
function mod.QuestsPadDiag()
	local first = drawn[1]
	local cell = first and first:GetParent()
	return ("Quest icons: set %s, on %s, shown %s, visible %s; %d up%s; read %s%s; all quests %s, Quest Objectives %s, view %s."):format(
		set and "made" or "not made", tostring(set and set.on), tostring(set and set.shownNow),
		tostring(set and set.frame:IsVisible() or false), #drawn,
		first and (" (the first: shown %s, visible %s, its cell %s, at %.3f, %.3f)"):format(tostring(first:IsShown()),
			tostring(first:IsVisible()), tostring(cell and cell:IsShown()), first.u or -1, first.v or -1) or "",
		lastRead and (lastRead.zones .. " zones") or "not yet", reading and ", reading now" or "",
		tostring(mod.db.allQuests ~= false), tostring(not (GetCVarBool and not GetCVarBool("questPOI"))),
		tostring(PadView() and true or false))
end

function mod:RefreshQuests()
	dirty = false
	reading = nil                                   -- (one under way was for how things were)
	reader:Hide()
	if not set and S.IsBuilt() then
		set = S.PinSet("quests", 1, 5)
		set.iconScale = 1                       -- (match Blizzard's badges when the host changes)
	end
	if not set then return end
	if not offerSet and S.IsBuilt() then offerSet = S.PinSet("questoffers", 1, 4) end   -- (under the quests' icons)
	-- (and as Blizzard's own quests: not with the map's Quest Objectives off, its questPOI)
	local pad = PadView()
	local all = mod.db.allQuests ~= false
	local on = (all or pad) and (mod.IsStitched() or pad) and C_QuestLog.GetQuestsOnMap ~= nil
		and not (GetCVarBool and not GetCVarBool("questPOI"))
	S.SetPinSetOn(set, on)
	if not on then                                  -- (off: gone at once)
		if offerSet then
			S.ClearPinSet(offerSet)
			S.SetPinSetOn(offerSet, false)
		end
		wipe(offered)
		if focusedPin then Style(focusedPin, false) focusedPin = nil end
		S.ClearPinSet(set)
		wipe(drawn)
		if mod.PadQuestFocus then mod.PadQuestFocus(nil) end   -- (no icons: no focused quest's area either)
		return
	end
	-- the controller view with "all quests" off: the zone (or city) Blizzard's map is on, whose quests
	-- no pin of Blizzard's shows there
	local list = Maps()
	if pad and not all then
		local zone = map and map.GetMapID and map:GetMapID()
		list = zone and S.Rect(zone) and { zone } or NONE
	end
	UpdateOwnership()
	-- (the zones read over the next frames, the icons put up once all are in: the reader, above)
	-- (the "!" with them, where the game has the quest line API)
	local offers = offerSet and C_QuestLine and C_QuestLine.GetAvailableQuestLines and {} or nil
	reading = { list = list, at = 1, found = {}, seen = {}, ids = {}, ms = 0, frames = 0, worst = 0,
		offers = offers, offerSeen = {} }
	reader:Show()
end

-- (a burst of quest log updates: one refresh)
Soon = function()
	dirty = true
	if waiting then return end
	waiting = true
	C_Timer.After(EVERY, function()
		waiting = false
		-- (the map closed meanwhile: it's read as it next opens; a reading under way: again once it's done)
		if dirty and not reading and map and map:IsShown() then mod:RefreshQuests() end
	end)
end

function mod:SetupQuests(worldMap)
	map = worldMap
	if events then return end                   -- (once: its events and hooks)
	events = CreateFrame("Frame")
	for _, e in ipairs({ "QUEST_LOG_UPDATE", "QUEST_POI_UPDATE", "QUEST_WATCH_LIST_CHANGED", "SUPER_TRACKING_CHANGED", "CVAR_UPDATE", "QUESTLINE_UPDATE" }) do
		pcall(events.RegisterEvent, events, e)
	end
	events:SetScript("OnEvent", function(_, event, cvar)
		if event == "CVAR_UPDATE" and cvar ~= "questPOI" then return end
		if map:IsShown() then Soon() end
	end)
	local function MapChanged()
		UpdateOwnership()
		Soon()
	end
	hooksecurefunc(map, "OnMapChanged", MapChanged)
	map:HookScript("OnShow", MapChanged)
	-- (closed while its zones were being read: left there, and read as the map next opens)
	map:HookScript("OnHide", function()
		if reading then
			reading = nil
			reader:Hide()
			dirty = true
		end
	end)
end
