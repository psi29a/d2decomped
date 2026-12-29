# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004c5960, the client's copy of a skill's unit filter (Skills.cpp), as the oracle.

    D2_MPQ_DIR=/path/to/mpqs uv run python client_unit_filter.py [--mutation-check]
    uv run python client_unit_filter.py inc > ../../tests/client_unit_filter_cases.inc
    uv run python client_unit_filter.py --player inc > ../../tests/client_unit_filter_player_cases.inc

ECX the caster, EDX the unit tested, the flags on the stack (`ret 4`). The cases are aura_filter.py's own (`gen`:
monsters, or with --player a player), so both sides of game.exe answer the same inputs; d2d's side is
rules::aura_filter_takes (tests/test_client_unit_filter.cpp). FUN_004c5910, the client's same / other side test under
0x10000, runs for real. Hooked, arguments checked: undead, boss, prime evil, the room and its town, the MonStats row
(+0xd bit 0, npc), a monster's client word by unit id (FUN_00479150: -1 nobody's ally, else the id FUN_0047a520 is
asked about in the unit's place), same side (FUN_0047a520), other side
(FUN_00465c60), melee reach, state 0x56, the positions and the blocked line.
"""
import contextlib
import io
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import aura_filter
import emu

FILTER, NPC_MASK = 0x4C5960, 0x6CE268
FIELDS = ("seq", "filter") + aura_filter.FIELDS


def check(what, got, want):
    """Raise unless got is want."""
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, want {want!r}")


class Game:
    """The client's filter under Unicorn, its callees answering from the case."""

    def __init__(self, player=False, exe=None):
        """A player caster and one unit to test."""
        e = self.e = emu.Emu(exe)
        self.caster, self.unit, self.row = e.alloc(0x100), e.alloc(0x100), e.alloc(0x1A8)
        self.caster_room, self.unit_room = e.alloc(0x10), e.alloc(0x10)
        self.player, self.now, self.data_word = player, {}, 0
        e.w32(self.unit, 0 if player else 1)
        e.w32(self.unit + 4, 77)
        e.w32(self.caster + 0xC, 111)
        e.w32(self.unit + 0xC, 222)

        def answering(address, nstack, fn):
            """Hook one callee to fn(emu)."""
            e.hook(address, fn, nstack)

        def asked(name, nstack, got):
            """A callee that checks its unit and answers the case's field."""
            def run(h):
                check(f"asked {name}", got(h), self.unit)
                return self.now[name]
            return run

        ecx = lambda h: h.mu.reg_read(UC_X86_REG_ECX)
        answering(0x63E990, 1, asked("undead", 1, lambda h: h.arg(0)))
        answering(0x63E9F0, 2, asked("boss", 2, lambda h: h.arg(1)))
        answering(0x63EDC0, 1, asked("prime", 1, lambda h: h.arg(0)))
        answering(0x620BB0, 1, lambda h: self.caster_room if h.arg(0) == self.caster else self.unit_room)
        answering(0x61AB00, 1, lambda h: self.now["town"])
        answering(0x451F80, 0, self.monstats)
        answering(0x479150, 0, self.word)
        answering(0x47A520, 0, self.sided("same side", lambda: (111, 222 if self.player else self.data_word)))
        answering(0x465C60, 0, self.sided("other side", lambda: (self.caster, self.unit)))
        answering(0x622C40, 3, self.melee)
        answering(0x639DF0, 2, self.state)
        answering(0x45ADF0, 0, lambda h: 10)
        answering(0x45AE20, 0, lambda h: 20)
        answering(0x64E260, 4, self.blocked)

    def monstats(self, h):
        """FUN_00451f80: the class's MonStats row."""
        check("row of", h.mu.reg_read(UC_X86_REG_ECX), 77)
        self.e.mu.mem_write(self.row + 0xD, bytes([self.e.read(NPC_MASK, 1)[0] if self.now["npc"] else 0]))
        return self.row

    def word(self, h):
        """FUN_00479150: the monster's data word, asked by unit id."""
        check("word of", h.mu.reg_read(UC_X86_REG_ECX), 222)
        return self.data_word

    def sided(self, what, asked):
        """The two side tests: the case's one `ally` answer and its opposite."""
        def run(h):
            check(what, (h.mu.reg_read(UC_X86_REG_ECX), h.mu.reg_read(UC_X86_REG_EDX)), asked())
            return self.now["ally"] if what == "same side" else int(not self.now["ally"])
        return run

    def melee(self, h):
        """FUN_00622c40(caster, unit, 0)."""
        check("melee", (h.arg(0), h.arg(1), h.arg(2)), (self.caster, self.unit, 0))
        return self.now["melee"]

    def state(self, h):
        """FUN_00639df0: state 0x56."""
        check("state", (h.arg(0), h.arg(1)), (self.unit, 0x56))
        return self.now["justhit"]

    def blocked(self, h):
        """FUN_0064e260 from the caster's room, mask 4: non-zero is blocked."""
        check("line", (h.arg(0), h.arg(3)), (self.caster_room, 4))
        return int(not self.now["line"])

    def run(self, case, data_word=333):
        """Whether FUN_004c5960 takes the case's unit."""
        self.now, self.data_word = case, data_word
        e = self.e
        mode = {0: 1, 1: 0, 2: 0x11 if self.player else 0xC}[case["mode"]]
        if not self.player and case["mode"] == 0:
            mode = 1
        e.w32(self.unit + 0x10, mode)
        e.w32(self.unit + 0xC4, case["flag4"] << 2 | case["flag8"] << 3)
        answer = e.call(FILTER, case["filter"], ecx=self.caster, edx=self.unit, limit=20000)
        check("returned", e.mu.reg_read(UC_X86_REG_EIP), emu.RET_MAGIC)
        return answer


