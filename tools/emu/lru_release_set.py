# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005fe000 of game.exe 1.14d, a global setter, against a model written from
its disassembly.

Run: cd tools/emu && .venv/bin/python lru_release_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005fe000

`FUN_005fe000` is 7 bytes. `DumpBytes 0x5fe000 0x5fe020 32` on 2026-12-09:

    89 0d 1c cb 88 00 c3 cc cc cc cc cc cc cc cc cc

so the body is `MOV dword ptr [0x0088cb1c], ECX` followed by `RET`, and the
nine `cc` bytes after them are the padding before the next function at 0x5fe010.
The setter reads no stack word and returns on a bare `RET` that cleans none, so
the only thing it does is store `ECX` into the global and leave.

`0x88cb1c` holds a callback address: `0x5fde89` calls it indirectly with the
entry object in `ECX` (`CALL dword ptr [0x0088cb1c]`), inside the LRU evict
callback that starts at `0x5fde50`. That callback reads the global first and
takes the null path when it holds 0, so the setter is what installs it.
`XrefsTo 0x88cb1c` on 2026-12-09 lists this write plus those two reads
(`0x5fde50` and `0x5fde89`) and nothing else. `XrefsTo 0x5fe000` lists one
caller, `FUN_00604a30`, which loads its one stack word into `ECX`, calls here
and returns through `RET 0x4`.

The observables of a case: the dword the global ends with, the 16 bytes at
`0x88cb10` (the global at `+0x0c`, its neighbours at `+0x00`, `+0x04` and
`+0x08` left alone), the registers, the `EAX` the `RET` leaves, the ESP the run
ends with and the 16 bytes under and above the entry ESP, which nothing writes.
`--mutation-check` plants one defect at a time in the model: a value it would
store that the function does not (`stored_zero`, `stored_from_edx`,
`stored_from_eax`, `window_untouched`), a write it would make elsewhere
(`neighbour_written`, `below_written`, `above_written`), a register it would
clobber (`eax_clobbered`, `ecx_zeroed`) and an ESP it would misreport
(`esp_kept`).

`d2d` has no counterpart of this setter (not compared).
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
FUNC = 0x005FE000
GLOBAL = 0x0088CB1C
WINDOW_BASE = 0x0088CB10
WINDOW = 0x10
GLOBAL_AT = GLOBAL - WINDOW_BASE          # 0x0c inside the window
STOCK = ((FUNC, "890d1ccb8800c3", "body"), (FUNC + 7, "cccccccccc", "padding"))
SENTINEL = 0x5EED0000
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4               # emu.call pushes the return word only
ESP_AFTER_RET = ENTRY_ESP + 4         # the bare RET pops it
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
    """(seed,): four seeds of their own, since the setter reads no stack word."""
    return ((0,), (1,), (2,), (3,))


def random_case(rng):
    """A seed of its own."""
    return (rng.getrandbits(16),)


def stored_of(incoming, mutation):
    """The dword the global should end with."""
    if mutation == "stored_zero":
        return 0
    if mutation == "stored_from_edx":
        return incoming["edx"]
    if mutation == "stored_from_eax":
        return incoming["eax"]
    return incoming["ecx"]


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (seed,) = case
    incoming = incoming_of(seed)
    stored = stored_of(incoming, mutation)
    if mutation == "window_untouched":
        window = pattern(WINDOW, seed)
    else:
        window = pattern(WINDOW, seed)[:GLOBAL_AT] + dword(stored)
    if mutation == "neighbour_written":
        window = window[:0x8] + dword(0) + window[0xC:]
    registers = {name: value for name, value in incoming.items()}
    if mutation == "eax_clobbered":
        registers["eax"] = 0
    if mutation == "ecx_zeroed":
        registers["ecx"] = 0
    below = pattern(STACK_WINDOW, seed)
    above = dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    return {**registers,
            "stored": stored, "window": window,
            "esp": ENTRY_ESP if mutation == "esp_kept" else ESP_AFTER_RET,
            "below": below, "above": above}


OBSERVABLES = ("stored", "window", "esp", "below", "above", "eax", "ebx", "ecx",
               "edx", "esi", "edi", "ebp")

MUTATIONS = ("stored_zero", "stored_from_edx", "stored_from_eax", "window_untouched",
             "neighbour_written", "below_written", "above_written", "eax_clobbered",
             "ecx_zeroed", "esp_kept")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "window"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case refills the global window and the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")

    def run(self, case):
        """(seed,): call the setter and read back what it left."""
        (seed,) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        mu.mem_write(WINDOW_BASE, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, regs=incoming, limit=CALL_LIMIT)
        stored = int.from_bytes(bytes(mu.mem_read(GLOBAL, 4)), "little")
        result = {"stored": stored,
                  "window": bytes(mu.mem_read(WINDOW_BASE, WINDOW)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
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
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} lru_release_set "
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