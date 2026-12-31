# SPDX-License-Identifier: GPL-3.0-or-later
"""The client's quest shows, monster cast sights and state sights: game.exe's own functions against the models below.

    uv run python client_shows.py check [N] [SEED] [KIND ...]   # N cases a kind: models against game.exe, the differences
    uv run python client_shows.py inc [N] [SEED] [KIND ...]     # the cases and game.exe's lines, for a C++ test
    uv run python client_shows.py mutations                    # MUTANTS' defects, one at a time: each must differ

A case is `id kind seed_lo seed_hi time d28 d2c x y level walls told way`. x, y: what the kind's second unit (the control, the
object, the target) stands off the first by; walls 1: subtiles by `blocked` are not free. The answer is
`id kind | event ... | seed_lo seed_hi`, an event being
    made:row:x,y:to:frames[:key=value...]   FUN_004cd540: its spot off the first unit's, its aim off its spot (or
                                            unit / own / none), its Range when it's given one, then what's set on it
    self:key=value                          what's set on the first unit
    shake:power,rise,hold,fall              FUN_00476a80
Hooked, not the claim: the unit finders, position, age, frames and data getters, the room and wall tests, the standard
step FUN_004d30c0 and the maker, whose request block is what's compared. The seed draws, the tables and every sum are
game.exe's; the Missiles and Skills rows are the 1.14d .bin files'.
"""
# gaps-runs: 004c5470, 004c7480, 004cc950, 004cd2d0, 004cdb40, 004cdc30, 004ce320, 004ce420, 004ce4b0, 004ce530
# gaps-runs: 004ce650, 004ce850, 004cea00, 004cecc0, 004ced60, 004d16c0, 004d1820, 004d1890, 004d19d0, 004d1bd0
# gaps-runs: 004d1d70, 004d1fa0, 004d2190, 004d2520, 004d2610, 004d2990, 004d3c40, 004d4180, 004d4bb0, 004d5310
# gaps-runs: 004d59e0, 004d63e0, 004d6590, 004d65e0, 004d6680, 004d6d40, 004d6fa0, 004d7690, 004d7710, 004d7880
# gaps-runs: 004d7930, 004d7e00, 004d8000, 004e0a40, 004e1320, 004e1400, 004e14d0, 004e1620, 004e1770, 004e1a20
# gaps-runs: 004e21d0, 004e2530, 004e27c0, 004e2d40, 004e3170, 004e31c0, 004e3ab0, 004e3eb0, 004efdf0, 004f0350
# gaps-runs: 004f04f0, 004f0590, 004f0650, 004f0710, 004f0830, 004f0b50, 004f0e30, 004f0f30, 004f2260, 004f2450
# gaps-runs: 004f25a0, 0063e7e0
import struct
import sys

from _mutants import mutant, report

MASK = 0xFFFFFFFF
AT_X, AT_Y = 1000, 2000
KINDS = {}


def signed(value):
    value &= MASK
    return value - (1 << 32) if value >> 31 else value


def cut(value, by):
    """C's division."""
    return abs(value) // by * (1 if value >= 0 else -1)


def blocked(x, y):
    return (x * 7 + y * 13) % 5 < 2


class Seed:
    def __init__(self, low, high=666):
        self.low, self.high = low & MASK, high & MASK

    def next(self):
        both = self.low * 0x6AC690C5 + self.high
        self.low, self.high = both & MASK, both >> 32
        return self.low

    def __call__(self, below):
        if below < 1:
            return 0
        return self.next() & (below - 1) if below & (below - 1) == 0 else self.next() % below


class Show:
    """What a model writes: the same events the harness reads off game.exe."""

    def __init__(self, case, rows):
        self.__dict__.update(case)
        self.seed, self.rows, self.events = Seed(case["low"], case["high"]), rows, []

    def make(self, row, x=0, y=0, to="own", frames="", **sets):
        self.events.append({"row": row, "x": x, "y": y, "to": to, "frames": frames, **{key: value for key, value in sets.items() if value is not None}})
        return self.events[-1]

    def own(self, **sets):
        self.events += [{"self": key, "value": value} for key, value in sets.items()]

    def shake(self, *values):
        self.events.append({"shake": values})

    def skill_byte(self, skill, offset):
        return self.tables["skills"][skill * 572 + offset]

    def free(self, x, y):
        return not (self.walls and blocked(AT_X + x, AT_Y + y))

    def col(self, row, offset, form="<h"):
        return struct.unpack_from(form, self.rows, row * 420 + offset)[0]


def text(events):
    out = []
    for event in events:
        if "shake" in event:
            out.append("shake:" + ",".join(map(str, event["shake"])))
        elif "self" in event:
            out.append(f"self:{event['self']}={event['value']}")
        else:
            more = "".join(f":{key}={value}" for key, value in sorted(event.items()) if key not in ("row", "x", "y", "to", "frames"))
            to = event["to"] if isinstance(event["to"], str) else "%d,%d" % event["to"]
            out.append(f"made:{event['row']}:{event['x']},{event['y']}:{to}:{event['frames']}{more}")
    return " ".join(out)


def kind(address, row, time=(0, 300), real=(), second=None, **more):
    def keep(model):
        KINDS[model.__name__] = dict(address=address, row=row, time=time, real=real, second=second, model=model, **more)
        return model
    return keep


# ---- the quest shows ------------------------------------------------------------------------------------------------
@kind(0x4D6680, 373, (8, 12), (0x4D19D0,), second=(2, 376))
def hellforge_control(show):
    """Client do 38: 14 pieces fly out at age 10."""
    if show.time != 10:
        return
    for x, y in zip((-4, 2, 4, -3, -2, 3, 5, -3, -5, 5, -6, -1, 0, 6), (6, 4, -4, -2, 1, 7, 0, 3, -4, -3, 4, -5, 5, -3)):
        apart = (abs(x) + 2 * abs(y) if x >= y else abs(y) + 2 * abs(x)) >> 1
        show.make(374, to=(x, y), frames=cut(show.col(374, 0x96) * apart, 6), thrown=1, d28=show.d28, d2c=show.seed(35) + 10)
    show.shake(4, 80, 80, 400)


@kind(0x4D1820, 374)
def hellforge_hit42(show):
    show.make(375, d28=show.d28)


@kind(0x4D1890, 375)
def hellforge_hit43(show):
    show.make(376, frames=show.col(373, 0x96), pace=0, d28=show.d28, d2c=show.seed(35) + 10)


@kind(0x4D65E0, 376, real=(0x4D16C0,), second=(2, 376), counts=(0, 1, 9))
def hellforge_spirits(show):
    """Client do 40."""
    left = show.d2c
    if left == 0:
        show.make(377, pos=(0, 0, 0), vel=(0, 0, 2), accel=(0, 0, 0), d28=-show.x, d2c=-show.y)
        left = show.seed(35) + 10
    show.own(d2c=left - 1)


@kind(0x4D6590, 377, (6, 37))
def hellforge_spirit(show):
    """Client do 41: its pull is raw, 1/8 unit a frame."""
    if show.time == 8:
        show.own(raw_accel=(0, 0, 0x100), rate=show.col(377, 0x1A1, "B") * 8)
    elif show.time == 35:
        show.own(rate=show.col(377, 0x1A1, "B") * 32)


