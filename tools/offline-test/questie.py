"""Questie's icons found in both its shapes (Map/Extras.lua's QuestieModule, PinSpec, SetUpAllPins):
python -P tools/offline-test/questie.py

Questie up to 12.7 brings its HereBeDragons pins as a LibStub library, "HereBeDragonsQuestie-Pins-2.0",
with the template "HereBeDragonsPinsTemplateQuestie"; 12.8 and later as one of its own modules
(QuestieLoader's HBDPins, not in LibStub) with a template of its own (pins.worldmapPinTemplate).
OpenMap must take over Questie's icons either way, or they don't show on the stitched map (#18).
(Taking them over, on the map, needs the game: the stub has no world map.)
"""
from pathlib import Path
import re
import unittest

from lupa.lua51 import LuaRuntime

ROOT = Path(__file__).resolve().parents[2]
SRC = (ROOT / "OpenMap" / "Map" / "Extras.lua").read_text(encoding="utf-8")


def part(pattern):
    m = re.search(pattern, SRC, re.S)
    assert m, pattern
    return m.group(0)


class Questie(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            mod = {}
            set_up = {}                         -- name -> { lib, its spec }
            function SetUpPins(name, lib) set_up[name] = { lib, PinSpec(name, lib) } return "done" end
            function Tell(name) end
            OPEN_TRIES, pending = 3, {}
        """)
        code = "\n".join([
            part(r"\nlocal PIN_LIBS = \{.*?\n\}\n"),
            part(r"\nlocal DEFAULT_TEMPLATE = [^\n]*\n"),
            part(r"\nlocal QUESTIE_MODULE = .*?\nmod\.QUESTIE_MODULE = QUESTIE_MODULE\n"),
            part(r"\nlocal function PinSpec\(name, pins\).*?\nend\n").replace("local function PinSpec(", "function PinSpec("),
            part(r"\nlocal function SetUpAllPins\(opening\).*?\nend\n"),
        ])
        self.lua.execute(code + "\nSetUpAll = SetUpAllPins\n")

    def libstub(self, libs):
        self.lua.execute("""
            LibStub = setmetatable({ libs = %s }, { __call = function(self, n) return self.libs[n] end })
            function LibStub:IterateLibraries() return pairs(self.libs) end
        """ % libs)

    def test_old_questie_in_libstub(self):
        self.libstub("{ ['HereBeDragonsQuestie-Pins-2.0'] = { worldmapProvider = {} } }")
        self.lua.execute("QuestieLoader = { _modules = {} }")
        self.lua.execute("SetUpAll()")
        self.assertEqual(self.lua.eval("set_up['HereBeDragonsQuestie-Pins-2.0'][2].template"), "HereBeDragonsPinsTemplateQuestie")
        self.assertTrue(self.lua.eval("set_up['HereBeDragonsQuestie-Pins-2.0'][2].questie"))
        self.assertIsNone(self.lua.eval("QuestieLoader._modules.HBDPins"), "an older Questie given a module it hasn't")
        self.assertIsNone(self.lua.eval("set_up[mod.QUESTIE_MODULE]"))

    def test_questie_12_8_module(self):
        self.libstub("{ ['HereBeDragons-Pins-2.0'] = { worldmapProvider = {} } }")   # (another addon's)
        self.lua.execute("""QuestieLoader = { _modules = { HBDPins = { worldmapProvider = {},
            worldmapPinTemplate = 'HereBeDragonsPins-Questie-WorldMapPin' } } }""")
        self.lua.execute("SetUpAll()")
        self.assertTrue(self.lua.eval("set_up[mod.QUESTIE_MODULE] ~= nil"), "Questie 12.8's module not taken over")
        self.assertTrue(self.lua.eval("set_up[mod.QUESTIE_MODULE][1] == QuestieLoader._modules.HBDPins"))
        self.assertEqual(self.lua.eval("set_up[mod.QUESTIE_MODULE][2].template"), "HereBeDragonsPins-Questie-WorldMapPin")
        self.assertTrue(self.lua.eval("set_up[mod.QUESTIE_MODULE][2].questie"))
        self.assertEqual(self.lua.eval("set_up['HereBeDragons-Pins-2.0'][2].template"), "HereBeDragonsPinsTemplate")

    def test_module_without_libstub(self):
        self.lua.execute("LibStub = nil")
        self.lua.execute("QuestieLoader = { _modules = { HBDPins = { worldmapProvider = {} } } }")
        self.lua.execute("SetUpAll()")
        self.assertEqual(self.lua.eval("set_up[mod.QUESTIE_MODULE][2].template"), "HereBeDragonsPins-Questie-WorldMapPin")

    def test_no_questie(self):
        self.libstub("{}")
        self.lua.execute("QuestieLoader = nil")
        self.lua.execute("SetUpAll()")
        self.assertIsNone(self.lua.eval("next(set_up)"))
        self.assertIsNone(self.lua.eval("mod.QuestieModule()"))

    def test_padview_reads_the_module_too(self):
        src = (ROOT / "OpenMap" / "Map" / "PadView.lua").read_text(encoding="utf-8")
        self.assertIn("mod.QuestieModule", src)
        self.assertIn("name == mod.QUESTIE_MODULE", src)


class FadeWhileZooming(unittest.TestCase):
    """"Fade icons while zooming" off from v0.8.6 (Extras.lua's default), for saves made before too, once
    (WorldMap.lua's Migrate: each save has the old default written in); turned on again, it stays on"""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        src = (ROOT / "OpenMap" / "Map" / "WorldMap.lua").read_text(encoding="utf-8")
        m = re.search(r"\nfunction mod\.Migrate\(db\).*?\nend\n", src, re.S)
        self.assertIsNotNone(m, "Migrate in WorldMap.lua")
        self.lua.execute("mod = {}\n" + m.group(0))

    def test_default_off(self):
        self.assertIn("d.zoomHidePins = false", SRC)

    def test_old_save_turned_off_once(self):
        self.lua.execute("""
            db = { zoomHidePins = true }
            mod.Migrate(db)
            assert(db.zoomHidePins == false and db.zoomHidePinsOff == true)
            db.zoomHidePins = true                          -- (turned on again in the menu)
            mod.Migrate(db)
            assert(db.zoomHidePins == true)
        """)


class QuestieLiftedOnOpen(unittest.TestCase):
    """Questie's icons placed before the map's art was built (at login) are lifted over it when the map
    opens (Extras.lua's LiftQuestie, #194): Questie 12.8 doesn't redraw them on a map opened on the same zone"""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        code = "\n".join([
            part(r"\nlocal QUESTIE_BASE = [^\n]*\n"),
            part(r"\nlocal ICONS_ABOVE = [^\n]*\n"),
            part(r"\nlocal function Lift\(icon, questie\).*?\nend\n"),
            part(r"\nlocal function LiftQuestie\(\).*?\nend\n"),
        ])
        self.lua.execute("""
            S = {}
            mod = {}
            stitched, shown = true, true
            function mod.IsStitched() return stitched end
            local function Frame(level)
                local f = { level = level, fixed = true }
                function f:GetFrameLevel() return self.level end
                function f:SetFrameLevel(l) self.level = l end
                function f:SetFixedFrameLevel(on) self.fixed = on end
                function f:GetParent() return self.parent end
                return f
            end
            pins = {}
            for i = 1, 3 do
                local pin = Frame(100)
                local icon = Frame(2016 + i)
                icon.parent, pin.icon = pin, icon
                pins[i] = pin
            end
                        map = { IsShown = function() return shown end,
                EnumeratePinsByTemplate = function(_, t) local i = 0 return function() i = i + 1 return pins[i] end end }
            pins[3].icon.isManualIcon = true                 -- (a townsfolk icon)
            questie = { pins = {}, template = "HereBeDragonsPins-Questie-WorldMapPin" }
        """ + code + "\nLiftAll = LiftQuestie\n")

    def test_lifted_once_the_art_is_there(self):
        self.lua.execute("LiftAll()")                       # (no art yet: left as they are)
        self.assertEqual(self.lua.eval("pins[1].icon.level"), 2017)
        self.lua.execute("S.artTop, S.iconLevel = 2083, 2091 LiftAll()")
        self.assertEqual(self.lua.eval("pins[1].icon.level"), 2017 - 2015 + 2091 + 5 + 1)   # (a quest icon: over every set of OpenMap's icons, #92 #393)
        self.assertEqual(self.lua.eval("pins[3].icon.level"), 2019 - 2015 + 2083 + 1)   # (a townsfolk icon: over the art)
        self.lua.execute("LiftAll()")                       # (again: already over, unchanged)
        self.assertEqual(self.lua.eval("pins[1].icon.level"), 2017 - 2015 + 2091 + 5 + 1)

    def test_a_quest_icon_set_below_questies_base_still_over_every_openmap_icon(self):
        # (a "?" Questie drew from under QUESTIE_BASE was lifted under OpenMap's townsfolk)
        self.lua.execute("pins[1].icon.level = 2003 S.artTop, S.iconLevel = 2083, 2091 LiftAll()")
        self.assertEqual(self.lua.eval("pins[1].icon.level"), 2091 + 5 + 1)
        self.assertGreater(self.lua.eval("pins[2].icon.level"), self.lua.eval("pins[1].icon.level"))   # (order kept above the base)

    def test_not_while_the_map_isnt_stitched_or_shown(self):
        self.lua.execute("S.artTop, S.iconLevel = 2083, 2091 stitched = false LiftAll()")
        self.assertEqual(self.lua.eval("pins[1].icon.level"), 2017)
        self.lua.execute("stitched, shown = true, false LiftAll()")
        self.assertEqual(self.lua.eval("pins[1].icon.level"), 2017)



class IconLayers(unittest.TestCase):
    """OpenMap's townsfolk are its lowest icons (with the route lines): under quests' icons (OpenMap's, and Questie's
    lifted over ICONS_ABOVE), pins, dungeons, flight masters, your group's dots and your arrow"""

    def test_townsfolk_lowest(self):
        root = Path(__file__).resolve().parents[2] / "OpenMap" / "Map"
        levels = {}
        for f in root.glob("*.lua"):
            for key, level in re.findall(r'S\.PinSet\("([a-z_]+)"[^,)]*,\s*[^,)]+,\s*(\d+)\)', f.read_text(encoding="utf-8")):
                levels[key] = int(level)
        tf = re.search(r'S\.PinSet\("tf_" \.\. k\.key, k\.zoom, (\d+)\)', (root / "Townsfolk.lua").read_text(encoding="utf-8"))
        self.assertIsNotNone(tf)
        tf = int(tf.group(1))
        for key in ("quests", "questoffers", "userpins", "group", "flight", "waypoint", "ping", "friends"):
            self.assertLess(tf, levels[key], key)
        above = int(re.search(r"local ICONS_ABOVE = (\d+)", SRC).group(1))
        self.assertLess(tf, above + 1)                       # (Questie's quest icons: from ICONS_ABOVE + 1 up)
        # your arrow and Blizzard's group dots: thousands of levels over the view, over every icon (WorldMap.lua)
        player = int(re.search(r"local PLAYER_ABOVE = (\d+)", (root / "WorldMap.lua").read_text(encoding="utf-8")).group(1))
        self.assertGreater(player, 1000)


class PlacedOverFrames(unittest.TestCase):
    """A library's refresh that runs long (Extras.lua's PLACE_MS): the icons OpenMap adds beyond the map's
    edge and off the view are placed over the next frames, LATE_MS a frame, not all in the one that opened
    the map (#433: "script ran too long" with Questie's hundreds). Those on the map itself, or on the view,
    are placed at once"""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        code = "\n".join([
            part(r"\nlocal SHOW_CURRENT = [^\n]*\n"),
            part(r"\nlocal SHOW_CONTINENT = [^\n]*\n"),
            part(r"\nlocal NEAR = [^\n]*\n"),
            part(r"\nlocal PLACE_MS = [^\n]*\n"),
            part(r"\nlocal LATE_MS = [^\n]*\n"),
            part(r"\nlocal function OnView\(wu, wv\).*?\nend\n"),
            part(r"\nlocal function SetUpPins\(name, pins\).*?\nend\n"),
        ])
        self.lua.execute("""
            clock, mapID, shown = 0, 1429, true          -- debugprofilestop's ms; each icon handled costs 1
            function debugprofilestop() return clock end
            frames = {}
            function CreateFrame()
                local f = { shown = true, scripts = {} }
                function f:Show() self.shown = true end
                function f:Hide() self.shown = false end
                function f:SetScript(s, fn) self.scripts[s] = fn end
                frames[#frames + 1] = f
                return f
            end
            function NextFrame()                         -- (one frame: each shown frame's OnUpdate)
                for _, f in ipairs(frames) do if f.shown and f.scripts.OnUpdate then f.scripts.OnUpdate(f) end end
            end
            onShow = {}
            map = { IsShown = function() return shown end, HookScript = function(_, s, fn) onShow[#onShow + 1] = fn end }
            function OpenMap() shown = true for _, fn in ipairs(onShow) do fn() end end
            acquired = {}                                -- icon -> times placed
            canvas = { GetMapID = function() return mapID end }
            function canvas:AcquirePin(template, icon, x, y)
                clock = clock + 1
                acquired[icon] = (acquired[icon] or 0) + 1
                icon.parent = { icon = icon, SetPosition = function() end }
            end
            mod = { IsStitched = function() return true end, TimeAfter = function(_, fn, ...) return fn(...) end,
                FromWorld = function(_, u, v) return u, v end }
            half = 0.5                                   -- the view: this zone's map, and this far round its middle
            function mod.PinView() return 0.5, 0.5, half, half end
            S = { WORLD = 947, Rect = function() return 0, 1, 0, 1 end }
            C_Map = { GetMapInfo = function() return { mapType = 3 } end }
            Enum = { UIMapType = { Continent = 2 } }
            function PinSpec() return { questie = true } end
            function NoteAdds() return {} end
            function PoolTemplate() return "pins" end
            function HookQuestieOrder() end
            function LiftQuestie() end
            function Lift() end
            function InView() return true end
            pinTemplates, questie = {}, { placed = 0, ours = 0, moved = 0 }
            -- the library: 2 icons on this zone's map, 20 on the next one's (beyond its right edge); its own
            -- HandlePin places none of them (as HereBeDragons does on the stitched map, #10)
            icons, inside, outside = {}, {}, {}
            local function Icon(x)
                local icon = { GetParent = function(self) return self.parent end }
                icons[icon] = { uiMapID = 1430, mapX = x, mapY = 0.5, worldMapShowFlag = 2 }
                return icon
            end
            for i = 1, 2 do inside[i] = Icon(0.5) end
            for i = 1, 20 do outside[i] = Icon(1.2) end
            lib = { worldmapPins = icons, worldmapProvider = { GetMap = function() return canvas end } }
            function lib.worldmapProvider:HandlePin(icon, data) clock = clock + 1 end
            function lib.worldmapProvider:RefreshAllData()
                for _, icon in ipairs(inside) do self:HandlePin(icon, icons[icon]) end
                for _, icon in ipairs(outside) do self:HandlePin(icon, icons[icon]) end
            end
            function Placed(list) local n = 0 for _, icon in ipairs(list) do n = n + (acquired[icon] or 0) end return n end
        """ + code + "\nSetUp, LATE = SetUpPins, LATE_MS\n")
        self.assertEqual(self.lua.eval("SetUp('Questie', lib)"), "done")   # (with the map open: refreshed already)
        self.lua.execute("lateFrame = frames[1]")

    def test_on_the_map_at_once_beyond_its_edge_over_frames(self):
        self.assertEqual(self.lua.eval("Placed(inside)"), 2)
        now = self.lua.eval("Placed(outside)")
        self.assertGreater(now, 0, "the refresh's first ms: placed at once")
        self.assertLess(now, 20, "a refresh past PLACE_MS still placed every icon at once")
        for _ in range(20):
            self.lua.execute("NextFrame()")
        self.assertEqual(self.lua.eval("Placed(outside)"), 20, "each icon placed once, in the end")
        self.assertFalse(self.lua.eval("lateFrame.shown"), "nothing left: the frame stops")

    def test_on_the_view_at_once(self):
        self.lua.execute("""
            half, acquired = 1, {}                       -- (zoomed out: the next zone's icons on the view)
            for icon in pairs(icons) do icon.parent = nil end
            lib.worldmapProvider:RefreshAllData()
        """)
        self.assertEqual(self.lua.eval("Placed(outside)"), 20, "an icon on the view made to wait (it would blink)")

    def test_a_few_a_frame(self):
        before = self.lua.eval("Placed(outside)")
        self.lua.execute("NextFrame()")
        step = self.lua.eval("Placed(outside)") - before
        self.assertGreater(step, 0)
        self.assertLessEqual(step, self.lua.eval("LATE") + 1)

    def test_kept_while_the_map_is_closed(self):
        before = self.lua.eval("Placed(outside)")
        self.lua.execute("shown = false NextFrame() NextFrame()")
        self.assertEqual(self.lua.eval("Placed(outside)"), before)
        self.lua.execute("OpenMap()")                   # (the same zone: no refresh, the waiting ones go on)
        for _ in range(20):
            self.lua.execute("NextFrame()")
        self.assertEqual(self.lua.eval("Placed(outside)"), 20)

    def test_not_on_another_map_or_once_the_library_dropped_it(self):
        self.lua.execute("icons[outside[20]] = nil mapID = 1430")
        for _ in range(20):
            self.lua.execute("NextFrame()")
        self.assertEqual(self.lua.eval("acquired[outside[20]]"), None)
        self.lua.execute("mapID = 1429")
        self.assertLess(self.lua.eval("Placed(outside)"), 20, "placed on a map it wasn't for")

    def test_handled_again_while_waiting_placed_once(self):
        self.lua.execute("lib.worldmapProvider:RefreshAllData()")   # (a second refresh, icons still waiting)
        for _ in range(40):
            self.lua.execute("NextFrame()")
        for i in range(1, 21):
            self.assertEqual(self.lua.eval("acquired[outside[%d]] or 0" % i), 1)
        self.assertEqual(self.lua.eval("lateFrame.shown"), False)


if __name__ == "__main__":
    unittest.main()
