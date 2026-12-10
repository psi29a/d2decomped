# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0060b1a0 of game.exe 1.14d, a wrap-around counter that advances an
accumulator by a scaled quotient, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python wrap_counter_advance.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060b1a0

`FUN_0060b1a0` is 37 bytes. `DumpBytes 0x60b1a0 0x60b1c5 37` on 2026-12-10:

    0060b1a0: 55 8b ec 8b 41 0c 03 45 08 8b d0 83 e2 1f 89 51 0c 99 83 e2 1f 03
    0060b1b0: c2 c1 f8 05 03 c0 03 c0 01 41 04 5d c2 04 00

    0060b1a0  PUSH EBP
    0060b1a1  MOV EBP,ESP
    0060b1a3  MOV EAX,dword ptr [ECX + 0xc]
    0060b1a6  ADD EAX,dword ptr [EBP + 0x8]
    0060b1a9  MOV EDX,EAX
    0060b1ab  AND EDX,0x1f
    0060b1ae  MOV dword ptr [ECX + 0xc],EDX
    0060b1b1  CDQ
    0060b1b2  AND EDX,0x1f
    0060b1b5  ADD EAX,EDX
    0060b1b7  SAR EAX,0x5
    0060b1ba  ADD EAX,EAX
    0060b1bc  ADD EAX,EAX
    0060b1be  ADD dword ptr [ECX + 0x4],EAX
    0060b1c1  POP EBP
    0060b1c2  RET 0x4

So fastcall: `ECX` an object and one stack word. With `c` the sum of the dword
at `+0xc` and that word, the low five bits of `c` go back to `+0xc`, `CDQ`
masks the sign of `c` down to 0 or 31, that is added to `c`, the result is
shifted right by five (`SAR`, so the sign carries) and doubled twice, and the
product is added to the dword at `+0x4`. The `+31` on a negative `c` turns the
arithmetic shift into a truncating divide by 32, so `+0x4` gains
`4 * trunc(c / 32)` while `+0xc` keeps `c` modulo 32 in its low five bits.
`EAX` leaves holding that product and `EDX` the 0 or 31; neither is put back.
No callee, no import and no reference: `XrefsTo 0x60b1a0` on 2026-12-10 lists
nothing, so the oracle runs the original code.

Observables: the 0x20 bytes of the object, the registers at the return and the
stack windows under and above the entry `ESP`. `--mutation-check` plants one
defect at a time in the model: the arithmetic (`mask_is_sixteen`,
`counter_not_stored`, `counter_offset_wrong`, `sign_correction_dropped`,
`sign_correction_is_one`, `shift_is_left`, `scale_is_two`, `scale_dropped`,
`accumulator_offset_wrong`, `accumulator_set_not_added`), the registers
(`eax_is_zero`, `edx_is_zero`, `ecx_clobbered`, `esi_clobbered`,
`edi_clobbered`, `ebx_clobbered`, `ebp_not_restored`), the memory
(`object_window_written`, `below_written`, `above_written`, `saved_ebp_missing`)
and an `ESP` off by four or by eight.

`d2d` has no counterpart of this step (not compared).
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
FUNC = 0x0060B1A0
NAME = "wrap_counter_advance"
COUNTER = 0x0C                             # the wrapping counter
ACCUMULATOR = 0x04                         # the dword it advances
MASK = 0x1F                                # five bits
CORRECTION = 0x1F                          # what CDQ and the mask leave on a hit
SHIFT = 5
SCALE = 4
OBJECT = emu.HEAP + 0x9000                 # the object ECX names
OBJECT_WINDOW = 0x20
STOCK = ((FUNC, "558bec8b410c0345088bd083e21f89510c9983e21f03c2c1f80503c003c0"
                 "0141045dc20400", "body"),)
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                    # one stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 8              # the return word, then RET 0x4
INITIAL = 0x11220000                       # what the accumulator holds
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the thunk is entered with, one distinct value each so a
    dropped one shows."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": OBJECT,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def object_of(seed, counter, delta):
    """The 0x20 bytes of the object as they go in."""
    block = bytearray(pattern(OBJECT_WINDOW, seed))
    block[ACCUMULATOR:ACCUMULATOR + 4] = dword(INITIAL + (seed & 0xFFFF))
    block[COUNTER:COUNTER + 4] = dword(counter)
    return bytes(block)


def sum_of(counter, delta):
    """The value c the two dwords add up to."""
    return (counter + delta) & M32


