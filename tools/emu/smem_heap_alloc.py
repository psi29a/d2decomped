# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00412e40 (smem_heap_alloc) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python smem_heap_alloc.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00412e40

FUN_00412e40 is the allocation core the Storm debug-memory allocator runs
behind SMemAlloc (storm_mem_alloc, 00413020) plus two more callers
(FUN_00412f30 and FUN_00413250 — XrefsTo, 2026-12-19). The failure report it
fires on a null allocation names itself: the context string at 0x6cedbc reads
"SMemHeapAlloc()".

Calling convention: the block pointer is the first stack word ([EBP+8]) and
flags the second ([EBP+0xc]); EDI carries the requested size and EBX the
address of a section word whose stock contents are a bucket index (a caller
stores one before the call). The four callees — FUN_00411620 (the error report,
register arguments only), FUN_00412ba0 (block allocation: the block in EAX plus
two pushed words; ret 8), FUN_0041d300 (zero fill of a region; ret 8) and
FUN_0041d2c0 (byte fill; ret 0xc) — plus the two critical section import slots
at 0x6cc218/0x6cc214 become scripted stubs, which replaces stock's ExitProcess
inside the report with a return and lets one run observe each branch.

The claim this oracle proves, step by step:

* Size gate: when EDI reads above 0x7fffffff (unsigned) and [EBX] is not -1,
  LeaveCriticalSection runs on the section at 0x776cc0 + [EBX]*0x18 and [EBX]
  becomes -1; then the first error report fires with EAX = [[block]+0x5c] (the
  block's name pointer), ECX = block+0x60 and EDX = 8 — even when the block
  reads 0, where loading [0+0x5c] faults at 0x412e70. Under the hook execution
  falls into the normal body afterwards.
* Normal path: ESI takes the block; a null block jumps past the allocation with
  ESI = 0 and, after the section leave sequence (as above), faults at 0x412ed5
  on the flag byte at [0+0x60]. A non-null block computes a mapped word — bit
  26 of flags contributes 0x40, bit 27 contributes 0x80 — pushed over the
  caller ECX's three high bytes (the stock code overwrites only the low byte of
  the slot it pushed ECX into); then FUN_00412ba0(block, size, word) runs.
* A non-zero answer skips everything below: no section leave fires inside this
  call (the word keeps its initial bucket index; the callers leave themselves),
  the fill stage runs on the answer and EAX answers it.
* A zero answer reloads ESI to the block, runs the section leave sequence, then
  reads the flag byte at [block+0x60]: a non-zero byte adds an error report with
  EAX = name pointer and ECX = block+0x60, EDX = 8; unconditionally a second
  report follows with EAX = -1, ECX = 0x6cedbc and EDX = 8. The fill stage then
  runs on the block itself and EAX answers the block.
* Fill stage: flags bit 3 set runs FUN_0041d300(ptr, size); otherwise a non-zero
  dword at 0x7788cc runs FUN_0041d2c0(ptr, size, 0xee); neither leaves the call.

