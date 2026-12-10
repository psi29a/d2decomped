# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006814e0 of game.exe 1.14d, a two-coordinate spread metric against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python min_plus_twice_max.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006814e0

`FUN_006814e0` is 37 bytes. `DumpBytes 0x6814e0 0x681506 37` on 2026-12-10:

    006814e0: 55 8b ec 2b 45 08 79 02 f7 d8 2b 4d 0c 79 02 f7 d9 3b c1 8b d0 7c
    006814f0: 07 8b d1 8d 04 42 7f 03 8d 04 4a 5d c2 08 00 cc

    006814e0  PUSH EBP
    006814e1  MOV EBP,ESP
    006814e3  SUB EAX,dword ptr [EBP + 0x8]
    006814e6  JNS 0x006814ea
    006814e8  NEG EAX
    006814ea  SUB ECX,dword ptr [EBP + 0xc]
    006814ed  JNS 0x006814f1
    006814ef  NEG ECX
    006814f1  CMP EAX,ECX
    006814f3  MOV EDX,EAX
    006814f5  JL 0x006814fe
    006814f7  MOV EDX,ECX
    006814f9  LEA EAX,[EDX + EAX*0x2]
    006814fc  JG 0x00681501
    006814fe  LEA EAX,[EDX + ECX*0x2]
    00681501  POP EBP
    00681502  RET 0x8

So a cdecl function of two stack words, with `EAX` and `ECX` carrying the two
coordinates. Each is reduced against its own word (`SUB` then `NEG` on a negative
result, so an absolute difference), the two are compared as signed values and
`EDX` keeps the smaller. `LEA EAX,[EDX + EAX*0x2]` and `LEA EAX,[EDX + ECX*0x2]`
then build the same quantity on both arms: the smaller plus twice the larger.
The `JG` at `0x6814fc` reads the flags of the `CMP` at `0x6814f1` (`MOV` and
`LEA` leave them alone) and only re-runs the second `LEA` when the two
differences are equal, which gives the same value, so the equal case is
unobservable. `ECX` keeps its reduced value to the return.

No callee, no import and no reference: `XrefsTo 0x6814e0` on 2026-12-10 lists
nothing, so the oracle runs the original code. The neighbourhood is the A* and
dungeon code (drlg.md reads `FUN_00681540`, `pathfinder_turn_row`, for the turn
rows).

Observables: the registers at the return, a 0x20 byte guard window that nothing
may write, and the stack windows under and above the entry `ESP`.
`--mutation-check` plants one defect at a time in the model: the reduction
(`abs_dropped`, `first_abs_from_ecx`, `second_abs_from_eax`), the words
(`first_arg_offset_wrong`, `second_arg_offset_wrong`), the comparison
(`compare_swapped`, `max_plus_twice_min`), the result (`scale_is_thrice`,
`scale_is_one`, `edx_is_first`, `edx_is_zero`, `eax_is_incoming`,
`ecx_is_incoming`), the registers (`esi_clobbered`, `edi_clobbered`,
`ebx_clobbered`, `ebp_not_restored`), the memory (`guard_window_written`,
`below_written`, `above_written`, `saved_ebp_missing`) and an `ESP` off by four
or by eight.

