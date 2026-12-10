# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004e4080 of game.exe 1.14d, the square-root float wrapper that leaves its
argument for the caller, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python float_sqrt_caller_cleans.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004e4080

`FUN_004e4080` is 19 bytes. `DumpBytes 0x4e4080 0x4e40a0 16` on 2026-12-09:

    55 8b ec d9 45 08 e8 35 39 1a 00 d9 5d 08 d9 45 08 5d c3 cc cc cc

so the body is `PUSH EBP`, `MOV EBP,ESP`, `FLD float ptr [EBP + 0x8]`,
`CALL 0x006879c0`, `FSTP float ptr [EBP + 0x8]`, `FLD float ptr [EBP + 0x8]`,
`POP EBP` and `RET`, with thirteen `cc` bytes of padding before the next
function at 0x4e40a0. One stack word, left for the caller to clean: the `FLD`
pushes the 32-bit float the caller passed, the callee takes it from ST0 with no
stack word of its own, the `FSTP` writes the answer ST0 holds back over that
same slot and pops the register stack, and the closing `FLD` pushes it once
more. The answer therefore leaves in ST0 and not in `EAX`, which keeps the value
it went in with unless the operand is negative and not -0: that takes
`__CIsqrt`'s domain-error path, which leaves the error type 1 in `EAX`
(crt.md:217). The argument word is the only memory the function writes and it
ends up holding the answer, `PUSH EBP` / `POP EBP` keep `EBP`, no other register
is written, and the plain `RET` leaves `ESP` 4 bytes above the entry `ESP`.
`XrefsTo 0x4e4080` on 2026-12-09 lists no reference.

The callee 0x006879c0 is `__CIsqrt` (game-functions.tsv 006879c0), whose x87
body `FUN_006879dd` crt.md's Math table reads as `fsqrt` with a domain error on
a negative argument. It is out of scope here, so the oracle hooks it: a snippet
on the heap pops the operand into a cell, pushes the cell's float and jumps to
the address the `CALL` returns to. `XrefsTo 0x6879c0` on 2026-12-09 lists seven
call sites, among them `d2d_sqrt_float` (0x4e4130) and `FUN_004e4060`.