Hooks: the report stub records EAX/ECX/EDX and returns 0; the allocation stub
records EAX (the block) plus its two pushed words and answers the case's
scripted value; the two fill stubs record their stack words; the section slots
record the section pointer they receive. Each case re-plants its whole memory
from the case description before calling, so mutation runs see identical
inputs. Fixed cases cover a plain success with the byte fill, the zero-fill bit
outranking 0x7788cc, each mapped flag bit alone, the size boundary itself, an
oversize success (gate leave, report, then normal allocation), a failed
allocation reporting through both reports, a flag field whose low byte reads 0
while its high bytes do not, two null-block faults (one after a section leave,
one with the word already -1) plus an oversize gate faulting on the name load,
and an oversize failure proving the gate's word clear suppresses the second
leave. Random cases draw sizes, flags, section words, debug-memory dwords and
allocation outcomes from one pool. Each mutation is caught by at least one
fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EBP, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x412E40
BASE = emu.STACK + emu.STACK_SIZE - 0x1000    # machine.call's argument area top
MAX_SIZE = 0x7FFF_FFFF                        # the unsigned size-gate bound
CS_BASE = 0x776CC0                            # the 256 sections of chat-ignorelist.md
ENTER_IMPORT = 0x6CC218                       # EnterCriticalSection import slot
LEAVE_IMPORT = 0x6CC214                       # LeaveCriticalSection import slot
BLOCK_ALLOC = 0x412BA0                        # block allocation: EAX the block, ret 8
REPORT = 0x411620                             # error report: register arguments only
MEMSET_0 = 0x41D300                           # zero fill (dst, count), ret 8
MEMSET_B = 0x41D2C0                           # byte fill (dst, size, value), ret 0xc
DEBUGMEM_WORD = 0x7788CC                      # the "Debug Memory" flag dword
STR_ADDR = 0x6CEDBC                           # the context string of the second report
NAME_TEXT = b"t.CPP\0"                        # planted content of the block's name field
ECX_IN = 0xD007_0059                          # caller ECX; its high bytes survive into a push
ESI_IN = 0xDEAD_BEEF                          # caller ESI, restored by the epilogue
CALL_LIMIT = 200_000

MUTATIONS = (
    "gate_signed_compare",           # the size gate compares signed: it can no longer fire
    "gate_report_skipped",           # an oversize block leaves without the first report
    "gate_word_not_cleared",         # the gate leave does not store -1 into [EBX]
    "gate_order_swapped",            # the first report fires before the section leave
    "mapped_bit26_sets_0x80",        # flags bit 26 contributes 0x80 instead of 0x40
    "mapped_bits_swapped",           # bits 26 and 27 swap their contributions
    "push_word_drops_high_bytes",    # the pushed word carries the mapped value only
    "flag_check_reads_dword",        # the failure tail tests the flag field's dword, not its byte
    "report2_skipped",               # the unconditional second report is missing
    "fail_path_no_leave",            # a failed allocation skips the section leave sequence
    "fill_gate_inverted",            # 0x7788cc runs the byte fill when it reads 0
    "fail_returns_zero",             # a failed allocation answers 0 instead of the block
)


class Case:
    """One scripted run: a block (or none), flags, a size and planted words."""

    def __init__(self, index):
        self.index = index
        self.block = 0
        self.flags = 0
        self.size = 0x100
        self.word0 = -1                  # the section word's planted value
        self.dbg = 0                     # the value to plant at DEBUGMEM_WORD
        self.alloc_ret = 0               # what BLOCK_ALLOC answers
        self.flag_plant = 0              # the dword planted at [block+0x60]
        self.name_ptr = 0                # the pointer planted at [block+0x5c]
        self.word_addr = 0               # the address stored in EBX
        self.initial = {}


def plant(case, addr, value):
    case.initial[addr] = value & 0xFFFF_FFFF


def build_case(machine, case, flag_plant, word0, dbg, size, flags, alloc_ret):
    """One specified run: block, section word, debug-memory dword and outcome."""
    case.word_addr = machine.alloc(4)
    blk = machine.alloc(0x70)
    name = machine.put(NAME_TEXT)
    plant(case, blk + 0x5C, name)
    plant(case, blk + 0x60, flag_plant)
    case.block = blk
    case.name_ptr = name
    case.flag_plant = flag_plant
    case.word0 = word0
    case.dbg = dbg
    case.size = size
    case.flags = flags
    case.alloc_ret = alloc_ret
    plant(case, case.word_addr, word0)
    plant(case, DEBUGMEM_WORD, dbg)


