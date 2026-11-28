# Bakes what a city that comes in early (Orgrimmar) needs to sit in its zone's map:
#   MapBanner/<city uiMapID>.tga    the zone map's name banner for it ("ORGRIMMAR" on Durotar's),
#                                   cut from the zone's own overlay art, so Stitch.lua can keep
#                                   it over the city's map while the city fades in under it
#   MapBannerHole/<zone uiMapID>.tga  the zone's art without it (Stitch.lua draws the zone's own
#                                   art through this: the copy is the banner, so once you're
#                                   close it can go, leaving none of the zone's round the city)
#   MapCityMask/<city uiMapID>.tga  the city's own map cut down to the city (its plan, not the
#                                   blank parchment round it, which would cover the zone's
#                                   painting of the land about it), and its own name banner
#                                   where CITY_TITLES has it (its title up close)
# The cuts are traced by hand on the art (BANNERS, CITIES, CITY_TITLES: in its 1002 x 668 pixels),
# softened at the edge. Banners.lua also gets each city's zone (MapCityZones: the zone whose own land
# is under the city), where going out of the city goes.
# usage: python -P tools/map-preview/banners.py <db2 dir> <texture cache>
import os, re, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

here = os.path.dirname(os.path.abspath(__file__))
db2, cache = sys.argv[1:3]
sys.argv = ["render.py", db2, cache, os.path.join(cache, "_preview")]
g = {"__name__": "banners", "__file__": os.path.join(here, "render.py")}
src = open(os.path.join(here, "render.py"), encoding="utf-8").read()
exec(compile(src[:src.index("views = sys.argv[4:]")], "render", "exec"), g)
TEX = g["TEXDIR"]

