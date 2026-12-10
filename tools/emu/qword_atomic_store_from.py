# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004107b0 of game.exe 1.14d, the atomic qword store out of a source cell,
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python qword_atomic_store_from.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004107b0

`FUN_004107b0` is 23 bytes. `DumpBytes 0x4107b0 0x4107d0 1` on 2026-12-10:

    53 57 8b f9 8b 1a 8b 4a 04 8b 07 8b 57 04 f0 0f c7 0f 75 fa 5f 5b c3 cc ...

so the body is `PUSH EBX`, `PUSH EDI`, `MOV EDI,ECX`, `MOV EBX,[EDX]`,
`MOV ECX,[EDX + 0x4]`, `MOV EAX,[EDI]`, `MOV EDX,[EDI + 0x4]`,
`LOCK CMPXCHG8B qword ptr [EDI]`, `JNZ` back to it, `POP EDI`, `POP EBX` and
`RET`, then nine `cc` bytes up to `FUN_004107d0`.

`CMPXCHG8B` compares `EDX:EAX` with the qword at `[EDI]` and, when they are
equal, stores `ECX:EBX` over it; the two loads before it take `EAX:EDX` from that
same qword, so on the first pass the compare matches and the pair from `[EDX]`
lands. The `JNZ` retries the pair when the qword changed under the loads, which
a single thread cannot arrange, so the run takes one pass. `EDX` stops being the
source pointer at `MOV EDX,[EDI + 0x4]`, by then the source is already in
`EBX:ECX`. `XrefsTo 0x4107b0` on 2026-12-10 lists three `UNCONDITIONAL_CALL`s,
at `0x410a11` and `0x410a6a` in `FUN_004109d0` and at `0x410ae6` in
`FUN_00410a80`, the two callers `docs/research/re/src-atomic-qword.md` reads as
planting `0x29a` and reading `0x75e878`.

The claim, run against game.exe's own code over many values, is that the qword at
`[ECX]` ends holding the qword at `[EDX]`, the source cell keeps its bytes, `EAX`
and `EDX` hold the two halves the destination had, `ECX` holds the new high half,
`EBX` and `EDI` come back as they went in, and the bare `RET` leaves `ESP` four
bytes above the entry `ESP`.

The oracle is the sibling of `tools/emu/qword_atomic_load_into.py`: it runs
game.exe's own code with a source cell and a destination cell of its own and
compares the two cells, the stack windows and the registers with the model.
Watched memory is the 0x20 bytes at each cell, the 16 bytes below the entry
`ESP` (where the two pushes leave `EDI` and `EBX`) and the 16 bytes at and above
it (the return word). `--mutation-check` plants one defect at a time in the
model: the destination (`dest_low_missing`, `dest_high_missing`,
`dest_halves_swapped`, `dest_keeps_seed`, `dest_gets_comparand`), the source
(`source_written`), the registers (`eax_is_zero`, `eax_is_incoming`,
`eax_is_new_low`, `edx_is_zero`, `edx_is_incoming`, `edx_is_new_high`,
`ecx_is_zero`, `ecx_is_incoming`, `ecx_is_old_high`, `ebx_clobbered`,
`esi_clobbered`, `edi_clobbered`, `ebp_clobbered`), the stack
(`below_ebx_not_pushed`, `below_edi_not_pushed`, `below_order_swapped`,
`above_written`) and the `ESP` (`esp_off_by_four`, `esp_off_by_eight`). Checks
game.exe only: d2d has no counterpart of this store (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EDX, UC_X86_REG_ESI, \
    UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004107B0
NAME = "qword_atomic_store_from"
STOCK = ((FUNC, "53578bf98b1a8b4a048b078b5704f00fc70f75fa5f5bc3", "body"),
         (FUNC + 23, "cc" * 9, "padding"))
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x10
CELL_SIZE = 0x20
LOW_AT = 0x00                       # the qword's low half
HIGH_AT = 0x04                      # the qword's high half
SOURCE_SEED = 0x00                  # the source cell's own pattern seed
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # no stack word: the bare RET pops it alone
ESP_AFTER_RET = ENTRY_ESP + 4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def qword_of(lo, hi):
    """A qword's two halves, low first."""
    return dword(lo) + dword(hi)


def incoming_of(seed):
    """The registers the call is entered with: the two argument cells and five
    values that stay out of the qword's way."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0,
            "edx": 0, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, source low, source high, destination low, destination high): the
    source of zeros, one half set, the halves equal, the sign of a half, and the
    two where the source and the destination already agree."""
    return ((0, 0x00000000, 0x00000000, 0x41414141, 0x42424242),
            (1, 0x0000029A, 0x00000000, 0x43434343, 0x44444444),
            (2, 0xFFFFFFFF, 0xFFFFFFFF, 0x45454545, 0x46464646),
            (3, 0x12345678, 0x12345678, 0x47474747, 0x48484848),
            (4, 0x00000000, 0x80000000, 0x49494949, 0x4A4A4A4A),
            (5, 0x7FFFFFFF, 0x00000000, 0x7FFFFFFF, 0x00000000),
            (6, 0x00000001, 0xFFFFFFFF, 0x00000001, 0xFFFFFFFF))


def random_case(rng):
    """A seed, two halves of their own and a destination of their own."""
    return (rng.getrandbits(16), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32))


