# SPDX-License-Identifier: GPL-3.0-or-later
"""What the automap writes to its .ma file, by game.exe's own FUN_004584c0 and FUN_00458200.

    export D2_MPQ_DIR=/path/to/d2
    uv run python automap_save.py --mutation-check
    uv run python automap_save.py inc 60 1 > ../../tests/automap_save_cases.inc   # test_automap_save's fixture

The cells go into a layer map's four trees (FUN_00457c30, FUN_00457b00), the saved ones flagged 1 as a load leaves
them; FUN_004584c0 then runs with its real count and walk (FUN_00458440, FUN_00458470) and FUN_00458200 over an
in-memory file. Hooked: the file's opening (FUN_00457f40, automap_index.py's), read, write, seek and close
(FUN_004069b0, FUN_004069d0, FUN_004069f0, FUN_004069a0), GetFileSize and the allocator and free.

A case line is `seq object save/save/...`: object the game's +0x80 word, a save `layer file cells` with cells
`list:cel,x,y,saved;...` (or `-`). An answer is `seq` and the file's bytes in hex (`-`: never opened).
"""
# gaps-runs: FUN_004584c0 FUN_00458200 FUN_00458440 FUN_00458470
import random
import struct
import sys

import checked_emu
from unicorn.x86_const import UC_X86_REG_EDX

LISTS = (8, 0xC, 0x10, 0x14)
MUTANTS = ("saves_saved_cells", "writes_empty", "head_only_link", "insert_order", "cel_first")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"automap_save: {what}")


def gen(count, seed):
    """Up to five saves into one file, few layers so records chain, some cells already saved."""
    rng = random.Random(seed)
    for seq in range(count):
        layers = rng.sample(range(100), rng.randrange(1, 4))
        saves = []
        for _ in range(rng.randrange(1, 6)):
            cells, seen = [], set()
            for _ in range(rng.choice((0, 1, 2, 3, 6, 10))):
                lst, x, y = rng.randrange(4), rng.randrange(-200, 200) // 40, rng.randrange(-200, 200) // 40
                if (lst, x, y) not in seen:
                    seen.add((lst, x, y))
                    cells.append(f"{lst}:{rng.randrange(1500)},{x},{y},{int(rng.random() < 0.3)}")
            saves.append(f"{rng.choice(layers)} {rng.randrange(4)} {';'.join(cells) or '-'}")
        yield f"{seq} {rng.randrange(1 << 32)} " + "/".join(saves)


def parse(line):
    """(seq, object, [(layer, file, [(list, cel, x, y, saved)])])."""
    seq, obj, rest = line.split(" ", 2)
    saves = []
    for save in rest.split("/"):
        layer, file, cells = save.split()
        out = [] if cells == "-" else [(int(c.split(":")[0]), *map(int, c.split(":")[1].split(","))) for c in cells.split(";")]
        saves.append((int(layer), int(file), out))
    return int(seq), int(obj), saves