@kind(0x4D7710, 606, (0, 200), (0x4D2190, 0x4D2400, 0x4CDB40))
def nihlathak_control(show):
    """Client do 62."""
    for _ in range(2):
        height, way = show.seed(125), show.seed(4)
        off_x, off_y = (1, 0, -1, 0)[way], (0, 1, 0, -1)[way]
        pick = show.seed(30)
        show.make(608 + pick if pick < 4 else 607, off_x, off_y, to=(off_y, -off_x), pos=(0, 0, height), d28=AT_X, d2c=AT_Y)
    if show.time > 60 and show.time % 20 == 0:
        x, y = 20 - show.seed(40), 20 - show.seed(40)
        if x == 0 and y == 0:
            x = show.seed(19) + 1
        show.make(285, to=(x, y), d28=x, d2c=y, pos=(0, 0, -10))
    if show.time == 25:
        show.make(618, 2, 2)
        show.make(617, 2, 2)


@kind(0x4D7880, 607, data="spot")
def nihlathak_swirl(show):
    """Client do 63: round the spot in its data (d28, d2c), a quarter turn on each frame."""
    show.own(aim=(AT_Y - show.d2c, -(AT_X - show.d28)))


@kind(0x4D7930, 625, (1, 480), (0x4D2520, 0x4CDB40), second=(2, 521), counts=(0, 1), left=True, far=True)
def baal_control(show):
    """Client do 64."""
    left = show.time
    over, every, on = next(entry for entry in ((420, 64, 0), (435, 20, 1), (470, 8, 1), (270, 5, 1), (0, 64, 0)) if entry[0] < left)
    if left % every == 0 and on:
        show.seed.next()
        show.make(626, to=(show.seed(40) - 20, show.seed(40) - 20), d28=77)
    show.own(d28=2 if left < 210 else 1)
    for at, row, off in ((325, 634, 0), (375, 633, 0), (425, 632, 0), (450, 631, 1)):
        if left == at:
            show.make(row, off, off)
    if show.d2c:
        debris(show, show.seed(10) - 5 + show.x, show.seed(10) - 5 + show.y)


def debris(show, x, y):
    """FUN_004d2520."""
    if show.free(x, y):
        show.make(635 + show.seed(3), x, y, frames=25, faces=1, pos=(0, 0, 250), vel=(0, 0, -10), rate=0x80)


@kind(0x4D7E00, 626, second=(3, 625), counts=(0, 0, 1, 2), told=(0, 4))
def baal_spirit(show):
    """Client do 65; the control's data28 is `told`, `half` is this one's unit id's second bit (77: 0)."""
    state = show.d2c
    if show.told != state and show.told >= 2 and show.seed(25) == 0:
        show.own(d2c=show.told)
        if show.told == 2:
            show.own(pace=0xF00, aim=(0x3B1F - AT_X, 0x170C - AT_Y))
    elif state == 0:
        if show.seed.next() % 10 == 0:
            show.own(d2c=1, pace=0xF00)
            if show.seed(2) != 0:
                show.own(vel=(0, 0, 1))
    elif state == 1 and (show.x or show.y):
        show.own(aim=(show.y, -show.x))


@kind(0x4D2610, 639, real=(0x4D2520,), answers={0x6505E0: lambda: 0})
def worldstone_shake(show):
    """Client do 66, on its owner."""
    if show.d28 == 0 or show.seed.next() & 0x3F == 0:
        show.shake(6, 2000, 3000, 2000)
        show.own(d28=1)
    if show.seed.next() % 10 == 0:
        debris(show, show.seed(60) - 30, show.seed(60) - 30)


@kind(0x4D8000, 528, (0, 210), (0x4D2990,))
def anya_centre(show):
    """Client do 54."""
    age = show.time
    if age == 0:
        show.make(532)
    if age < 110:
        for _ in range(8 if age < 50 else 5 if age < 80 else 1):
            show.make(597, 2, 2, pos=(50 - show.seed(100), 50 - show.seed(100), 0), vel=(0, 0, show.seed(8) + 2))
    if age == 5:
        show.shake(3, 600, 4000, 3000)
    if age < 200 and age % 7 == 0:
        for _ in range(4):
            x, y = 17 - show.seed(34), 17 - show.seed(34)
            if (-1 <= x <= 1 and y >= -1) or not show.free(x, y):
                continue
            show.make(615, x, y)
            show.make(616, x, y)
            break


@kind(0x4D7690, 602, (0, 500), (0x4D1FA0, 0x4CD2D0), counts=(0,), wait=True)
def overseer_control(show):
    """Client do 61; its owner's MonStats TransLvl gives the way (here `way`)."""
    wait = show.d28
    if wait == 0:
        row = 416 if show.seed.next() & 1 else 422
        across, along = ((0, 1), (1, 0), (1, 0), (-1, 0))[show.way]
        iso = lambda x, y: ((x - y) * 16, (x + y) * 8)
        show.make(row, show.seed(20) - 10, show.seed(20) - 10, pos=(*iso(-25 * across, -25 * along), 400), vel=(*iso(across, along), -16), stepped=1)
        age = show.time
        wait = 20 if age < 150 else 15 if age < 200 else 10 if age < 225 else 5 if age < 375 else 25
    show.own(d28=wait - 1)


@kind(0x4D6D40, 350, (0, 520), left=True, second=(2, 149))
def sun_control(show):
    """Client do 33."""
    left = show.time
    over, every, count = next(entry for entry in ((350, 10, 1), (300, 5, 1), (200, 4, 1), (175, 3, 1), (-1, 100, 0)) if entry[0] < left)
    if left % every == 0:
        for _ in range(count):
            away = [show.seed(10) - 5 for _axis in range(2)]
            x, y = (5 if abs(off) < 2 else off for off in away)
            show.make(351, 2 * x, 2 * y, d28=77)
    if left < 75:
        show.own(d28=3 if left < 25 else 2)
    if left < 2:
        show.own(overlay=(0xB6, 3), light=(60, 255, 255, 255, 255))


@kind(0x4D1D70, 351, second=(3, 350), left=True)
def sun_hit38(show):
    """Client hit 38, on no unit."""
    show.make(352, to=(show.x, show.y), frames=show.time, faces=1, d28=55)


@kind(0x4D6FA0, 352, second=(3, 350), counts=(0, 0, 1, 2, 3, 4), told=(0, 4), near=True)
def sun_ball(show):
    """Client do 34; the control's data28 is `told`."""
    state, told = show.d2c, show.told
    apart = distance(show.x, show.y)
    near = show.seed.next() % 5
    near = 1 if near < 2 else show.seed.next() % 5
    if state == told or told < 2:
        if apart < near and state == 0:
            show.own(d2c=1, vel=(0, 0, 1))
        elif state == 1:
            if show.x or show.y:
                show.own(aim=(show.y, -show.x), pace=0xA00)
        elif state == 3:
            show.own(aim=(show.x, show.y), pace=0x200)
        return
    show.own(d2c=told)
    if told == 2:
        show.own(pace=0, vel=(0, 0, 6), limit=(0, 0, show.seed(40) + 170), until_over=1, aim=(show.x, show.y))
        show.own(pace=0x300)
    elif told == 3:
        show.own(vel=(0, 0, -6), limit=(0, 0, show.seed(40)), until_over=0)
    elif told == 4:
        show.own(vel=(0, 0, 20), limit=(0, 0, 400), until_over=1)


def distance(x, y):
    """FUN_006416d0."""
    x, y = abs(x), abs(y)
    return (2 * max(x, y) + min(x, y)) >> 1


def drop_bolt(show, row, x, y, **more):
    """FUN_004ce4b0: its CltParam1 up, CltParam2 a frame."""
    height, step = show.col(row, 0x58, "<i"), show.col(row, 0x5C, "<i")
    show.make(row, x, y, pos=(0, 0, height), vel=(0, 0, -step), **{"frames": cut(height, step), **more})


