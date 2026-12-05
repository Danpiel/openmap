"""Overlapping icons (Declutter.lua) in Lua 5.1: python -P tools/offline-test/declutter.py.

Which icons a pass hides or moves, against stubbed pin sets: townsfolk give way to the other icons (quests,
flight masters ...), never to each other.
"""
from pathlib import Path
import unittest

from lupa.lua51 import LuaRuntime


ROOT = Path(__file__).resolve().parents[2] / "OpenMap"
DECLUTTER = ROOT / "Map" / "Declutter.lua"

STUB = r"""
NOW, frames = 0, {}
GetTime = function() return NOW end
geterrorhandler = function() return error end
CreateFrame = function()
	local f = { scripts = {}, shown = true }
	function f:SetScript(k, fn) self.scripts[k] = fn end
	function f:Hide() self.shown = false end
	function f:Show() self.shown = true end
	frames[#frames + 1] = f
	return f
end
local visible = { IsVisible = function() return true end }
-- a 14 px icon centred at x, y (screen px); SetPoint's offset moves it
function Pin(x, y)
	local p = { x = x, y = y, dx = 0, dy = 0, shown = true, anchor = {} }
	function p:GetCenter() return self.x + self.dx, self.y + self.dy end
	function p:GetEffectiveScale() return 1 end
	function p:GetWidth() return 14 end
	function p:GetHeight() return 14 end
	function p:IsShown() return self.shown end
	function p:IsVisible() return self.shown end
	function p:Show() self.shown = true end
	function p:Hide() self.shown = false end
	function p:GetParent() return visible end
	function p:ClearAllPoints() end
	function p:SetPoint(_, _, _, dx, dy) self.dx, self.dy = dx, dy end
	return p
end
sets = {}
function Set(key, pins) sets[key] = { pins = pins, frame = visible } end
S = { PinSets = function() return sets end, Roots = function() return nil, visible end }
mod = { defaults = {}, db = { declutter = "hide" } }
ns = { MapStitch = S, GetModule = function() return mod end }
function Pass()
	S.Declutter()
	NOW = NOW + 1                   -- (still past REST: the pass runs)
	ran = false
	for _, f in ipairs(frames) do if f.shown and f.scripts.OnUpdate then f.scripts.OnUpdate(f) ran = not f.shown end end
	assert(ran, 'a pass ran')
end
"""


class DeclutterTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUB)
        self.lua.execute("local f = ...; f('OpenMap', ns)", self.lua.eval("loadstring")(DECLUTTER.read_text(encoding="utf-8")))

    def test_trainers_side_by_side_all_stay(self):
        # (Orgrimmar's Valley of Honor zoomed out a step: four trainers' icons touching, three were hidden)
        self.lua.execute("""
            a, b, c, d = Pin(100, 100), Pin(108, 100), Pin(116, 100), Pin(104, 106)
            Set("tf_prof_alchemy", { a }) Set("tf_prof_herbalism", { b }) Set("tf_profTrainer", { c, d })
            Pass()
            assert(a.shown and b.shown and c.shown and d.shown, 'no trainer hidden for another')
            assert(a.dx == 0 and b.dx == 0 and c.dx == 0 and d.dx == 0, "each on its own place")
        """)

    def test_townsfolk_still_give_way_to_a_quest(self):
        self.lua.execute("""
            q, t = Pin(100, 100), Pin(104, 100)
            Set("quests", { q }) Set("tf_prof_alchemy", { t })
            Pass()
            assert(q.shown and not t.shown, 'the trainer under the quest hidden')
            sets.quests = nil
            Pass()
            assert(t.shown, 'and back once the quest is gone')
        """)

    def test_move_puts_townsfolk_beside_each_other_first(self):
        self.lua.execute("""
            mod.db.declutter = "move"
            a, b = Pin(100, 100), Pin(104, 100)
            Set("tf_innkeeper", { a }) Set("tf_vendor", { b })
            Pass()
            assert(a.shown and b.shown)
            assert(a.dx == 0 and (b.dx ~= 0 or b.dy ~= 0), 'the lesser one moved beside it')
        """)


if __name__ == "__main__":
    unittest.main()
