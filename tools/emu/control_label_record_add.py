# SPDX-License-Identifier: GPL-3.0-or-later
"""Append a label record to a kind-7 control's list, checked on game.exe's own code.

Run: uv run python control_label_record_add.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 00506ec0

`FUN_00506ec0` (0x506ec0..0x506ff9, `RET 0x14`) is a record builder for a control
whose kind dword is 7: ECX the control, EDX a wide string, and five stack words
(the id, a byte flag, a value, the link mode, the tail-selector flag). It saves the
current font, allocates a 0x224-byte record through FUN_0040b380, copies the string
into it (FUN_005267e0 after a FUN_00526800 length gate at 0x100), asks FUN_00502520
to split it into two numbers, stores the record's fields, links the record into the
list at [control+0x64] (tail when the link word is 0, head otherwise), bumps the
count at +0x50, restores font 1 and, when the selector word is set, points +0x68 at
the record and +0x54 at count - 1.

The only CRT contact is the kind gate at the top (`PUSH 0xa1`, the assert trio,
`CALL 0x681e09` at 0x506eec); the length gate repeats the same fatal tail at line
0xa6. The oracle traps 0x681e09 and asserts it is never entered, with kind 7 and a
string shorter than 0x100 in every case.

Everything else is a stand-in that records what it is handed: the font setter, the
allocator (answers a fixed 0x224 buffer), the length, the wide copy and the splitter
(writes its two out-words). The container fields, the record fields, the neighbour
link and the call order are what the model has to reproduce.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x506EC0

SET_FONT = 0x502EF0        # one arg in ECX
ALLOC = 0x40B380           # ECX size, EDX name, two stack words
WIDE_LEN = 0x526800        # ECX string, plain RET
WIDE_COPY = 0x5267E0       # ECX dst, EDX src
SPLIT = 0x502520           # ECX string, EDX out a, one stack word out b
CRT_EXIT = 0x681E09

REC_SIZE = 0x224
REC = 0x200                # the record's field block
NAME_PTR = 0x6DD05C        # the allocator's source name
LINE = 0xA5

CTL_KIND = 0x00            # [control]: must be 7
CTL_FONT = 0x40
CTL_COUNT = 0x50
CTL_CURSOR = 0x54
CTL_SPAN = 0x60
CTL_HEAD = 0x64
CTL_SELECTED = 0x68

M32 = 0xFFFFFFFF


def u32(x):
    return x & M32


class Case:
    """One case's inputs and the pre-existing list shape."""

    def __init__(self, length, split, mode, selector, byte_flag, ident, value, font, span,
                 nodes):
        self.length = length      # what FUN_00526800 answers
        self.split = split        # (a, b) that FUN_00502520 writes
        self.mode = mode          # [esp+0x14]: 0 links at the tail, else at the head
        self.selector = selector  # [esp+0x18]: also sets +0x68/+0x54
        self.byte_flag = byte_flag    # [esp+0xc], stored as one byte at +0x218
        self.ident = ident        # [esp+8] -> +0x204
        self.value = value        # [esp+0x10] -> +0x21c
        self.font = font          # [control+0x40], the first font setter's argument
        self.span = span          # [control+0x60] before the max update
        self.nodes = nodes        # the existing list, head first (0, 1 or 2 nodes)


def mk(length=3, split=(1, 2), mode=0, selector=0, byte_flag=0x11, ident=0x1000, value=0x2000,
       font=5, span=0, nodes=0):
    return Case(length, split, mode, selector, byte_flag, ident, value, font, span, nodes)


FIXED = {
    "append_empty": mk(),
    "append_tail": mk(nodes=2, span=0x40),
    "prepend": mk(mode=1, nodes=2),
    "selector": mk(selector=1, nodes=1, span=0x80),
    "byte_high": mk(byte_flag=0xABCD1234, nodes=1),
    "span_grow": mk(span=0x10, split=(0x30, 0x40)),
}

SHAPES = list(FIXED)
SHAPE_FOR_MUTATION = {
    "font_not_restored": "append_empty",
    "count_not_bumped": "append_tail",
    "always_appends_at_head": "prepend",
    "head_link_kept_on_prepend": "prepend",
    "span_not_updated": "span_grow",
    "span_off_by_eight": "append_empty",
    "byte_flag_widened": "byte_high",
    "selector_ignored": "selector",
    "alloc_size_changed": "append_empty",
    "copy_args_swapped": "append_empty",
}


def make_case(rng):
    nodes = rng.randrange(0, 3)
    return Case(rng.randrange(0, 4), (rng.randrange(0, 0x40), rng.randrange(0, 0x40)),
                rng.randrange(0, 2), rng.randrange(0, 2), rng.randrange(0, 0x100),
                rng.randrange(0, 0x4000), rng.randrange(0, 0x4000), rng.randrange(0, 8),
                rng.randrange(0, 0x100), nodes)


