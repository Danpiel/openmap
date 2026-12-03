"""Map pins' codes in Lua 5.1 (Pins.lua's CodeOf, FromCode and AddAll): a code read back whole, notes with
spaces in them and all, and pins already on the map (the same place, whatever the note) not added again
(#522): python -P tools/offline-test/pins.py."""
from pathlib import Path
import re
import unittest

from lupa.lua51 import LuaRuntime


PINS = Path(__file__).resolve().parents[2] / "OpenMap" / "Map" / "Pins.lua"


def source(start, end):
    """Pins.lua from one line to the start of another (the file needs the whole map to load)"""
    text = PINS.read_text(encoding="utf-8")
    m = re.search(re.escape(start) + r".*?(?=" + re.escape(end) + ")", text, re.S)
    assert m, start + " in Pins.lua"
    return m.group(0)


class CodeTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            function strtrim(s) return (s:gsub("^%s+", ""):gsub("%s+$", "")) end
            function strsplit(sep, s, n)
                local out, pos = {}, 1
                while true do
                    if n and #out == n - 1 then out[#out + 1] = s:sub(pos) break end
                    local a, b = s:find(sep, pos, true)
                    if not a then out[#out + 1] = s:sub(pos) break end
                    out[#out + 1] = s:sub(pos, a - 1)
                    pos = b + 1
                end
                return unpack(out)
            end
            tinsert = table.insert
            time = function() return 0 end
            printed = {}
            L = setmetatable({}, { __index = function(_, k) return k end })
            ns = { Print = function(_, fmt, ...) printed[#printed + 1] = fmt:format(...) end }
            S = { Rect = function(m) if m == 1429 or m == 1426 then return 0, 1, 0, 1 end end }
            db = { list = {}, nextId = 1 }
            function DB() return db end
            mod = { RefreshPins = function() end }
        """)
        consts = source("local CODE = ", "local NOTE_MAX")
        self.lua.execute(consts.replace("local ", "", 1) + " NOTE_MAX = 160 SHARE_MAX = 100 NEAR = 5e-4 "
                         "COLORS = { {}, {}, {}, {}, {} } "
                         "function Round(v) return math.floor(v * 1e4 + 0.5) / 1e4 end")
        clean = source("local function Clean(text)", "local function Same(")
        same = source("local function Same(", "-- the pin at a point")
        add = source("local function Add(", "local function Remove(")
        codes = source("local function Escape(note)", "-- pins someone shares")
        # (as globals, so the tests can call them)
        self.lua.execute("\n".join(s.replace("local function ", "function ") for s in (clean, same, add, codes)))

    def code(self, pins):
        self.lua.execute("db.list = {}")
        for m, x, y, note in pins:
            self.lua.globals().Add(m, x, y, note, 1)
        code = self.lua.globals().CodeOf(self.lua.eval("db.list"))
        self.lua.execute("db.list = {} db.nextId = 1")
        return code

    def test_notes_with_spaces_come_through_whole(self):
        code = self.code([(1429, 0.5, 0.5, "Copper vein by the farm"), (1429, 0.6, 0.6, "Iron, 50%; east"),
                          (1426, 0.1, 0.2, "")])
        pins = self.lua.globals().FromCode("  " + code + "  \r\n")
        self.assertEqual(len(pins), 3)
        self.assertEqual([pins[i].note for i in (1, 2, 3)], ["Copper vein by the farm", "Iron, 50%; east", ""])
        self.assertEqual((pins[3].map, pins[3].x, pins[3].y), (1426, 0.1, 0.2))

    def test_not_a_code(self):
        self.assertIsNone(self.lua.globals().FromCode("hello"))
        self.assertIsNone(self.lua.globals().FromCode("OMPINS1:   "))

    def test_pins_already_here_not_added_again(self):
        g = self.lua.globals()
        first = g.FromCode(self.code([(1429, 0.5, 0.5, "Copper vein"), (1429, 0.6, 0.6, "Iron")]))
        n, had = g.AddAll(first)
        self.assertEqual((n, had), (2, 0))
        # the same list shared again the next day: a note changed, one pin new
        again = g.FromCode(self.code([(1429, 0.5, 0.5, "Copper vein (rich)"), (1429, 0.6, 0.6, "Iron"),
                                      (1429, 0.7, 0.7, "Gold")]))
        self.lua.execute("db.list = {} db.nextId = 1")
        g.AddAll(first)
        n, had = g.AddAll(again)
        self.assertEqual((n, had), (1, 2))
        self.assertEqual(self.lua.eval("#db.list"), 3)
        self.assertEqual(self.lua.eval("db.list[1].note"), "Copper vein")   # (yours kept as it is)


if __name__ == "__main__":
    unittest.main()
