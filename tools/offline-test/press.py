"""Map click and drag handling, including provider priority (#524) and group dots (#472):
python -P tools/offline-test/press.py."""
from pathlib import Path
import re
import unittest

from lupa.lua51 import LuaRuntime


SOURCE = (Path(__file__).resolve().parents[2] / 'OpenMap/Map/WorldMap.lua').read_text(encoding='utf-8')


class PressTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            cx, cy = 100, 100
            sc = { mouseButtonInfo = { LeftButton = { down = false } } }
            function sc:GetCursorPosition() return cx, cy end
            follow = { held = false }          -- (follow mode's state, WorldMap.lua: not following here)
            function StopFollowing() end
            function IsMouseButtonDown() return false end
            function Down() sc.mouseButtonInfo.LeftButton.down = true PressDown(nil, 'LeftButton') end
            function MoveTo(x, y) cx, cy = x, y PressTrack() end
        """)
        helpers = SOURCE[SOURCE.index('local press = {'):SOURCE.index('local function OnCanvasClick(')]
        self.lua.execute(helpers + '\n_G.PressDown, _G.PressTrack, _G.WasDrag = PressDown, PressTrack, WasDrag\n')

    def check(self, code):
        self.lua.execute(code)

    def test_still_press_is_a_click(self):
        self.check("Down() MoveTo(101, 102) assert(not WasDrag())")

    def test_drag_out_and_back_is_not_a_click(self):
        self.check("Down() MoveTo(160, 100) MoveTo(101, 100) assert(WasDrag(), 'a drag back to the start counted as a click')")

    def test_next_press_starts_fresh(self):
        self.check("Down() MoveTo(160, 100) sc.mouseButtonInfo.LeftButton.down = false Down() assert(not WasDrag())")

    def test_right_button_leaves_left_press_alone(self):
        self.check("Down() MoveTo(160, 100) PressDown(nil, 'RightButton') assert(WasDrag())")

    def test_no_tracking_after_release(self):
        self.check("Down() sc.mouseButtonInfo.LeftButton.down = false MoveTo(300, 300) assert(not WasDrag())")


class CtrlClickTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            ctrl, shift = false, false
            function IsControlKeyDown() return ctrl end
            function IsShiftKeyDown() return shift end
            active, dropped, glided = true, 0, 0
            own = { on = false }     -- (OwnView.lua's view in a fight: off)
            follow = { held = false }          -- (follow mode's state, WorldMap.lua: not following here)
            function StopFollowing() end
            function IsMouseButtonDown() return false end
            mod = { db = {}, DropWaypoint = function() dropped = dropped + 1 end,
                CursorWorld = function() return 0.5, 0.5 end }
            sc = { mouseButtonInfo = { LeftButton = { down = false } } }
            cursorX = 0
            function sc:GetCursorPosition() return cursorX, 0 end
            WORLD = 947
            S = { ChainAt = function() return { WORLD, 1 } end, Rect = function() return 0, 1, 0, 1 end }
            function View() return 0, 0, 1 end
            function Stitchable() return true end
            function FitZoom() return 2 end
            function GlideTo() glided = glided + 1 end
            ns, tinsert = { Safe = { Value = function(v) return v end } }, table.insert
            -- Blizzard's map: its group dots (GroupMembersPin), with the units under the cursor
            dotUnits, mapID = {}, 1415
            local dots = { IsShown = function() return true end,
                GetMouseOverUnits = function() return unpack(dotUnits) end }
            map = { GetMapID = function() return mapID end }
            function map:EnumeratePinsByTemplate(t)
                local done = t ~= 'GroupMembersPinTemplate'
                return function() if not done then done = true return dots end end
            end
            ns.Client = "Forever"
            function mod.Skipped() return false end
            local handlers = {}
            function map:AddCanvasClickHandler(handler, priority)
                handlers[#handlers + 1] = { run = handler, priority = priority or 0 }
            end
            function map:RemoveCanvasClickHandler(handler)
                for i = #handlers, 1, -1 do if handlers[i].run == handler then table.remove(handlers, i) end end
            end
            -- (the order the handlers are called in: whose code runs first)
            function Ran(button)
                table.sort(handlers, function(a, b) return a.priority > b.priority end)
                local list = {}
                for _, h in ipairs(handlers) do list[#list + 1] = h.priority end
                return list
            end
            instance, events = nil, {}
            function IsInInstance() if instance then return true, instance end return false, "none" end
            ns.RegisterEvent = function(owner, event, fn) events[event] = fn return true end
            nativeArmed, nativeWaypoints, reports = false, 0, 0
            map.overlayFrames = { {
                ActiveTexture = { IsShown = function() return nativeArmed end },
                SetActive = function(_, on) nativeArmed = on end,
            } }
            -- The native waypoint provider consumes the click when armed or when Ctrl is down.
            map:AddCanvasClickHandler(function()
                if not ctrl and not nativeArmed then return false end
                nativeWaypoints = nativeWaypoints + 1
                return true
            end, 90)
            map:AddCanvasClickHandler(function(_, button)
                if button ~= "RightButton" or #dotUnits == 0 then return false end
                reports = reports + 1
                return true
            end)
            function CanvasClick(button)
                table.sort(handlers, function(a, b) return a.priority > b.priority end)
                for _, handler in ipairs(handlers) do
                    if handler.run(map, button) then return true end
                end
            end
        """)
        chunk = SOURCE[SOURCE.index("-- Blizzard's map-pin button (#324)"):SOURCE.index('-- our icons: a press')]
        registration = re.search(r'\n\tif not mod\.Skipped\("Click"\) then\n.*?\n\tend\n', SOURCE, re.S).group()
        self.lua.execute(chunk + '\n_G.OnCanvasClick = OnCanvasClick\n_G.DisarmBlizzardPin = pinBtn.Disarm\n'
                         + '\n_G.PressDown, _G.PressTrack = PressDown, PressTrack\n'
                         + '\nfunction RegisterClicks()\n' + registration + 'end\n')

    def check(self, code):
        self.lua.execute(code)

    def test_ctrl_click_drops_a_pin_by_default(self):
        self.check("ctrl = true assert(OnCanvasClick(true, 'LeftButton') == true) assert(dropped == 1 and glided == 0)")

    def test_ctrl_click_precedes_blizzards_waypoint_only_when_enabled(self):
        self.check("""
            RegisterClicks()
            ctrl = true
            assert(CanvasClick('LeftButton'))
            assert(dropped == 1 and nativeWaypoints == 0 and glided == 0)
            mod.db.ctrlClickPin = false
            assert(CanvasClick('LeftButton'))
            assert(dropped == 1 and nativeWaypoints == 1 and glided == 0)
        """)

    def test_both_pin_buttons_place_openmap_pins(self):
        self.check("""
            RegisterClicks()
            mod.db.ctrlClickPin = false
            nativeArmed = true
            assert(CanvasClick('LeftButton'))
            assert(dropped == 1 and nativeWaypoints == 0 and not nativeArmed)
            local armed = true
            function mod.PinMode() return armed end
            function mod.SetPinMode(on) armed = on end
            assert(CanvasClick('LeftButton'))
            assert(dropped == 2 and nativeWaypoints == 0 and not armed)
        """)

    def test_ctrl_drag_back_to_start_does_not_place_either_kind_of_pin(self):
        self.check("""
            RegisterClicks()
            ctrl, sc.mouseButtonInfo.LeftButton.down = true, true
            PressDown(nil, 'LeftButton')
            cursorX = 50
            PressTrack()
            cursorX = 0
            assert(CanvasClick('LeftButton'))
            assert(dropped == 0 and nativeWaypoints == 0 and glided == 0)
        """)

    def test_group_dot_right_click_reaches_blizzards_handler(self):
        self.check("""
            RegisterClicks()
            dotUnits = { 'raid7' }
            assert(CanvasClick('RightButton'))
            assert(reports == 1 and dropped == 0 and glided == 0)
        """)

    def test_battleground_right_click_runs_no_openmap_code_first(self):
        # (#595: in Alterac Valley a right-click on a player's dot, then Report, was blocked: OpenMap's pin drop,
        # priority 100, ran ahead of Blizzard's handlers, and the menu they opened ran as OpenMap's)
        self.check("""
            instance = "pvp"
            RegisterClicks()
            for _, p in ipairs(Ran()) do assert(p <= 90, "an OpenMap handler before Blizzard's in a battleground") end
            dotUnits = { 'raid7' }
            assert(CanvasClick('RightButton'))
            assert(reports == 1 and dropped == 0 and glided == 0)
            -- (out again: Ctrl-click drops OpenMap's pin, ahead of Forever's waypoint)
            instance = nil
            events.PLAYER_ENTERING_WORLD()
            ctrl, dotUnits = true, {}
            assert(CanvasClick('LeftButton'))
            assert(dropped == 1 and nativeWaypoints == 0)
            -- (and into an arena: off again, once)
            instance = "arena"
            events.ZONE_CHANGED_NEW_AREA()
            events.ZONE_CHANGED_NEW_AREA()
            local n = 0
            for _, p in ipairs(Ran()) do if p == 100 then n = n + 1 end end
            assert(n == 0)
            instance = nil
            events.PLAYER_ENTERING_WORLD()
            events.PLAYER_ENTERING_WORLD()
            n = 0
            for _, p in ipairs(Ran()) do if p == 100 then n = n + 1 end end
            assert(n == 1, "the pin drop registered " .. n .. " times")
        """)

    def test_forever_override_leaves_native_maps_to_blizzard(self):
        self.check("""
            RegisterClicks()
            ctrl, active = true, false
            assert(CanvasClick('LeftButton'))
            active, mod.instanceWorldHidden = true, true
            assert(CanvasClick('LeftButton'))
            assert(dropped == 0 and nativeWaypoints == 2)
        """)

    def test_retail_keeps_blizzards_click_priority(self):
        self.check("""
            ns.Client = "Retail"
            RegisterClicks()
            ctrl = true
            assert(CanvasClick('LeftButton'))
            assert(dropped == 0 and nativeWaypoints == 1)
        """)

    def test_ctrl_click_passes_on_when_turned_off(self):
        self.check("ctrl = true mod.db.ctrlClickPin = false "
                   "assert(OnCanvasClick(true, 'LeftButton') == false, 'the Ctrl-click was kept from other addons') "
                   "assert(dropped == 0 and glided == 0)")

    def test_ctrl_click_in_a_fight_sets_blizzards_waypoint(self):
        # (the own view: Blizzard's canvas under it never gets the click, the waypoint is set from OpenMap's code)
        self.check("ctrl = true mod.db.ctrlClickPin = false own.on = true set = 0 "
                   "mod.OwnViewWaypoint = function() set = set + 1 return true end "
                   "assert(OnCanvasClick(true, 'LeftButton') == true) assert(set == 1 and dropped == 0 and glided == 0)")

    def test_plain_click_still_zooms_when_turned_off(self):
        self.check("mod.db.ctrlClickPin = false assert(OnCanvasClick(true, 'LeftButton') == true) assert(glided == 1)")

    def test_right_click_zooms_out_by_default(self):
        self.check("assert(OnCanvasClick(true, 'RightButton') == true) assert(glided == 1)")

    def test_right_click_passes_on_when_turned_off(self):
        # (#117: Questie's objectives take right-clicks)
        self.check("mod.db.rightClickOut = false "
                   "assert(OnCanvasClick(true, 'RightButton') == false, 'the right-click was kept from other addons') "
                   "assert(glided == 0)")

    def test_right_click_on_a_group_dot_is_blizzards(self):
        # (#472: its Report AFK menu, and its own way up the map; your own arrow under the cursor isn't a group dot)
        self.check("dotUnits = { 'player' } assert(OnCanvasClick(true, 'RightButton') == true) assert(glided == 1)")
        self.check("dotUnits = { 'player', 'raid7' } "
                   "assert(OnCanvasClick(true, 'RightButton') == false, 'a right-click on a group dot was kept from Blizzard') "
                   "assert(glided == 1)")
        # (a left click there is still OpenMap's)
        self.check("assert(OnCanvasClick(true, 'LeftButton') == true) assert(glided == 2)")

    def test_right_click_on_the_battleground_you_are_in_is_blizzards(self):
        self.check("""
            mapID = 1459
            function mod.InsideBattleground(id) return id == 1459 end
            assert(OnCanvasClick(true, 'RightButton') == false, 'a right-click on the map of your battleground was kept')
            assert(glided == 0)
            mapID = 1415
            assert(OnCanvasClick(true, 'RightButton') == true)
        """)

    def test_right_click_handler_writes_nothing_of_blizzards(self):
        self.check("""
            dotUnits = { 'party1' }
            local before = {}
            for k, v in pairs(map) do before[k] = v end
            setmetatable(map, { __newindex = function(_, k) error('wrote map.' .. tostring(k)) end })
            OnCanvasClick(true, 'RightButton')
            for k, v in pairs(map) do assert(before[k] == v, k) end
        """)

    def test_registered_after_blizzards_handlers(self):
        # (Blizzard's group dots' Report AFK handler is priority 0, called highest first: OpenMap's after it, #472)
        found = re.findall(r'map:AddCanvasClickHandler\(OnCanvasClick, (-?\d+)\)', SOURCE)
        self.assertEqual(len(found), 1)
        self.assertLess(int(found[0]), 0)

    def test_controller_b_still_steps_out_when_turned_off(self):
        self.check("mod.db.rightClickOut = false assert(OnCanvasClick(nil, 'RightButton') == true) assert(glided == 1)")
    def test_blizzard_pin_button_drops_and_disarms(self):
        self.check("""
            local armed = true
            local pinBtn = {
                ActiveTexture = { IsShown = function() return armed end },
                SetActive = function(_, on) armed = on and true or false end,
            }
            map = { overlayFrames = { pinBtn } }
            assert(OnCanvasClick(true, 'LeftButton') == true)
            assert(dropped == 1 and glided == 0 and armed == false)
        """)

    def test_blizzard_pin_button_defers_disarm_in_combat(self):
        self.check("""
            local combat = true
            function InCombatLockdown() return combat end
            local armed, setCalls = true, 0
            local pinBtn = {
                ActiveTexture = { IsShown = function() return armed end },
                SetActive = function(_, on) setCalls = setCalls + 1; armed = on and true or false end,
            }
            map = { overlayFrames = { pinBtn } }
            assert(OnCanvasClick(true, 'LeftButton') == true)
            assert(dropped == 1 and setCalls == 0 and armed == true)
            combat = false
            DisarmBlizzardPin()
            assert(setCalls == 1 and armed == false)
        """)

    def test_blizzard_pin_button_respects_game_rule(self):
        self.check("""
            Enum = { GameRule = { WorldMapTrackingPinDisabled = 42 } }
            C_GameRules = { IsGameRuleActive = function(r) return r == 42 end }
            local armed = true
            local pinBtn = {
                ActiveTexture = { IsShown = function() return armed end },
                SetActive = function(_, on) armed = on and true or false end,
            }
            map = { overlayFrames = { pinBtn } }
            assert(OnCanvasClick(true, 'LeftButton') == true)
            assert(dropped == 0 and glided == 1 and armed == true)
        """)


if __name__ == '__main__':
    unittest.main()
