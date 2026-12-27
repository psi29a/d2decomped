# SPDX-License-Identifier: GPL-3.0-or-later
"""A dead merc's resurrection, by game.exe's own FUN_00579c00 (FUN_00576d90 and FUN_006637b0 under it).

    export D2_MPQ_DIR=/path/to/d2
    uv run python npc_resurrect.py --mutation-check
    uv run python npc_resurrect.py gen 20000 1 > cases.txt
    uv run python npc_resurrect.py game cases.txt > g.txt
    ../../build/tests/test_npc_resurrect --cases cases.txt > d.txt && cat g.txt | diff - d.txt
    uv run python npc_resurrect.py inc 120 1 > ../../tests/npc_resurrect_cases.inc   # test_npc_resurrect's fixture

Hooked, each answering from the case and with its arguments checked: the talked
NPC FUN_00554d00 and the unit lookup FUN_00552f60, the merc FUN_00574ec0, the
stat read FUN_00625480 and the gold writes FUN_0053ff00 / FUN_00627260 /
FUN_006272b0 / FUN_00623460, the revive's mode FUN_00624690, maximum life
FUN_00625d10, placement FUN_00579aa0, the client FUN_005531c0 / FUN_0053e0e0
and the reply FUN_0053d740. FUN_00576d90 and FUN_006637b0 run for real.

A case line is `seq talk class merc level gold stash`: talk 1 when the guid is
the talked NPC (0: another unit, 2: no unit), merc 0 none, 1 alive, 2 dead. An
answer is `seq code=C gold=G stash=S merc=M` (code: S->C 0x2a's).
"""
# gaps-runs: 0x579c00 0x576d90 0x6637b0
import random
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

RESURRECT = 0x579C00
HIRERS = (0x96, 0xC6, 0xFC, 0x16F, 0x203)
CLASSES = HIRERS + (0x93, 0x94, 0x97, 0xC5, 0xC7, 0xFB, 0xFD, 0x16E, 0x170, 0x202, 0x204)
MUTANTS = ("no_tyrael", "cap_ignored", "stash_unused", "dead_bit_only", "none_pays")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"npc_resurrect: {what}")


