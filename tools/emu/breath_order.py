# SPDX-License-Identifier: GPL-3.0-or-later
"""A breath's run and a think due the same frame, in stock game.exe 1.14d: they run in the order they were filed.

    export D2_MPQ_DIR=/path/to/data                                  # its bin/game.exe
    cd tools/emu && .venv/bin/python breath_order.py gen > cases.txt      # `do calc3 due when mode`
    .venv/bin/python breath_order.py game cases.txt > game.txt            # each case and `| flames breathing`
    ../../build/tests/test_breath_think --breath-order cases.txt > d2d.txt
    .venv/bin/python breath_order.py compare game.txt d2d.txt             # `N cases, M differ`; exit 1 on a difference
    .venv/bin/python breath_order.py --mutation-check                     # the model against game.exe, then 4 mutants caught

A case: the breath's do (95, or Imp Inferno's 126), its frames between runs (calc3; 3 for 126), the frame the think
comes due counted from the first run's, when the think is filed (0: before the first run; 1: just after it; 2: as
Taunt's do does it, FUN_00540e60(unit, 2, 0) then a think for the next frame, before the frame before its due one is
walked) and whether the think starts a mode. The answer: the flames sent through the due frame, and whether a run
is still filed.
Run for real: the filing (FUN_005417d0 -> FUN_005416b0, with its node allocator), the frame's walk (FUN_005414d0,
FUN_00541060 and the dispatch FUN_005a7f80), the drops (FUN_00540e60 / FUN_00540cd0), the mode start's clear
(FUN_00553990) and the breath's do FUN_005cc4e0 as the event 0 handler (it drops types 1 and 0, then files its next
run). 126 runs the same do with calc3 3, standing in for FUN_005d1350's own filing (frame + 3).
Hooked (inputs and effects, not the claim): the table 0x6e2490's type 2 handler (a stub: records, and calls
FUN_00553990 when the case's think starts a mode), type 0's (FUN_005cc4e0 itself, not the mode's route to it), and in
the do FUN_00620250, FUN_0046ace0, FUN_0045adf0, FUN_0045ae20, FUN_0056d2c0 (a point), FUN_0059fa30 (counted: a
flame), FUN_005cc2e0, FUN_005cc440, FUN_006444a0 (an end far off), FUN_00646ca0 (calc3), FUN_00639df0 (state 0xc
only) and FUN_005cc3b0. The Skills row is a fake table behind game.exe's pointer at 0x744304.
"""
import itertools
import struct
import sys

import emu

USAGE = "usage: breath_order.py gen | game CASES | compare GAME D2D | --mutation-check"
FRAME, END = 1000, 100000                # the first run's frame; the breath's end, past every case
GLOBAL, TABLE = 0x744304, 0x6E2490       # the data tables' pointer; the monster's event handlers by type
FILE, WALK, DROP, CLEAR, BREATH = 0x5417D0, 0x5414D0, 0x540E60, 0x553990, 0x5CC4E0
MUTATIONS = (                            # (patches, what they do)
    (((0x541540, b"\x04\x06"), (0x541083, b"\x20")), "the walk goes from the bucket's tail back: the last filed first"),
    (((0x553995, b"\x05"),), "a mode start no longer drops event 0"),
    (((0x5CC63A, b"\x02"),), "the breath's do drops the think (type 2), not the mode's end"),
    (((0x5CC65B, b"\x41\x90"),), "the breath's next run a frame on, not calc3"),
)


