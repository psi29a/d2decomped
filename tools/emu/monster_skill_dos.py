# SPDX-License-Identifier: GPL-3.0-or-later
"""The monster skills' starts and dos in game.exe 1.14d against d2d's monster_update.

    export D2_MPQ_DIR=/path/to/data                                         # its bin/game.exe
    uv run python monster_skill_dos.py inc > ../../tests/monster_skill_dos_cases.inc   # test_monster_skill_dos
    uv run python monster_skill_dos.py --mutation-check

Each case is one call (Imp Inferno: the start and every run it files) with its inputs and what game.exe did:

    inferno  FUN_005d1280 (srvst 59) then FUN_005d1350 (do 126): the frames of the flames, their ranges and the think
    missile  FUN_005d2090 (do 132): which row from srvmissilea
    maul     FUN_005d25b0 (do 136) with FUN_0056ede0: made or not, the range in frames, the anim rate
    warcry   FUN_005d83e0 (do 68) with FUN_005d8290 and FUN_005d3cf0: the missile's row and the state's frames
    cold     FUN_005d2940 (do 139): the maker's data +0x28 / +0x2c
    cry      FUN_005d1800 (do 128): the group command's frames and the overlay
    impreg   FUN_005d2250 (do 133) with FUN_005d2140: whether the state is put
    lust     FUN_005d1d70 (Overseer Whip's bloodlust): the state's frames
    spawn    FUN_005d2490 (do 135): where the young one is made and with what
    tentacle FUN_005d2c20 (do 140) with FUN_0063efa0: how many, where, in which mode and class, the seed after
    stomp    FUN_005d2320 (do 134): nothing without a srvmissilea
    corpse   FUN_005d2e80 (do 141) with FUN_0056dcc0 / FUN_0065aa40: whether a unit is in the area

Hooked in place of the game around them: the calc evaluator FUN_00646ca0 (by the Skills row's offset), the target
FUN_00553540, states and stat lists, event filing FUN_00540e60 / FUN_005417d0 (recorded: the runs are replayed from it),
missile creation FUN_0059fa30 / FUN_0056ecb0 / FUN_0056d400 (recorded), monster creation FUN_005b2f20 (refused for a
blocked spot), rooms, overlays, the group command FUN_0058f730, the corpse explosion FUN_005c50b0 and sounds / anims.
"""
# gaps-runs: 0x5d1280 0x5d1350 0x5d2090 0x5d25b0 0x56ede0 0x5d83e0 0x5d8290 0x5d3cf0 0x5d2940 0x5d1800 0x5d2250
# gaps-runs: 0x5d2140 0x5d1d70 0x5d2490 0x5d2c20 0x63efa0 0x54da60 0x45c390 0x5d2320 0x5d2e80 0x56dcc0 0x65aa40
# gaps-runs: 0x65a950 0x65ac70 0x65aa00 0x65a6b0 0x619730 0x56d2c0 0x6417f0 0x6510c0 0x5de0f0 0x64a2b0 0x64a300
# gaps-runs: 0x644560 0x6444a0 0x6444d0 0x644500 0x644530 0x45adf0 0x45ae20 0x6488c0 0x648900 0x648a00 0x648a10
import random
import struct
import sys

import emu

TABLES_PTR, MONSTATS_PTR, MONSTATS_COUNT_PTR = 0x744304, 0x96C6A8, 0x96C6B0
SKILL_STRIDE, MONSTATS_STRIDE, MISSILE_STRIDE = 0x23C, 0x1A8, 0x1A4
SKILLS, MONSTATS, MISSILES, STATES = 340, 700, 700, 200
SKILL = 300                          # the planted Skills row every case casts
FRAME = 1000                         # the game frame the cast starts at (game +0xA8)
CALC = {0x60: "auralen", 0x138: "calc1", 0x13C: "calc2"}     # the Skills row's calc fields
CALC_ID = {0x60: 7001, 0x138: 7002, 0x13C: 7003}


class Unexpected(Exception):
    """game.exe did something the harness didn't plant for: the case isn't an answer."""


