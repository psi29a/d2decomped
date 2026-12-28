# SPDX-License-Identifier: GPL-3.0-or-later
"""The gem shrine, by game.exe's own FUN_00582c40 and FUN_00582ac0.

    export D2_MPQ_DIR=/path/to/d2
    uv run python gem_shrine_drop.py gen 20000 1 > cases.txt
    uv run python gem_shrine_drop.py game cases.txt > g.txt
    ../../build/tests/test_gem_shrine --cases cases.txt | diff g.txt -
    uv run python gem_shrine_drop.py inc 200 1 > ../../tests/gem_shrine_cases.inc   # the test's fixture
    uv run python gem_shrine_drop.py --mutation-check

Hooked, each answering from the case and with its arguments checked: the
inventory walk FUN_0063cd80 (ItemTypes row 0x14, after the last item), the
item's record FUN_006335f0 and code lookup FUN_00633680, the drop spot
FUN_00555da0, the item made FUN_00558d90 (its request's class, mode and spot
read), the old gem's removal FUN_0055df10, and the player's position, room,
item level, packets and sound.

A case line is `seq lo hi full n better...` (the player's seed, bit k of `full`
set when the k-th drop-spot search finds none, then the gem items in walk
order, each its BetterGem code or `non`) and an answer
`seq drop=CODE taken=I seed=LO,HI` (CODE: `-` when nothing lands; I: -1 for
none). A gem with no spot stays and the next is tried; with none raised, the
chipped one. rules::gem_shrine answers the same lines.
"""
# gaps-runs: 0x582c40 0x582ac0
import random
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GEM_SHRINE = 0x582C40
CHIPPED = ("gcw", "gcr", "gcg", "gcb", "gcy", "gcv")
BETTER = ("gfv", "gsv", "gzv", "gpv", "skf", "non")
MUTANTS = ("last_gem", "keep_gem", "into_inventory", "chipped_order", "stops_when_full")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"gem_shrine_drop: {what}")


def code_dword(code):
    """An item code as its dword, padded with spaces."""
    return struct.unpack("<I", code.ljust(4).encode("ascii"))[0]


def gen(count, seed):
    """Player seeds, refused spots and short gem lists (none, perfect only, several upgradable)."""
    rng = random.Random(seed)
    for seq in range(count):
        items = [rng.choice(BETTER) if rng.random() < 0.6 else "non" for _ in range(rng.randrange(0, 6))]
        full = rng.getrandbits(6) if rng.random() < 0.3 else 0
        yield f"{seq} {rng.getrandbits(32)} {rng.getrandbits(32)} {full} {len(items)} " + " ".join(items)


class Game:
    """game.exe with a player, a gem list and the hooked item calls."""

    def __init__(self, exe=None):
        """Plant the context {game, object, player} and hook what the shrine calls out to."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.player, self.inventory, self.ctx = e.alloc(0x200), e.alloc(0x200), e.alloc(0x40), e.alloc(0x10)
        self.room, self.made_item = e.alloc(0x10), e.alloc(0x200)
        e.w32(self.player + 0x60, self.inventory)
        e.w32(self.ctx, self.game)
        e.w32(self.ctx + 8, self.player)
        self.items, self.records, self.now = [], [], {}
        self.codes, self.made, self.taken = [], [], []

        def walk(e):
            """FUN_0063cd80(inventory, 0x14, after): the gem after `after`, else 0."""
            need((e.arg(0), e.arg(1)) == (self.inventory, 0x14), "walk args")
            after = e.arg(2)
            at = 0 if not after else self.items.index(after) + 1
            return self.items[at] if at < len(self.items) else 0

        def record(e):
            """FUN_006335f0(class): the item's record, +0xbc its BetterGem code."""
            return self.records[e.arg(0)]

        def lookup(e):
            """FUN_00633680(code): the code's class."""
            code = struct.pack("<I", e.arg(0)).decode("ascii").strip()
            self.codes.append(code)
            return 0x400 + len(self.codes) - 1

        def spot(e):
            """FUN_00555da0: a spot near the player, or none."""
            need(e.mu.reg_read(UC_X86_REG_ECX) == self.room, "spot room")
            found = self.now["spots"].pop(0) if self.now["spots"] else True
            if found:
                e.mu.mem_write(e.arg(0), struct.pack("<ii", 11, 12))
            return self.room if found else 0

        def make(e):
            """FUN_00558d90(game, request): the request's class (+0x14) and mode (+0x18)."""
            request = e.mu.reg_read(UC_X86_REG_EDX)
            need(e.mu.reg_read(UC_X86_REG_ECX) == self.game, "make game")
            need((e.r32(request + 8), e.r32(request + 0x30)) == (self.game, 2), "request game or quality")
            code = self.codes[e.r32(request + 0x14) - 0x400]
            self.made.append((code, e.r32(request + 0x18), e.s32(request + 0x1C), e.s32(request + 0x20)))
            return self.made_item

        def remove(e):
            """FUN_0055df10(game, player, item): the raised gem destroyed."""
            need((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)) == (self.game, self.player), "remove args")
            self.taken.append(self.items.index(e.arg(0)))
            return 0

        e.hook(0x63CD80, walk, 3)
        e.hook(0x6335F0, record, 1)
        e.hook(0x633680, lookup, 1)
        e.hook(0x555DA0, spot, 3)
        e.hook(0x558D90, make, 1)
        e.hook(0x55DF10, remove, 2)
        e.hook(0x620870, lambda e: 0, 2)
        e.hook(0x620BB0, lambda e: self.room, 1)
        e.hook(0x558200, lambda e: 7, 0)
        e.hook(0x627260, lambda e: 0, 4)
        e.hook(0x64C040, lambda e: 0, 1)
        e.hook(0x6287B0, lambda e: 0, 3)
        e.hook(0x628250, lambda e: 0, 1)
        e.hook(0x628320, lambda e: 0, 2)
        e.hook(0x5531C0, lambda e: 0, 1)
        e.hook(0x53D010, lambda e: 0, 2)

    def run(self, lo, hi, better, spots=()):
        """One FUN_00582c40: (items made, gems removed, the player's seed after)."""
        e = self.e
        self.items, self.records, self.codes, self.made, self.taken = [], [], [], [], []
        self.now = {"spots": list(spots)}
        arena = e.alloc(0x100 * (len(better) + 1) * 2)
        for at, code in enumerate(better):
            item, record = arena + 0x200 * at, arena + 0x200 * at + 0x100
            e.w32(item, 4)
            e.w32(item + 4, at)
            e.w32(record + 0xBC, code_dword(code))
            self.items.append(item)
            self.records.append(record)
        e.w32(self.player + 0x20, lo)
        e.w32(self.player + 0x24, hi)
        e.call(GEM_SHRINE, ecx=self.ctx)
        return self.made, self.taken, (e.r32(self.player + 0x20), e.r32(self.player + 0x24))


