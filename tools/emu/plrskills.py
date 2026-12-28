# SPDX-License-Identifier: GPL-3.0-or-later
"""The client's state callbacks of UNIT/PlrSkills.cpp, run by game.exe's own code.

    D2_MPQ_DIR=/path/to/mpqs .venv/bin/python plrskills.py [--mutation-check]
    .venv/bin/python plrskills.py inc > plrskills_cases.inc.new && mv plrskills_cases.inc.new ../../tests/plrskills_cases.inc

The callees the runs reach are hooks that record their arguments; the States / Skills rows and the unit are
made up (the table at 0x744304: States +0xbc, count +0xc4; Skills +0xb98 / +0xba0; missile
count +0xb6c). Compared with d2d:

- FUN_004d9920 (a state's overlay1 / 2 and castoverlay; ECX unit, EDX state) with
  rules::state_cast_row, and its cast nodes (kinds 4 and 9) through the tick FUN_00470c30
  against rules::overlay_once_ms: when the loops start. `inc` freezes both for
  tests/test_state_cast.cpp.
- FUN_004d97f0 (the state colour shift) with a model of d2d's choice (session.hpp `dress`),
  on the stock States.txt rows.
- FUN_004d9180 / 004d96b0 / 004d9740's missiles with the names d2d spells out
  (deaths.cpp), from the stock States.txt / Skills.txt.

Recorded only, nothing in d2d is called: FUN_004d88a0, 004d9090, 004d90f0, 004d9260,
004d9b20, 004d9c30, and the missile record those three setfuncs hand FUN_004cd540.

`--mutation-check` breaks each model one way and requires a difference.
"""
import argparse
import itertools
import struct
import sys

import emu
from armor_overlays import TickRig, emu_signed

STATE, STATES, SKILLS, MISSILES = 3, 8, 16, 32
ROW = 0x3C
SEED_HOOK, RAND_HOOK = 0x664740, 0x45C3E0
MUTATIONS = ("cast-for-second-aura", "loops-with-cast", "tick-early", "shift-first", "missile-name",
             "bonus-full", "sound-any-row", "stop-idle", "mark-any-skill", "onsound-while-on",
             "offsound-while-off", "setfunc-flags")


def check_equal(what, got, want, wrong):
    """Note a difference between what game.exe did (`got`) and the model (`want`)."""
    if got != want:
        wrong.append((what, got, want))


class World:
    """The made-up tables, one player unit and a log of the calls out."""

    def __init__(self):
        """The tables at 0x744304, a unit and an empty log."""
        self.e = m = emu.Emu()
        self.data = m.alloc(0x1000)
        self.states = m.alloc(ROW * STATES)
        self.skills = m.alloc(0x23C * SKILLS)
        for off, value in ((0xBC, self.states), (0xC4, STATES), (0xB98, self.skills), (0xBA0, SKILLS),
                           (0xB6C, MISSILES), (0xBD4, 0), (0xD0, m.alloc(0x40))):
            m.w32(self.data + off, value)
        m.w32(0x744304, self.data)
        self.unit = m.alloc(0x200)
        self.log = []

    def row(self, state, **fields):
        """A States row from `fields` (offset name -> value); every word field -1 by default."""
        raw = bytearray(ROW)
        for off in (2, 4, 6, 8, 0xA, 0xC, 0x26, 0x28, 0x38, 0x3A):
            struct.pack_into("<h", raw, off, -1)
        words = {"overlay1": 2, "overlay2": 4, "cast": 0xA, "remove": 0xC, "onsound": 0x26,
                 "offsound": 0x28, "skill": 0x38, "missile": 0x3A}
        bytes_ = {"flags10": 0x10, "flags14": 0x14, "pri": 0x20, "shift": 0x21}
        for name, value in fields.items():
            if name in words:
                struct.pack_into("<h", raw, words[name], value)
            else:
                raw[bytes_[name]] = value
        self.e.mu.mem_write(self.states + ROW * state, bytes(raw))

    def skill(self, skill, prgsound=0, cltmissilea=-1):
        """A Skills row: its prgsound (+0x10e) and cltmissilea (+0xea)."""
        at = self.skills + 0x23C * skill
        self.e.mu.mem_write(at, bytes(0x23C))
        self.e.mu.mem_write(at + 0x10E, struct.pack("<h", prgsound))
        self.e.mu.mem_write(at + 0xEA, struct.pack("<h", cltmissilea))

    def hook(self, addr, name, nstack, regs=(), value=0):
        """Record `name` with the named registers then the stack words (all of them), answer `value`."""
        def fn(cur):
            """Log the call's registers and stack words, answer `value`."""
            seen = [emu_signed(cur.mu.reg_read(getattr(emu, "UC_X86_REG_" + reg.upper()))) for reg in regs]
            seen += [emu_signed(cur.arg(k)) for k in range(nstack)]
            self.log.append((name, *seen))
            return value(cur) if callable(value) else value
        self.e.hook(addr, fn, nstack)

    def call(self, addr, ecx=None, edx=STATE, args=()):
        """Run `addr` with the unit in ECX and the state in EDX; the calls it made."""
        self.log = []
        self.e.call(addr, *args, ecx=self.unit if ecx is None else ecx, edx=edx)
        return self.log