def signed_of(value):
    """A 32-bit value as a Python int, so a shift right carries the sign."""
    return value - (1 << 32) if value >> 31 else value


def step(seed, counter, delta, mutation):
    """(new counter, new accumulator, EAX, EDX) for one call."""
    block = object_of(seed, counter, delta)
    at = 0x08 if mutation == "counter_offset_wrong" else COUNTER
    old = int.from_bytes(block[at:at + 4], "little")
    acc = int.from_bytes(block[ACCUMULATOR:ACCUMULATOR + 4], "little")
    c = sum_of(old, delta)
    width = 0x0F if mutation == "mask_is_sixteen" else MASK
    if mutation == "counter_not_stored":
        new_counter = old
    else:
        new_counter = c & width
    if mutation == "sign_correction_dropped":
        correction = 0
    elif mutation == "sign_correction_is_one":
        correction = 1
    else:
        correction = CORRECTION if c >> 31 else 0
    value = (c + correction) & M32
    if mutation == "shift_is_left":
        quotient = signed_of(value) << SHIFT
    else:
        quotient = signed_of(value) >> SHIFT
    quotient &= M32
    if mutation == "scale_is_two":
        product = (quotient * 2) & M32
    elif mutation == "scale_dropped":
        product = quotient
    else:
        product = (quotient * SCALE) & M32
    new_acc = acc if mutation == "accumulator_set_not_added" else (acc + product) & M32
    eax = 0 if mutation == "eax_is_zero" else product
    edx = 0 if mutation == "edx_is_zero" else correction
    return new_counter, new_acc, eax, edx


def object_after(seed, counter, delta, mutation):
    """The 0x20 bytes of the object after the run."""
    if mutation == "object_window_written":
        return pattern(OBJECT_WINDOW, seed)
    (new_counter, new_acc, _, _) = step(seed, counter, delta, mutation)
    block = bytearray(object_of(seed, counter, delta))
    at = 0x08 if mutation == "accumulator_offset_wrong" else ACCUMULATOR
    block[at:at + 4] = dword(new_acc)
    at = 0x08 if mutation == "counter_offset_wrong" else COUNTER
    block[at:at + 4] = dword(new_counter)
    return bytes(block)


def fixed_cases():
    """(seed, counter, delta): five entry states, two of them a negative sum."""
    return ((0, 0, 0), (1, MASK, 1), (2, M32, 1), (3, 0, M32 - 0x1F),
            (4, 5, 0x80000000))


def random_case(rng):
    """A seed, a counter and a delta of their own."""
    return (rng.getrandbits(24), rng.getrandbits(32), rng.getrandbits(32))


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    keep the sum modulo 32 in the counter and add a scaled quotient to the
    accumulator."""
    (seed, counter, delta) = case
    incoming = incoming_of(seed)
    registers = {name: incoming[name] for name in REGISTERS}
    (_, _, eax, edx) = step(seed, counter, delta, mutation)
    registers["eax"] = eax
    registers["edx"] = edx
    if mutation == "ecx_clobbered":
        registers["ecx"] = 0
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[28:32] = dword(incoming["ebp"])
    if mutation == "saved_ebp_missing":
        below[28:32] = pattern(STACK_WINDOW, seed)[28:32]
    below = bytes(below)
    above = dword(emu.RET_MAGIC) + dword(delta) + pattern(STACK_WINDOW, seed)[8:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 4
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP
    return {"object": object_after(seed, counter, delta, mutation), "esp": esp,
            "below": below, "above": above, **registers}


OBSERVABLES = ("object", "esp", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("mask_is_sixteen", "counter_not_stored", "counter_offset_wrong",
             "sign_correction_dropped", "sign_correction_is_one", "shift_is_left",
             "scale_is_two", "scale_dropped", "accumulator_offset_wrong",
             "accumulator_set_not_added", "eax_is_zero", "edx_is_zero",
             "ecx_clobbered", "esi_clobbered", "edi_clobbered", "ebx_clobbered",
             "ebp_not_restored", "object_window_written", "below_written",
             "above_written", "saved_ebp_missing", "esp_off_by_four",
             "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "object"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case refills the object and the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")

    def run(self, case):
        """(seed, counter, delta): run the thunk and read back what it left."""
        (seed, counter, delta) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        mu.mem_write(OBJECT, object_of(seed, counter, delta))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, delta, ecx=OBJECT, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"object": bytes(mu.mem_read(OBJECT, OBJECT_WINDOW)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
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