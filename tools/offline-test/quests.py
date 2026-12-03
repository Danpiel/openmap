"""The quests in your log on the map (Map/Quests.lua) in Lua 5.1: python -P tools/offline-test/quests.py

On OpenMap's usual map Blizzard's own pins draw the quests of the zone its map underneath is on, so
OpenMap leaves those out. In the controller view (PadView.lua) Blizzard's map is under the view, unseen,
and so are its pins: every quest must be OpenMap's icon there (#225), and a click mustn't open Blizzard's
quest log, whose details set the pad's buttons from OpenMap's code. The "!" of the quests to start are
OpenMap's from every zone, as the quests are; on the usual map Blizzard's own pins show them for the
zone its map is on only (none on a continent: #523), so that zone's, and any one of its pins shows, are
left to them, as the quests are (PR #502's handoff).
The zones are read a few a frame (one frame reading them all was a hitch), the icons put up together
once every zone is in, and nothing is read while the map is closed. The stub runs the frames' OnUpdate.
(What the icons look like, and where Blizzard's map is, needs the game: the stub has neither.)
"""
from pathlib import Path
import unittest

from lupa.lua51 import LuaRuntime

SRC = (Path(__file__).resolve().parents[2] / "OpenMap" / "Map" / "Quests.lua").read_text(encoding="utf-8")