# FUN_004d9920 -------------------------------------------------------------

def cast_row(overlays, aura, other_aura, mutation=None):
    """rules::state_cast_row."""
    if aura and other_aura and mutation != "cast-for-second-aura":
        return -1
    return overlays[4]


class Overlays(World):
    """FUN_004d9920 with its state calls scripted and FUN_00470390 recorded."""
    def __init__(self):
        """Hook FUN_004d9920's state tests, the adds and the 1ofN draw."""
        super().__init__()
        self.aura = self.other = 0
        self.hook(0x470390, "add", 6, ("ecx", "edx"))
        self.hook(0x63A210, "aura", 1, value=lambda _: self.aura)
        self.hook(0x63A250, "any_aura", 1, value=lambda _: self.other)
        self.hook(0x639DB0, "set", 3)
        self.hook(SEED_HOOK, "variants", 1, value=1)
        self.hook(RAND_HOOK, "rand", 0, ("ecx", "edx"), value=0)

    def run(self, overlays, aura, other, nooverlays=False):
        """The FUN_00470390 calls for a state with these overlays."""
        self.aura, self.other = int(aura), int(other)
        self.row(STATE, overlay1=overlays[0], overlay2=overlays[1], cast=overlays[4],
                 flags14=8 if nooverlays else 0)
        return [call[1:] for call in self.call(0x4D9920) if call[0] == "add"]


def overlay_calls(overlays, aura, other):
    """The FUN_00470390 calls: (unit, row, kind, random frame, p5, p6, p7, random rate)."""
    one, two, cast = overlays[0], overlays[1], cast_row(overlays, aura, other)
    if cast != -1:
        return [(cast, 9 if aura else 4, 0, one, two, STATE if aura else 0, 0)]
    return [(row, 8 if aura else 3, 0, STATE if aura else 0, 0, 0, 0) for row in (one, two) if row != -1]


def overlay_cases():
    """Each mix of overlay1, overlay2, castoverlay, aura and another aura on."""
    for one, two, cast in itertools.product((-1, 0x10, 0x11), (-1, 0x12), (-1, 0x13)):
        for aura, other in itertools.product((False, True), (False, True)):
            yield (one, two, -1, -1, cast), aura, other