def model(case, mutation=None):
    """(seed, source low, source high, destination low, destination high)."""
    (seed, src_lo, src_hi, dst_lo, dst_hi) = case
    incoming = incoming_of(seed)

    dest = bytearray(pattern(CELL_SIZE, seed))
    dest[LOW_AT:HIGH_AT + 4] = qword_of(src_lo, src_hi)
    if mutation == "dest_low_missing":
        dest[LOW_AT:LOW_AT + 4] = pattern(CELL_SIZE, seed)[LOW_AT:LOW_AT + 4]
    elif mutation == "dest_high_missing":
        dest[HIGH_AT:HIGH_AT + 4] = pattern(CELL_SIZE, seed)[HIGH_AT:HIGH_AT + 4]
    elif mutation == "dest_halves_swapped":
        dest[LOW_AT:HIGH_AT + 4] = qword_of(src_hi, src_lo)
    elif mutation == "dest_keeps_seed":
        dest[LOW_AT:HIGH_AT + 4] = pattern(CELL_SIZE, seed)[LOW_AT:HIGH_AT + 4]
    elif mutation == "dest_gets_comparand":
        dest[LOW_AT:HIGH_AT + 4] = qword_of(dst_lo, dst_hi)

    source = bytearray(pattern(CELL_SIZE, SOURCE_SEED))
    source[LOW_AT:HIGH_AT + 4] = qword_of(src_lo, src_hi)
    if mutation == "source_written":
        source[0x10:0x14] = dword(0)

    below = bytearray(pattern(STACK_WINDOW, seed))
    below[STACK_WINDOW - 4:STACK_WINDOW] = dword(incoming["ebx"])   # the PUSH EBX word
    below[STACK_WINDOW - 8:STACK_WINDOW - 4] = dword(incoming["edi"])  # the PUSH EDI word
    if mutation == "below_ebx_not_pushed":
        below[STACK_WINDOW - 4:] = pattern(STACK_WINDOW, seed)[STACK_WINDOW - 4:]
    elif mutation == "below_edi_not_pushed":
        tail = pattern(STACK_WINDOW, seed)[STACK_WINDOW - 8:STACK_WINDOW - 4]
        below[STACK_WINDOW - 8:STACK_WINDOW - 4] = tail
    elif mutation == "below_order_swapped":
        below[STACK_WINDOW - 8:STACK_WINDOW - 4] = dword(incoming["ebx"])
        below[STACK_WINDOW - 4:STACK_WINDOW] = dword(incoming["edi"])

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_written":
        above[4:8] = dword(src_lo)

    kept = {"eax": dst_lo, "ebx": incoming["ebx"], "ecx": src_hi,
            "edx": dst_hi, "esi": incoming["esi"], "edi": incoming["edi"],
            "ebp": incoming["ebp"]}
    if mutation == "eax_is_zero":
        kept["eax"] = 0
    elif mutation == "eax_is_incoming":
        kept["eax"] = incoming["eax"]
    elif mutation == "eax_is_new_low":
        kept["eax"] = src_lo
    elif mutation == "edx_is_zero":
        kept["edx"] = 0
    elif mutation == "edx_is_incoming":
        kept["edx"] = incoming["edx"]
    elif mutation == "edx_is_new_high":
        kept["edx"] = src_hi
    elif mutation == "ecx_is_zero":
        kept["ecx"] = 0
    elif mutation == "ecx_is_incoming":
        kept["ecx"] = incoming["ecx"]
    elif mutation == "ecx_is_old_high":
        kept["ecx"] = dst_hi
    elif mutation == "ebx_clobbered":
        kept["ebx"] = 0
    elif mutation == "esi_clobbered":
        kept["esi"] = 0
    elif mutation == "edi_clobbered":
        kept["edi"] = 0
    elif mutation == "ebp_clobbered":
        kept["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"source": bytes(source), "dest": bytes(dest), "below": bytes(below),
              "above": bytes(above), "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("source", "dest", "esp", "below", "above") + REGISTERS

MUTATIONS = ("dest_low_missing", "dest_high_missing", "dest_halves_swapped",
             "dest_keeps_seed", "dest_gets_comparand", "source_written",
             "eax_is_zero", "eax_is_incoming", "eax_is_new_low", "edx_is_zero",
             "edx_is_incoming", "edx_is_new_high", "ecx_is_zero",
             "ecx_is_incoming", "ecx_is_old_high", "ebx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_clobbered",
             "below_ebx_not_pushed", "below_edi_not_pushed", "below_order_swapped",
             "above_written", "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("source", "dest", "below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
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
        """(seed, source low, source high, destination low, destination high):
        run the store and read back what it left."""
        (seed, src_lo, src_hi, dst_lo, dst_hi) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        mu.mem_write(self.source, pattern(CELL_SIZE, SOURCE_SEED))
        machine.w32(self.source + LOW_AT, src_lo)
        machine.w32(self.source + HIGH_AT, src_hi)
        mu.mem_write(self.dest, pattern(CELL_SIZE, seed))
        machine.w32(self.dest + LOW_AT, dst_lo)
        machine.w32(self.dest + HIGH_AT, dst_hi)
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, ecx=self.dest, edx=self.source,
                     regs={"eax": incoming["eax"], "ebx": incoming["ebx"],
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
        want = model(case, mutation)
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


if __name__ == "__main__":
    main()