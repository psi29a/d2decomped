# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006611c0 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python deref_first_dword.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006611c0

`FUN_006611c0` (`0x6611c0..0x6611cb`, 12 bytes, `DumpBytes 0x6611c0 0x6611cc 0x10`,
2026-12-09):

    006611c0  PUSH EBP; MOV EBP,ESP    ; 55 8b ec
    006611c3  MOV EAX,[EBP+0x8]        ; 8b 45 08   arg0
    006611c6  MOV EAX,[EAX]            ; 8b 00      the dword at arg0
    006611c8  POP EBP; RET 0x4         ; 5d c2 04 00

One stack word and `RET 0x4`. The function answers the dword at `arg0` and
touches nothing else: no null check, no other register written. There is no xref
to it, so the oracle takes the address from the frontier list.

The observables of a case: the 4 bytes the frame leaves under the entry ESP (the
saved `EBP`, the only word it keeps), the 8 bytes at and above the entry ESP
(`RET_MAGIC` and the one stack word, which nothing writes), `EAX`, `EBX`, `ECX`,
`EDX`, `ESI`, `EDI`, `EBP` and the ESP the `RET 0x4` leaves, with
`EIP == emu.RET_MAGIC`.
The rig writes a 64 byte block at `HOLDER` whose bytes all differ, so a read one
byte off, a read of the next dword and a byte-wide read all differ; the cases
take targets at offsets 0 to 60, which covers the unaligned ones.
`--mutation-check` plants one defect at a time in the model: the answer
(`answer_is_the_target`, `answer_is_the_next_dword`, `answer_is_the_low_byte`,
`answer_is_zero`, `answer_is_incoming_eax`), the registers (`ebx_not_kept`,
`esi_not_kept`, `edi_not_kept`, `ebp_not_restored`) and the frame
(`saved_ebp_word_missing`, `esp_off_by_four`).

`d2d` has no counterpart of this helper (not compared).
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
FUNC = 0x6611C0
NAME = "deref_first_dword"
STOCK = ((FUNC, "558bec8b45088b00", "head"),
         (FUNC + 0x08, "5dc20400", "tail"))
ARGC = 1
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x04                        # the saved EBP, the only word the frame keeps
I_SAVED_EBP = 0x00
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the one word
ESP_AFTER_RET = SP_INIT                   # RET 0x4 pops the return word and the word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
HOLDER = 0x21000000                    # the block the target points into
BLOCK_SIZE = 64                       # the bytes the rig writes there
OFFSETS = (0, 1, 2, 3, 4, 5, 0x10, 0x21, 0x3C, 0x3D)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def block_of(seed):
    """The bytes the rig writes at HOLDER: neighbouring bytes differ, so a read
    that is off by one byte differs."""
    return bytes(((i * 37 + seed * 5 + i * i) & 0xFF) for i in range(BLOCK_SIZE))


def fixed_cases():
    """(target, seed): the head of the block, three unaligned offsets, the offset
    of the second dword and an offset near the end whose dword still fits.
    Enumerated before the random cases."""
    return ((HOLDER, 0), (HOLDER + 1, 1), (HOLDER + 2, 2), (HOLDER + 3, 3),
            (HOLDER + 4, 4), (HOLDER + 0x3C, 5), (HOLDER + 0x3D, 6))


def random_case(rng):
    """A target inside the block, at an offset whose dword still fits."""
    return (HOLDER + rng.randrange(BLOCK_SIZE - 3), rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    target, seed = case
    incoming = incoming_of(seed)
    block = block_of(seed)
    at = target - HOLDER
    if mutation == "answer_is_the_target":
        answer = target
    elif mutation == "answer_is_the_next_dword":
        answer = int.from_bytes(block[at + 4:at + 8], "little")
    elif mutation == "answer_is_the_low_byte":
        answer = block[at]
    elif mutation == "answer_is_zero":
        answer = 0
    elif mutation == "answer_is_incoming_eax":
        answer = incoming["eax"]
    else:
        answer = int.from_bytes(block[at:at + 4], "little")
    return {
        "frame": pattern(WINDOW, seed) if mutation == "saved_ebp_word_missing"
        else dword(incoming["ebp"]),
        "above": dword(emu.RET_MAGIC) + dword(target),
        "eax": answer & M32,
        "ebx": 0x4B0E17 if mutation == "ebx_not_kept" else incoming["ebx"],
        "ecx": incoming["ecx"],
        "edx": incoming["edx"],
        "esi": 0x7A0E14 if mutation == "esi_not_kept" else incoming["esi"],
        "edi": 0 if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("frame", "above", "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp",
               "esp")

MUTATIONS = ("answer_is_the_target", "answer_is_the_next_dword",
             "answer_is_the_low_byte", "answer_is_zero", "answer_is_incoming_eax",
             "ebx_not_kept", "esi_not_kept", "edi_not_kept", "ebp_not_restored",
             "saved_ebp_word_missing", "esp_off_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "above"):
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
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[1]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator; each case refills the block and the stack region under the
    frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")

    def run(self, case):
        """(target, seed): call the function and read back what it left."""
        target, seed = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(HOLDER, block_of(seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        incoming = incoming_of(seed)
        machine.call(FUNC, target, regs=incoming, limit=CALL_LIMIT)
        result = {"frame": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, 4 * (1 + ARGC))),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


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
