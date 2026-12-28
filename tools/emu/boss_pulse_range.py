# SPDX-License-Identifier: GPL-3.0-or-later
"""A boss's aura pulses in stock game.exe 1.14d with no player near: unit event 8 keeps its grid.

    export D2_MPQ_DIR=/path/to/data                                   # its bin/game.exe
    cd tools/emu && .venv/bin/python boss_pulse_range.py gen 2000 1 > cases.txt   # `seq level start away back end`
    .venv/bin/python boss_pulse_range.py game cases.txt > game.txt            # each case and `| pulse frames`
    ../../build/tests/test_boss_pulse_range --cases cases.txt | grep ' | ' > d2d.txt
    .venv/bin/python boss_pulse_range.py compare game.txt d2d.txt             # `N cases, M differ`; exit 1 on a difference
    .venv/bin/python boss_pulse_range.py inc 300 1 > ../../tests/boss_pulse_range_cases.inc
    .venv/bin/python boss_pulse_range.py --mutation-check                     # the model against game.exe, then 3 mutants caught

A case: a boss's aura (Conviction, perdelay 50) at `level` starts at frame `start` (its first mode start,
FUN_0056fc50); every player is out of its reach (d2d: more than 30 cells off) from frame `away` until frame `back`,
and the run ends at frame `end`. The answer: the frames a pulse lands that a player in reach can see, i.e. the
pulse frames in [start, end] outside [away, back). game.exe's code has no player, room or distance input at all
(below), so `away` and `back` only pick which of its pulse frames are printed.
Run for real: the aura start FUN_0056fc50 (its cast, then FUN_0056cda0), the arming FUN_0056cda0 (the drop
FUN_00540e60 and the filing FUN_005417d0 -> FUN_005416b0 with its node allocator), the frame's walk (FUN_005414d0,
FUN_00541060 and the dispatch FUN_005a7f80: event 8 has no state gate, the byte at 0x5a7fed is 0) and event 8's
handler FUN_0056fcb0 (table 0x6e2490 slot 8) on its skill-id branch: the aura's state on the unit, its stat list's
0x15f (level) and 0x15e (skill), the cast FUN_0056f7f0, then FUN_0056cda0 again with no test of the cast's answer.
Hooked (inputs and effects, not the claim): the cast FUN_0056f7f0 (recorded: the frame, the skill, the level; its
area walk is what finds a foe in reach), the skill node and its accessors FUN_00620250, FUN_00643ce0, FUN_006442a0,
the perdelay calc FUN_00646ca0 (50), the state test FUN_00639df0, its list FUN_006256b0, the stat reads
FUN_00625d00 and the skill lookup FUN_006439f0. The Skills row is a fake table behind game.exe's pointer at 0x744304.
So once a boss's aura has started, it pulses at `start` and on every frame f with (f - 1) % 50 == 0 after it,
whoever is near; a player coming back into reach sees its next pulse on that grid.
"""
import itertools
import random
import struct
import sys

import emu

USAGE = "usage: boss_pulse_range.py gen N SEED | game CASES | compare GAME D2D | inc N SEED | --mutation-check"
GLOBAL, TABLE = 0x744304, 0x6E2490       # the data tables' pointer; the monster's event handlers by type
WALK, START, AURA_FLAG = 0x5414D0, 0x56FC50, 0x6CE27C
SKILL, STATE, PERDELAY, CALC = 1, 5, 50, 0x1234
LEVEL, START_RANGE, SPAN = (1, 60), (1, 1 << 20), 400   # case bounds: level, start frame, end - start at most
MUTATIONS = (                            # (patches, what they do)
    (((0x56FE1B, b"\x90" * 5),), "event 8's handler doesn't file the next pulse"),
    (((0x56CE1F, b"\x00"),), "FUN_0056cda0's grid without its + 1"),
    (((0x56FC92, b"\x90" * 5),), "the aura's start doesn't cast at once"),
)


