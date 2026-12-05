# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00422570 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sbig_cmp_digit_dword.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00422570

`FUN_00422570` weighs a dword against the digits a number has left: the number
arrives in `ESI`, the dword on the stack, `RET 4` (`0x422570..0x4225b5`, 69
bytes). A number keeps its entry count at `+0`, its used count at `+4`, its
dword buffer at `+8`, its grow step at `+0xc` and its first digit's index at
`+0x10` (source-sbig.md, source-sbig-arrays.md):

    PUSH EBP ; MOV EBP,ESP
    MOV ECX,ESI ; CALL 0x00422140        ; the normaliser, a plain RET
    MOV ECX,[ESI + 0x4] ; MOV EAX,[ESI + 0x10]
    MOV EDX,ECX ; SUB EDX,EAX            ; used count minus the first index
    CMP EDX,0x1 ; JBE 0x00422592
    MOV EAX,0x1 ; POP EBP ; RET 0x4      ; more than one digit left: 1
    0x00422592 CMP EAX,ECX ; JNC 0x004225af
    MOV ECX,[ESI + 0x8] ; MOV EAX,[ECX + EAX * 4]   ; that digit
    TEST EAX,EAX ; JZ 0x004225af
    CMP dword ptr [EBP + 0x8],EAX ; SBB EAX,EAX ; AND EAX,0x2 ; ADD EAX,-1
    POP EBP ; RET 0x4                    ; 1 below the digit, -1 at it or above
    0x004225af XOR EAX,EAX ; POP EBP ; RET 0x4

So the answer is 1 while the used count minus the first index is above 1, 0 when
that difference is 0 or when the digit at the first index is 0, and otherwise 1
or 0xffffffff by the unsigned comparison of the stack dword with that digit
(`SBB`/`AND`/`ADD` turn the borrow of `CMP dword ptr [EBP + 0x8],EAX` into
exactly those two values). The digit is read only when the difference is 0 or 1
and the first index is below the used count, which pins it to `used - 1`.

`FUN_00422140` (the normaliser `sbig_is_zero_fast` calls, source-sbig-api.md) is
hooked and answers a fresh random value per case; that answer is dead here,
nothing reads EAX between the call at 0x422575 and the reload at 0x42257d, and
the number block stays as the caller left it. One caller, `FUN_00423600` at
0x4236d7, which pushes 0 and tests the answer against 0 (XrefsTo 2026-12-05).

The observables of a case are the hook event (the ECX the normaliser receives),
EAX, ESP, the four saved registers, the whole number block and the whole buffer
block with its guard behind it: the function writes nothing, and the hooked
normaliser does not reallocate, so both blocks keep their bytes. The fixed cases
take both sides of the three tests (the difference against 1, the first index
against the used count, the digit against 0, the dword against the digit), the
difference wrapping to 1 and to 2, the digit 0, the dword 0, 0x7fffffff,
0x80000000 and 0xffffffff, and the last index of the buffer. `--mutation-check`
plants one defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x422570
NORMALISE = 0x422140          # the normaliser, plain RET
COUNT, USED, BUFFER, STEP, FIRST = 0x0, 0x4, 0x8, 0xC, 0x10
NUMBER_BLOCK = 0x14           # the five fields +0..+0x13, then 0xc bytes of sentinel
BUFFER_DWORDS = 0x40
GUARD = 0x100                 # bytes behind each block that nothing may touch
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def as_signed(v):
    """The signed reading of a dword, used by the signed-comparison decoy."""
    return v - (1 << 32) if v >= (1 << 31) else v


def number_bytes(entries, used, buffer, step, first, seed):
    """The number block the rig writes: the five fields over a pattern."""
    block = bytearray(pattern(NUMBER_BLOCK + GUARD, seed & 0x7F))
    for offset, value in ((COUNT, entries), (USED, used), (BUFFER, buffer),
                          (STEP, step), (FIRST, first)):
        block[offset:offset + 4] = value.to_bytes(4, "little")
    return bytes(block)


def buffer_bytes(digits, seed):
    """The case digits, then a pattern with no zero byte, then the guard."""
    head = b"".join(d.to_bytes(4, "little") for d in digits)
    tail = pattern(BUFFER_DWORDS * 4 - len(head), (seed * 7 + 3) & 0x7F)
    return head + tail + pattern(GUARD, (seed * 5 + 1) & 0x7F)


