# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00472310 of game.exe 1.14d, the absolute-value helper that leaves its
argument for the caller to clean, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python float_abs_caller_cleans.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00472310

`FUN_00472310` (`0x472310..0x47231f`, 16 bytes, `DumpBytes 0x472310 0x472320
0x10`, 2026-12-08):

    00472310  PUSH EBP                       ; 55
    00472311  MOV EBP,ESP                    ; 8b ec
    00472313  FLD float ptr [EBP + 0x8]      ; d9 45 08     the stack argument
    00472316  FABS                           ; d9 e1
    00472318  FSTP float ptr [EBP + 0x8]     ; d9 5d 08    back over the argument
    0047231b  FLD float ptr [EBP + 0x8]      ; d9 45 08
    0047231e  POP EBP                        ; 5d
    0047231f  RET                            ; c3

The same body as `FUN_004722f0` (`float_abs_ret4`, src-float-abs.md) down to the
last two bytes: the 32-bit float the caller pushed is loaded, its sign bit
cleared by `FABS`, stored back over the argument slot by `FSTP` (which pops the
register stack again) and pushed once more, so the call gives its answer in ST0
and leaves the argument word holding the absolute value. The plain `RET` is over
the return word only, so that argument word is the caller's to clean and `ESP`
comes back 4 bytes above the entry `ESP`. `EBP` is saved and popped; no other
register is written, and the answer is not in `EAX`. XrefsTo (2026-12-08) lists
no reference.