# city -> its zone, and the banner's outline on the zone's art: rectangles and polygons
BANNERS = {
    "Orgrimmar": ("Durotar", [
        ("rect", (352, 10, 584, 55)),                                       # the plate
        ("poly", [(354, 24), (318, 26), (292, 30), (279, 40), (279, 54), (286, 66), (298, 74),
                  (310, 72), (306, 62), (318, 58), (354, 55)]),            # the left scroll end
        ("poly", [(582, 24), (620, 26), (648, 30), (661, 40), (662, 56), (656, 70), (646, 77),
                  (640, 72), (646, 62), (640, 55), (582, 55)]),            # the right one
    ]),    "Undercity": ("Tirisfal Glades", [
        ("rect", (540, 487, 696, 522)),                                     # the plate
        ("poly", [(541, 499), (520, 500), (500, 505), (489, 513), (487, 524), (492, 532),
                  (500, 535), (505, 528), (513, 521), (541, 521)]),        # the left scroll end
        ("poly", [(695, 499), (716, 500), (736, 505), (747, 513), (750, 524), (745, 532),
                  (737, 535), (731, 528), (723, 521), (695, 521)]),        # the right one
    ]),
    "Thunder Bluff": ("Mulgore", [
        ("rect", (340, 229, 458, 254)),                                     # the plate
        ("poly", [(341, 236), (326, 237), (318, 239), (312, 243), (309, 249), (311, 256),
                  (316, 261), (322, 262), (326, 258), (330, 252), (341, 253)]),   # the left scroll end
        ("poly", [(457, 236), (470, 237), (482, 239), (490, 244), (494, 250), (493, 258),
                  (489, 262), (484, 261), (482, 255), (476, 252), (457, 253)]),   # the right one
    ]),
    "Stormwind City": ("Elwynn Forest", [
        ("rect", (122, 123, 348, 170)),                                     # the plate
        ("poly", [(123, 133), (95, 136), (70, 142), (55, 155), (52, 170), (58, 185), (70, 194),
                  (85, 192), (82, 180), (95, 172), (123, 170)]),           # the left scroll end
        ("poly", [(347, 133), (380, 136), (405, 143), (420, 155), (424, 172), (418, 188), (405, 195),
                  (395, 190), (400, 178), (390, 172), (347, 170)]),        # the right one
    ]),
    # (Darnassus isn't cut: Teldrassil's banner lies across the foot of its map, so it stays over it at
    # every zoom, crisp, instead of showing through its fading edge; the city's own banner is under it)
    "Darnassus": ("Teldrassil", [
        ("rect", (167, 430, 351, 471)),                                     # the plate
        ("poly", [(168, 444), (150, 445), (132, 448), (120, 455), (115, 465), (120, 476),
                  (130, 482), (140, 480), (146, 472), (168, 471)]),        # the left scroll end
        ("poly", [(350, 444), (370, 445), (388, 448), (400, 455), (408, 467), (404, 480),
                  (396, 486), (386, 481), (380, 472), (350, 471)]),        # the right one
    ]),
}
# city -> its plan's outline on its own art: the valleys, the Drag and the gate (its banner, top
# left, is CITY_TITLES'; not the Horde emblem, bottom right)
CITIES = {
    "Orgrimmar": [(300, 205), (430, 200), (560, 172), (610, 80), (700, 30), (800, 40), (845, 120),
                  (830, 250), (760, 300), (655, 340), (630, 420), (600, 500), (575, 560), (575, 662),
                  (440, 662), (440, 600), (330, 618), (240, 565), (200, 515), (120, 505), (85, 420),
                  (125, 330), (230, 340), (320, 300)],
    # the harbour and its name, the canals, the districts and the Keep with its name (its banner, top right,
    # is CITY_TITLES'; not the Alliance emblem, bottom left), close round them at the top (Elwynn's hills)
    "Stormwind City": [(190, 40), (340, 40), (400, 70), (465, 90), (495, 125), (530, 170), (575, 180),
                       (625, 160), (730, 160), (770, 185), (820, 200), (870, 215), (915, 250), (915, 300),
                       (870, 310), (830, 320), (810, 340), (830, 370), (870, 440), (860, 480), (810, 500),
                       (810, 560), (800, 610), (720, 625), (620, 625), (560, 590), (480, 610), (400, 600),
                       (340, 560), (320, 600), (250, 600), (240, 480), (210, 400), (150, 330), (140, 290),
                       (85, 285), (85, 230), (140, 225), (140, 200)],
    # the ring and its quarters, the Ruins above, the Sewers (its banner, top left, is
    # CITY_TITLES'; not the Forsaken emblem, bottom left)
    "Undercity": [(120, 200), (170, 165), (300, 165), (350, 140), (430, 135), (430, 60), (470, 50),
                  (560, 45), (580, 35), (740, 35), (760, 55), (850, 55), (905, 95), (905, 200),
                  (870, 260), (880, 380), (910, 440), (900, 520), (830, 530), (760, 470), (660, 480),
                  (620, 520), (630, 600), (595, 625), (525, 625), (470, 610), (430, 560), (420, 470),
                  (420, 400), (450, 330), (400, 290), (330, 250), (270, 320), (170, 330), (110, 280)],
    # the four rises and the ground round them (its banner, top middle, is CITY_TITLES'; not the
    # Tauren emblem, bottom right)
    "Thunder Bluff": [(125, 110), (170, 80), (260, 72), (330, 95), (380, 130), (440, 100), (500, 110),
                      (540, 170), (600, 165), (650, 140), (700, 115), (800, 110), (865, 150), (875, 215),
                      (845, 280), (760, 300), (700, 290), (690, 340), (690, 420), (650, 470), (690, 520),
                      (695, 580), (660, 615), (560, 620), (505, 590), (495, 500), (470, 475), (420, 480),
                      (330, 475), (265, 450), (255, 395), (290, 350), (310, 295), (270, 255), (200, 245),
                      (140, 215), (115, 160)],
    # the wards round the Great Forge, the Gates (bottom left), Tinker Town and the tram (its banner,
    # bottom middle, is CITY_TITLES'; not the dwarves' emblem, bottom right). Under the mountain: its
    # zone's painting of the mountain shows round it, where its round fade let Dun Morogh's paint show
    # through the Mystic Ward, the Forlorn Cavern, the Hall of Explorers and the Gates
    "Ironforge": [(178, 112), (208, 98), (212, 14), (240, 6), (300, 8), (360, 3), (402, 8), (410, 22),
                  (470, 18), (545, 22), (568, 45), (596, 10), (672, 4), (705, 42), (760, 46), (795, 62),
                  (812, 120), (812, 192), (792, 232), (735, 238), (740, 288), (892, 290), (895, 412),
                  (812, 414), (760, 408), (748, 440), (752, 520), (778, 556), (790, 600), (772, 645),
                  (700, 655), (640, 652), (612, 628), (600, 600), (340, 598), (300, 580), (250, 602),
                  (190, 620), (150, 600), (110, 548), (140, 492), (148, 440), (172, 390), (178, 300),
                  (182, 200), (172, 150)],
}
# city -> its own name banner's outline on its own art, kept in its cut: up close it's the city's
# title, and its zone's banner for it (MapBanner, bigger, over the city) goes as the city comes in
CITY_TITLES = {
    "Orgrimmar": [(218, 160), (240, 152), (298, 150), (298, 140), (527, 140), (527, 150), (560, 154),
                  (566, 168), (556, 180), (527, 190), (300, 193), (252, 199), (226, 196), (215, 180)],
    "Stormwind City": [(522, 78), (540, 66), (570, 64), (600, 64), (600, 43), (830, 43), (830, 64), (870, 64),
                       (900, 70), (910, 90), (905, 108), (890, 112), (870, 100), (830, 92), (600, 92), (560, 100),
                       (540, 112), (525, 108), (518, 92)],
    "Undercity": [(30, 95), (45, 84), (108, 80), (108, 63), (338, 63), (338, 80), (400, 84), (415, 95),
                  (412, 118), (395, 129), (338, 119), (110, 119), (50, 129), (32, 118)],
    "Thunder Bluff": [(322, 58), (340, 50), (398, 48), (398, 32), (627, 32), (627, 48), (680, 52), (698, 64),
                      (702, 82), (694, 100), (680, 98), (668, 86), (627, 80), (398, 80), (350, 84), (340, 96),
                      (325, 92), (318, 74)],
    "Ironforge": [(318, 622), (330, 606), (360, 598), (400, 597), (400, 586), (623, 586), (623, 598), (660, 599),
                  (690, 608), (699, 625), (690, 642), (665, 648), (623, 640), (400, 640), (340, 648), (320, 640)],
}
# cities whose cut also takes in their zone's banner for them (BANNERS, moved onto their own art): where
# the zone's base art under it isn't its overlay's colour (Mulgore's is bare parchment under its green),
# the city's own map covers the hole the banner leaves once it's gone
COVER_BANNER = {"Thunder Bluff"}
# cities whose plan runs into the art's torn frame (Ironforge's wards, top and bottom; Orgrimmar's gate, at
# the foot of its art): their cut fades out inside it, as a kept banner's does, not at the art's rectangle
IN_FRAME = {"Ironforge", "Orgrimmar"}
CITY_SOFT = 50                  # art px over which a city's cut fades (out from its outline: the plan stays whole)
TITLE_FRAME = (10, 28)          # art px from the art's edge where a kept banner's cut (IN_FRAME: a plan's) is gone / whole (its torn frame)
# another language's banners where they're wider than the English (traced on that client's art, run with
# OPENMAP_LOCALE / OPENMAP_WOW on its install and a texture cache of its own): Mulgore's "PENHASCO DO TROVÃO"
# runs 40 art px further right than "THUNDER BLUFF", past the English cut and hole. The others fit them
LOCALE = os.environ.get("OPENMAP_LOCALE", "enUS")
ENGLISH = LOCALE[:2] == "en"
BANNERS_LOCALE = {
    "ptBR": {
        "Thunder Bluff": ("Mulgore", [
            ("rect", (340, 229, 498, 254)),                                 # the plate
            ("poly", [(341, 236), (326, 237), (318, 239), (312, 243), (309, 249), (311, 256),
                      (316, 261), (322, 262), (326, 258), (330, 252), (341, 253)]),   # the left scroll end
            ("poly", [(497, 236), (510, 237), (522, 239), (530, 244), (534, 250), (533, 258),
                      (529, 262), (524, 261), (522, 255), (516, 252), (497, 253)]),   # the right one
        ]),
    },
}

