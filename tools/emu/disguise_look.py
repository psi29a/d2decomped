# SPDX-License-Identifier: GPL-3.0-or-later
"""A unit's disguise look, as the oracle: FUN_00645270 with FUN_00645190 run native.

    uv run python disguise_look.py gen 20000 5 > cases.tsv
    uv run python disguise_look.py game cases.tsv > g.txt      # each case line + game.exe's answer
    ../../build/tests/test_disguise_look g.txt | diff g.txt -
    uv run python disguise_look.py gen 1500 1 > f.tsv           # the fixture test_disguise_look checks
    uv run python disguise_look.py game f.tsv > fg.txt
    uv run python disguise_look.py inc fg.txt > ../../tests/disguise_look_cases.inc
    uv run python disguise_look.py coverage cases.tsv           # instructions of both bodies never reached

What the run shows (gen 20000 5): rules::disguise_look matches game.exe on
all 20000 cases; `coverage` lists no instruction.

FUN_00645270 is stdcall (`ret 0x18`): the unit, then where its type, class
and mode go (two more arguments, unread). It walks the disguise state
list (data tables +0x17c, count +0x180) and asks FUN_00639df0 (unit,
state; stdcall, hooked: arguments checked) for each. FUN_00645190 runs
native on fake MonStats (+0xa78, 0x1a8 a row, MonStats2 index at +0x18,
count +0xa80) and MonStats2 (+0xa90, 0x134 a row, mode bits at +0xf0,
count +0xa98) tables. A case line is

    id type flagged mode  (held row gfxtype gfxclass) x 4  modes x 8

- type is the unit's first dword (0 player, 1 monster, 2 other), flagged
  its +0xc8 bit 3, mode the mode in (a PlrMode for a player, else a
  MonMode);
- each of the 4 list entries: held (FUN_00639df0's answer), row (0: its
  id is past States.txt's count), the row's gfxtype byte (+0x2d) and
  gfxclass short (+0x2e);
- MonStats classes 0..7: the MonStats2 mode bits of each, or -1 for a
  MonStats2 index of -1, -2 for one past MonStats2's count.
`game` appends `type class mode`, what the three out cells hold after the
call (the class in is -7, so an untouched one shows). d2d's side is
rules::disguise_look (tests/test_disguise_look.cpp).
"""
import random
import struct
import sys

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_EIP

import emu

LOOK, LOOK_SIZE = 0x645270, 0x10F
MODE, MODE_SIZE = 0x645190, 0xB4
DATA_PTR = 0x744304
STATES, CLASSES, MS2_ROWS = 6, 8, 8
CLASS_IN = -7


def gen(count, seed):
    rng = random.Random(seed)
    for case in range(count):
        unit_type = rng.choice((0, 0, 0, 1, 1, 2))
        mode = rng.randrange(0, 21) if unit_type != 1 else rng.randrange(0, 16)
        entries = []
        for _ in range(4):
            entries += [int(rng.random() < 0.5), int(rng.random() < 0.9), rng.choice((0, 1, 1, 2, 2, 3, 255)),
                        rng.choice((rng.randrange(-2, CLASSES + 2), 6, rng.randrange(-32768, 32768)))]
        modes = []
        for _ in range(CLASSES):
            pick = rng.random()
            modes.append(-1 if pick < 0.05 else -2 if pick < 0.1 else rng.choice((0, 0xFFFF, rng.randrange(0, 0x10000), 1 << rng.randrange(16))))
        print(case, unit_type, int(rng.random() < 0.9), mode, *entries, *modes, sep="\t")