class Rig:
    """One monster and an event manager in game.exe, patched if asked."""

    def __init__(self, patches=()):
        """Load game.exe, apply the patches, build the tables and hook the callees."""
        self.e = e = emu.Emu()
        for at, data in patches:
            e.mu.mem_write(at, data)
            e.mu.ctl_remove_cache(at, at + len(data))
        if e.r32(TABLE + 8 * 4) != 0x56FCB0 or e.read(0x5A7FED, 1) != b"\x00":
            raise SystemExit("boss_pulse_range: event 8 isn't FUN_0056fcb0 with no gate in this game.exe")
        self.game, self.mgr, self.blocks, self.unit = e.alloc(0x200), e.alloc(0x1000), e.alloc(0x8000), e.alloc(0x200)
        self.level, self.casts = 1, []
        tables, rows = e.alloc(0x1000), e.alloc(2 * 0x23C)
        e.w32(GLOBAL, tables)
        e.w32(tables + 0xBA0, 2)                        # two Skills rows; the aura is row 1
        e.w32(tables + 0xB98, rows)
        e.w32(tables + 0xC4, 200)                       # states
        row = rows + SKILL * 0x23C
        e.mu.mem_write(row + 4, e.read(AURA_FLAG, 1))   # the aura bit FUN_0056cda0 asks for
        e.mu.mem_write(row + 0x80, struct.pack("<h", STATE))
        e.w32(row + 0x128, CALC)
        node, stats = e.alloc(16), e.alloc(16)
        e.hook(0x620250, lambda e: node, 1)
        e.hook(0x643CE0, lambda e: SKILL if e.arg(0) == node else 0, 3)
        e.hook(0x6442A0, lambda e: self.level, 3)
        e.hook(0x646CA0, self.calc, 4)
        e.hook(0x639DF0, lambda e: int(e.arg(0) == self.unit and e.arg(1) == STATE), 2)
        e.hook(0x6256B0, lambda e: stats if e.arg(1) == STATE else 0, 2)
        e.hook(0x625D00, lambda e: {0x15F: self.level, 0x15E: SKILL}.get(e.arg(1), 0) if e.arg(0) == stats else 0, 3)
        e.hook(0x6439F0, lambda e: node if e.mu.reg_read(emu.UC_X86_REG_EDX) == SKILL else 0, 0)
        e.hook(0x56F7F0, self.cast, 5)

    def calc(self, e):
        """FUN_00646ca0: the perdelay calc of the aura's row, asked for at the unit's level."""
        if (e.arg(1), e.arg(2), e.arg(3)) != (CALC, SKILL, self.level):
            raise RuntimeError(f"calc asked for {e.arg(1):#x} {e.arg(2)} {e.arg(3)}")
        return PERDELAY

    def cast(self, e):
        """FUN_0056f7f0 (ECX game, EDX unit, skill, level, ...): a pulse, at the game's frame."""
        self.casts.append((e.r32(self.game + 0xA8), e.arg(0), e.arg(1)))
        return 1

    def reset(self):
        """An empty event manager (game +0xb8) with its free nodes, and a monster with no events."""
        e = self.e
        e.mu.mem_write(self.mgr, bytes(0x1000))
        e.mu.mem_write(self.blocks, bytes(0x8000))
        e.mu.mem_write(self.unit, bytes(0x200))
        e.w32(self.game + 0xB8, self.mgr)
        e.w32(self.mgr + 0xA1C, self.blocks)
        nodes = [self.blocks + 0x30 * index for index in range(600)]
        for node, after in itertools.pairwise(nodes):
            e.w32(node + 0x1C, after)
        e.w32(self.blocks + 0x7080, nodes[0])
        e.w32(self.unit, 1)                              # a monster
        e.w32(self.unit + 0xC, 7)
        self.casts = []

    def run(self, case):
        """A case's frames on game.exe: every pulse frame in [start, end]."""
        _, level, start, _, _, end = case
        self.reset()
        self.level = level
        self.e.w32(self.game + 0xA8, start)
        self.e.call(START, ecx=self.game, edx=self.unit, limit=200000)      # the mode start's FUN_0056fc50
        for frame in range(start + 1, end + 1):
            self.e.w32(self.game + 0xA8, frame)
            self.e.call(WALK, ecx=self.game, limit=200000)
        if any(cast[1:] != (SKILL, level) for cast in self.casts):
            raise RuntimeError(f"a cast with another skill or level: {self.casts}")
        return [cast[0] for cast in self.casts]


def seen(case, frames):
    """The pulse frames a player in reach sees: those outside the case's [away, back)."""
    _, _, _, away, back, _ = case
    return [frame for frame in frames if not away <= frame < back]


def model(case):
    """The rule d2d ports: a pulse at the start, then on every frame one past a multiple of 50."""
    _, _, start, _, _, end = case
    return [start] + [frame for frame in range(start + 1, end + 1) if (frame - 1) % PERDELAY == 0]


MAX_SEQ = 1_000_000  # test_boss_pulse_range's d2d::test::kMaxCases


def gen(count, seed):
    """`seq level start away back end`: starts on and off the grid, absences across zero to several pulses."""
    rng = random.Random(seed)
    for seq in range(count):
        level = rng.randint(*LEVEL)
        start = rng.choice((rng.randint(*START_RANGE), rng.randrange(1, 1 << 14) * PERDELAY + rng.choice((0, 1, 2, 49))))
        start = min(max(start, START_RANGE[0]), START_RANGE[1])
        away = start + rng.randint(1, 120)
        back = away + rng.choice((rng.randint(1, 49), rng.randint(1, 200), rng.randrange(1, 4) * PERDELAY))
        end = min(back + rng.randint(0, 120), start + SPAN)
        if back > end:
            back = end
        yield seq, level, start, away, back, end