def check(holds, seen=None):
    """Raise Unexpected (python -O keeps it) unless `holds`."""
    if not holds:
        raise Unexpected(seen)


def s32(v):
    """A 32-bit word as signed."""
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >> 31 else v


class Game:
    """game.exe with a caster (a monster), a target and a planted skill row."""

    def __init__(self, patches=()):
        """Plants the data tables, the units and the hooks, with `patches` applied first."""
        self.e = e = emu.Emu()
        for at, data in patches:
            e.mu.mem_write(at, data)
        self.brk_reset = None
        tables = e.alloc(0x1000)
        view = e.view("data_tables", tables)
        self.skills, self.monstats = e.alloc(SKILLS * SKILL_STRIDE), e.alloc(MONSTATS * MONSTATS_STRIDE)
        self.missiles = e.alloc(MISSILES * MISSILE_STRIDE)
        view.skills, view.skill_count = self.skills, SKILLS
        view.monstats, view.spawn_class_count = self.monstats, MONSTATS
        view.state_count = STATES
        e.w32(tables + 0xB64, self.missiles)
        view.missile_count = MISSILES
        e.w32(tables + 0xBC0, 100)                       # overlay rows
        e.w32(TABLES_PTR, tables)
        e.w32(MONSTATS_PTR, self.monstats)
        e.w32(MONSTATS_COUNT_PTR, MONSTATS)
        self.row = self.skills + SKILL * SKILL_STRIDE
        self.skill = e.view("skill", self.row)
        for offset, calc_id in CALC_ID.items():
            e.w32(self.row + offset, calc_id)
        self.game, self.caster, self.target = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)
        self.paths = {self.caster: e.alloc(0x80), self.target: e.alloc(0x80)}
        self.entry, self.room, self.room_list, self.statlist = e.alloc(0x40), e.alloc(0x200), e.alloc(4), e.alloc(0x40)
        for unit, unit_id in ((self.caster, 11), (self.target, 22)):
            made = e.view("unit", unit)
            made.type, made.id, made.path = 1, unit_id, self.paths[unit]
        self.cur = {}
        self.log = []
        self._hooks()

    # --- small helpers
    def reg(self, name):
        """The emulated register `name`."""
        return self.e.mu.reg_read(getattr(emu, "UC_X86_REG_" + name))

    def w16(self, a, v):
        """Writes a word."""
        self.e.mu.mem_write(a, struct.pack("<H", v & 0xFFFF))

    def w8(self, a, v):
        """Writes a byte."""
        self.e.mu.mem_write(a, bytes([v & 0xFF]))

    def place(self, unit, x, y):
        """Puts a unit's path at subtile (x, y)."""
        path = self.e.view("path", self.paths[unit])
        path.x_fraction, path.x = 0, x
        path.y_fraction, path.y = 0, y

    def monster_row(self, cls):
        """The planted MonStats row `cls`."""
        return self.monstats + cls * MONSTATS_STRIDE

    def _hooks(self):
        """Hooks the game around the dos (see the module docstring)."""
        e = self.e
        log = self.log

        def calc(_e):
            """FUN_00646ca0 by the row offset planted."""
            offset = next(o for o, i in CALC_ID.items() if i == e.arg(1))
            return self.cur[CALC[offset]] & 0xFFFFFFFF

        def target(_e):
            """FUN_00553540."""
            return self.target if self.cur.get("has_target", 1) else 0

        def missile(data):
            """A missile object: type 3 with its own data (+0x14), the total frames at +0xE."""
            obj, body = e.alloc(0x40), e.alloc(0x40)
            e.w32(obj, 3)
            e.w32(obj + 0x14, body)
            e.w32(obj + 0x2C, e.alloc(0x40))
            self.w16(body + 0xE, data)
            return obj

        def fa30(_e):
            """FUN_0059fa30, recorded."""
            record = self.reg("EDX")
            obj = missile(self.cur.get("total", 0))
            log.append(("missile", e.r32(record), s32(e.r32(record + 0x28)), s32(e.r32(record + 0x2C)), obj))
            self.cur["made"] = obj
            return obj

        def ecb0(_e):
            """FUN_0056ecb0, recorded."""
            log.append(("row", self.reg("EDX")))
            return missile(0)

        def d400(_e):
            """FUN_0056d400, recorded."""
            log.append(("row", e.arg(1)))
            return 0

        def filed(_e):
            """FUN_005417d0, recorded."""
            log.append(("event", e.arg(0), s32(e.arg(1))))
            return 0

        def removed(_e):
            """FUN_00540e60, recorded."""
            log.append(("removed", e.arg(0)))
            return 0

        def has_state(_e):
            """FUN_00639df0."""
            return int(e.arg(1) in self.cur["states"])

        def set_state(_e):
            """FUN_00639db0 / FUN_00639e30."""
            log.append(("state", e.arg(1), e.arg(2)))
            (self.cur["states"].add if e.arg(2) else self.cur["states"].discard)(e.arg(1))
            return 0

        def expiry(_e):
            """FUN_006260b0, recorded."""
            log.append(("expiry", s32(e.arg(1))))
            return 0

        def put_state(_e):
            """FUN_0056e970, recorded."""
            record = self.reg("ECX")
            log.append(("put", s32(e.r32(record + 0x10)), e.r32(record + 0x1C)))
            return 0

        def room_at(_e):
            """FUN_00463740."""
            return 0 if self.cur.get("roomless") else self.room

        def make(_e):
            """FUN_005b2f20: refused for a blocked spot."""
            x, y, cls, mode, radius, flags = (s32(e.arg(i)) for i in range(6))
            log.append(("make", x, y, cls, mode, radius, flags))
            if self.blocked(x, y, radius):
                return 0
            unit = e.alloc(0x200)
            self.cur.setdefault("young", []).append(unit)
            return unit

        def group(_e):
            """FUN_0058f730, recorded."""
            args = e.arg(0)
            log.append(("group", e.r32(args + 8), e.r32(args + 0x10), s32(e.r32(args + 0x14))))
            return 0

        def aim(_e):
            """FUN_00620c10: notes the corpse aimed at."""
            self.cur["aimed"] = e.arg(1)                 # the callback aims the caster at the corpse ...
            return 0

        def corpse(_e):
            """FUN_005c50b0, recorded."""
            log.append(("spent", self.cur["aimed"]))     # ... and explodes what it aims at
            return 0

        def near_rooms(_e):
            """FUN_00619790: the one room."""
            e.w32(e.arg(1), self.room_list)
            e.w32(e.arg(2), 1)
            return 1

        def alloc(_e):
            """FUN_0040b430."""
            return e.alloc(self.reg("EDX"))

        def record(name, value=0):
            """A hook that logs its first `value` stack arguments."""
            def hook(_e):
                """Logs the call."""
                log.append((name, *(s32(e.arg(i)) for i in range(value))))
                return 0
            return hook

        for at, fn, nstack in (
                (0x646CA0, calc, 4), (0x553540, target, 2), (0x59FA30, fa30, 0), (0x56ECB0, ecb0, 8), (0x56D400, d400, 5),
                (0x5417D0, filed, 4), (0x540E60, removed, 2), (0x639DF0, has_state, 2), (0x639DB0, set_state, 3),
                (0x639E30, set_state, 3), (0x6260B0, expiry, 2), (0x56E970, put_state, 0), (0x620BB0, lambda _e: self.room, 1),
                (0x463740, room_at, 1), (0x5B2F20, make, 6), (0x58F730, group, 1), (0x5C50B0, corpse, 2),
                (0x619790, near_rooms, 3), (0x40B430, alloc, 3), (0x40B480, lambda _e: 0, 3),
                (0x620250, lambda _e: self.entry, 1), (0x6256B0, lambda _e: 0, 2), (0x6251F0, lambda _e: self.statlist, 5),
                (0x6252D0, lambda _e: 0, 2), (0x625CE0, lambda _e: 0, 2), (0x626E10, lambda _e: 0, 3),
                (0x56DE40, lambda _e: 0, 0), (0x61AB00, lambda _e: 0, 1), (0x5C6CC0, lambda _e: 0, 3), (0x620C10, aim, 2),
                (0x648AD0, lambda _e: 0, 3), (0x648E70, record("turn"), 2), (0x64A330, record("life"), 2),
                (0x621780, record("rate", 2), 2), (0x64A710, record("data28", 2), 2), (0x64A760, record("data2c", 2), 2),
                (0x5CC440, lambda _e: 0, 0), (0x621CE0, lambda _e: 0, 2), (0x621E40, record("overlay", 2), 3),
                (0x56E170, lambda _e: 0, 2), (0x56E0C0, lambda _e: 0, 2), (0x56BAD0, record("strike"), 5),
                (0x6259B0, lambda _e: self.cur["align"], 1), (0x5541B0, lambda _e: self.cur["dead"], 0),
                (0x463860, lambda _e: self.cur["base"], 0),
        ):
            e.hook(at, fn, nstack)

    def blocked(self, x, y, radius):
        """Whether the planted FUN_005b2f20 refuses a spot."""
        salt = self.cur.get("salt", -1)
        if salt < 0:
            return False
        if self.cur.get("spawn_blocked") is not None:       # spawn: 1 only the exact spot taken, 2 all of them
            return self.cur["spawn_blocked"] == 2 or (self.cur["spawn_blocked"] == 1 and radius < 0)
        return (x * 7 + y * 13 + salt) % 3 == 0

    def start(self, **cur):
        """A fresh case: caster and target at (100, 100), an empty skill row, frame FRAME."""
        self.cur = {"states": set(), "has_target": 1, "align": 0, "dead": 0, "base": 0x10, **cur}
        self.log.clear()
        e = self.e
        for unit in (self.caster, self.target):
            e.view("unit", unit).flags = 0
        self.place(self.caster, 100, 100)
        self.place(self.target, 100, 100)
        e.mu.mem_write(self.row, bytes(SKILL_STRIDE))
        for offset, calc_id in CALC_ID.items():
            e.w32(self.row + offset, calc_id)
        game = e.view("game", self.game)
        game.frame, game.difficulty = FRAME, 0

    def events(self):
        """The events filed (FUN_005417d0)."""
        return [entry for entry in self.log if entry[0] == "event"]

    def of(self, kind):
        """The log's entries of `kind`."""
        return [entry for entry in self.log if entry[0] == kind]

    # --- the cases
    def inferno(self, calc1, calc2, param2, delay, off_at):
        """FUN_005d1280 then each FUN_005d1350 run it files."""
        self.start(calc1=calc1, calc2=calc2)
        e = self.e
        e.mu.mem_write(self.entry, bytes(0x40))
        self.skill.srvmissilea = 5
        missile_row = self.missiles + 5 * MISSILE_STRIDE
        e.w32(missile_row + 0x3C, param2)
        check(e.call(0x5D1280, SKILL, 1, ecx=self.game, edx=self.caster) == 1)
        check(("state", 12, 1) in self.log)
        frame, flames, run = FRAME + delay, [], 0
        while True:
            e.view("game", self.game).frame = frame
            if run == off_at:
                self.cur["states"].discard(12)
            self.log.clear()
            check(e.call(0x5D1350, SKILL, 1, ecx=self.game, edx=self.caster) == 1)
            ranges = [e.r32(self.missiles) for _ in self.of("missile")]
            made = self.of("missile")
            check(len(made) == 1)
            body = e.r32(made[0][4] + 0x14)
            ranges = struct.unpack("<h", e.mu.mem_read(body + 0xE, 2))[0]
            flames += [frame - FRAME, ranges]
            filed = self.events()
            check(len(filed) == 1, filed)
            _, kind, when = filed[0]
            if kind != 0:
                check(kind == 2)
                return [len(flames) // 2, *flames, when - FRAME]
            frame, run = when, run + 1
            check(run < 200)

    def missile(self, row, trans):
        """FUN_005d2090."""
        self.start()
        self.skill.srvmissilea = row
        e = self.e
        e.view("unit", self.caster)["class"] = 40
        self.w8(self.monster_row(40) + 0x4B, trans)
        check(e.call(0x5D2090, SKILL, 1, ecx=self.game, edx=self.caster) == 1)
        check(e.view("unit", self.caster).flags == 0x40)
        (_, made), = self.of("row")
        return [made - row]

    def maul(self, dx, dy, total, calc1):
        """FUN_005d25b0."""
        self.start(total=total, calc1=calc1)
        self.skill.srvmissilea = 7
        self.place(self.target, 100 + dx, 100 + dy)
        result = self.e.call(0x5D25B0, SKILL, 1, ecx=self.game, edx=self.caster)
        made = self.of("missile")
        if not result:
            check(not made)
            return [0, 0, -1]
        body = self.e.r32(made[0][4] + 0x14)
        frames = struct.unpack("<h", self.e.mu.mem_read(body + 0xE, 2))[0]
        rate = self.of("rate")
        return [1, frames, rate[0][2] if rate else -1]

    def warcry(self, auralen, row):
        """FUN_005d83e0."""
        self.start(auralen=auralen)
        self.skill.srvmissilea = row
        self.skill.state = 51
        check(self.e.call(0x5D83E0, SKILL, 1, ecx=self.game, edx=self.caster) == 1)
        (_, made), = self.of("row")
        (_, state, on), *_ = self.of("state")
        check(state == 51 and on == 1)
        (_, expires), = self.of("expiry")
        check([(k, f) for _, k, f in self.events()] == [(0xC, expires)])
        return [made - row, expires - FRAME]

    def cold(self, dx, dy):
        """FUN_005d2940."""
        self.start()
        self.skill.srvmissilea = 9
        self.place(self.target, 100 + dx, 100 + dy)
        check(self.e.call(0x5D2940, SKILL, 1, ecx=self.game, edx=self.caster) == 1)
        (_, _, way_x), = self.of("data28")
        (_, _, way_y), = self.of("data2c")
        return [way_x, way_y]

    def cry(self, calc1, has_target, overlay):
        """FUN_005d1800."""
        self.start(calc1=calc1, has_target=has_target)
        self.skill.srvoverlay = overlay
        result = self.e.call(0x5D1800, SKILL, 1, ecx=self.game, edx=self.caster)
        group = self.of("group")
        if not result:
            check(not group)
            return [0, 0]
        (_, command, who, until), = group
        check(command == 1 and who == 22)
        shown = self.of("overlay")
        return [until - FRAME, shown[0][2] if shown else 0]

    def impreg(self, has_target, is_dead, base, infected, align):
        """FUN_005d2250."""
        self.start(has_target=has_target, dead=is_dead, base=base, align=align)
        if infected:
            self.cur["states"].add(0x6E)
        result = self.e.call(0x5D2250, SKILL, 1, ecx=self.game, edx=self.caster)
        put = self.of("put")
        check(bool(put) == bool(result))
        return [int(bool(result))]

    def lust(self, auralen):
        """FUN_005d1d70."""
        self.start(auralen=auralen)
        self.skill.auratargetstate = 77
        regs = {"edi": SKILL, "ebx": 1}
        self.e.call(0x5D1D70, self.target, ecx=self.game, regs=regs)
        (_, frames, state), = self.of("put")
        check(state == 77)
        return [frames]

    def spawn(self, dx, dy, blocked):
        """FUN_005d2490."""
        self.start(salt=0, spawn_blocked=blocked)
        e = self.e
        for offset, value in ((0x18, 40), (0x1C, 100 + dx), (0x20, 100 + dy), (0x24, 8)):
            e.w32(self.entry + offset, value)
        result = e.call(0x5D2490, SKILL, 1, ecx=self.game, edx=self.caster)
        tries = self.of("make")
        check(all(t[1:5] == (100 + dx, 100 + dy, 40, 8) and t[6] == 0 for t in tries), tries)
        check([t[5] for t in tries] == [-1, 4][:len(tries)])
        if not result:
            return [0, 0]
        young = self.cur["young"][-1]
        flags = e.view("unit", young).flags
        return [len(tries), int(flags & 0x4020000 == 0x4020000)]

    def tentacle(self, seed_low, difficulty, dx, dy, salt):
        """FUN_005d2c20."""
        self.start(salt=salt)
        e = self.e
        e.view("game", self.game).difficulty = difficulty
        caster = e.view("unit", self.caster)
        caster["class"] = 0x220
        e.view("monstats_spawn", self.monster_row(0x220)).base_id = 0x220
        for step in range(8):                          # baaltentacle1..: the chain from 0x232
            cls = 0x232 + step
            e.view("monstats_spawn", self.monster_row(cls)).base_id = 0x232
            self.w16(self.monster_row(cls) + 4, cls + 1 if step < 7 else -1)
        self.place(self.target, 100 + dx, 100 + dy)
        caster.seed_low, caster.seed_high = seed_low, 666
        check(e.call(0x5D2C20, SKILL, 1, ecx=self.game, edx=self.caster) == 1)
        tries = self.of("make")
        out = [len(tries)]
        for _, x, y, cls, mode, radius, flags in tries:
            check(radius == -1 and flags == 0 and mode == 4)
            out += [x - 100, y - 100, cls - 0x232, int(not self.blocked(x, y, radius))]
        young = self.cur.get("young", [])
        check(all(e.view("unit", u).flags & 0x4020000 == 0x4020000 for u in young))
        delays = {when - FRAME for _, kind, when in self.events() if kind == 2}
        check(len(delays) <= 1)
        out += [int(bool(young)), delays.pop() if delays else 0, caster.seed_low, caster.seed_high]
        return out

    def stomp(self, row):
        """FUN_005d2320."""
        self.start()
        self.skill.srvmissilea = row
        result = self.e.call(0x5D2320, SKILL, 1, ecx=self.game, edx=self.caster)
        check(not self.log)
        return [result]

    def corpse(self, dx, dy, mode):
        """FUN_005d2e80."""
        self.start()
        e = self.e
        self.skill.srvmissilea = 0
        self.skill.param5, self.skill.param6 = 40, 0                   # Param5: the radius
        e.view("game", self.game).pool = 0x1234                    # the finder's memory pool
        room, caster, target = e.view("room", self.room), e.view("unit", self.caster), e.view("unit", self.target)
        room.x, room.y, room.w, room.h = 0, 0, 3200, 3200              # the room's rect (FUN_00619730)
        e.w32(self.room_list, self.room)
        self.place(self.caster, 1000, 1000)
        self.place(self.target, 1000 + dx, 1000 + dy)
        target.mode, caster.mode = mode, 1
        room.units, target.room_next = self.target, self.caster        # the room's units: the corpse, the caster
        check(e.call(0x5D2E80, SKILL, 1, ecx=self.game, edx=self.caster) == 1)
        return [int(("spent", self.target) in self.log)]


def cases():
    """The inputs, both sides of each threshold."""
    rng = random.Random(20261231)
    out = []
    add = out.append
    # Imp Inferno: calc1 either side of 1 and of the frames of a run, the action delay either side of the end.
    for calc1 in (-3, 0, 1, 2, 3, 4, 6, 7, 30, 33):
        for delay in (1, 4, 6):
            add(("inferno", calc1, rng.randrange(0, 4), rng.randrange(1, 30), delay, -1))
    for off_at in (0, 1, 3):
        add(("inferno", 30, 2, 12, 2, off_at))
    for trans in range(5):
        add(("missile", 592, trans))
    for dx, dy in ((0, 0), (1, 0), (0, 2), (9, 0), (10, 0), (7, 6), (100, 0), (101, 0), (67, 66), (68, 67)):
        add(("maul", dx, dy, rng.randrange(1, 60), 96))
    for total in (1, 11, 23, 25, 47):
        for dx in (1, 5, 9, 10, 30):
            add(("maul", dx, rng.randrange(-3, 4), total, rng.choice((0, -1, 50, 96))))
    for auralen in (1, 2, 25, 300, 750, 1250):
        add(("warcry", auralen, 134))
    for _ in range(24):
        add(("cold", rng.randrange(-40, 41), rng.randrange(-40, 41)))
    for calc1 in (-5, 0, 1, 2, 100, 500):
        add(("cry", calc1, 1, 9))
    add(("cry", 100, 0, 9))
    add(("cry", 100, 1, 0))
    for has_target in (0, 1):
        for is_dead in (0, 1):
            for base in (0x10, 0x222, 0x227, 0x221):
                for infected in (0, 1):
                    for align in (0, 1, 2):
                        if has_target or (base == 0x10 and not is_dead):
                            add(("impreg", has_target, is_dead, base, infected, align))
    for auralen in (0, 1, 2, 250, 1000):
        add(("lust", auralen))
    for blocked in (0, 1, 2):
        for dx, dy in ((0, 0), (3, -2), (-4, 5)):
            add(("spawn", dx, dy, blocked))
    for difficulty in range(3):
        for salt in (-1, -1, 0, 1, 2):
            for _ in range(6):
                add(("tentacle", rng.randrange(1, 1 << 32), difficulty, rng.randrange(-12, 13), rng.randrange(-12, 13), salt))
    for row in (0, -1):
        add(("stomp", row))
    for dx, dy in ((0, 0), (40, 0), (41, 0), (0, -40), (24, 32), (24, 33), (28, 28), (29, 29), (35, 15), (-35, -15)):
        for mode in (0, 1, 0xC):
            add(("corpse", dx, dy, mode))
    return out


def answers(game):
    """Each case's line: its inputs and what game.exe did."""
    out = []
    for kind, *args in cases():
        try:
            result = getattr(game, kind)(*args)
        except (Unexpected, emu.UcError, ValueError, RuntimeError) as err:
            result = ["fault", type(err).__name__]
        out.append(" ".join(map(str, (kind, *args, "|", *result))))
    return out


def report_faults(rows):
    """Prints the cases game.exe didn't finish; whether there are any."""
    faults = [row for row in rows if "| fault" in row]
    if faults:
        print("\n".join(faults[:20]), file=sys.stderr)
    return bool(faults)


def mutation_check():
    """Each patched game.exe must answer some case differently; a case it can't finish doesn't count."""
    truth = answers(Game())
    if report_faults(truth):
        return 1
    mutants = {
        "Imp Inferno re-files 4 frames on": [(0x5D150F, b"\x04")],
        "Imp Inferno thinks 14 frames after": [(0x5D1543, b"\x0e")],
        "DeathMaul's long range takes d / 6": [(0x5D26D1, b"\x55\x55\x55\x55")],
        "a war cry's state one frame long": [(0x5D8305, b"\x2b")],
        "Baal's maker takes +y for data +0x28": [(0x5D29F0, b"\x90\x90")],
        "Baal's tentacle spread starts at -8": [(0x5D2D90, b"\xf8")],
        "a corpse on the radius is refused (jge for jg)": [(0x65AADF, b"\x7d")],
    }
    missed = []
    for name, patch in mutants.items():
        if not any(got != want and "| fault" not in got for got, want in zip(answers(Game(patch)), truth, strict=True)):
            missed.append(name)
    print(f"{len(mutants) - len(missed)} of {len(mutants)} mutations caught" + "".join(f"\n  missed: {m}" for m in missed))
    return int(bool(missed))


def main():
    """`inc` prints the case file; --mutation-check checks the cases catch changes."""
    if "--mutation-check" in sys.argv:
        return mutation_check()
    rows = answers(Game())
    if report_faults(rows):
        return 1
    if "inc" not in sys.argv:
        print(f"ok: {len(rows)} cases ran; `inc` writes them for test_monster_skill_dos")
        return 0
    print("// Generated by tools/emu/monster_skill_dos.py inc: game.exe's own monster skill dos. See its docstring.")
    for row in rows:
        if not row.startswith("inferno"):    # d2d's Imp Inferno differs still: test_monster_skill_dos has no replay for it
            print(f'"{row}",')
    return 0


if __name__ == "__main__":
    sys.exit(main())