class Model:
    """FUN_00506ec0's logic, store by store against the disassembly."""

    def __init__(self, mutation=None):
        self.m = mutation

    def expected(self, case):
        m = self.m
        trace = [("font", u32(case.font))]                     # 0x506ef4
        size = REC_SIZE if m != "alloc_size_changed" else REC_SIZE + 4
        trace.append(("alloc", u32(size), NAME_PTR, LINE, 0))   # 0x506ef9..0x506f11
        trace.append(("len", case.length))                      # 0x506f13
        if m == "copy_args_swapped":
            trace.append(("copy", "str", "rec"))                # 0x506f2a
        else:
            trace.append(("copy", "rec", "str"))
        a, b = case.split
        if m == "span_off_by_eight":
            a = a - 8
        trace.append(("split", u32(a), u32(b)))                 # 0x506f38
        span_word = u32(a + 8)
        span = span_word if span_word > case.span else case.span
        if m == "span_not_updated":
            span = case.span
        rec = {
            0x200: span_word, 0x204: u32(case.ident),
            0x208: 0, 0x20C: 0, 0x210: 0, 0x214: 0,
            0x218: case.byte_flag & 0xFF, 0x21C: u32(case.value), 0x220: 0,
        }
        if m == "byte_flag_widened":
            rec[0x218] = u32(case.byte_flag)
        nodes = [("head", i) for i in range(case.nodes)]
        head = 0
        if case.nodes:
            head = "node0"
        tail = "node%d" % (case.nodes - 1) if case.nodes else None
        link = {}
        for i in range(case.nodes):
            link["node%d" % i] = ("node%d" % (i + 1)) if i + 1 < case.nodes else 0
        if case.mode == 0 or m == "always_appends_at_head":
            if case.nodes == 0:
                if m == "always_appends_at_head" and case.mode != 0:
                    rec[0x220] = 0
                head = "rec"
            else:
                link[tail] = "rec"
                rec[0x220] = 0
        else:
            rec[0x220] = "node0" if case.nodes else 0
            if m == "head_link_kept_on_prepend":
                rec[0x220] = 0
            head = "rec"
        count = 2 if m != "count_not_bumped" else 1
        cursor = case.nodes
        selected = "rec" if case.selector else 0
        if m == "selector_ignored":
            selected = 0
            cursor = case.nodes
        elif case.selector:
            cursor = count - 1
        trace.append(("font", 1 if m != "font_not_restored" else 0xBAD))
        out = {
            "count": count, "cursor": u32(cursor) if case.selector else 0,
            "span": u32(span), "head": head, "selected": selected,
            "rec": {k: rec[k] for k in sorted(rec)},
            "link": link,
            "nodes": nodes,
        }
        return out, trace