Watched memory is the 0x40 bytes below the entry `ESP` (whose last dword is the
saved `EBP`), the 0x40 bytes at and above it (the return word, the argument word
and the caller's words above it), a heap buffer, the operand and answer cells,
the hook snippet, the seven registers, `ESP` after the `RET` and
`EIP == emu.RET_MAGIC`. The x87 state is read after the call by two snippets run
from the heap: `FNSTSW AX; RET` gives the status word, whose TOP field is 7 for
the one entry the closing `FLD` leaves, and `FSTP dword [EBP]; RET` with `EBP`
the cell puts ST0 in that cell and pops it, so the reads leave the register
stack where the call found it and the next case starts clean.

The fixed cases take fifteen boundary words -- +-0, the smallest subnormal, the
smallest normal, 1.0 and -1.0, 2.0, the largest finite, the infinities, a quiet
NaN, a signalling NaN and the word edges -- each with its own answer drawn at a
fixed offset so that no case has an argument equal to its answer. The random
cases draw any dword and take a boundary pattern now and then. The round trip
through the 80-bit register keeps the payload of those patterns, which is why
the answer bits come back unchanged.

`--mutation-check` plants one defect at a time in the model: the call record it
would get wrong (`call_site_off_by_one`, `event_esp_delta_zero`,
`event_argument_is_zero`, `event_eax_is_answer`, `event_ebp_is_zero`,
`event_callee_is_other`), the slot it would write wrong (`slot_keeps_argument`,
`slot_is_zero`, `store_at_return_word`, `above_caller_written`), the x87 answer
(`st0_is_argument`, `st0_is_zero`, `status_empty`, `fstp_not_popping`), the
registers it would drop (`eax_is_answer`, `ecx_is_zero`, `edx_is_zero`,
`ebx_is_zero`, `esi_not_kept`, `edi_not_kept`, `ebp_not_kept`), the frame
(`saved_ebp_missing`, `below_written`), the heap (`heap_written`, `cell_written`,
`snip_written`) and the `ESP` (`esp_off_by_four`, `esp_off_by_eight`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_AX, UC_X86_REG_EAX, UC_X86_REG_EBX,
                               UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

FUNC = 0x4E4080
NAME = "float_sqrt_caller_cleans"
CALLEE = 0x6879C0                     # __CIsqrt: game-functions.tsv 006879c0
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
# (address, the bytes, what they are)
STOCK = ((FUNC, "558becd94508e835391a00d95d08d945085dc3", "body"),
         (FUNC + 19, "cc" * 13, "padding"))
SITE = 0xB                            # the return word the CALL leaves, from the start
JMP_REL = bytes.fromhex("e9")         # JMP rel32: on to the address the CALL returns to
FSTP_CELL = bytes.fromhex("d91d")     # FSTP dword [disp32]: pops the operand into a cell
FLD_CELL = bytes.fromhex("d905")      # FLD dword [disp32]: pushes the cell's float
FSTP_DWORD = bytes.fromhex("d95d00c3")    # FSTP dword [EBP]; RET: reads ST0 into a cell
FNSTSW = bytes.fromhex("dfe0c3")          # FNSTSW AX; RET: reads the status word
MASK = 0xFFFFFFFF
DOMAIN_ERROR = 1                       # the error type __CIsqrt leaves in EAX for a negative operand (crt.md:217)
WINDOW = 0x40                        # the watched stack region below, and at, the entry ESP
SCRATCH = 0x80
CELL_SIZE = 32
BLOCK_SIZE = 64
CELL_SEED = 0xDEADBEEF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
PROBE_ESP = SP_INIT - 4              # the probe snippets return to emu.RET_MAGIC from here
ENTRY_ESP = SP_INIT - 8              # the return word and the one argument word
ESP_AFTER_RET = ENTRY_ESP + 4        # the plain RET over the return word, the caller cleaning
CALL_DELTA = -8                      # PUSH EBP, then the word the CALL pushes
FRAME_EBP = ENTRY_ESP - 4            # what MOV EBP,ESP leaves when the CALL runs
TOP_AT_RETURN = 7                    # the status word's TOP field: the closing FLD's entry
STATUS_AT_RETURN = TOP_AT_RETURN << 11
STATUS_WITHOUT_POP = 6 << 11         # what a closing FSTP that did not pop would leave
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
# +-0, the smallest subnormal, the smallest normal, 1.0 and -1.0, 2.0, the
# largest finite, the infinities, a quiet NaN, a signalling NaN and the word edges
PATTERNS = (0x00000000, 0x80000000, 0x00000001, 0x00800000, 0x3F800000,
            0xBF800000, 0x40000000, 0x7F7FFFFF, 0x7F800000, 0xFF800000,
            0x7FC00000, 0x7FA00000, 0x80000001, 0x7FFFFFFF, 0xFFFFFFFF)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def is_domain_error(word):
    """Whether __CIsqrt takes its domain-error path: a negative operand that is
    neither -0 nor a NaN (crt.md:223 reads the x87 body as fsqrt)."""
    exponent = (word >> 23) & 0xFF
    mantissa = word & 0x7FFFFF
    if not word >> 31:
        return False
    if exponent == 0 and mantissa == 0:        # -0
        return False
    return not (exponent == 0xFF and mantissa != 0)   # a NaN is answered quietly


def snippet_of(operand, answer, site, block):
    """The bytes of the block a hook jumps to: it pops the operand into a cell,
    pushes the cell's float and jumps to the address the CALL returns to. The
    hook has already put ESP back where the CALL left it, so the snippet writes
    no register and touches no stack word."""
    code = FSTP_CELL + dword(operand) + FLD_CELL + dword(answer)
    return code + JMP_REL + dword(site - (block + len(code) + 5))


def above_image(seed, slots):
    """The region at and above the entry ESP as the call should leave it: the
    pattern, the return word and the argument word holding the answer."""
    data = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    data[0:4] = dword(emu.RET_MAGIC)
    for index, value in enumerate(slots):
        data[4 + 4 * index:8 + 4 * index] = dword(value)
    return bytes(data)


def below_image(seed, ebp):
    """The region below the entry ESP: the pattern, with the saved EBP as its
    last dword."""
    data = bytearray(pattern(WINDOW, seed))
    data[WINDOW - 4:WINDOW] = dword(ebp)
    return bytes(data)


def event_of(word, answer, incoming, mutation):
    """The record of the hooked callee, from the case inputs alone."""
    site, delta, operand = FUNC + SITE, CALL_DELTA, word
    eax, ebp, callee = incoming["eax"], FRAME_EBP, CALLEE
    if mutation == "call_site_off_by_one":
        site += 1
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_argument_is_zero":
        operand = 0
    if mutation == "event_eax_is_answer":
        eax = answer
    if mutation == "event_ebp_is_zero":
        ebp = 0
    if mutation == "event_callee_is_other":
        callee = FUNC
    return (callee, site, delta, operand, incoming["ecx"], incoming["edx"], eax,
            incoming["ebx"], incoming["esi"], incoming["edi"], ebp)


def model(case, code, block, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the answer is an input of the model, never a value read back from the
    hook. ``code`` is the snippet the rig wrote in its block and ``block`` its
    address, which the hook leaves in the return word."""
    (word, answer, incoming, seed) = case
    slot = answer
    if mutation == "slot_keeps_argument":
        slot = word
    if mutation == "slot_is_zero":
        slot = 0
    above = above_image(seed, (slot,))
    if mutation == "store_at_return_word":
        above = dword(0) + above[4:]
    if mutation == "above_caller_written":
        above = above[:-4] + dword(0)
    below = bytearray(below_image(seed, incoming["ebp"]))
    below[WINDOW - 8:WINDOW - 4] = dword(block)         # the return word the hook replaces
    if mutation == "saved_ebp_missing":
        below[WINDOW - 4:WINDOW] = dword(0)
    if mutation == "below_written":
        below[0:4] = dword(0)
    st0 = answer
    if mutation == "st0_is_argument":
        st0 = word
    if mutation == "st0_is_zero":
        st0 = 0
    status = STATUS_AT_RETURN
    if mutation == "status_empty":
        status = 0
    if mutation == "fstp_not_popping":
        status = STATUS_WITHOUT_POP
    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = dword(0) + scratch[4:]
    cells = (word,)
    if mutation == "cell_written":
        cells = (0,)
    snips = code
    if mutation == "snip_written":
        snips = b"\x00" + code[1:]
    registers = dict(incoming)
    if is_domain_error(word):
        registers["eax"] = DOMAIN_ERROR
    for name, mutation_name in (("eax", "eax_is_answer"), ("ecx", "ecx_is_zero"),
                                ("edx", "edx_is_zero"), ("ebx", "ebx_is_zero"),
                                ("esi", "esi_not_kept"), ("edi", "edi_not_kept"),
                                ("ebp", "ebp_not_kept")):
        if mutation == mutation_name:
            registers[name] = answer if name == "eax" else 0
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 8
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP
    return {"events": (event_of(word, answer, incoming, mutation),), "slots": (slot,),
            "below": bytes(below), "above": above, "scratch": scratch, "cells": cells,
            "snips": snips, "status": status, "st0": st0, "esp": esp, **registers}


OBSERVABLES = ("events", "slots", "below", "above", "scratch", "cells", "snips",
               "status", "st0", "esp") + REGISTERS

MUTATIONS = ("call_site_off_by_one", "event_esp_delta_zero", "event_argument_is_zero",
             "event_eax_is_answer", "event_ebp_is_zero", "event_callee_is_other",
             "slot_keeps_argument", "slot_is_zero", "store_at_return_word",
             "above_caller_written", "st0_is_argument", "st0_is_zero", "status_empty",
             "fstp_not_popping", "eax_is_answer", "ecx_is_zero", "edx_is_zero",
             "ebx_is_zero", "esi_not_kept", "edi_not_kept", "ebp_not_kept",
             "saved_ebp_missing", "below_written", "heap_written", "cell_written",
             "snip_written", "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "scratch", "snips"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with __CIsqrt hooked; each case re-rolls the answer, the
    argument, the frame and the sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for address, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(address, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.entry_esp = ENTRY_ESP
        self.operand = machine.alloc(CELL_SIZE)
        self.answer = machine.alloc(CELL_SIZE)
        self.block = machine.alloc(BLOCK_SIZE)
        self.code = snippet_of(self.operand, self.answer, FUNC + SITE, self.block)
        self.code += b"\x00" * (BLOCK_SIZE - len(self.code))
        machine.mu.mem_write(self.block, self.code)
        machine.hook(CALLEE, self.on_call, 0)
        self.scratch = machine.alloc(SCRATCH)
        self.st_cell = machine.alloc(CELL_SIZE)
        self.fstp_snip = machine.alloc(BLOCK_SIZE)
        self.fnstsw_snip = machine.alloc(BLOCK_SIZE)
        machine.mu.mem_write(self.fstp_snip, FSTP_DWORD)
        machine.mu.mem_write(self.fnstsw_snip, FNSTSW)
        self.events = ()

    def on_call(self, machine):
        """The hooked callee: record the call site, the argument word above the
        frame and the registers, then run into the snippet."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((CALLEE, machine.r32(esp), esp - self.entry_esp,
                         machine.r32(esp + 12), mu.reg_read(UC_X86_REG_ECX),
                         mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_EAX),
                         mu.reg_read(UC_X86_REG_EBX), mu.reg_read(UC_X86_REG_ESI),
                         mu.reg_read(UC_X86_REG_EDI), mu.reg_read(UC_X86_REG_EBP)),)
        machine.w32(esp, self.block)
        if is_domain_error(machine.r32(esp + 12)):
            return DOMAIN_ERROR                  # __CIsqrt's error type, the one register it writes
        return mu.reg_read(UC_X86_REG_EAX)       # otherwise the hook leaves the registers alone

    def probe(self, snippet, ebp=0):
        """Run a snippet from the heap: it ends on a RET to emu.RET_MAGIC at
        PROBE_ESP, so the x87 state the call left can be read."""
        machine = self.machine
        machine.w32(PROBE_ESP, emu.RET_MAGIC)
        machine.mu.reg_write(UC_X86_REG_ESP, PROBE_ESP)
        machine.mu.reg_write(UC_X86_REG_EBP, ebp)
        machine.mu.emu_start(snippet, emu.RET_MAGIC, count=CALL_LIMIT)

    def read_status(self):
        """FNSTSW AX: the status word, whose bits 11..13 are the register stack
        top."""
        self.probe(self.fnstsw_snip)
        return self.machine.mu.reg_read(UC_X86_REG_AX)

    def read_st0(self):
        """FSTP dword [EBP] with EBP the cell: the cell takes ST0 and the entry
        is popped, so the read leaves the register stack where the call found
        it."""
        self.machine.w32(self.st_cell, CELL_SEED)
        self.probe(self.fstp_snip, self.st_cell)
        return self.machine.r32(self.st_cell)

    def run(self, case):
        """(word, answer, incoming, seed): set the state, call the function with
        its argument word, and return what it did and left behind."""
        (word, answer, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events = ()
        machine.mu.mem_write(self.entry_esp - WINDOW, pattern(WINDOW, seed))
        machine.mu.mem_write(self.entry_esp, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.mu.mem_write(self.entry_esp - 4, dword(incoming["ebp"]))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.mu.mem_write(self.answer, dword(answer))
        machine.w32(self.operand, CELL_SEED)
        machine.call(FUNC, word, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"events": self.events,
                  "slots": (machine.r32(self.entry_esp + 4),),
                  "below": bytes(machine.read(self.entry_esp - WINDOW, WINDOW)),
                  "above": bytes(machine.read(self.entry_esp, WINDOW)),
                  "scratch": bytes(machine.read(self.scratch, SCRATCH)),
                  "cells": (machine.r32(self.operand),),
                  "snips": bytes(machine.read(self.block, BLOCK_SIZE)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                 "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        result["status"] = self.read_status()
        result["st0"] = self.read_st0()
        return result


def incoming_of(index, answer):
    """The registers the case hands the function: an EAX that differs from the
    answer, a nonzero EBP for the saved word, one distinct value per register."""
    return {"eax": (answer ^ 0x5A5A5A5A) & MASK, "ebx": 0x0C000000 + index,
            "ecx": 0x20000000 + index, "edx": 0x60000000 + index,
            "esi": 0x40000000 + index, "edi": 0x10000000 + index,
            "ebp": (0x7FFE0000 + index) & MASK}


def fixed_cases():
    """Fifteen arguments from the boundary patterns, each with its own answer,
    its own seed and registers that keep EBP nonzero."""
    return [(PATTERNS[index], (0x3F000000 + 0x10101 * index) & MASK,
             incoming_of(index, (0x3F000000 + 0x10101 * index) & MASK), index + 5)
            for index in range(len(PATTERNS))]


def random_case(rng):
    """A random argument word and answer, a boundary pattern now and then, and
    registers that keep EBP nonzero."""
    word = rng.choice(PATTERNS) if rng.randrange(4) == 0 else rng.getrandbits(32)
    answer = rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["eax"] = (answer ^ rng.getrandbits(32)) & MASK
    incoming["ebp"] = (incoming["ebp"] | 1) & MASK        # the saved word stays nonzero
    return (word, answer, incoming, rng.getrandbits(8))


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.code, rig.block, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[3]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
