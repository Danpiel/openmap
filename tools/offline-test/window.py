"""Map window, resize grips and quest-log layout in Lua 5.1; run with python -P tools/offline-test/window.py."""
from pathlib import Path
import unittest

from lupa.lua51 import LuaRuntime


ROOT = Path(__file__).resolve().parents[2] / "OpenMap"


# the stubbed client and window: Window.lua loaded on it, mod:SetupWindow not run yet
PRELUDE = '''
        local function noop() end
        events = {}
        ns = {
            L = setmetatable({}, { __index = function(_, k) return k end }),
            RegisterEvent = function(_, event, fn) events[event] = fn end,
            GetModule = function() return mod end,
            Safe = { Value = function(v) return v end, Finite = function(v) return v end },
        }
        inCombat = false
        function InCombatLockdown() return inCombat end
        function hooksecurefunc(t, k, fn)
            local orig = t[k]
            t[k] = function(...)
                local r = { orig(...) }
                fn(...)
                return unpack(r)
            end
        end
        cursorX, cursorY = 500, 300
        function GetCursorPosition() return cursorX, cursorY end
        function IsMouseButtonDown() return true end
        C_Timer = { After = function(_, fn) fn() end }
        UIParent = { GetWidth = function() return 1920 end, GetHeight = function() return 1080 end, GetEffectiveScale = function() return 1 end }

        local function makeFrame()
            local f = { scripts = {}, width = 100, height = 100, scale = 1, shown = true }
            function f:SetSize(w, h) self.width = w; self.height = h end
            function f:SetWidth(w) self.width = w end
            function f:SetHeight(h) self.height = h end
            function f:SetMovable() end
            function f:GetWidth() return self.width end
            function f:GetSize() return self.width, self.height end
            function f:GetHeight() return self.height end
            function f:GetEffectiveScale() return 1 end
            function f:GetScale() return self.scale end
            function f:SetScale(s) self.scale = s end
            function f:IsShown() return self.shown end
            function f:SetShown(v) self.shown = v and true or false end
            function f:Show() self.shown = true end
            function f:Hide() self.shown = false end
            function f:SetFrameLevel(v) self.level = v end
            function f:GetFrameLevel() return self.level or 1 end
            function f:SetFrameStrata(v) self.strata = v end
            function f:GetFrameStrata() return self.strata or "MEDIUM" end
            function f:SetPoint(...)
                self.point = { ... }
                local c = rawget(self, "calls")
                if c then table.insert(c, "SetPoint") end
            end
            function f:ClearAllPoints() self.point = {} end
            function f:GetPoint() return unpack(self.point or { "TOPLEFT", UIParent, "TOPLEFT", 100, -100 }) end
            function f:GetNumPoints() return self:GetPoint() and 1 or 0 end
            function f:GetLeft() return 100 end
            function f:GetRight() return self.right or 800 end
            function f:GetTop() return 800 end
            function f:GetBottom() return 300 end
            function f:SetClampedToScreen() end
            function f:SetHitRectInsets(...) self.hit = { ... } end
            function f:SetAlpha() end
            function f:SetNormalTexture() end
            function f:SetHighlightTexture() end
            function f:SetPushedTexture() end
            function f:GetNormalTexture() return { SetTexCoord = noop, SetVertexColor = noop, SetAllPoints = noop, SetBlendMode = noop, SetAlpha = noop } end
            function f:GetHighlightTexture() return { SetTexCoord = noop, SetVertexColor = noop, SetAllPoints = noop, SetBlendMode = noop, SetAlpha = noop } end
            function f:GetPushedTexture() return { SetTexCoord = noop, SetVertexColor = noop, SetAllPoints = noop, SetBlendMode = noop, SetAlpha = noop } end
            function f:SetText() end
            function f:SetNormalFontObject() end
            function f:SetClampRectInsets() local c = rawget(self, "calls"); if c then table.insert(c, "Clamp") end end
            function f:EnableMouse() end
            function f:RegisterForDrag() end
            function f:SetScript(k, v) self.scripts[k] = v end
            function f:HookScript(k, v)
                local prev = self.scripts[k]
                self.scripts[k] = function(...)
                    if prev then prev(...) end
                    v(...)
                end
            end
            function f:CreateTexture()
                return {
                    SetAllPoints = noop, SetSize = noop, SetPoint = noop,
                    SetTexture = noop, SetTexCoord = noop, SetAlpha = noop,
                }
            end
            return f
        end

        created = {}
        function CreateFrame()
            local f = makeFrame()
            table.insert(created, f)
            return f
        end
        function RightGrip()
            for _, f in ipairs(created) do
                if f.scripts.OnMouseDown and f.scripts.OnMouseUp then return f end
            end
        end

        testLog = makeFrame()
        testLog.width = 300
        testMap = makeFrame()
        testMap.calls = {}
        testMap.width, testMap.height = 700, 500
        testMap.questLogWidth = 300
        testMap.QuestLog = testLog
        testMap.ScrollContainer = {
            OnCanvasSizeChanged = function() table.insert(testMap.calls, "Refit") end,
            GetFrameLevel = function() return 1 end,
        }
        function SetUpQuestToggle()
            testCanvas = makeFrame()
            testToggle = makeFrame()
            testToggle.OpenButton, testToggle.CloseButton = makeFrame(), makeFrame()
            testToggle.OpenButton:SetFrameLevel(9200)
            testToggle.CloseButton:SetFrameLevel(9201)
            testMap.SidePanelToggle = testToggle
            testMap.overlayFrames = { testToggle }
            function testMap:GetCanvasContainer() return testCanvas end
            function testMap:RefreshOverlayFrames() end
        end
        function testMap:IsMaximized() return false end
        function testMap:UpdateSpacerFrameAnchoring() table.insert(self.calls, "Spacer") end

        mod = {
            defaults = {},
            db = { windowSize = { 900, 620 }, windowScale = 1 },
            ChatOverMap = noop,
            EndResize = noop,
            KeepPadCursor = function(fn, self) return fn(self) end,
            Skipped = function() return false end,
        }
        ns.WorldMap = mod
'''


