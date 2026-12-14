# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00507e50 (d2win_progressbar_new) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python d2win_progressbar_new.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00507e50

FUN_00507e50 (`0x507e50..0x507eda`, fastcall ECX x and EDX y plus two stack
words, `RET 8`) builds the kind-10 D2Win control that char-create-table.md's
dispatcher row leaves "(unknown)": the tag at 0x6dd08c says `.\Src\D2WinProgressBar.cpp`
and the handler it stores, 0x507dc0 (kind10_draw_red_rect), draws its rectangle.
It debug-allocates 0x44 bytes at line 0x1a of that file, zeroes them through the
memset import (`_memset(dest, 0, 0x44)` here), sets word +0 to the kind 10, ORs
the live flag dwords at 0x6ce268 and 0x6ce270 into the flags word +8, puts x, y
and the two stack words at +0xc..+0x18, stores the handler at +0x1c, leaves a
zero float at +0x40 and zero at +0x3c and through the tail, then appends the
record with FUN_004f9210 (the d2win control list) and returns it. Only the
kind-10 row of FUN_004f93c0 calls it.

## The oracle

The allocator is hooked to record size and line and assert the tag; memset,
append and the two live flag globals are controlled by the rig so every word
of the finished record can be compared with a fully spelled-out expectation.

`--mutation-check` flips one formula per defect: `kind_wrong`,
`flags_first_only`, `handler_pointer_wrong`, `append_skipped`, `x_y_swapped`
and `stack_slots_swapped`.

d2d has no counterpart of this control (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x507E50            # the kind-10 constructor itself; fastcall ECX/EDX, RET 8
ALLOC = 0x40B380           # debug allocator: ECX size, EDX tag, two pushed words
TAG = b".\\Src\\D2WinProgressBar.cpp"   # what EDX points at
LINE = 0x1A                # the allocation's line (the word after the pushes)
MEMSET = 0x681EF0          # zeroes the record: cdecl, self-cleaning here
APPEND = 0x4F9210          # appends the record to the d2win control list
FLAG_ONE_ADDR = 0x6CE268   # live flags word 1
FLAG_TWO_ADDR = 0x6CE270   # live flags word 2 (ORed in after)
HANDLER = 0x507DC0         # the kind-10 draw method stored at +0x1c
KIND = 10                  # the kind word at +0
DIRTY = 0xDEADBEEF         # what the rig fills the scratch with
CALL_LIMIT = 4000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_00507e50 on game.exe with the allocator, memset and list append recorded."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []           # one record per case
        self.block = None          # the block the allocator handed out for this call

    def install(self):
        m = self.machine

        def alloc(e):
            size = e.mu.reg_read(UC_X86_REG_ECX)
            tag = bytes(e.mu.mem_read(e.mu.reg_read(UC_X86_REG_EDX), len(TAG)))
            if tag != TAG:
                raise SystemExit(f"alloc tag {tag!r} is not {TAG!r}")
            line = _u32(e.r32(e.mu.reg_read(UC_X86_REG_ESP) + 4))
            self.events.append(("alloc", size, line))
            block = m.alloc(size, zero=False)      # dirty it so a missing store shows up
            for off in range(0, size, 4):
                m.w32(block + off, DIRTY)
            self.block = block
            return block

        def memset(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            dest = e.r32(esp + 4)
            fill = e.r32(esp + 8) & 0xFF
            count = _u32(e.r32(esp + 12))
            m.mu.mem_write(dest, bytes([fill]) * count)
            self.events.append(("memset", count, fill, dest))
            return 0

        def append(e):
            # the caller pushed the record and the callee self-cleans (ret 4)
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("append", _u32(e.r32(esp + 4))))
            return 0

        m.hook(ALLOC, alloc, 2)
        # memset is cdecl here: the function's own ADD ESP, 0xc cleans its words, so pop none
        m.hook(MEMSET, memset, 0)
        m.hook(APPEND, append, 1)

    def run_case(self, case):
        """Write the inputs, call the function and hand back (record, words)."""
        m = self.machine
        self.events.clear()
        self.block = None
        m.w32(FLAG_ONE_ADDR, case["flags_one"])
        m.w32(FLAG_TWO_ADDR, case["flags_two"])
        record = m.call(FUNC, case["w1"], case["w2"], regs={"ecx": case["x"], "edx": case["y"]}, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        words = tuple(_u32(m.r32(record + off)) for off in range(4, 0x44, 4))   # word +0 checked apart
        return record, (_u32(m.r32(record)),) + words, list(self.events)


def model(case, mutation=None):
    """The expected (record words including +0, events) pair."""
    x, y = case["x"], case["y"]
    if mutation == "x_y_swapped":
        x, y = y, x
    w1, w2 = case["w1"], case["w2"]
    if mutation == "stack_slots_swapped":
        w1, w2 = w2, w1
    kind = 9 if mutation == "kind_wrong" else KIND
    flags_one, flags_two = _u32(case["flags_one"]), _u32(case["flags_two"])
    flags = flags_one if mutation == "flags_first_only" else _u32(flags_one | flags_two)
    handler = 0x507DB0 if mutation == "handler_pointer_wrong" else HANDLER
    words = [_u32(kind), 0, flags, _u32(x), _u32(y), _u32(w1), _u32(w2), handler] + [0] * 9
    events = [("alloc", 0x44, LINE), ("memset", 0x44, 0, "<record>")]
    if mutation != "append_skipped":
        events.append(("append", "<record>"))
    return words, events


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, 12)
    for number in range(total):
        case = {
            "x": rng.randrange(-500, 900), "y": rng.randrange(-300, 700),
            "w1": rng.randrange(0x10000), "w2": rng.randrange(0x10000),
            "flags_one": rng.choice((1, 3)), "flags_two": rng.choice((4, 8)),
        }
        want_words, want_events = model(case, mutation)
        record, words, events = rig.run_case(case)
        problems = []
        if list(words) != want_words:
            problems.append(f"record words {[hex(w) for w in words]} != expected {[hex(w) for w in want_words]}")
        block = rig.block
        if block is None or record != block:
            problems.append(f"return {record:#x} != the allocated block {block!r}")
        norm = []
        for ev in events:
            if ev[0] == "memset":
                norm.append(("memset", ev[1], ev[2],
                             "<record>" if ev[3] == block else ev[3]))
            elif ev[0] == "append":
                norm.append(("append", "<record>" if ev[1] == block else ev[1]))
            else:
                norm.append(ev)
        want_tail = [("append", "<record>")] if mutation != "append_skipped" else []
        if norm[:2] != want_events[:2]:
            problems.append(f"early events {norm[:2]} != expected {want_events[:2]}")
        if norm[2:] != want_tail:
            problems.append(f"tail events {norm[2:]} != expected tail {want_tail}")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


MUTATIONS = [
    "kind_wrong",           # word +0 holds 9 instead of the kind 10
    "flags_first_only",     # only the first live flags dword gets ORed in
    "handler_pointer_wrong",  # the neighbouring destroy thunk stored instead of the draw method
    "append_skipped",       # the record never joins the control list
    "x_y_swapped",          # x and y reach +0xc and +0x10 in the wrong slots
    "stack_slots_swapped",  # the two stack words reach +0x14 and +0x18 in the wrong order
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, 12)} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()