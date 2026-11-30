"""The map opening lays the icon sets out once (#293): python -P tools/offline-test/opening.py.

As the map opens Blizzard resets its view to the whole world (its ResetZoom), and OpenMap's view follows from
the reset's hook. Each scale change had OpenMap lay every set of icons out (ApplyZoom): for the whole world,
then for the view, every pin set hidden and shown again (protella's measurement: the opening 384 ms, 45 once
laid out once). Blizzard's own change now waits a frame, and is dropped when OpenMap's view follows it.
Run here: WorldMap.lua's handler and SetView's lines round it, in Lua 5.1.
"""
from pathlib import Path
import re
import unittest

from lupa.lua51 import LuaRuntime


WORLDMAP = (Path(__file__).resolve().parents[2] / "OpenMap" / "Map" / "WorldMap.lua").read_text(encoding="utf-8")


class OpeningTests(unittest.TestCase):
    def setUp(self):
        handler = re.search(r'(dp\.OnCanvasScaleChanged = Ours\("scale changed", function\(\)\n.*?\n\tend\))', WORLDMAP, re.S)
        self.assertIsNotNone(handler, "the scale handler")
        sv = re.search(r"\nlocal function SetView\(scale, x, y\)\n(.*?)\nend\n", WORLDMAP, re.S).group(1)
        self.assertIn("viewSetting = true\n\tmap:OnCanvasScaleChanged()\n\tviewSetting, scaleWaiting = false, false", sv)
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            laid, fight, active = 0, false, true
            viewSetting, scaleWaiting = false, false
            timers = {}
            C_Timer = { After = function(_, fn) timers[#timers + 1] = fn end }
            function RunTimers() local t = timers timers = {} for _, fn in ipairs(t) do fn() end end
            function InCombatLockdown() return fight end
            function ApplyZoom() laid = laid + 1 end
            function Ours(_, fn) return fn end
            dp = {}
            map = { OnCanvasScaleChanged = function() dp.OnCanvasScaleChanged() end }
            -- (SetView's lines round Blizzard's call, as WorldMap.lua has them)
            function SetView()
                viewSetting = true
                map:OnCanvasScaleChanged()
                viewSetting, scaleWaiting = false, false
            end
        """ + handler.group(1))

    def test_an_opening_lays_out_once(self):
        # (Blizzard's reset to the whole world, OpenMap's view from its hook, then the next frame)
        self.lua.execute("map:OnCanvasScaleChanged() SetView() RunTimers()")
        self.assertEqual(self.lua.eval("laid"), 1)

    def test_blizzards_change_alone_laid_out_a_frame_later(self):
        self.lua.execute("map:OnCanvasScaleChanged()")
        self.assertEqual(self.lua.eval("laid"), 0)
        self.lua.execute("map:OnCanvasScaleChanged() RunTimers()")
        self.assertEqual(self.lua.eval("laid"), 1)

    def test_in_combat_at_once(self):
        self.lua.execute("fight = true map:OnCanvasScaleChanged()")
        self.assertEqual(self.lua.eval("laid"), 1)


class ReopenViewTests(unittest.TestCase):
    def setUp(self):
        start = WORLDMAP.index("function mod:OnMapHidden()")
        end = WORLDMAP.index("\n-- a map is about to show", start)
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(Path(__file__).with_name("stub.lua").read_text(encoding="utf-8"))
        self.lua.execute("""
            mod = {}
            own = { on = false }
            active, shown = true, false
            live = { .4, .6, 12 }
            current = { .5, .5, 1 }  -- the canvas has reset as it closes
            map = {
                IsShown = function() return shown end,
                GetMapID = function() return 1429 end,
            }
            function View() return unpack(current) end
            function mod.RememberView(...) saved = { ... } end
            function mod.SavedView(mapID, onlySaved)
                assert(onlySaved and (mapID == nil or mapID == 1429))
                return .5, .5, saved[3]
            end
            function mod.ShowNow(...) current = { ... } end
            local anim, reopenTimer
            local QuestMapFrame
        """ + WORLDMAP[start:end])

    def test_close_saves_the_last_drawn_zoom_after_the_canvas_resets(self):
        self.lua.execute("""
            mod:OnMapHidden()
            assert(saved[1] == .4 and saved[2] == .6 and saved[3] == 12)
        """)

    def test_rapid_close_cancels_restore_and_keeps_the_previous_zoom(self):
        self.lua.execute("""
            mod:OnMapHidden()
            shown = true
            mod:OnMapShown()
            live = { .5, .5, 1 }  -- a temporary opening view
            shown = false
            mod:OnMapHidden()
            assert(TIMERS[1]:IsCancelled())
            assert(saved[3] == 12)

            shown = true
            mod:OnMapShown()
            RunTimers(.016)
            assert(current[3] == 12 and rawget(_G, "live") == nil)
        """)

    def test_close_in_combat_saves_the_independent_view(self):
        self.lua.execute("""
            own.on = true
            current = { .2, .7, 16 }
            mod:OnMapHidden()
            assert(saved[1] == .2 and saved[2] == .7 and saved[3] == 16)
        """)


class ResetViewTests(unittest.TestCase):
    def setUp(self):
        start = WORLDMAP.index("local function ResetView(self)")
        end = WORLDMAP.index("\n-- the window's corner dragged", start)
        self.lua = LuaRuntime()
        self.lua.execute("""
            live = { .4, .6, 12, 800, 600, mapID = 1429 }
            map = { IsShown = function() return true end }
            sc = {
                GetWidth = function() return 800 end,
                GetHeight = function() return 600 end,
            }
            mod, S = {}, { ArtSize = function() return 1000, 800 end }
            function GetTime() return 1 end
            function View() return .5, .5, 1 end
            function LeastZoom() return 1 end
            function MaxZoomAt() return 48 end
            function Clamp(value, minimum, maximum)
                return math.max(minimum, math.min(maximum, value))
            end
            function ShowWorld(...) restored = { ... } end
            function SetView(...) fitted = { ... } end
        """ + WORLDMAP[start:end] + "\nreset = ResetView")

    def test_same_map_refresh_keeps_the_drawn_view(self):
        self.lua.execute("""
            sc.mapID = 1429
            reset(sc)
            assert(restored[1] == .4 and restored[2] == .6 and restored[3] == 12)
            assert(fitted == nil)
        """)

    def test_different_map_opens_at_its_fit(self):
        self.lua.execute("""
            sc.mapID = 1436
            reset(sc)
            assert(restored == nil)
            assert(fitted[1] == .75 and fitted[2] == .5 and fitted[3] == .5)
        """)


if __name__ == "__main__":
    unittest.main()
