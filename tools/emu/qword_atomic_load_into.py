# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004107d0 of game.exe 1.14d, the atomic qword load into an out slot,
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python qword_atomic_load_into.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004107d0

`FUN_004107d0` is 20 bytes. `DumpBytes 0x4107d0 0x4107f0 16` on 2026-12-09:

    53 56 8b f2 8b c3 8b d1 f0 0f c7 0e 89 01 89 51 04 5e 5b c3 cc ...

so the body is `PUSH EBX`, `PUSH ESI`, `MOV ESI,EDX`, `MOV EAX,EBX`,
`MOV EDX,ECX`, `LOCK CMPXCHG8B qword ptr [ESI]`, `MOV dword ptr [ECX],EAX`,
`MOV dword ptr [ECX + 0x4],EDX`, `POP ESI`, `POP EBX` and `RET`, then twelve
`cc` bytes up to 0x4107f0.

`CMPXCHG8B` compares `EDX:EAX` with the qword at `[ESI]` and, when they are
equal, stores `ECX:EBX` over it; when they differ it leaves the memory alone
and loads it into `EDX:EAX`. Here the comparand `EDX:EAX` and the replacement
`ECX:EBX` are the same pair, so the qword at `[ESI]` keeps the value it holds
on either path, and `EDX:EAX` ends holding that value on both paths: unchanged
when it matched, loaded when it did not. The two `MOV`s then write that value
over `[ECX]` and `[ECX + 0x4]`, low half first. `PUSH EBX` / `POP ESI` and
`PUSH ESI` / `POP EBX` put `EBX` and `ESI` back, so the only registers the call
leaves changed are `EAX` and `EDX`, and `ECX` keeps the pointer it came in
with. The function takes no stack word, so the bare `RET` leaves `ESP` 4 bytes
above the entry `ESP`.

`XrefsTo 0x4107d0` on 2026-12-09 lists two `UNCONDITIONAL_CALL`s, at 0x410a1c
in `FUN_004109d0` and at 0x410a9a in `FUN_00410a80`. In the first the source is
`[EBP - 0x10]`, the slot `FUN_004107b0` had just written from `[EBP - 0x18]`,
and the destination is `[EBP - 0x8]`, whose two halves the caller then compares
with 0x29a and 0. In the second the source is the global 0x75e878 and the
destination is `[EBP - 0x8]`, whose upper half `FUN_00410a80` subtracts from the
value an import returned. `FUN_004107b0` is the sibling that stores: it loads
the qword at `[EDX]` into `EBX:ECX`, takes the qword at `[ECX]` as the
comparand and retries the `LOCK CMPXCHG8B` until it lands, so the pair reads as
an atomic 64-bit copy in one direction and an atomic 64-bit load in the other.

The oracle runs the body with a source qword and a destination slot of its own.
Most cases leave `EBX` and the source apart, so the compare fails and the load
path runs; the `match` cases set `EBX` to the source's low half and the source's
high half to the destination address, which makes the compare succeed and takes
the store path, and both must end the same way. The observables of a case: the
0x20 bytes at the source, the 0x20 bytes at the destination, the 16 bytes below
and above the entry `ESP` (the two words the pushes leave), `ESP`, `EIP` and the
seven registers.
`--mutation-check` plants one defect at a time in the model: a destination it
would fill with the wrong halves (`dest_low_zero`, `dest_high_zero`,
`dest_halves_swapped`, `dest_keeps_seed`, `dest_gets_comparand`), a source it
would claim changed (`source_low_zero`, `source_replaced`), registers it would
clobber or keep (`eax_is_incoming`, `edx_is_incoming`, `ecx_is_zero`,
`esi_is_source`, `ebx_clobbered`, `ebp_is_frame`), windows it would claim
written (`below_written`, `above_written`, `pushes_not_saved`) and an `ESP` off
by four or eight.

`d2d` has no counterpart of this load (not compared).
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
FUNC = 0x004107D0
NAME = "qword_atomic_load_into"
STOCK = ((FUNC, "53568bf28bc38bd1f00fc70e89018951045e5bc3", "body"),
         (FUNC + 20, "cc" * 12, "padding"))
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x10
CELL_SIZE = 0x20
LOW_AT = 0x00                       # the qword's low half
HIGH_AT = 0x04                      # the qword's high half
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # no stack word: the bare RET pops it alone
ESP_AFTER_RET = ENTRY_ESP + 4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the call is entered with: a destination and a source the
    case fills in, and five values that stay out of the qword's way."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0,
            "edx": 0, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}




def qword_of(lo, hi):
    """A qword's two halves, low first."""
    return dword(lo) + dword(hi)