def pow2(n):
    p = 16
    while p < n: p *= 2
    return p

os.makedirs(os.path.join(TEX, "MapBanner"), exist_ok=True)
os.makedirs(os.path.join(TEX, "MapCityMask"), exist_ok=True)
os.makedirs(os.path.join(TEX, "MapBannerHole"), exist_ok=True)
by_name = {m["name"]: m for m in g["maps"]}
def cut_banner(city, zone, shapes, sub=""):
    """the zone's banner for the city cut from its overlay art (MapBanner<sub>/<city>) and the hole it leaves
    (MapBannerHole<sub>/<zone>): (city id, zone id, x, y, w, h, city)"""
    c, z = by_name[city], by_name[zone]
    art = (np.clip(g["overlay_canvas"](z["art"]), 0, 1) * 255).astype(np.uint8)
    mask = Image.new("L", (1002, 668), 0)
    d = ImageDraw.Draw(mask)
    for kind, shape in shapes:
        if kind == "rect": d.rectangle(shape, fill=255)
        else: d.polygon(shape, fill=255)
    mask = np.asarray(mask.filter(ImageFilter.GaussianBlur(1.2))).astype(np.float32) / 255
    mask *= art[..., 3] / 255.0                         # (only where the overlay art is)
    hole = Image.fromarray(((1 - mask) * 255).astype(np.uint8)).resize((256, 256), Image.LANCZOS)
    Image.merge("RGBA", (Image.new("L", (256, 256), 255),) * 3 + (hole,)).save(os.path.join(TEX, "MapBannerHole" + sub, "%d.tga" % z["id"]))
    ys, xs = np.nonzero(mask > 0.01)
    x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    w, h = pow2(x1 - x0), pow2(y1 - y0)
    out = np.zeros((h, w, 4), np.uint8)
    out[: y1 - y0, : x1 - x0, :3] = art[y0:y1, x0:x1, :3]
    out[: y1 - y0, : x1 - x0, 3] = (mask[y0:y1, x0:x1] * 255).astype(np.uint8)
    Image.fromarray(out, "RGBA").save(os.path.join(TEX, "MapBanner" + sub, "%d.tga" % c["id"]))
    print("banner", city, "on", zone, "at", (int(x0), int(y0)), "size", (w, h))
    return (c["id"], z["id"], x0, y0, w, h, city)