def cases(player, count=20000):
    """aura_filter.py's generator: the seeds its own fixtures use."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        aura_filter.gen(count, 2 if player else 1)
    for line in out.getvalue().splitlines():
        yield dict(zip(FIELDS, map(int, line.split())))


def model(case, player, bug=None):
    """The answer as this module reads the filter; `bug` breaks it for --mutation-check."""
    flt, mode = case["filter"], case["mode"]
    if not flt & (1 if player else 2):
        return 0
    if (mode != 2) if flt & 0x1000 else mode != 0:
        return 0
    if not player and (flt & 4 and not case["undead"] or flt & 0x4000 and case["boss"] and bug != "bosses"
                       or flt & 0x40000 and case["prime"]):
        return 0
    if flt & 0x80 and not case["flag4"] or flt & 0x400 and not case["flag8"] or flt & 0x100 and case["town"]:
        return 0
    if flt & 0x10000 and (not case["ally"] or not player and case["npc"] and bug != "npcs"):
        return 0
    if flt & 0x8000 and case["ally"]:
        return 0
    if flt & 0x20000 and not case["melee"] or flt & 0x80000 and case["justhit"]:
        return 0
    return int(not (flt & 0x200 and not case["line"] and bug != "walls"))


def run(game, bug=None):
    """Compare every case with the model; answers how many ran."""
    done = 0
    for case in cases(game.player):
        check(f"case {case}", game.run(case), model(case, game.player, bug))
        done += 1
    if not game.player:
        # FUN_004c5910: a monster whose data word is -1 is nobody's ally.
        base = {name: 0 for name in FIELDS} | {"filter": 0x10002, "ally": 1}
        check("ally", game.run(base), 1)
        check("no word", game.run(base, data_word=0xFFFFFFFF), int(bug == "word"))
        done += 2
    return done


def inc(game):
    """Print the frozen cases in aura_filter_cases.inc's format."""
    print("// Stock game.exe 1.14d, FUN_004c5960; generated by tools/emu/client_unit_filter.py inc.")
    print("// filter, mode (0 living, 1 dying, 2 corpse), undead, boss, prime, ally, npc, flag4, flag8, town, melee, justhit, line, taken")
    rng = random.Random(0x4C5960)
    for case in rng.sample(list(cases(game.player)), 300):
        row = [case["filter"], *(case[name] for name in aura_filter.FIELDS), game.run(case)]
        print("    { " + ", ".join(f"{v}u" if v > 0x7FFFFFFF else str(v) for v in row) + " },")


if __name__ == "__main__":
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    player = "--player" in args
    args = [a for a in args if a != "--player"]
    if args == ["inc"]:
        inc(Game(player, exe))
    elif args in ([], ["--mutation-check"]):
        monsters, players = Game(False, exe), Game(True, exe)
        print(f"ok: FUN_004c5960 on {run(monsters)} monster and {run(players)} player cases")
        if args:
            for bug in ("bosses", "npcs", "walls", "word"):
                try:
                    run(monsters, bug)
                except AssertionError:
                    print(f"caught: {bug}")
                else:
                    raise SystemExit(f"NOT caught: {bug}")
            print("mutation check ok")
    else:
        sys.exit(__doc__)
