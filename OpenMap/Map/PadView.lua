--------------------------------------------------------------------------------
-- The controller view (Options' padView, on by default): with the game's Gamepad UI on, OpenMap's
-- stitched map drawn over Blizzard's world map on a frame of its own, Blizzard's map left as it is.
--
-- Why a frame of its own: on OpenMap's usual map (WorldMap.lua) the view is Blizzard's scroll
-- container, driven by OpenMap: its zoom and scroll written by OpenMap's code, its ResetZoom and
-- scroll extents OpenMap's. The Gamepad UI reads that same state each time the map changes, and the
-- controller's bindings it then makes (the map footer's, the binding stack's) carry OpenMap's taint:
-- closing the map then has the game block SetPreferredGamepadInteractTarget, and the taint stays in
-- the binding stack until a reload. Here nothing of Blizzard's map is written or replaced: its canvas
-- is only made see-through while this view covers it, and its gamepad functions only hooked
-- (hooksecurefunc), so the Gamepad UI's own code (the cursor, B, the D-pad, the focus) stays secure.
-- What would change Blizzard's map or its quest log from OpenMap's code isn't done while the view is
-- on (mod.PadViewOn: Dungeons.lua, Panel.lua, Report.lua ...), nor anything put on Escape's list
-- (UISpecialFrames, which the Gamepad UI's own closing of windows reads).
--
-- The controller, read rather than bound: the cursor is Blizzard's (SoftCursor, its left stick; drawn
-- again over the art), the right stick is read from the controller (mod.PadStickTilt) and zooms about
-- the cursor, or is the mouse wheel of the OpenMap window under it; the cursor at the view's edge pans
-- as Blizzard's map does (its gamepadScrollSpeed, read). A presses OpenMap's control or icon under the
-- cursor, else zooms into the zone there; X closes OpenMap's window that's up (a dungeon's map, the
-- menu, the quill), else zooms out a level (both after Blizzard's own, on its map underneath, unseen);
-- the left stick pressed puts the waypoint where the cursor is. The quill: A puts the pen down, A lifts it.
--
-- On it: the art and names, your arrow, your party, dungeons, boats, flight masters and routes, your
-- map pins and the waypoint, Questie's townsfolk, every addon's HereBeDragons icons (Questie's with its
-- own tooltips) and Questie's mob paths, a dungeon's map in OpenMap's own view of it (floors and side
-- panel), OpenMap's menu, the pins' list and cards, the quill, and Report a problem (without its note
-- step: the game's popups run the Gamepad UI's own code), and the quests in your log (Quests.lua: every
-- one is OpenMap's icon here, Blizzard's pins being on its map under this view, unseen), with the
-- "!" of the ones to start in the zone Blizzard's map is on, and your corpse. A quest picked in the quest
-- log beside the map has the view go to its icon. Not yet: the quest log's quest areas.
--------------------------------------------------------------------------------

local _, ns = ...
local S = ns.MapStitch
local mod = ns:GetModule("worldmap")
local WORLD = S.WORLD

local ART_RANGE = 80            -- frame levels the stitched art takes (as WorldMap.lua's)
local GLIDE_TIME = 0.4          -- A and X's zoom, as a click's on the usual map
local PAD_ZOOM_RATE = 1.8       -- the right stick at full tilt, per second in log zoom (as WorldMap.lua's)
local CITY_ZOOM = 1.5           -- deeper over a city (as WorldMap.lua's)
local PLAYER_EVERY = 0.1        -- seconds between moves of your arrow
local GROUP_EVERY = 0.5         -- ... and of your party's and raid's dots (Nav.lua's)
local REACH = 12                -- px from the cursor that an icon counts as under it (Gamepad.lua's)
local HOVER_EVERY = 0.05        -- seconds between looks at what's under the cursor
local QUESTIE_LIB = "HereBeDragonsQuestie-Pins-2.0"
local QUESTIE_FROM = 2.5        -- the zoom Questie's icons come in at (a continent's worth of quests is too many)
local QUESTIE_EVERY = 0.5       -- seconds between looks at which icons Questie has on the map
local QUESTIE_CLUSTER = 20      -- view px round a hovered Questie icon whose quests its tooltip lists too
local ARROW_ABOVE = 8500        -- your arrow: this many levels over the view, over Questie's icons (their levels are
local POINTER_LEVEL = 9990      --  fixed, from 2015: Extras.lua) ... and the pad's cursor over everything (a dungeon's
                                --  map, Dungeons.lua's, goes to 9840)

local map, sc, view, canvas
local pointer                   -- the pad's cursor, drawn again over the art (Blizzard's is under it)
local built, failed = false, false
local u, v, zoom                -- the view: world centre (normalized) and zoom (1: the whole world fits)
local glide                     -- A or X's zoom under way
local lastX, lastY              -- the pad's cursor on the last frame (screen px): Blizzard re-centres it
                                --  as A or X changes its map, before the hooks below run
local dirty, reopening = false, false
local drag                      -- the mouse's drag under way: { x, y (screen px at its start), u, v, moved }
local playerWait, hoverWait, groupWait = 0, 0, 0
local hovered                   -- the icon under the pad's cursor, entered as the mouse would
local questieLayer              -- Questie's icons, on this view
local questieAt = setmetatable({}, { __mode = "k" })   -- icon -> { u, v }: Questie's icons on the map, in world units
local questieShown = {}         -- icon -> true: placed on this view now
local questieWait = 0
local PlaceQuestie, QuestieTip -- (below: Apply calls the one, the other the other)
local overWindow, wheelFrame    -- the pad's cursor over one of OpenMap's windows (its menu ...), and what scrolls there
local wheelWait = 0
local stickZoomAt = -10         -- when the right stick last zoomed the view (GetTime)
local WHEEL_EVERY = 0.12        -- seconds between the right stick's wheel notches at full tilt
local area = {}                 -- the quest's area: { frame, quest, map (drawn), hoverQ/M, focusQ/M, failed }
local DrawArea                  -- (below: Apply redraws the area with it)
local diag = { started = 0, setup = "not yet", shows = 0, why = "not tried yet" }   -- (/openmap padview)
local RememberWaypoint          -- (below: the waypoint as last seen, for the left stick's)

local function Clamp(x, lo, hi) return math.max(lo, math.min(hi, x)) end

local function On()
	return mod.db and mod.db.padView and not mod.enabled and mod.PadUI and mod.PadUI() or false
end

--------------------------------------------------------------------------------
-- Geometry (WorldMap.lua's, on this view)
--------------------------------------------------------------------------------

local function FitPx()
	local W, H = S.Size()
	return math.min(view:GetWidth() / W, view:GetHeight() / H)
end

local function DetailK()
	local W, H = S.Size()
	local w, h = view:GetWidth(), view:GetHeight()
	local k = ns.ClientMaps and ns.ClientMaps.zoom or 1
	if not W or w <= 0 or h <= 0 then return 1 / k end
	return math.min(w / W, h / H) / math.sqrt(w * h / (W * H)) / k
end

local function Stitchable(mapID)
	if not mapID or mapID == WORLD then return mapID == WORLD end
	local info = C_Map.GetMapInfo(mapID)
	if not info or (info.mapType ~= Enum.UIMapType.Continent and info.mapType ~= Enum.UIMapType.Zone) then return false end
	return S.Rect(mapID) ~= nil and S.ArtSize(mapID) ~= nil and S.Stitched(mapID, true)
end

local function FitZoom(mapID)
	local W, H = S.Size()
	local l, r, t, b = S.Rect(mapID)
	return math.min(view:GetWidth() / ((r - l) * W), view:GetHeight() / ((b - t) * H)) / FitPx()
end

local function MostAt(cu, cv)
	return (mod.db.maxZoom or 64) * ((cu and S.InCity and S.InCity(cu, cv)) and CITY_ZOOM or 1)
end

-- a screen point (px, as GetCursorPosition) -> its offset from the view's centre (view px, y down)
local function Offset(x, y)
	local l, b, w, h = view:GetRect()
	if not l then return 0, 0 end
	local es = view:GetEffectiveScale()
	return x / es - (l + w / 2), (b + h / 2) - y / es
end

-- the world point at a view offset
local function WorldAt(sx, sy)
	local W, H = S.Size()
	local px = FitPx() * zoom
	return u + sx / (W * px), v + sy / (H * px)
end

-- the pad's cursor (screen px), while the map has the pad
local function Cursor()
	local soft = _G.SoftCursor
	if not (soft and soft:IsShown()) then return end
	if map.IsCanvasGamepadFocus and not map:IsCanvasGamepadFocus() then return end
	local l, b, w, h = soft:GetRect()
	if not l then return end
	local es = soft:GetEffectiveScale()
	return (l + w / 2) * es, (b + h / 2) * es
end

--------------------------------------------------------------------------------
-- The view
--------------------------------------------------------------------------------

local function Apply()
	dirty = false
	local W, H = S.Size()
	local px = FitPx() * zoom
	if not W or px <= 0 then return end
	zoom = Clamp(zoom, 1, math.max(1, MostAt(u, v), zoom))
	u, v = Clamp(u, 0, 1), Clamp(v, 0, 1)
	canvas:SetScale(px)
	canvas:ClearAllPoints()
	canvas:SetPoint("TOPLEFT", view, "CENTER", -u * W, v * H)     -- (offsets in the canvas's own units)
	local dk = DetailK()
	S.SetZoom(zoom * dk, px)
	local hu, hv = view:GetWidth() / 2 / (W * px), view:GetHeight() / 2 / (H * px)
	if S.SetView(u, v, hu, hv, zoom * dk, zoom / (ns.ClientMaps and ns.ClientMaps.zoom or 1), reopening) then
		reopening = false
	end
	S.PlacePlayer()
	PlaceQuestie()
	-- (the quest's area drawn again for the new scale, as Blizzard redraws its own: WorldMap.lua's SetView)
	if area.quest and area.frame then DrawArea(area.frame, area.quest) end
end

-- to zoom `to`, the world point under the view offset (sx, sy) kept there
local function ZoomAbout(sx, sy, to)
	local W, H = S.Size()
	local cu, cv = WorldAt(sx, sy)
	local most = MostAt(cu, cv)
	if to > zoom then most = math.max(most, zoom) end
	to = Clamp(to, 1, most)
	local px = FitPx() * to
	u, v, zoom = cu - sx / (W * px), cv - sy / (H * px), to
	dirty = true
end

local function GlideTo(tu, tv, tz)
	glide = { u0 = u, v0 = v, z0 = zoom, u1 = tu, v1 = tv, z1 = Clamp(tz, 1, MostAt(tu, tv)), t = 0 }
end

local function Glide(elapsed)
	local a = glide
	a.t = math.min(1, a.t + elapsed / GLIDE_TIME)
	local e = a.t * a.t * (3 - 2 * a.t)
	zoom = math.exp(math.log(a.z0) + (math.log(a.z1) - math.log(a.z0)) * e)
	-- (the centre moves with 1/zoom: one zoom about a fixed point, as WorldMap.lua's)
	local w = math.abs(a.z1 - a.z0) < 1e-6 and e or (1 / a.z0 - 1 / zoom) / (1 / a.z0 - 1 / a.z1)
	u, v = a.u0 + (a.u1 - a.u0) * w, a.v0 + (a.v1 - a.v0) * w
	if a.t >= 1 then glide = nil end
	dirty = true
end

local Press
-- A: into the zone (or continent) under the cursor, or the icon under it pressed; X: out a level (as a
-- click and right-click)
local function Step(inward)
	local dungeon = mod.DungeonViewShown and mod.DungeonViewShown()
	-- (OpenMap's windows over the map first, a dungeon's map's buttons: Gamepad.lua's presses)
	if inward and lastX and mod.PadPress and mod.PadPress(lastX, lastY, true) then return end
	if dungeon then
		if not inward and mod.CloseDungeonView then mod.CloseDungeonView() end   -- (X: out of it)
		return
	end
	-- the quill out: A puts the pen down or lifts it; X puts the quill down
	if mod.IsSketching and mod:IsSketching() then
		if inward then
			if mod.PadSketchPress then mod.PadSketchPress() end
		else
			mod:ToggleSketch(false)
		end
		return
	end
	-- Drop a pin (the menu's): A puts it where the cursor is, its note open
	if inward and mod.PinMode and mod.PinMode() and lastX and mod.DropWaypoint then
		local cu, cv = WorldAt(Offset(lastX, lastY))
		mod.SetPinMode(false)
		mod.DropWaypoint(cu, cv)
		return
	end
	-- (X with OpenMap's menu open: the menu closed, the map left as it is)
	if not inward and mod.MenuShown and mod.MenuShown() then
		mod.CloseMenu()
		return
	end
	-- (the icon under the cursor pressed. One marked as having nothing to press (openmapNoPress, and no
	-- OnClick given it) lets A through: the zone under it is zoomed into, as beside it)
	if inward and hovered and hovered:IsVisible() and not (hovered.openmapNoPress and not hovered.OnClick) then return Press(hovered) end
	local cu, cv
	if lastX then cu, cv = WorldAt(Offset(lastX, lastY)) else cu, cv = u, v end
	local chain = S.ChainAt(cu, cv)
	if inward then
		for _, id in ipairs(chain) do
			if id ~= WORLD and Stitchable(id) and FitZoom(id) > zoom * 1.05 then
				local l, r, t, b = S.Rect(id)
				GlideTo((l + r) / 2, (t + b) / 2, FitZoom(id))
				return
			end
		end
	else
		local target = WORLD
		for _, id in ipairs(chain) do
			if id ~= WORLD and Stitchable(id) and FitZoom(id) < zoom * 0.95 then target = id end
		end
		local l, r, t, b = S.Rect(target)
		GlideTo((l + r) / 2, (t + b) / 2, FitZoom(target))
	end
end

local function UpdatePlayer()
	local best, x, y = ns.Safe.PlayerPos()
	if not (best and S.Rect(best) and x and y) then S.SetPlayer(nil) return end
	local l, r, t, b = S.Rect(best)
	S.SetPlayer(l + x * (r - l), t + y * (b - t), ns.Safe.Call(GetPlayerFacing))
end

-- the pad's cursor over the art, as Blizzard draws it (its diamond, and lines out to the view's edges):
-- Blizzard's own is under this view, and it's left as it is (moving it would be OpenMap's doing)
local function Pointer(x, y)
	if not pointer then return end
	if not x then pointer:Hide() return end
	local sx, sy = Offset(x, y)
	local w, h = view:GetWidth(), view:GetHeight()
	local d, gap = pointer.diamond, 16
	d:ClearAllPoints()
	d:SetPoint("CENTER", view, "CENTER", sx, -sy)
	local L = pointer.lines
	L[1]:ClearAllPoints() L[1]:SetSize(w, 2) L[1]:SetPoint("RIGHT", view, "CENTER", sx - gap, -sy)
	L[2]:ClearAllPoints() L[2]:SetSize(w, 2) L[2]:SetPoint("LEFT", view, "CENTER", sx + gap, -sy)
	L[3]:ClearAllPoints() L[3]:SetSize(2, h) L[3]:SetPoint("BOTTOM", view, "CENTER", sx, -sy + gap)
	L[4]:ClearAllPoints() L[4]:SetSize(2, h) L[4]:SetPoint("TOP", view, "CENTER", sx, -sy - gap)
	pointer:Show()
end

local function MakePointer(level)
	-- (on Blizzard's map, not in the view: the view clips its children, so all of it, the cursor too, is
	-- drawn as one, at its own level, under a dungeon's map in Blizzard's scroll frame, which clips too)
	pointer = CreateFrame("Frame", nil, map)
	pointer:SetAllPoints(view)
	pointer:SetFrameLevel(level)
	pointer:Hide()
	local shade = pointer:CreateTexture(nil, "OVERLAY", nil, 6)
	local d = pointer:CreateTexture(nil, "OVERLAY", nil, 7)
	for i, t in ipairs({ shade, d }) do
		if not pcall(t.SetAtlas, t, "gamepad-mapquestlog-cursor-diamond-gold") then
			t:SetTexture("Interface\\Minimap\\Ping\\ping5")   -- (an atlas this client lacks)
		end
		t:SetSize(i == 1 and 38 or 35, i == 1 and 38 or 35)
	end
	shade:SetVertexColor(0, 0, 0)
	shade:SetPoint("CENTER", d, "CENTER")
	pointer.diamond = d
	local c = NORMAL_FONT_COLOR
	pointer.lines = {}
	for i = 1, 4 do
		local line = pointer:CreateTexture(nil, "ARTWORK")
		if c then line:SetColorTexture(c.r, c.g, c.b, 0.6) else line:SetColorTexture(1, 0.82, 0, 0.6) end
		pointer.lines[i] = line
	end
end

-- The name of the place under the pad's cursor, at the top of the view, as Blizzard's area label names it
-- on its map (Extras.lua's for OpenMap's usual map). Blizzard's is on its map under this view, naming that
-- map's places, not this view's: this is OpenMap's own, on this view (nothing of Blizzard's written)
local place = {}                -- { frame, name, fish, key (what it says now) }

local function MakePlaceLabel(level)
	local f = CreateFrame("Frame", nil, map)   -- (on Blizzard's map, as the pointer: the view clips)
	f:SetAllPoints(view)
	f:SetFrameLevel(level)
	f:Hide()
	local name = f:CreateFontString(nil, "OVERLAY", _G.GameFontNormalHuge and "GameFontNormalHuge" or "GameFontNormalLarge")
	name:SetPoint("TOP", f, "TOP", 0, -24)
	name:SetShadowColor(0, 0, 0, 1)
	name:SetShadowOffset(1, -1)
	local fish = f:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
	fish:SetPoint("TOP", name, "BOTTOM", 0, -4)
	place.frame, place.name, place.fish = f, name, fish
end

-- Blizzard's label, over this view: unseen while it's up (as its map is), back as it goes
function place.Blizzard(alpha)
	for provider in pairs(map.dataProviders or {}) do
		if type(provider) == "table" and provider.Label and provider.Label.SetLabel then provider.Label:SetAlpha(alpha) end
	end
end

-- (x, y: the pad's cursor, screen px; nil: no label)
local function PlaceLabel(x, y)
	local f = place.frame
	if not f then return end
	local text, fishText
	if x and mod.PlaceLabel then
		local cu, cv = WorldAt(Offset(x, y))
		local chain = S.ChainAt(cu, cv)
		local id = chain[#chain]
		if id and id ~= WORLD then
			local l, r, t, b = S.Rect(id)
			if l and r > l and b > t then
				-- (zoomed out past the zone: its name and levels; on it: the area there, as on the usual map)
				local whole = Stitchable(id) and FitZoom(id) > zoom * 1.05
				local ok, a, c = pcall(mod.PlaceLabel, id, (cu - l) / (r - l), (cv - t) / (b - t), whole)
				if ok then text, fishText = a, c end
			end
		end
	end
	if not text then
		place.key = nil
		f:Hide()
		return
	end
	fishText = fishText or ""
	if text ~= place.key or fishText ~= place.fishKey then
		place.key, place.fishKey = text, fishText
		place.name:SetText(text)
		place.fish:SetText(fishText)
	end
	f:Show()
end

-- The quest's area (Quests.lua's icons), as Blizzard's map shades it for its own quest icons (its
-- QuestBlobPin, a QuestPOIFrame on its canvas): the hovered quest's, else the focused (super-tracked)
-- one's, as Blizzard's shows. Blizzard's is on its map under this view, unseen: this is OpenMap's own
-- QuestPOIFrame, on this view's canvas over the quest's zone, over the art and under the icons. A client
-- without the frame type: no area, as before.

-- the area drawn for the frame's place on screen now. The game works that place out only as it next lays
-- the frames out: drawn from the last one, after a zoom, the area was drawn for the zoom before it and
-- stayed there (WorldMap.lua's SetView does the same for Blizzard's)
function DrawArea(f, questID)
	f:GetParent():GetRect()
	f:GetRect()
	pcall(f.DrawNone, f)
	return pcall(f.DrawBlob, f, questID, true)
end

-- In a fight the map is OpenMap's own view (OwnView.lua), Blizzard's area under it, see-through: the same
-- area drawn there, on that view's canvas (area.own), as on this one's
local function AreaFrame(parent, level)
	local ok, made = pcall(CreateFrame, "QuestPOIFrame", nil, parent)
	if not ok or not made or not made.DrawBlob then return end
	-- (Blizzard's look for them: QuestBlobDataProvider's)
	pcall(made.SetFillTexture, made, "Interface\\WorldMap\\UI-QuestBlob-Inside")
	pcall(made.SetBorderTexture, made, "Interface\\WorldMap\\UI-QuestBlob-Outside")
	pcall(made.SetFillAlpha, made, 128)
	pcall(made.SetBorderAlpha, made, 192)
	pcall(made.SetBorderScalar, made, 1.0)
	made:EnableMouse(false)   -- (a release over it would never reach the map: its drag went on, stuck to the mouse)
	made:SetFrameLevel(level)
	return made
end

local function HideArea(slot)
	local f = slot.frame
	if f then
		pcall(f.DrawNone, f)
		f:Hide()
	end
	slot.quest, slot.map = nil, nil
end

-- one area: `slot` (area, or area.own), on `cv` (the canvas it's drawn on) placed from `anchor` (the world's
-- top left, in the art's units), at `level`
local function ShowAreaOn(slot, cv, anchor, level, questID, mapID)
	local f = slot.frame
	if not f then
		if area.failed then return end
		f = AreaFrame(cv, level)
		if not f then area.failed = true return end
		slot.frame = f
	end
	f:SetFrameLevel(level)
	if slot.quest == questID and slot.map == mapID and f:IsShown() then return end
	local W, H = S.Size()
	local l, r, t, b = S.Rect(mapID)
	f:ClearAllPoints()
	f:SetPoint("TOPLEFT", anchor, "TOPLEFT", l * W, -t * H)   -- (canvas units, as the art's)
	f:SetSize((r - l) * W, (b - t) * H)
	if f.SetMapID then pcall(f.SetMapID, f, mapID) end
	f:Show()
	if not DrawArea(f, questID) then f:Hide() return end
	slot.quest, slot.map = questID, mapID
end

local function ShowArea()
	area.own = area.own or {}
	local questID, mapID = area.hoverQ, area.hoverM
	if not questID then questID, mapID = area.focusQ, area.focusM end
	local known = questID and mapID and S.Rect(mapID)
	if known and built and On() and view:IsShown() then
		ShowAreaOn(area, canvas, canvas, (S.artTop or canvas:GetFrameLevel() + ART_RANGE) + 1, questID, mapID)
	else
		HideArea(area)
	end
	local own, iconLevel
	if mod.OwnCanvas then own, _, iconLevel = mod.OwnCanvas() end
	local root = own and S.Roots()
	if known and own and root then
		-- (over the art, which is lifted on that view, and under OpenMap's icons there)
		ShowAreaOn(area.own, own, root, math.max(1, iconLevel - 1), questID, mapID)
	else
		HideArea(area.own)
	end
	-- the usual map: Blizzard draws the areas of its own icons there; OpenMap's are the other zones' quests.
	-- On the art's root, not beside it: the root is scaled for the zone Blizzard's map is on
	area.usual = area.usual or {}
	local wm, usual = _G.WorldMapFrame, S.Roots()
	if known and usual and wm and wm:IsShown() and mod.IsStitched and mod.IsStitched()
		and not (mod.PadViewOn and mod.PadViewOn()) and not (mod.OwnViewOn and mod.OwnViewOn()) then
		ShowAreaOn(area.usual, usual, usual, S.artTop + 1, questID, mapID)
	else
		HideArea(area.usual)
	end
end

-- for WorldMap.lua's SetView: drawn again for the new scale, as Blizzard's areas are there
function mod.UsualQuestAreaMoved()
	local slot = area.usual
	if slot and slot.quest and slot.frame and slot.frame:IsShown() then DrawArea(slot.frame, slot.quest) end
end

-- for OwnView.lua: the area drawn again for the view's new place (as Apply does here)
function mod.OwnQuestAreaMoved()
	local slot = area.own
	if slot and slot.quest and slot.frame and slot.frame:IsShown() then DrawArea(slot.frame, slot.quest) end
end

-- for Quests.lua: the quest under the pad's cursor (nil: none) ...
function mod.PadQuestArea(questID, mapID)
	area.hoverQ, area.hoverM = questID, questID and mapID or nil
	ShowArea()
end
-- ... and the focused one, shown while none is hovered (nil: none)
function mod.PadQuestFocus(questID, mapID)
	area.focusQ, area.focusM = questID, questID and mapID or nil
	ShowArea()
end

-- A quest picked in the quest log beside the map (its details opened: the D-pad's A or a click there, the
-- tracker; or focused, the pad's X): the view goes to its icon, its zone in view, as the usual map follows
-- Blizzard's to that zone. Blizzard's map underneath goes there itself for its details
-- (QuestMapFrame_ShowQuestDetails: GetQuestUiMapID, the zone to turn it in once it's complete), unseen;
-- this view is OpenMap's and didn't follow it
local picked                    -- { quest, map } the view went to (Blizzard's call runs again inside itself)

-- (mapID: the quest log's map for it, its details' if they're up, else the game's for it)
local function ToQuest(questID, mapID)
	if not questID then return end
	if not (built and On() and view:IsShown()) then
		diag.quest = ("quest %s picked, the view not up"):format(tostring(questID))
		return
	end
	if not mapID then
		local find = _G.GetQuestUiMapID
		if find then
			local ok, id = pcall(find, questID)
			if ok then mapID = id end
		end
	end
	if mapID == 0 then mapID = nil end
	if picked and picked[1] == questID and picked[2] == mapID then return end
	picked = { questID, mapID }
	local wu, wv, zone
	if mod.QuestWorld then wu, wv, zone = mod.QuestWorld(questID, mapID) end
	diag.quest = ("quest %s on map %s: icon %s"):format(tostring(questID), tostring(mapID),
		wu and ("%.3f, %.3f"):format(wu, wv) or "none")
	zone = zone or mapID
	-- (the zone it's in, whole: a city's or a cave's quest, the zone round it)
	while zone and not Stitchable(zone) do
		local info = C_Map.GetMapInfo(zone)
		zone = info and info.parentMapID and info.parentMapID > 0 and info.parentMapID or nil
	end
	if not wu and zone and zone ~= WORLD then
		local l, r, t, b = S.Rect(zone)
		wu, wv = (l + r) / 2, (t + b) / 2
	end
	if not wu then
		diag.quest = diag.quest .. ", nowhere to go"
		return
	end
	GlideTo(wu, wv, (zone and zone ~= WORLD) and FitZoom(zone) or zoom)
	diag.quest = diag.quest .. (", went to %.3f, %.3f"):format(wu, wv)
end

-- Your corpse, as Blizzard's map shows it (its DeathMapDataProvider: the game's corpse position on the map
-- it's on, its CorpsePinTemplate's tombstone). Blizzard's is on its map under this view, unseen
local CORPSE = { texture = "Interface\\Minimap\\POIIcons", coords = { 0.56640625, 0.6328125, 0.001953125, 0.03515625 }, size = 24 }
local corpse = {}               -- { set, u, v (where it's drawn) }

-- where your corpse is: on the map you're on, else one it's in (the game gives it only on a map that has it)
local function CorpseWorld()
	if not (C_DeathInfo and C_DeathInfo.GetCorpseMapPosition and mod.ToWorld) then return end
	local id = ns.Safe.PlayerPos()
	local tried = {}
	while id and id > 0 do
		if S.Rect(id) then
			local ok, pos = pcall(C_DeathInfo.GetCorpseMapPosition, id)
			local x, y
			if ok and pos then x, y = ns.Safe.XY(pos) end
			if type(x) == "number" and type(y) == "number" then
				diag.corpse = ("on map %d at %.3f, %.3f"):format(id, x, y)
				return mod.ToWorld(id, x, y)
			end
			tried[#tried + 1] = id .. (not ok and " (error)" or pos and " (unreadable)" or "")
		end
		local info = C_Map.GetMapInfo(id)
		id = info and info.parentMapID
	end
	diag.corpse = #tried > 0 and ("none on maps " .. table.concat(tried, ", ")) or "no map to ask"
end

local function CorpseEnter(pin)
	GameTooltip:SetOwner(pin, "ANCHOR_RIGHT")
	GameTooltip:SetText(_G.CORPSE_RED or _G.CORPSE or "Corpse")
	GameTooltip:Show()
end

local function UpdateCorpse()
	local set = corpse.set
	if not set then
		set = S.PinSet("corpse", 0, 6)
		corpse.set = set
	end
	local cu, cv
	if built and On() then cu, cv = CorpseWorld() end
	if cu == corpse.u and cv == corpse.v then return end
	if mod.PadViewForget then mod.PadViewForget(set.pins) end
	S.ClearPinSet(set)
	corpse.u, corpse.v = cu, cv
	if not cu then return end
	local pin = S.AddPin(set, cu, cv, CORPSE, {})
	pin:SetScript("OnEnter", CorpseEnter)
	pin:SetScript("OnLeave", GameTooltip_Hide)
	pin.openmapNoPress = true       -- (A over it zooms in, as beside it)
end

--------------------------------------------------------------------------------
-- Other addons' icons: Questie's, TomTom's, gatherers' ... HereBeDragons (each addon's copy of its pins
-- library) puts each on Blizzard's map, under this view and unseen; there, each map change places every
-- one of them again (the stall X had with Questie). While the view is on, the libraries place none on
-- Blizzard's map (each provider's HandlePin, wrapped: the library's own table, not Blizzard's), and their
-- icons are put on this view instead, where they are in the world: from the map point Questie gave (the
-- client's map rectangles, as Extras.lua places them), else the library's world position. Questie's
-- path stretches (its older lines) aren't icons: its paths are Extras.lua's, drawn on the art
--------------------------------------------------------------------------------

local SHOW_CONTINENT = 2        -- HBD_PINS_WORLDMAP_SHOW_CONTINENT: an icon its addon shows from a continent's map

-- every copy of the pins library loaded: name -> library
local function PinLibs()
	local out = {}
	local q = mod.QuestieModule and mod.QuestieModule()   -- (Questie 12.8 and later: Extras.lua)
	if q then out[mod.QUESTIE_MODULE] = q end
	if not LibStub then return out end
	if LibStub.IterateLibraries then
		for name, lib in LibStub:IterateLibraries() do
			if type(name) == "string" and type(lib) == "table"
				and (name:match("^HereBeDragons.*%-Pins%-2%.0$") or name == "HereBeDragons-Pins-ZGV") then
				out[name] = lib
			end
		end
	else
		out[QUESTIE_LIB] = LibStub(QUESTIE_LIB, true)
	end
	return out
end

-- each library's provider wrapped once: nothing put on Blizzard's map while the view is on
local function HoldPins()
	for _, lib in pairs(PinLibs()) do
		local provider = lib.worldmapProvider
		if type(provider) == "table" and type(provider.HandlePin) == "function" and not provider.openmapPadView then
			provider.openmapPadView = true
			local HandlePin = provider.HandlePin
			provider.HandlePin = function(self, ...)
				if built and On() then return end
				return HandlePin(self, ...)
			end
			-- (the ones already on Blizzard's map: taken off, as the library does on a map change)
			if map:IsShown() and type(provider.RemoveAllData) == "function" then pcall(provider.RemoveAllData, provider) end
		end
	end
end

-- an icon's place in the world
local function IconWorld(icon, data)
	local uiMapID = data.uiMapID
	if uiMapID and icon.UiMapID == uiMapID and type(icon.x) == "number" and type(icon.y) == "number" then
		local l, r, t, b = S.Rect(uiMapID)
		if l then return l + icon.x / 100 * (r - l), t + icon.y / 100 * (b - t) end
	end
	-- (the library's x, y are the game's world Y, X: Extras.lua)
	if type(data.instanceID) == "number" and type(data.x) == "number" and type(data.y) == "number" and S.FromYards then
		return S.FromYards(data.instanceID, data.y, data.x)
	end
end

-- which icons the addons have on the map now, and where: icon -> { u, v, Questie's, its show flag }
local function ScanQuestie()
	wipe(questieAt)
	for name, lib in pairs(PinLibs()) do
		local pins = lib.worldmapPins
		local questie = name == QUESTIE_LIB or name == mod.QUESTIE_MODULE
		if type(pins) == "table" then
			for icon, data in pairs(pins) do
				if type(icon) == "table" and type(data) == "table" and icon.SetPoint and not (questie and icon.type == "line") then
					local ok, wu, wv = pcall(IconWorld, icon, data)
					if ok and wu and wv then questieAt[icon] = { wu, wv, questie, tonumber(data.worldMapShowFlag) or 0 } end
				end
			end
		end
	end
end

-- the icons in view put on it (at their size: the view isn't scaled), the rest hidden. Questie's from
-- QUESTIE_FROM in; another addon's from there too, or from further out where it asks to be on a
-- continent's map (TomTom's waypoint)
function PlaceQuestie()
	if not questieLayer then return end
	local seen = {}
	local profile = _G.Questie and Questie.db and Questie.db.profile
	local questieOn = zoom >= QUESTIE_FROM and not (profile and profile.enabled == false)
	do
		local W, H = S.Size()
		local px = FitPx() * zoom
		local hw, hh = view:GetWidth() / 2 + 16, view:GetHeight() / 2 + 16
		for icon, at in pairs(questieAt) do
			local x, y = (at[1] - u) * W * px, (at[2] - v) * H * px
			local on
			if at[3] then on = questieOn else on = zoom >= QUESTIE_FROM or at[4] >= SHOW_CONTINENT end
			if on and x > -hw and x < hw and y > -hh and y < hh then
				if icon:GetParent() ~= questieLayer then icon:SetParent(questieLayer) end
				icon:ClearAllPoints()
				icon:SetPoint("CENTER", questieLayer, "CENTER", x, -y)
				icon:Show()
				seen[icon] = true
				if at[3] and not icon.openmapPadTip then   -- (the mouse over Questie's: its tooltip, from this view: QuestieTip)
					icon.openmapPadTip = true
					icon:HookScript("OnEnter", function(self) if questieShown[self] then QuestieTip(self, GameTooltip) end end)
				end
			end
		end
	end
	for icon in pairs(questieShown) do
		if not seen[icon] and icon:GetParent() == questieLayer then icon:Hide() end
	end
	questieShown = seen
end

-- A Questie icon's tooltip. Questie's lists the quests of every icon round the hovered one on Blizzard's
-- map (its pins there), where there are none now: it's given the icons round it on this view instead
-- (MapIconTooltip.ShowOnTooltip's own `icons`). On `tooltip`: the pad's on Questie's own tooltip, as
-- Questie does for the pad (GamepadMapHover: GameTooltip from there taints the Gamepad UI)
function QuestieTip(icon, tooltip)
	local loader = _G.QuestieLoader
	local ok, tips = pcall(function() return loader:ImportModule("MapIconTooltip") end)
	if not ok or type(tips) ~= "table" or type(tips.ShowOnTooltip) ~= "function" or not tooltip then return end
	local near = {}
	local cx, cy = icon:GetCenter()
	if cx then
		for other in pairs(questieShown) do
			local ox, oy
			if questieAt[other] and questieAt[other][3] then ox, oy = other:GetCenter() end
			if ox and (ox - cx) ^ 2 + (oy - cy) ^ 2 <= QUESTIE_CLUSTER ^ 2 then near[#near + 1] = other end
		end
	end
	tooltip:Hide()                                  -- (an empty one up already would hold it off: its 0.05 s guard)
	pcall(tips.ShowOnTooltip, icon, tooltip, nil, near)
	if tooltip ~= GameTooltip and tooltip:IsShown() and tooltip.SetAnchorType then
		pcall(tooltip.SetAnchorType, tooltip, "ANCHOR_RIGHT")
	end
end

-- the Questie icon nearest the cursor, if it's within reach
local function QuestieAt(x, y)
	local best, bestD = nil, REACH * REACH
	for icon in pairs(questieShown) do
		if icon:IsVisible() then
			local cx, cy = icon:GetCenter()
			if cx then
				local es = icon:GetEffectiveScale()
				local dx, dy = cx * es - x, cy * es - y
				local d = dx * dx + dy * dy
				if d < bestD then best, bestD = icon, d end
			end
		end
	end
	return best
end

-- the icon under the cursor gets the mouse's enter and leave (its tooltip, its highlight), as on the
-- usual map (Gamepad.lua)
local questieTipUp              -- the tooltip QuestieTip showed for the hovered icon (hidden as it's left)
local function Enter(pin)
	if pin == hovered then return end
	local was = hovered
	hovered = pin
	if was then
		if was.UnlockHighlight then was:UnlockHighlight() end
		local leave = was:GetScript("OnLeave")
		if leave then pcall(leave, was, false) end
		-- (Questie's tooltip hidden whether or not its icon is still on the view: one Questie drew again, or one
		-- gone out of view, left it up, even after the map closed)
		if questieTipUp then questieTipUp:Hide() questieTipUp = nil end
		if GameTooltip and GameTooltip.IsOwned and GameTooltip:IsOwned(was) then GameTooltip:Hide() end
	end
	if pin then
		if pin.LockHighlight then pin:LockHighlight() end
		if questieShown[pin] and questieAt[pin] and questieAt[pin][3] then   -- (Questie's: its tooltip from this view)
			questieTipUp = _G.QuestieGamepadMapTooltip or GameTooltip
			QuestieTip(pin, questieTipUp)
		else
			local enter = pin:GetScript("OnEnter")
			if enter then pcall(enter, pin, false) end
		end
	end
end

-- an icon pressed (A, or a click): its own click, but for what would change Blizzard's map (a
-- dungeon's map, Zephras Isle's): that's OpenMap's doing then, which taints the Gamepad UI. A
-- dungeon's entrance is zoomed to instead, its tooltip kept up
function Press(pin)
	-- your map pin: its card, as a click opens it (its note, colour, Follow, Share ...)
	local p = pin.data
	if type(p) == "table" and p.id and p.map and p.x and pin.OnClick and mod.SetupPins then
		pcall(pin.OnClick, pin)
		return
	end
	if type(p) == "table" and p.id and p.map and p.x and mod.TrackPoint then
		local m, x, y = mod.WaypointPoint()
		if m == p.map and x and math.abs(x - p.x) < 1e-3 and math.abs(y - p.y) < 1e-3 then
			mod.ClearPin()
		else
			mod.TrackPoint(p.map, p.x, p.y, p.note ~= "" and p.note or nil)
		end
		local enter = pin:GetScript("OnEnter")
		if hovered == pin and enter then pcall(enter, pin, false) end
		return
	end
	if pin.instances and pin.OnClick and mod.DungeonMapsOn and mod.DungeonMapsOn() then
		pcall(pin.OnClick, pin)                     -- (Dungeons.lua: OpenMap's own view of its map, PadView())
		return
	end
	if pin.instances then
		local u1, v1 = pin.u, pin.v
		if u1 then GlideTo(u1, v1, math.max(zoom, 12)) end
		return
	end
	if pin.away then
		if pin.to then GlideTo(pin.to[1], pin.to[2], math.max(zoom, 6)) end
		return
	end
	if pin.OnClick then pcall(pin.OnClick, pin) end
	-- (its tooltip again: the click changes what it says, a flight master's route)
	if hovered == pin then
		local enter = pin:GetScript("OnEnter")
		if enter then pcall(enter, pin, false) end
	end
end

local function OnUpdate(_, elapsed)
	-- (the mouse dragging the view: it pans with the cursor, past a few px)
	if drag then
		local mx, my = GetCursorPosition()
		local es = view:GetEffectiveScale()
		local dx, dy = (mx - drag.x) / es, (my - drag.y) / es
		if drag.moved or dx * dx + dy * dy > 16 then
			drag.moved = true
			local W, H = S.Size()
			local px = FitPx() * zoom
			u, v, dirty = drag.u - dx / (W * px), drag.v + dy / (H * px), true
		end
	end
	local x, y = Cursor()
	local dungeon = mod.DungeonViewShown and mod.DungeonViewShown()
	local stick = x and mod.PadStickTilt and mod.PadStickTilt() or 0
	-- over one of OpenMap's windows (its menu, a dungeon's map): the right stick is its mouse wheel
	if overWindow and x then
		wheelWait = wheelWait - elapsed
		if stick ~= 0 and wheelFrame and wheelWait <= 0 then
			wheelWait = WHEEL_EVERY / math.max(0.3, math.abs(stick))
			local fn = wheelFrame:GetScript("OnMouseWheel")
			if fn then pcall(fn, wheelFrame, stick > 0 and 1 or -1) end
		elseif stick == 0 then
			wheelWait = 0
		end
	end
	local tilt = (dungeon or overWindow) and 0 or stick
	if tilt ~= 0 then
		stickZoomAt = GetTime()
		glide = nil
		local sx, sy = Offset(x, y)
		ZoomAbout(sx, sy, zoom * math.exp(tilt * PAD_ZOOM_RATE * elapsed))
	end
	-- the cursor at the view's edge: Blizzard's pan speed for its map (view px a second), ours too
	local speed = x and not dungeon and not overWindow and sc.gamepadScrollSpeed
	local sxs, sys = speed and tonumber(speed.X) or 0, speed and tonumber(speed.Y) or 0
	if sxs ~= 0 or sys ~= 0 then
		glide = nil
		local W, H = S.Size()
		local px = FitPx() * zoom
		u, v = u + sxs * elapsed / (W * px), v - sys * elapsed / (H * px)
		dirty = true
	end
	if glide then Glide(elapsed) end
	if x then lastX, lastY = x, y end
	playerWait = playerWait - elapsed
	if playerWait <= 0 then
		playerWait = PLAYER_EVERY
		UpdatePlayer()
	end
	groupWait = groupWait - elapsed
	if groupWait <= 0 then
		groupWait = GROUP_EVERY
		if mod.RefreshGroup then pcall(mod.RefreshGroup) end
		pcall(UpdateCorpse)
	end
	if dirty then Apply() end
	Pointer(x, y)
	questieWait = questieWait - elapsed
	if questieWait <= 0 then
		questieWait = QUESTIE_EVERY
		ScanQuestie()
		PlaceQuestie()
	end
	hoverWait = hoverWait - elapsed
	if hoverWait <= 0 then
		hoverWait = HOVER_EVERY
		local ctl, blocked
		if x and mod.PadControlAt then ctl, blocked = mod.PadControlAt(x, y) end
		overWindow = (ctl or blocked) and true or false
		wheelFrame = overWindow and mod.PadWheelAt and mod.PadWheelAt(x, y) or nil
		if ctl or blocked or dungeon then Enter(ctl)
		else Enter(x and (S.PinAt(x, y, REACH) or QuestieAt(x, y)) or nil) end
		-- (the place's name: not over OpenMap's windows or a dungeon's map, whose own names are there)
		PlaceLabel(not (ctl or blocked or dungeon) and x or nil, y)
	end
end

--------------------------------------------------------------------------------
-- Building it, showing it
--------------------------------------------------------------------------------

-- OpenMap's look, as its Options have it (WorldMap.lua's Refresh, the parts that are the art's)
local function Look()
	local db = mod.db
	S.SetPlayerHidden(db.playerArrow == false)
	if S.SetPlayerScale then S.SetPlayerScale(db.playerArrowScale or 1) end
	S.SetPlacesFrom(db.iconsFrom)
	S.SetFoundOnly(db.foundOnly)
	S.SetIconScale(db.iconScale or 1)
	S.SetGapFillsShown(db.gapFills ~= false)
	if S.SetDarkening then S.SetDarkening(db.darkening or 1, db.darkenColor or nil) end
	S.ApplyGrade(db.colorMatch, db.desaturate, mod.Unexplored())
	-- each kind of icon on or off as Options have it (WorldMap.lua's SET_OPTION)
	for key, opt in pairs({ dungeons = "icons", boats = "boats", zeppelins = "zeppelins", flight = "flight" }) do
		local set = S.GetPinSet(key)
		if set then S.SetPinSetOn(set, db[opt]) end
	end
	if mod.RefreshFlightsFound then pcall(mod.RefreshFlightsFound) end
	-- Questie's townsfolk and rares (Townsfolk.lua's: the kinds Options have on, built the first time)
	if mod.RefreshTownsfolk then pcall(mod.RefreshTownsfolk, mod) end
end

local function Fail(why)
	failed, diag.why = true, why
	return false
end

local function Build()
	if built or failed then return built end
	if S.IsBuilt() then return Fail("the art is on Blizzard's map already (OpenMap's usual map)") end
	local base = sc.Child:GetFrameLevel() + 2
	view:SetFrameLevel(base)
	canvas:SetFrameLevel(base)
	local ok, err = pcall(S.Build, canvas, base + 1, ART_RANGE, base + ART_RANGE + 4)
	if not ok then return Fail("building the art: " .. tostring(err)) end
	local W, H = S.Size()
	if not S.IsBuilt() then return Fail("the art wasn't built (the world map's size: " .. tostring(W) .. ")") end
	ok, err = pcall(S.Layout, WORLD)
	if not ok or not err then return Fail("laying out the art: " .. tostring(err)) end
	canvas:SetSize(W, H)
	S.RaiseArrow(math.min(9900, base + ARROW_ABOVE))
	MakePointer(POINTER_LEVEL)
	MakePlaceLabel(POINTER_LEVEL - 5)   -- (under the cursor, over the art and icons)
	questieLayer = CreateFrame("Frame", nil, view)
	questieLayer:SetAllPoints(view)
	questieLayer:SetFrameLevel(base + ART_RANGE + 10)
	-- what the other files ask of the map, here this view's: a glide (a dock's other end), an icon
	-- clicked with the mouse; and no map of Blizzard's opened (Dungeons.lua's, Zephras Isle's)
	S.GlideToWorld = S.GlideToWorld or function(tu, tv, tz) GlideTo(tu, tv, math.max(tz or 1, zoom)) end
	S.GlideToRect = S.GlideToRect or function(u0, v0, u1, v1, fill)
		local W, H = S.Size()
		local z = math.min(view:GetWidth() / ((u1 - u0) * W), view:GetHeight() / ((v1 - v0) * H)) / FitPx() / (fill or 1)
		GlideTo((u0 + u1) / 2, (v0 + v1) / 2, z)
	end
	S.OnPinMouseUp = S.OnPinMouseUp or function(pin, button) if button == "LeftButton" then Press(pin) end end
	-- the flight masters (Flights.lua's), your map pins (Pins.lua's) and the waypoint (Nav.lua's)
	if mod.BuildFlights then pcall(mod.BuildFlights, mod) end
	if mod.BuildMapPins then pcall(mod.BuildMapPins, mod) end
	if mod.BuildNav then pcall(mod.BuildNav, mod) end
	S.SetShown(true)
	-- what the other files ask of the view (Nav.lua's Find me and search, Close.lua's resting while it
	-- zooms ...): this view's, OpenMap's usual map not being set up while it's on
	mod.Glide = function(tu, tv, tz) GlideTo(tu, tv, tz or zoom) end
	mod.ViewNow = function() return u, v, zoom end
	-- (Nav.lua's "Remember while visible": the half extents of this view, not Blizzard's scroll frame's)
	mod.ViewHalfExtents = function(z)
		local W, H = S.Size()
		local px = FitPx() * (z or zoom)
		return view:GetWidth() / 2 / (W * px), view:GetHeight() / 2 / (H * px)
	end
	mod.FitZoom = function(id) return FitZoom(id) end
	mod.ShowNow = function(tu, tv, tz)
		glide = nil
		u, v, zoom = tu, tv, Clamp(tz or zoom, 1, MostAt(tu, tv))
		dirty = true
	end
	mod.Animating = function() return glide ~= nil end
	mod.Zooming = function() return glide ~= nil or GetTime() - stickZoomAt < 0.2 end
	-- (as WorldMap.lua's: the world point, and world units per view px, which the quill measures by)
	mod.CursorWorld = function()
		local x, y = Cursor()
		if not x then x, y = lastX, lastY end
		if not x then return end
		local W, H = S.Size()
		local px = FitPx() * zoom
		local cu, cv = WorldAt(Offset(x, y))
		return cu, cv, 1 / (W * px), 1 / (H * px)
	end
	mod.PadCursorXY = function() return Cursor() end
	mod.WheelZoom = function(delta)
		local sx, sy = 0, 0
		if lastX then sx, sy = Offset(lastX, lastY) end
		ZoomAbout(sx, sy, zoom * (delta > 0 and 1.25 or 0.8))
	end
	-- the pins' list and card (Pins.lua) and the quill (Sketch.lua), on this view
	if mod.SetupPins then
		local okS, errS = pcall(mod.SetupPins, mod, map)
		if not okS then diag.panel = "pins: " .. tostring(errS) end
	end
	if mod.SetupSketch and mod.BuildSketch then
		local okS, errS = pcall(function() mod:SetupSketch(map) mod:BuildSketch() end)
		if not okS then diag.panel = "quill: " .. tostring(errS) end
	end
	-- the quests in your log (Quests.lua): OpenMap's own icons here, Blizzard's pins on its map under this
	-- view being unseen
	if mod.SetupQuests then
		local okQ, errQ = pcall(mod.SetupQuests, mod, map)
		if not okQ then diag.panel = "quests: " .. tostring(errQ) end
	end
	-- Report a problem (Report.lua): drawn with the quill here, its code in the view
	if mod.SetupReport then
		local okR, errR = pcall(mod.SetupReport, mod, map)
		if not okR then diag.panel = "report: " .. tostring(errR) end
	end
	-- OpenMap's menu (Panel.lua: what changes Blizzard's map or quest log left out), over this view
	if mod.SetupPanel and not (mod.PanelBuilt and mod.PanelBuilt()) then
		local okP, errP = pcall(mod.SetupPanel, mod, map)
		if not okP then diag.panel = tostring(errP) end
	end
	ok, err = pcall(Look)
	if not ok then diag.why = "the look (carried on): " .. tostring(err) end
	built = true
	if ok then diag.why = "built" end
	-- (the quest icons once the view counts as on: Quests.lua asks mod.PadViewOn)
	if mod.RefreshQuests then
		local okQ, errQ = pcall(mod.RefreshQuests, mod)
		if not okQ then diag.panel = "quests: " .. tostring(errQ) end
	end
	return true
end

-- the view to open on: where it was, else around you, your zone filling it
local function FirstView()
	UpdatePlayer()
	local best, x, y = ns.Safe.PlayerPos()
	local l, r, t, b
	if best then l, r, t, b = S.Rect(best) end
	if l and x and y then
		u, v = l + x * (r - l), t + y * (b - t)
		local zone = best
		while zone and not Stitchable(zone) do
			local info = C_Map.GetMapInfo(zone)
			zone = info and info.parentMapID and info.parentMapID > 0 and info.parentMapID or nil
		end
		zoom = zone and FitZoom(zone) or 4
	else
		u, v, zoom = 0.5, 0.5, 1
	end
end

local function Show()
	diag.shows = diag.shows + 1
	if not On() then diag.why = "off when the map opened (padView, the Gamepad UI, or OpenMap's usual map on)" end
	if not On() or not Build() then
		view:Hide()
		if built then sc.Child:SetAlpha(1) end
		if mod.OnPadView then mod.OnPadView(false) end   -- (API.lua: other addons told)
		return
	end
	-- the view to open on, as Options' "When reopening the map" has it (Nav.lua's SavedView, as the usual
	-- map opens); nothing to go on there (in an instance, nothing saved): where it was, else around you
	local su, sv, sz
	if mod.SavedView then
		local ok, a, b, c = pcall(mod.SavedView)
		if ok then su, sv, sz = a, b, c end
	end
	if su and sv and sz and sz > 0 then
		u, v, zoom = su, sv, Clamp(sz, 1, MostAt(su, sv))
	elseif not u then
		FirstView()
	end
	HoldPins()
	ScanQuestie()
	if mod.PadQuestiePaths then pcall(mod.PadQuestiePaths, true) end   -- (Questie's mob paths: Extras.lua's)
	glide = nil
	sc.Child:SetAlpha(0)      -- (Blizzard's map underneath: there, unseen; nothing of it written)
	pcall(place.Blizzard, 0)
	reopening = reopening or not view:IsShown()
	view:Show()
	dirty = true
	pcall(RememberWaypoint)
	pcall(UpdateCorpse)
	-- (opened for a quest's details, the tracker's click: to that quest, as they'd have it)
	local d = _G.QuestMapFrame and QuestMapFrame.DetailsFrame
	picked = nil
	if d and d:IsShown() and d.questID then ToQuest(d.questID, d.questMapID) end
	if mod.OnPadView then mod.OnPadView(true) end   -- (API.lua: other addons told)
end

local function Hide()
	-- (the view it closed at, for "When reopening the map": Nav.lua keeps it)
	-- (this view's own: WorldMap.lua's OnMapHidden saves OpenMap's mouse view only, and the controller's
	-- was never kept)
	if built and view:IsShown() and mod.RememberView then pcall(mod.RememberView, u, v, zoom) end
	Enter(nil)
	if mod.PadQuestiePaths then pcall(mod.PadQuestiePaths, false) end
	if mod.DungeonViewShown and mod.DungeonViewShown() and mod.CloseDungeonView then pcall(mod.CloseDungeonView) end
	for icon in pairs(questieShown) do if icon:GetParent() == questieLayer then icon:Hide() end end
	wipe(questieShown)
	view:Hide()
	if pointer then pointer:Hide() end
	PlaceLabel(nil)
	area.hoverQ, area.hoverM = nil, nil
	ShowArea()
	if built then pcall(place.Blizzard, 1) end
	glide, lastX, lastY, picked = nil, nil, nil, nil
	if sc and sc.Child then sc.Child:SetAlpha(1) end
	if mod.OnPadView then mod.OnPadView(false) end
end

-- for WorldMap.lua: built here, OpenMap's usual map can't be (its art is on this view): a reload then
function mod.PadViewBuilt() return built end
-- for API.lua: this view is on screen now: the map open, the view over it. (The map's own state too: in
-- another addon's OnHide, run before this view's, the view isn't hidden yet. Not On(): the option turned
-- off leaves the view up until the map closes)
function mod.PadViewShown() return built and view ~= nil and view:IsShown() and map:IsShown() and true or false end
-- for Dungeons.lua: this view is the map now (Blizzard's left as it is)
function mod.PadViewOn() return built and On() end
-- for the files whose pins are handed out again as they're redrawn (Stitch.lua's sets reuse their frames):
-- the pin under the controller's cursor, if it's one of `pins`, is left first, as the mouse would leave it,
-- and entered again if it's back, its tooltip as it is then
function mod.PadViewForget(pins)
	if not hovered or type(pins) ~= "table" then return end
	for _, pin in ipairs(pins) do
		if pin == hovered then Enter(nil) return end
	end
end

-- /openmap padview: how the controller view is getting on
function mod.PadViewDiag()
	ns:Print("Controller view: on %s, started %d, set up: %s, map opened %d times, %s; showing %s, size %s; menu %s.",
		tostring(On()), diag.started, diag.setup, diag.shows, diag.why, tostring(view and view:IsShown() or false),
		view and ("%.0f x %.0f"):format(view:GetWidth(), view:GetHeight()) or "-",
		diag.panel or tostring(mod.PanelBuilt and mod.PanelBuilt() or false))
	ns:Print("Quest log: hooked %s; last: %s. Corpse: %s.", diag.questHooks or "nothing", diag.quest or "none picked yet",
		diag.corpse or "not looked for yet")
	if mod.QuestsPadDiag then
		local ok, line = pcall(mod.QuestsPadDiag)
		ns:Print("%s", ok and line or ("Quest icons: " .. tostring(line)))
	end
end

-- The waypoint. Blizzard's own, the left stick pressed (GamepadTryPlaceWaypoint), goes where its cursor is
-- on its map underneath, not on this view: it's put again where the cursor is here, on the zone there (as
-- WorldMap.lua does on the usual map).
-- Which waypoint is the stick's is read as Blizzard's call ends (PadPressed), not awaited: the game has the
-- waypoint as soon as it's set (Blizzard's own code reads it back at once, OpenMapToUserWaypoint after
-- SetUserWaypoint), so the stick's is there then, on Blizzard's map underneath at Blizzard's own cursor.
-- Another addon's waypoint, set while the map is open, stays where that addon put it, whenever it's set once
-- Blizzard's call has ended (the view used to take every new waypoint on the map underneath for the stick's,
-- and move it to the cursor). A waypoint's event only draws its icon again.
-- (Not told apart: an addon that, told of the stick's waypoint or of its taking off, sets its own inside
-- Blizzard's call, at Blizzard's cursor to within STICK_NEAR; and a cursor moved inside that call.)
local STICK_NEAR = 0.005        -- a waypoint this near Blizzard's cursor on its map (0..1) is the one it just set

-- whether the waypoint is on `mapID` at (x, y)
local function WaypointAt(mapID, x, y)
	if not (C_Map.HasUserWaypoint and C_Map.GetUserWaypoint and C_Map.HasUserWaypoint()) then return false end
	local point = C_Map.GetUserWaypoint()
	local pos = point and point.uiMapID == mapID and point.position
	if not pos then return false end
	local wx, wy = ns.Safe.XY(pos)
	if type(wx) ~= "number" or type(wy) ~= "number" or ns.Safe.IsSecret(wx) or ns.Safe.IsSecret(wy) then return false end
	return math.abs(wx - x) <= STICK_NEAR and math.abs(wy - y) <= STICK_NEAR
end

-- the stick's waypoint put again where this view's cursor is
local function PutAgain()
	if not (view:IsShown() and lastX) or InCombatLockdown() then return end   -- (#295)
	local cu, cv = WorldAt(Offset(lastX, lastY))
	local chain = S.ChainAt(cu, cv)
	local zone = chain[#chain]
	if zone and zone ~= WORLD and (not C_Map.CanSetUserWaypointOnMap or C_Map.CanSetUserWaypointOnMap(zone)) then
		local l, r, t, b = S.Rect(zone)
		-- (set as the map closes, Nav.lua's: set now, Blizzard's map open underneath would remake its pin as ours)
		if mod.HoldGameWaypoint then
			mod.HoldGameWaypoint(zone, (cu - l) / (r - l), (cv - t) / (b - t))
		else
			pcall(C_Map.SetUserWaypoint, UiMapPoint.CreateFromCoordinates(zone, (cu - l) / (r - l), (cv - t) / (b - t)))
		end
	end
end

-- The left stick's waypoint is seen from its event too. With the Gamepad UI on at login, Blizzard's map makes
-- its left-stick binding as it loads (SetupGamepad, from OnLoad: GenerateClosure(self.GamepadTryPlaceWaypoint,
-- self)), before any addon: the binding calls the function itself, never the hook below, and the stick's
-- waypoint stayed where Blizzard's cursor is on its map underneath, away from this view's cursor. The event
-- comes inside Blizzard's SetUserWaypoint or ClearUserWaypoint (a synchronous event): its cursor is where it
-- pressed then
local PadPressed                -- (below)
local seen = false              -- the event came: the hook, if it runs after it, has nothing left to do
local gameWp, shownWp           -- the game's waypoint as last seen, and the one this view showed: { mapID, x, y }
local STICK_OFF = 0.03          -- Blizzard's GamepadTryPlaceWaypoint takes its waypoint off this near its cursor

function RememberWaypoint()
	gameWp = nil
	if C_Map.HasUserWaypoint and C_Map.HasUserWaypoint() then
		local point = C_Map.GetUserWaypoint()
		local x, y
		if point and point.position then x, y = ns.Safe.XY(point.position) end
		if type(x) == "number" and type(y) == "number" and not ns.Safe.IsSecret(x) and not ns.Safe.IsSecret(y) then
			gameWp = { point.uiMapID, x, y }
		end
	end
	local m, x, y = mod.WaypointPoint()
	shownWp = m and { m, x, y } or nil
end

-- whether the left stick is pressed in now (as mod.PadStickTilt reads the right: the API's index is 0 based)
local function StickDown()
	if not (C_GamePad and C_GamePad.GetDeviceMappedState and C_GamePad.ButtonBindingToIndex) then return false end
	local ok, i = pcall(C_GamePad.ButtonBindingToIndex, "PADLSTICK")
	if not ok or type(i) ~= "number" then return false end
	local ok2, state = pcall(C_GamePad.GetDeviceMappedState)
	local buttons = ok2 and type(state) == "table" and ns.Safe.Value(state.buttons)
	return type(buttons) == "table" and buttons[i + 1] == true
end

-- the waypoint changed (whoever set it or took it off): its icon here. Changed while the left stick is
-- pressed in, it's the stick's (another addon's, set any other time, stays where that addon put it)
local function OnWaypoint()
	if built and view:IsVisible() and PadPressed and StickDown() then
		seen = true
		pcall(PadPressed)
	end
	if built and mod.RefreshWaypoint then pcall(mod.RefreshWaypoint) end
	pcall(RememberWaypoint)
end

-- whether this view's cursor is away from a waypoint on it (further than REACH)
local function AwayFrom(wp)
	if not (wp and lastX and S.Rect(wp[1])) then return false end
	local wu, wv = mod.ToWorld(wp[1], wp[2], wp[3])
	local W, H = S.Size()
	local px = FitPx() * zoom
	local cx, cy = Offset(lastX, lastY)
	local dx, dy = (wu - u) * W * px - cx, (wv - v) * H * px - cy
	return dx * dx + dy * dy > REACH * REACH
end

-- whether a game rule has map pins off: Blizzard's GamepadTryPlaceWaypoint does nothing then
local function PinsOff()
	local rule = Enum and Enum.GameRule and Enum.GameRule.WorldMapTrackingPinDisabled
	return rule ~= nil and C_GameRules ~= nil and C_GameRules.IsGameRuleActive ~= nil and C_GameRules.IsGameRuleActive(rule) and true or false
end

-- the left stick pressed, after Blizzard's own GamepadTryPlaceWaypoint. That one did one of three things:
-- nothing (a game rule: whatever waypoint is there is someone else's), took the waypoint off (its cursor was
-- on it: none there now), or set one where its cursor is on its map: only that one is put again here
function PadPressed()
	if not (built and view:IsShown() and map.GetNormalizedGamepadCursorPosition) then return end
	local ok, mapID, x, y = pcall(function()
		if PinsOff() then return end
		return map:GetMapID(), map:GetNormalizedGamepadCursorPosition()
	end)
	if not ok or type(mapID) ~= "number" or type(x) ~= "number" or type(y) ~= "number"
		or ns.Safe.IsSecret(x) or ns.Safe.IsSecret(y) then return end
	local ok2, stick = pcall(WaypointAt, mapID, x, y)
	if ok2 and stick then
		PutAgain()
		if mod.RefreshWaypoint then pcall(mod.RefreshWaypoint) end
	elseif ok2 and mod.DropHeldWaypoint and not (C_Map.HasUserWaypoint and C_Map.HasUserWaypoint()) then
		-- the stick took the game's waypoint off, so none waits for the map to close. The game's stays at
		-- Blizzard's cursor on its map underneath until then: pressed near that, away from the one shown here,
		-- the stick meant a new one, here
		local was = gameWp
		if was and was[1] == mapID and math.abs(was[2] - x) <= STICK_OFF and math.abs(was[3] - y) <= STICK_OFF
			and AwayFrom(shownWp) then
			PutAgain()
		else
			mod.DropHeldWaypoint()
		end
		if mod.RefreshWaypoint then pcall(mod.RefreshWaypoint) end
	end
end

local function Setup()
	map = _G.WorldMapFrame
	sc = map and map.ScrollContainer
	if view then return end
	if not (sc and sc.Child and map.GetCanvas) then
		diag.setup = "Blizzard's map isn't the expected kind"
		return
	end
	diag.setup = "done"
	if mod.PadDungeonHost then mod.PadDungeonHost(map) end
	-- friends and guild on the map (Friends.lua: who's where heard and asked for from now on, drawn on this
	-- view while it's up; your own place sent only if Share where you are is on, which isn't asked here)
	if mod.SetupFriends then
		local okF, errF = pcall(mod.SetupFriends, mod, map)
		if not okF then diag.panel = "friends: " .. tostring(errF) end   -- (/openmap padview says so)
	end

	view = CreateFrame("Frame", nil, map)
	view:SetAllPoints(sc)
	view:SetClipsChildren(true)
	view:Hide()
	canvas = CreateFrame("Frame", nil, view)
	canvas:SetSize(1, 1)
	view:SetScript("OnUpdate", OnUpdate)
	view:SetScript("OnSizeChanged", function() dirty = true end)
	-- the mouse too, for those who play with both (#234): the wheel zooms about the cursor, a drag pans,
	-- a click is A (left) or X (right) there. On the view itself: Blizzard's map underneath is left alone
	view:EnableMouse(true)
	view:EnableMouseWheel(true)
	view:SetScript("OnMouseWheel", function(_, delta)
		local sx, sy = Offset(GetCursorPosition())
		glide, stickZoomAt = nil, GetTime()
		ZoomAbout(sx, sy, zoom * (delta > 0 and 1.25 or 0.8))
	end)
	view:SetScript("OnMouseDown", function(_, button)
		if button ~= "LeftButton" then return end
		local mx, my = GetCursorPosition()
		drag, glide = { x = mx, y = my, u = u, v = v }, nil
	end)
	view:SetScript("OnMouseUp", function(_, button)
		local d = drag
		drag = nil
		if (d and d.moved) or (button ~= "LeftButton" and button ~= "RightButton") then return end
		lastX, lastY = GetCursorPosition()
		local h = hovered
		hovered = nil          -- (the pad's icon isn't the mouse's; OpenMap's icons take their own clicks)
		Step(button == "LeftButton")
		hovered = h
	end)
	map:HookScript("OnShow", Show)
	map:HookScript("OnHide", Hide)
	if mod.SetupTownsfolk then mod:SetupTownsfolk(map) end
	-- A and X: after Blizzard's own (GamepadMapClick, GamepadMapUp) on its map underneath
	if map.NavigateToGamepadCursor then
		hooksecurefunc(map, "NavigateToGamepadCursor", function() if view:IsShown() then Step(true) end end)
	end
	if map.NavigateToParentMap then
		hooksecurefunc(map, "NavigateToParentMap", function() if view:IsShown() then Step(false) end end)
	end
	-- a quest's details opened in the quest log beside the map: the view to that quest (ToQuest)
	if type(_G.QuestMapFrame_ShowQuestDetails) == "function" then
		diag.questHooks = "details"
		hooksecurefunc("QuestMapFrame_ShowQuestDetails", function(questID)
			local d = _G.QuestMapFrame and QuestMapFrame.DetailsFrame
			ToQuest(questID, d and d.questMapID)
		end)
	end
	local details = _G.QuestMapFrame and QuestMapFrame.DetailsFrame
	if details and details.HookScript then
		details:HookScript("OnHide", function() picked = nil end)   -- (the same quest again goes to it again)
	end
	-- the left stick pressed: its waypoint put again where this view's cursor is (PadPressed)
	if map.GamepadTryPlaceWaypoint then
		hooksecurefunc(map, "GamepadTryPlaceWaypoint", function()
			if seen then seen = false return end   -- (its event did it, above)
			PadPressed()
		end)
	end
	-- a setting changed (the menu's checklist, Options): the view's look again
	hooksecurefunc(mod, "Refresh", function()
		if built and On() then
			pcall(Look)
			dirty = true
		end
	end)
	local owner = {}
	ns.RegisterEvent(owner, "USER_WAYPOINT_UPDATED", OnWaypoint)
	ns.RegisterEvent(owner, "SUPER_TRACKING_CHANGED", function()
		if built and mod.RefreshWaypoint then pcall(mod.RefreshWaypoint) end
		-- X on a quest in the log or its details (Blizzard's FocusSelectedQuest, bound as a closure made as its
		-- map was set up, so not hookable): focused, the view to it; unfocused, left as it is
		local inLog = (map.IsQuestFocused and map:IsQuestFocused()) or (map.IsQuestDetailsFocused and map:IsQuestDetailsFocused())
		local q = C_SuperTrack and C_SuperTrack.GetSuperTrackedQuestID and C_SuperTrack.GetSuperTrackedQuestID()
		if inLog and q and q ~= 0 then
			picked = nil
			ToQuest(q)
		end
	end)
	diag.questHooks = (diag.questHooks and diag.questHooks .. ", " or "") .. "focus"

	ns.RegisterEvent(owner, "INPUT_DEVICE_INTERFACE_TRANSITION", function()
		if map:IsShown() then if On() then Show() else Hide() end end
	end)
	if map:IsShown() then Show() end
end

-- WorldMap.lua's OnEnable, with the Gamepad UI on and padView chosen (OpenMap's usual map waiting)
function mod.StartPadView()
	diag.started = diag.started + 1
	if _G.WorldMapFrame then
		Setup()
	elseif EventUtil and EventUtil.ContinueOnAddOnLoaded then
		diag.setup = "waiting for Blizzard's map to load"
		EventUtil.ContinueOnAddOnLoaded("Blizzard_WorldMap", Setup)
	else
		diag.setup = "no Blizzard map, and no way to wait for it"
	end
end