rows = [cut_banner(city, zone, shapes) for city, (zone, shapes) in (BANNERS.items() if ENGLISH else [])]

def soft_cut(poly):
    """an outline filled, grown and blurred: whole inside, fading out over CITY_SOFT past it"""
    mask = Image.new("L", (1002, 668), 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    mask = mask.filter(ImageFilter.MaxFilter(2 * (CITY_SOFT // 3) + 1))     # (grown, so the fade starts outside it)
    return np.asarray(mask.filter(ImageFilter.GaussianBlur(CITY_SOFT / 3))).astype(np.float32)

# a banner near the art's edge (Undercity's): its cut fades out inside the art's torn frame, not at
# the art's rectangle (a straight line)
ys_, xs_ = np.mgrid[0:668, 0:1002]
from_edge = np.minimum(np.minimum(xs_, 1001 - xs_), np.minimum(ys_, 667 - ys_)).astype(np.float32)
INSIDE_FRAME = np.clip((from_edge - TITLE_FRAME[0]) / (TITLE_FRAME[1] - TITLE_FRAME[0]), 0, 1)

def banner_on_city(city, banner=None):
    """the zone's banner for the city (BANNERS, or another language's), its outline moved onto the city's own art"""
    zone, shapes = banner or BANNERS[city]
    (cl, cr, ct, cb), (zl, zr, zt, zb) = by_name[city]["rect"], by_name[zone]["rect"]
    to = lambda x, y: ((zl + x / 1002 * (zr - zl) - cl) / (cr - cl) * 1002, (zt + y / 668 * (zb - zt) - ct) / (cb - ct) * 668)
    for kind, s in shapes:
        yield [to(*p) for p in ([(s[0], s[1]), (s[2], s[1]), (s[2], s[3]), (s[0], s[3])] if kind == "rect" else s)]

def city_cut(city, poly, banner=None, sub=""):
    c = by_name[city]
    m_ = soft_cut(poly)
    if city in IN_FRAME: m_ = m_ * INSIDE_FRAME
    if city in CITY_TITLES: m_ = np.maximum(m_, soft_cut(CITY_TITLES[city]) * INSIDE_FRAME)
    if city in COVER_BANNER:
        for s_ in banner_on_city(city, banner): m_ = np.maximum(m_, soft_cut(s_) * INSIDE_FRAME)
    mask = Image.fromarray(np.clip(m_ + 0.5, 0, 255).astype(np.uint8)).resize((256, 256), Image.LANCZOS)
    Image.merge("RGBA", (Image.new("L", (256, 256), 255),) * 3 + (mask,)).save(os.path.join(TEX, "MapCityMask" + sub, "%d.tga" % c["id"]))
    print("city cut", city)
    return (c["id"], city)

BANNERS_LUA = os.path.join(g["WM"], "Banners.lua")
LOCALE_HEAD = "\n-- other languages' banners"
def locale_section(text):
    """Banners.lua's other languages' part (ns.MapBannerLocales), kept as it is when the rest is written"""
    i = text.find(LOCALE_HEAD)
    return text[i:] if i >= 0 else ""

if not ENGLISH:
    # another language: only its own banners (BANNERS_LOCALE), in <folder>/<locale>/, and its part of Banners.lua
    sub = os.sep + LOCALE
    for d_ in ("MapBanner", "MapBannerHole", "MapCityMask"):
        os.makedirs(os.path.join(TEX, d_ + sub), exist_ok=True)
        for f in os.listdir(os.path.join(TEX, d_ + sub)):
            if f.endswith(".tga"): os.remove(os.path.join(TEX, d_ + sub, f))
    rows_, cuts_ = [], []
    for city, banner in BANNERS_LOCALE.get(LOCALE, {}).items():
        rows_.append(cut_banner(city, banner[0], banner[1], sub))
        if city in COVER_BANNER: cuts_.append(city_cut(city, CITIES[city], banner, sub))
    text = open(BANNERS_LUA, encoding="utf-8").read()
    old = locale_section(text)
    have = dict(re.findall(r"^ns\.MapBannerLocales\.(\w+) = (\{.*?^\})\n", old, re.M | re.S))
    have[LOCALE] = "\n".join([
        "{",
        "\tbanners = { %s }," % ", ".join("[%d] = { %d, %d, %d, %d, %d }" % tuple(int(v) for v in r[:6]) for r in rows_),
        "\tholes = { %s }," % ", ".join("[%d] = true" % r[1] for r in rows_),
        "\tcuts = { %s }," % ", ".join("[%d] = true" % c_[0] for c_ in cuts_),
        "}"])
    out_ = text[:len(text) - len(old)] if old else text
    out_ += (LOCALE_HEAD + " where they're wider than the English (banners.py's BANNERS_LOCALE): [locale] =\n"
             "-- { banners = { [city] = { zone, x, y, w, h } }, holes = { [zone] = true }, cuts = { [city] = true } }, in\n"
             "-- Media/Textures/MapBanner/<locale>/<city>, MapBannerHole/<locale>/<zone> and MapCityMask/<locale>/<city>\n"
             "ns.MapBannerLocales = {}\n")
    for loc in sorted(have):
        out_ += "ns.MapBannerLocales.%s = %s\n" % (loc, have[loc])
    open(BANNERS_LUA, "w", encoding="utf-8", newline="\n").write(out_)
    print("banners for", LOCALE, [r[6] for r in rows_])
    sys.exit(0)

cut = [city_cut(city, poly) for city, poly in CITIES.items()]

# each city's zone: the one whose own land (its painted land, not the frame round it, render.py's
# own_land) lies under the city's middle. A city's map is its continent's child in the game's
# tables, so going out from it (right-click, Map/WorldMap.lua) would skip the zone it's in
cities = [m for m in g["zones"] if not g["reveal"].get(m["art"])]
lands = [m for m in g["zones"] if g["reveal"].get(m["art"])]
homes = []
for c in cities:
    l, r, t, b = c["rect"]
    cu, cv = (l + r) / 2, (t + b) / 2
    best = None
    for z in lands:
        zl, zr, zt, zb = z["rect"]
        if not (zl <= cu <= zr and zt <= cv <= zb): continue
        land = g["own_land"](z)
        h, w = land.shape[:2]
        px, py = int((cu - zl) / (zr - zl) * w), int((cv - zt) / (zb - zt) * h)
        share = float(np.mean(land[max(0, py - 6):py + 7, max(0, px - 6):px + 7]))
        if share > 0.05 and (not best or share > best[0]): best = (share, z)
    if best:
        homes.append((c["id"], best[1]["id"], c["name"], best[1]["name"]))
        print("city", c["name"], "in", best[1]["name"])

keep = locale_section(open(BANNERS_LUA, encoding="utf-8").read()) if os.path.exists(BANNERS_LUA) else ""
with open(BANNERS_LUA, "w", encoding="utf-8", newline="\n") as fh:
    fh.write("-- City banners: [city uiMapID] = { zone uiMapID, x, y, width, height }: the zone's name banner for\n")
    fh.write("-- the city, at (x, y) in the zone's art pixels, in Media/Textures/MapBanner/<city> (width x height).\n")
    fh.write("-- Generated by tools/map-preview/banners.py; regenerate rather than edit.\n\nlocal _, ns = ...\n\nns.MapBanners = {\n")
    for cid, zid, x0, y0, w, h, city in rows:
        fh.write("\t[%d] = { %d, %d, %d, %d, %d },   -- %s\n" % (cid, zid, x0, y0, w, h, city))
    fh.write("}\n\n-- zones whose own art is drawn without that banner (Media/Textures/MapBannerHole/<zone>)\nns.MapBannerHoles = {\n")
    for cid, zid, x0, y0, w, h, city in rows:
        fh.write("\t[%d] = true,   -- (%s's banner)\n" % (zid, city))
    fh.write("}\n\n-- cities whose own map is cut down to the city (Media/Textures/MapCityMask/<city>)\nns.MapCityCuts = {\n")
    for cid, city in cut:
        fh.write("\t[%d] = true,   -- %s\n" % (cid, city))
    fh.write("}\n\n-- ... and whose cut keeps their own name banner: their zone's banner for them goes as they come in\nns.MapCityTitles = {\n")
    for cid, city in cut:
        if city in CITY_TITLES: fh.write("\t[%d] = true,   -- %s\n" % (cid, city))
    fh.write("}\n\n-- each city's zone, whose own land is under the city's middle: [city uiMapID] = zone uiMapID\nns.MapCityZones = {\n")
    for cid, zid, city, zone in sorted(homes):
        fh.write("\t[%d] = %d,   -- %s in %s\n" % (cid, zid, city, zone))
    fh.write("}\n" + keep)
