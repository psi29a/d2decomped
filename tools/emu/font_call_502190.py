# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005023a0 of game.exe 1.14d, a one-word forwarder into FUN_00502190,
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python font_call_502190.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005023a0

`FUN_005023a0` is 15 bytes plus one `cc`. `DumpBytes 0x5023a0 0x5023c0 16` on
2026-12-09:

    55 8b ec 8b 45 08 e8 e5 fd ff ff 5d c2 04 00 cc

so the body is `PUSH EBP`, `MOV EBP,ESP`, `MOV EAX,[EBP+0x8]`,
`CALL 0x00502190`, `POP EBP` and `RET 0x4`, and the `cc` is the padding before
the next function at 0x5023b0. The wrapper loads its one stack word into `EAX`
and leaves `ECX` and `EDX` as it found them, so the callee takes three inputs
and the wrapper supplies the first one.

`XrefsTo 0x502190` on 2026-12-09 lists one reference, the `UNCONDITIONAL_CALL`
at 0x5023a6 inside this wrapper, and `XrefsTo 0x5023a0` lists nothing at all:
no call and no address taken. `game-srcfiles.tsv` names `Src/D2WinFont.cpp` for
`FUN_005015f0` and `FUN_005028a0` around them, and both addresses sit inside
that run, so the module is the font one; the named neighbours are
`text_width_widest_line`, `text_width_first_line`, `text_height` and
`text_draw_clipped`. The callee itself is 227 bytes and out of scope here, so
the oracle hooks it: it records the `EAX`, `ECX` and `EDX` it is entered with
and the return address on the stack, and returns a sentinel.

The observables of a case: the four words the callee is entered with (the
return address, then `EAX`, `ECX`, `EDX`), the `EAX` the wrapper returns,
`EBP` once `POP EBP` has run, the dword the `PUSH EBP` left in the frame, the
ESP the `RET 0x4` leaves, the 16 bytes under the entry ESP (whose last two
words are the call's return address and the pushed `EBP`) and the 16 bytes
above it. `--mutation-check` plants one defect at a time in the model: an
`EAX` it would hand over wrongly (`eax_not_loaded`, `eax_from_ecx`), registers
it would drop (`ecx_lost`, `edx_lost`), a frame it would misreport
(`ebp_not_restored`, `frame_untouched`), a return value it would lose
(`return_value_lost`), an ESP it would misreport (`ret_cleans_nothing`) and
writes it would make around the frame (`below_written`, `above_written`).

`d2d` has no counterpart of this forwarder (not compared).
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
FUNC = 0x005023A0
CALLEE = 0x00502190
STOCK = ((FUNC, "558bec8b4508e8e5fdffff5dc20400", "body"),
         (FUNC + 15, "cc", "padding"))
SENTINEL = 0x5EED0000
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                # emu.call pushes the return word and the argument
ESP_AFTER_RET = ENTRY_ESP + 8          # the bare RET pops the return word, RET 0x4 the argument
CALL_RET = FUNC + 11                  # 0x5023ab, the address the CALL pushes
FRAME = ENTRY_ESP - 4                 # where PUSH EBP writes
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the caller of the wrapper had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, word): five words of their own, the null one among them."""
    return ((0, 0), (1, 0x0074ADA0), (2, 0x12345678), (3, 0x80000000), (4, 0xFFFFFFF0))


def random_case(rng):
    """A seed and a stack word of its own."""
    return (rng.getrandbits(16), rng.getrandbits(32))


def handed_of(incoming, word, mutation):
    """The words the callee is entered with: return address, EAX, ECX, EDX."""
    eax = word
    if mutation == "eax_not_loaded":
        eax = 0
    elif mutation == "eax_from_ecx":
        eax = incoming["ecx"]
    ecx = 0 if mutation == "ecx_lost" else incoming["ecx"]
    edx = 0 if mutation == "edx_lost" else incoming["edx"]
    return (CALL_RET, eax & M32, ecx & M32, edx & M32)


def model(case, mutation=None):
    """What the wrapper should do, from the disassembly and the case inputs only."""
    (seed, word) = case
    incoming = incoming_of(seed)
    below = pattern(STACK_WINDOW, seed)[:8] + dword(CALL_RET) + dword(incoming["ebp"])
    frame = dword(incoming["ebp"])
    if mutation == "frame_untouched":
        frame = pattern(4, seed)
    if mutation == "below_written":
        below = dword(0) + below[4:]
    above = pattern(STACK_WINDOW, seed)
    if mutation == "above_written":
        above = dword(0) + above[4:]
    registers = dict(incoming)
    registers["eax"] = 0 if mutation == "return_value_lost" else SENTINEL
    registers["ebp"] = FRAME if mutation == "ebp_not_restored" else incoming["ebp"]
    shift = {"ret_cleans_nothing": 4}.get(mutation, 8)
    return {**registers, "handed": handed_of(incoming, word, mutation), "frame": frame,
            "esp": ENTRY_ESP + shift, "below": below, "above": above}


OBSERVABLES = ("handed", "frame", "below", "above", "esp", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp")

MUTATIONS = ("eax_not_loaded", "eax_from_ecx", "ecx_lost", "edx_lost", "ebp_not_restored",
             "frame_untouched", "return_value_lost", "ret_cleans_nothing",
             "below_written", "above_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; the callee stays hooked and each case rebuilds the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.seen = None
        machine.hook(CALLEE, self.record, 0)

    def record(self, machine):
        """The callee's stand-in: note what it was entered with, return the sentinel."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.seen = (machine.r32(esp), mu.reg_read(UC_X86_REG_EAX),
                     mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX))
        return SENTINEL

    def run(self, case):
        """(seed, word): call the wrapper and read back what it left."""
        (seed, word) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP + STACK_WINDOW, pattern(STACK_WINDOW, seed))
        self.seen = None
        machine.call(FUNC, word, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={name: incoming[name] for name in ("eax", "ebx", "esi", "edi", "ebp")},
                     limit=CALL_LIMIT)
        result = {"handed": self.seen,
                  "frame": bytes(mu.mem_read(FRAME, 4)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP + STACK_WINDOW, STACK_WINDOW)),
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} font_call_502190 "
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