class Ticks(TickRig):
    """The tick over a cast's kind 4 / 9 node: the tick its overlay1 / 2 appear."""

    def __init__(self):
        """The tick rig with the state still on (FUN_00639df0)."""
        super().__init__()
        self.e.hook(0x639DF0, lambda _: 1, 2)
        self.frames, self.rate = 1, 16

    def make(self, kind, row, p5=-1, p6=-1, counter=0, stamp=0):
        """A node at the list's head with this cast's Frames and AnimRate."""
        m = self.e
        node = m.alloc(0xA8)
        for off, value in ((0, kind), (4, row), (8, p5), (0xC, p6), (0x10, STATE), (0x14, self.rate << 4),
                           (0x18, counter), (0x1C, self.frames * 256), (0x2C, stamp)):
            m.w32(node + off, value & 0xFFFFFFFF)
        m.w32(node + 0xA4, self.head())
        m.w32(self.record + 0x2C, node)
        return node

    def _add(self, cur):
        """FUN_00470390: a loop node of the kind and row asked for."""
        row = emu_signed(cur.mu.reg_read(emu.UC_X86_REG_EDX))
        self.make(cur.arg(0), row)
        return 0

    def loops_at(self, kind, frames, rate):
        """The tick (from 1) on which the cast node is gone and its two loops are there."""
        self.frames, self.rate = frames, rate
        self.e.w32(self.record + 0x2C, 0)
        self.make(kind, 0x13, 0x10, 0x12, stamp=1)
        for tick in range(1, 2000):
            self.now += 40
            self.e.call(0x470C30, ecx=self.unit)
            kinds = sorted(node[0] for node in self.nodes())
            if kinds != [kind]:
                loop = 8 if kind == 9 else 3
                if kinds != [loop, loop]:
                    raise RuntimeError(f"kind {kind} turned into {kinds}")
                return tick
        raise RuntimeError("the cast never ended")


def once_ms(rate, frames, mutation=None):
    """rules::overlay_once_ms."""
    ticks = (frames * 16 + rate - 1) // rate if rate > 0 and frames > 0 else 0
    return (ticks - (mutation == "tick-early")) * 40


TIMINGS = [(frames, rate) for frames in (1, 9, 10, 11, 12, 16, 20) for rate in (8, 12, 16, 24)]


def check_overlays(game, ticks, mutation, wrong):
    """FUN_004d9920's calls, and the tick its cast node's loops start on."""
    for overlays, aura, other in overlay_cases():
        calls = game.run(overlays, aura, other)
        got = [call[1:] for call in calls]
        check_equal(("9920 unit", overlays), {call[0] for call in calls} - {emu_signed(game.unit)}, set(), wrong)
        check_equal(("9920 calls", overlays, aura, other), got, overlay_calls(overlays, aura, other), wrong)
        first = got[0] if got else None
        played = first[0] if first and first[1] in (4, 9) else -1
        check_equal(("state_cast_row", overlays, aura, other), cast_row(overlays, aura, other, mutation), played, wrong)
    check_equal("nooverlays", game.run((0x10, 0x12, -1, -1, 0x13), False, False, nooverlays=True), [], wrong)
    for (frames, rate), kind in itertools.product(TIMINGS, (4, 9)):
        d2d = 0 if mutation == "loops-with-cast" else once_ms(rate, frames, mutation)
        check_equal(("loops start", kind, frames, rate), d2d, ticks.loops_at(kind, frames, rate) * 40, wrong)


# FUN_004d97f0 -------------------------------------------------------------

def excel(game, name):
    """A stock excel table's rows as dicts, from the MPQs."""
    lines = game.e.mpq_file("data\\global\\excel\\" + name).decode("latin1").split("\r\n")
    head = lines[0].split("\t")
    return [dict(zip(head, line.split("\t"))) for line in lines[1:] if line and line.split("\t")[0] != "Expansion"]