class Game:
    def __init__(self, exe=None):
        e = self.e = emu.Emu(exe)
        self.unit = e.alloc(0x100)
        self.data = e.alloc(0x1000)
        self.states = e.alloc(0x3C * STATES)
        self.state_list = e.alloc(2 * 4)
        self.monstats = e.alloc(0x1A8 * CLASSES)
        self.ms2 = e.alloc(0x134 * MS2_ROWS)
        self.out = e.alloc(16)
        e.w32(DATA_PTR, self.data)
        e.w32(self.data + 0xBC, self.states)
        e.w32(self.data + 0xC4, STATES)
        e.w32(self.data + 0x17C, self.state_list)
        e.mu.mem_write(self.data + 0x180, struct.pack("<h", 4))
        e.w32(self.data + 0xA78, self.monstats)
        e.w32(self.data + 0xA80, CLASSES)
        e.w32(self.data + 0xA90, self.ms2)
        e.w32(self.data + 0xA98, CLASSES)
        self.held, self.asked = {}, []

        def has_state(h):
            unit, state = h.arg(0), h.arg(1)
            if unit != self.unit:
                raise AssertionError(f"FUN_00639df0 unit {unit:#x}")
            self.asked.append(state)
            return self.held.get(state, 0)

        e.hook(0x639DF0, has_state, 2)

    def run(self, unit_type, flagged, mode, entries, modes):
        e = self.e
        e.w32(self.unit, unit_type)
        e.w32(self.unit + 0xC8, 8 if flagged else 0)
        self.held, self.asked = {}, []
        ids = []
        for slot in range(4):
            held, row, gfx_type, gfx_class = entries[4 * slot:4 * slot + 4]
            state = slot if row else STATES + slot          # past the count: not a row
            ids.append(state)
            self.held[state] = held
            if row:
                base = self.states + 0x3C * state
                e.mu.mem_write(base + 0x2D, bytes([gfx_type]))
                e.mu.mem_write(base + 0x2E, struct.pack("<h", gfx_class))
        e.mu.mem_write(self.state_list, struct.pack("<4h", *ids))
        for cls, bits in enumerate(modes):
            index = cls if bits >= 0 else (-1 if bits == -1 else MS2_ROWS)
            e.mu.mem_write(self.monstats + 0x1A8 * cls + 0x18, struct.pack("<h", index))
            if bits >= 0:
                e.mu.mem_write(self.ms2 + 0x134 * cls + 0xF0, struct.pack("<H", bits))
        e.mu.mem_write(self.out, struct.pack("<3i", unit_type, CLASS_IN, mode))
        e.call(LOOK, self.unit, self.out, self.out + 4, self.out + 8, 0, 0, limit=20000)
        if e.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise AssertionError("did not return")
        return struct.unpack("<3i", e.read(self.out, 12))


def cases(path):
    for line in open(path):
        if line.strip():
            fields = [int(field) for field in line.split()]
            yield fields[:4 + 16 + CLASSES]


def split(case):
    return case[1], case[2], case[3], case[4:20], case[20:20 + CLASSES]


def game(path, exe=None):
    g = Game(exe)
    for case in cases(path):
        print(*case, *g.run(*split(case)), sep="\t")


def coverage(path, exe=None):
    import capstone
    g = Game(exe)
    seen = set()
    g.e.mu.hook_add(UC_HOOK_CODE, lambda mu, address, size, user: seen.add(address))
    for case in cases(path):
        g.run(*split(case))
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    missed = 0
    for start, size, name in ((LOOK, LOOK_SIZE, "FUN_00645270"), (MODE, MODE_SIZE, "FUN_00645190")):
        body = g.e.read(start, size)
        for ins in md.disasm(body, start):
            if start == MODE and ins.address >= 0x645244:   # the jump table's data after the last ret
                break
            padding = ins.mnemonic == "lea" and ins.op_str in ("ebx, [ebx]", "esp, [esp]")   # 0x6452aa: jumped over, aligns 0x6452b0
            if ins.address not in seen and ins.mnemonic not in ("int3", "nop") and not padding:
                print(f"not reached in {name}: {ins.address:08x}  {ins.mnemonic} {ins.op_str}")
                missed += 1
    print(f"{missed} instructions of FUN_00645270 / FUN_00645190 not reached")
    return 1 if missed else 0


def inc(path):
    lines = [line.split() for line in open(path) if line.strip()]
    print(f"// Stock game.exe 1.14d, FUN_00645270 / FUN_00645190; generated by tools/emu/disguise_look.py (gen {len(lines)} 1, then game, then inc).")
    print("// type, flagged, mode; 4 x { held, row, gfxtype, gfxclass }; 8 classes' mode bits (-1 / -2 no row); then type, class, mode")
    for fields in lines:
        values = [int(field) for field in fields[1:]]
        head, states, modes, answer = values[:3], values[3:19], values[19:27], values[27:30]
        state_text = ", ".join("{ " + ", ".join(str(v) for v in states[4 * k:4 * k + 4]) + " }" for k in range(4))
        # Row { Case { Head, states, modes }, DisguiseLook }, each in its own braces (clang's -Wmissing-braces).
        print(f"    {{ {{ {{ {', '.join(map(str, head))} }}, {{ {state_text} }}, {{ {', '.join(map(str, modes))} }} }}, {{ {', '.join(map(str, answer))} }} }},")


if __name__ == "__main__":
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if len(args) == 3 and args[0] == "gen":
        gen(int(args[1]), int(args[2]))
    elif len(args) == 2 and args[0] == "game":
        game(args[1], exe)
    elif len(args) == 2 and args[0] == "coverage":
        sys.exit(coverage(args[1], exe))
    elif len(args) == 2 and args[0] == "inc":
        inc(args[1])
    else:
        sys.exit(__doc__)
