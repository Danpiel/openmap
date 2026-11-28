"""Which of OpenMap's maps is on screen (API.lua's OpenMapAPI.Showing and "OpenMap_Showing") in
Lua 5.1: python -P tools/offline-test/showing.py.

Against a stubbed stitch: what Showing() answers, and when other addons are told it changed.
"""
from pathlib import Path
import unittest

from lupa.lua51 import LuaRuntime


ROOT = Path(__file__).resolve().parents[2] / "OpenMap"

STUB = r"""
NOW, errors, added, lines, cleared, shown, told, order = 1000, {}, {}, {}, 0, {}, {}, {}
built, stitched, padShown, mapShown, mapHooks = false, false, false, false, {}
-- Blizzard's map: open or closed, and what's hooked to that (API.lua's own)
WorldMapFrame = { IsShown = function() return mapShown end,
	HookScript = function(_, k, fn) mapHooks[k] = mapHooks[k] or {} table.insert(mapHooks[k], fn) end }
function MapShown(on) mapShown = on for _, fn in ipairs(mapHooks[on and "OnShow" or "OnHide"] or {}) do fn(WorldMapFrame) end end
EventUtil = { ContinueOnAddOnLoaded = function(name, fn) loadedFor = name fn() end }
GetTime = function() return NOW end
geterrorhandler = function() return function(err) errors[#errors + 1] = tostring(err) end end
securecallfunction = function(fn, ...) return fn(...) end
tremove, tinsert = table.remove, table.insert
C_Timer = { After = function() end }

S = { WORLD = 947 }
-- (Elwynn Forest: a tenth of the world each way, from (0.4, 0.6))
function S.Rect(id) if id == 1429 then return 0.4, 0.5, 0.6, 0.7 end end
function S.IsBuilt() return built end
function S.PinSet(key, minZoom, level) return { key = key, minZoom = minZoom, level = level, pins = {} } end
function S.ClearPinSet(set) cleared = cleared + 1 order[#order + 1] = "clear" end
function S.SetPinSetOn(set, on) shown[#shown + 1] = on end
function S.AddPin(set, u, v, look)
	local pin = { set = set, u = u, v = v, look = look, scripts = {} }
	function pin:SetScript(k, fn) self.scripts[k] = fn end
	function pin:GetScript(k) return self.scripts[k] end
	added[#added + 1] = pin
	set.pins[#set.pins + 1] = pin
	return pin
end
function S.AddLine(set, u1, v1, u2, v2, thickness, r, g, b, a)
	local line = { set = set, u1 = u1, v1 = v1, u2 = u2, v2 = v2, thickness = thickness, r = r, g = g, b = b, a = a }
	lines[#lines + 1] = line
	return line
end
function S.ChainAt() return {} end

mod = {}
function mod.IsStitched() return stitched end
function mod.PadViewShown() return padShown end
-- (PadView.lua's: the pin under the controller's cursor left, if it's one of these)
function mod.PadViewForget(pins) forgot = pins order[#order + 1] = "forget" end
ns = { MapStitch = S, L = setmetatable({}, { __index = function(_, k) return k end }) }
function ns:GetModule() return mod end
ns.Safe = { IsSecret = function() return false end }
"""


class ShowingTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUB)
        for rel in ("Libs/LibStub/LibStub.lua", "Libs/CallbackHandler-1.0/CallbackHandler-1.0.lua"):
            self.lua.execute("local f = assert(loadstring(...)) f()", (ROOT / rel).read_text(encoding="utf-8"))
        src = (ROOT / "API.lua").read_text(encoding="utf-8")
        self.lua.execute("local f = assert(loadstring(...)) f('OpenMap', ns)", src)
        self.lua.execute("""
            OM = OpenMapAPI
            OM.RegisterCallback(told, "OpenMap_Showing", function(_, kind) told[#told + 1] = tostring(kind) end)
        """)

    def ev(self, code):
        return self.lua.eval(code)

    def test_which_map_is_on_screen(self):
        self.assertFalse(self.ev("OM.Showing()"))
        # (OpenMap's usual map stays "stitched" while the map is closed: not on screen then)
        self.lua.execute("stitched = true")
        self.assertFalse(self.ev("OM.Showing()"))
        self.lua.execute("mapShown = true")
        self.assertEqual(self.ev("OM.Showing()"), "stitched")
        # (the controller view on screen: OpenMap's usual map isn't set up then, but it's said first)
        self.lua.execute("stitched, padShown = false, true")
        self.assertEqual(self.ev("OM.Showing()"), "pad")

    def test_which_map_is_on_screen_without_blizzard_s_map(self):
        self.lua.execute("WorldMapFrame = nil stitched = true")
        self.assertFalse(self.ev("OM.Showing()"))

    def test_other_addons_are_told_when_it_changes_and_only_then(self):
        self.lua.execute("padShown = true mod.OnPadView(true)")
        self.lua.execute("mod.OnPadView(true)")                      # (shown again: nothing new to tell)
        self.lua.execute("padShown = false mod.OnPadView(false)")
        self.lua.execute("mod.OnPadView(false)")
        self.assertEqual(list(self.ev("told").values()), ["pad", "false"])
        # (OpenMap's usual map: WorldMap.lua says so on every map change and resize)
        self.lua.execute("mapShown = true stitched = true mod.OnStitchedChanged(true) mod.OnStitchedChanged(true)")
        self.lua.execute("stitched = false mod.OnStitchedChanged(false)")
        self.assertEqual(list(self.ev("told").values()), ["pad", "false", "stitched", "false"])

    def test_the_usual_map_goes_off_screen_and_comes_back_with_blizzard_s_map(self):
        # (it stays stitched while closed, and WorldMap.lua says nothing then: Blizzard's map's own show and hide)
        self.assertEqual(self.ev("loadedFor"), "Blizzard_WorldMap")
        self.lua.execute("stitched = true MapShown(true)")
        self.lua.execute("MapShown(false)")
        self.lua.execute("MapShown(true)")
        self.assertEqual(list(self.ev("told").values()), ["stitched", "false", "stitched"])

    def test_the_controller_view_goes_off_screen_with_blizzard_s_map(self):
        # (told as the map hides, before PadView.lua's own word comes; that one adds nothing then)
        self.lua.execute("padShown = true MapShown(true) mod.OnPadView(true)")
        self.lua.execute("padShown = false MapShown(false) mod.OnPadView(false)")
        self.assertEqual(list(self.ev("told").values()), ["pad", "false"])


if __name__ == "__main__":
    unittest.main()