def parse(line):
    """A case line's six numbers, bounded; None for anything else."""
    words = line.split()
    if len(words) != 6 or not all(word.isdecimal() for word in words):
        return None
    seq, level, start, away, back, end = case = tuple(map(int, words))
    ok = seq <= MAX_SEQ and LEVEL[0] <= level <= LEVEL[1] and START_RANGE[0] <= start <= START_RANGE[1]
    return case if ok and start < away <= back <= end <= start + SPAN else None


def game(path):
    """Each case of the file with the pulse frames game.exe lands where a player can see them."""
    rig, count = Rig(), 0
    with open(path) as file:
        for line in file.read().splitlines():
            if not line.strip():
                continue
            case = parse(line)
            if case is None:
                sys.exit(f"bad case: {line.strip()}")
            print(*case, "|", *seen(case, rig.run(case)))
            count += 1
    if not count:
        sys.exit("no cases")


def compare(game_path, d2d_path):
    """Line-for-line: `N cases, M differ`; exit 1 on a difference or a bad input."""
    def read(path):
        """The file's records, each a case and its pulse frames."""
        with open(path) as file:
            records = [line.strip() for line in file.read().splitlines() if line.strip()]
        for record in records:
            case, sep, after = record.partition(" |")
            if not sep or parse(case) is None or not all(word.isdecimal() for word in after.split()):
                sys.exit(f"bad record, {path}: {record}")
        return records
    theirs, ours = read(game_path), read(d2d_path)
    if not theirs or len(theirs) != len(ours):
        sys.exit(f"bad input: {len(theirs)} game lines, {len(ours)} d2d lines")
    differ = [(a, b) for a, b in zip(theirs, ours, strict=True) if a != b]
    for a, b in differ[:10]:
        print(f"game {a}\nd2d  {b}")
    print(f"{len(theirs)} cases, {len(differ)} differ")
    sys.exit(1 if differ else 0)


def inc(count, seed):
    """The frozen cases for the d2d test: the case and game.exe's seen pulse frames."""
    rig, cases = Rig(), list(gen(count, seed))
    print("// Stock game.exe 1.14d: a boss's aura pulses (FUN_0056fc50, event 8 FUN_0056fcb0 -> FUN_0056cda0) with no")
    print(f"// player near; generated by tools/emu/boss_pulse_range.py inc {count} {seed}.")
    print("// seq level start away back end, then the pulse frames outside [away, back), 0-padded")
    width = max(len(seen(case, rig.run(case))) for case in cases)
    print(f"struct BossPulseCase {{ int seq, level, start, away, back, end, count; int frames[{width}]; }};")
    print("constexpr BossPulseCase kBossPulseCases[] = {")
    for case in cases:
        frames = seen(case, rig.run(case))
        padded = frames + [0] * (width - len(frames))
        print(f"    {{ {', '.join(map(str, case))}, {len(frames)}, {{ {', '.join(map(str, padded))} }} }},")
    print("};")


def check(patches=()):
    """The model against game.exe (patched): (cases run, cases that differ)."""
    rig, run, differ = Rig(patches), 0, 0
    for case in gen(300, 5):
        run += 1
        try:
            differ += rig.run(case) != model(case)
        except RuntimeError:                             # a mutant may fault the emulator: caught either way
            if not patches:
                raise
            return run, differ + 1
    return run, differ


def mutation_check():
    """game.exe against the model, then each mutant, which must differ somewhere."""
    run, differ = check()
    if not run or differ:
        sys.exit(f"mismatch: {run} cases, {differ} differ")
    print(f"ok: {run} cases, game.exe pulses at the start and on the 50-frame grid with no player input")
    for patches, what in MUTATIONS:
        _, caught = check(patches)
        if not caught:
            sys.exit(f"not caught: {what}")
        print(f"caught: {what}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 3 and a[0] == "gen":
        if not 0 <= int(a[1]) <= MAX_SEQ + 1:
            sys.exit(f"gen: count 0..{MAX_SEQ + 1}")
        for one in gen(int(a[1]), int(a[2])):
            print(*one)
    elif len(a) == 2 and a[0] == "game":
        game(a[1])
    elif len(a) == 3 and a[0] == "compare":
        compare(a[1], a[2])
    elif len(a) == 3 and a[0] == "inc":
        inc(int(a[1]), int(a[2]))
    elif a == ["--mutation-check"]:
        mutation_check()
    else:
        sys.exit(USAGE)
