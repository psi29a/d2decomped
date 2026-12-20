# SPDX-License-Identifier: GPL-3.0-or-later
"""Small SEVT.CPP functions on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sevt_small.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0042fa30 FUN_0042fa20 FUN_0042e600 FUN_00426ae0 FUN_004303e0 FUN_00426bb0 FUN_0042e650 FUN_00430840 FUN_00430870 FUN_00430920 FUN_00430950 FUN_00430980 FUN_00426d30

Tiny `SOURCE/SEVT.CPP` functions, read from the disassembly and run on
game.exe's own code:

  * FUN_0042fa30 sevt_connect_aborted_get: no arguments, no frame, no lock;
    `MOV EAX,[0x0077932c]; RET` returns the dword at `0x77932c`.  Two call
    sites: `0x43b85f` (the `ret 4` routine at `0x43b850`, which tests the
    result with `TEST EAX,EAX; JNE`) and `0x43c053` (inside `FUN_0043bf60`).
  * FUN_0042fa20 sevt_connect_aborted_set: no arguments, no frame, no lock;
    `MOV dword ptr [0x0077932c],0; RET` zeroes the same global.  One call
    site: `0x43bfb0` inside `FUN_0043bf60`.
  * FUN_0042e600 sevt_word_store: stdcall `ret 0x4`; one stack argument and a
    pointer in ECX.  It stores the low 16 bits of the argument into `*ECX`
    (`MOV CX,word ptr [EBP+0x8]`; `MOV word ptr [EAX],CX`); the return value
    is not set.  No callers in the image (XrefsTo: 0).
  * FUN_00426ae0 sevt_arg_or_ecx4: stdcall `ret 0x4`; one stack argument and
    a register in ECX.  Returns the argument when it is non-zero, else ECX + 4
    (`MOV EAX,[EBP+0x8]`; `TEST EAX,EAX`; `JNE` over `LEA EAX,[ECX+0x4]`).  No
    callers in the image (XrefsTo: 0).
  * FUN_004303e0 sevt_is_cr_lf: stdcall `ret 0x4`; one stack argument read as
    a 16-bit word (`MOV AX,[EBP+0x8]`).  Returns 1 when the word is 0x0d or
    0x0a (`CMP AX,0xd; JE`; `CMP AX,0xa; JE`; the targets do `MOV AL,1`),
    else `XOR AL,AL`.  Only AL is written, so on the fail path the rest of EAX
    is what `MOV AX` left: the input's bits 8..15 in AH, and whatever EAX held
    in bits 16..31.  No callers in the image (XrefsTo: 0).
  * FUN_00426bb0 sevt_read_pos: stdcall `ret 0x4`; one stack argument and a
    register in ECX.  Let base be the argument when it is non-zero, else
    ECX + 4; the function reads the dword at `base + 4` and returns it when it
    is positive (signed), else 0 (`SETLE CL; SUB ECX,1; AND EAX,ECX`).  No
    callers in the image (XrefsTo: 0).
  * FUN_0042e650 sevt_table_store: stdcall `ret 0x4`; one stack argument (the
    destination pointer) and a source word at `*ECX`.  When that word is below
    0x100, the table word at `0x730578 + 2 * word` is stored at `*arg`;
    otherwise the source word itself is stored (`CMP AX,0x100; JAE`;
    `MOVZX EAX,AX` / `MOVZX ECX,[EAX*2+0x730578]`; `MOV EAX,[EBP+0x8]`;
    `MOV word ptr [EAX],CX`).  No callers in the image (XrefsTo: 0).
  * FUN_00430840 sevt_pick_sorceress, FUN_00430870 sevt_pick_amazon,
    FUN_00430920 sevt_pick_necromancer, FUN_00430950 sevt_pick_barbarian,
    FUN_00430980 sevt_pick_paladin: stdcall
    `ret 0x4`; one stack argument, a record pointer.  Each loads
    `ECX = [arg + 0xc]` (the record's field), pushes its own description id
    then its own name id, sets EDX to its own class index, calls
    `FUN_004307a0(class index, ECX, name id, description id)`, and returns 1.
    The four with a non-zero class differ in those three constants and are
    otherwise byte-identical in their 38 bytes; FUN_00430870's class 0 is
    `XOR EDX,EDX`, so it is 35.
  * FUN_00426d30 sevt_list_compact_relink: no arguments, no frame, no return
    value; the list object pointer is in ECX.  It calls
    `FUN_00426cf0(ECX)` (the list-compact walk, which is hooked here because it
    does not return on a live list whose stores miss `obj + 8`), then reloads ESI from `[obj + 4]` and, when
    that previous link is non-zero, writes `[obj + 8]` into `[esi + 4]` and
    zeroes both `[obj + 4]` and `[obj + 8]`.  No callers in the image
    (XrefsTo: 0).

Every case uses fresh random values (a few fixed edge cases come first where a
random value would almost never reach a branch).  The function runs on game.exe
and its observable result is compared with a model written from the disassembly.
`--mutation-check` plants one defect at a time in the model of each function
and requires each of them to be caught.  Two callees are hooked, so their own
bodies are not run: the class picker FUN_004307a0 (the pick cases check what
the wrappers pass it and that they return 1) and the list-compact walk
FUN_00426cf0 (it does not return on a live list whose stores miss `obj + 8`;
the relink cases check it is called once with the object pointer).  Checks game.exe
only: d2d has no port of these SEVT.CPP helpers.

The rows are table-driven: a row names the function and its kind, and the kind
decides the cases, the run and the mutants.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_PROT_ALL, UcError
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF

# (name, func, kind, pops, global, decoy): `global` and `decoy` are real dwords
# for the get/set rows and 0 otherwise.
ROWS = [
    ("connect_aborted_get", 0x42FA30, "get", 0, 0x77932C, 0x7792F8),
    ("connect_aborted_set", 0x42FA20, "set", 0, 0x77932C, 0x7792F8),
    ("word_store", 0x42E600, "ptr_set", 0, 0, 0),
    ("table_store", 0x42E650, "table_store", 0, 0, 0),
    ("arg_or_ecx4", 0x426AE0, "cond", 0, 0, 0),
    ("is_cr_lf", 0x4303E0, "flag", 0, 0, 0),
    ("read_pos", 0x426BB0, "read_pos", 0, 0, 0),
    ("pick_sorceress", 0x430840, "pick", 0, 0, 0),
    ("pick_amazon", 0x430870, "pick", 0, 0, 0),
    ("pick_necromancer", 0x430920, "pick", 0, 0, 0),
    ("pick_barbarian", 0x430950, "pick", 0, 0, 0),
    ("pick_paladin", 0x430980, "pick", 0, 0, 0),
    ("list_compact_relink", 0x426D30, "list_compact", 0, 0, 0),
]
MUTS = {
    "get": ("wrong_global", "return_zero"),
    "set": ("nonzero", "wrong_global"),
    "ptr_set": ("wrong_ptr", "zero", "high_word"),
    "cond": ("always_arg", "always_ecx4", "wrong_offset", "wrong_test"),
    "flag": ("wrong_cr", "wrong_lf", "always_one", "always_zero"),
    "read_pos": ("wrong_offset", "no_pos", "wrong_base", "always_zero"),
    "table_store": ("wrong_ptr", "no_table", "high_path_zero", "always_zero", "wide_store"),
    "pick": ("wrong_field", "wrong_name_id", "wrong_desc_id", "wrong_class", "always_one"),
    "list_compact": ("always_zero", "store_skipped", "wrong_sign", "no_not",
                     "old_head_not_stored", "fields_not_zeroed", "sign_threshold"),
}


class Rig:
    """An emulator that calls one SEVT function and requires a clean return."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.rng = random.Random(seed ^ 0x5EED)   # per-case values the kinds draw
        self.picks = []                           # the picker's arguments in the last call
        # The picker is hooked once, for the whole run: a second hook at the same
        # address would overwrite the jump with one to a slot the first call left.
        self.machine.hook(PICK_CALL, self.pick_seen, PICK_ARGS)
        # The list-compact walk does not return on these live lists, so it is hooked
        # too: it logs its argument (the object pointer) and returns a random
        # value the caller discards.
        self.compacts = []                        # the callee's arguments in the last call
        self.machine.hook(LIST_COMPACT_CALL, self.compact_seen, 0)
        self.pages = set()                        # the pages list_dword maps on demand

    def run(self, address, pops, ecx=0, *args, eax=None):
        """Call the function; require EIP at the return sentinel and the stack
        popped by `pops` words.  `eax` is the value EAX holds on entry."""
        machine = self.machine
        self.picks = []
        self.compacts = []
        if eax is None:
            result = machine.call(address, *args, ecx=ecx, limit=100_000)
        else:
            result = machine.call(address, *args, ecx=ecx, regs={"eax": eax}, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = self.base - 4 * pops
        if esp != expected:
            raise SystemExit(
                f"FUN_{address:08x} left the stack dirty: {esp:08x} (want {expected:08x})")
        return result

    def pick_seen(self, callee):
        """The picker hook: log the four arguments, answer a random value."""
        self.picks.append((callee.mu.reg_read(UC_X86_REG_EDX), callee.arg(0),
                           callee.arg(1), callee.mu.reg_read(UC_X86_REG_ECX)))
        return self.rng.getrandbits(32)

    def compact_seen(self, callee):
        """The list-compact hook: log the object pointer it was called with and
        answer a random value the caller discards."""
        self.compacts.append(callee.mu.reg_read(UC_X86_REG_ECX))
        return self.rng.getrandbits(32)


def fixed_get():
    return [(0,), (1,), (M32,), (0x80000000,)]


def random_get(rng):
    return (rng.getrandbits(32),)


def run_get(rig, row, inputs, mutation):
    """Write a random value to the global and a distinct one to the decoy, call
    the getter, and return (got, want)."""
    name, func, kind, pops, global_addr, decoy_addr = row
    value = inputs[0]
    decoy_val = (value + 1) & M32          # distinct from value
    rig.machine.w32(global_addr, value)
    rig.machine.w32(decoy_addr, decoy_val)
    got = rig.run(func, pops)
    if mutation == "wrong_global":
        want = decoy_val                   # bug: reads the decoy
    elif mutation == "return_zero":
        want = 0                           # bug: ignores the global
    else:
        want = value
    return got, want


def fixed_set():
    return [(0,), (1,), (M32,), (0x80000000,)]


def random_set(rng):
    return (rng.getrandbits(32),)


def run_set(rig, row, inputs, mutation):
    """Write a random value to the global, call the setter, and return the
    global's content afterwards with what it should hold."""
    name, func, kind, pops, global_addr, decoy_addr = row
    value = inputs[0]
    rig.machine.w32(global_addr, value)
    rig.machine.w32(decoy_addr, (value + 1) & M32)
    rig.run(func, pops)
    got = rig.machine.r32(global_addr)
    if mutation == "nonzero":
        want = 1                           # bug: leaves a non-zero value
    elif mutation == "wrong_global":
        want = value                       # bug: zeroes the decoy, own global untouched
    else:
        want = 0
    return got, want


def fixed_ptr_set():
    # (arg, word at the pointer)
    return [(0, 0), (1, 0), (M32, M32 & 0xFFFF), (0x80000000, 0), (0x12345678, 0xBEEF)]


def random_ptr_set(rng):
    return (rng.getrandbits(32), rng.getrandbits(16))


def run_ptr_set(rig, row, inputs, mutation):
    """Store through a fresh heap word, with a decoy word beside it."""
    name, func, kind, pops, global_addr, decoy_addr = row
    arg, ptr_val = inputs
    machine = rig.machine
    ptr = machine.alloc(4)
    decoy = machine.alloc(4)
    machine.w32(ptr, ptr_val)
    machine.w32(decoy, (ptr_val + 1) & 0xFFFF)
    rig.run(func, pops, ptr, arg)
    got = machine.r16(ptr)
    if mutation == "wrong_ptr":
        want = ptr_val                     # bug: the write went to the decoy
    elif mutation == "zero":
        want = 0
    elif mutation == "high_word":
        want = (arg >> 16) & 0xFFFF        # bug: the high half is stored
    else:
        want = arg & 0xFFFF
    return got, want


def fixed_cond():
    # (arg, ecx): the zero branch needs fixed cases; a random word is never 0.
    return [(0, 0), (0, 1), (0, M32), (0, 0x1000), (1, 0), (M32, 0),
            (M32, M32), (0x80000000, 0)]


def random_cond(rng):
    return (rng.getrandbits(32), rng.getrandbits(32))


def run_cond(rig, row, inputs, mutation):
    name, func, kind, pops, global_addr, decoy_addr = row
    arg, ecx = inputs
    got = rig.run(func, pops, ecx, arg)
    if mutation == "always_arg":
        want = arg
    elif mutation == "always_ecx4":
        want = (ecx + 4) & M32
    elif mutation == "wrong_offset":
        want = arg if arg else (ecx + 8) & M32
    elif mutation == "wrong_test":
        want = 0 if arg == 0 else (ecx + 4) & M32
    else:
        want = arg if arg else (ecx + 4) & M32
    return got, want


def fixed_flag():
    # (arg,): CR and LF, their neighbours, and the same with high bits set.
    return [(0x0d,), (0x0a,), (0x0c,), (0x0e,), (0x09,), (0x0b,), (0x0d00,),
            (0x0a00,), (0,), (1,), (M32,), (0x8000000d,), (0x8000000a,),
            (0x1234000d,), (0x1234000a,)]


def random_flag(rng):
    return (rng.getrandbits(32),)


def run_flag(rig, row, inputs, mutation):
    """Only AL is written, so EAX bits 0..15 are checked against the model and
    bits 16..31 must keep the random value the harness put in EAX."""
    name, func, kind, pops, global_addr, decoy_addr = row
    arg = inputs[0]
    eax_in = rig.rng.getrandbits(32)
    got = rig.run(func, pops, 0, arg, eax=eax_in)
    word = arg & 0xFFFF
    cr, lf = 0x0d, 0x0a
    if mutation == "wrong_cr":
        cr = 0x0e
    elif mutation == "wrong_lf":
        lf = 0x0b
    if mutation == "always_one":
        low = 0x0001
    elif mutation == "always_zero":
        low = 0
    elif word in (cr, lf):
        low = 0x0001                       # MOV AL,1 after MOV AX: AH is 0 from the word
    else:
        low = word & 0xFF00                # XOR AL,AL: AH keeps the word's high byte
    want = (eax_in & 0xFFFF0000) | low
    return got, want


def fixed_read_pos():
    # (value at base + 4 for path "a", value at base + 4 for path "b", path):
    # each path takes its boundary values in the value it reads
    return [(0x1234, 0x5555, "a"), (0x80000000, 0x5555, "a"), (0, 0x5555, "a"),
            (0x7FFFFFFF, 0x5555, "a"), (0xDEADBEEF, 0x5555, "a"),
            (0xFFFFFFFF, 0x5555, "a"),
            (0x5555, 0x1234, "b"), (0x5555, 0x80000000, "b"), (0x5555, 0, "b"),
            (0x5555, 0x7FFFFFFF, "b"), (0x5555, 0xDEADBEEF, "b"),
            (0x5555, 0xFFFFFFFF, "b")]


def random_read_pos(rng):
    value_a = rng.getrandbits(32)
    value_b = (value_a + 0x1234) & M32     # distinct from value_a
    return (value_a, value_b, rng.choice(("a", "b")))


def clamp_pos(value):
    """The signed 32-bit value if positive, else 0 (what SETLE/SUB/AND give)."""
    if value >= 0x80000000:
        value -= 0x100000000
    return value if value > 0 else 0


def run_read_pos(rig, row, inputs, mutation):
    """Path "a": a non-zero argument points at buffer A.  Path "b": the argument
    is 0 and ECX + 4 points at buffer B.  Each buffer holds a random guard word
    at +0 and the value at +4."""
    name, func, kind, pops, global_addr, decoy_addr = row
    value_a, value_b, path = inputs
    machine = rig.machine
    buf_a = machine.alloc(8)
    buf_b = machine.alloc(8)
    guard_a = rig.rng.getrandbits(32)
    guard_b = rig.rng.getrandbits(32)
    machine.w32(buf_a, guard_a)
    machine.w32(buf_a + 4, value_a)
    machine.w32(buf_b, guard_b)
    machine.w32(buf_b + 4, value_b)
    if path == "a":
        got = rig.run(func, pops, buf_b - 4, buf_a)
        value, guard = value_a, guard_a
    else:
        got = rig.run(func, pops, buf_b - 4, 0)
        value, guard = value_b, guard_b
    if mutation == "wrong_offset":
        want = clamp_pos(guard)            # bug: reads base + 0
    elif mutation == "no_pos":
        want = value                       # bug: no clamp
    elif mutation == "wrong_base":
        want = clamp_pos(value_b)          # bug: always ECX + 4
    elif mutation == "always_zero":
        want = 0
    else:
        want = clamp_pos(value)
    return got, want


TABLE_ADDR = 0x730578


def fixed_table_store():
    # (word_in,): low identity, low table-different, low zero, high boundary,
    # high large.  The low cases are what make `no_table` and `always_zero`
    # catchable; the high cases are what make `high_path_zero` catchable.
    # Both paths, including a zero result, make `wide_store` catchable once
    # the destination is primed with a nonzero upper-word sentinel.
    return [(0x00,), (0x01,), (0x61,), (0x7a,), (0xff,),
            (0x100,), (0x12c,), (0xffff,)]


def random_table_store(rng):
    return (rng.getrandbits(16),)


def run_table_store(rig, row, inputs, mutation):
    """Store through a fresh heap word, with a decoy word beside it.  The
    input word lives in the ECX buffer; the output word is written at the
    stack-argument pointer.  On the low path (word < 0x100) the table word
    at `TABLE_ADDR + 2 * word` is stored; on the high path the word itself."""
    name, func, kind, pops, global_addr, decoy_addr = row
    word_in = inputs[0]
    machine = rig.machine
    src = machine.alloc(4)
    dst = machine.alloc(4)
    decoy = machine.alloc(4)
    machine.w32(src, word_in)
    # Nonzero upper word: a 16-bit store must leave it; a 32-bit store clears it.
    dst_orig = 0xA5A5DEAD
    machine.w32(dst, dst_orig)
    machine.w32(decoy, (dst_orig + 1) & 0xFFFF)
    rig.run(func, pops, src, dst)
    got = machine.r32(dst)
    word = word_in & 0xFFFF
    expected_low = machine.r16(TABLE_ADDR + 2 * word) if word < 0x100 else word
    kept = (dst_orig & 0xFFFF0000) | (expected_low & 0xFFFF)
    if mutation == "wrong_ptr":
        want = dst_orig                     # bug: the write went to the decoy, dst unchanged
    elif mutation == "no_table":
        want = (dst_orig & 0xFFFF0000) | word  # bug: low path uses identity
    elif mutation == "always_zero":
        want = dst_orig & 0xFFFF0000        # bug: stores 0 as a word
    elif mutation == "high_path_zero":
        want = (dst_orig & 0xFFFF0000) if word >= 0x100 else kept
    elif mutation == "wide_store":
        want = expected_low                 # bug: dword store, upper word cleared
    else:
        want = kept
    return got, want


PICK_CALL = 0x4307A0                # the class picker: (ECX record field, EDX class, name id, description id)
PICK_ARGS = 2                       # its two stack arguments
PICK_FIELD = 0xC                    # the record's dword the wrapper loads into ECX

# func -> (class in EDX, name id, description id): the four constants only.
PICK_IDS = {
    0x430840: (1, 0xFAA, 0x140B),
    0x430870: (0, 0xFAB, 0x1408),
    0x430920: (2, 0xFA9, 0x1409),
    0x430950: (4, 0xFA7, 0x140A),
    0x430980: (3, 0xFA8, 0x140C),
}

GUARD = (0x0BADC0DE, 0x0BADC0DF, 0x0BADC0DE)   # the dwords at the record's +0, +4 and +8


def fixed_pick():
    # (value at the record's +0xc).  0 has a case of its own: a random dword is
    # rarely zero.  The guard values are cases too, so a model that reads a
    # neighbouring field disagrees on one of them.
    return [(0x12345678,), (0,), (GUARD[0],), (GUARD[1],), (GUARD[2],)]


def random_pick(rng):
    return (rng.getrandbits(32),)


def run_pick(rig, row, inputs, mutation):
    """Call one wrapper on a fresh heap record; the picker is hooked and its
    arguments logged.  The wrapper drops the picker's return value and returns
    1 of its own.  Compares (EAX, the logged calls) with the model."""
    name, func, kind, pops, global_addr, decoy_addr = row
    value = inputs[0]
    machine = rig.machine
    record = machine.alloc(32)
    for offset, guard in enumerate(GUARD):
        machine.w32(record + 4 * offset, guard)
    machine.w32(record + PICK_FIELD, value)
    got = rig.run(func, pops, 0, record)
    cls, name_id, desc_id = PICK_IDS[func]
    want = [(cls, name_id, desc_id, value)]
    if mutation == "wrong_field":
        want = [(cls, name_id, desc_id, GUARD[1])]      # bug: reads the record's +4
    elif mutation == "wrong_name_id":
        want = [(cls, name_id ^ 1, desc_id, value)]
    elif mutation == "wrong_desc_id":
        want = [(cls, name_id, desc_id ^ 1, value)]
    elif mutation == "wrong_class":
        want = [(cls ^ 1, name_id, desc_id, value)]
    elif mutation == "always_one":
        want = []                                       # bug: no call, so nothing logged
    return (got, rig.picks), (1, want)


LIST_COMPACT_CALL = 0x426CF0           # the list-compact walk, hooked: no return on a live list


# The target the relink computes is an address built from its own inputs, and on
# the signed-negative arm it is ~head, which no mapped page holds by chance.  One
# scratch page is mapped and each case aims its target inside it, so the store is
# observable and mapped on both arms: the negative arm takes head = ~target, the
# positive arm takes [link + 4] = (obj + 4) + head - target.  A planted defect
# that moves the target reads its dword from a page mapped on demand.
LIST_SCRATCH = 0x10000000               # the scratch page the targets land in
LIST_SCRATCH_SIZE = 0x1000


def list_target(head, obj, field, arm=None):
    """The target address the disassembly computes: head + (obj + 4) - [link + 4]
    on the non-negative (signed) arm, else ~head.  `arm` picks the arm the model takes,
    which a planted sign defect overrides."""
    positive = (head < 0x80000000) if arm is None else arm
    if positive:
        return (head + obj + 4 - field) & M32
    return (~head) & M32


def list_dword(rig, address):
    """The dword at `address`, mapping its page on demand so the target a planted
    defect computes is readable.  An address the PE does not map reads as zero,
    which is what the model then compares against."""
    page = address & ~0xFFF
    if page not in rig.pages:
        try:
            rig.machine.mu.mem_map(page, 0x1000, UC_PROT_ALL)
        except UcError:
            rig.pages.add(page)
            return 0                    # outside every mapped region
        rig.pages.add(page)
    try:
        return rig.machine.r32(address)
    except UcError:
        return 0                        # the page is mapped but the dword is not


def model_list_compact(link, head, obj, calls):
    """What the relink leaves observable, as a model written from the
    disassembly: EAX is obj + 4 (the LEA) on both arms, the walk was called
    once with the object pointer (`calls` is that expected log, [obj]), and a non-zero previous link zeroes the object's two
    fields.  A zero link touches nothing."""
    if not link:
        return (obj + 4, calls, link, head)
    return (obj + 4, calls, 0, 0)


def model_list_stores(node, head):
    """The two dwords the relink's stores leave observable: the previous link at
    the target and the old head at [link + 4].  A zero previous link makes no
    store, so both slots read back as the zero the case left there."""
    if not node:
        return (0, 0)
    return (node, head)


def fixed_list_compact():
    # (head at obj+8, previous link at obj+4).  A zero previous link has cases of
    # its own: a random dword is rarely zero, and that is the one shape that
    # returns without relinking.  The head boundaries 0, 1 and 0x7fffffff are
    # taken on both arms of the sign test, and the negative arm's head is the
    # complement of an address in the scratch page, so ~head is that address.
    return [(0, 0), (0, 0x1000), (1, 0), (1, 0x1000), (0x7FFFFFFF, 0),
            (0x7FFFFFFF, 0x1000), (LIST_SCRATCH ^ M32, 0),
            (LIST_SCRATCH ^ M32, 0x1000)]


def random_list_compact(rng):
    # A random case on one of the two arms.  A signed-negative head takes the
    # ~head arm, so it is drawn as the complement of an address inside the
    # scratch page; a non-negative (signed) head draws a random head, and the run
    # chooses the link's +4 so the target lands in that page.
    if rng.getrandbits(1):
        return (rng.getrandbits(31), rng.choice((0, 0x1000)))
    return ((LIST_SCRATCH + (rng.getrandbits(10) << 2)) ^ M32, rng.choice((0, 0x1000)))


def run_list_compact(rig, row, inputs, mutation):
    """Call the relink on a fresh heap object with the list-compact hooked.  The
    hook logs the object pointer and answers a random value the function drops.
    Compares EAX, the hooked call, the object's two fields, the dword at the
    target and the dword at [link + 4] with the model.  EAX at the RET is
    obj + 4 (the LEA), whatever the callee returned.  The target lands in the
    scratch page on both arms of the sign test."""
    name, func, kind, pops, global_addr, decoy_addr = row
    head, link = inputs
    machine = rig.machine
    obj = machine.alloc(16)
    node = machine.alloc(8) if link else 0
    # Choose the link's +4 so the positive arm's target is a scratch address; the
    # negative arm's target is ~head and ignores that field.
    field = 0x0BADC0DE
    if node and head < 0x80000000:
        offset = rig.rng.getrandbits(10) & ~3
        field = (head + obj + 4 - (LIST_SCRATCH + offset)) & M32
    machine.w32(obj + 4, node)
    machine.w32(obj + 8, head)
    if node:
        machine.w32(node + 4, field)
    target = list_target(head, obj, field) if node else 0
    before = list_dword(rig, target) if node else 0
    got = rig.run(func, pops, obj)
    after = list_dword(rig, target) if node else 0
    slot = machine.r32(node + 4) if node else 0
    eax_want, calls_want, field_want, head_want = model_list_compact(node, head, obj, [obj])
    target_want, old_want = model_list_stores(node, head)
    if mutation == "always_zero":
        field_want, head_want = 0, 0                          # bug: zeroes on the zero-link arm too
    elif mutation == "store_skipped":
        target_want = before                                   # bug: the target keeps its old value
    elif mutation == "wrong_sign":
        target_want = list_dword(rig, list_target(head, obj, field,
                                                   not head < 0x80000000)) if node else target_want
    elif mutation == "no_not":
        target_want = list_dword(rig, head) if node and head >= 0x80000000 else target_want
    elif mutation == "old_head_not_stored":
        old_want = field if node else old_want                 # bug: the old head is not written
    elif mutation == "fields_not_zeroed":
        field_want, head_want = node, head                     # bug: the fields are kept
    elif mutation == "sign_threshold":
        target_want = list_dword(rig, list_target(head, obj, field,
                                                   head > 0)) if node else target_want
    got_obj = (got, rig.compacts, machine.r32(obj + 4), machine.r32(obj + 8), after, slot)
    return got_obj, (eax_want, calls_want, field_want, head_want, target_want, old_want)


KINDS = {
    "get": (fixed_get, random_get, run_get),
    "set": (fixed_set, random_set, run_set),
    "ptr_set": (fixed_ptr_set, random_ptr_set, run_ptr_set),
    "cond": (fixed_cond, random_cond, run_cond),
    "flag": (fixed_flag, random_flag, run_flag),
    "read_pos": (fixed_read_pos, random_read_pos, run_read_pos),
    "table_store": (fixed_table_store, random_table_store, run_table_store),
    "pick": (fixed_pick, random_pick, run_pick),
    "list_compact": (fixed_list_compact, random_list_compact, run_list_compact),
}


def show(value):
    """A result for the failure message: an int in hex, a tuple as repr."""
    return f"{value:#010x}" if isinstance(value, int) else repr(value)


def check_row(rig, seed, count, row, mutation=None):
    """Run one row over its fixed and random cases, with an optional planted
    mutation.  Returns None when each case matches, else a message."""
    name, func, kind = row[0], row[1], row[2]
    fixed, rand, run = KINDS[kind]
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed()
    while len(cases) < count:
        cases.append(rand(rng))
    rig.ran = len(cases)
    for number, inputs in enumerate(cases):
        got, want = run(rig, row, inputs, mutation)
        if got != want:
            return (f"case {number} FUN_{func:08x} ({name}) inputs={inputs!r} "
                    f"got={show(got)} want={show(want)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    rig = Rig(str(exe), args.seed)
    ran = 0
    for row in ROWS:
        difference = check_row(rig, args.seed, args.count, row)
        if difference:
            raise SystemExit(f"FAIL {difference}")
        ran += rig.ran
    print(f"ok: {ran} cases across {len(ROWS)} SEVT.CPP "
          f"function{'s' if len(ROWS) != 1 else ''}")
    if args.mutation_check:
        for row in ROWS:
            name, func, kind = row[0], row[1], row[2]
            for mutation in MUTS[kind]:
                caught = check_row(rig, args.seed, args.count, row, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} (FUN_{func:08x}) not caught")
                print(f"caught {name}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
