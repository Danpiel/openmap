"""The map opening lays the icon sets out once (#293): python -P tools/offline-test/opening.py.

As the map opens Blizzard resets its view to the whole world (its ResetZoom), and OpenMap's view follows from
the reset's hook. Each scale change had OpenMap lay every set of icons out (ApplyZoom): for the whole world,
then for the view, every pin set hidden and shown again (protella's measurement: the opening 384 ms, 45 once
laid out once). Blizzard's own change now waits a frame, and is dropped when OpenMap's view follows it.
Run here: WorldMap.lua's handler and SetView's lines round it, in Lua 5.1.
Also checks the zone highlight layer as the host and the game's highlight pins change (#560, #475).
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


class HighlightTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            active = true
            mod = { db = { hoverHighlight = false } }
            ns = { Safe = { Call = function(fn, ...) return fn(...) end } }
            WORLD = 947
            local template = "MapHighlightPinTemplate"
            local pins = {}
            local function Region()
                return {
                    shown = false,
                    Show = function(self) self.shown = true end,
                    Hide = function(self) self.shown = false end,
                }
            end
            map = { GetMapID = function() return 1415 end }
            function map:AcquirePin(kind)
                local pin = { artwork = true, HighlightTexture = Region(), PulseTexture = Region() }
                function pin:IsDrawLayerEnabled(layer) assert(layer == "ARTWORK") return self.artwork end
                function pin:DisableDrawLayer(layer) assert(layer == "ARTWORK") self.artwork = false end
                function pin:EnableDrawLayer(layer) assert(layer == "ARTWORK") self.artwork = true end
                function pin:Refresh() self.HighlightTexture:Show() end
                function pin:MouseLeave()
                    self.HighlightTexture:Hide()
                    self.PulseTexture:Show()
                end
                function pin:GlowVisible()
                    return self.artwork and (self.HighlightTexture.shown or self.PulseTexture.shown)
                end
                if kind == template then pins[#pins + 1] = pin end
                return pin
            end
            function map:EnumeratePinsByTemplate(kind)
                local i = 0
                return function()
                    i = i + 1
                    if kind == template then return pins[i] end
                end
            end
            function hooksecurefunc(owner, key, hook)
                local original = owner[key]
                owner[key] = function(...)
                    local result = original(...)
                    hook(...)
                    return result
                end
            end
            function Acquire() return map:AcquirePin(template) end
        """)
        code = WORLDMAP[WORLDMAP.index("local ZONE_HIGHLIGHT"):WORLDMAP.index("-- wheel: a step")]
        self.lua.execute(code + '\n_G.SetupHighlight = SetupHighlight')

    def test_option_applies_to_hover_glow_and_pulse(self):
        self.lua.execute("""
            local pin = Acquire()
            mod.db.hoverHighlight = true
            SetupHighlight()
            pin:Refresh()
            assert(pin:GlowVisible())

            mod.db.hoverHighlight = false
            mod.RefreshZoneHighlight()
            assert(not pin:GlowVisible(), "glow remained visible after turning off the option")
            pin:Refresh()
            assert(not pin:GlowVisible(), "native refresh brought back the glow")
            pin:MouseLeave()
            assert(not pin:GlowVisible(), "native mouse leave brought back the pulse")

            mod.db.hoverHighlight = true
            mod.RefreshZoneHighlight()
            pin:Refresh()
            assert(pin:GlowVisible(), "turning the option back on did not restore the layer")
        """)

    def test_late_acquisition_and_leaving_the_stitched_map(self):
        self.lua.execute("""
            SetupHighlight()
            local pin = Acquire()
            pin:Refresh()
            assert(not pin:GlowVisible(), "a highlight pin acquired after setup was visible")
            local other = map:AcquirePin("OtherPinTemplate")
            other:Refresh()
            assert(other:GlowVisible())

            active = false
            mod.RefreshZoneHighlight()
            assert(pin:GlowVisible(), "the native map did not get its highlight back")
            mod.instanceWorldHidden = true
            mod.RefreshZoneHighlight()
            assert(not pin:GlowVisible(), "the highlight showed over an instance overlay")
            mod.instanceWorldHidden = false
            mod.RefreshZoneHighlight()
            assert(pin:GlowVisible())
        """)

    def test_an_existing_disabled_layer_is_preserved(self):
        self.lua.execute("""
            local pin = Acquire()
            pin:DisableDrawLayer("ARTWORK")
            SetupHighlight()
            mod.db.hoverHighlight = true
            mod.RefreshZoneHighlight()
            assert(not pin:IsDrawLayerEnabled("ARTWORK"))
        """)


if __name__ == "__main__":
    unittest.main()