class Rig:
    """One emulator with the normaliser hooked; each case refills the number and
    the buffer and re-rolls the answer."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        machine = self.machine
        self.numbers = [machine.alloc(NUMBER_BLOCK + GUARD) for _ in range(2)]
        self.buffers = [machine.alloc(BUFFER_DWORDS * 4 + GUARD) for _ in range(2)]
        machine.hook(NORMALISE, self.normalise, 0)

    def normalise(self, machine):
        self.events.append(("normalise", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.answers["normalise"]

    def run(self, number, buffer, digits, used, entries, step, first, value,
            entry_eax, entry_ebx, entry_edi, entry_ebp, seed):
        """Call FUN_00422570; return what it did and left behind."""
        machine = self.machine
        mu = machine.mu
        self.events = []
        self.answers = {"normalise": self.rng.getrandbits(32)}
        mu.mem_write(number, number_bytes(entries, used, buffer, step, first, seed))
        mu.mem_write(buffer, buffer_bytes(digits, seed))
        machine.call(FUNC, value, limit=CALL_LIMIT,
                     regs={"eax": entry_eax, "ebx": entry_ebx, "esi": number,
                           "edi": entry_edi, "ebp": entry_ebp})
        return {
            "events": tuple(self.events),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "saved": (mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EBX),
                      mu.reg_read(UC_X86_REG_EDI)),
            "number": bytes(machine.read(number, NUMBER_BLOCK + GUARD)),
            "buffer": bytes(machine.read(buffer, BUFFER_DWORDS * 4 + GUARD)),
        }


def fixed_cases(numbers, buffers):
    """(number, buffer, digits, used, entries, step, first, value, eax, ebx,
    edi, ebp, seed): both sides of each test, the difference wrapping to 1
    and to 2, the digit 0, the dword at both ends of the unsigned range, and the
    last index of the buffer.  ESI carries the number in and out."""
    a, b = numbers
    x, y = buffers
    last = tuple(((i * 13 + 5) & MASK) | 1 for i in range(BUFFER_DWORDS))
    return [
        (a, x, (0,), 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),          # every field 0
        (a, x, (0, 1, 2, 3, 4), 5, 8, 4, 0, 0, 1, 2, 3, 4, 1),  # difference 5
        (a, x, (7, 8), 2, 0, 0, 0, 0xFFFFFFFF, 0, 0, 0, 2, 2),   # difference 2
        (a, x, (2,), 2, 2, 0, 1, 0, 0xDEADBEEF, 1, 1, 3, 3),     # below the digit
        (a, x, (2,), 2, 2, 0, 1, 2, 1, 1, 1, 4, 4),              # at the digit
        (a, x, (2,), 2, 2, 0, 1, 3, 0, 0, 0, 5, 5),              # above the digit
        (a, x, (0,), 1, 1, 0, 0, 0xFFFFFFFF, 0, 0, 0, 6, 6),     # the digit is 0
        (a, x, (0x80000000,), 1, 1, 0, 0, 0, 0, 0, 0, 7, 7),     # 0 below it
        (a, x, (0x80000000,), 1, 1, 0, 0, 0x80000000, 0, 0, 0, 8, 8),
        (a, x, (0x7FFFFFFF,), 1, 1, 0, 0, 0x80000000, 0, 0, 0, 9, 9),
        (a, x, (0xFFFFFFFF,), 1, 1, 0, 0, 0xFFFFFFFF, 0, 0, 0, 10, 10),
        (a, x, (), 0, 0, 0, 0xFFFFFFFF, 0, 0, 0, 0, 11, 11),     # wraps to 1
        (a, x, (), 0, 0, 0, 0xFFFFFFFE, 0, 0, 0, 0, 12, 12),     # wraps to 2
        (a, x, (5,), 0xFFFFFFFF, 0xFFFFFFFF, 0, 0xFFFFFFFF, 0, 0, 0, 0, 13, 13),
        (a, x, (1, 2, 3), 3, 8, 0, 3, 0, 0, 0, 0, 17, 17),       # index == used
        (a, x, (5,), 5, 0, 0, 0x80000000, 0, 0, 0, 0, 14, 14),   # wraps above 1
        (b, y, (0, 0, 0), 3, 0, 0, 2, 0, 0, 0, 0, 15, 15),       # a 0 digit up top
        (b, y, last, BUFFER_DWORDS, 0x80, 0x10, BUFFER_DWORDS - 1, 0,
         0x1234, 0x5678, 0xDEF0, 0x11, 16),                      # last index
    ]


def random_case(rng, numbers, buffers):
    digits = tuple(rng.choice([0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                               rng.getrandbits(32)])
                   for _ in range(rng.randint(0, 4)))
    used = rng.choice([0, 1, 2, 3, 0x20, BUFFER_DWORDS, rng.getrandbits(6)])
    first = rng.choice([0, 1, (used - 1) & MASK, used, (used + 1) & MASK,
                        0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.getrandbits(32)])
    return (rng.choice(numbers), rng.choice(buffers), digits, used,
            rng.choice([0, 1, rng.getrandbits(9), 0xFFFFFFFF]),
            rng.choice([0, 1, 4, rng.getrandbits(8)]), first,
            rng.choice([0, 1, 2, rng.getrandbits(32)]),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(8))


def model(case, answers, mutation=None):
    """What FUN_00422570 should do, from the disassembly only.  The expected
    values are built from the case and the hook answer, never from the hook log."""
    (number, buffer, digits, used, entries, step, first, value, entry_eax,
     entry_ebx, entry_edi, entry_ebp, seed) = case
    events = []
    if mutation != "normalise_event_dropped":
        events.append(("normalise",
                       0 if mutation == "normalise_ecx_is_zero" else number))
    # the normaliser answers a random value in EAX and nothing reads it
    left = (used - first) & MASK                    # MOV EDX,ECX ; SUB EDX,EAX
    if mutation == "left_from_entries":
        left = (entries - first) & MASK            # bug: +0 instead of +4
    elif mutation == "left_swapped":
        left = (first - used) & MASK               # bug: the other direction
    many = left > 1                                # CMP EDX,0x1 ; JBE 0x422592
    if mutation == "many_test_inverted":
        many = not many                            # bug: the JBE the other way
    elif mutation == "many_test_at_least_one":
        many = left >= 1                           # bug: 0x1 becomes 0
    compare = None
    digit = 0
    if many:
        returned = 1
    else:
        empty = first >= used                      # CMP EAX,ECX ; JNC 0x4225af
        if mutation == "empty_test_inverted":
            empty = not empty
        elif mutation == "empty_test_uses_entries":
            empty = first >= entries               # bug: +0 instead of +4
        if empty:
            returned = 0
        else:
            index = first                          # MOV EAX,[ECX + EAX * 4]
            if mutation == "digit_index_plus_one":
                index = (first + 1) & MASK
            elif mutation == "digit_index_from_used":
                index = used
            offset = index * 4
            if mutation == "digit_from_entries":
                digit = entries
            else:
                block = bytearray(buffer_bytes(digits, seed))
                digit = (struct.unpack_from("<I", block, offset)[0]
                         if offset + 4 <= len(block) else 0)
            returned = 0 if digit == 0 else (1 if value < digit else MASK)
            compare = digit != 0 and value < digit
    if mutation == "compare_inverted" and compare is not None:
        returned = MASK if compare else 1
    elif mutation == "compare_le" and compare is not None:
        returned = 1 if value <= digit else MASK   # bug: <= instead of <
    elif mutation == "compare_signed" and compare is not None:
        returned = 1 if as_signed(value) < as_signed(digit) else MASK
    elif mutation == "minus_one_is_zero" and compare is not None and not compare:
        returned = 0
    elif mutation == "returns_normalise_answer":
        returned = answers["normalise"]            # bug: the dead EAX is kept
    elif mutation == "returns_zero":
        returned = 0
    elif mutation == "returns_digit":
        returned = digit
    elif mutation == "returns_value":
        returned = value
    block = bytearray(number_bytes(entries, used, buffer, step, first, seed))
    if mutation == "number_zeroed":
        block[:] = b"\0" * len(block)              # bug: claims the fields moved
    elif mutation == "writes_past_fields":
        block[NUMBER_BLOCK:NUMBER_BLOCK + 4] = b"\0\0\0\0"
    elif mutation == "used_store_dropped":
        block[USED:USED + 4] = b"\0\0\0\0"
    buf = bytearray(buffer_bytes(digits, seed))
    if mutation == "buffer_zeroed":
        buf[:] = b"\0" * len(buf)
    saved = (number, entry_ebx, entry_edi)      # ESI carries the number in and out
    if mutation == "esi_not_saved":
        saved = (0, entry_ebx, entry_edi)
    elif mutation == "ebx_not_saved":
        saved = (number, 0, entry_edi)
    elif mutation == "edi_not_saved":
        saved = (number, entry_ebx, 0)
    ebp = entry_ebp
    if mutation == "ebp_not_restored":
        ebp = 0
    return {
        "events": tuple(events),
        "returned": returned,
        "esp": SP_INIT - (4 if mutation == "frame_not_popped" else 0),
        "ebp": ebp,
        "saved": saved,
        "number": bytes(block),
        "buffer": bytes(buf),
    }


MUTATIONS = (
    "normalise_event_dropped", "normalise_ecx_is_zero", "left_from_entries",
    "left_swapped", "many_test_inverted", "many_test_at_least_one",
    "empty_test_inverted", "empty_test_uses_entries", "digit_index_plus_one",
    "digit_index_from_used", "digit_from_entries", "compare_inverted",
    "compare_le", "compare_signed", "minus_one_is_zero",
    "returns_normalise_answer", "returns_zero", "returns_digit", "returns_value",
    "number_zeroed", "writes_past_fields", "used_store_dropped", "buffer_zeroed",
    "esi_not_saved", "ebx_not_saved", "edi_not_saved", "ebp_not_restored",
    "frame_not_popped",
)

OBSERVABLES = ("events", "returned", "esp", "ebp", "saved", "number", "buffer")


def describe(key, got, want):
    if key in ("number", "buffer"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases(rig.numbers, rig.buffers)
    while len(cases) < count:
        cases.append(random_case(rng, rig.numbers, rig.buffers))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, rig.answers, mutation)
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
    parser.add_argument("--count", type=int, default=1000)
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
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sbig_cmp_digit_dword")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
