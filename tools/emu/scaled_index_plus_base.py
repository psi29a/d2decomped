# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0065c300 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python scaled_index_plus_base.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0065c300

`FUN_0065c300` (`0x65c300..0x65c30d`, 13 bytes, `DumpBytes 0x65c300 0x65c30d 0x10`,
2026-12-09):

    0065c300  PUSH EBP; MOV EBP,ESP    ; 55 8b ec
    0065c303  SHL EAX,0x4              ; c1 e0 04   the incoming EAX is the index
    0065c306  ADD EAX,[EBP+0x8]        ; 03 45 08   plus the one stack word
    0065c309  POP EBP                  ; 5d
    0065c30a  RET 0x4                  ; c2 04 00   the caller cleans the word

One stack word and `RET 0x4`. The answer is `(index << 4) + base` with the index in
the incoming `EAX` and the base at `[EBP+0x8]`, so a caller walks an array of
16-byte records from a base pointer. `ECX` and `EDX` pass through untouched and the
frame keeps only the saved `EBP`.

XrefsTo (2026-12-09) lists no call site for `FUN_0065c300`.

The observables of a case: `EAX`, the four bytes under the entry ESP where the
saved `EBP` comes back, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP`, the eight bytes
at and above the entry ESP (`RET_MAGIC` and the one stack word), the ESP the
`RET 0x4` leaves and `EIP == emu.RET_MAGIC`. The fixed cases take an index of 0, a
base of 0, a wide index that overflows the dword and both wide, so a shift of
another width and a dropped base all differ.

`--mutation-check` plants one defect at a time in the model: `no_shift`,
`shift_is_one`, `base_dropped`, `index_dropped`, `answer_is_zero`,
`ebp_not_restored`, `saved_ebp_word_missing` and `esp_off_by_four`.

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
FUNC = 0x65C300
NAME = "scaled_index_plus_base"
STOCK = ((FUNC, "558becc1e004034508", "head"),
         (FUNC + 0x09, "5dc20400", "tail"))
ARGC = 1
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x04                        # the saved EBP, the only word the frame keeps
I_SAVED_EBP = 0x00
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the one word
ESP_AFTER_RET = SP_INIT                   # RET 0x4 pops the return word and the word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
INDICES = (0, 1, 2, 3, 0x7FFFFFFF, 0x0FFFFFFF, M32)
BASES = (0, 1, 0x21000000, 0x7FFFFFF0, 0x80000000, M32)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(index, base, seed): a zero index, a zero base, both zero, an index that
    overflows the dword once shifted, a wide base and both wide. Enumerated before
    the random cases."""
    return ((0, 0, 0), (1, 0, 1), (0, 0x21000000, 2), (0x10000000, 0x21000000, 3),
            (M32, 0x21000000, 4), (3, M32, 5), (M32, M32, 6))


def random_case(rng):
    """An index and a base from a short list of interesting dwords."""
    return (rng.choice(INDICES), rng.choice(BASES), rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    index, base, seed = case
    incoming = incoming_of(seed)
    shift = index
    if mutation == "no_shift":
        pass
    elif mutation == "shift_is_one":
        shift = index << 1
    else:
        shift = (index << 4) & M32
    if mutation == "base_dropped":
        answer = shift
    elif mutation == "index_dropped":
        answer = base
    elif mutation == "answer_is_zero":
        answer = 0
    else:
        answer = (shift + base) & M32
    return {
        "frame": pattern(WINDOW, seed) if mutation == "saved_ebp_word_missing"
        else dword(incoming["ebp"]),
        "above": dword(emu.RET_MAGIC) + dword(base),
        "eax": answer,
        "ebx": incoming["ebx"],
        "ecx": incoming["ecx"],
        "edx": incoming["edx"],
        "esi": incoming["esi"],
        "edi": incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("frame", "above", "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp",
               "esp")

MUTATIONS = ("no_shift", "shift_is_one", "base_dropped", "index_dropped",
             "answer_is_zero", "ebp_not_restored", "saved_ebp_word_missing",
             "esp_off_by_four")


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[2]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator; each case refills the stack region under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")

    def run(self, case):
        """(index, base, seed): call the function and read back what it left."""
        index, base, seed = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        incoming = incoming_of(seed)
        machine.call(FUNC, base, regs={"eax": index, **incoming}, limit=CALL_LIMIT)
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