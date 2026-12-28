# SPDX-License-Identifier: GPL-3.0-or-later
"""The hire list as it is sent and rerolled, by game.exe's own FUN_00576770 and FUN_00577010.

    export D2_MPQ_DIR=/path/to/d2
    uv run python npc_hire_list.py --mutation-check
    uv run python npc_hire_list.py gen 20000 1 > cases.txt
    uv run python npc_hire_list.py game cases.txt > g.txt
    ../../build/tests/test_npc_hire_list --cases cases.txt > d.txt && cat g.txt | diff - d.txt
    uv run python npc_hire_list.py inc 120 1 > ../../tests/npc_hire_list_cases.inc   # test_npc_hire_list's fixture

Hooked, each answering from the case and with its arguments checked: the
clear-list packet FUN_0053b320 (0x4f), the player's game FUN_005387c0, the NPC
record FUN_00535f10, the roll FUN_00576070, the hireling row FUN_006564d0, the
entry packet FUN_0053d7b0 (0x4e) and the free FUN_0040b480.

A case line is `seq class rolled n entry...`: the NPC's class, the record's
rolled byte, an entry `offered:hired`. An answer is `seq sent=I,I rerolled=R`
(the entries FUN_00576770 sends, by index; R: FUN_00577010 frees the list,
clears the byte and rolls again).
"""
# gaps-runs: 0x576770 0x577010
import random
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

SEND, REROLL = 0x576770, 0x577010
HIRERS = (0x96, 0xC6, 0xFC, 0x203)
CLASSES = HIRERS + (0x93, 0x16F, 0x97, 0x202)
MUTANTS = ("hired_sent", "unoffered_sent", "tyrael_hires", "always_rerolls", "no_roll")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"npc_hire_list: {what}")


def gen(count, seed):
    """Classes, the rolled byte and lists from empty to mostly hired."""
    rng = random.Random(seed)
    for seq in range(count):
        hired = rng.choice((0.1, 0.5, 0.95))
        entries = [f"{int(rng.random() < 0.6)}:{int(rng.random() < hired)}" for _ in range(rng.randrange(1, 13))]
        cls = rng.choice(HIRERS) if rng.random() < 0.8 else rng.choice(CLASSES)
        yield " ".join([str(seq), str(cls), str(int(rng.random() < 0.8)), str(len(entries))] + entries)


