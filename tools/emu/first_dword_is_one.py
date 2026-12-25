# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005a4ee0 of game.exe 1.14d, the fifteen-byte predicate that answers 1
only for a non-null pointer whose first dword is 1, against a model written
from its disassembly.

Run: cd tools/emu && .venv/bin/python first_dword_is_one.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005a4ee0

`FUN_005a4ee0` (`0x5a4ee0..0x5a4eef`, 15 bytes, Disasm 0x5a4ee0..0x5a4f10 on
2026-12-22):

    005a4ee0  TEST ECX,ECX                ; 85 c9
    005a4ee2  JZ 0x005a4eec               ; 74 08
    005a4ee4  MOV EAX,dword ptr [ECX]     ; 8b 01
    005a4ee6  CMP EAX,0x1                 ; 83 f8 01
    005a4ee9  JNZ 0x005a4eec              ; 75 01
    005a4eeb  RET                         ; c3
    005a4eec  XOR EAX,EAX                 ; 33 c0
    005a4eee  RET                         ; c3

then one `cc` up to 0x5a4ef0 where the next function starts. The answer is 1
when ECX is non-null and points at a dword equal to 1 — EAX becomes that word
through the load — and 0 otherwise, null or any other first word.

XrefsTo (2026-12-22) lists one site: 0x57ec5d in FUN_0057ec10, the To-hit roll
(combat.md's "To hit — FUN_0057ec10 → FUN_0057d9b0"; its names.tsv neighbours
attack_roll_zero_extra and unit_hit_request describe it as such). Disassembled
at 0x57ec10..0x57ecd0 on 2026-12-22, that roll takes both of its units' first
words through a "must be 0 or 1" test and then, when the second unit's word
reads as 1, calls this predicate on it with ECX set to that unit; the word can
only be 1 there, so the call answers 1 into the TEST/JNZ that continues into
the reach check at 0x57ec7e.

The observables of a case: EAX after the return (1 for the one-word path since
the load carries it, 0 otherwise), the other registers (the function writes
nothing but EAX and leaves ECX as it found it), the four bytes of the object's
first word (never written), the four bytes at the entry `ESP` (the caller's
return word, untouched), a heap buffer nothing may touch, and the `ESP` and
`EIP` the function returns to. The fixed cases cover the one-word path, the
other-word path and the null pointer with distinct incoming registers; random
cases add colliding values and edge words.

`--mutation-check` plants one defect at a time in the model: the answers
(`one_path_returns_zero`, `zero_path_returns_one`, `null_returns_one`,
`final_eax_is_zero`), the registers it leaves (`ecx_not_kept`, `ebx_is_zero`,
`edx_is_zero`, `esi_is_zero`, `edi_is_zero`, `ebp_is_zero_final`), what the
object and heap hold afterwards (`object_written`, `heap_written`) and the
stack (`entry_word_missing`, `esp_off_by_four`).

`d2d` has no counterpart of this predicate (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x5A4EE0
NAME = "first_dword_is_one"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("85c974088b0183f8017501c333c0c3")
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes only the return word
ESP_AFTER_RET = ENTRY_ESP + 4      # the plain RET pops the caller's word
OBJECT = emu.HEAP                  # emu.alloc hands out the heap from its start
SCRATCH_AREA = OBJECT + 16
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator; each case seeds an object word (or none, the null case),
    refills the sentinel and calls the predicate with ECX at the object."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.mutation = mutation

    def run(self, case):
        """Set the state, call the function with no stack arguments, and return
        what it did and left behind."""
        (word_in, eax_in, ebx_in, edx_in, esi_in, edi_in, ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        pointer = 0 if word_in is None else OBJECT
        machine.mu.mem_write(OBJECT, b"\0" * 16)
        if word_in is not None:
            machine.w32(OBJECT, word_in)
        machine.mu.mem_write(SCRATCH_AREA, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, ecx=pointer,
                     regs={"eax": eax_in, "ebx": ebx_in, "edx": edx_in,
                           "esi": esi_in, "edi": edi_in, "ebp": ebp_in},
                     limit=CALL_LIMIT)
        return {
            "object": bytes(machine.read(OBJECT, 4)),
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "scratch": bytes(machine.read(SCRATCH_AREA, SCRATCH)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """The one-word, other-word and null paths with distinct incoming
    registers, so each answer differs under at least one mutant."""
    cases = [
        (1, 0x11000002, 0x12000003, 0x61000004, 0x41000005, 0x0B000006,
         0x13000007, 0),                       # the one-word path
        (0x7FFFFFFF, 0x0C000008, 0x22000009, 0x6200000A, 0x4200000B,
         0x1400000C, 0xFFFFFFFF, 1),           # another word
        (None, 0x1500000D, 0x2300000E, 0x6300000F, 0x43000010, 0x16000011,
         0x80000000, 2),                       # the null pointer
        (2, 0x0D000012, 0x24000013, 0x64000014, 0x44000015, 0x17000016,
         0x7FFE0017, 3),                       # the word two
        (0, 0x25000018, 0x65000019, 0x4500001A, 0x2600001B, 0x7FFFFFFF,
         0x5400001C, 4),                       # the word zero
    ]
    return cases


def random_case(rng):
    """A random object word on one of the three paths and random incoming
    registers; once out of six times an edge value."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    kind = rng.randrange(3)
    if kind == 0:
        word = None
    elif kind == 1:
        word = 1
    else:
        word = rng.choice((0, 2, 0x7FFFFFFF)) if rng.randrange(3) == 0 else rng.getrandbits(32)
    return (word, reg(), reg(), reg(), reg(), reg(), reg(), rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: one for a non-null pointer at the word 1, zero otherwise."""
    (word_in, eax_in, ebx_in, edx_in, esi_in, edi_in, ebp_in, seed) = case
    if word_in is None:
        answer = 0
        if mutation == "null_returns_one":
            answer = 1
    elif word_in == 1:
        answer = 1
        if mutation == "one_path_returns_zero":
            answer = 0
    else:
        answer = 0
        if mutation == "zero_path_returns_one":
            answer = 1
    eax = answer
    if mutation == "final_eax_is_zero":
        eax = 0
    ecx = 0 if word_in is None else OBJECT
    if mutation == "ecx_not_kept":
        ecx = 0
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    edx = 0 if mutation == "edx_is_zero" else edx_in
    esi = 0 if mutation == "esi_is_zero" else esi_in
    edi = 0 if mutation == "edi_is_zero" else edi_in
    ebp = 0 if mutation == "ebp_is_zero_final" else ebp_in
    object_word = dword(word_in) if word_in is not None else b"\x00\x00\x00\x00"
    if mutation == "object_written":
        object_word = dword((word_in or 0) ^ 1 if word_in is None else word_in ^ 1)
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    stack = dword(emu.RET_MAGIC)
    if mutation == "entry_word_missing":
        stack = b""
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    return {
        "object": object_word,
        "stack": stack,
        "scratch": scratch,
        "eax": eax,
        "ebx": ebx,
        "ecx": ecx,
        "edx": edx,
        "esi": esi,
        "edi": edi,
        "ebp": ebp,
        "esp": esp,
    }


OBSERVABLES = ("object", "stack", "scratch", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("one_path_returns_zero", "zero_path_returns_one", "null_returns_one",
             "final_eax_is_zero", "ecx_not_kept", "ebx_is_zero", "edx_is_zero",
             "esi_is_zero", "edi_is_zero", "ebp_is_zero_final",
             "object_written", "entry_word_missing", "esp_off_by_four",
             "heap_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("stack", "scratch", "object"):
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