def load_window():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(PRELUDE)
    source = (ROOT / 'Map/Window.lua').read_text(encoding='utf-8')
    lua.execute(source, 'OpenMap', lua.globals().ns)
    return lua


class WindowTests(unittest.TestCase):
    def test_spacer_anchoring_and_clamp_order(self):
        lua = load_window()
        apply_calls, log_calls, combat_calls, drag_calls, closed_width, open_width, saved_width = lua.execute('''
        mod:SetupWindow(testMap)
        testMap.calls = {}
        testMap.scripts.OnShow(testMap)
        local applyCalls = table.concat(testMap.calls, ",")

        -- Blizzard widens the window for the quest log before it shows it; Apply puts the map's own
        -- width back, then the log's width is added beside the map once the log is shown
        testLog:Hide()
        testMap.width, testMap.height = 900, 620
        testMap:SetWidth(702 + 300)                 -- (Blizzard's SetQuestLogPanelShown)
        local closedWidth = testMap.width
        testLog:Show()
        testLog.scripts.OnShow(testLog)             -- (the next frame's refit)
        local openWidth = testMap.width

        testMap.calls = {}
        testLog.scripts.OnShow(testLog)
        local logCalls = table.concat(testMap.calls, ",")

        testMap.calls = {}
        inCombat = true
        testLog.scripts.OnShow(testLog)
        local combatCalls = table.concat(testMap.calls, ",")
        inCombat = false

        local grip = RightGrip()
        testMap.calls = {}
        cursorX, cursorY = 500, 300
        grip.scripts.OnMouseDown(grip)
        cursorX, cursorY = 620, 220
        grip.scripts.OnUpdate(grip)
        grip.scripts.OnMouseUp(grip)
        local dragCalls = table.concat(testMap.calls, ",")

        -- (a drag with the log open saves the map's own width, the log's taken off)
        return applyCalls, logCalls, combatCalls, dragCalls, closedWidth, openWidth, mod.db.windowSize[1]
        ''')
        self.assertIn("Spacer,Refit", apply_calls)
        self.assertEqual("Spacer,Refit", log_calls)
        self.assertEqual("", combat_calls)
        self.assertIn("Clamp,SetPoint", drag_calls)
        self.assertTrue(drag_calls.endswith("Spacer,Refit"))
        self.assertEqual(900, closed_width)               # (the saved size, the log closed)
        self.assertEqual(1200, open_width)                # (the saved map's width, the log's 300 beside it)
        self.assertEqual(1020, saved_width)               # (the drag's total 1320 less the log's 300)

        # after /openmap reset (no place, size or scale saved), and in a battleground too: the corner still sizes
        # the window (test14's guard there made it inert; Report AFK's source was the Escape list, #472)
        for where in ("", 'function IsInInstance() return true, "pvp" end'):
            calls = lua.execute('''
            %s
            mod.db.window, mod.db.windowSize, mod.db.windowScale = false, false, 1
            local grip = RightGrip()
            testMap.calls = {}
            cursorX, cursorY = 500, 300
            grip.scripts.OnMouseDown(grip)
            cursorX, cursorY = 640, 200
            grip.scripts.OnUpdate(grip)
            grip.scripts.OnMouseUp(grip)
            IsInInstance = nil
            return table.concat(testMap.calls, ","), mod.db.windowSize and mod.db.windowSize[1] or 0
            ''' % where)
            self.assertIn("SetPoint", calls[0], where)
            self.assertGreater(calls[1], 0, where)                 # (the new size kept)

        # in a battleground or arena: Blizzard's window, laid out by Blizzard. Opening it, its quest log, a size or place
        # saved, the full-screen width: nothing from here (each left the map's scale or anchors OpenMap's, and Report AFK
        # from a group dot was blocked, #472). Outside, the saved size is put back again
        bg = lua.execute('''
        function IsInInstance() return true, "pvp" end
        mod.db.window, mod.db.windowSize, mod.db.fullWidth = { "TOPLEFT", "TOPLEFT", 40, -40 }, { 900, 620 }, true
        testMap.width, testMap.height = 700, 500
        testMap.calls = {}
        testMap.scripts.OnShow(testMap)
        testLog.scripts.OnShow(testLog)
        local windowed = table.concat(testMap.calls, ",")
        testMap.IsMaximized = function() return true end
        testMap.calls = {}
        testMap.scripts.OnShow(testMap)
        local maximized = table.concat(testMap.calls, ",") .. ":" .. testMap.width
        testMap.IsMaximized = function() return false end
        IsInInstance = nil
        testMap.calls = {}
        testMap.scripts.OnShow(testMap)
        return windowed, maximized, table.concat(testMap.calls, ","), testMap.width
        ''')
        self.assertEqual(bg[0], "")
        self.assertEqual(bg[1], ":700")
        self.assertIn("Spacer,Refit", bg[2])
        self.assertEqual(bg[3], 1200)                         # (the saved map's 900, the log's 300 beside it)

    def test_no_canvas_layout_inside_blizzards_own_sizing(self):
        # (Blizzard's quest log widening the window, SetQuestLogPanelShown's SetWidth: the size put back at once,
        # the canvas laid out a frame later. Laid out inside it, it could be at no width, and its zoom reset to
        # a scale of 0: "Scale must be > 0" 37 times, with OpenMap's taint, #647)
        lua = load_window()
        inside, after, size = lua.execute('''
        queued = {}
        C_Timer = { After = function(_, fn) table.insert(queued, fn) end }
        mod:SetupWindow(testMap)
        testMap.scripts.OnShow(testMap)
        for _, fn in ipairs(queued) do fn() end
        queued = {}
        testLog:Show()
        testMap.calls = {}
        testMap:SetWidth(702 + 300)                 -- (Blizzard's SetQuestLogPanelShown, the log shown)
        testMap:SetWidth(702 + 300)                 -- (again in the same frame: one layout still)
        local inside = table.concat(testMap.calls, ",")
        local size = testMap.width
        testMap.calls = {}
        local run = queued
        queued = {}
        for _, fn in ipairs(run) do fn() end
        return inside, table.concat(testMap.calls, ","), size
        ''')
        self.assertNotIn("Spacer", inside)
        self.assertNotIn("Refit", inside)
        self.assertEqual(1200, size)                          # (the size put back at once: the map's 900, the log's 300)
        self.assertEqual("Spacer,Refit", after)

    def test_right_grip_and_quest_toggle_share_the_corner(self):
        for move_any in (False, True):
            with self.subTest(move_any=move_any):
                lua = load_window()
                layout = lua.execute('''
                local moveAny = ...
                function IsAddOnLoaded(name) return name == "MoveAny" and moveAny end
                SetUpQuestToggle()
                testLog.shown = false
                mod:SetupWindow(testMap)
                local point, relative, relativePoint, x, y = testToggle:GetPoint(1)
                local grip = RightGrip()
                return point, relative == testCanvas, relativePoint, x, y,
                    grip:GetWidth(), grip:GetHeight(), table.concat(grip.hit, ","),
                    grip:GetFrameLevel() > testToggle.CloseButton:GetFrameLevel()
                ''', move_any)
                self.assertEqual(layout, ("BOTTOMRIGHT", True, "BOTTOMRIGHT", -2, 1, 20, 20, "4,-10,4,-10", True))

                # When the log widens the window past the canvas, the grip can cover more of its corner.
                far = lua.execute('''
                testCanvas.right = 700
                testLog.shown = true
                testMap:UpdateSpacerFrameAnchoring()
                local grip = RightGrip()
                return grip:GetWidth(), grip:GetHeight(), table.concat(grip.hit, ","), grip:GetFrameStrata()
                ''')
                self.assertEqual(far, (30, 30, "-10,-10,-10,-10", "HIGH"))

    def test_corner_layout_skips_pvp_and_waits_for_combat_to_end(self):
        lua = load_window()
        lua.execute('''
        SetUpQuestToggle()
        testCanvas.right = 700
        mod:SetupWindow(testMap)
        testCanvas.right = 800
        ''')
        for instance in ("pvp", "arena"):
            with self.subTest(instance=instance):
                layout = lua.execute('''
                local instance = ...
                function IsInInstance() return true, instance end
                testToggle:SetPoint("TOPLEFT", UIParent, "TOPLEFT", 0, 0)
                testMap:RefreshOverlayFrames()
                local grip = RightGrip()
                return (testToggle:GetPoint(1)), grip:GetWidth(), table.concat(grip.hit, ",")
                ''', instance)
                self.assertEqual(layout, ("TOPLEFT", 30, "-10,-10,-10,-10"))

        layout = lua.execute('''
        IsInInstance = nil
        inCombat = true
        testMap:RefreshOverlayFrames()
        local grip = RightGrip()
        local combatPoint, combatWidth = testToggle:GetPoint(1), grip:GetWidth()
        inCombat = false
        events.PLAYER_REGEN_ENABLED()
        local point, relative, relativePoint, x, y = testToggle:GetPoint(1)
        return combatPoint, combatWidth, point, relative == testCanvas, relativePoint, x, y,
            grip:GetWidth(), table.concat(grip.hit, ",")
        ''')
        self.assertEqual(layout, ("TOPLEFT", 30, "BOTTOMRIGHT", True, "BOTTOMRIGHT", -2, 1, 20, "4,-10,4,-10"))



    def test_not_clamped_until_moved_or_sized(self):
        # (the clamp is OpenMap's change to Blizzard's window: made at login, every opening read OpenMap's taint on its
        # anchor and Report AFK from a group dot was blocked in battlegrounds, #472. test19's log: with a place or size
        # saved it was still clamped at login, and blocked. Only once you move or size it, never in a battleground)
        src = (ROOT / 'Map/Window.lua').read_text(encoding='utf-8')
        setup = src[src.index("function mod:SetupWindow("):]
        self.assertNotIn("\t\tmap:SetClampedToScreen(true)\n", setup)
        self.assertNotIn("then ClampOn() end", setup)
        self.assertEqual(src.count("ClampOn()"), 2 + 1)      # (the grip's, the title bar's; and its own definition's name)
        on = src[src.index("local function ClampOn()"):]
        self.assertIn("InPvP()", on[:on.index("\nend")])


