# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: 005c6ec0 0056c740 005c8190 005c77c0 005c7db0 005c7b10 005c7ce0
"""The Druid's state dos in game.exe as the oracle: Werewolf / Werebear (do 116,
FUN_005c6ec0, with FUN_0056c740), Armageddon / Hurricane (do 124, FUN_005c8190),
Feral Rage / Maul's charges (do 120, FUN_005c77c0) and Rabies' infection
(FUN_005c7db0 with FUN_005c7b10 and FUN_005c7ce0).

    uv run python druid_state_dos.py                      # against tests/druid_state_dos_cases.inc
    uv run python druid_state_dos.py --mutation-check     # also: six patched game.exe bytes must show
    uv run python druid_state_dos.py --inc > ../../tests/druid_state_dos_cases.inc

tests/test_druid_state_dos.cpp replays the .inc through d2d's Fight (no game data).

Real: the listed functions, FUN_0056c740 (the state group's removal), FUN_0045c390
(the seed draw) and FUN_004efc80 (the row's Param4). Hooked, standing for: the
unit's skill list and selected skill (FUN_00620250, FUN_00643ce0), the calcs
(FUN_00646ca0: the case's value), the state lists and bits (FUN_006256b0,
FUN_006251f0, FUN_006252d0, FUN_00625ce0, FUN_00626e10, FUN_00639db0,
FUN_00639df0, FUN_006277e0, FUN_00626cd0, FUN_006260b0), stats (FUN_00627150,
FUN_00625d00: the charges), the row's aurastats (FUN_005c6cc0: its level
argument), the timer events (FUN_005417d0, FUN_00540e60), the skill record's word
(FUN_00644560), the skill delay (FUN_0056f020), the strike (FUN_00553540,
FUN_0057d4f0, FUN_006444a0: hit or not), Rabies' missile (FUN_005d3cf0,
FUN_0059fa30: its request; FUN_0064a710, FUN_0064a760).

The cases stay inside what Skills.txt and States.txt give: a length of at least
1 for the shift and the charges, and a row's own state not already on when its
group is 0 (game.exe then does nothing; wolf and bear are group 3).
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import emu

INC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tests", "druid_state_dos_cases.inc")
SKILL, STATE, STATES = 5, 10, range(10, 16)
AURALEN, CALC2, DELAY = 0x1111, 0x2222, 0x3333
LIST, MISSILE, NODE = 0x4C000000, 0x4D000000, 0x4E000000


class Rig:
    """The made-up unit, game and tables the dos run on, and what their hooks saw."""

    def __init__(self):
        """Map game.exe, the made-up tables and the hooks."""
        e = self.e = emu.Emu()
        self.game, self.unit, self.target = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)
        tables = e.alloc(0x1000)
        self.rows = e.alloc(0x23c * 16)
        self.states = e.alloc(0x3c * 64)
        e.w32(0x744304, tables)
        e.w32(tables + 0xb98, self.rows); e.w32(tables + 0xba0, 16)
        e.w32(tables + 0xbc, self.states); e.w32(tables + 0xc4, 64)
        self.case, self.seen = {}, {}
        hooks = {
            0x620250: (lambda m: NODE, 1), 0x643ce0: (lambda m: self.case["selected"], 3),
            0x646ca0: (self.calc, 4), 0x6256b0: (self.state_list, 2), 0x639df0: (lambda m: int(m.arg(1) in self.held), 2),
            0x6251f0: (self.new_list, 5), 0x6252d0: (lambda m: 0, 2), 0x625ce0: (lambda m: 0, 2),
            0x626e10: (lambda m: 0, 3), 0x639db0: (self.set_state, 3), 0x6277e0: (lambda m: 0, 2),
            0x626cd0: (lambda m: 0, 1), 0x6260b0: (self.expire, 2), 0x627150: (self.set_stat, 4),
            0x625d00: (lambda m: self.case["count"], 3), 0x5c6cc0: (self.aura_stats, 3),
            0x5417d0: (self.event, 4), 0x540e60: (lambda m: 0, 2), 0x644560: (self.word, 2),
            0x6439f0: (lambda m: 0, 0), 0x56f020: (self.delay, 2), 0x553540: (lambda m: self.target, 0),
            0x57d4f0: (lambda m: 0, 2), 0x6444a0: (lambda m: self.case["hit"], 1),
            0x5d3cf0: (lambda m: self.case["missile"], 0), 0x59fa30: (self.missile, 0),
            0x64a710: (lambda m: 0, 2), 0x64a760: (lambda m: 0, 2),
        }
        for address, (hook, stack) in hooks.items():
            e.hook(address, hook, stack)

    def calc(self, m):
        """FUN_00646ca0: the case's value for the calc asked."""
        return self.case[{AURALEN: "length", CALC2: "most", DELAY: "delay"}[m.arg(1)]] & 0xFFFFFFFF

    def state_list(self, m):
        """FUN_006256b0: the list of a state that is on."""
        return LIST if m.arg(1) in self.held else 0

    def new_list(self, m):
        """FUN_006251f0: keep the new list's end frame."""
        self.seen["until"] = m.arg(2)
        return LIST

    def set_state(self, m):
        """FUN_00639db0: the state bit on or off."""
        state, on = m.arg(1), m.arg(2)
        if on:
            self.held.add(state)
            self.seen["added"] = state
        else:
            self.held.discard(state)
        return 0

    def expire(self, m):
        """FUN_006260b0: keep the list's new end frame."""
        self.seen["until"] = m.arg(1)
        return 0

    def set_stat(self, m):
        """FUN_00627150: keep the stat written."""
        self.seen.setdefault("stats", {})[m.arg(1)] = m.arg(2)
        return 0

    def aura_stats(self, m):
        """FUN_005c6cc0: keep the level the aurastats are worked at."""
        self.seen["level"] = m.arg(2)
        return 0

    def event(self, m):
        """FUN_005417d0: keep each timer event's frame."""
        self.seen.setdefault("events", {})[m.arg(0)] = m.arg(1)
        return 0

    def word(self, m):
        """FUN_00644560: keep the skill record's word."""
        self.seen["word"] = m.arg(1)
        return 0

    def delay(self, m):
        """FUN_0056f020: the skill delay was started."""
        self.seen["delayed"] = 1
        return 0

    def missile(self, m):
        """FUN_0059fa30: keep the request's flags, row, skill, level and frames."""
        request = m.mu.reg_read(emu.UC_X86_REG_EDX)
        self.seen["missile"] = tuple(m.r32(request + at) for at in (0x0, 0x10, 0x2c, 0x30, 0x4c))
        return MISSILE

    def run(self, address, case, held=(), groups=(), rest=None):
        """Set the unit, row and game to `case` and call the do at `address`."""
        e = self.e
        self.case, self.seen, self.held = case, {}, set(held)
        for at, size in ((self.unit, 0x200), (self.game, 0x200), (self.rows + SKILL * 0x23c, 0x23c), (self.states, 0x3c * 64)):
            e.mu.mem_write(at, b"\0" * size)
        e.w32(self.game + 0xa8, case["frame"])
        e.w32(self.unit + 0xc, 1)
        e.w32(self.unit + 0x20, case.get("low", 1)); e.w32(self.unit + 0x24, case.get("high", 666))
        row = self.rows + SKILL * 0x23c
        e.w32(row + 0x60, AURALEN); e.w32(row + 0x13c, CALC2); e.w32(row + 0x190, DELAY)
        e.mu.mem_write(row + 0x80, STATE.to_bytes(2, "little") + STATE.to_bytes(2, "little"))
        e.w32(row + 0x154, case.get("par4", 0))
        for state, group in zip(STATES, groups):
            e.mu.mem_write(self.states + state * 0x3c + 0x1e, group.to_bytes(2, "little"))
        if rest is None:
            return e.call(address, SKILL, case["level"], ecx=self.game, edx=self.unit)
        return e.call(address, *rest, ecx=self.game, edx=self.unit)