def cost(level):
    """FUN_006637b0: level^2 / 2 * 15, 50000 at most."""
    return min(level * level // 2 * 15, 50000)


def gen(count, seed):
    """Every branch: NPC, class, merc, levels, gold either side of the cost."""
    rng = random.Random(seed)
    for seq in range(count):
        level = rng.choice((1, 2, 3, 5, 12, 34, 57, 81, 82, 98, 99))
        total = max(0, cost(level) + rng.choice((-100, -1, 0, 1, 50, 100000)))
        gold = rng.choice((0, total, total // 2, rng.randrange(0, total + 1)))
        cls = rng.choice(HIRERS) if rng.random() < 0.8 else rng.choice(CLASSES)
        yield " ".join(map(str, (seq, rng.choice((1,) * 10 + (0, 2)), cls, rng.choice((2, 2, 2, 2, 0, 1)), level,
                                 gold, total - gold)))


class Game:
    """game.exe with a player, an NPC, a merc and the hooked calls."""

    def __init__(self, exe=None):
        """Plant game, player, NPC and merc and hook what FUN_00579c00 calls out to."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.player, self.npc, self.other, self.merc = (e.alloc(0x200) for _ in range(5))
        self.client = e.alloc(0x10)
        self.now = {}

        def regs(e):
            """The call's ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def stack(e, at):
            """Stack argument `at`, signed."""
            return e.s32(e.mu.reg_read(UC_X86_REG_ESP) + 4 + 4 * at)

        def talked(e):
            """FUN_00554d00: the NPC the player talks to."""
            need(regs(e) == (self.game, self.player), "talk args")
            return self.npc

        def unit(e):
            """FUN_00552f60: the case's unit for the guid."""
            need(regs(e) == (self.game, 1) and e.arg(0) == 0x1234, "lookup args")
            return {0: self.other, 1: self.npc, 2: 0}[self.now["talk"]]

        def merc(e):
            """FUN_00574ec0: the merc, dead ones only when asked for."""
            need(regs(e) == (self.game, self.player) and (e.arg(0), e.arg(1)) == (7, 1), "merc args")
            return self.merc if self.now["merc"] else 0

        def stat(e):
            """FUN_00625480: the merc's level or the player's gold."""
            who, ident = e.arg(0), e.arg(1)
            need(e.arg(2) == 0, "stat layer")
            if who == self.merc:
                need(ident == 0xC, "merc stat")
                return self.now["level"]
            need(who == self.player and ident in (0xE, 0xF), "player stat")
            return self.now["gold"][ident]

        def add(e):
            """FUN_0053ff00: gold added, floored at 0."""
            need(regs(e)[0] == self.player, "add unit")
            ident = regs(e)[1]
            self.now["gold"][ident] = max(0, self.now["gold"][ident] + stack(e, 0))
            return 0

        def put(e):
            """FUN_00627260: a stat written."""
            who, ident, value = e.arg(0), e.arg(1), e.arg(2)
            if who == self.merc:
                need((ident, value) == (6, 0x7700), "merc life")
                self.now["calls"].append("life")
            else:
                need(who == self.player, "set unit")
                self.now["gold"][ident] = value
            return 0

        def bank(e):
            """FUN_006272b0: gold added to the stash."""
            need(e.arg(0) == self.player and e.arg(1) == 0xF, "bank add")
            self.now["gold"][0xF] += stack(e, 2)
            return 0

        def mode(e):
            """FUN_00624690: the revived merc's mode."""
            need((e.arg(0), e.arg(1)) == (self.merc, 1), "mode args")
            self.now["calls"].append("mode")
            return 0

        def place(e):
            """FUN_00579aa0: the merc put by the player."""
            need(regs(e) == (self.game, self.player) and e.arg(0) == self.merc, "place args")
            self.now["calls"].append("place")
            return 0

        def state_send(e):
            """FUN_0053e0e0: the client's merc packet."""
            need(regs(e) == (self.client, 0xFFFF) and e.arg(0) == 0, "0053e0e0 args")
            return 0

        def reply(e):
            """FUN_0053d740: the S->C 0x2a reply, its code kept."""
            need(regs(e)[0] == self.client and regs(e)[1] & 0xFF == 0x2A, "reply client")
            need(e.arg(1) == self.now["gold"][0xE], "reply gold")
            code = e.arg(0)
            need((e.arg(2), e.arg(3)) == ((0x4321, 0) if code == 5 else (0xFFFFFFFF, 0)), f"reply tail {e.arg(2):x}")
            self.now["codes"].append(code)
            return 0

        e.hook(0x554D00, talked, 0)
        e.hook(0x552F60, unit, 1)
        e.hook(0x574EC0, merc, 2)
        e.hook(0x625480, stat, 3)
        e.hook(0x53FF00, add, 1)
        e.hook(0x627260, put, 4)
        e.hook(0x6272B0, bank, 4)
        e.hook(0x623460, lambda e: 0x7FFFFFFF, 1)
        e.hook(0x624690, mode, 2)
        e.hook(0x625D10, lambda e: 0x7700, 1)
        e.hook(0x579AA0, place, 1)
        e.hook(0x5531C0, lambda e: self.client, 1)
        e.hook(0x53E0E0, state_send, 1)
        e.hook(0x53D740, reply, 4)

    def answer(self, line):
        """One FUN_00579c00 on a case line."""
        seq, talk, cls, merc, level, gold, stash = map(int, line.split())
        e = self.e
        e.w32(self.npc + 4, cls)
        e.w32(self.other + 4, cls)
        e.w32(self.merc + 0xC, 0x4321)
        e.w32(self.merc + 0xC4, 0x10000 | 0x40 if merc == 2 else 0x40)
        self.now = {"talk": talk, "merc": merc, "level": level, "gold": {0xE: gold, 0xF: stash}, "codes": [], "calls": []}
        e.call(RESURRECT, 0x1234, ecx=self.game, edx=self.player)
        now = self.now
        need(len(now["codes"]) == 1, f"case {seq}: replies {now['codes']}")
        code = now["codes"][0]
        need(now["calls"] == (["mode", "life", "place"] if code == 5 else []), f"case {seq}: calls {now['calls']}")
        flags = e.r32(self.merc + 0xC4)
        need(flags & ~0x10000 == 0x40, "other merc flags")
        state = "none" if not merc else "dead" if flags & 0x10000 else "alive"
        return f"{seq} code={code} gold={now['gold'][0xE]} stash={now['gold'][0xF]} merc={state}"


def model(line, mutant=None):
    """The reading, line for line: the witness the mutation check compares."""
    seq, talk, cls, merc, level, gold, stash = map(int, line.split())
    hirers = HIRERS if mutant != "no_tyrael" else tuple(c for c in HIRERS if c != 0x16F)
    state = ("none", "alive", "dead")[merc]
    price = level * level // 2 * 15 if mutant == "cap_ignored" else cost(level)
    have = gold if mutant == "stash_unused" else gold + stash
    if talk != 1 or cls not in hirers or (not merc and mutant != "none_pays") or (merc == 1 and mutant == "dead_bit_only"):
        code = 9
    elif have < price:
        code = 12
    else:
        code = 5
        paid = min(gold, price)
        gold, stash = gold - paid, stash - (price - paid)
        state = "alive" if merc else "none"
    return f"{seq} code={code} gold={gold} stash={stash} merc={state}"


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game(exe)
    cases = list(gen(4000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c)) for c, g in zip(cases, got) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} resurrect cases")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def comparable(count, seed):
    """The cases d2d takes: the talked NPC and no live merc."""
    return [c for c in gen(count * 2, seed) if c.split()[1] == "1" and c.split()[3] != "1"][:count]


def inc(count, seed, exe=None):
    """Print the test's fixture: the cases d2d takes (the talked NPC, no live merc) and game.exe's answers."""
    game = Game(exe)
    cases = comparable(count, seed)
    print(f"// game.exe's FUN_00579c00 (tools/emu/npc_resurrect.py inc {count} {seed}): a case line, then its answer.")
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