class Shift(World):
    """FUN_004d97f0 over a States table of (colorpri, colorshift) rows."""
    def __init__(self, rows):
        """A States table of these (colorpri, colorshift) rows."""
        super().__init__()
        self.rows = rows
        self.table = self.e.alloc(ROW * len(rows))
        for state, (pri, shift) in enumerate(rows):
            self.e.mu.mem_write(self.table + ROW * state + 0x20, bytes((pri, shift)))
        self.e.w32(self.data + 0xBC, self.table)
        self.e.w32(self.data + 0xC4, len(rows))
        self.on = ()
        self.e.hook(0x639DF0, lambda cur: int(cur.arg(1) in self.on), 2)
        self.hook(0x463DD0, "local", 0)

    def winner(self, on):
        """The shift FUN_004d97f0 leaves at unit +0x6c with the states `on`."""
        self.on = on
        self.e.w32(self.unit + 0x6C, 0xEE)
        self.call(0x4D97F0, args=(self.unit,))
        return self.e.r32(self.unit + 0x6C)


def d2d_shift(rows, names, mutation=None):
    """session.hpp `dress`: the first of the highest colorpri among the states with a shift."""
    best, out = -1, 0
    for state in names:
        pri, shift = rows[state]
        if shift and (pri > best or mutation == "shift-first" and best < 0):
            best, out = pri, shift
        if mutation == "shift-first" and best >= 0:
            break
    return out


def check_shift(rows, mutation, wrong):
    """FUN_004d97f0 against d2d's choice on every set of up to three states."""
    game = Shift(rows)
    coloured = [state for state, (pri, shift) in enumerate(rows) if pri or shift]
    plain = [state for state, (pri, shift) in enumerate(rows) if state and not (pri or shift)][:3]
    count = 0
    for size in (0, 1, 2, 3):
        for on in itertools.combinations(sorted(coloured + plain), size):
            for names in (on, on[::-1]):
                check_equal(("97f0", names), d2d_shift(rows, names, mutation), game.winner(on), wrong)
                count += 1
    return count


# FUN_004d9180 / 96b0 / 9740 ------------------------------------------------

class Missiles(World):
    """FUN_004d9180 / 96b0 / 9740 with the FUN_004cd540 record read back."""
    def __init__(self):
        """Hook the missile maker and the blood."""
        super().__init__()
        self.record = None
        self.e.hook(0x4CD540, self._missile, 0)
        self.hook(0x4AF890, "blood", 1, ("ecx", "edx"))

    def _missile(self, cur):
        """Keep the non-zero words of FUN_004cd540's record."""
        at = cur.mu.reg_read(emu.UC_X86_REG_ECX)
        words = struct.unpack("<23i", bytes(cur.mu.mem_read(at, 0x5C)))
        self.record = {4 * k: v for k, v in enumerate(words) if v}
        self.log.append(("missile",))
        return 0

    def setfunc(self, addr):
        """Run a setfunc; its calls, record and the unit's +0xc4 / +0xc8."""
        self.record = None
        self.e.w32(self.unit + 0xC4, 0)
        self.e.w32(self.unit + 0xC8, 0)
        calls = [call[0] for call in self.call(addr)]
        return calls, self.record, self.e.r32(self.unit + 0xC4), self.e.r32(self.unit + 0xC8)


def check_missile_records(game, mutation, wrong):
    """The three setfuncs' row gates, record, unit flags and blood."""
    flags = (0, 0) if mutation == "setfunc-flags" else (0x20, 0x40000)
    for skill, missile, cltmissile in itertools.product((-1, 5, SKILLS), (-1, 7, MISSILES), (-1, 9, MISSILES)):
        game.row(STATE, skill=skill, missile=missile)
        if 0 <= skill < SKILLS:
            game.skill(skill, cltmissilea=cltmissile)
        unit = game.unit
        made = 0 <= skill < SKILLS and 0 <= cltmissile < MISSILES
        want = (["missile"], {4: unit, 8: unit, 0x10: cltmissile, 0x2C: skill, 0x30: 1}, *flags) if made else ([], None, 0, 0)
        check_equal(("9180", skill, cltmissile), game.setfunc(0x4D9180), want, wrong)
        made = 0 <= missile < MISSILES
        record = {k: v for k, v in {4: unit, 8: unit, 0x10: missile, 0x2C: max(skill, 0), 0x30: 1}.items() if v}
        want = (["missile"], record, 0, 0) if made else ([], None, 0, 0)
        check_equal(("96b0", skill, missile), game.setfunc(0x4D96B0), want, wrong)
        want = (["blood", *want[0]], *want[1:])
        check_equal(("9740", skill, missile), game.setfunc(0x4D9740), want, wrong)
        check_equal("9740 blood", [c for c in game.log if c[0] == "blood"], [("blood", unit, 5, 0)], wrong)