@kind(0x4D4BB0, 288, (0, 300), (0x4CE320, 0x4CE4B0), left=True, stones=True)
def cairn_control(show):
    """Client do 24; the room holds two stones, `x`, `y` and its mirror off the control."""
    left, first = show.time, show.col(288, 0x58, "<i")
    if first < left < show.col(288, 0x96) - first and left % show.col(288, 0x5C, "<i") == 0:
        show.seed, reach = Seed(AT_X + left), show.col(288, 0x60, "<i")
        x = reach - 1 - show.seed(2 * (reach - 1))
        y = reach - 1 - show.seed(2 * (reach - 1))
        if show.free(x, y):
            drop_bolt(show, 384, x, y, faces=1)
    if not first < left < first + 125:
        return
    told = show.d28
    for number, (x, y) in ((201, (show.x, show.y)), (202, (-show.x, -show.y))):
        drop_bolt(show, 384, x, y)
        if left % 8:
            continue
        if told:
            sign = 1 if told == 201 else -1
            show.make(290, x, y, to=(sign * show.x - x, sign * show.y - y) if (sign * show.x, sign * show.y) != (x, y) else (0, 0), reach=1)
            if show.stones[told](4) != 0:
                continue
        told = number
        show.own(d28=number)


@kind(0x4D1BD0, 348, d2c_any=True)
def radament_hand(show):
    """Client hit 37, on no unit: data28 bolts, on {data2c, 666}, which becomes its own seed."""
    show.seed = Seed(show.d2c)
    for _ in range(show.d28):
        x = y = 0
        while x == 0 and y == 0:
            x, y = show.seed.next() % 20 - 10, show.seed.next() % 20 - 10
        show.make(349, to=(x, y), bolt=1)