class MoverTests(unittest.TestCase):
    def test_move_any_and_blizzmove_own_the_window(self):
        # (BlizzMove, like Move Any, places and scales the window: OpenMap stands aside for either, #452,
        # BlizzMove only where it has the map window)
        src = (ROOT / 'Map/Window.lua').read_text(encoding='utf-8')
        part = src[src.index("local function MoveAnyOn()"):]
        part = part[:part.index("\nend\n") + 5]
        lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute('on = {} C_AddOns = { IsAddOnLoaded = function(name) return on[name] or false end }\n'
                    + part.replace("local function MoveAnyOn", "function MoveAnyOn", 1))
        self.assertFalse(lua.eval('MoveAnyOn()'))
        lua.execute('on = { MoveAny = true }')
        self.assertTrue(lua.eval('MoveAnyOn()'))
        lua.execute('on = { BlizzMove = true }')
        self.assertFalse(lua.eval('MoveAnyOn()'))      # (no API to ask: OpenMap's own drag stays)
        # (BlizzMove's API: stood aside for only while it has the map window, so the window always has a drag)
        lua.execute('frames, disabled = { WorldMapFrame = "WorldMapFrame" }, false\n'
                    'BlizzMoveAPI = { GetRegisteredFrames = function(self, addOn) assert(self == BlizzMoveAPI and addOn == nil) return frames end,\n'
                    '  IsFrameDisabled = function(self, addOn, name) assert(self == BlizzMoveAPI and name == "WorldMapFrame") return disabled end }')
        self.assertTrue(lua.eval('MoveAnyOn()'))
        lua.execute('disabled = true')
        self.assertFalse(lua.eval('MoveAnyOn()'))      # (turned off in its options)
        lua.execute('disabled, frames = false, { CharacterFrame = "CharacterFrame" }')
        self.assertFalse(lua.eval('MoveAnyOn()'))      # (not in its list for this build)
        lua.execute('BlizzMoveAPI.GetRegisteredFrames = function() error("boom") end')
        self.assertFalse(lua.eval('MoveAnyOn()'))
        lua.execute('on = { BlizzMove = true, MoveAny = true }')
        self.assertTrue(lua.eval('MoveAnyOn()'))