class Rig:
    """Runs cases against the real code with the four callees and both lock slots scripted."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.scripted_alloc_ret = 0
        if machine.cstr(STR_ADDR) != "SMemHeapAlloc()":
            raise SystemExit(f'{STR_ADDR:#x} is not the context string "SMemHeapAlloc()"')
        machine.hook(BLOCK_ALLOC, self.on_alloc, 2)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(MEMSET_0, self.on_memset0, 2)
        machine.hook(MEMSET_B, self.on_memsetb, 3)
        stands = (emu.STUB + 16 * (len(machine.slots) + 1),
                  emu.STUB + 16 * (len(machine.slots) + 2))
        machine.slots[stands[0]] = ("EnterCS", self.on_enter)
        machine.slots[stands[1]] = ("LeaveCS", self.on_leave)
        machine.w32(ENTER_IMPORT, stands[0])
        machine.w32(LEAVE_IMPORT, stands[1])

    def on_alloc(self, e):
        """The block allocation: record EAX plus the two pushed words; answer the scripted value."""
        self.events.append(("alloc", e.mu.reg_read(UC_X86_REG_EAX), e.arg(0), e.arg(1)))
        return self.scripted_alloc_ret

    def on_report(self, e):
        """The error report: record its three register arguments."""
        self.events.append(("report", e.mu.reg_read(UC_X86_REG_EAX),
                            e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_memset0(self, e):
        self.events.append(("memset0", e.arg(0), e.arg(1)))
        return 0

    def on_memsetb(self, e):
        self.events.append(("memset_b", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_enter(self, e):
        self.events.append(("enter", e.arg(0)))
        return (0, 1)

    def on_leave(self, e):
        self.events.append(("leave", e.arg(0)))
        return (0, 1)


def mapped_word(case, mutation):
    """The flag word's low byte: bit 26 contributes 0x40, bit 27 contributes 0x80."""
    c26 = 0x80 if mutation == "mapped_bit26_sets_0x80" else 0x40
    c27 = 0x40 if mutation == "mapped_bits_swapped" else 0x80
    m = 0
    if case.flags & 0x0400_0000:      # bit 26
        m |= c26
    if case.flags & 0x0800_0000:      # bit 27
        m |= c27
    return m


def simulate(case, mutation=None):
    """The claim's prediction: events, the final section word, a fault address or None,
    the expected answer, and the final ECX/EDX. Only mutants read ``mutation``."""
    want = {"events": [], "word": case.word0, "fault": None, "answer": None,
            "ecx": ECX_IN, "edx": 0}
    events = want["events"]
    word = case.word0

    def leave(clear=True):
        nonlocal word
        if word != -1:
            events.append(("leave", CS_BASE + word * 0x18))
            if clear:
                word = -1

    # The machine runs stock code no matter the mutant, so the gate's segment below
    # follows raw inputs for its final-register predictions while mutants bend its contents.
    oversize = case.size > MAX_SIZE and mutation != "gate_signed_compare"
    failed_tail = False

    if oversize:
        seg_leave = ("leave", CS_BASE + word * 0x18) if word != -1 else None
        if word != -1 and mutation != "gate_word_not_cleared":
            word = -1
        if case.block == 0:
            if seg_leave:
                events.append(seg_leave)       # the leave instruction runs before the faulting load
            want["fault"] = "00412e70"         # the stock name-pointer load faults first
            want["word"] = word
            return want
        seg_report = None if mutation == "gate_report_skipped" \
            else ("report", case.name_ptr, case.block + 0x60, 8)
        segment = ([seg_leave] if seg_leave else []) + ([seg_report] if seg_report else [])
        if mutation == "gate_order_swapped":
            segment.reverse()
        events.extend(segment)

    ptr = 0
    if case.block != 0:
        push_word = mapped_word(case, mutation)
        push_word = push_word & 0xFF if mutation == "push_word_drops_high_bytes" \
            else push_word | (ECX_IN & 0xFFFF_FF00)    # the stock byte-write keeps ECX's bits 8..31
        events.append(("alloc", case.block, case.size, push_word))
        if case.alloc_ret != 0:
            ptr = case.alloc_ret                # a real block: straight to the fill stage
        else:
            ptr = case.block                    # the failure tail reloads ESI from [EBP+8]
            failed_tail = True
            if mutation != "fail_path_no_leave":
                leave()
            flag_field = case.flag_plant
            nonzero = (flag_field != 0) if mutation == "flag_check_reads_dword" \
                else ((flag_field & 0xFF) != 0)
            if nonzero:
                events.append(("report", case.name_ptr, ptr + 0x60, 8))
            if mutation != "report2_skipped":
                events.append(("report", 0xFFFF_FFFF, STR_ADDR, 8))
    else:
        leave()
        want["fault"] = "00412ed5"              # the flag byte at [0+0x60] faults
        want["word"] = word
        return want

    if case.flags & 8:
        events.append(("memset0", ptr, case.size))
    elif (case.dbg != 0) != (mutation == "fill_gate_inverted"):
        events.append(("memset_b", ptr, case.size, 0xEE))
    if mutation == "fail_returns_zero" and failed_tail:
        want["answer"] = 0
    else:
        want["answer"] = ptr

    # The machine runs stock code no matter the mutant, so the final ECX/EDX follow its
    # writes: the failure tail leaves EDX at 8 and ECX at 0x6cedbc (its last two writes);
    # a surviving call leaves EDX holding the word pushed to FUN_00412ba0 (0x412ea2 loaded
    # it) and ECX at the gate's LEA when the gate ran, else the caller's value.
    if failed_tail:
        want["ecx"] = STR_ADDR
        want["edx"] = 8
    elif case.block != 0:
        stock_push = mapped_word(case, None) | (ECX_IN & 0xFFFF_FF00)
        want["edx"] = stock_push
        if case.size > MAX_SIZE:
            want["ecx"] = case.block + 0x60
    want["word"] = word
    return want