@kind(0x4D5310, 307, (0, 330), (0x4CC950, 0x4CE850, 0x4CE650, 0x4CE530, 0x4CECC0, 0x4CEA00))
def andariel_control(show):
    """Client do 29."""
    age, end = show.time, show.col(307, 0x96)
    size = 1
    if 0x1D < age < 0x55:
        size = cut(age - 15, 4)
    elif 0x54 < age < end:
        size = 12 if age < end - 50 else 12 - cut(age - (end - 50), 4)
    if age > 10:
        spread = 7 * size
        for _ in range(min(spread, 8)):
            show.make(311, pos=(show.seed(spread) - spread // 2, show.seed(spread) - spread // 2, show.col(311, 0x58, "<i")),
                      vel=(0, 0, show.seed(show.col(311, 0x5C, "<i"))), accel=(0, 0, show.col(311, 0x60, "<i")))
        if age == 0x13B:
            show.own(sound=1)
        if age % (16 if size < 3 else 2) == 0:
            wide = 1 if size < 3 else 2 if size < 6 else 3 if size < 9 else 4
            x = y = 0
            if wide > 1:
                x, y = show.seed(wide) - wide // 2, show.seed(wide) - wide // 2
            show.make(310, x, y)
    if age % max(show.col(307, 0x58, "<i"), 1) == 0:
        x, y = show.seed(41) - 20, show.seed(41) - 20
        if x == 0 and y == 0:
            x = show.seed(20) + 1
        show.make(308, to=(x, y), d28=x, d2c=y)
    if age == 90:
        show.shake(8, 2000, 3000, 2000)
    if 116 <= age <= 314:
        if 201 <= age <= 224:
            fire_debris(show, 6)
            fire_debris(show, 6)
        elif age % 4 == 0:
            fire_debris(show, 20)


def fire_debris(show, radius):
    """FUN_004cea00."""
    row = 312 + show.seed(show.col(312, 0x1E) - 312 + 1)
    for _ in range(4):
        x, y = show.seed(2 * radius + 1) - radius, show.seed(2 * radius + 1) - radius
        if x * x + y * y <= radius * radius and show.free(x, y):
            twice = 2 if radius == 6 else 1
            show.make(row, x, y, pos=(0, 0, twice * show.col(row, 0x58, "<i")), vel=(0, 0, -twice * show.col(row, 0x5C, "<i")))
            return


# ---- missiles' own frames -------------------------------------------------------------------------------------------
@kind(0x4D3C40, 106, (0, 60), (0x4CE320, 0x4CE420), room=True)
def monster_blizzard(show):
    """Client do 10: the row on its seed first, then the spot on {its subtile x + its age, 666}, which becomes its seed."""
    first, last = show.col(106, 0x1E), show.col(106, 0x20)
    row = first + (show.seed(last - first + 1) if first < last else 0)
    levels = cut(show.level, max(show.col(106, 0x60, "<i"), 1))
    every, radius = max(show.col(106, 0x5C, "<i") - levels, 3), show.col(106, 0x58, "<i") + max(levels, 2)
    if show.time % every:
        return
    show.seed = Seed(AT_X + show.time)
    x = radius - 1 - show.seed(2 * (radius - 1))
    y = radius - 1 - show.seed(2 * (radius - 1))
    if show.free(x, y):
        drop_bolt(show, row, x, y, faces=1)


@kind(0x4D4180, 177, (1, 80), left=True, spider=True)
def finger_spider(show):
    """Client do 15; data28 is its level, 0 and down a trail's age."""
    count, left = show.d28, show.time
    if count <= -show.col(177, 0x5C, "<i"):
        show.own(gone=1)
        return
    if count < 1:
        show.own(d28=count - 1)
    if left % show.col(177, 0x60, "<i") == 0 and count > 0 and apart_units(show.x, show.y) < show.col(177, 0x64, "<i"):
        step = max(show.col(177, 0x68, "<i"), 1)
        show.own(aim=(step * ((show.x > 0) - (show.x < 0)), step * ((show.y > 0) - (show.y < 0))))
    if left % max(show.col(177, 0x58, "<i"), 1) == 0 and count > 0:
        show.make(177, pace=0, d28=0)


def apart_units(x, y, halves=0):
    """FUN_006416d0 with both sizes 1."""
    return distance(x, y)


@kind(0x4D63E0, 569, (0, 40), way=True)
def chaos_ice(show):
    """Client do 58, the server's do 35 (rules::swerved_way)."""
    if show.time % max(show.col(569, 0x38, "<i"), 1):
        return
    show.seed = Seed(show.d28)
    x, y = ((show.d2c & 0xFFFF) ^ 0x8000) - 0x8000, show.d2c >> 16
    side = -1 if show.seed.next() & 1 else 1
    to = cut(4 * x + side * y, 4) or 1, cut(4 * y - side * x, 4) or 1
    show.own(aim=to, d28=signed(show.seed.low), d2c=signed((to[1] << 16) + (to[0] & 0xFFFF)))


@kind(0x4D59E0, 461, (0, 80), calcs={0x138: 7, 0x13C: 6}, skill=234)
def eruption(show):
    """Client do 48, its calc1 7 and calc2 6: the server's spots, a wall mask 0x45."""
    if show.time % 6:
        return
    show.seed = Seed(AT_X + show.time)
    x, y = show.seed(12) - 6, show.seed(12) - 6
    if show.free(x, y):
        show.make(462, x, y, faces=1, floor=1)
        show.make(464, x, y, faces=1)


# ---- the monsters' casts --------------------------------------------------------------------------------------------
def at_target(game, case):
    return (case["level"],), {"ecx": game.first["at"], "edx": case["skill"]}


def cast(address, skill, calcs=None, **more):
    return kind(address, more.pop("row", 0), time=(0, 9), real=more.pop("real", ()), what=1, skill=skill, calcs=calcs or {}, call=at_target, **more)


@cast(0x4E1320, 177, {0x64: 15, 0x114: 3}, real=(0x4CED60,))
def fetish_aura(show):
    """Cltdo 53: FUN_004ced60's disc of curseeffectred, aurarange - 6 at the target point, one in cltcalc1."""
    radius = 9
    for y in range(-radius, radius + 1):
        for x in range(-radius, radius + 1):
            if x * x + y * y <= radius * radius and show.seed(3) == 0:
                start = show.seed(show.col(show.mis["curseeffectred"], 0x17C, "B"))
                show.make(show.mis["curseeffectred"], show.x + x, show.y + y, **{"in": start})


def flame(show, row, frames, pace):
    unlit = show.seed.next() & 3
    speed = show.col(row, 0x9A, "B") + pace[show.seed.next() % 5]
    show.make(row, to=(show.x, show.y), pace=speed << 8, unlit=1 if unlit else None, frames=frames,
              rate=cut(show.col(row, 0x178, "B") << 8, frames), points=frames)


@cast(0x4E1620, 178, {0x138: 0}, real=(0x4E14D0, 0x4E1400))
def breath(show):
    """Cltdo 54: two flames; each a pick, a light and a pace. calc1 0: its Param2 - 1 + level frames."""
    for _ in range(2):
        row = 179
        row = show.mis["fetishinferno2"] if show.seed.next() & 1 else show.mis["fetishinferno1"]
        frames = min(max(show.col(row, 0x3C, "<i") - 1 + show.level, 1), 255)
        flame(show, row, frames, (-2, -1, 0, 1, 2))


@cast(0x4E1A20, 193, {0x138: 0, 0x114: 0}, real=(0x4E14D0, 0x4E1400), count=True)
def diablight(show):
    """Cltdo 56 (cltcalc1 0: one each do)."""
    show.own(node18=0)
    row = show.mis["diablight"]
    flame(show, row, min(max(show.col(row, 0x3C, "<i") - 1 + show.level, 1), 255), (-1, -3, -2, -1, 0))


@cast(0x4EFDF0, 282, {0x114: 8, 0x118: 4})
def imp_breath(show):
    """Cltdo 71 (cltcalc1 8, cltcalc2 4 here): a flame falling from that high to as far under the ground over its Param2 + 4 frames."""
    show.own(aim=(show.x, show.y))
    row = show.mis["impinfernoflame2"] if show.seed.next() & 1 else show.mis["impinfernoflame1"]
    speed = show.col(row, 0x9A, "B") + (-2, -1, 0, 1, 2)[show.seed.next() % 5]
    frames, height = 4 + show.col(row, 0x3C, "<i"), 8 + show.told
    show.make(row, to=(show.x, show.y), pace=speed << 8, points=frames, rate=cut(show.col(row, 0x178, "B") << 8, frames), frames=frames,
              pos=(0, 0, height), stepped=1, vel=(0, 0, cut(-2 * height, frames)))


@cast(0x4E1770, 192, {0x138: 4, 0x13C: 2})
def poison_nova(show):
    """Cltdo 55 (calc1 4, calc2 2 here): eight ways at Param1, then every calc2'th of the others at Param2."""
    row = show.mis["primepoisoncloud"]
    for way in range(0, 16, 2):
        show.make(row, to=ROUND16[way], pace=show.col(row, 0x38, "<i") << 6, loops=4)
    for way in range(1, 16, 2):
        show.make(row, to=ROUND16[way], pace=show.col(row, 0x3C, "<i") << 6, loops=4)


ROUND16 = tuple(zip((0, 1, 2, 2, 2, 2, 2, 1, 0, -1, -2, -2, -2, -2, -2, -1), (2, 2, 2, 1, 0, -1, -2, -2, -2, -2, -2, -1, 0, 1, 2, 2)))


@cast(0x4E21D0, 204)
def arcane_tower(show):
    """Cltdo 61."""
    row = show.mis["lightningtowernova"]
    for way in range(64):
        show.make(row, to=ROUND64[way], pace=(show.col(row, 0x9A, "B") << 8) + cut((show.col(row, 0x9B, "B") * show.level) << 8, 8), until_over=0, vel=(0, 0, -6), limit=(0, 0, 0), pos=(0, 0, 120))


QUARTER = (0, 2, 5, 8, 11, 14, 16, 19, 21, 23, 24, 26, 27, 28, 29, 29)
ROUND64_X = (*QUARTER, 30, *QUARTER[:0:-1], *(-off for off in QUARTER), -30, *(-off for off in QUARTER[:0:-1]))
ROUND64 = tuple(zip((*ROUND64_X[16:], *ROUND64_X[:16]), ROUND64_X))


@cast(0x4E2530, 214, real=(0x4C7480,))
def regurgitator(show):
    """Cltdo 63."""
    x, y = scatter_gore(show, show.mis["corpseexplosion"], 0, 0, 2, 1)
    scatter_gore(show, show.mis["bigblood1"], x, y, 4, 5)


def scatter_gore(show, row, x, y, spread, count):
    way, at = show.seed(4), (x, y)
    for _ in range(count):
        to = ((-16, -16), (-16, 16), (16, 16), (16, -16))[way]
        way = way + 1 & 3
        x, y = at[0] + show.seed(2 * spread) - spread, at[1] + show.seed(2 * spread) - spread
        show.make(row, x, y, to=to, faces=1, then="4c7470")
    return x, y


@cast(0x4E27C0, 213, real=(0x4C5470,))
def hell_meteor(show):
    """Cltst 44."""
    rows = show.mis
    down = dict(pos=(0, 0, 5625), vel=(0, 0, -25))
    show.make(rows["hellmeteordown"], show.x, show.y, **down)
    show.make(rows["hellmeteorball"], show.x, show.y, **down)
    show.make(rows["hellmeteorup"], vel=(0, 0, 15))
    show.make(rows["hellmeteorball"], vel=(0, 0, 15))
    show.make(rows["hellmeteorlaunch2"], rate=0x80)
    show.make(rows["hellmeteorlaunch1"], rate=0x80)


@cast(0x4EFDF0, 282, {0x114: 8, 0x118: 5}, rider=True)
def imp_inferno(show):
    """Cltdo 71 (cltcalc1 8, cltcalc2 5 here; `told` its own height)."""
    show.own(aim=(show.x, show.y))
    row, other = show.mis["impinfernoflame1"], show.mis["impinfernoflame2"]
    frames, height = 5 + show.col(row, 0x3C, "<i"), 8 + show.told
    rate = cut(show.col(row, 0x178, "B") << 8, frames)
    lands = cut(-2 * height, frames)
    pick = other if show.seed(2) else row
    speed = show.col(row, 0x9A, "B") + (-2, -1, 0, 1, 2)[show.seed.next() % 5]
    show.make(pick, to=(show.x, show.y), pace=speed << 8, points=frames, rate=rate, frames=frames, pos=(0, 0, height), stepped=1, vel=(0, 0, lands))


@cast(0x4F0350, 330)
def teleport_from(show):
    """Cltst 48."""
    show.make(show.mis["imp teleport"])


@cast(0x4F0650, 294, {0x114: 11}, real=(0x4F0590, 0x4F04F0))
def vine_attack(show):
    """Cltst 49 (cltcalc1 11 here)."""
    show.make(show.mis["vine beast attack"], face=24)
    for number in range(11):
        off = ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (-1, -1), (-1, 1), (1, -1))[number & 7]
        show.make(show.mis["vines"], show.x, show.y, to=off, then="4e2ed0")


@cast(0x4F0710, 301)
def stomp(show):
    """Cltdo 75."""
    show.shake(8, 200, 800, 600)


