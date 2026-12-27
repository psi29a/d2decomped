# SPDX-License-Identifier: GPL-3.0-or-later
"""A quest's free mercenary (Kashya's, Asheara's), by game.exe's own FUN_00579180.

    export D2_MPQ_DIR=/path/to/d2
    uv run python npc_free_merc.py --mutation-check
    uv run python npc_free_merc.py gen 20000 1 > cases.txt
    uv run python npc_free_merc.py game cases.txt > g.txt
    ../../build/tests/test_npc_free_merc --cases cases.txt | grep "^[0-9]* taken=" > d.txt && sed "s/ checked=.*//" g.txt | diff - d.txt
    uv run python npc_free_merc.py inc 120 1 > ../../tests/npc_free_merc_cases.inc   # test_npc_free_merc's fixture

Its two callers push the NPC's class: Kashya's A1Q2 (0x590af6, 0x96) and
Asheara's Blade of the Old Religion (FUN_005b9240 at 0x5b94ce, 0xfc).

Hooked, each answering from the case and with its arguments checked: the NPC
record FUN_00535ea0, the merc FUN_00574ec0 (flag 1: dead ones too), the
hireling row FUN_006564d0, the client FUN_005531c0 and its offer-taken packet
FUN_0053d7e0, the spawn FUN_005b23c0 (radius 4, 6, 12), the hire bind
FUN_00573270 and the list's reroll check FUN_00577010.

A case line is `seq exp merc rec offers spawn entry...`: exp the game's
expansion byte, merc 0 none, 1 alive, 2 dead, rec / offers whether the NPC
record and its list exist, spawn the radius that places (0..2, 3 none), an
entry `offered:hired`. An answer is `seq taken=I checked=C` (I: the entry
marked hired, -1 none; C: FUN_00577010 called).
"""
# gaps-runs: 0x579180
import random
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FREE_MERC = 0x579180
RADII = (4, 6, 12)
MUTANTS = ("dead_merc_replaced", "classic_refuses_dead", "takes_unoffered", "takes_hired", "no_recheck")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"npc_free_merc: {what}")


def gen(count, seed):
    """Every branch, with short offer lists."""
    rng = random.Random(seed)
    for seq in range(count):
        entries = [f"{int(rng.random() < 0.6)}:{int(rng.random() < 0.3)}" for _ in range(rng.randrange(1, 9))]
        yield " ".join([str(seq), str(rng.randrange(2)), str(rng.randrange(3)), str(int(rng.random() < 0.9)),
                        str(int(rng.random() < 0.9)), str(rng.choice((0, 0, 0, 1, 2, 3)))] + entries)