def check_missile_names(game, mutation, wrong):
    """The stock rows the three setfuncs read name the missiles d2d spells out."""
    states = {row["state"]: row for row in excel(game, "States.txt")}
    skills = {row["skill"].lower(): row for row in excel(game, "Skills.txt")}
    named = {
        "redeemed": skills[states["redeemed"]["skill"].lower()]["cltmissilea"],   # setfunc 10
        "restinpeace": states["restinpeace"]["missile"],                  # setfunc 17
        "corpseexp": states["corpseexp"]["missile"],                      # setfunc 18
    }
    d2d = {"redeemed": "redemption", "restinpeace": "redemption", "corpseexp": "corpseexplosion"}
    if mutation == "missile-name":
        d2d["corpseexp"] = "redemption"
    check_equal("missile names", d2d, named, wrong)
    want = {"redeemed": "10", "restinpeace": "17", "corpseexp": "18"}
    check_equal("setfunc numbers", {name: states[name]["setfunc"] for name in want}, want, wrong)


# The recorded ones ----------------------------------------------------------

def check_bonus(mutation, wrong):
    """FUN_004d88a0 (setfunc 3): another player's skill bonus, from the state list's stats."""
    game = World()
    stats, local, base, level = {}, [0], [0], [0]
    game.hook(0x463DD0, "local", 0, value=lambda _: local[0])
    game.hook(0x6256B0, "list", 2, value=0x4444)
    game.hook(0x625D00, "stat", 3, value=lambda cur: stats[cur.arg(1)])
    game.hook(0x6439B0, "skill", 1, ("ecx", "edx"), value=0x5555)
    game.hook(0x6442A0, "level", 3, value=lambda _: level[0])
    game.hook(0x4AA8B0, "base", 0, ("ecx",), value=lambda _: base[0])
    game.hook(0x647280, "set_skill", 6)
    game.hook(0x647AA0, "set_bonus", 3)
    for mine, want_level, have, own in itertools.product((False, True), (1, 5, 30), (1, 5, 30), (1, 5, 30)):
        stats.update({0x15E: 7, 0x15F: want_level})
        local[0], level[0], base[0] = game.unit if mine else 0x1234, have, own
        out = [c for c in game.call(0x4D88A0) if c[0] in ("set_skill", "set_bonus")]
        want = []
        if not mine and have != want_level:
            unit = emu_signed(game.unit)
            if own < want_level or mutation == "bonus-full":
                want = [("set_skill", unit, 7, own, 0), ("set_bonus", unit, 7, want_level - own)]
            else:
                want = [("set_skill", unit, 7, want_level, 0)]
        check_equal(("88a0", mine, want_level, have, own), [c[:5] if c[0] == "set_skill" else c for c in out], want, wrong)