Nothing is hooked: the function calls no other game.exe function. Watched memory
is the 0x40 bytes below the entry ESP (the last dword the saved `EBP`), the 0x40
bytes at and above it (the return word, the argument word the caller cleans, and
the caller's word above it), a heap buffer, the probe cell and the two probe
snippets, the seven registers, `ESP` after the `RET` and `EIP == emu.RET_MAGIC`. The x87 state is
read after the call by two snippets run from the heap: `FNSTSW AX; RET` gives
the status word, whose TOP field is 7 for the one entry the call leaves, and
`FSTP dword [EBP]; RET` with EBP the cell puts ST0 in that cell and pops it, so
the reads leave the register stack where the call found it and the next case
starts clean.

The fixed cases take the sign bit on both sides of the `FABS` for eight
magnitudes: +-0 (0x00000000 / 0x80000000), the smallest subnormal (0x00000001 /
0x80000001), the smallest normal (0x00800000 / 0x80800000), 1.0 (0x3f800000 /
0xbf800000), the largest finite (0x7f7fffff / 0xff7fffff), the infinities
(0x7f800000 / 0xff800000), a quiet NaN (0x7fc00000 / 0xffc00000) and a
signalling NaN (0x7fa00000 / 0xffa00000); the random cases draw any dword and
flip its sign half of the time. The model is the sign bit cleared, which the
round trip through the 80-bit register keeps for a quiet NaN's payload; the
smallest-subnormal and signalling-NaN pairs are emulator regressions, not stock
x87 checks: a native x87 raises the invalid flag and quiets a signalling NaN to
0x7fe00000 on the load, and raises the denormal flag for the smallest subnormal,
while Unicorn 2.1.4 stores the signalling payload unchanged and leaves the status
word at 0x3800.

`--mutation-check` plants one defect at a time in the model: the argument word
(`slot_keeps_argument`, `slot_is_zero`, `slot_is_negated`, `slot_is_inverted`,
`store_at_return_word`, `store_at_caller_word`, `above_caller_written`), the x87
answer (`st0_is_argument`, `st0_is_zero`, `no_final_fld`, `fstp_not_popping`),
the registers (`eax_is_result_bits`, `ecx_is_zero`, `ebx_is_zero`, `edx_is_zero`,
`esi_not_kept`, `edi_not_kept`, `ebp_not_kept`), the frame (`saved_ebp_missing`,
`below_written`, `heap_written`) and the `ESP` (`esp_off_by_four`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_AX, UC_X86_REG_EAX, UC_X86_REG_EBX,
                               UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

FUNC = 0x472310
NAME = "float_abs_caller_cleans"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558becd94508d9e1d95d08d945085dc3")
FSTP = bytes.fromhex("d95d00c3")         # FSTP dword [EBP]; RET: reads ST0 into a cell
FNSTSW = bytes.fromhex("dfe0c3")         # FNSTSW AX; RET: reads the status word, TOP in it
WINDOW = 0x40                            # the watched stack region below, and at, the entry ESP
SCRATCH = 0x80
MASK = 0xFFFFFFFF
SIGN = 0x80000000
CELL_SEED = 0xDEADBEEF
CALL_LIMIT = 100000
TOP_AT_RETURN = 7                          # the status word's TOP field: one entry on the stack
STATUS_AT_RETURN = TOP_AT_RETURN << 11     # the whole FNSTSW word the call should leave
# The 0x7fa00000/0xffa00000 and 0x00000001/0x80000001 pairs are Unicorn
# regressions: a native x87 quiets a signalling NaN (invalid flag) and raises
# the denormal flag, while Unicorn 2.1.4 preserves the payload and the status.
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8              # the return word and the one stack word emu.call pushes
ESP_AFTER_RET = ENTRY_ESP + 4        # the plain RET is over the return word; the caller cleans
PROBE_ESP = SP_INIT - 4              # the snippet returns to emu.RET_MAGIC from here
ARGUMENT_INDEX = 1                   # the argument word, which stays for the caller to clean
# the sign bit on both sides of the FABS for eight magnitudes
MAGNITUDES = (0x00000000, 0x00000001, 0x00800000, 0x3F800000,
              0x7F7FFFFF, 0x7F800000, 0x7FC00000, 0x7FA00000)
FIXED = tuple(magnitude | sign for magnitude in MAGNITUDES for sign in (0, SIGN))
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator; each case re-rolls the frame, the incoming registers and the
    sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.cell = machine.alloc(16)
        self.fstp_snip = machine.alloc(16)
        self.fnstsw_snip = machine.alloc(16)
        machine.mu.mem_write(self.fstp_snip, FSTP)
        machine.mu.mem_write(self.fnstsw_snip, FNSTSW)

    def probe(self, snippet, ebp=0):
        """Run a four-byte snippet from the heap: it ends on a RET to emu.RET_MAGIC
        at PROBE_ESP, so the x87 state the call left can be read."""
        machine = self.machine
        machine.w32(PROBE_ESP, emu.RET_MAGIC)
        machine.mu.reg_write(UC_X86_REG_ESP, PROBE_ESP)
        machine.mu.reg_write(UC_X86_REG_EBP, ebp)
        machine.mu.emu_start(snippet, emu.RET_MAGIC, count=CALL_LIMIT)

    def read_status(self):
        """FNSTSW AX: the status word, whose bits 11..13 are the register stack
        top, 7 for the one entry the call leaves."""
        self.probe(self.fnstsw_snip)
        return self.machine.mu.reg_read(UC_X86_REG_AX)

    def read_st0(self):
        """FSTP dword [EBP] with EBP the cell: the cell takes ST0 and the entry is
        popped, so the reads leave the register stack where the call found it."""
        self.machine.w32(self.cell, CELL_SEED)
        self.probe(self.fstp_snip, self.cell)
        return self.machine.r32(self.cell)

    def run(self, case):
        """(bits, incoming): set the state, call the function with the one stack
        word, and return what it did and left behind."""
        (bits, incoming) = case
        machine = self.machine
        mu = machine.mu
        machine.mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, incoming["seed"]))
        machine.mu.mem_write(ENTRY_ESP, pattern(WINDOW, (incoming["seed"] + 1) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - 4, dword(incoming["ebp"]))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, incoming["seed"] & 0x7F))
        machine.w32(self.cell, CELL_SEED)
        machine.call(FUNC, bits, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "below": bytes(machine.read(ENTRY_ESP - WINDOW, WINDOW)),
            "above": bytes(machine.read(ENTRY_ESP, WINDOW)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "cell": machine.read(self.cell, 16),
            "fstp_snip": bytes(machine.read(self.fstp_snip, 16)),
            "fnstsw_snip": bytes(machine.read(self.fnstsw_snip, 16)),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }
        result["status"] = self.read_status()
        result["st0"] = self.read_st0()
        return result


def incoming_of(bits, index, seed):
    """The registers the case hands the function: an EAX that differs from the
    answer, a nonzero EBP for the saved word, one distinct value per register."""
    return {"eax": (bits ^ 0x5A5A5A5A) & MASK, "ebx": 0x0C000000 + index,
            "ecx": 0x20000000 + index, "edx": 0x60000000 + index,
            "esi": 0x40000000 + index, "edi": 0x10000000 + index,
            "ebp": 0x7FFE0000 + index, "seed": seed}


def fixed_cases():
    """The enumerated domain, each with its own seed so the sentinel patterns
    differ from case to case."""
    return [(bits, incoming_of(bits, index, index + 3))
            for index, bits in enumerate(FIXED)]


def random_case(rng):
    """A random dword, its sign flipped half of the time, and one of the fixed
    magnitudes now and then."""
    bits = rng.choice(MAGNITUDES) if rng.randrange(4) == 0 else rng.getrandbits(32)
    if rng.randrange(2) == 0:
        bits ^= SIGN
    index = rng.getrandbits(8)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["eax"] = (bits ^ rng.getrandbits(32)) & MASK
    incoming["ebp"] = (incoming["ebp"] | 1) & MASK       # the saved word stays nonzero
    incoming["seed"] = index
    return (bits, incoming)


def answer_of(bits):
    """The disassembly's answer, from the case input only: the sign bit cleared."""
    return bits & (MASK ^ SIGN)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only;
    a mutation is a defect planted in this expectation."""
    (bits, incoming) = case
    answer = answer_of(bits)
    if mutation == "slot_is_zero":
        stored = 0
    elif mutation == "slot_is_negated":
        stored = bits ^ SIGN
    elif mutation == "slot_is_inverted":
        stored = (~bits) & MASK
    else:
        stored = answer
    below = bytearray(pattern(WINDOW, incoming["seed"]))
    below[WINDOW - 4:WINDOW] = dword(incoming["ebp"])        # PUSH EBP
    if mutation == "saved_ebp_missing":
        below[WINDOW - 4:WINDOW] = pattern(WINDOW, incoming["seed"])[WINDOW - 4:WINDOW]
    elif mutation == "below_written":
        below[WINDOW - 8:WINDOW - 4] = dword(answer)
    above = bytearray(pattern(WINDOW, (incoming["seed"] + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)                        # the return word
    index = ARGUMENT_INDEX
    if mutation == "store_at_return_word":
        index = 0
    elif mutation == "store_at_caller_word":
        index = ARGUMENT_INDEX + 1
    if mutation == "slot_keeps_argument":
        above[ARGUMENT_INDEX * 4:ARGUMENT_INDEX * 4 + 4] = dword(bits)
    else:
        above[index * 4:index * 4 + 4] = dword(stored)
    if mutation == "above_caller_written":
        above[ARGUMENT_INDEX * 4 + 8:ARGUMENT_INDEX * 4 + 12] = dword(answer)
    scratch = pattern(SCRATCH, incoming["seed"] & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    kept = {"eax": incoming["eax"], "ecx": incoming["ecx"], "ebx": incoming["ebx"],
            "edx": incoming["edx"], "esi": incoming["esi"], "edi": incoming["edi"],
            "ebp": incoming["ebp"]}
    if mutation == "eax_is_result_bits":
        kept["eax"] = answer
    elif mutation == "ecx_is_zero":
        kept["ecx"] = 0
    elif mutation == "ebx_is_zero":
        kept["ebx"] = 0
    elif mutation == "edx_is_zero":
        kept["edx"] = 0
    elif mutation == "esi_not_kept":
        kept["esi"] = 0x7A061C
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebp_not_kept":
        kept["ebp"] = 0
    st0, status = answer, STATUS_AT_RETURN
    if mutation == "st0_is_argument":
        st0 = bits
    elif mutation == "st0_is_zero":
        st0 = 0
    elif mutation == "no_final_fld":
        status = 0                           # the register stack is empty at the return
    elif mutation == "fstp_not_popping":
        status = ((TOP_AT_RETURN - 1) & 7) << 11   # the FSTP leaves its entry behind
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET + 4              # a RET 0x4 would clean the argument word too
    cell = bytearray(dword(CELL_SEED) + b"\x00" * 12)   # planted before the call, read back
    snippet = bytearray(FSTP)
    snippet.extend(b"\x00" * (16 - len(FSTP)))
    return {
        "eax": kept["eax"],
        "ebx": kept["ebx"],
        "ecx": kept["ecx"],
        "edx": kept["edx"],
        "esi": kept["esi"],
        "edi": kept["edi"],
        "ebp": kept["ebp"],
        "below": bytes(below),
        "above": bytes(above),
        "scratch": scratch,
        "cell": bytes(cell),
        "fstp_snip": bytes(snippet),
        "fnstsw_snip": bytes(bytearray(FNSTSW) + b"\x00" * (16 - len(FNSTSW))),
        "status": status,
        "st0": st0,
        "esp": esp,
    }


OBSERVABLES = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "below", "above",
               "scratch", "cell", "fstp_snip", "fnstsw_snip", "status", "st0", "esp")

MUTATIONS = ("slot_keeps_argument", "slot_is_zero", "slot_is_negated",
             "slot_is_inverted", "store_at_return_word", "store_at_caller_word",
             "st0_is_argument", "st0_is_zero", "no_final_fld", "fstp_not_popping",
             "eax_is_result_bits", "ecx_is_zero", "ebx_is_zero", "edx_is_zero",
             "esi_not_kept", "edi_not_kept", "ebp_not_kept", "saved_ebp_missing",
             "below_written", "above_caller_written", "heap_written",
             "esp_off_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "scratch", "cell", "fstp_snip", "fnstsw_snip"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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


if __name__ == "__main__":
    main()