def check(number, machine, rig, case, mutation):
    """Plant, simulate the claim, run the real code and demand agreement."""
    for addr, value in case.initial.items():
        machine.w32(addr, value)
    want = simulate(case, mutation)
    rig.events = []
    rig.scripted_alloc_ret = case.alloc_ret
    try:
        eax = machine.call(ADDR, case.block, case.flags & 0xFFFF_FFFF, ecx=ECX_IN,
                           regs={"ebx": case.word_addr, "edi": case.size, "esi": ESI_IN},
                           limit=CALL_LIMIT)
        got_fault = None
    except RuntimeError as err:
        eax = None
        got_fault = str(err)
    if (want["fault"] is None) != (got_fault is None):
        raise SystemExit(f"case {number}: fault is {got_fault}, want {want['fault']}")
    if want["fault"] and want["fault"] not in got_fault:
        raise SystemExit(f"case {number}: fault is {got_fault}, want one at {want['fault']}")
    got_events = list(rig.events)
    if got_events != want["events"]:
        raise SystemExit(f"case {number}: call log {got_events}, want {want['events']}")
    word_value = machine.r32(case.word_addr)
    if word_value != (want["word"] & 0xFFFF_FFFF):
        raise SystemExit(f"case {number}: section word is {word_value:#x}, want {want['word']:#x}")
    for addr, value in case.initial.items():
        if addr == case.word_addr:
            continue                             # the section word had its own check above
        got = machine.r32(addr)
        if got != value:
            raise SystemExit(f"case {number}: word at {addr:#x} is {got:#x}, want {value:#x}")
    if want["fault"] is not None:
        return
    if eax != (want["answer"] & 0xFFFF_FFFF):
        raise SystemExit(f"case {number}: EAX is {eax}, want {want['answer']:#x}")
    checks = (("esp", UC_X86_REG_ESP, BASE), ("eip", UC_X86_REG_EIP, emu.RET_MAGIC),
              ("ebp", UC_X86_REG_EBP, 0), ("ebx", UC_X86_REG_EBX, case.word_addr),
              ("ecx", UC_X86_REG_ECX, want["ecx"]), ("edi", UC_X86_REG_EDI, case.size & 0xFFFF_FFFF),
              ("esi", UC_X86_REG_ESI, ESI_IN), ("edx", UC_X86_REG_EDX, want["edx"]))
    for name, register, expected in checks:
        got = machine.mu.reg_read(register)
        if got != expected:
            raise SystemExit(f"case {number}: final {name.upper()} is {got:#x}, want {expected:#x}")