class BisectTests(unittest.TestCase):
    def test_left_out_only_in_the_version_it_was_set_in(self):
        # (/openmap bisect, for the test builds: a new version starts with everything on, the parts a test left out
        # forgotten, so nobody plays on with half of OpenMap off)
        src = (ROOT / 'Map/WorldMap.lua').read_text(encoding='utf-8')
        part = src[src.index("mod.BISECT = "):src.index("local function Timed(")]
        lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute('printed = {} ns = { version = "v1", Print = function(_, m) printed[#printed + 1] = m end } mod = { db = {} }')
        lua.execute(part)
        lua.execute('mod:Bisect("Window Battlegrounds")')
        self.assertTrue(lua.eval('mod.Skipped("Window")'))
        self.assertFalse(lua.eval('mod.Skipped("Nav")'))
        lua.execute('ns.version = "v2"')
        self.assertFalse(lua.eval('mod.Skipped("Window")'))
        self.assertIsNone(lua.eval('mod.db.bisect'))
        lua.execute('mod:Bisect("Nav")')
        self.assertTrue(lua.eval('mod.Skipped("Nav")'))
        self.assertFalse(lua.eval('mod.Skipped("Battlegrounds")'))
        lua.execute('mod:Bisect("none")')
        self.assertIsNone(lua.eval('mod.db.bisect'))
        self.assertIsNone(lua.eval('mod.db.bisectVersion'))

    def test_held_window_is_left_to_its_holder(self):
        lua = load_window()
        held_scale, grip_width, released_scale, held_flag, released_flag = lua.execute('''
        UIParent.GetEffectiveScale = function() return 1 end
        mod.db.window = { "TOPLEFT", "TOPLEFT", 100, -100 }
        mod:SetupWindow(testMap)
        mod.HoldWindow("Dock", true)
        local heldFlag = mod.WindowHeld()
        -- another addon docks it: OpenMap leaves its scale alone
        testMap:SetScale(0.5)
        local heldScale = testMap:GetScale()
        -- the corner grips don't size a held window
        local grip
        for _, f in ipairs(created) do
            if f.scripts.OnMouseDown and f.scripts.OnMouseUp then grip = f break end
        end
        local w = testMap:GetWidth()
        cursorX, cursorY = 500, 300
        grip.scripts.OnMouseDown(grip)
        cursorX, cursorY = 620, 220
        grip.scripts.OnUpdate(grip)
        grip.scripts.OnMouseUp(grip)
        local gripWidth = testMap:GetWidth() - w
        -- let go: back to the saved scale
        mod.HoldWindow("Dock", false)
        return heldScale, gripWidth, testMap:GetScale(), heldFlag, mod.WindowHeld()
        ''')
        self.assertEqual(0.5, held_scale)
        self.assertEqual(0, grip_width)
        self.assertEqual(1, released_scale)
        self.assertTrue(held_flag)
        self.assertFalse(released_flag)

    def test_locked_window_hides_title_bar_and_grips(self):
        # (an addon of the player's centres the map, and a stray drag of the title bar moved it, #554)
        lua = load_window()
        shown_off, shown_on, shown_after, shown_reopened = lua.execute('''
        mod.db.lockWindow = false
        mod:SetupWindow(testMap)
        local opts = {}
        mod:WindowOptions(opts, function(info) return mod.db[info[#info]] end,
            function(info, v) mod.db[info[#info]] = v end, function() return false end)
        local movers = {}
        for _, f in ipairs(created) do
            if (f.scripts.OnDragStart) or (f.scripts.OnMouseDown and f.scripts.OnMouseUp) then movers[#movers + 1] = f end
        end
        local function Shown()
            local n = 0
            for _, f in ipairs(movers) do if f:IsShown() then n = n + 1 end end
            return n
        end
        local off = Shown()
        opts.lockWindow.set({ "lockWindow" }, true)
        local on = Shown()
        -- reopened locked: they stay hidden
        testMap.scripts.OnShow(testMap)
        local reopened = Shown()
        opts.lockWindow.set({ "lockWindow" }, false)
        return off, on, Shown(), reopened
        ''')
        self.assertEqual(3, shown_off)        # (the title bar and both corners' grips)
        self.assertEqual(0, shown_on)
        self.assertEqual(0, shown_reopened)
        self.assertEqual(3, shown_after)


if __name__ == "__main__":
    unittest.main()