@cast(0x4F0830, 308, {0x138: 96}, real=(0x4C5470,))
def death_maul(show):
    """Cltdo 76: the trail, each piece `held` its frames."""
    trail, mauler = show.mis["death mauler trail"], show.mis["death mauler"]
    apart = max(distance_to(show.x, show.y), 1)
    step, late = max(show.col(trail, 0x38, "<i"), 1), max(show.col(trail, 0x3C, "<i"), 1)
    count, at = 0, step
    part_x, part_y = step * cut(show.x * 100, apart), step * cut(show.y * 100, apart)
    while at < apart:
        frames = show.col(trail, 0x96)
        show.make(trail, cut(part_x * (count + 1), 100), cut(part_y * (count + 1), 100), face=24, frames=frames + count * late, held=frames - count * late, hidden=1)
        count, at = count + 1, at + step
    frames = show.col(mauler, 0x96)
    show.make(mauler, show.x, show.y, rate=96, frames=frames + count * late, held=frames - count * late, hidden=1)


def distance_to(x, y):
    """FUN_006417f0."""
    x, y = abs(x), abs(y)
    return (2 * max(x, y) + min(x, y)) >> 1


@cast(0x4F0E30, 314, node=True)
def fenris_rage(show):
    """Cltdo 79: its node holds the corpse's subtile."""
    show.own(aim=(show.x, show.y))
    show.make(show.mis["corpseexplosion"], show.x, show.y)


@cast(0x4E3EB0, 50, {0x114: 10, 0x118: 5, 0x11C: 3}, counted=True, real=(0x4CDC30,))
def shiver_armor(show):
    """Cltactive 87: `d2c` its count."""
    show.own(node18=show.d2c + 1)
    if show.d2c % 10 == 0:
        x, y = show.seed(11) - 5, show.seed(11) - 5
        show.make(212, to=(x, y), thrown=1, reach=1, height=show.seed(3) or 30)


@cast(0x4F25A0, 266, {0x38: 5}, counted=True, real=(0x4F2260,), answers={0x639DF0: lambda: 1})
def blade_fury(show):
    """Cltdo 6 with its state on (prgcalc1 5 here), `d2c` its count."""
    if show.d2c < 1:
        show.make(show.mis["bladefragment2"], to=(show.x, show.y), pos=(0, 0, 15))
        show.own(node18=5)
    else:
        show.own(node18=show.d2c - 1)
    show.own(frame=show.skill_byte(266, 0x16) - 1)


@cast(0x4F2450, 266, noted={0x6251F0: 0x5000, 0x626E10: 0, 0x625CE0: 0, 0x6252D0: 0, 0x639DB0: 0}, answers={0x639DF0: lambda: 0, 0x6256B0: lambda: 0})
def blade_start(show):
    """Cltst 8, its state (12) off: a list of 20 frames, the do's count at 0."""
    show.own(call6251f0="0,2,20,1,77", node18=0, call626e10="77,20480,1", call625ce0="20480,%d" % 0x4F2440, call6252d0="20480,12", call639db0="77,12,1")


@cast(0x4F2450, 266, noted={0x6260B0: 0}, answers={0x639DF0: lambda: 1, 0x6256B0: lambda: 0x5000})
def blade_again(show):
    """Cltst 8, its state on: the picture back, the list 7 frames on."""
    show.own(frame=show.skill_byte(266, 0x16) - 1, call6260b0="20480,7")


def vine_steps(case, roll):
    case.update(d2c=roll(70), way=roll(4), x=roll(81) - 40, y=roll(81) - 40)


@cast(0x4F0F30, 294, {0x118: 35}, real=(0x4F0590,), node_spot=True, vary=vine_steps, noted={0x4D2D70: 0}, mode=lambda case: case["way"],
      asked={0x643CE0: lambda case: 294, 0x6442A0: lambda case: case["level"], 0x641CB0: lambda case: case["told"] & 1})
def vine_trail(show):
    """Cltactive 89 (cltcalc2 35): `way` its mode (1 NU, 2 WL), `d2c` its count, x, y where it last laid; `told` odd: a neutral vine covers it."""
    done = distance_to(show.x, show.y) >= 35 or show.d2c >= 35
    show.own(node18=show.d2c + 1)
    if show.way not in (1, 2):
        return
    if show.way == 1:
        row = 468
        if done and show.told & 1:
            show.own(call4d2d70="0")
    else:
        row = 466 + show.seed(2)
    if done:
        show.own(node18=0, node1c=0, node20=0)
        show.make(row, face=24, floor=1)


@cast(0x4E0A40, 161, answers={0x61A1B0: lambda: 1, 0x6427F0: lambda: 1})
def maggot_up(show):
    """Cltst 32 in Act II: sand pile (dirt pile elsewhere)."""
    show.make(show.mis["sand pile"], to=(0, 0))


@kind(0x4E2D40, 0, what=1, time=(0, 1), answers={0x648810: lambda: 0, 0x61AB00: lambda: 0, 0x6442A0: lambda: 5}, octant=True, real=(0x63E7E0,))
def spider_web(show):
    """The client's unit tick (0x4807c0) under state spiderlay, on a new subtile: `way` its octant, 0..7."""
    x, y = ((-2, -2), (0, -2), (2, -2), (2, 0), (2, 2), (0, 2), (-2, 2), (-2, 0))[show.way]
    show.make(143, x, y, to=(2 * x, 2 * y), pace=0x300)
    show.own(sound=1)


@kind(0x4E3AB0, 0, what=0, time=(0, 1), answers={0x6256B0: lambda: 0x5000, 0x61AB00: lambda: 0}, stats=True)
def blaze_fire(show):
    """State blaze on a new subtile, out of town: one of its three rows by the unit's client seed."""
    pick = show.seed(3)
    show.make((show.mis["firesmall"], show.mis["firemedium"], show.mis["firewall"])[pick])


@cast(0x4F0B50, 311, {0x114: -37, 0x138: 20}, real=(0x4E31C0, 0x4E3170), answers={0x44DA90: lambda: 0})
def inferno_sentry(show):
    """Cltdo 77 (calc1 20 here)."""
    row = show.mis["inferno sentry 2"] if show.seed(2) else show.mis["inferno sentry 1"]
    show.make(row, to=(show.x, show.y), frames=20, rate=cut(show.col(show.mis["inferno sentry 1"], 0x178, "B") << 8, 20), pos=(0, 0, -37), until_over=1)