def check_sounds(mutation, wrong):
    """FUN_004d9090 (setfunc 7) plays the state skill's prgsound; FUN_004d90f0 (remfunc 4) stops it."""
    game = World()
    stat, playing = [0], [0]
    game.hook(0x6256B0, "list", 2, value=0x4444)
    game.hook(0x625D00, "stat", 3, value=lambda _: stat[0] & 0xFFFFFFFF)
    game.hook(0x4B9A00, "play", 3, ("ecx", "edx"))
    game.hook(0x4CA900, "find", 0, ("ecx", "edx"), value=lambda _: playing[0])
    game.hook(0x4BA790, "stop", 1, ("ecx", "edx"))
    unit = emu_signed(game.unit)
    for skill, prgsound, found in itertools.product((-1, 5, SKILLS), (-1, 0, 40), (0, 0x777)):
        stat[0], playing[0] = skill, found
        if 0 <= skill < SKILLS:
            game.skill(skill, prgsound=prgsound)
        sounds = 0 <= skill < SKILLS and (prgsound > 0 or mutation == "sound-any-row")
        played = [c for c in game.call(0x4D9090) if c[0] == "play"]
        check_equal(("9090", skill, prgsound), played, [("play", prgsound, unit, 0, 0, 0)] if sounds else [], wrong)
        stopped = [c for c in game.call(0x4D90F0) if c[0] in ("find", "stop")]
        want = [("find", unit, prgsound)] if sounds else []
        if sounds and (found or mutation == "stop-idle"):
            want.append(("stop", found, unit, 1))
        check_equal(("90f0", skill, prgsound, found), stopped, want, wrong)


def check_mark(mutation, wrong):
    """FUN_004d9260 (remfunc 7): skill 0xa7's spot loses its collision mark 0x100."""
    game = World()
    skill, spot = [0], [0, 0]
    game.hook(0x620250, "list", 1, value=0x4444)
    game.hook(0x643CE0, "id", 3, value=lambda _: skill[0])
    game.hook(0x6444D0, "x", 1, value=lambda _: spot[0])
    game.hook(0x644500, "y", 1, value=lambda _: spot[1])
    game.hook(0x6445A0, "set_x", 2)
    game.hook(0x6445E0, "set_y", 2)
    game.hook(0x620BB0, "room", 1, value=0x6000)
    game.hook(0x463740, "at", 0, ("ecx", "edx"), value=0x7000)
    game.hook(0x64EC10, "clear", 5)
    for kind, current, x, y in itertools.product((0, 1), (0xA7, 0x24), (0, 90), (0, 70)):
        skill[0], spot[0], spot[1] = current, x, y
        game.e.w32(game.unit, kind)
        out = [c for c in game.call(0x4D9260) if c[0] in ("set_x", "set_y", "clear")]
        mine = kind == 1 and (current == 0xA7 or mutation == "mark-any-skill") and (x or y)
        want = [("set_x", 0x4444, 0), ("set_y", 0x4444, 0), ("clear", 0x7000, x, y, 1, 0x100)] if mine else []
        check_equal(("9260", kind, current, x, y), out, want, wrong)