class Rig:
    """One monster and an event manager in game.exe, patched if asked."""

    def __init__(self, patches=()):
        """Load game.exe, apply the patches, build the tables and hook the callees."""
        self.e = e = emu.Emu()
        for at, data in patches:
            self.patch(at, data)
        self.game, self.mgr, self.blocks, self.unit = e.alloc(0x200), e.alloc(0x1000), e.alloc(0x8000), e.alloc(0x200)
        self.flames, self.calc3, self.mode = 0, 1, 0
        tables, rows, info = e.alloc(0x1000), e.alloc(0x23C), e.alloc(0x200)
        e.w32(GLOBAL, tables)
        e.w32(tables + 0xBA0, 1)                        # one Skills row, id 0 (the re-run's argument)
        e.w32(tables + 0xB98, rows)
        e.w32(tables + 0xB6C, 1)                        # its srvmissilea, row 0 (+0x48)
        for address, nstack in {0x45ADF0: 0, 0x45AE20: 0, 0x5CC2E0: 2, 0x5CC440: 0, 0x5CC3B0: 0}.items():
            e.hook(address, lambda e: 0, nstack)
        e.hook(0x620250, lambda e: 1, 1)
        e.hook(0x46ACE0, lambda e: info, 0)
        e.hook(0x56D2C0, lambda e: 1, 2)
        e.hook(0x59FA30, self.flame, 0)
        e.hook(0x6444A0, lambda e: END, 1)
        e.hook(0x646CA0, lambda e: self.calc3, 4)
        e.hook(0x639DF0, lambda e: int(e.arg(1) == 0xC), 2)    # breathing; not frozen (1), not 0x36
        record, think = e.alloc(16), e.alloc(64)
        e.hook(record, lambda e: self.mode, 0)
        code = bytearray(b"\x51\x52")                           # push ecx; push edx
        code += b"\xe8" + struct.pack("<i", record - (think + len(code) + 5))
        code += b"\x5a\x59\x85\xc0\x74\x05"                     # pop edx; pop ecx; test eax, eax; je +5
        code += b"\xe8" + struct.pack("<i", CLEAR - (think + len(code) + 5))
        code += b"\xc2\x08\x00"                                 # ret 8
        e.mu.mem_write(think, bytes(code))
        e.w32(TABLE, BREATH)
        e.w32(TABLE + 8, think)

    def patch(self, at, data):
        """Write `data` over game.exe at `at`."""
        self.e.mu.mem_write(at, data)
        self.e.mu.ctl_remove_cache(at, at + len(data))

    def flame(self, e):
        """FUN_0059fa30: a flame made."""
        self.flames += 1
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
        self.flames = 0

    def file(self, kind, frame):
        """FUN_005417d0(ECX game, EDX unit, type, frame, 0, 0)."""
        self.e.call(FILE, kind, frame, 0, 0, ecx=self.game, edx=self.unit, limit=100000)

    def filed(self, kind):
        """Whether the unit's event list (+0xdc, next +0x24) holds one of type `kind`."""
        node = self.e.r32(self.unit + 0xDC)
        for _ in range(600):
            if not node:
                return False
            if self.e.read(node, 1)[0] == kind:
                return True
            node = self.e.r32(node + 0x24)
        return False

    def run(self, case):
        """A case's frames on game.exe: (flames sent, a run still filed)."""
        do, calc3, due, when, mode = case
        self.reset()
        self.calc3, self.mode = calc3, mode
        due_frame = FRAME + due
        self.e.w32(self.game + 0xA8, FRAME - 1)
        self.file(0, FRAME)
        if when == 0:
            self.file(2, due_frame)
        for frame in range(FRAME, due_frame + 1):
            self.e.w32(self.game + 0xA8, frame)
            if when == 2 and frame == due_frame - 1:
                self.e.call(DROP, 2, 0, ecx=self.game, edx=self.unit, limit=100000)
                self.file(2, frame + 1)
            self.e.call(WALK, ecx=self.game, limit=100000)
            if when == 1 and frame == FRAME:
                self.file(2, due_frame)
        return self.flames, int(self.filed(0))


def model(case):
    """The rule d2d ports: a frame's events run in filing order; a mode's start drops a run not yet run."""
    do, calc3, due, when, mode = case
    events = [(0, 0)]                                    # (frame due, type), in filing order
    if when == 0:
        events.append((due, 2))
    flames = 0
    for frame in range(due + 1):
        if when == 2 and frame == due - 1:
            events = [event for event in events if event[1] != 2] + [(frame + 1, 2)]
        for event in [event for event in events if event[0] == frame]:
            if event not in events:
                continue                                 # dropped by one that ran before it
            events.remove(event)
            if event[1] == 0:
                flames += 1
                events = [other for other in events if other[1] != 0] + [(frame + calc3, 0)]
            elif mode:
                events = [other for other in events if other[1] != 0]
        if when == 1 and frame == 0:
            events.append((due, 2))
    return flames, int(any(kind == 0 for _, kind in events))


def cases():
    """Every do, calc3, due frame, filing time and think kind."""
    for do, calc3s in ((95, range(1, 7)), (126, (3,))):
        for calc3 in calc3s:
            for due in range(1, 13):
                for when in range(3):
                    for mode in range(2):
                        yield do, calc3, due, when, mode


def parse(line):
    """A case line's five numbers, bounded; None for anything else."""
    words = line.split()
    if len(words) != 5 or not all(word.isdigit() for word in words):
        return None
    do, calc3, due, when, mode = case = tuple(map(int, words))
    ok = (do == 95 and 1 <= calc3 <= 8) or (do == 126 and calc3 == 3)
    return case if ok and 1 <= due <= 32 and when <= 2 and mode <= 1 else None


def game(path):
    """Each case of the file with what game.exe does."""
    rig, count = Rig(), 0
    with open(path) as file:
        for line in file.read().splitlines():
            if not line.strip():
                continue
            case = parse(line)
            if case is None:
                sys.exit(f"bad case: {line.strip()}")
            print(*case, "|", *rig.run(case))
            count += 1
    if not count:
        sys.exit("no cases")


def compare(game_path, d2d_path):
    """Line-for-line: `N cases, M differ`; exit 1 on a difference or a bad input."""
    def read(path):
        """The file's records, each a case and its answer: a flame count, then 0 or 1."""
        with open(path) as file:
            records = [line.strip() for line in file.read().splitlines() if line.strip()]
        for record in records:
            case, sep, after = record.partition(" | ")
            answer = after.split()
            if not sep or parse(case) is None or len(answer) != 2 or not answer[0].isdecimal() or answer[1] not in ("0", "1"):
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


def check(patches=()):
    """The model against game.exe (patched): (cases run, cases that differ)."""
    rig, run, differ = Rig(patches), 0, 0
    for case in cases():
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
    assert run and not differ, (run, differ)
    print(f"ok: {run} cases, game.exe runs a frame's run and think in filing order")
    for patches, what in MUTATIONS:
        _, caught = check(patches)
        assert caught, f"not caught: {what}"
        print(f"caught: {what}")


if __name__ == "__main__":
    if sys.argv[1:] == ["gen"]:
        for one in cases():
            print(*one)
    elif len(sys.argv) == 3 and sys.argv[1] == "game":
        game(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] == "compare":
        compare(sys.argv[2], sys.argv[3])
    elif sys.argv[1:] == ["--mutation-check"]:
        mutation_check()
    else:
        sys.exit(USAGE)
