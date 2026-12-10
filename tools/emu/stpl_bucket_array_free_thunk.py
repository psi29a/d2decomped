# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0060f930 of game.exe 1.14d, a tail jump, against a model written from
its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_bucket_array_free_thunk.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060f930

`FUN_0060f930` is 5 bytes. `DumpBytes 0x60f930 0x60f940 16` on 2026-12-09:

    e9 db fc ff ff cc cc cc cc cc cc cc cc cc cc cc

so the body is `JMP 0x60f610` (`e9` and the rel32 -805) and the 11
`cc` bytes after it are padding, not code. The jump carries the return word
alone with it: nothing is pushed and nothing is cleaned.

`0x60f610` is `stpl_bucket_array_free`, the freer of the
`"TSExplicitList<StringEntry>"` bucket array: it takes the sub-object in `ECX`,
reads the entry count at `+4` and, when that count is above zero, walks the
`[EDI+8]` array one entry at a time, freeing the list node held at `+4` of each
entry through `FUN_0060e820`. It reads no stack word, which is why this oracle
pushes none: the caller's registers are what the jump has to carry.

XrefsTo `0x60f930` on 2026-12-09 lists one reference, the unwind entry at
`0x6ca321`, and no call site. XrefsTo `0x60f610` lists the jump here plus four
calls, from `FUN_0060fd90`, `FUN_0060ffd0`, `FUN_00610000` and `stpl_object_clear`
(`FUN_00610020`), so the freer is reached directly by those four and through this
jump from the unwind table.

The observables of a case: the view the target sees (its ESP, `ECX`, `EDX`
and the caller's registers), the `EAX` the target's return leaves, the ESP the run
ends with, and the 16 bytes under and the stack words at the entry ESP, which
nothing writes. The rig hooks 0x60f610, so what this claims is the jump
itself: the target reached, the words and registers it is handed, and the value
it hands back. `--mutation-check` plants one defect at a time in the model: a
stack change the thunk does not make (`pushes_a_word`, `pops_a_word`), a value
it would drop or alter (`ecx_lost`, `edx_lost`, `eax_zeroed`) and a store it would make
(`below_written`, `above_written`).

`d2d` has no counterpart of this thunk (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0X60F930
TARGET = 0X60F610
NAME = "stpl_bucket_array_free_thunk"
STOCK = ((FUNC, "e9dbfcffff", "body"), (FUNC + 5, "cccccccccccccccccccccc", "padding"))
ARGC = 0
SENTINEL = 0x5EED0000
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
WINDOW = 0x10
ABOVE = 4 * (1 + ARGC)
ABOVE_SENTINEL = 0x5EED0A0A                 # the caller's word above the return word
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - ABOVE          # emu.call pushes RET_MAGIC then the words
ESP_AFTER_RET = ENTRY_ESP + 4        # the target's stub pops the return word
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


def words_of(seed):
    """The stack words the caller pushed."""
    return tuple(0x33000000 + seed * 17 + 4 * index for index in range(ARGC))


def fixed_cases():
    """(seed,): four seeds of their own, since the caller pushes no words"""
    return ((0,), (1,), (2,), (3,))


def random_case(rng):
    """A seed of its own."""
    return (rng.getrandbits(16),)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (seed,) = case
    incoming = incoming_of(seed)
    words = words_of(seed)
    if mutation == "args_swapped":
        seen = tuple(reversed(words))
    elif mutation == "arg_zero" and words:
        seen = (0,) + words[1:]
    else:
        seen = words
    shift = -4 if mutation == "pushes_a_word" else (4 if mutation == "pops_a_word" else 0)
    handed = (tuple(seen) + (0, 0))[:2]
    target = (ENTRY_ESP + shift, *handed,
              0 if mutation == "ecx_lost" else incoming["ecx"],
              0 if mutation == "edx_lost" else incoming["edx"])
    below = pattern(WINDOW, seed)
    if mutation == "below_written":
        below = dword(0) + below[4:]
    above = (dword(emu.RET_MAGIC) + b"".join(dword(word) for word in words)
             + dword(ABOVE_SENTINEL))
    if mutation == "above_written":
        above = above[:-4] + dword(0)
    return {**{name: value for name, value in incoming.items()},
            "target": target, "esp": ESP_AFTER_RET, "below": below, "above": above,
            "eax": 0 if mutation == "eax_zeroed" else SENTINEL}


OBSERVABLES = ("target", "eax", "esp", "below", "above", "ebx", "esi", "edi", "ebp")

MUTATIONS = ("pushes_a_word", "pops_a_word", "ecx_lost", "edx_lost", "eax_zeroed",
             "below_written", "above_written")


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
    """One emulator; each case refills the stack region under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.seen = ()
        machine.hook(TARGET, self.target_call, 0)

    def target_call(self, machine):
        """Record what the jump handed over, then answer with the sentinel."""
        mu = machine.mu
        self.seen = (mu.reg_read(UC_X86_REG_ESP), machine.arg(0) if ARGC else 0,
                     machine.arg(1) if ARGC > 1 else 0,
                     mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX))
        return SENTINEL

    def run(self, case):
        """(seed,): call the thunk and read back what it left."""
        (seed,) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.seen = ()
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP + ABOVE, dword(ABOVE_SENTINEL))
        machine.call(FUNC, *words_of(seed), regs=incoming, limit=CALL_LIMIT)
        result = {"target": self.seen,
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE + 4)),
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
