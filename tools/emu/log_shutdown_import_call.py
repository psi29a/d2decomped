# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004107a0 of game.exe 1.14d, one word handed to an imported call, against
a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python log_shutdown_import_call.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004107a0

`FUN_004107a0` is 12 bytes. `DumpBytes 0x4107a0 0x4107b0 16` on 2026-12-09:

    68 80 e8 75 00 ff 15 fc c1 6c 00 c3 cc cc cc cc

so the body pushes the word `0x75e880`, calls through the pointer at
`0x006cc1fc` and returns on a bare `RET`; the four `cc` bytes after them are the
padding before the next function at `0x4107b0`. The body's only stack change is
the push and the `RET` cleans no word, and the call site at `0x407f43` is
followed by no `ADD ESP`, so the imported call takes the word it is given.

The slot is a shared import: `XrefsTo 0x6cc1fc` on 2026-12-09 lists about fifty
reads across the binary, from `FUN_00409c80`, `d2d_shutdown_881764`,
`__mtdeletelocks` and `FUN_0040d8e0` among others, so this oracle names no API
behind it and claims only the call it makes. The word is an address the log
module uses twice: `XrefsTo 0x75e880` lists this push and one more, the `DATA`
reference at `0x4109d6` inside `FUN_004109d0`, which pushes the same address
through a different slot, `0x006cc210`.

`XrefsTo 0x4107a0` lists one call, at `0x407f43`, which `game-functions.tsv`
places inside `FUN_00407de0`: the run there calls `FUN_0040f8a0` (the queue
flush) just before and `FUN_0040ffd0` (the log-thread stop, whose caller
log-manager.md names as `FUN_00407de0`) just after, so this call sits between
the flush and the stop.

The observables of a case: which slot fired and the view it got (its `ESP`, the
word, `ECX`, `EDX`), the `EAX` the run ends with, the `ESP` the run ends with
and two 16-byte stack windows. The one under the entry `ESP` ends with the two
words the body leaves there, the call's return address `0x4107ab` at `-0x8` and
the pushed word at `-0x4`; the one above holds the entry return word and is
otherwise untouched. The rig points both slots at its own hooks, so what this
claims is the word, the slot and the stack the body produces.
`--mutation-check` plants one defect at a time in the model: a word or slot it
would hand over that the function does not (`word_zero`, `word_neighbour`,
`other_slot`, `no_call`), a register it would drop (`ecx_lost`, `edx_lost`), a
stack count it would misreport (`two_words`, `caller_cleans_the_word`) and a
store it would make (`below_written`, `above_written`).

`d2d` has no counterpart of this call (not compared).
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
FUNC = 0x004107A0
SLOT = 0x006CC1FC                    # the slot the body calls through
OTHER = 0x006CC210                   # the slot FUN_004109d0 pushes the word to
WORD = 0x0075E880                    # the address the body pushes
RETURN_AT = FUNC + 11                # the address the call leaves on the stack
STOCK = ((FUNC, "6880e87500ff15fcc16c00c3", "body"),
         (FUNC + 12, "cccccccc", "padding"))
SENTINEL = 0x5EED0000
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
    return struct.pack("<I", value & 0xFFFFFFFF)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed,): four seeds of their own, since the body reads no register."""
    return ((0,), (1,), (2,), (3,))


def random_case(rng):
    """A seed of its own."""
    return (rng.getrandbits(16),)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (seed,) = case
    incoming = incoming_of(seed)
    slot = OTHER if mutation == "other_slot" else SLOT
    if mutation == "no_call":
        seen = None
    else:
        if mutation == "word_zero":
            word = 0
        elif mutation == "word_neighbour":
            word = WORD - 0x10
        else:
            word = WORD
        esp = ESP_AT_CALL - 4 if mutation == "two_words" else ESP_AT_CALL
        seen = (slot, esp, word, 0 if mutation == "ecx_lost" else incoming["ecx"],
                0 if mutation == "edx_lost" else incoming["edx"])
    below = pattern(WINDOW, seed)[:8] + dword(RETURN_AT) + dword(WORD)
    if mutation == "below_written":
        below = dword(0) + below[4:]
    above = dword(emu.RET_MAGIC) + pattern(WINDOW, seed)[4:]
    if mutation == "above_written":
        above = dword(emu.RET_MAGIC) + above[4:-4] + dword(0)
    return {**incoming,
            "seen": seen,
            "esp": ESP_AFTER_RET + 4 if mutation == "caller_cleans_the_word" else ESP_AFTER_RET,
            "below": below, "above": above,
            "eax": 0 if mutation == "eax_zeroed" else SENTINEL}


OBSERVABLES = ("seen", "esp", "below", "above", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp")

MUTATIONS = ("word_zero", "word_neighbour", "other_slot", "no_call", "ecx_lost",
             "edx_lost", "two_words", "caller_cleans_the_word", "below_written",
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
    """One emulator; each case refills the stack region and repoints both slots."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.seen = None
        here = machine.alloc(WINDOW)
        there = machine.alloc(WINDOW)
        machine.hook(here, self.recorder(SLOT), 1)
        machine.hook(there, self.recorder(OTHER), 1)
        machine.w32(SLOT, here)
        machine.w32(OTHER, there)

    def recorder(self, slot):
        """A callback that names the slot it came through and records the call."""
        def record(machine):
            mu = machine.mu
            esp = mu.reg_read(UC_X86_REG_ESP)
            self.seen = (slot, esp, machine.r32(esp + 4),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX))
            return SENTINEL
        return record

    def run(self, case):
        """(seed,): call the function and read back what it left."""
        (seed,) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.seen = None
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, seed))
        machine.call(FUNC, regs=incoming, limit=CALL_LIMIT)
        result = {"seen": self.seen,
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} log_shutdown_import_call "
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