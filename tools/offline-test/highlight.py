"""The hover highlight on the stitched map (WorldMap.lua's HighlightZone and RefreshZoneHighlight): the zone's glow kept
with the cursor still, not Blizzard's continent glow put up again each frame (#507); none with the option off,
whatever map is underneath (#475, #501); the zone's glow on the map underneath when it's kept (#412):
python -P tools/offline-test/highlight.py.
Run here: that part of WorldMap.lua in Lua 5.1, with Blizzard's highlight pin stubbed (its Refresh, as the game's,
puts up the glow of the host map's child under the cursor every frame)."""
from pathlib import Path
import re
import unittest

from lupa.lua51 import LuaRuntime


WORLDMAP = (Path(__file__).resolve().parents[2] / "OpenMap" / "Map" / "WorldMap.lua").read_text(encoding="utf-8")


class HighlightTests(unittest.TestCase):
    def setUp(self):
        m = re.search(r"\nlocal ZONE_HIGHLIGHT = .*?\nfunction mod\.RefreshZoneHighlight\(\)\n.*?\nend\n", WORLDMAP, re.S)
        self.assertIsNotNone(m, "the highlight's code")
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(r"""
            WORLD, KALIMDOR, DUROTAR = 947, 1414, 1411
            Enum = { UIMapType = { Continent = 2, Zone = 3 } }
            active, hostID, zoom, scale = true, WORLD, 3, 1
            cu, cv = 0.85, 0.5                  -- the cursor, on the world
            rects = { [WORLD] = { 0, 1, 0, 1 }, [KALIMDOR] = { 0.5, 1, 0, 1 }, [DUROTAR] = { 0.8, 0.9, 0.4, 0.5 } }
            looks = 0
            S = { WORLD = WORLD,
                Rect = function(id) local r = rects[id] if r then return r[1], r[2], r[3], r[4] end end,
                ChainAt = function(u, v) if u >= 0.5 then return { KALIMDOR, DUROTAR } end return {} end }
            C_Map = {
                GetMapInfo = function(id) return { mapType = id == KALIMDOR and 2 or 3 } end,
                -- Durotar's glow on Kalimdor: the right half of its map
                GetMapHighlightInfoAtPosition = function(id, x, y)
                    looks = looks + 1
                    if id == KALIMDOR and x >= 0.5 then return 5000, nil, 0.8, 0.7, 0.5, 1, 0.5, 0 end
                end }
            function FromWorld(id, u, v) local l, r, t, b = S.Rect(id) return (u - l) / (r - l), (v - t) / (b - t) end
            mod = { enabled = true, db = { hoverHighlight = true, autoSwitch = true } }
            function mod.CursorWorld() if active then return cu, cv, 0.001, 0.001 end end
            sc = { GetCanvasScale = function() return scale end }
            function View() return 0.5, 0.5, zoom end

            tex = { shown = false }
            function tex:Hide() self.shown = false end
            function tex:Show() self.shown = true end
            function tex:SetAtlas(a) self.atlas, self.file = a, nil end
            function tex:SetTexture(f) self.file, self.atlas = f, nil end
            function tex:SetTexCoord() end
            function tex:ClearAllPoints() self.x, self.y = nil, nil end
            function tex:SetSize(w, h) self.w, self.h = w, h end
            function tex:SetPoint(_, x, y) self.x, self.y = x, y end
            -- Blizzard's pin: its Refresh shows the host map's child under the cursor (on the world, a continent;
            -- on a zone, a city)
            pin = { HighlightTexture = tex }
            function pin:GetWidth() return 1000 end
            function pin:GetHeight() return 500 end
            function pin:Refresh()
                tex:SetAtlas(hostID == WORLD and "continent" or "city") tex:ClearAllPoints() tex:Show()
            end
            map = { GetMapID = function() return hostID end,
                EnumeratePinsByTemplate = function() local done return function() if not done then done = true return pin end end end }
            function hooksecurefunc(t, k, f) local o = t[k] t[k] = function(...) o(...) f(...) end end
            ns = { Safe = { Call = function(f, ...) if f then return f(...) end end } }
        """ + m.group(0)
            .replace("local function HighlightZone", "function HighlightZone", 1) + "\nHookHighlight = mod.RefreshZoneHighlight\nHookHighlight()")

    def frame(self):
        self.lua.execute("pin:Refresh()")
        return self.lua.eval("tex")

    def test_the_zones_glow_on_the_world(self):
        t = self.frame()
        self.assertTrue(t.shown)
        self.assertEqual(t.file, 5000)
        # (Kalimdor's right half, on the world: x 0.75 .. 1, the whole height)
        self.assertEqual((t.x, t.y, t.w, t.h), (750, 0, 250, 500))

    def test_cursor_still_the_zones_glow_kept(self):
        self.frame()
        for _ in range(3):
            t = self.frame()                # (Blizzard's Refresh put the continent's glow back first)
            self.assertTrue(t.shown)
            self.assertEqual(t.file, 5000, "the continent's glow left up: the map flickers (#507)")
            self.assertIsNone(t.atlas)
            self.assertEqual((t.x, t.y, t.w, t.h), (750, 0, 250, 500))
        self.assertEqual(self.lua.eval("looks"), 1, "looked up again with the cursor still")

    def test_cursor_still_no_zone_stays_hidden(self):
        self.lua.execute("cu = 0.6")        # (Kalimdor's west half: no zone's glow there)
        self.frame()
        self.assertFalse(self.frame().shown, "the continent's glow left up with no zone under the cursor")

    def test_moved_looked_up_again(self):
        self.frame()
        self.lua.execute("cu = 0.6")
        self.assertFalse(self.frame().shown)
        self.lua.execute("cu = 0.85 scale = 2")
        self.assertTrue(self.frame().shown)
        self.assertEqual(self.lua.eval("looks"), 3)

    def test_off_none(self):
        self.lua.execute("mod.db.hoverHighlight = false")
        self.assertFalse(self.frame().shown)
        self.lua.execute("hostID = DUROTAR")
        self.assertFalse(self.frame().shown)

    def test_off_none_on_a_map_not_stitched(self):
        # (the map underneath not OpenMap's, or not yet: Blizzard's city glow still put away, #475 #501)
        self.lua.execute("mod.db.hoverHighlight = false active = false hostID = DUROTAR")
        self.assertFalse(self.frame().shown, "the glow shows with the option off")

    def test_openmap_off_blizzards_glow_left(self):
        self.lua.execute("mod.db.hoverHighlight = false mod.enabled = false active = false")
        t = self.frame()
        self.assertTrue(t.shown)
        self.assertEqual(t.atlas, "continent")

    def test_following_on_a_zone_blizzards_glow(self):
        # (the map underneath follows the view: on a zone, Blizzard's glow of its own children, as before)
        self.lua.execute("hostID = DUROTAR")
        self.assertEqual(self.frame().atlas, "city")

    def test_map_underneath_kept_the_zones_glow_on_it(self):
        # ("Load the zone in view" off: the map underneath stays the zone it opened on, #412)
        self.lua.execute("mod.db.autoSwitch = false hostID = DUROTAR")
        t = self.frame()
        self.assertTrue(t.shown, "no highlight with Load the zone in view off")
        self.assertEqual(t.file, 5000)
        # (the same place on the world, in Durotar's space: x 0.8 .. 0.9, y 0.4 .. 0.5 across the pin)
        for got, want in zip((t.x, t.y, t.w, t.h), (-500, 2000, 2500, 5000)):
            self.assertAlmostEqual(got, want, 6)
        self.lua.execute("hostID = WORLD")
        self.assertAlmostEqual(self.frame().x, 750, 6)      # (the host changed: placed again)


if __name__ == "__main__":
    unittest.main()