# ---- game.exe -------------------------------------------------------------------------------------------------------
class Game:
    MAKER, STEP = 0x4CD540, 0x4D30C0
    # Run for real: the seed draws (0x45c390, seed_rand_below, FUN_00650e40), memset, the iso and distance sums.
    REAL = {0x648BF0, 0x650E50, 0x45C4B0, 0x663270, 0x681EF0, 0x45C390, 0x45C3E0, 0x650E40, 0x643260, 0x643290, 0x6417F0, 0x6416D0, 0x463A30, 0x451F50, 0x4C51E0, 0x4CDB40, 0x4CDBA0}
    # What sets something on a unit: its key and the stack words that hold it (the unit is word 0).
    SETS = {0x4DA1D0: ("pos", 3), 0x4DA200: ("vel", 4), 0x4DA250: ("accel", 4), 0x4DA2A0: ("limit", 4), 0x621780: ("rate", 1), 0x64A690: ("rate", 1),
            0x64A330: ("frames", 1), 0x64A2B0: ("frames", 1), 0x64A710: ("d28", 1), 0x64A760: ("d2c", 1), 0x648690: ("pace", 1),
            0x64A5F0: ("held", 1), 0x648E70: ("points", 1), 0x648AD0: ("aim", 2), 0x648B90: ("aim_unit", 1), 0x6212C0: ("frame", 1), 0x621DC0: ("mode", 1)}
    QUIET = {0x624390, 0x64E7B0, 0x465BF0, 0x621310, 0x4D30C0, 0x4DA000, 0x649970, 0x649030, 0x4DA690}

    def __init__(self):
        import capstone
        import emu
        import pefile
        from unicorn import x86_const
        self.x86 = x86_const
        self.exe = exe = emu.Emu()
        self.image = pefile.PE(f"{emu.data_path()}/bin/game.exe").get_memory_mapped_image()
        self.disassembler = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
        tables = exe.alloc(0x1000)
        exe.w32(0x744304, tables)
        self.tables = {}
        for name, at, count_at in (("missiles", 0xB64, 0xB6C), ("skills", 0xB98, 0xBA0), ("monstats", 0xA78, 0xA80)):
            data = emu.mpq_cache().read(f"data\\global\\excel\\{name}.bin")
            exe.w32(tables + at, exe.put(data[4:]))
            exe.w32(tables + count_at, struct.unpack("<I", data[:4])[0])
            self.tables[name] = data[4:]
        exe.w32(0x96C794, exe.r32(tables + 0xB64))
        exe.w32(0x96C79C, exe.r32(tables + 0xB6C))
        names = emu.mpq_cache().read("data\\global\\excel\\Missiles.txt").decode("latin-1").splitlines()
        self.missiles = {line.split("\t")[0]: int(line.split("\t")[1]) for line in names[1:] if line.split("\t")[1:2] not in ([], [""])}
        self.hooked, self.units, self.paths, self.calls = set(), {}, {}, {}
        self.owner = self.unit(0, 0, 1, 0, 0)
        self.first = self.unit(3, 0, 77, 0, 0)
        self.second = self.unit(2, 0, 55, 0, 0)
        self.pool = [self.unit(3, 0, 100 + number, 0, 0) for number in range(120)]
        self.case, self.events, self.unknown = {}, [], {}
        self.stones = [self.unit(2, 17, number, 0, 0) for number in (201, 202)]
        self.room = exe.alloc(0x100) - 0x5000
        self.real = self.REAL | {target for spec in KINDS.values() for target in (*spec["real"], spec["address"])}

    def unit(self, what, row, number, x, y):
        exe = self.exe
        unit, path = exe.alloc(0x200), exe.alloc(0x200)
        data = {"at": unit, "path": path, "id": number, "x": x, "y": y, "d28": 0, "d2c": 0, "age": 0, "left": 0, "event": None}
        self.units[unit] = self.paths[path] = data
        self.set_unit(data, what, row, x, y)
        return data

    def set_unit(self, data, what, row, x, y, seed=(1, 666)):
        exe, unit = self.exe, data["at"]
        for at, value in ((0, what), (4, row), (0xC, data["id"]), (0x10, 1), (0x20, seed[0]), (0x24, seed[1]), (0x2C, data["path"]), (0x44, 0), (0x4C, 0), (0x64, 0), (0xC4, 0), (0xC8, 0)):
            exe.w32(unit + at, value)
        if what in (2, 4, 5):
            exe.w32(data["path"] + 0xC, AT_X + x)
            exe.w32(data["path"] + 0x10, AT_Y + y)
        data.update(what=what, row=row, x=AT_X + x, y=AT_Y + y, d28=0, d2c=0, z=0, event=None)
        if what == 3:
            exe.w32(unit + 0x4C, self.tables["missiles"][row * 420 + 0x1A1] << 4)

    def body(self, address):
        """The calls a function makes and the words its `ret` pops."""
        if address in self.calls:
            return self.calls[address]
        base, out, popped = self.exe.base, [], None
        for one in self.disassembler.disasm(self.image[address - base:address - base + 0x1000], address):
            if one.mnemonic in ("call", "jmp") and one.op_str.startswith("0x"):
                target = int(one.op_str, 16)
                if one.mnemonic == "call" or not address <= target < address + 0x1000:
                    out.append(target)
            if one.mnemonic == "ret":
                popped = (int(one.op_str, 16) if one.op_str else 0) // 4 if popped is None else popped
                after = one.address + one.size - base
                if self.image[after] == 0xCC or self.image[after:after + 3] == b"\x55\x8b\xec":
                    break
        self.calls[address] = out, popped or 0
        return self.calls[address]

    def register(self, name):
        return self.exe.mu.reg_read(getattr(self.x86, f"UC_X86_REG_{name}"))

    def word(self, index):
        return self.exe.s32(self.register("ESP") + 4 + 4 * index)

    def who(self, address):
        return self.units.get(address & MASK) or self.paths.get(address & MASK)

    def note(self, unit, key, value):
        if unit is None:
            return
        if unit["event"] is not None:
            if key == "aim":
                unit["event"]["to"] = value
            else:
                unit["event"][key] = value
        elif unit is self.first:
            self.events.append({"self": key, "value": value})
        else:
            self.events.append({"self": f"unit{unit['id']}.{key}", "value": value})

    def make(self, exe):
        block = self.register("ECX")
        words = [exe.s32(block + 4 * index) for index in range(23)]
        flags, row, source = words[0], words[4], self.who(words[2])
        x, y = (words[5], words[6]) if flags & 1 else (source["x"], source["y"])
        to = "own"
        if words[3]:
            to = "unit"
        elif flags & 2:
            to = (words[7], words[8]) if words[7] or words[8] else "own"
        elif flags & 0x20:
            to = (words[7] - x, words[8] - y) if words[7] or words[8] else "own"
        made = self.pool[self.made]
        self.made += 1
        self.set_unit(made, 3, row, x - AT_X, y - AT_Y)
        event = {"row": row, "x": x - self.first["x"], "y": y - self.first["y"], "to": to, "frames": words[0x13] if flags & 0x8000 else ""}
        if flags & 4:
            event["pace"] = words[10] if flags & 0x10 else words[10] << 8
        for flag, key, value in ((0x100, "thrown", 1), (0x2000, "faces", 1), (0x200, "in", words[16]), (0x400, "reach", 1), (0x4000, "unlit", 1), (8, "loops", words[13])):
            if flags & flag:
                event[key] = value
        if words[9]:
            event["height"] = words[9]
        if words[20]:
            event["light"] = words[20]
        if words[21]:
            event["then"] = f"{words[21]:x}"
        self.events.append(event)
        made["event"] = event
        return made["at"]

    def answer(self, target, popped):
        """What stands in for a callee."""
        unit = lambda index=0: self.who(self.word(index))
        ecx = lambda: self.who(self.register("ECX"))
        getters = {
            0x64A3B0: lambda: unit()["age"], 0x64A380: lambda: unit()["left"], 0x64A730: lambda: unit()["d28"], 0x64A780: lambda: unit()["d2c"],
            0x64A280: lambda: self.case["skill"], 0x64A210: lambda: self.case["level"], 0x6488C0: lambda: unit()["x"], 0x648900: lambda: unit()["y"],
            0x45ADF0: lambda: ecx()["x"], 0x45AE20: lambda: ecx()["y"], 0x4639D0: lambda: self.owner["at"], 0x463DD0: lambda: self.owner["at"],
            0x620BB0: lambda: 0x5000 + self.room, 0x65A620: lambda: self.second["at"] if self.case["found"] else 0,
            0x463990: lambda: self.found(), 0x4639B0: lambda: self.second["at"] if self.case["found"] else 0,
            0x64CB30: lambda: self.wall(self.word(1), self.word(2)), 0x64D9B0: lambda: self.wall(self.word(1), self.word(2)),
            0x64D910: lambda: self.wall(self.word(1), self.word(2)), 0x463740: lambda: 0x5000 + self.room, 0x61A1B0: lambda: 131,
            0x620510: lambda: 1, 0x64A300: lambda: self.tables["missiles"][unit()["row"] * 420 + 0x96], 0x4DA150: lambda: unit()["z"],
            0x4C52E0: self.target_point, 0x4648F0: lambda: self.second["at"], 0x646CA0: self.calculated, 0x620250: lambda: 0x5000 + self.room, 0x6439F0: lambda: 0x5000 + self.room,
            0x6444A0: lambda: self.case["node18"], 0x6444D0: self.node_spot, 0x644500: lambda: AT_Y + self.case["y"], 0x4F21B0: lambda: self.skill_word(0xEA), 0x6492A0: lambda: 1,
            0x620100: lambda: 24, 0x63E7A0: lambda: self.case["way"], 0x6505C0: lambda: 1, 0x625D00: lambda: 46 if self.word(1) == 0x15E else 5, 0x6486C0: lambda: 1536, 0x639DF0: lambda: 0,
        }
        if target in getters:
            return getters[target]
        if target == self.MAKER:
            return lambda: self.make(self.exe)
        if target in self.SETS:
            key, count = self.SETS[target]

            def sets():
                values = [self.word(1 + index) for index in range(count)]
                name = key
                if key in ("vel", "accel", "limit"):
                    name = key if values.pop() else ("limit" if key == "limit" else f"raw_{key}")
                    if key == "limit" and values[-1:] and name != key:
                        name = key
                if key == "aim":
                    values = [values[0] - unit()["x"], values[1] - unit()["y"]]
                if key == "mode":
                    values = values[:1]
                if key in ("d28", "d2c"):
                    unit()[key] = values[0]
                self.note(unit(), name, values[0] if len(values) == 1 else tuple(values))
                return 0
            return sets
        if target == 0x4DA6E0:
            return lambda: self.note(ecx(), "until_over", int(self.register("EDX") != 0)) or 0
        if target == 0x476A80:
            return lambda: self.events.append({"shake": (signed(self.register("ECX")), signed(self.register("EDX")), self.word(0), self.word(1))}) or 0
        if target == 0x470390:
            return lambda: self.events.append({"self": "overlay", "value": (signed(self.register("EDX")), self.word(0))}) or 0
        if target == 0x474160:
            return lambda: self.events.append({"self": "light", "value": tuple(self.word(index) & 255 for index in range(popped))}) or 0
        if target == 0x4B9A00:
            return lambda: self.events.append({"self": "sound", "value": 1}) or 0
        if target == 0x4DA350:
            return lambda: self.note(unit(), "stepped", 1) or 0
        if target == 0x4E2ED0:
            return lambda: self.note(ecx(), "bolt", 1) or 0
        if target == 0x63EE10:
            def way():
                across, along = ((0, 1), (1, 0), (1, 0), (-1, 0))[self.case["way"]]
                self.exe.w32(self.word(1) & MASK, across)
                self.exe.w32(self.word(2) & MASK, along)
                return 0
            return way
        if target == 0x464810:
            return lambda: self.note(ecx(), "floor", 1) or 0
        if target == 0x4CD390:
            return lambda: self.note(ecx(), "gone", 1) or 0
        if target == 0x644560:
            return lambda: self.events.append({"self": "node18", "value": self.word(1)}) or 0
        if target in (0x6445A0, 0x6445E0):
            key, at = ("node1c", AT_X) if target == 0x6445A0 else ("node20", AT_Y)
            return lambda: self.events.append({"self": key, "value": self.word(1) - at}) or 0
        if target == 0x649EF0 or target == 0x4E1970:
            return lambda: 0
        if target in (0x6488A0, 0x648820):
            return lambda: self.note(unit(), "face", self.word(1) & 63) or 0
        if target in self.QUIET:
            return lambda: 0

        def unknown():
            names = [str(word["id"]) if (word := self.who(self.word(index))) else str(self.word(index)) for index in range(popped)]
            self.events.append({"self": f"call{target:x}", "value": ",".join(names)})
            return 0
        return unknown

    def told(self, target, answer, popped):
        """A kind's own answer for a callee before the common one; `noted` ones leave their words as an event."""
        spec = KINDS[self.case["kind"]]
        if target in (noted := spec.get("noted", {})):
            words = [str(word["id"]) if (word := self.who(self.word(index))) else str(self.word(index)) for index in range(popped)]
            self.events.append({"self": f"call{target:x}", "value": ",".join(words)})
            return noted[target]
        if target in (asked := spec.get("asked", {})):
            return asked[target](self.case)
        return spec.get("answers", {}).get(target, answer)()

    def node_spot(self):
        """FUN_006444d0, the node's +0x1c: a spot's x, or the y the corpse's cast keeps there."""
        return AT_X + self.case["x"] if KINDS[self.case["kind"]].get("node_spot") else AT_Y + self.case["y"]

    def found(self):
        if KINDS[self.case["kind"]].get("stones"):
            number = self.register("ECX")
            return next((stone["at"] for stone in self.stones if stone["id"] == number), 0)
        return self.second["at"] if self.case["found"] else 0

    def target_point(self):
        """FUN_004c52e0: EDX where x goes, a word where y goes."""
        self.exe.w32(self.register("EDX"), AT_X + self.case["x"])
        self.exe.w32(self.word(0) & MASK, AT_Y + self.case["y"])
        return 1

    def skill_word(self, at, form="<h"):
        return struct.unpack_from(form, self.tables["skills"], self.case["skill"] * 572 + at)[0]

    def calculated(self):
        """FUN_00646ca0 on a column of the skill's row: the kind's value for it."""
        calcs = KINDS[self.case["kind"]]["calcs"]
        return next(value for at, value in calcs.items() if self.skill_word(at, "<i") == self.word(1))

    def wall(self, x, y):
        return int(self.case["walls"] and blocked(x, y))

    def prepare(self, address, real):
        done, todo = set(), [address]
        while todo:
            function = todo.pop()
            if function in done:
                continue
            done.add(function)
            for target in self.body(function)[0]:
                if target in self.real:
                    todo.append(target)
                elif target not in self.hooked and self.exe.base <= target < self.exe.base + len(self.image):
                    self.hooked.add(target)
                    popped = self.body(target)[1]
                    answer = self.answer(target, popped)
                    self.exe.hook(target, lambda _exe, target=target, answer=answer, popped=popped: signed(self.told(target, answer, popped)) & MASK, popped)

    def run(self, spec, case):
        self.case, self.events, self.made = case, [], 0
        self.set_unit(self.owner, 0, 0, 0, 0)
        self.set_unit(self.first, spec.get("what", 3), spec["row"], 0, 0, (case["low"], case["high"]))
        second = spec["second"] or (2, 0)
        self.set_unit(self.second, second[0], second[1], case["x"], case["y"])
        self.first.update(age=case["time"], left=case["time"], d28=case["d28"], d2c=case["d2c"])
        self.second.update(id=55, d28=case.get("told", 0), left=case["time"], age=case["time"])
        self.first["z"] = case["told"]
        if spec.get("mode"):
            self.exe.w32(self.first["at"] + 0x10, spec["mode"](case))
        case["node18"] = AT_X + case["x"] if spec.get("node") else case["d2c"]
        if spec.get("stones"):
            for number, (x, y), node, after in ((201, (case["x"], case["y"]), self.stones[0], self.stones[1]), (202, (-case["x"], -case["y"]), self.stones[1], None)):
                self.set_unit(node, 2, 17, x, y, (case["low"] ^ number, 666))
                self.exe.w32(node["at"] + 0xE8, after["at"] if after else 0)
            self.exe.w32(0x5000 + self.room + 0x74, self.stones[0]["at"])
        arguments = spec.get("call", lambda _game, _case: ((), {"ecx": self.first["at"]}))(self, case)
        self.exe.call(spec["address"], *arguments[0], **arguments[1])
        for made in self.pool[:self.made]:
            if self.exe.r32(made["at"] + 0xC8) & 0x40000:
                made["event"]["hidden"] = 1
        return self.events, (self.exe.r32(self.first["at"] + 0x20), self.exe.r32(self.first["at"] + 0x24))


