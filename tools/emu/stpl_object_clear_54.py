# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0060f500 of game.exe 1.14d, a clear of a sub-object, against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_object_clear_54.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060f500

`FUN_0060f500` is 11 bytes. `DumpBytes 0x60f500 0x60f510 16` on 2026-12-09:

    6a 00 83 c1 54 e8 56 f9 ff ff c3 cc cc cc cc cc

so the body pushes the word 0, adds 0x54 to `ECX`, calls `FUN_0060ee60` (the
rel32 -1706 from 0x60f50a lands on 0x60ee60) and returns on a bare `RET`; the
five `cc` bytes after them are the padding before the next function at 0x60f510.
The bare `RET` cleans no word because the callee does: `FUN_0060ee60` ends on
`RET 0x4` at 0x60eeeb, so the word 0 goes with it.

`FUN_0060ee60` takes the object in `ECX`, zeroes its `+0x10`, calls
`FUN_0060ecb0` on the list at `+4` and then walks the entries it finds; the word
is the flag the two documented callers of the same helper pass as 1. So what this
function does is clear the sub-object at `+0x54` with the flag 0.

`XrefsTo 0x60f500` on 2026-12-09 lists one reference, the `DATA` one at
`0x6e6304`, and no call site. `DumpBytes 0x6e62c8 0x6e6310 4` reads that table:
slot 0 holds `0x00610690`, slot 3 holds `0x006107d0` (`stpl_object_clear_b`, the
function frontier-ring.md reaches through the data reference at `0x6e62d4`) and
slot 15 holds this function. `0x6e62c8` is the table address `stpl_list_ctor_a`
(`FUN_006104a0`) stores into the object, so this is a virtual slot of the list
object and `ECX` arrives as `this`.

The observables of a case: the view the callee gets (its `ESP`, the word it is
handed, `ECX`, `EDX`), the `EAX` the run ends with, the `ESP` the run ends with
and two 16-byte stack windows. The one under the entry `ESP` ends with the two
words the body leaves there, the call's return address `0x60f50a` at `-0x8` and
the word 0 at `-0x4`; the one above it holds the entry return word and is
otherwise untouched. The rig
hooks `FUN_0060ee60` and pops its one word, so what this claims is the call
setup: the sub-object address built, the word pushed and the return the bare
`RET` makes. `--mutation-check` plants one defect at a time in the model: a
value or address it would hand over that the function does not (`word_one`,
`add_skipped`, `add_wrong`, `ecx_lost`, `edx_lost`), a stack count it would
misreport (`two_words`, `caller_cleans_the_word`) and a store it would make
(`below_written`, `above_written`).

`d2d` has no counterpart of this slot (not compared).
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
FUNC = 0x0060F500
CALLEE = 0x0060EE60
WORD = 0x0                       # the word the body pushes
SHIFT = 0x54                     # what the body adds to ECX
STOCK = ((FUNC, "6a0083c154e856f9ffffc3", "body"),
         (FUNC + 11, "cccccccccc", "padding"))
SENTINEL = 0x5EED0000
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4               # emu.call pushes the return word only
ESP_AT_CALL = ENTRY_ESP - 8           # the pushed word, then the call's return
ESP_AFTER_RET = ENTRY_ESP + 4         # the stub pops the word, the bare RET the return
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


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


def fixed_cases():
    """(seed,): four seeds of their own, the object arriving in ECX."""
    return ((0,), (1,), (2,), (3,))


def random_case(rng):
    """A seed of its own."""
    return (rng.getrandbits(16),)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (seed,) = case
    incoming = incoming_of(seed)
    word = 1 if mutation == "word_one" else WORD
    if mutation == "add_skipped":
        hand = incoming["ecx"]
    elif mutation == "add_wrong":
        hand = (incoming["ecx"] + SHIFT - 4) & M32
    elif mutation == "ecx_lost":
        hand = 0
    else:
        hand = (incoming["ecx"] + SHIFT) & M32
    esp = ESP_AT_CALL - 4 if mutation == "two_words" else ESP_AT_CALL
    end = ESP_AFTER_RET + 4 if mutation == "caller_cleans_the_word" else ESP_AFTER_RET
    below = (pattern(WINDOW, seed)[:8] + dword(FUNC + 10) + dword(word))
    if mutation == "below_written":
        below = dword(0) + below[4:]
    above = dword(emu.RET_MAGIC) + pattern(WINDOW, seed)[4:]
    if mutation == "above_written":
        above = dword(emu.RET_MAGIC) + above[4:-4] + dword(0)
    registers = {**incoming, "ecx": hand}
    if mutation == "ecx_lost":
        registers["ecx"] = 0
    return {**registers,
            "callee": (esp, word, hand,
                       0 if mutation == "edx_lost" else incoming["edx"]),
            "esp": end,
            "below": below,
            "above": above,
            "eax": 0 if mutation == "eax_zeroed" else SENTINEL}


OBSERVABLES = ("callee", "esp", "below", "above", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp")

MUTATIONS = ("word_one", "add_skipped", "add_wrong", "ecx_lost", "edx_lost",
             "two_words", "caller_cleans_the_word", "below_written",
             "above_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case refills the stack region around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.seen = ()
        machine.hook(CALLEE, self.callee_call, 1)

    def callee_call(self, machine):
        """Record the call setup, then answer with the sentinel as the real one does."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        word = int.from_bytes(bytes(mu.mem_read(esp + 4, 4)), "little")
        self.seen = (esp, word, mu.reg_read(UC_X86_REG_ECX),
                     mu.reg_read(UC_X86_REG_EDX))
        return SENTINEL

    def run(self, case):
        """(seed,): call the slot and read back what it left."""
        (seed,) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.seen = ()
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, seed))
        machine.call(FUNC, regs=incoming, limit=CALL_LIMIT)
        result = {"callee": self.seen,
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} stpl_object_clear_54 "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())