class Game:
    """game.exe with a game, a player, an NPC record and the hooked calls."""

    def __init__(self, exe=None):
        """Plant the buffers and hook what the two functions call out to."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.player, self.npc, self.record, self.row = (e.alloc(0x200) for _ in range(5))
        self.table = e.alloc(0x450)
        self.now = {}

        def regs(e):
            """The call's ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def clear(e):
            """FUN_0053b320: the 0x4f clear-list packet."""
            need(regs(e)[0] == self.player and regs(e)[1] & 0xFF == 0x4F, "clear args")
            self.now["calls"].append("clear")
            return 0

        def game_of(e):
            """FUN_005387c0: the player's game."""
            need(regs(e)[0] == self.player, "game of player")
            return self.game

        def record(e):
            """FUN_00535ea0 / FUN_00535f10: the NPC record."""
            need(regs(e) == (self.game, self.npc), "record args")
            return self.record

        def roll(e):
            """FUN_00576070: the hire list rolled (recorded)."""
            need(regs(e) == (self.game, self.now["class"]) and e.arg(0) == self.record, "roll args")
            self.now["calls"].append("roll")
            return 0

        def row(e):
            """FUN_006564d0: the seller's hireling row."""
            need((e.arg(0), e.arg(1), e.arg(2), e.arg(3)) == (1, self.now["class"], 0, 0), "row args")
            return self.row

        def entry(e):
            """FUN_0053d7b0: one 0x4e entry packet, kept."""
            need(regs(e)[0] == self.player, "entry client")
            packet = e.read(regs(e)[1], 7)
            need(packet[0] == 0x4E, "entry packet")
            name, seed = int.from_bytes(packet[1:3], "little"), int.from_bytes(packet[3:7], "little")
            need(seed == 0x1000 + name - 500, "entry seed")
            self.now["sent"].append(name - 500)
            return 0

        def free(e):
            """FUN_0040b480: the list freed."""
            need(regs(e)[1] == self.table, "free args")
            self.now["calls"].append("free")
            return 0

        e.hook(0x53B320, clear, 0)
        e.hook(0x5387C0, game_of, 0)
        e.hook(0x535F10, record, 1)
        e.hook(0x576070, roll, 1)
        e.hook(0x6564D0, row, 4)
        e.hook(0x53D7B0, entry, 0)
        e.hook(0x40B480, free, 3)

    def answer(self, line):
        """One FUN_00576770 then one FUN_00577010 on a case line's list."""
        seq, cls, rolled, count, *entries = line.split()
        cls, rolled = int(cls), int(rolled)
        need(int(count) == len(entries), "a malformed case")
        e = self.e
        e.w32(self.game + 0x70, 1)
        e.mu.mem_write(self.row + 0x114, (500).to_bytes(2, "little") + (500 + len(entries) - 1).to_bytes(2, "little"))
        e.w32(self.npc + 4, cls)
        e.w32(self.record + 0x10, self.table)
        e.mu.mem_write(self.record + 0x21, bytes([rolled]))
        for at, text in enumerate(entries):
            offered, hired = map(int, text.split(":"))
            e.w32(self.table + 16 * at, 500 + at)
            e.w32(self.table + 16 * at + 4, 0x1000 + at)
            e.w32(self.table + 16 * at + 8, hired)
            e.w32(self.table + 16 * at + 12, offered)
        self.now = {"class": cls, "sent": [], "calls": []}
        e.call(SEND, self.npc, ecx=self.game, edx=self.player)
        sent = self.now["sent"]
        want = ([] if cls not in HIRERS else ["clear"] + ([] if rolled else ["roll"]))
        need(self.now["calls"] == want, f"case {seq}: send calls {self.now['calls']}")
        self.now["calls"] = []
        e.call(REROLL, self.record, ecx=self.game, edx=cls)
        calls = self.now["calls"]
        need(calls in ([], ["free", "roll"]), f"case {seq}: reroll calls {calls}")
        if calls:
            need(e.r32(self.record + 0x10) == 0 and e.read(self.record + 0x21, 1) == b"\0", f"case {seq}: not cleared")
        return f"{seq} sent={','.join(map(str, sent)) or '-'} rerolled={int(bool(calls))}"


def model(line, mutant=None):
    """The reading, line for line: the witness the mutation check compares."""
    seq, cls, rolled, _count, *entries = line.split()
    cls = int(cls)
    pairs = [tuple(map(int, t.split(":"))) for t in entries]
    open_entries = [at for at, (offered, hired) in enumerate(pairs)
                    if (offered or mutant == "unoffered_sent") and (not hired or mutant == "hired_sent")]
    hirers = HIRERS + ((0x16F,) if mutant == "tyrael_hires" else ())
    sent = open_entries if cls in hirers else []
    if mutant == "no_roll" and rolled == "0":
        sent = []
    listed = [at for at, (offered, hired) in enumerate(pairs) if offered and not hired]
    rerolled = int(not listed or mutant == "always_rerolls")
    return f"{seq} sent={','.join(map(str, sent)) or '-'} rerolled={rerolled}"


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game(exe)
    cases = list(gen(4000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c)) for c, g in zip(cases, got) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} hire-list cases")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def comparable(count, seed):
    """The cases d2d takes: a hire NPC's rolled list."""
    return [c for c in gen(count * 3, seed) if int(c.split()[1]) in HIRERS and c.split()[2] == "1"][:count]


def inc(count, seed, exe=None):
    """Print the test's fixture: a hire NPC's rolled lists and game.exe's answers."""
    game = Game(exe)
    cases = comparable(count, seed)
    print(f"// game.exe's FUN_00576770 / FUN_00577010 (tools/emu/npc_hire_list.py inc {count} {seed}): a case line, then its answer.")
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