STUB = r"""
NOOP = { __index = function(_, k) if k ~= "questMark" then return function() end end end }   -- (any method; no such field yet)
function wipe(t) for k in pairs(t) do t[k] = nil end return t end
ZONE, OTHER = 1429, 1430            -- two stitched zones: the one Blizzard's map is on, and the next
RECTS = { [ZONE] = { 0.2, 0.3, 0.4, 0.5 }, [OTHER] = { 0.3, 0.4, 0.4, 0.5 } }   -- world: l, r, t, b
QUESTS = {                           -- C_QuestLog.GetQuestsOnMap, by map (the host's quests are on its map too)
	[ZONE] = { { questID = 100, x = 0.5, y = 0.5 } },
	[OTHER] = { { questID = 200, x = 0.5, y = 0.5 } },
}
calls, drawn, offers, onSets, glides, scripts = {}, {}, {}, {}, {}, {}
pinsOf = { quests = drawn, questoffers = offers }   -- the pins each set has now
OFFERS, asked = {}, {}              -- C_QuestLine.GetAvailableQuestLines, by map; the maps it was asked about
stitched, host, padView, questPOI = false, nil, false, true
tip, details, opened = {}, {}, {}

S = { WORLD = 947 }
function S.Rect(id) local r = RECTS[id] if r then return r[1], r[2], r[3], r[4] end end
function S.IsBuilt() return true end
function S.PinSet(key) return { key = key } end
function S.ClearPinSet(set) wipe(pinsOf[set.key]) end
function S.SetPinSetOn(set, on) onSets[set.key] = on end
function S.Look() end
function S.GlideToWorld(u, v, z) glides[#glides + 1] = { u, v, z } end
function S.AddPin(set, u, v, look, data)
	local pin = setmetatable({ u = u, v = v, data = data, scripts = {}, shown = true, scale = set.iconScale }, NOOP)
	function pin:SetScript(k, fn) self.scripts[k] = fn end
	function pin:SetShown(on) self.shown = on end
	function pin:IsShown() return self.shown end
	function pin:CreateTexture() return setmetatable({}, NOOP) end
	local list = pinsOf[set.key]
	list[#list + 1] = pin
	return pin
end

Enum = { UIMapType = { Zone = 3, Continent = 2 } }
C_Map = {
	GetMapChildrenInfo = function() return { { mapID = ZONE }, { mapID = OTHER } } end,
	GetMapInfo = function(id) return { mapID = id, mapType = Enum.UIMapType.Zone } end,
}
Enum.QuestLineFloorLocation = { Above = 0, Below = 1, Same = 2 }
requested = {}                      -- C_QuestLine.RequestQuestLinesForMap: Blizzard's map's, never OpenMap's
C_QuestLine = {
	GetAvailableQuestLines = function(id) asked[#asked + 1] = id return OFFERS[id] end,
	RequestQuestLinesForMap = function(id) requested[#requested + 1] = id end,
}
NATIVE_OFFERS = {}                  -- Blizzard's own "!" pins on its map, by the map it's on: { questID, ... }
reads, frameReads, mostReads = 0, 0, 0   -- GetQuestsOnMap calls: all, this frame, the most in one frame
clock, COST = 0, 0                  -- debugprofilestop's ms, and what each GetQuestsOnMap adds to it
C_QuestLog = {
	GetQuestsOnMap = function(id)
		reads, frameReads, clock = reads + 1, frameReads + 1, clock + COST
		if BOOM == id then error("no such map here") end
		return QUESTS[id]
	end,
	IsComplete = function() return false end,
	GetTitleForQuestID = function(id) return "Quest " .. id end,
	GetLogIndexForQuestID = function() end,
	GetQuestWatchType = function(id) return WATCHED[id] end,
	IsQuestFlaggedCompleted = function(id) return DONE[id] end,
	AddQuestWatch = function(id) calls[#calls + 1] = "watch " .. id end,
}
DONE = {}                           -- quests done (the game's quest offers can be a step behind)
WATCHED = {}                        -- the tracked quests: [id] = its watch type (0 is one: automatic)
C_SuperTrack = { SetSuperTrackedQuestID = function(id) calls[#calls + 1] = "track " .. id end }
GetCVarBool = function() return questPOI end
InCombatLockdown = function() return false end
timers, errors = {}, {}
C_Timer = { After = function(_, fn) timers[#timers + 1] = fn end }
function FireTimers() local due = timers timers = {} for _, fn in ipairs(due) do fn() end end
geterrorhandler = function() return function(e) errors[#errors + 1] = tostring(e) end end
function hooksecurefunc(object, key, fn)
	local original = object[key]
	object[key] = function(self, ...)
		original(self, ...)
		fn(self, ...)
	end
end
GameTooltip = setmetatable({}, { __index = function(t, k)
	return function(_, a, ...) if k == "AddLine" or k == "SetText" then tip[#tip + 1] = a end end
end })
frames = {}                         -- every frame made: their scripts run here, OnUpdate a frame at a time
CreateFrame = function()
	local f = setmetatable({ scripts = {}, shown = true }, NOOP)
	function f:SetScript(k, fn) self.scripts[k] = fn end
	function f:Show() self.shown = true end
	function f:Hide() self.shown = false end
	function f:IsShown() return self.shown end
	frames[#frames + 1] = f
	return f
end
-- one frame of the game: every shown frame's OnUpdate; whether any ran
function Frame()
	frameReads = 0
	local ran = false
	for _, f in ipairs(frames) do
		if f.shown and f.scripts.OnUpdate then f.scripts.OnUpdate(f, 0.016) ran = true end
	end
	mostReads = math.max(mostReads, frameReads)
	return ran
end
-- frames until nothing is left running; how many ran
function Frames() local n = 0 while Frame() do n = n + 1 assert(n < 1000, "still running") end return n end
function Event(e, ...) for _, f in ipairs(frames) do if f.scripts.OnEvent then f.scripts.OnEvent(f, e, ...) end end end
QuestMapFrame_ShowQuestDetails = function(id) details[#details + 1] = id end

L = setmetatable({}, { __index = function(_, k) return k end })
mod = { defaults = {}, db = {} }
ns = { MapStitch = S, L = L }
function ns.OutOfCombat(_, fn) return fn() end   -- (Core.lua's; out of a fight here: at once)
function ns:GetModule() return mod end
function mod.IsStitched() return stitched end
function mod.HostMap() return host end
function mod.ToWorld(id, x, y) local l, r, t, b = S.Rect(id) return l + x * (r - l), t + y * (b - t) end
function mod.PadViewOn() return padView end

-- Blizzard's map: on ZONE, windowed, its quest log shown (and the map itself while `shown`)
shown, hooks = true, {}
blizz = setmetatable({ QuestLog = setmetatable({}, NOOP) }, NOOP)
function blizz:GetMapID() return ZONE end
function blizz:IsMaximized() return false end
function blizz:IsShown() return shown end
function blizz:EnumeratePinsByTemplate(template)
	local i = 0
	if template == "QuestOfferPinTemplate" then
		local ids = NATIVE_OFFERS[host] or {}
		return function() i = i + 1 if ids[i] then return { questID = ids[i] } end end
	end
	if template ~= "QuestPinTemplate" then return function() end end
	local quests = QUESTS[host] or {}
	return function()
		i = i + 1
		local q = quests[i]
		if q then return { GetQuestID = function() return q.questID end } end
	end
end
function blizz:HookScript(k, fn) hooks[k] = hooks[k] or {} table.insert(hooks[k], fn) end
function Script(k) for _, fn in ipairs(hooks[k] or {}) do fn(blizz) end end
function blizz.QuestLog:IsShown() return true end
function blizz:HandleUserActionOpenSidePanel() opened[#opened + 1] = "side panel" end

assert(loadstring(SRC, "Quests.lua"))("OpenMap", ns)

-- a refresh, and the frames it takes to read every zone
function Refresh() mod:RefreshQuests() Frames() end
-- many stitched zones, a quest in each third (before the first refresh: the zones are read once)
function ManyZones(n)
	local list = {}
	for i = 1, n do
		local id = 2000 + i
		list[i] = { mapID = id }
		RECTS[id] = { 0.5, 0.6, 0.4, 0.5 }
		if i % 3 == 0 then QUESTS[id] = { { questID = 3000 + i, x = 0.5, y = 0.5 } } end
	end
	C_Map.GetMapChildrenInfo = function() return list end
end
function FirstShownPin()
	for _, pin in ipairs(drawn) do if pin.shown then return pin end end
end
function Ids()
	local out = {}
	for _, pin in ipairs(drawn) do if pin.shown then out[#out + 1] = pin.data.id end end
	table.sort(out)
	return out
end
function OfferIds()
	local out = {}
	for _, pin in ipairs(offers) do if pin.shown then out[#out + 1] = pin.data.id end end
	table.sort(out)
	return out
end
"""


