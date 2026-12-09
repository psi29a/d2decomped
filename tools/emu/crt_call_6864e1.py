# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00414200 of game.exe 1.14d, a one-word forwarder into FUN_006864e1,
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python crt_call_6864e1.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00414200

`FUN_00414200` is 19 bytes. `DumpBytes 0x414200 0x414220 16` on 2026-12-09:

    55 8b ec 8b 45 08 50 e8 d5 22 27 00 83 c4 04 5d c2 04 00 cc cc cc

so the body is `PUSH EBP`, `MOV EBP,ESP`, `MOV EAX,[EBP+0x8]`, `PUSH EAX`,
`CALL 0x006864e1`, `ADD ESP,0x4`, `POP EBP` and `RET 0x4`, with thirteen `cc`
bytes of padding before the next function at 0x414220. The wrapper puts its one
stack word on the stack as well as leaving it in `EAX`, takes it back off with
the `ADD ESP`, and lets the `RET 0x4` clean the caller's word.

The callee reads its argument at `[ESP+0x8]`, that is one word above its own
return address, so the `PUSH` is what feeds it. `XrefsTo 0x6864e1` on 2026-12-09
lists three callers: this wrapper and the calls at 0x46dc79 (`d2d_gfx_find_by_name`)
and 0x46dcfa (`d2d_gfx_cof_file_load`). crt.md's start-up section documents the
pattern this address belongs to: `*_errno() = 0x16` (`EINVAL`), then
`_invalid_parameter(0, 0, 0, 0, 0)`. The callee is out of scope here, so the
oracle hooks it: it records the return address, the word above it and the three
registers, and returns a sentinel. `XrefsTo 0x414200` lists two calls, both
inside `FUN_0060fc40` (0x60fca7 and 0x60fcdc).

The observables of a case: the five words the callee is entered with (return
address, the pushed word, `EAX`, `ECX`, `EDX`), the `EAX` the wrapper returns,
`EBP` once `POP EBP` has run, the dword the `PUSH EBP` left and the dword the
`PUSH EAX` left, the ESP the `RET 0x4` leaves, the 16 bytes under the entry ESP
(whose last three words are the call's return address, the pushed word and the
pushed `EBP`) and the 16 bytes at the entry ESP. `--mutation-check` plants one
defect at a time in the model: an `EAX` or a pushed word it would get wrong
(`eax_not_loaded`, `pushed_from_ecx`), registers it would drop (`ecx_lost`,
`edx_lost`), a frame it would misreport (`ebp_not_restored`, `frame_untouched`),
a return value it would lose (`return_value_lost`), an ESP it would misreport
(`add_skipped`) and writes it would make around the frame (`below_written`,
`above_written`).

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
FUNC = 0x00414200
CALLEE = 0x006864E1
STOCK = ((FUNC, "558bec8b450850e8d522270083c4045dc20400", "body"),
         (FUNC + 19, "cc" * 13, "padding"))
SENTINEL = 0x5EED0000
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                # emu.call pushes the return word and the argument
ESP_AFTER_RET = ENTRY_ESP + 8          # the RET pops it, RET 0x4 the argument
CALL_RET = FUNC + 12                   # 0x41420c, the address the CALL pushes
FRAME = ENTRY_ESP - 4                  # where PUSH EBP writes
PUSHED = ENTRY_ESP - 8                 # where PUSH EAX writes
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
    """The words the callee is entered with, then EAX, ECX and EDX."""
    eax = 0 if mutation == "eax_not_loaded" else word
    pushed = (incoming["ecx"] & M32) if mutation == "pushed_from_ecx" else (word & M32)
    ecx = 0 if mutation == "ecx_lost" else incoming["ecx"]
    edx = 0 if mutation == "edx_lost" else incoming["edx"]
    return (CALL_RET, pushed, eax & M32, ecx & M32, edx & M32)


def model(case, mutation=None):
    """What the wrapper should do, from the disassembly and the case inputs only."""
    (seed, word) = case
    incoming = incoming_of(seed)
    below = (pattern(STACK_WINDOW, seed)[:4] + dword(CALL_RET) + dword(word)
             + dword(incoming["ebp"]))
    if mutation == "below_written":
        below = dword(0) + below[4:]
    frame = dword(incoming["ebp"])
    if mutation == "frame_untouched":
        frame = pattern(4, seed)
    pushed = dword((incoming["ecx"] & M32) if mutation == "pushed_from_ecx" else word)
    above = (dword(emu.RET_MAGIC) + dword(word) + pattern(STACK_WINDOW, seed)[8:])
    if mutation == "above_written":
        above = dword(0) + above[4:]
    registers = dict(incoming)
    registers["eax"] = 0 if mutation == "return_value_lost" else SENTINEL
    registers["ebp"] = FRAME if mutation == "ebp_not_restored" else incoming["ebp"]
    shift = 4 if mutation == "add_skipped" else 8
    return {**registers, "handed": handed_of(incoming, word, mutation), "frame": frame,
            "pushed": pushed, "esp": ENTRY_ESP + shift, "below": below, "above": above}


OBSERVABLES = ("handed", "frame", "pushed", "below", "above", "esp", "eax", "ebx",
               "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("eax_not_loaded", "pushed_from_ecx", "ecx_lost", "edx_lost",
             "ebp_not_restored", "frame_untouched", "return_value_lost", "add_skipped",
             "below_written", "above_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "frame", "pushed"):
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
        self.seen = (machine.r32(esp), machine.r32(esp + 4), mu.reg_read(UC_X86_REG_EAX),
                     mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX))
        return SENTINEL

    def run(self, case):
        """(seed, word): call the wrapper and read back what it left."""
        (seed, word) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        self.seen = None
        machine.call(FUNC, word, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={name: incoming[name]
                           for name in ("eax", "ebx", "esi", "edi", "ebp")},
                     limit=CALL_LIMIT)
        result = {"handed": self.seen,
                  "frame": bytes(mu.mem_read(FRAME, 4)),
                  "pushed": bytes(mu.mem_read(PUSHED, 4)),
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} crt_call_6864e1 "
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