# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: FUN_0057fca0 FUN_0054d750
"""A dead player is up again only once the corpse is made: game.exe 1.14d's death end against C->S 0x41.

    uv run python respawn_corpse.py gen > cases.txt &&             # every order of `E` and up to four `R`s
    uv run python respawn_corpse.py game < cases.txt > game.txt &&
    ../../build/tests/test_respawn_corpse --orders < cases.txt | grep ' | ' > d2d.txt &&
    uv run python respawn_corpse.py compare game.txt d2d.txt       # `N cases, M differ`; exit 1 on a difference
    uv run python respawn_corpse.py inc > ../../tests/respawn_corpse_cases.inc
    uv run python respawn_corpse.py --mutation-check               # each planted defect must be caught
    (--exe GAME.EXE after any of them but compare)

A case is an order of steps on a player who has just died (mode 0): `E` the death has played, `R` a C->S 0x41 comes.
Its line: `case | corpses up`, the corpses made and 1 when the player got up.

`E` runs FUN_00581020 (the mode's end) from its start: mode 0 goes to FUN_0057fca0, which makes the corpse
(FUN_0057f700, 0x57fd1c) and then sets mode 0x11 (FUN_00553570, 0x57fd8e, down to FUN_00624690). `R` runs the
dispatcher FUN_0054d750 on the packet: 0x41 passes in mode 0x11 alone (0x54d7a2) to FUN_0054c0e0, which asks the same
(0x54c107), heals, moves the player and starts mode 1 (FUN_005809d0(0, 1, 0, 0, 1), 0x54c229).
Hooked, not the claim: the corpse's making (counted, with the mode it was made in), what follows it (pets, the save,
the clients' updates, the animation), the stats, states and the move to town, and FUN_005809d0 (mode 1 set, its arguments checked).
"""
import itertools
import sys

CASE_STEPS, MOST_RESPAWNS = "ER", 4
MODE_END, DISPATCH, CORPSE, START_MODE = 0x581020, 0x54D750, 0x57F700, 0x5809D0
DEATH, NEUTRAL, DEAD = 0, 1, 0x11
# (address, the bytes there, the defect's): each a way the claim could be false.
MUTANTS = {
    "the dispatcher takes 0x41 in mode 0 and the handler too": ((0x54D7A5, b"\x11", b"\x00"), (0x54C10A, b"\x11", b"\x00")),
    "the death's end makes no corpse": ((0x57FD1C, b"\xe8\xdf\xf9\xff\xff", b"\x83\xc4\x0c\x90\x90"),),
    "the death's end sets mode 1": ((0x57FD89, b"\x11", b"\x01"),),
    "0x41 is dropped": ((0x54C10A, b"\x11", b"\x10"),),
}


class Rig:
    def __init__(self, exe=None, patches=()):
        import emu
        e = self.e = emu.Emu(exe) if exe else emu.Emu()
        for address, was, now in patches:
            if e.read(address, len(was)) != was:
                raise AssertionError(f"{address:#x} holds {e.read(address, len(was)).hex()}, not {was.hex()}")
            e.mu.mem_write(address, now)
        self.game, self.unit, self.path, self.client, self.packet = (e.alloc(size) for size in (0x2000, 0x200, 0x100, 0x200, 0x10))
        e.mu.mem_write(self.packet, b"\x41")
        self.corpses, self.up = [], 0
        e.hook(CORPSE, self.make_corpse, 3)
        e.hook(START_MODE, self.start_mode, 5)
        e.hook(0x5531C0, lambda e: self.client, 1)               # the player's client
        e.hook(0x538670, lambda e: 0, 0)                         # its status bits: not hardcore
        hooked = ((0x620250, 1), (0x6488C0, 1), (0x648900, 1), (0x620BB0, 1), (0x575BC0, 0), (0x538650, 1), (0x538830, 0),
                  (0x532400, 1), (0x57C980, 0), (0x64C040, 1), (0x6272E0, 1), (0x624390, 1), (0x5533D0, 0), (0x57F330, 0), (0x553990, 0),
                  (0x53FDF0, 0), (0x56DFA0, 0), (0x625D10, 1), (0x625D60, 1), (0x625DB0, 1), (0x627260, 4), (0x548520, 2),
                  (0x639DB0, 3), (0x6427F0, 1), (0x61A1B0, 1), (0x61AB70, 1), (0x53AEC0, 2), (0x620190, 1), (0x6201D0, 1))
        for address, nstack in hooked:
            e.hook(address, lambda e: 0, nstack)

    def mode(self):
        return self.e.r32(self.unit + 0x10)

    def make_corpse(self, e):
        self.corpses.append(self.mode())
        return 0

    def start_mode(self, e):
        if [e.arg(i) for i in range(5)] != [0, NEUTRAL, 0, 0, 1]:
            raise AssertionError("FUN_005809d0 not asked for mode 1")
        e.w32(self.unit + 0x10, NEUTRAL)
        self.up += 1
        return 0

    def run(self, order):
        e = self.e
        e.w32(self.unit, 0)                                      # a player
        e.w32(self.unit + 0x2C, self.path)
        e.w32(self.unit + 0x10, DEATH)
        self.corpses, self.up = [], 0
        for step in order:
            if step == "E":
                e.call(MODE_END, 0, 0, ecx=self.game, edx=self.unit)
            else:
                e.call(DISPATCH, self.packet, 1, ecx=self.game, edx=self.unit)
        if any(mode != DEATH for mode in self.corpses):
            raise AssertionError(f"a corpse made in mode {self.corpses}")
        return len(self.corpses), int(self.mode() == NEUTRAL)