def fixed_cases(machine):
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    cases = []

    def add(case):
        cases.append(case)

    # 0: a plain success — allocation, then the byte fill of 0x7788cc; word untouched.
    c = Case(0)
    build_case(machine, c, 0x37, 5, 0xBEEF, 0x100, 0, machine.alloc(0x200))
    add(c)

    # 1: flags bit 3 outranks the debug-memory dword — only the zero fill runs.
    c = Case(1)
    build_case(machine, c, 0x37, 9, 0xC0DE, 0x200, 8, machine.alloc(0x200))
    add(c)

    # 2: bit 26 alone maps to 0x40 in the pushed word (over ECX's high bytes).
    c = Case(2)
    build_case(machine, c, 0x37, 0x7D, 0, 0x300, 0x0400_0002, machine.alloc(0x200))
    add(c)

    # 3: bit 27 alone maps to 0x80 — swaps of the two contributions show here.
    c = Case(3)
    build_case(machine, c, 0x37, 0x41, 0, 0x300, 0x0800_0002, machine.alloc(0x200))
    add(c)

    # 4: the size boundary itself — 0x7fffffff does not trigger the gate.
    c = Case(4)
    build_case(machine, c, 0, 1, 0, MAX_SIZE, 0, machine.alloc(0x200))
    add(c)

    # 5: an oversize success — gate leave and first report, then a normal allocation.
    c = Case(5)
    build_case(machine, c, 0x37, 6, 0, 0xC000_0000, 0x10, machine.alloc(0x200))
    add(c)

    # 6: a failed allocation with a set flag byte — leave, both reports, byte fill of the block.
    c = Case(6)
    build_case(machine, c, 0x37, 3, 0xFACE, 0x400, 0, 0)
    add(c)

    # 7: a failed allocation whose flag field reads 0 in its low byte only — the tail's first
    #    report is skipped and the word's -1 leaves no section leave behind.
    c = Case(7)
    build_case(machine, c, 0x00EE_1200, -1, 0, 0x500, 0, 0)
    add(c)

    # 8: a null block with the section still entered — one leave, then the fault at 0x412ed5.
    c = Case(8)
    build_case(machine, c, 0x37, 9, 0, 0x100, 0, 0)
    c.block = 0
    add(c)

    # 9: a null block with the word already -1 — no leave, straight to the fault at 0x412ed5.
    c = Case(9)
    build_case(machine, c, 0x37, -1, 0, 0x100, 0, 0)
    c.block = 0
    add(c)

    # 10: an oversize null block — the gate leaves, then the name-pointer load faults at 0x412e70.
    c = Case(10)
    build_case(machine, c, 0x37, 4, 0, 0xFFFF_FFF0, 0, 0)
    c.block = 0
    add(c)

    # 11: an oversize failure — the gate's word clear suppresses the second leave.
    c = Case(11)
    build_case(machine, c, 0, 6, 0, 0x8000_0000, 0, 0)
    add(c)
    return cases


def random_case(machine, rng, index):
    """A random draw from the same pools; the outcome is scripted like a fixed case."""
    case = Case(index)
    word0 = rng.choice((-1, rng.randrange(256), rng.randrange(256)))
    dbg = rng.choice((0, 0, rng.randrange(1, 0x10000)))
    size = rng.choice((rng.randrange(0, 0x8000_0000), rng.randrange(0x8000_0000, 0x1_0000_0000)))
    flags = rng.choice((rng.randrange(0, 256), rng.randrange(0, 1 << 32)))
    alloc_ret = rng.choice((0, machine.alloc(rng.randrange(0x40, 0x100))))
    flag_plant = rng.choice((0, rng.randrange(1, 0xFF) | (rng.randrange(0, 0x100) << 8),
                             rng.randrange(0, 256) << 8))
    build_case(machine, case, flag_plant, word0, dbg, size, flags, alloc_ret)
    if rng.random() < 0.15:
        case.block = 0
    return case


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases run first)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cases = fixed_cases(machine)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(random_case(machine, rng, len(cases)))

    for number, case in enumerate(cases):
        check(number, machine, rig, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (smem_heap_alloc)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, machine, rig, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()