def line(seq, made, taken, seed):
    """An answer line."""
    return f"{seq} drop={made[0][0] if made else '-'} taken={taken[0] if taken else -1} seed={seed[0]},{seed[1]}"


def answers(lines, exe=None):
    """game.exe's answer to each case line."""
    game = Game(exe)
    for text in lines:
        seq, lo, hi, full, count, *better = text.split()
        need(int(count) == len(better), "a malformed case")
        e = game.e
        brk = e.brk
        made, taken, seed = game.run(int(lo), int(hi), better, [not int(full) >> at & 1 for at in range(8)])
        e.brk = brk
        # at most one item, on the ground (mode 3) at the spot
        need(len(made) <= 1 and all(m[1:] == (3, 11, 12) for m in made) and len(taken) <= 1, f"case {seq}: {made} {taken}")
        yield line(int(seq), made, taken, seed)


def model(case, mutant=None):
    """The reading, line for line: the witness the mutation check compares."""
    seq, lo, hi, full, _count, *better = case.split()
    seed, full = (int(lo), int(hi)), int(full)
    raised = [at for at, code in enumerate(better) if code != "non"]
    if mutant == "last_gem":
        raised = raised[::-1]
    for attempt, at in enumerate(raised):
        if not full >> attempt & 1:
            taken = -1 if mutant == "keep_gem" else at
            drop = "-" if mutant == "into_inventory" else better[at]
            return f"{int(seq)} drop={drop} taken={taken} seed={seed[0]},{seed[1]}"
        if mutant == "stops_when_full":
            return f"{int(seq)} drop=- taken=-1 seed={seed[0]},{seed[1]}"
    step = seed[0] * 0x6AC690C5 + seed[1]
    seed = (step & 0xFFFFFFFF, step >> 32)
    chipped = CHIPPED[::-1] if mutant == "chipped_order" else CHIPPED
    drop = "-" if full >> len(raised) & 1 else chipped[seed[0] % 6]
    return f"{int(seq)} drop={drop} taken=-1 seed={seed[0]},{seed[1]}"


def spot_cases(game):
    """A gem with no drop spot stays and the next is tried; with none for any, a chipped gem."""
    total = 0
    for better, spots, want_made, want_taken in (
            (("gfv", "gsv"), (False,), ["gsv"], [1]),
            (("gfv", "non", "gsv"), (False,), ["gsv"], [2]),
            (("gfv", "gsv"), (False, False), None, []),
            (("gfv",), (False, False), [], [])):
        made, taken, seed = game.run(5, 666, better, spots)
        total += 1
        if want_made is None:                               # both refused: the chipped roll
            need(len(made) == 1 and made[0][0] in CHIPPED and not taken and seed != (5, 666), f"spots {better}: {made}")
        else:
            need([m[0] for m in made] == want_made and taken == want_taken, f"spots {better}: {made} {taken}")
    return total


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    cases = list(gen(600, 3))
    got = list(answers(cases, exe))
    need(got == [model(case) for case in cases], "game.exe differs from the reading")
    total = spot_cases(Game(exe))
    print(f"ok: 600 gem shrine cases, {total} spot cases")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed, exe=None):
    """Print the test's fixture: game.exe's answers to gen's cases."""
    cases = list(gen(count, seed))
    print(f"// game.exe's FUN_00582c40 (tools/emu/gem_shrine_drop.py inc {count} {seed}): a case line, then its answer.")
    for case, answer in zip(cases, answers(cases, exe)):
        print(f'    {{ "{case}", "{answer}" }},')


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
        print("\n".join(gen(int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for answer in answers(file, exe):
                print(answer)
    elif len(args) == 3 and args[0] == "inc":
        inc(int(args[1]), int(args[2]), exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