def signed(value):
    """A 32-bit value as the signed one."""
    return value - (1 << 32) if value >> 31 else value


def shape_cases(rng):
    """`frame level length groups held`: six states 10..15, the row's own 10; bit k of held = state 10+k."""
    for _ in range(300):
        groups = [rng.choice((0, 3, 3, 5)) for _ in STATES]
        held = rng.getrandbits(6) & rng.choice((63, 1, 2, 62, 0))
        if groups[0] == 0:
            held &= ~1
        yield rng.randrange(1, 100000), rng.randrange(1, 40), rng.choice((1, 1000, 25000)), groups, held


def shape(rig, case):
    """(took, removed mask, expiry frame or -1, delayed, aurastats' level or -1)."""
    frame, level, length, groups, held = case
    before = {state for bit, state in enumerate(STATES) if held >> bit & 1}
    took = rig.run(0x5c6ec0, {"frame": frame, "level": level, "length": length, "delay": 25, "selected": SKILL},
                   before, groups)
    removed = sum(1 << (state - 10) for state in before - rig.held)
    return (took & 1, removed, rig.seen.get("until", -1), rig.seen.get("delayed", 0), rig.seen.get("level", -1))


def storm_cases(rng):
    """`frame level length par4 low high held`."""
    for _ in range(300):
        yield (rng.randrange(1, 100000), rng.randrange(1, 40), rng.choice((-5, 0, 1, 2, 250, 2500)),
               rng.choice((8, 20, rng.randrange(1, 100))), rng.getrandbits(32), rng.choice((666, rng.getrandbits(32))),
               rng.randrange(2))


def storm(rig, case):
    """(seed low, seed high, the skill record's word, state expiry, pulse frame)."""
    frame, level, length, par4, low, high, held = case
    took = rig.run(0x5c8190, {"frame": frame, "level": level, "length": length, "par4": par4, "low": low,
                              "high": high, "selected": SKILL}, {STATE} if held else ())
    events = rig.seen["events"]
    if not took & 1 or events[0xc] != rig.seen["until"]:
        raise SystemExit(f"do 124 on {case}: {took} {rig.seen}")
    return (rig.e.r32(rig.unit + 0x20), rig.e.r32(rig.unit + 0x24), rig.seen["word"], rig.seen["until"], events[5])


