"""NeedRoll alongside OpenMap, read from their source: python -P tools/offline-test/needroll.py.

NeedRoll draws its world map markers (dungeon quest givers, books, portals: a click opens the quest in NeedRoll),
the dice that picks what they show and its own pin on layers of its own over Blizzard's canvas, 30 and 50 levels
up: under the stitched art. Compat.lua lifts them over the art and OpenMap's icons in NeedRoll's own order, leaves
its dungeon map alone, waits out combat and gives NeedRoll its levels back as the stitched map goes. A dungeon's
entrance Shift-clicked opens that dungeon in NeedRoll (Dungeons.lua), and the menu has NeedRoll's window
(Panel.lua). The map opened in a dungeon is left to NeedRoll only where its map of it is up; else OpenMap's
opens (Dungeons.lua). The real thing needs the game: docs/testing.md.
"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2] / "OpenMap"
COMPAT = (ROOT / "Map" / "Compat.lua").read_text(encoding="utf-8")
DUNGEONS = (ROOT / "Map" / "Dungeons.lua").read_text(encoding="utf-8")
PANEL = (ROOT / "Map" / "Panel.lua").read_text(encoding="utf-8")

CANVAS = 2000     # Blizzard's canvas's level (NeedRoll's layers: 30 and 50 over it)
ART_TOP = 2090    # S.artTop
ICON_LEVEL = 2100 # S.iconLevel: OpenMap's icons reach 5 over it


def chunk(src, pattern):
    m = re.search(pattern, src, re.S)
    assert m, pattern
    return m.group(0)


STUBS = """
    fight, stitched, queued, placed = false, true, {}, 0
    function InCombatLockdown() return fight end
    C_Timer = { After = function(_, fn) queued[#queued + 1] = fn end }
    function RunQueued() local q = queued queued = {} for _, fn in ipairs(q) do fn() end end
    S = { artTop = %d, iconLevel = %d }
    mod = { PlaceMapButton = function() placed = placed + 1 end }
    -- a frame: its level and its children
    function Frame(level, parent)
        local f = { level = level, kids = {}, shown = true }
        function f:GetFrameLevel() return self.level end
        function f:SetFrameLevel(l) self.level = l end
        function f:GetChildren() return unpack(self.kids) end
        function f:IsShown() return self.shown end
        if parent then parent.kids[#parent.kids + 1] = f end
        return f
    end
    sc = Frame(%d)
    map = { ScrollContainer = sc }
    function Stitched() return stitched end
    -- NeedRoll's layers as it makes them (UI/WorldMapOverlay.lua's LayOnGameMap): the layer, its clip, its canvas
    function Layer(up)
        local l = Frame(%d + up, sc)
        l.clip = Frame(l.level + 1, l)
        l.canvas = Frame(l.level + 2, l.clip)
        return l
    end
    markers = Layer(30)
    markers.markerPool, markers.anchors = {}, {}
    markers.modeButton = Frame(%d + 34, markers)
    giver = Frame(markers.canvas.level + 1, markers.canvas)
    pin = Layer(50)
    pin.pin = Frame(pin.canvas.level + 1, pin.canvas)
    overlay = Layer(1)
    overlay.pane, overlay.pins = {}, {}
""" % (ART_TOP, ICON_LEVEL, CANVAS, CANVAS, CANVAS)


class LiftTests(unittest.TestCase):
    def setUp(self):
        from lupa.lua51 import LuaRuntime
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        block = chunk(COMPAT, r"\nlocal ICONS_ABOVE = 5\b.*?\nfunction mod\.CornerFrames\(\)\n.*?\nend\n")
        self.lua.execute(STUBS + block + "\nLift, Lower, Queue = LiftNeedRoll, LowerNeedRoll, QueueNeedRoll\n")

    def level(self, expr):
        return self.lua.eval(expr + ":GetFrameLevel()")

    def test_lifted_over_the_art_and_icons_in_needrolls_order(self):
        self.lua.execute("Queue() Queue() RunQueued()")      # (looked for once, on the next frame)
        top = ICON_LEVEL + 5
        self.assertEqual(self.level("markers"), top + 1)
        self.assertEqual(self.level("markers.clip"), top + 2)
        self.assertEqual(self.level("markers.canvas"), top + 3)
        self.assertEqual(self.level("giver"), top + 4)
        self.assertEqual(self.level("markers.modeButton"), top + 5)
        self.assertEqual(self.level("pin"), top + 6)      # (its pin over the markers, as NeedRoll has it)
        self.assertEqual(self.level("pin.pin"), top + 9)
        self.assertEqual(self.lua.eval("placed"), 1)    # (the OpenMap button's row placed past the dice)

    def test_its_dungeon_map_left_alone(self):
        self.lua.execute("Lift()")
        self.assertEqual(self.level("overlay"), CANVAS + 1)
        self.assertEqual(self.level("overlay.canvas"), CANVAS + 3)

    def test_markers_made_later_follow(self):
        self.lua.execute("Lift() later = Frame(markers.canvas:GetFrameLevel() + 1, markers.canvas)")
        self.assertGreater(self.level("later"), ART_TOP)

    def test_waits_out_combat_and_stays_off_other_maps(self):
        self.lua.execute("fight = true Lift()")
        self.assertEqual(self.level("markers"), CANVAS + 30)
        self.lua.execute("fight, stitched = false, false Lift()")
        self.assertEqual(self.level("markers"), CANVAS + 30)

    def test_given_back_as_the_stitched_map_goes(self):
        self.lua.execute("Lift() stitched = false Lower()")
        self.assertEqual(self.level("markers"), CANVAS + 30)
        self.assertEqual(self.level("giver"), CANVAS + 33)
        self.assertEqual(self.level("markers.modeButton"), CANVAS + 34)
        self.assertEqual(self.level("pin"), CANVAS + 50)
        self.lua.execute("stitched = true Lift()")       # (and lifted again with it)
        self.assertEqual(self.level("markers"), ICON_LEVEL + 6)

    def test_lowered_in_a_fight_waits(self):
        self.lua.execute("Lift() fight, stitched = true, false Lower()")
        self.assertEqual(self.level("markers"), ICON_LEVEL + 6)
        self.lua.execute("fight = false Lower()")
        self.assertEqual(self.level("markers"), CANVAS + 30)

    def test_the_dice_is_a_corner_frame(self):
        self.lua.execute("Lift() corner = mod.CornerFrames()")
        self.assertEqual(self.lua.eval("#corner"), 1)
        self.assertTrue(self.lua.eval("corner[1] == markers.modeButton"))


class WiringTests(unittest.TestCase):
    def test_lifted_whenever_the_others_are(self):
        setup = chunk(COMPAT, r"\nfunction mod:SetupCompat\(worldMap\)\n.*?\nend\n")
        self.assertIn('loaded("NeedRoll")', setup)
        self.assertIn("QueueNeedRoll()", setup)
        hold = chunk(COMPAT, r"\nlocal function HoldAll\(\)\n.*?\nend\n")
        self.assertIn("LiftNeedRoll()", hold)
        release = chunk(COMPAT, r"\nlocal function Release\(\)\n.*?\nend\n")
        self.assertIn("LowerNeedRoll()", release)

    def test_corner_row_goes_past_the_dice(self):
        place = chunk(PANEL, r"\nlocal function PlaceToggle\(\)\n.*?\nend\n")
        self.assertIn("mod.CornerFrames", place)

    def test_menu_offers_needroll_only_with_it(self):
        actions = chunk(PANEL, r"\nlocal function Actions\(\)\n.*?\n\treturn list\nend\n")
        self.assertRegex(actions, r'if mod\.HasNeedRoll and mod\.HasNeedRoll\(\) then[^\n]*\n\t\tlist\[#list \+ 1\] = \{ "NeedRoll", id = "needroll"')


class EntranceTests(unittest.TestCase):
    def setUp(self):
        from lupa.lua51 import LuaRuntime
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        window = chunk(DUNGEONS, r"\nlocal function NeedRollWindow\(\)\n.*?\nend\n.*?\nlocal function RaiseNeedRoll\(\)\n.*?\nend\n")
        opener = chunk(DUNGEONS, r"\nOpenNeedRoll = function\(boss, what, quest, inst\)\n.*?\nend\n")
        click = chunk(DUNGEONS, r"\nlocal function Click\(pin\)\n.*?\nend\n")
        self.lua.execute("""
            shift, installed, calls, opened, chose = false, true, {}, {}, {}
            function IsShiftKeyDown() return shift end
            GameTooltip = { Hide = function() end }
            SlashCmdList = { NEEDROLL = function() calls[#calls + 1] = "toggle" end }
            function NeedRoll() return installed and SlashCmdList.NEEDROLL or nil end
            -- NeedRoll's own call: it knows the dungeon by its English name
            function NeedRoll_ShowLoot(name, boss)
                calls[#calls + 1] = tostring(name)
                return name == "The Deadmines"
            end
            function Open(inst) opened[#opened + 1] = inst[2] end
            function Choose(pin, toNeedRoll) chose[#chose + 1] = toNeedRoll end
        """ + window + opener + click + """
            function Press(pin, withShift) shift = withShift Click(pin) end
            deadmines = { 36, "The Deadmines", false, 17, 26 }
            one = { instances = { deadmines } }
            two = { instances = { { 189, "Scarlet Monastery - Library" }, { 189, "Scarlet Monastery - Armory" } } }
        """)

    def test_shift_click_opens_the_dungeon_in_needroll(self):
        self.lua.execute("Press(one, true)")
        self.assertEqual(list(self.lua.eval("calls").values()), ["The Deadmines"])
        self.assertEqual(self.lua.eval("#opened"), 0)

    def test_a_click_still_opens_its_map(self):
        self.lua.execute("Press(one, false)")
        self.assertEqual(list(self.lua.eval("opened").values()), ["The Deadmines"])
        self.assertEqual(self.lua.eval("#calls"), 0)

    def test_without_needroll_shift_click_opens_its_map(self):
        self.lua.execute("installed = false Press(one, true)")
        self.assertEqual(self.lua.eval("#opened"), 1)

    def test_several_pick_one_first(self):
        self.lua.execute("Press(two, true) Press(two, false)")
        self.assertEqual(list(self.lua.eval("chose").values()), [True, False])

    def test_unknown_to_needroll_just_opens_it(self):
        self.lua.execute("OpenNeedRoll(nil, nil, nil, { 0, 'Somewhere New' })")
        self.assertEqual(list(self.lua.eval("calls").values()), ["Somewhere New", "toggle"])


class InsideTests(unittest.TestCase):
    """The map opened in a dungeon: left to NeedRoll only where its map of it is up (Stratholme: none)."""

    def setUp(self):
        from lupa.lua51 import LuaRuntime
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        self.lua.execute("needRollMap = true function NeedRollMap() return needRollMap end")
        # (made global here: a chunk's locals end with it)
        found = chunk(DUNGEONS, r"\nlocal function NeedRollDrawsHere\(\)\n.*?\nend\n")
        self.lua.execute(found.replace("local function", "function", 1))

    def drawn(self):
        return self.lua.eval("NeedRollDrawsHere()")

    def test_left_to_needroll_with_its_map_up(self):
        self.assertTrue(self.drawn())

    def test_its_map_down_here(self):
        self.lua.execute("overlay.shown = false")
        self.assertFalse(self.drawn())

    def test_its_map_never_made(self):
        # (only its markers' and pin's layers: none of a dungeon, as in Stratholme)
        self.lua.execute("overlay.pane = nil")
        self.assertFalse(self.drawn())

    def test_set_to_the_games_map(self):
        self.lua.execute("needRollMap = false")
        self.assertFalse(self.drawn())

    def test_the_map_opened_inside_asks_whether_it_is_up(self):
        inside = chunk(DUNGEONS, r"\n\t\t\tlocal inst, record = InstanceHere\(\)\n.*?\n\t\tend\)\n")
        self.assertIn("if NeedRollDrawsHere() or mod.DungeonJournalHandlesMap(", inside)
        self.assertNotIn("NeedRollMap()", inside)


if __name__ == "__main__":
    unittest.main()