class Game:
    """game.exe with a layer map and an in-memory .ma file."""

    def __init__(self, exe=None):
        """Plant the map and the game words and hook the file calls."""
        e = self.e = checked_emu.CheckedEmu(exe=exe)
        self.data, self.at, self.opened, self.chunk = bytearray(), 0, False, 0
        self.layer, words = e.alloc(0x1C), e.alloc(8)
        self.words = words
        e.w32(0x7A0638, words)
        pool = [e.alloc(0x2804) for _ in range(2)]
        buffers = [e.alloc(0x2000) for _ in range(4)]
        self.buffer = 0

        def alloc(e):
            """FUN_0040b380: a cell chunk or a list's write buffer."""
            if e.mu.reg_read(UC_X86_REG_EDX) != 0x6D66F0 or e.arg(0) not in (0x4EA, 0x4F1, 0x4F8, 0x4FF):
                chunk = pool[self.chunk]
                self.chunk += 1
                e.mu.mem_write(chunk, bytes(0x2804))
                return chunk
            self.buffer += 1
            return buffers[self.buffer % 4]

        def opened(e):
            """FUN_00457f40: the slot's file."""
            self.opened, self.at = True, 0
            return 7

        def read(e):
            """FUN_004069b0(handle, buffer, size, &got, 0)."""
            size, got = e.arg(0), e.arg(1)
            raw = bytes(self.data[self.at:self.at + size])
            if raw:
                e.mu.mem_write(e.mu.reg_read(UC_X86_REG_EDX), raw)
            self.at += len(raw)
            e.w32(got, len(raw))
            return 1

        def write(e):
            """FUN_004069d0(handle, buffer, size, &put, 0)."""
            size, put = e.arg(0), e.arg(1)
            if len(self.data) < self.at:
                self.data += bytes(self.at - len(self.data))
            self.data[self.at:self.at + size] = e.read(e.mu.reg_read(UC_X86_REG_EDX), size)
            self.at += size
            e.w32(put, size)
            return 1

        def seek(e):
            """FUN_004069f0(handle, offset, 0, 0): from the start."""
            need(e.arg(1) == 0, "a seek from elsewhere")
            self.at = e.mu.reg_read(UC_X86_REG_EDX)
            return self.at

        e.hook(0x40B380, alloc, 2)
        e.hook(0x40B3C0, lambda e: 0, 2)
        e.hook(0x457F40, opened, 0)
        e.hook(0x4069B0, read, 3)
        e.hook(0x4069D0, write, 3)
        e.hook(0x4069F0, seek, 2)
        e.hook(0x4069A0, lambda e: 1, 0)
        size = [slot for slot, (name, _) in e.slots.items() if name == "GetFileSize"]
        need(len(size) == 1, "GetFileSize's import")
        e.slots[size[0]] = ("GetFileSize", lambda e: (len(self.data), 2))

    def answer(self, line):
        """The file after a case's saves."""
        seq, obj, saves = parse(line)
        e = self.e
        self.data, ever = bytearray(), False
        e.w32(self.words + 4, obj)
        for layer, file, cells in saves:
            self.chunk, self.opened = 0, False
            e.w32(0x7A5158, 0)
            e.w32(0x7A515C, 0)
            e.mu.mem_write(self.layer, struct.pack("<7I", layer, file, 0, 0, 0, 0, 0))
            e.w32(0x7A5164, self.layer)
            for lst, cel, x, y, saved in cells:
                cell = e.call(0x457C30)
                e.mu.mem_write(cell + 4, struct.pack("<hhh", cel, x, y))
                e.w32(cell, saved)
                e.call(0x457B00, ecx=cell, edx=self.layer + LISTS[lst])
            e.call(0x4584C0)
            need(self.opened == any(not c[4] for c in cells), f"case {seq}: opened {self.opened}")
            ever = ever or self.opened
        return f"{seq} {self.data.hex() if ever else '-'}"


def model(line, mutant=None):
    """The reading, line for line: the witness the mutation check compares."""
    seq, obj, saves = parse(line)
    data, heads = bytearray(), [0] * 100
    ever = False
    for layer, file, cells in saves:
        lists = [[c for c in cells if c[0] == lst and (not c[4] or mutant == "saves_saved_cells")] for lst in range(4)]
        if not any(lists) and mutant != "writes_empty":
            continue
        if mutant != "insert_order":
            key = (lambda c: (c[1], c[3], c[2])) if mutant == "cel_first" else (lambda c: (c[3], c[2], c[1]))
            lists = [sorted(entries, key=key) for entries in lists]
        if not ever:
            data, ever = bytearray(400), True
        end = len(data)
        if heads[layer] and mutant != "head_only_link":
            last = heads[layer]
            while struct.unpack_from("<I", data, last)[0]:
                last = struct.unpack_from("<I", data, last)[0]
            struct.pack_into("<I", data, last, end)
        else:
            heads[layer] = end
        struct.pack_into("<100I", data, 0, *heads)
        data += struct.pack("<8I", 0, layer, file, obj, *(6 * len(entries) for entries in lists))
        for entries in lists:
            for _, cel, x, y, _ in entries:
                data += struct.pack("<hhh", cel, x, y)
    return f"{seq} {data.hex() if ever else '-'}"


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game(exe)
    cases = list(gen(600, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g[:200], model(c)[:200]) for c, g in zip(cases, got) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading ({len(wrong)}): {wrong[:2]}")
    print(f"ok: {len(cases)} automap save cases")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed, exe=None):
    """Print the test's fixture."""
    game = Game(exe)
    print(f"// game.exe's FUN_004584c0 (tools/emu/automap_save.py inc {count} {seed}): a case line, then the file it leaves.")
    for case in gen(count, seed):
        print(f'    {{ "{case}",\n      "{game.answer(case)}" }},')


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
    elif len(args) == 3 and args[0] == "inc":
        inc(int(args[1]), int(args[2]), exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