`d2d` has no counterpart of this metric (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006814E0
NAME = "min_plus_twice_max"
GUARD = emu.HEAP + 0x21000                 # a window nothing may write
GUARD_WINDOW = 0x20
STOCK = ((FUNC, "558bec2b45087902f7d82b4d0c7902f7d93bc18bd07c078bd18d04427f03"
                 "8d044a5dc20800", "body"),)
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                   # two stack words on entry
ESP_AFTER_RET = ENTRY_ESP + 12             # the return word, then RET 0x8
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def signed_of(value):
    """A 32-bit value as a Python int, so a comparison carries the sign."""
    return value - (1 << 32) if value >> 31 else value


def incoming_of(seed, case):
    """The registers the thunk is entered with, one distinct value each so a
    dropped one shows."""
    (eax_in, ecx_in) = case[1:3]
    low = seed & 0xFFFF
    return {"eax": eax_in, "ebx": 0x2B000000 + low, "ecx": ecx_in,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def span_of(value, word, mutation):
    """One coordinate reduced against its stack word: SUB then NEG on a negative
    result."""
    difference = (value - word) & M32
    if mutation == "abs_dropped":
        return difference
    if signed_of(difference) < 0:
        return (-difference) & M32
    return difference


def spans_of(seed, case, mutation):
    """(d1, d2), the two coordinates each reduced against its own stack word."""
    (_, first, second) = case[2:]
    incoming = incoming_of(seed, case)
    if mutation == "first_arg_offset_wrong":
        first = second
    if mutation == "second_arg_offset_wrong":
        second = first
    value_one = incoming["eax"]
    value_two = incoming["ecx"]
    if mutation == "first_abs_from_ecx":
        value_one = value_two
    if mutation == "second_abs_from_eax":
        value_two = value_one
    return (span_of(value_one, first, mutation), span_of(value_two, second, mutation))


def fixed_cases():
    """(seed, EAX in, ECX in, first word, second word): five entry states."""
    return ((0, 0x10, 0x20, 0x4, 0x8), (1, 0x8, 0x20, 0x10, 0x8),
            (2, 0, 0, 0, 0), (3, 0x80000000, 0x100, 0, 0x80000000),
            (4, 5, 0xFFFFFFFB, 0xFFFFFFFA, 0))


def random_case(rng):
    """A seed and four words of its own."""
    return (rng.getrandbits(24), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32))


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    reduce each coordinate against its word, keep the smaller in EDX and return
    the smaller plus twice the larger."""
    (seed,) = case[:1]
    incoming = incoming_of(seed, case)
    registers = {name: incoming[name] for name in REGISTERS}
    (first, second) = spans_of(seed, case, mutation)
    one, two = signed_of(first), signed_of(second)
    if mutation == "compare_swapped":
        one, two = two, one
    low, high = (first, second) if one < two else (second, first)
    if mutation == "edx_is_first":
        registers["edx"] = first
    elif mutation == "edx_is_zero":
        registers["edx"] = 0
    else:
        registers["edx"] = low
    if mutation == "ecx_is_incoming":
        registers["ecx"] = incoming["ecx"]
    else:
        registers["ecx"] = second
    if mutation == "eax_is_incoming":
        registers["eax"] = incoming["eax"]
    elif mutation == "scale_is_thrice":
        registers["eax"] = (low + 3 * high) & M32
    elif mutation == "scale_is_one":
        registers["eax"] = (low + high) & M32
    elif mutation == "max_plus_twice_min":
        registers["eax"] = (high + 2 * low) & M32
    else:
        registers["eax"] = (low + 2 * high) & M32
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0
    return finish(seed, case, mutation, registers)


def finish(seed, case, mutation, registers):
    """The memory and the ESP for one modelled run."""
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[28:32] = dword(incoming_of(seed, case)["ebp"])
    if mutation == "saved_ebp_missing":
        below[28:32] = pattern(STACK_WINDOW, seed)[28:32]
    below = bytes(below)
    above = (dword(emu.RET_MAGIC) + dword(case[3]) + dword(case[4])
             + pattern(STACK_WINDOW, seed)[12:])
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    guard = pattern(GUARD_WINDOW, seed)
    if mutation == "guard_window_written":
        guard = pattern(GUARD_WINDOW, seed)[:16] + dword(0) + guard[20:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 8
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP + 4
    return {"esp": esp, "guard": guard, "below": below, "above": above, **registers}


OBSERVABLES = ("esp", "guard", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("abs_dropped", "first_abs_from_ecx", "second_abs_from_eax",
             "first_arg_offset_wrong", "second_arg_offset_wrong", "compare_swapped",
             "max_plus_twice_min", "scale_is_thrice", "scale_is_one", "edx_is_first",
             "edx_is_zero", "eax_is_incoming", "ecx_is_incoming", "esi_clobbered",
             "edi_clobbered", "ebx_clobbered", "ebp_not_restored",
             "guard_window_written", "below_written", "above_written",
             "saved_ebp_missing", "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "guard"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case refills the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")

    def run(self, case):
        """(seed, EAX in, ECX in, first word, second word): run the thunk and
        read back what it left."""
        (seed, eax_in, ecx_in, first, second) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed, case)
        mu.mem_write(GUARD, pattern(GUARD_WINDOW, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, first, second, limit=CALL_LIMIT, regs=incoming)
        result = {"esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "guard": bytes(mu.mem_read(GUARD, GUARD_WINDOW)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                      "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} {key}: "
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())