def gen(count, seed, only):
    roll = Seed(seed)
    number = 0
    for name, spec in KINDS.items():
        if only and name not in only:
            continue
        for index in range(count):
            low, high = spec["time"]
            case = dict(id=number, kind=name, low=roll.next(), high=roll.next(), time=low + index % (high - low + 1) if count >= high - low else low + roll(high - low + 1),
                        d28=roll(9) + 1, d2c=0, x=roll(41) - 20, y=roll(41) - 20, level=1 + roll(20), skill=0, walls=roll(2), found=1, told=roll(5))
            if spec.get("counts"):
                case["d2c"] = spec["counts"][roll(len(spec["counts"]))]
            if spec.get("data") == "spot":
                case.update(d28=AT_X + roll(9) - 4, d2c=AT_Y + roll(9) - 4)
            case["way"] = roll(8 if spec.get("octant") else 4)
            case["skill"] = spec.get("skill", 0)
            if spec.get("way") is True:
                case["d2c"] = signed((roll(9) - 4 << 16) + (roll(9) - 4 & 0xFFFF))
            if spec.get("spider"):
                case["d28"] = roll(26) - 22
            if spec.get("counted"):
                case["d2c"] = roll(21)
            if spec.get("wait"):
                case["d28"] = roll(3)
            if spec.get("near"):
                case.update(x=roll(7) - 3, y=roll(7) - 3)
            if spec.get("d2c_any"):
                case["d2c"] = roll(1000)
            if name == "worldstone_shake":
                case["d28"] = roll(3)
            if spec.get("stones"):
                case["d28"] = (0, 201, 202)[roll(3)]
            spec.get("vary", lambda _case, _roll: None)(case, roll)
            yield case
            number += 1