class Rig:
    """Runs one case on game.exe with the font, allocator, string and splitter hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.ctl = self.machine.alloc(0x100)
        self.rec = self.machine.alloc(REC_SIZE)
        self.str = self.machine.alloc(0x200)
        self.node = [self.machine.alloc(0x240) for _ in range(2)]
        self.machine.hook(SET_FONT, self.on_font, 0)
        self.machine.hook(ALLOC, self.on_alloc, 2)
        self.machine.hook(WIDE_LEN, self.on_len, 0)
        self.machine.hook(WIDE_COPY, self.on_copy, 0)
        self.machine.hook(SPLIT, self.on_split, 1)
        self.machine.hook(CRT_EXIT, self.on_crt_exit, 1)
        self.case = None
        self.trace = []
        self.exit_hits = 0

    def on_font(self, e):
        self.trace.append(("font", u32(self.mu.reg_read(UC_X86_REG_ECX))))
        return 0

    def on_alloc(self, e):
        size = self.mu.reg_read(UC_X86_REG_ECX)
        name = self.mu.reg_read(UC_X86_REG_EDX)
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        line, flag = self.machine.r32(sp + 4), self.machine.r32(sp + 8)
        self.trace.append(("alloc", u32(size), u32(name), u32(line), u32(flag)))
        return self.rec

    def on_len(self, e):
        self.trace.append(("len", self.case.length))
        return self.case.length

    def on_copy(self, e):
        dst = self.mu.reg_read(UC_X86_REG_ECX)
        src = self.mu.reg_read(UC_X86_REG_EDX)
        self.trace.append(("copy", self.label(dst), self.label(src)))
        return 0

    def on_split(self, e):
        edx = self.mu.reg_read(UC_X86_REG_EDX)
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        other = self.machine.r32(sp + 4)
        a, b = self.case.split
        self.machine.w32(edx, a)
        self.machine.w32(other, b)
        self.trace.append(("split", u32(a), u32(b)))
        return 0

    def on_crt_exit(self, e):
        self.exit_hits += 1
        return 0

    def label(self, addr):
        if addr == self.rec:
            return "rec"
        if addr == self.str:
            return "str"
        return f"{addr:#x}"

    def node_label(self, v):
        if v == self.rec:
            return "rec"
        for i in range(2):
            if v == self.node[i]:
                return f"node{i}"
        return v

    def plant(self, case):
        self.machine.w32(self.ctl + CTL_KIND, 7)
        self.machine.w32(self.ctl + CTL_FONT, case.font)
        self.machine.w32(self.ctl + CTL_COUNT, 1)
        self.machine.w32(self.ctl + CTL_CURSOR, 0)
        self.machine.w32(self.ctl + CTL_SPAN, case.span)
        self.machine.w32(self.ctl + CTL_HEAD, self.node[0] if case.nodes else 0)
        self.machine.w32(self.ctl + CTL_SELECTED, 0)
        for i in range(2):
            self.machine.w32(self.node[i] + 0x220,
                             self.node[i + 1] if i + 1 < case.nodes else 0)
        self.mu.mem_write(self.rec, b"\x00" * REC_SIZE)
        self.mu.mem_write(self.str, struct.pack("<I", 0))

    def read(self, case):
        rec = {}
        for off in (0x200, 0x204, 0x208, 0x20C, 0x210, 0x214, 0x218, 0x21C, 0x220):
            rec[off] = self.machine.r32(self.rec + off)
        rec[0x220] = self.node_label(rec[0x220])
        link = {}
        for i in range(case.nodes):
            v = self.machine.r32(self.node[i] + 0x220)
            link["node%d" % i] = ("rec" if v == self.rec else
                                  next((f"node{j}" for j in range(2)
                                        if v == self.node[j]), v))
        head = self.machine.r32(self.ctl + CTL_HEAD)
        out = {
            "count": self.machine.r32(self.ctl + CTL_COUNT),
            "cursor": self.machine.r32(self.ctl + CTL_CURSOR),
            "span": self.machine.r32(self.ctl + CTL_SPAN),
            "head": ("rec" if head == self.rec else
                     next((f"node{i}" for i in range(2) if head == self.node[i]), head)),
            "selected": ("rec" if self.machine.r32(self.ctl + CTL_SELECTED) == self.rec
                         else self.machine.r32(self.ctl + CTL_SELECTED)),
            "rec": rec,
            "link": link,
            "nodes": [("head", i) for i in range(case.nodes)],
        }
        return out

    def run(self, case):
        self.case = case
        self.trace = []
        self.exit_hits = 0
        self.plant(case)
        self.machine.call(FUNC, case.ident, case.byte_flag, case.value, case.mode,
                          case.selector, ecx=self.ctl, edx=self.str, limit=400_000)
        mu = self.mu
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure("did not return")
        if mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise CaseFailure(f"stack ended at {mu.reg_read(UC_X86_REG_ESP):#x}")
        if self.exit_hits:
            raise CaseFailure(f"the abort arm ran {self.exit_hits} time(s)")
        return self.read(case), list(self.trace)


class CaseFailure(Exception):
    pass


def check_case(rig, case, mutation=None):
    out, trace = rig.run(case)
    want, want_trace = Model(mutation).expected(case)
    if out != want or trace != want_trace:
        bad = {k: (out.get(k), want.get(k)) for k in want if out.get(k) != want.get(k)}
        raise CaseFailure(f"got {bad} / trace {trace} want {want_trace}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    for name in SHAPES:
        check_case(rig, FIXED[name])
    for _ in range(max(0, args.count - len(SHAPES))):
        check_case(rig, make_case(rng))
    print(f"ok: {max(args.count, len(SHAPES))} cases for FUN_{FUNC:08x} control_label_record_add")

    if args.mutation_check:
        mutants = [
            ("leaves the saved font in place", "font_not_restored"),
            ("never bumps the record count", "count_not_bumped"),
            ("links at the head even when asked for the tail", "always_appends_at_head"),
            ("clears the new head's link on a prepend", "head_link_kept_on_prepend"),
            ("keeps the old span", "span_not_updated"),
            ("stores the split word without the +8", "span_off_by_eight"),
            ("stores the byte flag as a dword", "byte_flag_widened"),
            ("ignores the selector word", "selector_ignored"),
            ("allocates four bytes more", "alloc_size_changed"),
            ("copies the string the wrong way", "copy_args_swapped"),
        ]
        for name, mutation in mutants:
            case = FIXED[SHAPE_FOR_MUTATION[mutation]]
            try:
                check_case(rig, case, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()