def fixed_cases():
    """(seed, low, high, match): a qword of zeros, one half set, the halves
    equal, the sign of the high half, and the two that take the store path."""
    return ((0, 0x00000000, 0x00000000, False),
            (1, 0x0000029A, 0x00000000, False),
            (2, 0xFFFFFFFF, 0xFFFFFFFF, False),
            (3, 0x12345678, 0x12345678, False),
            (4, 0x00000000, 0x80000000, False),
            (5, 0x7FFFFFFF, 0x00000000, True),
            (6, 0x00000001, 0xFFFFFFFF, True))


def random_case(rng):
    """A seed, two halves of their own and the store path a fifth of the time."""
    return (rng.getrandbits(16), rng.getrandbits(32), rng.getrandbits(32),
            rng.randrange(5) == 0)


def source_image(lo, hi, dest_at, match, mutation):
    """The 0x20 bytes the source cell should hold after the call: the qword the
    case planted, with the filler above and below it untouched."""
    if match:
        (lo, hi) = (lo, dest_at)
    data = bytearray(pattern(CELL_SIZE, 0))
    data[LOW_AT:HIGH_AT + 4] = qword_of(lo, hi)
    if mutation == "source_low_zero":
        data[LOW_AT:LOW_AT + 4] = dword(0)
    if mutation == "source_replaced":
        data[LOW_AT:HIGH_AT + 4] = dword(0) * 2
    return bytes(data)


def model(case, mutation, source_at, dest_at):
    """What the body should do, from the disassembly and the case inputs only:
    the qword the source holds goes over the destination, on either path of the
    compare, and the source keeps it."""
    (seed, lo, hi, match) = case
    incoming = incoming_of(seed)
    ebx = lo if match else incoming["ebx"]
    high = dest_at if match else hi
    destination = qword_of(lo, high)
    if mutation == "dest_low_zero":
        destination = dword(0) + destination[4:]
    if mutation == "dest_high_zero":
        destination = destination[:4] + dword(0)
    if mutation == "dest_halves_swapped":
        destination = destination[4:] + destination[:4]
    if mutation == "dest_gets_comparand":
        destination = dword(ebx) + dword(dest_at)
    filler = pattern(CELL_SIZE, seed)
    if mutation == "dest_keeps_seed":
        dest = filler
    else:
        dest = filler[:LOW_AT] + destination + filler[LOW_AT + 8:]
    eax = lo
    edx = high
    if mutation == "eax_is_incoming":
        eax = incoming["eax"]
    if mutation == "edx_is_incoming":
        edx = incoming["edx"]
    registers = dict(incoming)
    registers.update({"eax": eax, "edx": edx, "ecx": dest_at, "ebx": ebx,
                      "esi": incoming["esi"], "edi": incoming["edi"],
                      "ebp": incoming["ebp"]})
    if mutation == "ecx_is_zero":
        registers["ecx"] = 0
    if mutation == "esi_is_source":
        registers["esi"] = source_at
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "ebp_is_frame":
        registers["ebp"] = ENTRY_ESP - 8
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[STACK_WINDOW - 8:STACK_WINDOW] = dword(incoming["esi"]) + dword(ebx)
    if mutation == "pushes_not_saved":
        below = bytearray(pattern(STACK_WINDOW, seed))
    below = bytes(below)
    above = dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP + 8
    return {"source": source_image(lo, hi, dest_at, match, mutation), "dest": dest,
            "esp": esp, "below": below, "above": above, **registers}


OBSERVABLES = ("source", "dest", "esp", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("dest_low_zero", "dest_high_zero", "dest_halves_swapped",
             "dest_keeps_seed", "dest_gets_comparand", "source_low_zero",
             "source_replaced", "eax_is_incoming", "edx_is_incoming",
             "ecx_is_zero", "esi_is_source", "ebx_clobbered", "ebp_is_frame",
             "below_written", "above_written", "pushes_not_saved",
             "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("source", "dest", "below", "above"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case refills the source cell and the destination."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.source = machine.alloc(CELL_SIZE)
        self.dest = machine.alloc(CELL_SIZE)

    def run(self, case):
        """(seed, low, high, match): run the load and read back what it left."""
        (seed, lo, hi, match) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        ebx = lo if match else incoming["ebx"]
        high = self.dest if match else hi
        mu.mem_write(self.source, pattern(CELL_SIZE, 0))
        machine.w32(self.source + LOW_AT, lo)
        machine.w32(self.source + HIGH_AT, high)
        mu.mem_write(self.dest, pattern(CELL_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, ecx=self.dest, edx=self.source,
                     regs={"eax": incoming["eax"], "ebx": ebx,
                           "esi": incoming["esi"], "edi": incoming["edi"],
                           "ebp": incoming["ebp"]},
                     limit=CALL_LIMIT)
        result = {"source": bytes(mu.mem_read(self.source, CELL_SIZE)),
                  "dest": bytes(mu.mem_read(self.dest, CELL_SIZE)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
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
        want = model(case, mutation, rig.source, rig.dest)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:02x} {key}: "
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