--------------------------------------------------------------------------------
-- The map window: drag its title bar to move it, drag either bottom corner's grip to make it
-- any width and height (the stitched map has no edges to keep a shape for); both are
-- remembered, and a size slider scales the whole window. Only the windowed map: the maximized map is left to
-- Blizzard. Blizzard's panel layout tables are left alone (writing to them can
-- taint): the saved place is put back each time Blizzard lays the map out.
-- With Move Any, its position and scale remain authoritative. OpenMap supplies
-- only the viewport resize grips and saved width/height, without a competing mover.
--------------------------------------------------------------------------------

local _, ns = ...
local function Gold(line) return ns.GoldKeys and ns.GoldKeys(line) or line end   -- (a tooltip's keys in gold: Panel.lua)
local mod = ns:GetModule("worldmap")
local L = ns.L

local d = mod.defaults
d.window = false                -- { point, relPoint, x, y } once moved
d.windowScale = 1
d.windowSize = false            -- { width, height } once resized (the map's own width: the quest log is added beside it)
d.fullWidth = true              -- the maximized map fills the screen's width (the stitched map has no edges to keep)
d.chatOverMap = false           -- the chat windows over the full-screen map, to keep talking while it's open
d.lockWindow = false            -- the title bar and corner grips hidden: the window isn't moved or sized by accident (#554)
local MIN_SCALE, MAX_SCALE = 0.5, 1.6
local MIN_W, MIN_H = 480, 320
local TOP_OFF = 0                -- px of the window's top that may go above the screen (68, its title and the bar
                                 --  under it, until 0.7.5: the title went off and the window couldn't be dragged back)

local map, handle, grip         -- (grip: both corners' grips)
local FillScreen, SetupQuestLog, TurnArrows
local blizzardSize              -- the windowed map's own size, for a reset
local ours = false              -- OpenMap is moving / sizing the window itself (not to be undone)
local sizing = false            -- a grip is being dragged: the drag sizes the window, nothing puts it back
local moveAny = false           -- Move Any owns position and scale, OpenMap owns viewport dimensions
local classicMap = false        -- ClassicUI Forever's World map option owns the window (ClassicMapOn)
local afterCombat = false       -- something here waited out combat: done as it ends
local afterCombatRefit = false  -- resize spacer/refit waited out combat: done even if dimensions already match
local windowOwner = {}          -- (its event handler's key)
local held = {}                 -- other addons holding the window (OpenMapAPI.HoldWindow): owner -> true

-- another addon places and scales the window now (it docks the map in a frame of its own): the saved
-- place, scale and size aren't put back, and the title bar and grips don't move or size it
local function Held() return next(held) ~= nil end

-- At PLAYER_LOGIN, enabled addons have finished loading. An installed but disabled
-- Move Any must not affect OpenMap's layout (GetAddOnEnableState can misreport it).
-- BlizzMove moves and scales the window too, and keeps its place: stood aside for as Move Any is (the
-- two put the window back in their own places, and it opened off the screen, #452). But only where
-- BlizzMove has the map window: its frame list leaves it out on some builds, and it can be turned off
-- in its options; stood aside for then, the window had no drag at all (v0.8.16's "can't drag the map")
local function MoveAnyOn()
	local loaded = C_AddOns and C_AddOns.IsAddOnLoaded or IsAddOnLoaded
	if not loaded then return false end
	local ok, on = pcall(loaded, "MoveAny")
	if ok and on then return true end
	ok, on = pcall(loaded, "BlizzMove")
	local api = ok and on and _G.BlizzMoveAPI
	if not (api and api.GetRegisteredFrames and api.IsFrameDisabled) then return false end
	local okF, frames = pcall(api.GetRegisteredFrames, api)
	local okD, off = pcall(api.IsFrameDisabled, api, nil, "WorldMapFrame")
	return okF and type(frames) == "table" and frames.WorldMapFrame ~= nil and okD and not off or false
end

-- ClassicUI Forever's World map option lays the map window out itself, every frame: a corner or the
-- title bar dragged was put straight back (the drag did nothing), and in combat it fades parts of the map.
-- Asked once whether to turn that option off (a reload, as its own options do). Left on, the window is
-- its: OpenMap's grips, title bar and saved place stand down. (Read through its own API)
local function ClassicMapOn()
	local api = _G.ClassicUIForeverAPI
	if type(api) ~= "table" or type(api.IsOn) ~= "function" then return false end
	local ok, on = pcall(api.IsOn, "worldMap")
	return ok and on and true or false
end

local function AskClassicMap()
	if InCombatLockdown() then afterCombat = true return end   -- (a reload waits out combat)
	if mod.db.classicMapAsked or not StaticPopup_Show then return end
	mod.db.classicMapAsked = true
	StaticPopupDialogs.OPENMAP_CLASSICUI_MAP = {
		text = L["ClassicUI Forever's World map option is on. It lays out the world map window itself, which is known to cause problems with OpenMap: the window can't be resized or moved, and in combat parts of the map can go missing.\n\nTurn that option off? Your interface will reload."],
		button1 = YES or "Yes",
		button2 = NO or "No",
		OnAccept = function()
			-- (asked again as combat ends)
			if InCombatLockdown() then ns:Print(L["Not in combat."]) mod.db.classicMapAsked, afterCombat = false, true return end
			-- (its saved setting, as its own World map checkbox writes it; it takes effect on the reload)
			if type(_G.ForeverClassicUIDB) == "table" then _G.ForeverClassicUIDB.worldMap = false end
			local reload = C_UI and C_UI.Reload or ReloadUI
			if reload then reload() end
		end,
		OnCancel = function()
			ns:Print(L["Kept as it is. You can turn it off any time in ClassicUI Forever's options (World map)."])
		end,
		timeout = 0,
		whileDead = 1,
		hideOnEscape = 1,
		preferredIndex = 3,
	}
	StaticPopup_Show("OPENMAP_CLASSICUI_MAP")
end

local function Refit()
	local sc = map.ScrollContainer
	if sc and sc.OnCanvasSizeChanged then
		if mod.KeepPadCursor then mod.KeepPadCursor(sc.OnCanvasSizeChanged, sc) else sc:OnCanvasSizeChanged() end
	end
end

-- in a battleground or arena the window is Blizzard's to lay out: its place, size, full-screen width and the
-- map's fit to it, each done again from here, left the map's scale and anchors OpenMap's, which its clicks
-- read: Report AFK from a group member's dot was blocked (#472, found by leaving parts out). A size or place
-- of yours, and the full-screen width, are put back outside; dragging its corners or title bar still works
local function InPvP()
	if not IsInInstance then return false end
	local inside, kind = IsInInstance()
	return inside and (kind == "pvp" or kind == "arena") or false
end
local function LaidByBlizzard() return InPvP() or mod.Skipped("WindowPlace") end

local function UpdateSpacer()
	if not map.UpdateSpacerFrameAnchoring then return end
	if mod.KeepPadCursor then mod.KeepPadCursor(map.UpdateSpacerFrameAnchoring, map) else map:UpdateSpacerFrameAnchoring() end
end

local function Maximized()
	return map.IsMaximized and map:IsMaximized()
end

-- Blizzard's quest log is the window's side panel: it widens the window by the log's own width, the
-- map's room staying as it was. OpenMap's saved width is the map's, so the log goes beside the map,
-- the window grown by the log's width, instead of over it (a player's report, #327)
local function LogWidth()
	local log = map and map.QuestLog
	if not log or not log:IsShown() or Maximized() then return 0 end
	local w = map.questLogWidth
	if not (w and w > 0) then w = log:GetWidth() end
	return w and w > 0 and w or 0
end

-- (in combat the map holds a protected pin, so placing, scaling or sizing it from here is refused, an
-- "action blocked" each time: it's done as combat ends)
local function Locked()
	if InCombatLockdown() and map:IsProtected() then afterCombat = true return true end
	return false
end

-- the window as good as off the screen: less than its title bar's worth left on it to drag it back by
local function OffScreen()
	local l, r, t, b = map:GetLeft(), map:GetRight(), map:GetTop(), map:GetBottom()
	local w, h = UIParent:GetWidth(), UIParent:GetHeight()
	if not (l and r and t and b and w and h) then return false end
	local s = (map:GetEffectiveScale() or 1) / (UIParent:GetEffectiveScale() or 1)
	l, r, t, b = l * s, r * s, t * s, b * s
	return r < 40 or l > w - 40 or t < 30 or t > h + 10 or b > h - 30
end

-- the canvas laid out again for the window's new size, on the next frame: from inside Blizzard's own sizing of
-- the window (its quest log's SetWidth) the canvas could be laid out mid-change at no width, and its zoom
-- reset to a scale of 0 ("Scale must be > 0" over and over, the map's state left OpenMap's: #647)
local fitQueued = false
local function FitSoon()
	if fitQueued then return end
	fitQueued = true
	C_Timer.After(0, function()
		fitQueued = false
		if map and map:IsShown() and not Maximized() and not InCombatLockdown() then
			UpdateSpacer()
			Refit()
		end
	end)
end

-- inside: from Blizzard's own call (a hook on its SetSize, SetWidth ...): the window's size is put back at
-- once, the canvas laid out for it a frame later (FitSoon)
local function Apply(inside)
	if not map or Maximized() or ours or sizing or classicMap or Held() or LaidByBlizzard() then return end
	if Locked() then return end
	-- (a place or size saved that isn't one, NaN or infinite, or no size at all: forgotten, or the map would
	-- be put there every time it opens, blank: #260)
	local w0, s0 = mod.db.window, mod.db.windowSize
	if w0 and not ns.Safe.Finite(w0[3], w0[4]) then mod.db.window = false end
	if s0 and not (ns.Safe.Finite(s0[1], s0[2]) and s0[1] >= 1 and s0[2] >= 1) then mod.db.windowSize = false end
	if not ns.Safe.Finite(mod.db.windowScale) or mod.db.windowScale <= 0 then mod.db.windowScale = 1 end
	ours = true
	if not moveAny then
		local w = mod.db.window
		if w then
			local point, rel, relPoint, x, y = map:GetPoint(1)
			if map:GetNumPoints() ~= 1 or point ~= w[1] or rel ~= UIParent or relPoint ~= w[2]
				or math.abs((x or 0) - w[3]) > 0.5 or math.abs((y or 0) - w[4]) > 0.5 then
				map:ClearAllPoints()
				map:SetPoint(w[1], UIParent, w[2], w[3], w[4])
			end
		end
		if math.abs((map:GetScale() or 1) - mod.db.windowScale) > 0.001 then map:SetScale(mod.db.windowScale) end
		-- (a window saved off the screen, with no title bar left on it to drag it back by: put back where
		-- Blizzard opens it, once this is done; /openmap reset does the same, #375)
		if w and OffScreen() then C_Timer.After(0, function() mod:ResetWindow() end) end
	end
	local size, refitted = mod.db.windowSize, false
	local extra = LogWidth()
	if size and not InCombatLockdown() and (math.abs(map:GetWidth() - (size[1] + extra)) > 0.5 or math.abs(map:GetHeight() - size[2]) > 0.5) then
		map:SetSize(size[1] + extra, size[2])
		if inside then
			FitSoon()
		else
			UpdateSpacer()
			Refit()
		end
		refitted = true
		afterCombatRefit = false
	end
	ours = false
	return refitted
end

-- maximized: Blizzard keeps the map art's shape (black bars at the sides on a wide
-- screen); the stitched map is the whole world, so it takes the screen's full width
FillScreen = function()
	if not map or not Maximized() or classicMap or LaidByBlizzard() then return end
	if InCombatLockdown() then afterCombat = true return end
	if not moveAny and math.abs((map:GetScale() or 1) - 1) > 0.001 then map:SetScale(1) end   -- (the windowed size is the window's)
	if not mod.db.fullWidth then return end
	local w = math.floor(UIParent:GetWidth())
	if math.abs(map:GetWidth() - w) < 1 then return end
	map:SetWidth(w)
	Refit()
	return true
end

local function Save()
	local point, _, relPoint, x, y = map:GetPoint(1)
	if point then mod.db.window = { point, relPoint, x, y } end
end

-- (OpenMapAPI.HoldWindow) owner holds the window, or lets it go; let go by the last one, the window
-- goes back to its saved place, scale and size
function mod.HoldWindow(owner, on)
	local was = Held()
	held[owner] = on and true or nil
	if was and not Held() and map and map:IsShown() then Apply() end
end
function mod.WindowHeld() return Held() end

function mod:ResetWindow()
	mod.db.window = false
	mod.db.windowScale = 1
	mod.db.windowSize = false
	if map and not moveAny then
		ours = true
		map:SetScale(1)
		if blizzardSize and not Maximized() then map:SetSize(blizzardSize[1] + LogWidth(), blizzardSize[2]) Refit() end
		ours = false
		if map:IsShown() and not InCombatLockdown() then HideUIPanel(map) ShowUIPanel(map) end
	end
end

-- over the map's icons and what OpenMap lays over them (the dungeon view), under OpenMap's menu
local function OverIcons()
	return math.min(map.ScrollContainer:GetFrameLevel() + 9000, 9900)
end

-- The top edge and far side stay put while the corner is dragged. The hit area extends outside the window.
local GRIP, GRIP_OUT, GRIP_IN = 20, 10, 4
-- The right grip sits over the quest log's HIGH strata while the log is beside the map.
local GRIP_RIGHT, GRIP_RIGHT_IN = 30, 10
local GRIP_CORNER_HIT = 16
local QUEST_TOGGLE_X, QUEST_TOGGLE_Y = -2, 1

local function LayoutQuestCorner()
	local g = grip and grip[1]
	if not g or Maximized() or not map:IsShown() or LaidByBlizzard() then return end
	if InCombatLockdown() then afterCombat = true return end

	local toggle = map.SidePanelToggle
	local canvas = toggle and map.GetCanvasContainer and map:GetCanvasContainer()
	if canvas then
		local p, rel, rp, x, y = toggle:GetPoint(1)
		if toggle:GetNumPoints() ~= 1 or p ~= "BOTTOMRIGHT" or rel ~= canvas
			or rp ~= "BOTTOMRIGHT" or x ~= QUEST_TOGGLE_X or y ~= QUEST_TOGGLE_Y then
			toggle:ClearAllPoints()
			toggle:SetPoint("BOTTOMRIGHT", canvas, "BOTTOMRIGHT", QUEST_TOGGLE_X, QUEST_TOGGLE_Y)
			if mod.PlaceCoords then mod.PlaceCoords() end
			if mod.RefreshPanel then mod:RefreshPanel() end
		end
	end

	local log = map.QuestLog and map.QuestLog:IsShown()
	local size, inside = log and GRIP_RIGHT or GRIP, log and GRIP_RIGHT_IN or GRIP_IN
	local inset = -inside
	local level = log and 9990 or OverIcons() + 1
	if canvas and toggle:IsShown() then
		local edge, right = canvas:GetRight(), map:GetRight()
		if not (edge and right) or edge + QUEST_TOGGLE_X > right + 1 - size - inside then
			-- Keep the outer corner draggable and the center of the quest button clickable.
			size, inset = GRIP, GRIP - GRIP_CORNER_HIT
			local open, close = toggle.OpenButton, toggle.CloseButton
			local highest = math.max(toggle:GetFrameLevel(), open and open:GetFrameLevel() or 0, close and close:GetFrameLevel() or 0)
			level = math.min(10000, math.max(level, highest + 1))
		end
	end
	g:SetSize(size, size)
	g:SetHitRectInsets(inset, -GRIP_OUT, inset, -GRIP_OUT)
	g:SetFrameStrata(log and "HIGH" or map:GetFrameStrata())
	g:SetFrameLevel(level)
end

-- (the clamp is OpenMap's change to Blizzard's window: made only once you move or size it, or OpenMap puts back a
-- place or size you saved. Made at login, every opening of the map read OpenMap's taint on its anchor, "WorldMapFrame:
-- SetPoint()" in the taint log: Report AFK from a group dot blocked in battlegrounds, #472)
local clampOn = false
local function Clamp(w, h)
	if not map or moveAny or classicMap or InCombatLockdown() or not clampOn then return end
	w, h = w or map:GetWidth(), h or map:GetHeight()
	if not (w and h) or w <= 0 then return end
	local side = math.max(0, w - 160)
	map:SetClampRectInsets(side, -side, -TOP_OFF, math.max(0, h - TOP_OFF - 80))
end

local function ClampOn()
	if clampOn or not map or moveAny or classicMap or InCombatLockdown() or InPvP() or mod.Skipped("WindowClamp") then return end
	clampOn = true
	map:SetClampedToScreen(true)
	Clamp()
end

local function Grip(corner)
	local left = corner == "BOTTOMLEFT"
	local g = CreateFrame("Button", nil, map)
	g:SetSize(GRIP, GRIP)
	g:SetPoint(corner, map, corner, left and -1 or 1, -1)
	g:SetFrameLevel(math.min(map.ScrollContainer:GetFrameLevel() + 9500, 9990))
	if left then g:SetHitRectInsets(-GRIP_OUT, -GRIP_IN, -GRIP_IN, -GRIP_OUT)
	else g:SetHitRectInsets(-GRIP_IN, -GRIP_OUT, -GRIP_IN, -GRIP_OUT) end
	g:SetNormalTexture("Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Up")
	g:SetHighlightTexture("Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Highlight")
	g:SetPushedTexture("Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Down")
	if left then   -- (the chat frame's grabber points right: mirrored)
		for _, tex in ipairs({ g:GetNormalTexture(), g:GetHighlightTexture(), g:GetPushedTexture() }) do tex:SetTexCoord(1, 0, 0, 1) end
	end
	local start
	g:SetScript("OnMouseDown", function()
		if Maximized() or Held() or Locked() then return end
		ClampOn()
		local x, y = GetCursorPosition()
		-- (where the window is, now: not known yet, or the drag would anchor it at 0, 0, bottom left: #241)
		local l, r, t = map:GetLeft(), map:GetRight(), map:GetTop()
		if not (l and r and t) then return end
		start = { x = x, y = y, w = map:GetWidth(), h = map:GetHeight(), left = l, right = r, top = t, scale = map:GetScale(), logWidth = LogWidth() }
		sizing = true
		if mod.BeginResize then mod.BeginResize() end
	end)
	local function Finish()
		if not start then return end
		local was = start
		start = nil
		sizing = false
		-- (a click, no drag: nothing; a refit at the same size puts the whole map up again)
		if math.abs(map:GetWidth() - was.w) < 0.5 and math.abs(map:GetHeight() - was.h) < 0.5 then
			if mod.EndResize then mod.EndResize() end
			return
		end
		mod.db.windowSize = { math.max(1, math.floor(map:GetWidth() + 0.5 - was.logWidth)), math.floor(map:GetHeight() + 0.5) }
		if not moveAny then Save() end
		if map:IsShown() then
			if InCombatLockdown() then
				afterCombat = true
				afterCombatRefit = true
			else
				UpdateSpacer()
				Refit()
			end
		end   -- (laid out at the scale the drag showed: WorldMap.lua)
		if mod.EndResize then mod.EndResize() end
	end
	g:SetScript("OnMouseUp", Finish)
	-- (the map closed mid-drag: the mouse-up never comes here, so the drag ends with the map, or
	-- the moment the button turns out not to be held)
	g:SetScript("OnHide", Finish)
	g:SetScript("OnUpdate", function()
		if not start then return end
		if not IsMouseButtonDown("LeftButton") then Finish() return end
		if Locked() then Finish() return end   -- (combat began mid-drag: sized no further)
		-- (another addon rescaled the map mid-drag: its place in the old scale's units no longer holds)
		if math.abs(map:GetScale() - start.scale) > 0.001 then Finish() return end
		local x, y = GetCursorPosition()
		local s = map:GetEffectiveScale()
		if not ns.Safe.Finite(s) or s <= 0 then return end   -- (no scale yet: a drag by it would be infinite)
		local dx = (x - start.x) / s
		local w = math.max(MIN_W + start.logWidth, start.w + (left and -dx or dx))
		-- (no taller least height with the quest log shown, #402: its details scroll)
		local h = math.max(MIN_H, start.h - (y - start.y) / s)
		local oldW, oldH = map:GetSize()
		if w == oldW and h == oldH then return end
		ours = true
		if moveAny then
			-- Offset the live anchor as the window grows, without triggering Move Any's SetPoint hook.
			local point = map:GetPoint(1)
			if point then
				local across = point:match("LEFT") and 0 or (point:match("RIGHT") and 1 or 0.5)
				local down = point:match("TOP") and 0 or (point:match("BOTTOM") and 1 or 0.5)
				map:AdjustPointsOffset((across - (left and 1 or 0)) * (w - oldW), -down * (h - oldH))
			end
		else
			Clamp(w, h)
			map:ClearAllPoints()
			-- (offsets in the map's own units, as GetLeft gives)
			map:SetPoint("TOPLEFT", UIParent, "BOTTOMLEFT", left and start.right - w or start.left, start.top)
		end
		map:SetSize(w, h)
		ours = false
		if mod.FollowResize then mod.FollowResize() end
	end)
	g:SetScript("OnEnter", function(self)
		GameTooltip:SetOwner(self, left and "ANCHOR_LEFT" or "ANCHOR_RIGHT")
		GameTooltip:AddLine(Gold(L["Drag: resize the map"]), 1, 1, 1)
		GameTooltip:Show()
	end)
	g:SetScript("OnLeave", GameTooltip_Hide)
	return g
end

-- the title bar and grips, only while they may move or size the window: not full screen, not locked
-- (a player's addon centres the map, and a stray drag moved it off centre, #554)
local function ShowMovers()
	if not map then return end
	local on = not Maximized() and not mod.db.lockWindow
	if handle then handle:SetShown(on) end
	for _, g in ipairs(grip) do g:SetShown(on) end
end

function mod:SetupWindow(worldMap)
	map = worldMap
	moveAny = MoveAnyOn()
	classicMap = ClassicMapOn()
	if classicMap then C_Timer.After(5, AskClassicMap) end   -- (once the login's own popups are up)
	local maxRefitted = false
	-- (FillScreen or Apply as the mode asks, then Blizzard's own refit if neither did: not `a and b or c`,
	-- which runs Apply when FillScreen answers false)
	local function Laid()
		if Maximized() then return FillScreen() end
		return Apply()
	end
	local function RefitNative(refitted)
		if refitted or maxRefitted then maxRefitted = false return end
		if not map:IsShown() or (mod.IsStitched and mod.IsStitched()) then return end
		if InCombatLockdown() then afterCombat = true return end
		if LaidByBlizzard() then return end
		Refit()
	end
	-- (what waited out combat: the window laid out again, the question asked)
	ns.RegisterEvent(windowOwner, "PLAYER_REGEN_ENABLED", function()
		if not (afterCombat or afterCombatRefit) then return end
		afterCombat = false
		if map:IsShown() then
			RefitNative(Laid())
			if afterCombatRefit and not Maximized() then UpdateSpacer() end
			LayoutQuestCorner()
		end
		afterCombatRefit = false
		if classicMap then AskClassicMap() end
	end)
	-- Enhance QoL's Mover (World Map) sizes and places the map too, and the two fight over its scale (a
	-- player's report). Its setting can't be read from here, so with Enhance QoL on it's said once
	local loaded = C_AddOns and C_AddOns.IsAddOnLoaded or IsAddOnLoaded
	if loaded and not mod.db.eqolNoted then
		local on = false
		for _, name in ipairs({ "EnhanceQoL", "EnhanceQoLMover", "EnhanceQoL_Mover" }) do
			if loaded(name) then on = true end
		end
		if on then
			mod.db.eqolNoted = true
			ns:Print(L["Enhance QoL: if its Mover > World Map is on, turn it off. It and OpenMap both size the map, and the map's scale goes wrong."])
		end
	end
	-- MapUtils hooks the map's zoom too (its extra zoom steps, its own scale): with both, Blizzard's quest
	-- areas jumped back and forth as the map zoomed (a player's report, #160). Said once
	if loaded and not mod.db.mapUtilsNoted and loaded("MapUtils") then
		mod.db.mapUtilsNoted = true
		ns:Print(L["MapUtils also changes the world map's zoom and scale: with it and OpenMap both on, the map and Blizzard's quest areas can jump while zooming. Turn one of them off if you see that."])
	end
	grip = {}
	-- With Move Any, leave position, scale and title bar to it; resizing is set up below.
	-- With ClassicUI Forever's World map, the whole window is its (ClassicMapOn)
	if classicMap then
		if not Maximized() then blizzardSize = { map:GetWidth() - LogWidth(), map:GetHeight() } end
	elseif not moveAny then
		-- partly off the screen: sideways and down while some of it stays on, never up (its title bar is
		-- what moves it; /openmap reset or the Look tab's Reset size and place bring it back). Clamped once
		-- you move or size it (ClampOn), not in a battleground or arena. Not at login, even with a place or size of
		-- yours saved: clamped from here, the window's anchor was OpenMap's for the session and Report AFK from a
		-- group dot in a battleground was blocked (#472)
		map:HookScript("OnSizeChanged", function() Clamp() end)
		if not Maximized() then blizzardSize = { map:GetWidth() - LogWidth(), map:GetHeight() } end

		-- the title bar: a strip along the top, clear of the corner buttons
		handle = CreateFrame("Frame", nil, map)
		handle:SetPoint("TOPLEFT", map, "TOPLEFT", 70, 0)
		handle:SetPoint("TOPRIGHT", map, "TOPRIGHT", -70, 0)
		handle:SetHeight(22)
		handle:SetFrameLevel(map:GetFrameLevel() + 5)
		handle:EnableMouse(true)
		handle:RegisterForDrag("LeftButton")
		handle:SetScript("OnDragStart", function()
			-- (in combat the map's protected: moving it from here is refused)
			if Maximized() or Held() or (InCombatLockdown() and map:IsProtected()) then return end
			ClampOn()
			handle.moving = true
			map:SetMovable(true)
			map:StartMoving()
		end)
		handle:SetScript("OnDragStop", function()
			if not handle.moving then return end
			handle.moving = nil
			map:StopMovingOrSizing()
			map:SetUserPlaced(false)            -- (ours to remember, not the layout cache's)
			Save()
		end)
		handle:SetScript("OnEnter", function(self)
			if Maximized() then return end
			GameTooltip:SetOwner(self, "ANCHOR_TOP")
			GameTooltip:AddLine(Gold(L["Drag: move the map"]), 1, 1, 1)
			GameTooltip:Show()
		end)
		handle:SetScript("OnLeave", GameTooltip_Hide)

		-- put the saved place back whenever Blizzard lays the map out: opening shows the map first and
		-- places it after (inside ShowUIPanel), so it's put back once that's done, not a moment later
		map:HookScript("OnShow", Apply)
		if ShowUIPanel then hooksecurefunc("ShowUIPanel", function(frame) if frame == map then Apply() end end) end
		if UpdateUIPanelPositions then hooksecurefunc("UpdateUIPanelPositions", function() if map:IsShown() then Apply() end end) end
		-- ... and the moment anything else sizes, scales or places the windowed map (Blizzard's
		-- layout, its quest log widening it, its minimize ...), so it never shows elsewhere first.
		-- (Not while it's being dragged: the drag places it, and the drop saves where it went.)
		local dragging = false
		local function Hold()
			if ours or dragging or not map:IsShown() then return end
			Apply(true)
		end
		for _, method in ipairs({ "SetSize", "SetWidth", "SetHeight", "SetScale", "SetPoint" }) do
			if map[method] then hooksecurefunc(map, method, Hold) end
		end
		handle:HookScript("OnDragStart", function() dragging = true end)
		handle:HookScript("OnDragStop", function() dragging = false end)
		-- (the map closed mid-move: no drag stop comes, so the move ends with the map)
		handle:HookScript("OnHide", function()
			if not dragging then return end
			dragging = false
			if not handle.moving then return end
			handle.moving = nil
			map:StopMovingOrSizing()
			map:SetUserPlaced(false)
			Save()
		end)
	else
		-- Preserve only OpenMap's saved width/height. Move Any still controls
		-- the window's position and scale, including any subsequent adjustments.
		map:HookScript("OnShow", Apply)
		if ShowUIPanel then hooksecurefunc("ShowUIPanel", function(frame) if frame == map then Apply() end end) end
		if UpdateUIPanelPositions then hooksecurefunc("UpdateUIPanelPositions", function() if map:IsShown() then Apply() end end) end
		local function RestoreSize()
			if not ours and not sizing and map:IsShown() then Apply(true) end
		end
		for _, method in ipairs({ "SetSize", "SetWidth", "SetHeight" }) do
			if map[method] then hooksecurefunc(map, method, RestoreSize) end
		end
	end
	-- Both clients use the same corner grips; only their resize anchoring differs.
	if not classicMap and not mod.Skipped("WindowGrips") then grip = { Grip("BOTTOMRIGHT"), Grip("BOTTOMLEFT") } end
	local function Mode()
		local max = Maximized()
		if not max then maxRefitted = false end
		mod.ChatOverMap()
		ShowMovers()
		RefitNative(Laid())
	end
	if map.Maximize then hooksecurefunc(map, "Maximize", Mode) end
	if map.Minimize then hooksecurefunc(map, "Minimize", Mode) end
	-- Full screen or windowed, and the quest log beside it, kept for next time: Blizzard opens the map as
	-- its CVars say (miniWorldMap, questLogOpen), and on this client its buttons don't always write them, so
	-- the map went back to the window each time it was closed (a player's report). Only the CVars: Blizzard's
	-- own code, opening the map, does the rest
	local function Keep(cvar, value)
		local ok, now = pcall(GetCVar, cvar)
		if ok and now ~= nil and now ~= value then pcall(SetCVar, cvar, value) end
	end
	if map.HandleUserActionMaximizeSelf then
		hooksecurefunc(map, "HandleUserActionMaximizeSelf", function() Keep("miniWorldMap", "0") end)
	end
	if map.HandleUserActionMinimizeSelf then
		hooksecurefunc(map, "HandleUserActionMinimizeSelf", function() Keep("miniWorldMap", "1") end)
	end
	for _, name in ipairs({ "HandleUserActionToggleSidePanel", "HandleUserActionOpenSidePanel", "HandleUserActionCloseSidePanel" }) do
		if map[name] then
			hooksecurefunc(map, name, function()
				if Maximized() then return end      -- (full screen hides it: OpenMap's maxQuestLog keeps that one)
				local log = map.QuestLog
				if log then Keep("questLogOpen", log:IsShown() and "1" or "0") end
			end)
		end
	end
	-- The map is left a UI panel of the game's, opened and closed by its own panel code. (0.7.0 to 0.7.5
	-- marked the windowed map `editModeManuallyShown` and put it in UISpecialFrames, to keep it open beside
	-- an NPC's window. Both are read by the game's code that closes it (HideUIPanel, CloseSpecialWindows),
	-- and a value OpenMap wrote taints that code: the map holds protected frames (the group members' pin),
	-- so in combat its Hide was blocked and neither Escape nor M closed it, players' reports)
	map:HookScript("OnShow", function() mod.ChatOverMap() end)
	map:HookScript("OnHide", function() maxRefitted = false mod.ChatOverMap() end)
	-- Blizzard re-sizes the maximized map when the screen or UI scale changes
	if map.UpdateMaximizedSize then hooksecurefunc(map, "UpdateMaximizedSize", function() if Maximized() and FillScreen() then maxRefitted = true end end) end
	map:HookScript("OnShow", Mode)
	for _, g in ipairs(grip) do g:SetFrameLevel(OverIcons() + 1) end
	if not mod.Skipped("WindowLog") then SetupQuestLog() end
	for _, method in ipairs({ "SetDisplayState", "Minimize", "UpdateSpacerFrameAnchoring" }) do
		if map[method] then hooksecurefunc(map, method, LayoutQuestCorner) end
	end
	-- Blizzard's buttons on the map over its icons and the dungeon view (the quest log's button among
	-- them); and that button's arrows turned (Blizzard's point the other way): the log comes in from
	-- the right, so in is ◀ and away is ▶
	local function Buttons()
		local over = OverIcons() + 2
		for _, f in ipairs(map.overlayFrames or {}) do
			if f.GetFrameLevel and f:GetFrameLevel() < over then f:SetFrameLevel(over) end
		end
		LayoutQuestCorner()
		TurnArrows(map.SidePanelToggle)
		TurnArrows(mod.maxLogToggle)
	end
	Buttons()
	if map.RefreshOverlayFrames then hooksecurefunc(map, "RefreshOverlayFrames", Buttons) end
	map:HookScript("OnShow", Buttons)
end

--------------------------------------------------------------------------------
-- The quest log: its list's background is an atlas at its own size, anchored at the top only,
-- so a window taller than Blizzard's ends it in a line: it's stretched to the list's foot.
-- Blizzard's full-screen map always hides the quest log (and its side-panel toggle leaves full
-- screen first); while it's full screen, OpenMap shows it over the map's right edge when asked
-- (maxQuestLog), as Blizzard anchors it, and takes it away again just before the map leaves full
-- screen, so Blizzard's own layout for the window comes back as it was. Never in combat.
--------------------------------------------------------------------------------

d.maxQuestLog = false           -- the quest log on the full-screen map

local function Log() return map.QuestLog end

-- a quest log button's arrows the other way round: its open button ◀ (Blizzard's "hide" art), its
-- close button ▶ ("show"); once each (kept here, not on Blizzard's frame)
local turned = setmetatable({}, { __mode = "k" })
TurnArrows = function(toggle)
	if not toggle or turned[toggle] or not toggle.OpenButton or not toggle.CloseButton then return end
	turned[toggle] = true
	local function Art(b, name)
		if b.SetNormalAtlas then
			b:SetNormalAtlas(name .. "-Up")
			b:SetPushedAtlas(name .. "-Down")
		end
	end
	Art(toggle.OpenButton, "QuestCollapse-Hide")
	Art(toggle.CloseButton, "QuestCollapse-Show")
end

local function ShowMaxLog(on)
	local log = Log()
	if not log or not Maximized() or InCombatLockdown() or on == log:IsShown() then return end
	log:SetShown(on)
	if map.UpdateSpacerFrameAnchoring then map:UpdateSpacerFrameAnchoring() end   -- (the canvas makes room for it)
end

-- the menu's Quest log button while the map is full screen
function mod.MaxQuestLog() return Maximized() and true or false end
function mod.ToggleMaxQuestLog()
	if InCombatLockdown() then
		ns:Print(L["The quest log can't be opened or closed in combat."])
		return
	end
	mod.db.maxQuestLog = not (Log() and Log():IsShown())
	ShowMaxLog(mod.db.maxQuestLog)
	if mod.maxLogToggle then mod.maxLogToggle:Refresh() end
end

-- A quest's details: Blizzard's are a fixed 502 high, anchored at the top, sized for its own
-- window (534 high), so a taller window leaves a gap under them. They reach the quest log's foot
-- instead (as far below the list as Blizzard's do in its window: 502 there), the text with them;
-- the parchment behind the text runs down to the rewards (Blizzard's 440 in its 502), cut from
-- its art as Blizzard cuts it, or stretched once it's taller than the art
local DETAILS_BELOW, TEXT_FOOT, PAPER_FOOT = 6, 29, 62
local function FitDetailsPaper(details)
	local bg = details.Bg
	local atlas = bg and bg.GetAtlas and bg:GetAtlas()
	local info = atlas and C_Texture and C_Texture.GetAtlasInfo and C_Texture.GetAtlasInfo(atlas)
	local w, h = details:GetWidth(), details:GetHeight()
	if not info or not info.width or info.width <= 0 or not w or not h or h <= PAPER_FOOT then return end
	local natural = info.height * w / info.width
	local want = h - PAPER_FOOT
	bg:SetWidth(w)
	bg:SetTexCoord(0, 1, 0, math.min(1, want / natural))
	bg:SetHeight(want)
end

local function StretchDetails()
	local quests = Log() and Log().QuestsFrame
	local details = quests and quests.DetailsFrame
	if not details or not details.ScrollFrame or details.omStretched then return end
	details.omStretched = true
	details:SetPoint("BOTTOMRIGHT", quests, "BOTTOMRIGHT", 0, -DETAILS_BELOW)
	details.ScrollFrame:SetPoint("BOTTOMLEFT", details, "BOTTOMLEFT", 5, TEXT_FOOT)
	-- (after Blizzard sizes it for its own height, each time the details show)
	details:HookScript("OnShow", FitDetailsPaper)
	details:HookScript("OnSizeChanged", FitDetailsPaper)
end

-- the quest log's scroll bars end this much higher, clear of the window's resize grip in the corner
local BAR_LIFT = 26
local function LiftBar(bar)
	if not bar or bar.omLifted or not bar.GetNumPoints then return end
	bar.omLifted = true
	local points = {}
	for i = 1, bar:GetNumPoints() do points[i] = { bar:GetPoint(i) } end
	bar:ClearAllPoints()
	for _, pt in ipairs(points) do
		local point, rel, relPoint, x, y = pt[1], pt[2], pt[3], pt[4], pt[5]
		if point:find("^BOTTOM") then y = (y or 0) + BAR_LIFT end
		bar:SetPoint(point, rel, relPoint, x, y)
	end
end

SetupQuestLog = function()
	local scroll = _G.QuestScrollFrame
	LiftBar(scroll and scroll.ScrollBar)
	LiftBar(_G.QuestMapDetailsScrollFrame and _G.QuestMapDetailsScrollFrame.ScrollBar)
	local bg = scroll and scroll.Background
	if bg and bg.SetPoint then bg:SetPoint("BOTTOMLEFT", scroll, "BOTTOMLEFT", 0, 0) end
	if not Log() then return end
	StretchDetails()
	-- Blizzard's collapse / expand button for it, in the view's bottom-right corner, hidden while
	-- full screen: a copy of it (its own template, so it looks and turns the same) there instead
	local toggle
	if map.GetCanvasContainer and pcall(function() toggle = CreateFrame("Frame", nil, map, "WorldMapSidePanelToggleTemplate") end) and toggle and toggle.Refresh then
		toggle:SetPoint("BOTTOMRIGHT", map:GetCanvasContainer(), "BOTTOMRIGHT", QUEST_TOGGLE_X, QUEST_TOGGLE_Y)
		toggle:SetFrameLevel(math.min(map.ScrollContainer:GetFrameLevel() + 9300, 9950))
		toggle.OnClick = function(self) mod.ToggleMaxQuestLog() self:Refresh() end   -- (its buttons call this)
		-- (open or not: the log OpenMap shows over the map, not Blizzard's side panel, which is never open here)
		toggle.Refresh = function(self)
			local open = Log() and Log():IsShown() or false
			self.OpenButton:SetShown(not open)
			self.CloseButton:SetShown(open)
		end
		toggle:Hide()
		mod.maxLogToggle = toggle
	end
	local function ShowToggle()
		if not toggle then return end
		toggle:SetShown(Maximized() and true or false)
		if toggle:IsShown() then toggle:Refresh() end
	end
	-- after Blizzard settles the map's state (opening, maximizing): put it back if it's wanted
	if map.SetDisplayState then
		hooksecurefunc(map, "SetDisplayState", function()
			if Maximized() and mod.db.maxQuestLog then ShowMaxLog(true) end
			ShowToggle()
		end)
	end
	if map.Maximize then hooksecurefunc(map, "Maximize", ShowToggle) end
	if map.Minimize then hooksecurefunc(map, "Minimize", ShowToggle) end
	local logRefitQueued = false
	local function FlushLogRefit()
		logRefitQueued = false
		if not Maximized() and not InCombatLockdown() and map:IsShown() and map.UpdateSpacerFrameAnchoring and not LaidByBlizzard() then
			-- (the window grown by the log's width, or back: beside the map, not over it)
			if not Apply() then
				UpdateSpacer()
				Refit()
			end
		end
	end
	local function OnLogToggle()
		if toggle and toggle:IsShown() then toggle:Refresh() end
		LayoutQuestCorner()
		if not Maximized() and not InCombatLockdown() and map:IsShown() and map.UpdateSpacerFrameAnchoring and not logRefitQueued then
			logRefitQueued = true
			C_Timer.After(0, FlushLogRefit)
		end
	end
	Log():HookScript("OnShow", OnLogToggle)
	Log():HookScript("OnHide", OnLogToggle)
	-- leaving full screen: hidden first (Blizzard only widens the window for a quest log it shows itself)
	local mm = map.BorderFrame and map.BorderFrame.MaximizeMinimizeFrame
	local minimize = mm and mm.MinimizeButton
	if minimize then minimize:HookScript("OnMouseDown", function() ShowMaxLog(false) end) end
	map:HookScript("OnHide", function() ShowMaxLog(false) end)
end

--------------------------------------------------------------------------------
-- The chat over the full-screen map (chatOverMap; a player's request: keep talking while the map is
-- open): the chat windows, their tabs and their buttons a strata over the map's while it's full screen,
-- and back as they were when it isn't. Only their strata (they're not protected: no taint)
--------------------------------------------------------------------------------

local STRATA = { "BACKGROUND", "LOW", "MEDIUM", "HIGH", "DIALOG", "FULLSCREEN", "FULLSCREEN_DIALOG", "TOOLTIP" }
local raised = {}               -- frame -> its own strata, while raised

local function ChatFrames()
	local list = {}
	local function add(f) if type(f) == "table" and f.SetFrameStrata then list[#list + 1] = f end end
	for i = 1, (NUM_CHAT_WINDOWS or 10) do
		add(_G["ChatFrame" .. i])
		add(_G["ChatFrame" .. i .. "Tab"])
		add(_G["ChatFrame" .. i .. "EditBox"])
	end
	for _, name in ipairs({ "GeneralDockManager", "ChatFrameMenuButton", "ChatFrameChannelButton", "QuickJoinToastButton",
		"ChatFrameToggleVoiceDeafenButton", "ChatFrameToggleVoiceMuteButton", "ChatAlertFrame" }) do
		add(_G[name])
	end
	return list
end

function mod.ChatOverMap()
	local want = map and mod.db.chatOverMap and map:IsShown() and Maximized()
	if want then
		local above = "FULLSCREEN_DIALOG"
		local own = map:GetFrameStrata()
		for i, s in ipairs(STRATA) do
			if s == own then above = STRATA[math.min(i + 1, #STRATA - 1)] end
		end
		for _, f in ipairs(ChatFrames()) do
			if not raised[f] then raised[f] = f:GetFrameStrata() end
			if f:GetFrameStrata() ~= above then f:SetFrameStrata(above) end
		end
	elseif next(raised) then
		for f, s in pairs(raised) do f:SetFrameStrata(s) end
		wipe(raised)
	end
end

function mod:WindowOptions(opts, get, set, off)
	local function moved() return off() or moveAny end   -- (Move Any's to size and place)
	opts.windowScale = { type = "range", name = L["Map size"], order = 25, min = MIN_SCALE, max = MAX_SCALE, step = 0.05, isPercent = true,
		get = get, set = function(info, v) set(info, v) Apply() end, disabled = moved,
		desc = L["Scales the whole windowed map. Drag either of its bottom corners to change its width and height, and its title bar to move it."] }
	opts.fullWidth = { type = "toggle", name = L["Full-screen map fills the width"], order = 27, get = get,
		set = function(info, v)
			set(info, v)
			if not map or not Maximized() then return end
			if map.UpdateMaximizedSize then map:UpdateMaximizedSize() else FillScreen() end   -- (off: Blizzard's size again on the next maximize)
		end, disabled = off,
		desc = L["When maximized, the map takes the screen's whole width instead of keeping Blizzard's shape with bars at the sides."] }
	opts.chatOverMap = { type = "toggle", name = L["Chat over the full-screen map"], order = 27.5, get = get,
		set = function(info, v) set(info, v) mod.ChatOverMap() end, disabled = off,
		desc = L["Keeps the chat windows on show over the map while it's full screen, to keep talking while you look."] }
	opts.lockWindow = { type = "toggle", name = L["Lock the map window"], order = 25.5, get = get,
		set = function(info, v) set(info, v) ShowMovers() end, disabled = function() return off() or classicMap end,
		desc = L["The windowed map's title bar and bottom corners no longer move or size it, so it isn't moved by accident. The size slider still scales it."] }
	opts.resetWindow = { type = "execute", name = L["Reset size and place"], order = 26, disabled = moved,
		func = function() mod:ResetWindow() end }
end