def charge_cases(rng):
    """`frame level length most count hit`: `most` is calc2, `count` the state's stat 0xa9 (0: no state)."""
    for _ in range(300):
        most = rng.choice((3, 4, 5, 13, 23))
        yield (rng.randrange(1, 100000), rng.randrange(1, 40), rng.choice((1, 500, 750)), most,
               rng.choice((0, 0, 1, 2, most - 1, most, most + 2)), rng.choice((1, 1, 0)))


def charge(rig, case):
    """(charges after, state expiry or -1, aurastats' level or -1)."""
    frame, level, length, most, count, hit = case
    took = rig.run(0x5c77c0, {"frame": frame, "level": level, "length": length, "most": most, "count": count,
                              "hit": hit, "selected": SKILL}, {STATE} if count else ())
    if not took & 1:
        raise SystemExit(f"do 120 on {case}: refused")
    stats = rig.seen.get("stats", {})
    return (stats.get(0xa9, count), rig.seen.get("until", -1), rig.seen.get("level", -1))


def rabies_cases(rng):
    """`frame level length held missile`: `missile` is srvmissilea's row, 0 none."""
    for _ in range(300):
        yield (rng.randrange(1, 100000), rng.choice((-1, 0, 1, 1, 2, 7, 20, 40)), rng.choice((1, 10, 25, 100, 1234)),
               int(rng.random() < 0.3), rng.choice((515, 515, 515, 0)))


def rabies(rig, case):
    """(took, state expiry or -1, the plague's frames or -1, its level or -1)."""
    frame, level, length, held, missile = case
    took = rig.run(0x5c7db0, {"frame": frame, "length": length, "missile": missile, "selected": SKILL},
                   {STATE} if held else (), rest=(rig.target, length, SKILL, level))
    request = rig.seen.get("missile")
    if request and request[:3] != (0x8000, missile, SKILL):
        raise SystemExit(f"rabies on {case}: request {request}")
    return (took & 1, rig.seen.get("until", -1), request[4] if request else -1, request[3] if request else -1)


KINDS = (("kShapeShift", shape_cases, shape), ("kStorm", storm_cases, storm),
         ("kCharge", charge_cases, charge), ("kRabies", rabies_cases, rabies))


def flat(values):
    """A case's fields, its lists laid out."""
    for value in values:
        if isinstance(value, list):
            yield from flat(value)
        else:
            yield value


def answers(rig):
    """The .inc's text: every kind's cases with game.exe's answer to each."""
    out = ["// tools/emu/druid_state_dos.py --inc: game.exe 1.14d on each case (the fields: see the script)."]
    for index, (name, cases, run) in enumerate(KINDS):
        rows = []
        for case in cases(random.Random(1231 + index)):
            row = list(flat(case)) + [signed(v & 0xFFFFFFFF) for v in run(rig, case)]
            rows.append("    { " + ", ".join(str(v) for v in row) + " },")
        out.append(f"inline constexpr long long {name}[][{rows[0].count(',')}] = {{")
        out += rows
        out.append("};")
    return "\n".join(out) + "\n"


# address, stock bytes, patched bytes, what it breaks
MUTANTS = (
    (0x5c6f27, "741a", "eb1a", "do 116 never shifts back"),
    (0x5c8244, "83f801", "83f800", "do 124's length may be 0"),
    (0x5c822d, "e85e41e9ff", "b800000000", "do 124 draws nothing on the seed"),
    (0x5c7979, "83c001", "83c002", "do 120 adds two charges"),
    (0x5c7dbf, "7f09", "7d09", "Rabies infects at level 0"),
    (0x5c7d3f, "8955f0", "909090", "the plague's request carries no length"),
)


def main():
    """Check or print the .inc, then the mutants if asked."""
    rig = Rig()
    if "--inc" in sys.argv:
        sys.stdout.write(answers(rig))
        return
    with open(INC, encoding="utf-8") as handle:
        want = handle.read()
    if answers(rig) != want:
        raise SystemExit("game.exe differs from tests/druid_state_dos_cases.inc")
    print(f"ok: {sum(line.startswith('    {') for line in want.splitlines())} cases")
    if "--mutation-check" not in sys.argv:
        return
    for address, stock, patched, what in MUTANTS:
        if rig.e.read(address, len(stock) // 2).hex() != stock:
            raise SystemExit(f"{address:x} isn't {stock} on this game.exe")
        mutant = Rig()
        mutant.e.mu.mem_write(address, bytes.fromhex(patched))
        try:
            same = answers(mutant) == want
        except (SystemExit, KeyError, RuntimeError, emu.UcError):
            same = False
        if same:
            raise SystemExit(f"mutant not caught: {what}")
        print(f"caught: {what}")


if __name__ == "__main__":
    main()