# A model's defects, (its text, the change, the function it is in when not the model's own).
MUTANTS = {
    "shiver_armor": (("% 10 == 0", "% 10 == 1", None), ("show.seed(11) - 5, show", "show.seed(11) - 4, show", None), ("or 30", "or 29", None), ("212", "211", None)),
    "blaze_fire": (("show.seed(3)", "show.seed(2)", None), ('mis["firesmall"], show.mis["firemedium"]', 'mis["firemedium"], show.mis["firesmall"]', None)),
    "blade_fury": (("d2c < 1", "d2c < 2", None), ("(0, 0, 15)", "(0, 0, 0)", None), ("node18=5", "node18=6", None), ("show.d2c - 1", "show.d2c", None)),
    "blade_start": (("0,2,20,1", "0,2,21,1", None), ("node18=0", "node18=5", None)),
    "blade_again": (('20480,7"', '20480,8"', None), (" - 1,", ",", None)),
    "vine_trail": ((">= 35 or", "> 35 or", None), ("d2c >= 35", "d2c > 35", None), ("row = 468", "row = 467", None), ("466 + show.seed(2)", "466", None),
                   ("and show.told & 1", "", None), ("floor=1", "floor=None", None)),
    "arcane_tower": (("range(64)", "range(32)", None), ("(0, 0, 120)", "(0, 0, 0)", None), ("(0, 0, -6)", "(0, 0, 0)", None), ("\"B\") << 8) +", "\"B\") << 7) +", None)),
    "spider_web": (("2 * x, 2 * y", "x, y", None), ("sound=1", "sound=0", None), ("(-2, -2), (0, -2)", "(0, -2), (-2, -2)", None), ("0x300", "0x100", None)),
    "poison_nova": (("0x38", "0x3C", None), ("range(1, 16, 2)", "range(1, 16, 4)", None), ("loops=4", "loops=1", None)),
    "breath": (("range(2)", "range(1)", None), ("- 1 + show.level", "+ show.level", None), ("(-2, -1, 0, 1, 2)", "(-1, -3, -2, -1, 0)", None),
               ("show.seed.next() & 3", "show.seed.next() & 1", flame), ("speed << 8", "speed << 7", flame), ("points=frames", "points=1", flame)),
    "imp_breath": (("4 + show.col", "5 + show.col", None), ("8 + show.told", "8", None), ("-2 * height", "-height", None), ("(-2, -1, 0, 1, 2)", "(-1, -3, -2, -1, 0)", None),
                   ('mis["impinfernoflame2"] if', 'mis["impinfernoflame1"] if', None)),
    "diablight": (("(-1, -3, -2, -1, 0)", "(-2, -1, 0, 1, 2)", None), ("node18=0", "node18=1", None), ("- 1 + show.level", "+ show.level", None)),
}


def fold(events):
    return " ".join(sorted_text for sorted_text in [text(events)] if sorted_text)


def main():
    mode, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    numbers = [int(value) for value in args if value.isdigit()]
    only = [value for value in args if not value.isdigit()]
    if mode not in ("check", "inc", "show", "mutations"):
        sys.exit(__doc__)
    planted = {}
    if mode == "mutations":
        only = list(MUTANTS)
        planted = {name: [(f"{name}: {old!r} -> {new!r}", mutant(KINDS[name]["model"], old, new, within)) for old, new, within in defects] for name, defects in MUTANTS.items()}
    caught = {label: False for defects in planted.values() for label, _ in defects}
    count, seed = (numbers + [1000 if mode == "mutations" else 200, 7][len(numbers):])[:2]
    game, bad, total = Game(), 0, {}
    for case in gen(count, seed, only):
        spec = KINDS[case["kind"]]
        if not spec.get("ready"):
            game.prepare(spec["address"], spec["real"])
            spec["ready"] = True
        events, after = game.run(spec, case)
        line = f"{case['id']} {case['kind']} | {fold(events)} | {after[0]} {after[1]}"


        def modelled(model, case=case):
            show = Show(case, game.tables["missiles"])
            show.tables, show.mis = game.tables, game.missiles
            show.stones = {number: Seed(case["low"] ^ number) for number in (201, 202)}
            model(show)
            return f"{case['id']} {case['kind']} | {fold(show.events)} | {show.seed.low} {show.seed.high}"

        own = modelled(spec["model"])
        for label, model in planted.get(case["kind"], ()):
            caught[label] = caught[label] or modelled(model) != line
        given = " ".join(str(case[key]) for key in ("id", "kind", "low", "high", "time", "d28", "d2c", "x", "y", "level", "walls", "told", "way"))
        if mode == "inc":
            print(f'{{ "{given}", "{line}" }},')
        elif mode == "show":
            print(given, "\n  ", line)
        ran, wrong = total.get(case["kind"], (0, 0))
        differs = line != own
        total[case["kind"]] = ran + 1, wrong + differs
        if differs:
            bad += 1
            if mode == "check" and wrong < 2:
                print(f"DIFFERS {given}\n  game.exe {line}\n  model    {own}")
    if mode == "check":
        for name, (ran, wrong) in total.items():
            print(f"{name}: {ran} cases, {wrong} differ")
    if mode == "mutations" and not bad:
        sys.exit(report(caught))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