def gen():
    """Up to four respawns, the death's end before, between or after them, or not come yet."""
    for count in range(1, MOST_RESPAWNS + 2):
        for order in itertools.product(CASE_STEPS, repeat=count):
            if order.count("E") <= 1 and order.count("R") <= MOST_RESPAWNS:
                yield "".join(order)


def parse(line):
    order = line.strip()
    if not order or set(order) - set(CASE_STEPS) or order.count("E") > 1 or len(order) > MOST_RESPAWNS + 1:
        sys.exit(f"bad case: {line.strip()!r}")
    return order


def compare(game_path, d2d_path):
    game, d2d = ([line.split() for line in open(path, encoding="utf-8") if line.strip()] for path in (game_path, d2d_path))
    if not game or len(game) != len(d2d) or any(len(row) != 4 or row[1] != "|" for row in game + d2d):
        sys.exit(f"empty, malformed or unequal: {len(game)} game, {len(d2d)} d2d")
    if [row[0] for row in game] != [row[0] for row in d2d]:
        sys.exit("cases out of step")
    differ = [(g, d) for g, d in zip(game, d2d, strict=True) if g != d]
    for g, d in differ:
        print("DIFF", *g, "/ d2d", *d[2:])
    print(f"{len(game)} cases, {len(differ)} differ")
    sys.exit(1 if differ else 0)


def inc(exe):
    print("// Stock game.exe 1.14d: the death's end (FUN_00581020 -> FUN_0057fca0) and C->S 0x41 (FUN_0054d750 -> FUN_0054c0e0) in")
    print("// every order; generated by tools/emu/respawn_corpse.py inc. order | the corpses made, 1 when the player is up again")
    print("struct RespawnCorpseCase { const char* order; int corpses; int up; };")
    print("constexpr RespawnCorpseCase kRespawnCorpseCases[] = {")
    rig = Rig(exe)
    for order in gen():
        corpses, up = rig.run(order)
        print(f'    {{ "{order}", {corpses}, {up} }},')
    print("};")


def outcome(rig, order):
    """What the case gives, or the check that stopped it."""
    try:
        return rig.run(order)
    except AssertionError as error:
        return str(error)


def mutation_check(exe):
    want = {order: Rig(exe).run(order) for order in gen()}
    for name, patches in MUTANTS.items():
        rig = Rig(exe, patches)
        caught = sum(outcome(rig, order) != want[order] for order in want)
        print(f"{'caught' if caught else 'MISSED'}: {name} ({caught} of {len(want)} cases)")
        if not caught:
            sys.exit(1)
    print(f"ok: {len(MUTANTS)} planted defects caught")


def main():
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1] if at + 1 < len(args) else sys.exit(__doc__)
        del args[at:at + 2]
    if args == ["gen"]:
        print(*gen(), sep="\n")
    elif args == ["game"]:
        rig, count = Rig(exe), 0
        for line in sys.stdin:
            if line.strip():
                order = parse(line)
                print(order, "|", *rig.run(order))
                count += 1
        if not count:
            sys.exit("no case on stdin")
    elif args == ["inc"]:
        inc(exe)
    elif args == ["--mutation-check"]:
        mutation_check(exe)
    elif len(args) == 3 and args[0] == "compare":
        compare(args[1], args[2])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