class Quests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().SRC = SRC
        self.lua.execute(STUB)
        self.lua.execute("mod:SetupQuests(blizz)")

    def ids(self):
        return list(self.lua.eval("Ids()").values())

    def usual_map(self):
        # OpenMap's usual map: set up, Blizzard's map on ZONE underneath
        self.lua.execute("stitched, host, padView = true, ZONE, false")

    def controller_view(self):
        # PadView.lua: OpenMap's usual map not set up (no host), the view the map
        self.lua.execute("stitched, host, padView = false, nil, true")

    def test_usual_map_leaves_blizzards_own_zone_to_blizzard(self):
        self.usual_map()
        self.lua.execute("Refresh()")
        self.assertEqual(self.ids(), [200], "the host zone's quest drawn over Blizzard's own pin for it")

    def test_host_switch_hands_over_quest_pins_before_the_delayed_read(self):
        self.usual_map()
        self.lua.execute("Refresh()")
        self.assertEqual(self.ids(), [200])
        self.lua.execute("host = OTHER blizz:OnMapChanged()")
        self.assertEqual(self.ids(), [100], "duplicated the new host's quest or dropped the old host's quest")
        self.assertEqual(self.lua.eval("reads"), 2, "the handoff reread the quest data")
        self.assertEqual(self.lua.eval("FirstShownPin().scale"), 1, "the badge must match Blizzard's scale")

        self.lua.execute("FireTimers() host = ZONE blizz:OnMapChanged()")
        self.assertEqual(self.ids(), [200])
        self.lua.execute("Frames()")
        self.assertEqual(self.ids(), [200], "a completed read restored the old host's pin")

    def test_usual_map_with_all_quests_off_draws_none(self):
        self.usual_map()
        self.lua.execute("mod.db.allQuests = false Refresh()")
        self.assertEqual(self.ids(), [])
        self.assertFalse(self.lua.eval("onSets.quests"))

    def test_controller_view_draws_every_zone_including_blizzards(self):
        # Blizzard's map is under the view, unseen: the zone it is on has no quest icons but these (#225)
        self.controller_view()
        self.lua.execute("Refresh()")
        self.assertEqual(self.ids(), [100, 200])
        self.assertTrue(self.lua.eval("onSets.quests"))

    def test_controller_view_icons_are_where_the_quests_are_in_the_world(self):
        self.controller_view()
        self.lua.execute("Refresh()")
        by_id = {self.lua.eval(f"drawn[{i}].data.id"): (self.lua.eval(f"drawn[{i}].u"), self.lua.eval(f"drawn[{i}].v"))
                 for i in (1, 2)}
        self.assertAlmostEqual(by_id[100][0], 0.25)
        self.assertAlmostEqual(by_id[100][1], 0.45)
        self.assertAlmostEqual(by_id[200][0], 0.35)

    def test_controller_view_with_all_quests_off_draws_blizzards_zone_only(self):
        self.controller_view()
        self.lua.execute("mod.db.allQuests = false Refresh()")
        self.assertEqual(self.ids(), [100])

    def test_controller_view_with_all_quests_off_and_no_known_zone_draws_none(self):
        self.controller_view()
        self.lua.execute("RECTS[ZONE] = nil mod.db.allQuests = false Refresh()")
        self.assertEqual(self.ids(), [])

    def test_quest_objectives_filter_off_draws_none_in_the_controller_view_too(self):
        self.controller_view()
        self.lua.execute("questPOI = false Refresh()")
        self.assertEqual(self.ids(), [])
        self.assertFalse(self.lua.eval("onSets.quests"))

    def test_nothing_before_either_map_is_the_map(self):
        self.lua.execute("stitched, host, padView = false, nil, false Refresh()")
        self.assertEqual(self.ids(), [])

    def test_set_up_twice_hooks_once(self):
        self.lua.execute("""
            n = 0
            CreateFrame = function() n = n + 1 return setmetatable({}, NOOP) end
            mod:SetupQuests(blizz)
        """)
        self.assertEqual(self.lua.eval("n"), 0, "its events and hooks made again")

    def offer_ids(self):
        return list(self.lua.eval("OfferIds()").values())

    def offers(self):
        # what Blizzard's map would show as "!" in its zone: the ones to start, and the ones not to draw
        self.lua.execute("""
            OFFERS[ZONE] = {
                { questID = 300, questName = "Seeds", questLineName = "The Farm", x = 0.5, y = 0.5, floorLocation = 2 },
                { questID = 301, questName = "In your log", x = 0.1, y = 0.1, inProgress = true },
                { questID = 302, questName = "Hidden", x = 0.1, y = 0.1, isHidden = true },
                { questID = 303, questName = "Upstairs", x = 0.1, y = 0.1, floorLocation = 0 },
                { questID = 100, questName = "Also in the log (as an icon already)", x = 0.5, y = 0.5 },
                { questID = 304, questName = "No floor given", x = 0.8, y = 0.8 },
                { questName = "No id", x = 0.1, y = 0.1 },
                { questID = 305, questName = "No place" },
            }
            OFFERS[OTHER] = { { questID = 306, questName = "Next zone", x = 0.5, y = 0.5 } }
        """)

    def test_controller_view_draws_the_quests_you_can_start_in_every_zone(self):
        self.controller_view()
        self.offers()
        self.lua.execute("Refresh()")
        self.assertEqual(self.offer_ids(), [300, 304, 306])
        self.assertTrue(self.lua.eval("onSets.questoffers"))
        self.assertEqual(self.ids(), [100, 200], "the quests in the log changed")

    def test_the_quests_to_start_are_read_never_requested(self):
        # (C_QuestLine.RequestQuestLinesForMap is Blizzard's map's, for the zone it's on: what the game has is read)
        for view in (self.controller_view, self.usual_map):
            with self.subTest(view=view.__name__):
                view()
                self.offers()
                self.lua.execute("Refresh()")
                self.assertGreater(self.lua.eval("#asked"), 0)
                self.assertEqual(self.lua.eval("#requested"), 0)

    def test_with_quests_from_every_zone_off_only_blizzards_zone_is_read(self):
        self.controller_view()
        self.offers()
        self.lua.execute("mod.db.allQuests = false Refresh()")
        self.assertEqual(list(self.lua.eval("asked").values()), [self.lua.eval("ZONE")])

    def test_the_quest_to_start_is_where_it_is_with_its_name_on_the_tooltip(self):
        self.controller_view()
        self.offers()
        self.lua.execute("Refresh() pin = offers[1] pin.scripts.OnEnter(pin)")
        self.assertAlmostEqual(self.lua.eval("pin.u"), 0.25)
        self.assertAlmostEqual(self.lua.eval("pin.v"), 0.45)
        self.assertEqual(list(self.lua.eval("tip").values()), ["Seeds", "The Farm"])
        self.assertIsNone(self.lua.eval("rawget(pin, 'OnClick')"), "a click that does something: it only has a tooltip")

    def test_the_quests_to_start_stay_with_quests_from_every_zone_off(self):
        self.controller_view()
        self.offers()
        self.lua.execute("mod.db.allQuests = false Refresh()")
        self.assertEqual(self.offer_ids(), [300, 304])

    def test_usual_map_draws_the_quests_to_start_in_the_other_zones(self):
        # (#523: "!" nowhere but the zone Blizzard's map is on, whose own pins show them)
        self.usual_map()
        self.offers()
        self.lua.execute("Refresh()")
        self.assertEqual(self.offer_ids(), [306])
        self.assertTrue(self.lua.eval("onSets.questoffers"))

    def test_usual_map_on_a_continent_draws_every_zones_quests_to_start(self):
        # (#523: zoomed out, Blizzard's map is on the continent, which has no "!" of its own)
        self.lua.execute("""
            stitched, host, padView = true, 1414, false
            C_Map.GetMapInfo = function(id)
                return { mapID = id, mapType = id == 1414 and Enum.UIMapType.Continent or Enum.UIMapType.Zone }
            end
        """)
        self.offers()
        self.lua.execute("Refresh()")
        self.assertEqual(self.offer_ids(), [300, 304, 306])

    def test_host_switch_hands_over_the_quests_to_start_before_the_delayed_read(self):
        # (as the quests' icons, PR #502: Blizzard's map now on the next zone shows its "!", ZONE's are OpenMap's)
        self.usual_map()
        self.offers()
        self.lua.execute("Refresh()")
        self.assertEqual(self.offer_ids(), [306])
        self.lua.execute("asked = {} host = OTHER blizz:OnMapChanged()")
        self.assertEqual(self.offer_ids(), [300, 304], "doubled the new zone's or dropped the last zone's")
        self.assertEqual(self.lua.eval("#asked"), 0, "the handoff read the quest lines again")

    def test_usual_map_leaves_a_quest_to_start_blizzards_map_shows_to_it(self):
        # a city in Blizzard's zone lists one of that zone's "!" too: Blizzard's pin for it is there already
        self.usual_map()
        self.offers()
        self.lua.execute("""
            CITY = 1431
            RECTS[CITY] = { 0.2, 0.3, 0.4, 0.5 }   -- (where ZONE is)
            C_Map.GetMapChildrenInfo = function() return { { mapID = ZONE }, { mapID = OTHER }, { mapID = CITY } } end
            OFFERS[CITY] = { { questID = 307, questName = "Blizzard's pin has it", x = 0.2, y = 0.2 },
                { questID = 308, questName = "Only the city's", x = 0.6, y = 0.6 } }
            NATIVE_OFFERS[ZONE] = { 300, 304, 307 }
            Refresh()
        """)
        self.assertEqual(self.offer_ids(), [306, 308])

    def test_one_quest_to_start_listed_by_a_city_and_its_zone_is_one_icon(self):
        self.controller_view()
        self.offers()
        self.lua.execute("""
            CITY = 1431
            RECTS[CITY] = { 0.2, 0.3, 0.4, 0.5 }
            C_Map.GetMapChildrenInfo = function() return { { mapID = ZONE }, { mapID = OTHER }, { mapID = CITY } } end
            OFFERS[CITY] = { { questID = 300, questName = "Seeds", x = 0.5, y = 0.5 } }
            Refresh()
        """)
        self.assertEqual(self.offer_ids(), [300, 304, 306])

    def test_a_quest_done_is_not_one_to_start(self):
        self.controller_view()
        self.offers()
        self.lua.execute("DONE[306] = true Refresh()")
        self.assertEqual(self.offer_ids(), [300, 304])

    def test_usual_map_with_all_quests_off_draws_no_quests_to_start(self):
        # (Blizzard's own, on the zone its map is on: as without OpenMap)
        self.usual_map()
        self.offers()
        self.lua.execute("mod.db.allQuests = false Refresh()")
        self.assertEqual(self.offer_ids(), [])
        self.assertFalse(self.lua.eval("onSets.questoffers"))
        self.assertEqual(self.lua.eval("#asked"), 0)

    def test_the_quests_to_start_stay_until_every_zone_is_read(self):
        self.usual_map()
        self.offers()
        self.lua.execute("ManyZones(20) OFFERS[2003] = { { questID = 308, questName = 'Far', x = 0.5, y = 0.5 } } Refresh()")
        self.assertEqual(self.offer_ids(), [308])
        self.lua.execute("OFFERS[2003] = nil mod:RefreshQuests() Frame()")
        self.assertEqual(self.offer_ids(), [308], "cleared while the zones are read")
        self.lua.execute("Frames()")
        self.assertEqual(self.offer_ids(), [])

    def test_the_quests_to_start_go_with_the_view_and_the_filter(self):
        self.controller_view()
        self.offers()
        self.lua.execute("Refresh() questPOI = false Refresh()")
        self.assertEqual(self.offer_ids(), [])
        self.assertFalse(self.lua.eval("onSets.questoffers"))
        self.lua.execute("questPOI = true Refresh()")
        self.assertEqual(self.offer_ids(), [300, 304, 306])
        self.lua.execute("padView, stitched = false, false Refresh()")   # (the view isn't the map any more)
        self.assertEqual(self.offer_ids(), [])
        self.assertFalse(self.lua.eval("onSets.questoffers"))

    def test_no_quests_to_start_in_a_zone_the_art_doesnt_have(self):
        self.controller_view()
        self.offers()
        self.lua.execute("RECTS[ZONE] = nil Refresh()")
        self.assertEqual(self.offer_ids(), [306], "the zone the art doesn't have read")

    def test_no_quests_to_start_without_the_quest_line_api(self):
        self.controller_view()
        self.offers()
        self.lua.execute("C_QuestLine = nil Refresh()")
        self.assertEqual(self.offer_ids(), [])
        self.assertEqual(self.ids(), [100, 200])

    def click(self):
        self.lua.execute("Refresh() pin = FirstShownPin() pin.OnClick(pin)")

    # A click runs none of Blizzard's quest log from OpenMap's code (#295, #426, #446): AddQuestWatch sends
    # its event inside the call, so the objective tracker answered it as OpenMap's code and every update
    # of it after that was OpenMap's; the details' quest ID, which Share and Track read, was OpenMap's too.

    def left_alone(self):
        self.assertNotIn("watch", " ".join(self.lua.eval("calls").values()), "a quest tracked from OpenMap's code")
        self.assertEqual(self.lua.eval("#details"), 0, "Blizzard's quest details opened from OpenMap's code")
        self.assertEqual(self.lua.eval("#opened"), 0, "Blizzard's quest log opened from OpenMap's code")

    def test_click_in_the_controller_view_zooms_and_leaves_blizzards_quest_log(self):
        self.controller_view()
        self.click()
        self.assertEqual(list(self.lua.eval("calls").values()), [], "a quest that isn't tracked is left so")
        self.assertEqual(self.lua.eval("#glides"), 1)
        self.left_alone()

    def test_click_on_the_usual_map_zooms_and_leaves_blizzards_quest_log(self):
        self.usual_map()
        self.click()   # (the one zone Blizzard's map isn't on: 200)
        self.assertEqual(list(self.lua.eval("calls").values()), [])
        self.assertEqual(self.lua.eval("#glides"), 1)
        self.left_alone()

    def test_click_on_the_usual_map_with_its_quest_log_closed_doesnt_open_it(self):
        self.usual_map()
        self.lua.execute("function blizz.QuestLog:IsShown() return false end")
        self.click()
        self.left_alone()

    def test_click_on_a_tracked_quest_makes_it_the_focused_one(self):
        # (0 is a watch type, automatic: tracked)
        for view, quest in ((self.controller_view, 100), (self.usual_map, 200)):
            with self.subTest(quest=quest):
                self.lua.execute("calls, details, opened, WATCHED = {}, {}, {}, { [100] = 0, [200] = 1 }")
                view()
                self.click()
                self.assertEqual(list(self.lua.eval("calls").values()), ["track %d" % quest])
                self.left_alone()

    def hint(self):
        self.lua.execute("Refresh() pin = FirstShownPin() pin.scripts.OnEnter(pin) hint = tip[#tip]")
        return self.lua.eval("hint")

    def test_tooltip_says_what_a_click_does_in_either_view(self):
        for view in (self.controller_view, self.usual_map):
            with self.subTest(view=view.__name__):
                view()
                self.assertEqual(self.hint(), "Click: zoom to this quest")

    # The focused and the hovered quest's area (PadView.lua draws them) on the usual map too: OpenMap's icons
    # there are the quests no pin of Blizzard's draws, and a continent's pin for the focused quest draws no area

    def areas(self, focused):
        self.lua.execute("""
            areas = {}
            GameTooltip_Hide = function() end
            local add = S.AddPin   -- (the focused look tints the icon's texture)
            S.AddPin = function(...) local pin = add(...) pin.Icon = setmetatable({}, NOOP) return pin end
            C_SuperTrack.GetSuperTrackedQuestID = function() return %d end
            function mod.PadQuestFocus(q, m) areas[#areas + 1] = "focus " .. tostring(q) .. " " .. tostring(m) end
            function mod.PadQuestArea(q, m) areas[#areas + 1] = "hover " .. tostring(q) .. " " .. tostring(m) end
        """ % focused)

    def last_area(self):
        return self.lua.eval("areas[#areas]")

    def test_focused_quest_area_on_the_usual_map(self):
        self.usual_map()
        self.areas(200)
        self.lua.execute("Refresh()")
        self.assertEqual(self.last_area(), "focus 200 %d" % self.lua.eval("OTHER"))

    def test_focused_quest_on_the_zone_underneath_left_to_blizzard(self):
        # Blizzard's own pin and area for it there: OpenMap draws no second area over it
        self.usual_map()
        self.areas(100)
        self.lua.execute("Refresh()")
        self.assertEqual(self.last_area(), "focus nil nil")

    def test_focused_quest_area_on_a_continent(self):
        self.lua.execute("""
            CONT = 1414
            local info = C_Map.GetMapInfo
            C_Map.GetMapInfo = function(id)
                if id == CONT then return { mapID = id, mapType = Enum.UIMapType.Continent } end
                return info(id)
            end
            stitched, host, padView = true, CONT, false
            QUESTS[CONT] = { { questID = 100, x = 0.5, y = 0.5 } }
        """)
        self.areas(100)
        self.lua.execute("Refresh()")
        self.assertEqual(self.ids(), [200], "the focused quest drawn over Blizzard's own pin for it")
        self.assertEqual(self.last_area(), "focus 100 %d" % self.lua.eval("ZONE"))

    def test_hovered_quest_area_on_the_usual_map(self):
        self.usual_map()
        self.areas(0)
        self.lua.execute("Refresh() for _, p in ipairs(drawn) do if p.shown then pin = p break end end pin.scripts.OnEnter(pin)")
        self.assertEqual(self.last_area(), "hover 200 %d" % self.lua.eval("OTHER"))
        self.lua.execute("pin.scripts.OnLeave(pin)")
        self.assertEqual(self.last_area(), "hover nil nil")

    # (every stitched zone's quests in one frame was a hitch: they're read a few a frame)

    def many_zones(self, clock=False):
        # twenty zones, a quest in each third; with `clock`, each read costs 1.2 ms of debugprofilestop
        self.usual_map()
        if clock:
            self.lua.execute("debugprofilestop = function() return clock end COST = 1.2")
        self.lua.execute("ManyZones(20)")

    def test_the_zones_are_read_a_few_a_frame(self):
        self.many_zones()
        self.lua.execute("mod:RefreshQuests()")
        self.assertEqual(self.lua.eval("reads"), 0, "zones read before the reader's first frame")
        frames = self.lua.eval("Frames()")
        self.assertEqual(self.lua.eval("reads"), 20, "each zone read once")
        self.assertLessEqual(self.lua.eval("mostReads"), 3)
        self.assertEqual(frames, 7)
        self.assertEqual(len(self.ids()), 6)

    def test_a_frame_reads_zones_until_its_time_is_spent(self):
        # 3 ms a frame: the zone that crosses it is the frame's last
        self.many_zones(clock=True)
        self.lua.execute("Refresh()")
        self.assertEqual(self.lua.eval("mostReads"), 3)
        self.assertEqual(len(self.ids()), 6)

    def test_the_icons_stay_until_every_zone_is_read(self):
        self.many_zones()
        self.lua.execute("Refresh()")
        before = self.ids()
        self.lua.execute("QUESTS[2001] = { { questID = 999, x = 0.5, y = 0.5 } } mod:RefreshQuests() Frame()")
        self.assertEqual(self.ids(), before, "cleared, or half drawn, while the zones are read")
        self.lua.execute("Frames()")
        self.assertEqual(self.ids(), sorted(before + [999]))

    def test_nothing_is_read_while_the_map_is_closed(self):
        self.usual_map()
        self.lua.execute("shown = false Event('QUEST_LOG_UPDATE') FireTimers() Frames()")
        self.assertEqual(self.lua.eval("reads"), 0)
        self.lua.execute("shown = true Script('OnShow') FireTimers() Frames()")
        self.assertEqual(self.ids(), [200], "not read as the map opened")

    def test_closing_the_map_stops_a_reading_and_the_next_opening_reads(self):
        self.many_zones()
        self.lua.execute("mod:RefreshQuests() Frame()")
        read = self.lua.eval("reads")
        self.lua.execute("shown = false Script('OnHide') Frames()")
        self.assertEqual(self.lua.eval("reads"), read, "went on reading with the map closed")
        self.lua.execute("shown = true Script('OnShow') FireTimers() Frames()")
        self.assertEqual(len(self.ids()), 6)

    def test_a_change_while_reading_is_read_once_the_reading_is_done(self):
        self.many_zones()
        self.lua.execute("mod:RefreshQuests() Frame()")   # (zone 2001 read already)
        self.lua.execute("QUESTS[2001] = { { questID = 999, x = 0.5, y = 0.5 } } Event('QUEST_LOG_UPDATE') FireTimers()")
        self.lua.execute("Frames()")
        self.assertNotIn(999, self.ids())
        self.assertEqual(self.lua.eval("#timers"), 1, "no refresh asked for after the reading")
        self.lua.execute("FireTimers() Frames()")
        self.assertIn(999, self.ids())

    def test_a_steady_stream_of_quest_log_updates_cant_hold_the_icons_back(self):
        self.many_zones()
        self.lua.execute("mod:RefreshQuests()")
        for _ in range(10):
            self.lua.execute("Event('QUEST_LOG_UPDATE') FireTimers() Frame()")
        self.assertEqual(len(self.ids()), 6)

    def test_a_zone_that_errors_is_said_once_and_the_icons_are_kept(self):
        self.many_zones()
        self.lua.execute("Refresh() BOOM = 2010 Refresh()")
        self.assertEqual(self.lua.eval("#errors"), 1)
        self.assertEqual(len(self.ids()), 6)
        self.assertFalse(self.lua.eval("Frame()"), "still reading every frame after the error")

    def test_status_says_what_the_last_reading_cost(self):
        self.assertIn("not read yet", self.lua.eval("mod.QuestsStatus()"))
        self.many_zones(clock=True)
        self.lua.execute("Refresh()")
        self.assertEqual(self.lua.eval("mod.QuestsStatus()"),
                         "Quests from every zone: 20 zones read in 24 ms over 7 frames (the longest 3.6 ms).")

    def title(self):
        self.lua.execute("Refresh() pin = FirstShownPin() pin.scripts.OnEnter(pin) title = tip[1]")
        return self.lua.eval("title")

    def test_tooltip_title_has_the_level_as_blizzards_own_quest_icons(self):
        # (WoW Forever's DifficultyUtil.lua: Blizzard's QuestPinMixin:OnMouseEnter puts its title through it)
        self.usual_map()
        self.lua.execute('SetQuestTitleLevelAndDifficultyColor = function(id, title) return "[39+] " .. title end')
        self.assertEqual(self.title(), "[39+] Quest 200")

    def test_tooltip_title_without_the_games_level_helper_is_the_quests_name(self):
        self.usual_map()
        self.assertEqual(self.title(), "Quest 200")


if __name__ == "__main__":
    unittest.main()