class Game:
    """game.exe with a game, a player, an NPC record and the hooked calls."""

    def __init__(self, exe=None):
        """Plant the buffers and hook what FUN_00579180 calls out to."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.player, self.record, self.row, self.client, self.unit = (e.alloc(0x200) for _ in range(6))
        self.table = e.alloc(0x400)
        self.merc = e.alloc(0x100)
        self.now = {}

        def regs(e):
            """The call's ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def record(e):
            """FUN_00535ea0 / FUN_00535f10: the NPC record."""
            need(regs(e) == (self.game, self.now["class"]), "record args")
            return self.record if self.now["rec"] else 0

        def merc(e):
            """FUN_00574ec0: the merc, dead ones only when asked for."""
            need(regs(e) == (self.game, self.player) and e.arg(0) == 7 and e.arg(1) in (0, 1), "merc args")
            alive_only = e.arg(1) == 0
            return self.merc if self.now["merc"] == 1 or (self.now["merc"] == 2 and not alive_only) else 0

        def row(e):
            """FUN_006564d0: the seller's hireling row."""
            need((e.arg(0), e.arg(1), e.arg(2), e.arg(3)) == (self.now["exp"], self.now["class"], 1, 0), "row args")
            return self.row

        def sent(e):
            """FUN_0053d7e0: the offer-taken packet, kept."""
            need(regs(e)[0] == self.client, "packet client")
            packet = e.read(regs(e)[1], 5)
            self.now["packets"].append((packet[0], int.from_bytes(packet[1:3], "little"), int.from_bytes(packet[3:5], "little")))
            return 0

        def spawn(e):
            """FUN_005b23c0: a unit at the case's radius only."""
            need(regs(e) == (self.game, self.player), "spawn args")
            need((e.arg(0), e.arg(1), e.arg(3)) == (0x10F, 1, 0), "spawn class / mode")
            self.now["radii"].append(e.arg(2))
            return self.unit if self.now["spawn"] < 3 and e.arg(2) == RADII[self.now["spawn"]] else 0

        def bind(e):
            """FUN_00573270: the entry bound as the merc."""
            need(regs(e) == (self.game, self.player), "bind args")
            need((e.arg(0), e.arg(1), e.arg(3)) == (self.unit, 0xFFFF, 0), "bind unit")
            self.now["bound"].append((e.arg(2) - self.table) // 16)
            return 0

        def recheck(e):
            """FUN_00577010: the reroll check, counted."""
            need(regs(e) == (self.game, self.now["class"]) and e.arg(0) == self.record, "recheck args")
            self.now["checked"] += 1
            return 0

        e.hook(0x535EA0, record, 1)
        e.hook(0x574EC0, merc, 2)
        e.hook(0x6564D0, row, 4)
        e.hook(0x5531C0, lambda e: self.client, 1)
        e.hook(0x53D7E0, sent, 0)
        e.hook(0x5B23C0, spawn, 4)
        e.hook(0x573270, bind, 4)
        e.hook(0x577010, recheck, 1)

    def answer(self, line, npc=0x96):
        """One FUN_00579180 on a case line."""
        seq, exp, merc, rec, offers, spawn, *entries = line.split()
        e = self.e
        count = len(entries)
        e.w32(self.game + 0x70, int(exp))
        e.mu.mem_write(self.game + 0x6D, b"\x01")
        e.w32(self.row + 8, 0x10F)
        e.mu.mem_write(self.row + 0x114, (500).to_bytes(2, "little") + (500 + count - 1).to_bytes(2, "little"))
        e.w32(self.record + 0x10, self.table if offers == "1" else 0)
        for at, text in enumerate(entries):
            offered, hired = map(int, text.split(":"))
            e.w32(self.table + 16 * at, 500 + at)
            e.w32(self.table + 16 * at + 4, 0x1000 + at)
            e.w32(self.table + 16 * at + 8, hired)
            e.w32(self.table + 16 * at + 12, offered)
        self.now = {"class": npc, "exp": int(exp), "merc": int(merc), "rec": int(rec), "spawn": int(spawn),
                    "packets": [], "radii": [], "bound": [], "checked": 0}
        e.call(FREE_MERC, npc, ecx=self.game, edx=self.player)
        now = self.now
        taken = [at for at, text in enumerate(entries) if e.r32(self.table + 16 * at + 8) != int(text.split(":")[1])]
        need(len(taken) <= 1, f"case {seq}: {taken}")
        if taken:
            need(now["packets"] == [(0x50, 2, 500 + taken[0])], f"case {seq}: packets {now['packets']}")
            need(now["radii"] == list(RADII[:int(spawn) + 1 if int(spawn) < 3 else 3]), f"case {seq}: radii {now['radii']}")
            need(now["bound"] == ([taken[0]] if int(spawn) < 3 else []), f"case {seq}: bound {now['bound']}")
        else:
            need(not now["packets"] and not now["radii"] and not now["bound"], f"case {seq}: stray calls")
        need(now["checked"] <= 1, "two rechecks")
        return f"{seq} taken={taken[0] if taken else -1} checked={now['checked']}"


def model(line, mutant=None):
    """The reading, line for line: the witness the mutation check compares."""
    seq, exp, merc, rec, offers, spawn, *entries = line.split()
    exp, merc, spawn = int(exp), int(merc), int(spawn)
    pairs = [tuple(map(int, t.split(":"))) for t in entries]
    if rec == "0" or offers == "0":
        return f"{seq} taken=-1 checked=0"
    if exp:
        if merc == 1 or (merc == 2 and mutant != "dead_merc_replaced"):
            return f"{seq} taken=-1 checked={int(mutant != 'no_recheck')}"
    elif merc == 1 or (merc == 2 and mutant == "classic_refuses_dead"):
        return f"{seq} taken=-1 checked=0"
    open_entries = [at for at, (offered, hired) in enumerate(pairs)
                    if (offered or mutant == "takes_unoffered") and (not hired or mutant == "takes_hired")]
    taken = open_entries[0] if open_entries else -1
    if mutant == "takes_hired" and taken >= 0 and pairs[taken][1]:
        taken = -1                                          # already set: nothing changes in the table
    # a failed spawn returns before the recheck
    checked = 0 if taken >= 0 and spawn == 3 else 1
    return f"{seq} taken={taken} checked={checked if mutant != 'no_recheck' else 0}"


def mutation_check(exe=None):
    """A baseline run against the reading (both callers' classes), then each mutant must be caught."""
    game = Game(exe)
    cases = list(gen(4000, 3))
    got = [game.answer(case, (0x96, 0xFC)[at % 2]) for at, case in enumerate(cases)]
    wrong = [(c, g, model(c)) for c, g in zip(cases, got) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} free-merc cases")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def comparable(count, seed):
    """The cases d2d can hold: record and list there, a placeable merc, and one for hire (FUN_00577010 rerolls an emptied list)."""
    return [c for c in gen(count * 4, seed) if c.split()[3:6] == ["1", "1", "0"] and "1:0" in c.split()[6:]][:count]


def inc(count, seed, exe=None):
    """Print the test's fixture: the cases d2d can hold (record and list there, one for hire, a placeable merc) and the answers."""
    game = Game(exe)
    cases = comparable(count, seed)
    print(f"// game.exe's FUN_00579180 (tools/emu/npc_free_merc.py inc {count} {seed}): a case line, then its answer.")
    for case in cases:
        print(f'    {{ "{case}", "{game.answer(case)}" }},')


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args == ["--mutation-check"]:
        mutation_check(exe)
    elif len(args) == 3 and args[0] == "gen":
        print("\n".join(comparable(int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        game = Game(exe)
        with open(args[1], encoding="ascii") as file:
            for case in file:
                print(game.answer(case.strip()))
    elif len(args) == 3 and args[0] == "inc":
        inc(int(args[1]), int(args[2]), exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