def check_dispatch(mutation, wrong):
    """FUN_004d9b20 (a state on) and FUN_004d9c30 (off): which of the above they call, in order."""
    game = World()
    on = [0]
    game.hook(0x639DB0, "set", 3)
    game.hook(0x639DF0, "has", 2, value=lambda _: on[0])
    game.hook(0x6256B0, "list", 2, value=0x4444)
    game.hook(0x627340, "refresh", 1)
    game.hook(0x6252F0, "list_state", 1, value=STATE)
    game.hook(0x6277E0, "detach", 2)
    game.hook(0x626CD0, "free", 1)
    game.hook(0x4B9A00, "sound", 3, ("ecx", "edx"))
    game.hook(0x4D97F0, "shift", 1)
    game.hook(0x4D9920, "overlays", 0, ("ecx", "edx"))
    game.hook(0x464820, "dead", 0, ("ecx",))
    game.hook(0x470390, "add", 6, ("ecx", "edx"))
    game.hook(0x664740, "variants", 1, value=1)
    game.hook(0x45C3E0, "rand", 0, ("ecx", "edx"))
    game.hook(0x4D8660, "remove", 1, ("ebx",))
    game.hook(0x623F50, "mode_rate", 3)
    game.row(STATE, onsound=20, offsound=21, shift=1, overlay1=0x10, overlay2=0x12, cast=0x13, remove=0x14)
    keep = ("set", "sound", "refresh", "detach", "shift", "overlays", "add", "remove", "mode_rate")
    unit = emu_signed(game.unit)
    for was in (0, 1):
        on[0] = was
        names = [c[0] for c in game.call(0x4D9B20) if c[0] in keep]
        silent = was and mutation != "onsound-while-on"
        want = ["refresh" if was else "sound", "set", "shift", "overlays"]
        check_equal(("9b20", was), names, want if silent or not was else ["sound", *want], wrong)
        log = game.call(0x4D9C30)
        names = [c[0] for c in log if c[0] in keep]
        heard = was or mutation == "offsound-while-off"
        want = ([*(["detach"] if was else []), *(["sound"] if heard else []), "set", "shift", "add",
                 "remove", "remove", "mode_rate"])
        check_equal(("9c30", was), names, want, wrong)
        removed = [c[1] for c in log if c[0] == "remove"]
        check_equal("9c30 rows", removed, [0x10, 0x12], wrong)
        check_equal("9c30 removerlay", [c for c in log if c[0] == "add"], [("add", unit, 0x14, 4, 0, -1, -1, 0, 0)], wrong)


def run(mutation=None):
    """Every check with one model broken (`mutation`) or none; (differences, shift sets)."""
    wrong = []
    check_overlays(Overlays(), Ticks(), mutation, wrong)
    check_missile_records(Missiles(), mutation, wrong)
    check_bonus(mutation, wrong)
    check_sounds(mutation, wrong)
    check_mark(mutation, wrong)
    check_dispatch(mutation, wrong)
    tables = World()
    rows = [(int(row["colorpri"] or 0), int(row["colorshift"] or 0)) for row in excel(tables, "States.txt")]
    count = check_shift(rows, mutation, wrong)
    check_missile_names(tables, mutation, wrong)
    return wrong, count


def emit():
    """The FUN_004d9920 cases for tests/plrskills_cases.inc."""
    print("// Stock game.exe 1.14d, FUN_004d9920 and FUN_00470c30; generated by tools/emu/plrskills.py inc.")
    print("// overlay1, overlay2, castoverlay, aura, another aura on, the cast row its first overlay plays (-1 none)")
    game = Overlays()
    for overlays, aura, other in overlay_cases():
        calls = game.run(overlays, aura, other)
        played = calls[0][1] if calls and calls[0][2] in (4, 9) else -1
        print(f"    {{ {overlays[0]}, {overlays[1]}, {overlays[4]}, {int(aura)}, {int(other)}, {played} }},")


def emit_ticks():
    """The loop start times for tests/plrskills_tick_cases.inc."""
    ticks = Ticks()
    for (frames, rate) in TIMINGS:
        print(f"    {{ {frames}, {rate}, {ticks.loops_at(4, frames, rate) * 40} }},")


def main():
    """Check, or print one of the frozen case files."""
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", nargs="?", default="check", choices=("check", "inc", "inc-ticks"))
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.mode == "inc":
        emit()
        return 0
    if args.mode == "inc-ticks":
        print("// Stock game.exe 1.14d; generated by tools/emu/plrskills.py inc-ticks.")
        print("// cast Frames, AnimRate, the milliseconds until its overlay1 / 2 start")
        emit_ticks()
        return 0
    wrong, count = run()
    if wrong:
        for what, got, want in wrong[:12]:
            print(f"differ {what}: {got} != {want}")
        sys.exit(f"{len(wrong)} differences")
    print(f"ok: PlrSkills state callbacks; {count} colour shift sets")
    if args.mutation_check:
        for name in MUTATIONS:
            if not run(name)[0]:
                sys.exit(f"mutation {name} was not caught")
            print(f"mutation {name}: failed as required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
