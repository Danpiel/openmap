"""Navigation behavior checks in Lua 5.1; run with python tools/offline-test/navigation.py."""
from pathlib import Path
import unittest

from lupa.lua51 import LuaRuntime


ROOT = Path(__file__).resolve().parents[2] / "OpenMap"


class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            zone, playerU, playerV = 1, .5, .5
            mod = { defaults = {}, db = {}, char = {} }
            ns = {
                MapStitch = { Rect = function() return 0, 1, 0, 1 end },
                L = setmetatable({}, { __index = function(_, key) return key end }),
            }
            function ns:GetModule() return mod end
            C_Map = {
                GetBestMapForUnit = function() return zone end,
                GetPlayerMapPosition = function()
                    if playerU then return { x = playerU, y = playerV } end
                end,
            }
            function mod.ToWorld(_, x, y) return x, y end
            function mod.ViewNow() return .5, .5, 4 end
            function mod.HostMap() return 1 end
            function mod.ViewHalfExtents() return .1, .05 end
            function mod.IsStitched() return true end
            function mod.FitZoom() return 8 end
            function mod.Glide(u, v, zoom) target = { u, v, zoom } end
            function ns:Print(text) message = text end
        """)
        # Use the same secret-safe position reads and finite checks as in game.
        core = (ROOT / "Core.lua").read_text(encoding="utf-8")
        self.lua.execute(core[core.index("local Safe = {}"):core.index("-- Events:")])
        self.lua.execute((ROOT / "Map/Nav.lua").read_text(encoding="utf-8"),
                         "OpenMap", self.lua.globals().ns)
        self.lua.execute("""
            function options()
                local opts = {}
                mod:NavOptions(opts,
                    function(info) return mod.db[info[#info]] end,
                    function(info, value) mod.db[info[#info]] = value end,
                    function() return false end)
                return opts
            end
        """)

    def test_one_exclusive_choice(self):
        self.lua.execute("""
            local opts = options()
            assert(opts.reopenView.type == 'select')
            assert(not opts.rememberView and not opts.rememberViewInView)
            local count = 0
            for _ in pairs(opts.reopenView.values) do count = count + 1 end
            assert(count == 5)
            for _, mode in ipairs({ 'player', 'zoom', 'inzone', 'always', 'visible' }) do
                opts.reopenView.set({ 'reopenView' }, mode)
                assert(opts.reopenView.get({ 'reopenView' }) == mode)
            end
        """)

    def test_last_outdoor_position_is_remembered_without_a_viewport(self):
        self.lua.execute("""
            function mod.FitZoom() error('no map viewport at login') end
            playerU, playerV, zone = .3, .7, 1454
            mod.RememberOutsideInstance()
            assert(mod.outsideInstanceView[1] == .3 and mod.outsideInstanceView[2] == .7)
            assert(mod.outsideInstanceView[3] == 1454)
            playerU = nil
            mod.RememberOutsideInstance()
            assert(mod.outsideInstanceView[1] == .3, 'unknown position overwrote outdoor fallback')
        """)

    def test_saved_preferences_migrate(self):
        for old, expected in [('', 'player'), ('rememberView=true', 'always'),
                              ("reopenView='zone'", 'always'),
                              ('rememberView=false', 'player'),
                              ('rememberView=true,rememberViewInView=true', 'visible')]:
            with self.subTest(old=old):
                self.lua.execute(f"""
                    mod.db = {{ {old} }}
                    local opt = options().reopenView
                    assert(opt.get({{ 'reopenView' }}) == '{expected}')
                    assert(mod.db.reopenView == '{expected}')
                    assert(mod.db.rememberView == nil and mod.db.rememberViewInView == nil)
                """)

    def test_visible_mode_checks_both_axes_across_zones(self):
        self.lua.execute("""
            mod.db.reopenView = 'visible'
            mod.RememberView(mod.ViewNow())
            zone = 2
            assert(mod.SavedView() == .5)
            playerU = .61
            local u, v, zoom = mod.SavedView()
            assert(u == playerU and v == playerV and zoom == 8)
            playerU, playerV = .5, .56
            u, v, zoom = mod.SavedView()
            assert(u == playerU and v == playerV and zoom == 8)
            playerV = .5
            assert(mod.SavedView() == .5)
        """)

    def test_no_position_reopens_where_you_left_it_but_a_quest_map_never(self):
        # (inside a dungeon there's nowhere to centre on: the view you left the map at, whatever the choice,
        # not Blizzard's whole continent each time; a map put up for a quest still shows as Blizzard shows it)
        self.lua.execute("""
            for _, mode in ipairs({ 'visible', 'player', 'zoom', 'inzone' }) do
                mod.db.reopenView = mode
                playerU = .5
                mod.RememberView(mod.ViewNow())
                playerU = nil
                local u, v, zoom = mod.SavedView()
                assert(u == .5 and v == .5 and zoom == 4, mode)
                assert(mod.SavedView(999) == nil, mode)
            end
            playerU = .5
            mod.db.reopenView = 'player'
            local u, v, zoom = mod.SavedView()
            assert(zoom == 8)                       -- (a position again: centred on you, at your zone's fit)
        """)

    def test_always_mode_restores_across_zones_outside_previous_view(self):
        self.lua.execute("""
            mod.db.reopenView = 'always'
            mod.RememberView(mod.ViewNow())
            playerU = .8
            assert(mod.SavedView() == .5)
            zone = 2
            local u, v, zoom = mod.SavedView(2)
            assert(u == .5 and v == .5 and zoom == 4)
            assert(mod.SavedView(999) == nil)
        """)

    def test_a_view_that_is_not_one_is_never_reopened(self):
        # (#260 #261: a NaN view, from a map 0 px across, saved as it closed left it blank on reopening)
        self.lua.execute("""
            local F = ns.Safe.Finite
            assert(F(1, 0, -2.5) and not F(0 / 0) and not F(1 / 0) and not F(-1 / 0) and not F(nil) and not F(1, 0 / 0))
            mod.db.reopenView = 'always'
            mod.RememberView(mod.ViewNow())
            mod.RememberView(0 / 0, 0 / 0, 46.58)
            local u, v, zoom = mod.SavedView()
            assert(u == .5 and v == .5 and zoom == 4)
            mod.RememberView(.5, .5, 1 / 0)
            u, v, zoom = mod.SavedView()
            assert(zoom == 4)
        """)

    def test_inzone_mode_opens_on_the_whole_zone(self):
        # (#143: the zone you're in, in the middle at its fitting zoom, wherever you are in it)
        self.lua.execute("""
            mod.db.reopenView = 'inzone'
            mod.RememberView(mod.ViewNow())
            playerU, playerV = .8, .7
            local u, v, zoom = mod.SavedView()
            assert(u == .5 and v == .5 and zoom == 8)
            assert(mod.SavedView(999) == nil)
            assert(mod.SavedView(nil, true) == nil)   -- (not a saved view: Blizzard's own opening isn't moved again)
        """)

    def test_player_mode_never_restores(self):
        self.lua.execute("""
            mod.db.reopenView = 'player'
            mod.RememberView(mod.ViewNow())
            playerU, playerV = .8, .7
            local u, v, zoom = mod.SavedView()
            assert(u == playerU and v == playerV and zoom == 8)
            assert(mod.SavedView(999) == nil)
        """)

    def test_first_open_centers_on_player(self):
        self.lua.execute("""
            playerU, playerV = .8, .7
            local u, v, zoom = mod.SavedView(1)
            assert(u == playerU and v == playerV and zoom == 8)
        """)

    # in a cave the map draws underground: Close.lua's S.CaveZoomAt stood in for (the zoom where its map is up,
    # for a view of half extents hu, hv at zoom 1), and the game's IsIndoors
    CAVE = """
        indoors, caveZoom = true, 60
        function IsIndoors() return indoors end
        function ns.MapStitch.CaveZoomAt(u, v, hu, hv) asked = { u, v, hu, hv } return caveZoom end
    """

    def test_in_a_cave_the_map_opens_where_its_map_is_up(self):
        # (WoW Forever's map tables have no cave maps: you're in the zone, whose fit left the cave a speck)
        self.lua.execute(self.CAVE + """
            function mod.ViewHalfExtents(zoom) return .4 / zoom, .2 / zoom end
            mod.db.reopenView = 'player'
            playerU, playerV = .8, .7
            local u, v, zoom = mod.SavedView(1)
            assert(u == playerU and v == playerV and zoom == 60, tostring(zoom))
            assert(asked[1] == .8 and asked[2] == .7 and asked[3] == .4 and asked[4] == .2, 'the view at zoom 1')
            indoors, asked = false, nil             -- on the ground over it: the zone, no cave looked for
            assert(select(3, mod.SavedView(1)) == 8 and asked == nil)
            indoors, caveZoom = true, nil           -- indoors with no cave (an inn): the zone
            assert(select(3, mod.SavedView(1)) == 8)
            caveZoom = 0 / 0                        -- (the map 0 px across yet: never a view that isn't one, #260)
            assert(select(3, mod.SavedView(1)) == 8)
            caveZoom = 1 / 0
            assert(select(3, mod.SavedView(1)) == 8)
            caveZoom = 5                            -- (up at the zone's fit already: never further out than that)
            assert(select(3, mod.SavedView(1)) == 8)
            caveZoom = 60
            assert(mod.SavedView(999) == nil)       -- a map put up for a quest: as Blizzard shows it
            mod.RememberView(mod.ViewNow())
            assert(mod.SavedView(nil, true) == nil) -- (not put up again a frame later: OnMapShown's, saved views only)
        """)

    def test_in_a_cave_the_other_choices_stand(self):
        # (your zone, always remember: as chosen; remember while visible opens on you, in a cave where its map
        # is up, only once you're out of the view it kept)
        self.lua.execute(self.CAVE + """
            playerU, playerV = .5, .5
            mod.RememberView(mod.ViewNow())                       -- (the view kept: .5, .5 at 4)
            mod.db.reopenView = 'inzone'
            local u, v, zoom = mod.SavedView(1)
            assert(u == .5 and v == .5 and zoom == 8, 'your zone: ' .. zoom)
            mod.db.reopenView = 'always'
            playerU = .9
            u, v, zoom = mod.SavedView(1)
            assert(u == .5 and zoom == 4, 'always remember: ' .. zoom)
            mod.db.reopenView = 'visible'
            playerU = .55                           -- (still in the view kept)
            u, v, zoom = mod.SavedView(1)
            assert(u == .5 and zoom == 4, 'remember while visible: ' .. zoom)
            playerU = .9                            -- (out of it: on you)
            u, v, zoom = mod.SavedView(1)
            assert(u == .9 and zoom == 60, 'on you, in the cave: ' .. zoom)
        """)

    def test_keep_zoom_in_a_cave_opens_where_its_map_is_up_and_keeps_yours(self):
        # (Center on player, keep zoom: further in for a cave too; the zoom kept for after it stays yours, the
        # cave's would stay on outside it)
        self.lua.execute(self.CAVE + """
            mod.db.reopenView = 'zoom'
            view = { .5, .5, 4 }
            function mod.ViewNow() return view[1], view[2], view[3] end
            assert(select(3, mod.SavedView(1)) == 60, 'none kept yet: the cave')
            view[3] = 60 mod.RememberView(mod.ViewNow())
            indoors = false
            assert(select(3, mod.SavedView(1)) == 8, 'out of it: the fit it would have opened at')
            view[3] = 10 mod.RememberView(mod.ViewNow())          -- (a zoom of yours kept: 10)
            indoors = true
            assert(select(3, mod.SavedView(1)) == 60, 'in the cave')
            assert(select(3, mod.SavedView(nil, true)) == 60, 'put back a frame later as it opened (OnMapShown)')
            view[3] = 60 mod.RememberView(mod.ViewNow())
            assert(select(3, mod.SavedView(1)) == 60, 'in the cave again')
            view[3] = 60 mod.RememberView(mod.ViewNow())
            mod.db.reopenView = 'always'
            assert(select(3, mod.SavedView(1)) == 60, 'always remember: the view it closed at')
            mod.db.reopenView = 'zoom'
            indoors = false
            assert(select(3, mod.SavedView(1)) == 10, 'out of it: yours again')
            view[3] = 100 mod.RememberView(mod.ViewNow())         -- (yours further in than the cave's: yours, and kept as it closes)
            indoors = true
            assert(select(3, mod.SavedView(1)) == 100, 'yours, further in')
            view[3] = 120 mod.RememberView(mod.ViewNow())
            indoors = false
            assert(select(3, mod.SavedView(1)) == 120, 'the zoom it closed at')
            indoors, caveZoom = true, 200           -- (a cave further in than yours: the cave's)
            assert(select(3, mod.SavedView(1)) == 200, 'a cave further in')
            view[3] = 200 mod.RememberView(mod.ViewNow())
            assert(mod.SavedView(999) == nil)       -- then a map opened for a quest, zoomed there: that zoom kept
            view[3] = 30 mod.RememberView(mod.ViewNow())
            indoors = false
            assert(select(3, mod.SavedView(1)) == 30, "after a quest's map: the zoom it closed at")
        """)

    def test_keep_zoom_a_zoom_chosen_in_a_cave_is_kept_after_it(self):
        self.lua.execute(self.CAVE + """
            mod.db.reopenView = 'zoom'
            mod.RememberView(.5, .5, 12)
            assert(select(3, mod.SavedView(1)) == 60)
            mod.RememberView(.5, .5, 20)                    -- zoomed out to 20 in the cave
            indoors = false
            assert(select(3, mod.SavedView(1)) == 20, 'out of it: the zoom it closed at')
            indoors = true
            assert(select(3, mod.SavedView(1)) == 60)
            mod.RememberView(.5, .5, 58)                    -- left about at the cave's
            indoors = false
            assert(select(3, mod.SavedView(1)) == 20, "out of it: yours from before the cave")
        """)

    def test_follow_mode_opening_view_is_whole(self):
        self.lua.execute("""
            mod.db.reopenView = 'zoom'
            function mod.FollowOpenView() return .3, .4, 7 end
            local u, v, zoom = mod.SavedView(1)
            assert(u == .3 and v == .4 and zoom == 7, tostring(v) .. ' ' .. tostring(zoom))
            assert(mod.SavedView(nil, true) == nil)
            mod.FollowOpenView = nil
        """)

    def test_find_me_can_preserve_zoom(self):
        self.lua.execute("""
            mod:FindMe(true)
            assert(target[1] == playerU and target[2] == playerV and target[3] == 4)
            mod:FindMe()
            assert(target[3] == 8)
        """)

    def test_existing_hearthstone_name_does_not_pick_a_map_position(self):
        self.lua.execute("""
            GetBindLocation = function() return 'Thunderbrew Distillery' end
            local function unexpected() error('looked up a point from its name alone') end
            ns.MapStitch.Rect, C_Map.GetBestMapForUnit = unexpected, unexpected
            assert(mod.HearthstoneTip() == 'Hearthstone bound to Thunderbrew Distillery.')
            mod:FindHearthstone()
            assert(not target and not mod.char.hearthstone)
            assert(message:find('Thunderbrew Distillery', 1, true) and message:find('Position unknown', 1, true))
            GetBindLocation = function() return '' end
            mod:FindHearthstone()
            assert(not target and message == mod.HearthstoneTip() and message:find('unavailable'))
        """)

    def test_hearthstone_rebind_and_character_switch(self):
        self.lua.execute("""
            local name, first = 'An Inn', mod.char
            GetBindLocation = function() return name end
            local S = ns.MapStitch
            function S.PinSet(kind) return kind end
            function S.ClearPinSet() end
            function S.AddPin(set, u, v)
                assert(set == 'ping')
                ping = { u, v }
                return { EnableMouse = function(_, on) assert(not on) end }
            end
            C_Timer = { NewTimer = function(_, _) return { Cancel = function() end } end }
            function mod.ToWorld(id, x, y) return id / 10 + x / 10, y end

            mod:RememberHearthstone() -- before the map has been built
            mod:BuildNav()
            local function check(id, x, y)
                mod:FindHearthstone()
                local u, v = mod.ToWorld(id, x, y)
                assert(target[1] == u and target[2] == v)
                assert(ping[1] == u and ping[2] == v)
                assert(not mod.db.hearthstone)
            end
            zone, playerU, playerV = 2, .2, .4
            check(1, .5, .5)

            mod.char = {}
            target, ping = nil, nil
            mod:FindHearthstone() -- same name, different character
            assert(not target and not ping)
            mod:RememberHearthstone()
            check(2, .2, .4)
            mod.char = first
            check(1, .5, .5)

            mod:RememberHearthstone() -- same name, different place
            check(2, .2, .4)
            name, zone, playerU = 'Another Inn', 3, .7
            mod:RememberHearthstone()
            check(3, .7, .4)
            assert(mod.HearthstoneTip() == 'Hearthstone bound to Another Inn.')

            name, target, ping = 'A bind changed while OpenMap was off', nil, nil
            mod:FindHearthstone()
            assert(not target and not ping and not mod.char.hearthstone)
        """)

    def test_unavailable_hearthstone_coordinates_clear_the_old_point(self):
        self.lua.execute("""
            GetBindLocation = function() return 'An Inn' end
            local secret = {}
            function issecretvalue(value) return value == secret end
            for _, x in ipairs({ 0 / 0, math.huge, -0.5, 1.5, secret, false, 0 }) do
                playerU, playerV = .5, .5
                mod:RememberHearthstone()
                assert(mod.char.hearthstone)
                playerU, playerV = x, 0
                mod:RememberHearthstone()
                assert(not mod.char.hearthstone)
                mod:FindHearthstone()
                assert(not target and message:find('Position unknown', 1, true))
            end
        """)

    def test_map_menu_choices_are_exclusive(self):
        self.lua.execute((ROOT / "Map/Panel.lua").read_text(encoding="utf-8"),
                         "OpenMap", self.lua.globals().ns)
        self.lua.execute("""
            -- Reach the real menu rows without building game frames.
            local function upvalue(fn, wanted)
                for i = 1, 100 do
                    local name, value = debug.getupvalue(fn, i)
                    if name == wanted then return value end
                    if not name then break end
                end
                error('Missing menu function: ' .. wanted)
            end
            local rows = upvalue(upvalue(mod.RefreshPanel, 'Fill'), 'Rows')()
            local choices = {}
            for _, row in ipairs(rows) do
                assert(row.id ~= 'rememberView')
                if row.id and row.id:match('^reopenView%.') then
                    choices[#choices + 1] = row
                end
            end
            assert(#choices == 5)
            function mod:Refresh() end
            for _, selected in ipairs(choices) do
                selected[3](true)
                local checked = 0
                for _, row in ipairs(choices) do
                    if row[2]() then checked = checked + 1 end
                end
                assert(checked == 1 and selected[2]())
                selected[3](false)
                assert(selected[2]()) -- the current choice cannot be deselected
            end
        """)

    def test_terrain_rows_and_star(self):
        # (#268) all-zoom belongs to The map, not Up close, and is starred onto the map's
        # buttons like any other setting; there is no separate toggle setting
        self.lua.execute("ns.MapMinimapLOD = { [0] = {}, [1] = {} }")
        self.lua.execute((ROOT / "Map/Panel.lua").read_text(encoding="utf-8"),
                         "OpenMap", self.lua.globals().ns)
        self.lua.execute("""
            local function upvalue(fn, wanted)
                for i = 1, 100 do
                    local name, value = debug.getupvalue(fn, i)
                    if name == wanted then return value end
                    if not name then break end
                end
                error('Missing menu function: ' .. wanted)
            end
            local rows = upvalue(upvalue(mod.RefreshPanel, 'Fill'), 'Rows')()
            local section, allRow, allSection
            for _, row in ipairs(rows) do
                if not row[2] then
                    if row[1] == 'The map' then section = 'map' end
                    if row[1] == 'Up close' then section = 'close' end
                end
                if row[1] == 'Terrain view from the whole world' then allRow, allSection = row, section end
                assert(row[1] ~= 'Terrain toggle on the map', 'no separate toggle row')
            end
            assert(allRow and allSection == 'map', 'all-zoom is in The map')
            assert(allRow.id == 'terrainAll', 'the row can be starred')
            function mod:Refresh() end
            mod.db.terrainAll, mod.db.terrainView = false, true
            assert(allRow[2]() == false)
            allRow[3](true)
            assert(mod.db.terrainAll == true and mod.db.terrainView == true)
            allRow[3](false)
            assert(mod.db.terrainAll == false and mod.db.terrainView == true)
            -- (starred, the row itself is the button: get/set are the setting's)
            mod.db.favorites = { 'find', 'pin', 'terrainAll', 'quill' }
            local entries = upvalue(upvalue(mod.RefreshPanel, 'RefreshFavorites'), 'Entries')
            local fav = entries()['terrainAll']
            assert(fav and fav[1] == 'Terrain view from the whole world' and fav.id == 'terrainAll')
        """)


class GroupPinTests(unittest.TestCase):
    def setUp(self):
        self.lua = lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute(Path(__file__).with_name("stub.lua").read_text(encoding="utf-8"))
        lua.execute("""
            mod = { defaults = {}, db = { group = true }, char = {} }
            ns = {
                Media = { tex = "", path = "addon/" },
                Safe = {
                    Call = function(fn, ...) return fn(...) end,
                    Value = function(value) return value end,
                    XY = function(p) return p.x, p.y end,
                    IsSecret = function() return false end,
                },
                L = setmetatable({}, { __index = function(_, key) return key end }),
                GetModule = function() return mod end,
            }
            first = { guid = "Player-1-0010", x = .101, y = .101 }
            second = { guid = "Player-1-0011", x = .121, y = .121 }
            roster = { party1 = first, party2 = second }
            UnitExists = function(unit) return roster[unit] ~= nil end
            UnitIsUnit = function(unit, other) return unit == other end
            UnitGUID = function(unit) return roster[unit].guid end
            UnitName = function(unit) return roster[unit].name or unit end
            IsInGroup = function() return true end
            IsInRaid = function() return roster.raid1 ~= nil end
            C_Map.GetBestMapForUnit = function() return 3 end
            C_Map.GetPlayerMapPosition = function(_, unit) return roster[unit] end
            mod.ToWorld = function(_, x, y) return x, y end
            mod.IsStitched = function() return true end
            mod.HostMap = function() return ns.MapStitch.WORLD end
            GameTooltip.ownerChanges = 0
            function GameTooltip:SetOwner(owner)
                self.owner = owner
                self.ownerChanges = self.ownerChanges + 1
            end
            function GameTooltip:IsOwned(owner) return self.owner == owner end
            function GameTooltip:ClearLines() self.lines = {} end
            function GameTooltip:AddLine(text) self.lines[#self.lines + 1] = text end
        """)
        for name in ("Stitch", "Nav"):
            lua.execute((ROOT / f"Map/{name}.lua").read_text(encoding="utf-8"),
                        "OpenMap", lua.globals().ns)
        lua.execute("""
            C_Map.GetMapArtLayers = function() return { { layerWidth = 100, layerHeight = 100 } } end
            C_Map.GetMapRectOnMap = function() return 0, 1, 0, 1 end
            assert(ns.MapStitch.Build(CreateFrame("Frame"), 100, 80, 2000))
            mod:BuildNav()
        """)

    def test_hovered_pin_moves_in_place_and_follows_the_member(self):
        self.lua.execute("""
            mod.RefreshGroup()
            local set = ns.MapStitch.GetPinSet("group")
            local function pinFor(unit)
                for _, pin in ipairs(set.pins) do
                    if pin.unit == unit then return pin end
                end
            end
            local a, b = assert(pinFor("party1")), assert(pinFor("party2"))
            local enter, leave = a:GetScript("OnEnter"), a:GetScript("OnLeave")
            local anchor, cell = a.anchor, a:GetParent()
            local hides = 0
            a:HookScript("OnHide", function() hides = hides + 1 end)
            enter(a)
            assert(GameTooltip:IsOwned(a) and GameTooltip:IsShown())

            mod.RefreshGroup()
            assert(pinFor("party1") == a and pinFor("party2") == b and hides == 0,
                "an unchanged refresh recycled a group button")
            first.x = .102
            mod.RefreshGroup()
            assert(pinFor("party1") == a and a.anchor == anchor and hides == 0)
            assert(a.u == first.x and a.v == first.y)
            local _, _, _, x, y = anchor:GetPoint()
            assert(x == first.x * 100 and y == -first.y * 100)
            assert(a:GetScript("OnEnter") == enter and a:GetScript("OnLeave") == leave)
            assert(GameTooltip:IsOwned(a) and GameTooltip:IsShown())

            first.x = .145
            mod.RefreshGroup()
            assert(pinFor("party1") == a and a.anchor == anchor and hides == 0)
            assert(a:GetParent() ~= cell and a.u == first.x)
            assert(GameTooltip:IsOwned(a) and GameTooltip:IsShown())

            GameTooltip:SetOwner(b)
            leave(a)
            assert(GameTooltip:IsOwned(b) and GameTooltip:IsShown())
            enter(a)

            roster = { raid1 = second, raid2 = first }
            mod.RefreshGroup()
            assert(pinFor("raid2") == a and pinFor("raid1") == b and hides == 0)
            roster.raid2 = nil
            mod.RefreshGroup()
            assert(#set.pins == 1 and pinFor("raid1") == b and hides == 1)
            assert(not a:IsShown() and not GameTooltip:IsShown())
        """)

    def test_hovered_fallback_updates_the_name_when_a_slot_is_reused(self):
        self.lua.execute("""
            first.guid, first.name = nil, "First member"

            mod.RefreshGroup()
            local set = ns.MapStitch.GetPinSet("group")
            local pin = set.pins[1]
            local hides = 0
            pin:HookScript("OnHide", function() hides = hides + 1 end)
            pin:GetScript("OnEnter")(pin)
            assert(GameTooltip.lines[1] == "First member")

            roster.party1 = { name = "Replacement member", x = .102, y = .101 }
            mod.RefreshGroup()
            assert(set.pins[1] == pin and pin.u == .102 and hides == 0)
            assert(GameTooltip:IsShown() and GameTooltip:IsOwned(pin) and GameTooltip.ownerChanges == 1)
            assert(GameTooltip.lines[1] == "Replacement member",
                "the hovered pin still shows the previous occupant's name")
        """)

    def _setup_native_map(self, reject_map=False):
        self.lua.globals().reject_native_map = reject_map
        self.lua.execute("""
            local host, stockHost = 3, 3
            first.zone, second.zone = host, 4
            C_Map.GetBestMapForUnit = function(unit) return roster[unit].zone end
            C_Map.GetPlayerMapPosition = function(mapID, unit)
                local member = roster[unit]
                if member and member.zone == mapID then return member end
            end
            mod.HostMap = function() return host end
            nativeIconScale = 1
            mod.NativeGroupIconScale = function() return nativeIconScale end
            ns.RegisterEvent = function() end
            ns.Print = function() end

            worldMap = CreateFrame("Frame")
            worldMap:Hide()
            worldMap.ScrollContainer = CreateFrame("Frame", nil, worldMap)
            local canvas = CreateFrame("Frame", nil, worldMap.ScrollContainer)
            stockPin = CreateFrame("Frame", nil, canvas)
            stockPin:SetFrameLevel(73)
            stockPin.GetFrameStrata = function() return "HIGH" end
            stockPin.GetUiMapID = function() return stockHost end
            stockPin.SetUiMapID = function(_, mapID) stockHost = mapID end
            worldMap.SetMapID = function(_, mapID) host = mapID end
            worldMap.OnMapChanged = function(_, deferStockPin)
                if not deferStockPin then stockPin:SetUiMapID(host) end
            end
            worldMap.GetCanvas = function() return canvas end
            local canvasScale = 2
            worldMap.GetCanvasScale = function() return canvasScale end
            worldMap.OnCanvasScaleChanged = function(_, scale) canvasScale = scale end
            worldMap.EnumeratePinsByTemplate = function(_, template)
                return next, template == "GroupMembersPinTemplate" and { [stockPin] = true } or {}
            end

            local createFrame = CreateFrame
            CreateFrame = function(kind, ...)
                local frame = createFrame(kind, ...)
                if kind == "UnitPositionFrame" then
                    ringFrame = frame
                    frame.SetFrameStrata = function(self, strata) self.strata = strata end
                    frame.GetFrameStrata = function(self) return self.strata or "MEDIUM" end
                    frame.SetUiMapID = function(self, mapID)
                        if not reject_native_map then self.mapID = mapID end
                    end
                    frame.GetUiMapID = function(self) return self.mapID end
                    frame.ClearUnits = function(self) self.units = {} end
                    frame.AddUnit = function(self, unit, asset, width, height)
                        assert(asset:sub(-13) == "GroupRing.tga")
                        assert(width == 16 * nativeIconScale / worldMap:GetCanvasScale() and height == width)
                        self.unitWidth = width
                        self.units[#self.units + 1] = unit
                    end
                    frame.FinalizeUnits = function() end
                    frame.EnableMouse = function(self, enabled) self.mouseEnabled = enabled end
                end
                return frame
            end
            mod:SetupNav(worldMap)
            group = ns.MapStitch.GetPinSet("group")
        """)

    def test_native_ring_uses_stock_layer_and_keeps_stitched_fallback(self):
        self._setup_native_map()
        self.lua.execute("""
            local function checkNativeRing()
                assert(ringFrame and ringFrame:IsShown())
                assert(#ringFrame.units == 1 and ringFrame.units[1] == "party1")
                assert(#group.pins == 1 and group.pins[1].unit == "party2")
                local fallback = group.pins[1]
                assert(fallback.Ring:GetWidth() == 16 and fallback.RingGap == nil and fallback:GetWidth() == 12)
            end

            worldMap:Show()
            checkNativeRing() -- the ring is present before the first update
            assert(ringFrame:GetParent() == worldMap:GetCanvas())
            assert(ringFrame:GetFrameLevel() == stockPin:GetFrameLevel() - 1)
            assert(ringFrame:GetFrameStrata() == stockPin:GetFrameStrata())
            assert(ringFrame.mouseEnabled == false)

            RunOnUpdate(.016)
            worldMap:Hide()
            assert(not ringFrame:IsShown())
            worldMap:Show()
            checkNativeRing()
            RunOnUpdate(.016)

            worldMap:Hide()
            stockPin:Hide()
            worldMap:Show()
            assert(not ringFrame:IsShown() and #group.pins == 2)
            stockPin:Show()
            RunOnUpdate(.016)
            checkNativeRing() -- retry as soon as Blizzard has prepared the pin
            assert(#ERRORS == 0, ERRORS[1])
        """)

    def test_native_ring_tracks_the_applied_stock_icon_size(self):
        self._setup_native_map()
        self.lua.execute("""
            worldMap:Show()
            local ring = ringFrame
            assert(ring.unitWidth == 8)

            mod.db.iconScale = .6
            mod.RefreshNativeRingLayout()
            assert(ring.unitWidth == 8) -- the stock size has not changed yet
            nativeIconScale = .6
            mod.RefreshNativeRingLayout()
            assert(ringFrame == ring and math.abs(ring.unitWidth - 4.8) < 1e-6)

            nativeIconScale = 2
            mod.RefreshNativeRingLayout()
            assert(ringFrame == ring and ring.unitWidth == 16)
        """)

    def test_native_ring_resizes_on_canvas_scale_change(self):
        self._setup_native_map()
        self.lua.execute("""
            worldMap:Show()
            local ring, fallback = ringFrame, group.pins[1]
            assert(ring.unitWidth == 8)
            worldMap:OnCanvasScaleChanged(4)
            assert(ringFrame == ring and ring.unitWidth == 4 and group.pins[1] == fallback)
            local units = ring.units
            worldMap:OnCanvasScaleChanged(4)
            assert(ring.units == units)
            worldMap:OnCanvasScaleChanged(2)
            assert(ringFrame == ring and ring.unitWidth == 8 and group.pins[1] == fallback)

            units = ring.units
            stockPin:SetFrameLevel(74)
            mod.RefreshNativeRingLayout()
            assert(ring:GetFrameLevel() == 73 and ring.units == units)
            worldMap:SetMapID(nil) -- stitching stops while Blizzard's map stays open
            mod.RefreshNativeRingLayout()
            assert(not ring:IsShown() and worldMap:IsShown() and stockPin:IsShown())
        """)

    def test_native_ring_returns_on_the_first_update_after_a_host_switch(self):
        self._setup_native_map()
        self.lua.execute("""
            C_Map.GetMapRectOnMap = function(id)
                if id == 4 then return .1, .2, .1, .2 end
                return 0, 1, 0, 1
            end
            first.x = .7
            worldMap:Show()
            RunOnUpdate(.016) -- advance past the opening refresh
            local ring = ringFrame
            assert(ring:IsShown() and ring:GetUiMapID() == 3 and ring.units[1] == "party1")

            worldMap:SetMapID(4)
            worldMap:OnMapChanged(true) -- the stock group pin still reports the old map here
            assert(#group.pins == 1 and group.pins[1].unit == "party2")
            stockPin:SetUiMapID(4)
            RunOnUpdate(.016)

            assert(ringFrame == ring and ring:IsShown() and ring:GetUiMapID() == 4,
                "the native ring missed the first frame after the stock pin changed maps")
            assert(#ring.units == 1 and ring.units[1] == "party2")
            assert(#group.pins == 1 and group.pins[1].unit == "party1")
            assert(#ERRORS == 0, ERRORS[1])
        """)

    def test_city_handoff_keeps_the_ring_and_uses_fallback_outside(self):
        self._setup_native_map()
        self.lua.execute("""
            C_Map.GetMapRectOnMap = function(id)
                if id == 4 then return .1, .2, .1, .2 end
                return 0, 1, 0, 1
            end
            first.x, first.y = .15, .15
            second.x, second.y, second.zone = .7, .7, 3
            local cityPosition
            local position = C_Map.GetPlayerMapPosition
            C_Map.GetPlayerMapPosition = function(id, unit)
                if id == 4 and unit == "party1" then return cityPosition end
                return position(id, unit)
            end

            worldMap:Show()
            RunOnUpdate(.016)
            local ring = ringFrame
            assert(#ring.units == 2 and #group.pins == 0)
            worldMap:SetMapID(4)
            worldMap:OnCanvasScaleChanged(2) -- the stock pin still has the old map ID
            worldMap:OnMapChanged()
            assert(ringFrame == ring and ring:IsShown() and ring:GetUiMapID() == 4)
            assert(#ring.units == 1 and ring.units[1] == "party1")
            assert(#group.pins == 1 and group.pins[1].unit == "party2")

            local units = ring.units
            RunOnUpdate(.016)
            assert(ring.units == units and #group.pins == 1)
            cityPosition = { x = .5, y = .5 }
            NOW = NOW + .03
            RunOnUpdate(.03)
            assert(ring.units == units and #group.pins == 1)

            worldMap:SetMapID(3)
            worldMap:OnMapChanged()
            assert(ringFrame == ring and ring:IsShown() and ring:GetUiMapID() == 3)
            assert(#ring.units == 2 and #group.pins == 0)

            cityPosition = nil
            worldMap:SetMapID(4)
            worldMap:OnMapChanged()
            RunOnUpdate(.016)
            NOW = NOW + .11
            RunOnUpdate(.11)
            assert(not ring:IsShown() and #group.pins == 2)
            assert(#ERRORS == 0, ERRORS[1])
        """)

    def test_same_map_position_gap_keeps_native_outline(self):
        self._setup_native_map()
        self.lua.execute("""
            local position = C_Map.GetPlayerMapPosition
            local missing = false
            C_Map.GetBestMapForUnit = function() return 4 end
            C_Map.GetPlayerMapPosition = function(id, unit)
                if id == 4 then return roster[unit] end
                if missing and unit == "party1" then return end
                return position(id, unit)
            end
            worldMap:Show()
            RunOnUpdate(.016)
            local ring, fallback = ringFrame, group.pins[1]
            local units = ring.units
            missing = true
            NOW = NOW + .501
            RunOnUpdate(.501)
            assert(ring:IsShown() and ring.units == units and #group.pins == 1 and group.pins[1] == fallback)
            missing = false
            NOW = NOW + .021
            RunOnUpdate(.021)
            assert(ring:IsShown() and ring.units == units and #group.pins == 1 and group.pins[1] == fallback)
            assert(#ERRORS == 0, ERRORS[1])
        """)

    def test_same_map_position_retries_expire_independently(self):
        self._setup_native_map()
        self.lua.execute("""
            C_Map.GetMapRectOnMap = function(id)
                if id == 3 then return 0, .5, 0, .5 end
                return 0, 1, 0, 1
            end
            local positions = { party1 = first, party2 = second }
            C_Map.GetBestMapForUnit = function() return 4 end
            C_Map.GetPlayerMapPosition = function(id, unit)
                if id == 3 then return positions[unit] end
                if id == 4 then return roster[unit] end
            end
            local function advance(elapsed)
                NOW = NOW + elapsed
                RunOnUpdate(elapsed)
            end
            worldMap:Show()
            advance(.016)
            local ring = ringFrame
            assert(#ring.units == 2 and #group.pins == 0)
            positions.party1 = nil
            advance(.501)
            assert(#ring.units == 2 and #group.pins == 0)
            advance(.08)
            positions.party2 = nil
            advance(.02)
            advance(.005)
            assert(#ring.units == 1 and ring.units[1] == "party2")
            assert(#group.pins == 1 and group.pins[1].unit == "party1")
            second.x = .7 -- its other map now proves it is outside the host
            advance(.021)
            assert(not ring:IsShown() and #group.pins == 2)
            assert(#ERRORS == 0, ERRORS[1])
        """)

    def test_rejected_native_map_keeps_stitched_pins(self):
        self._setup_native_map(reject_map=True)
        self.lua.execute("""
            worldMap:Show()
            assert(ringFrame and not ringFrame:IsShown())
            assert(#group.pins == 2)
            assert(group.pins[1].unit == "party1" and group.pins[2].unit == "party2")
            assert(stockPin:IsShown())
        """)


if __name__ == "__main__":
    unittest.main()
