# SPDX-License-Identifier: GPL-3.0-or-later
"""CharSel.cpp's small no-argument accessors in stock game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python char_select_accessors.py --exe /path/to/game.exe [--mutation-check]
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00437d00

FUN_00437d00 hands out the address of a data block. Its six bytes are
b8 40 9a 77 00 c3 (DumpBytes, 2026-12-05): MOV EAX,0x00779a40 then RET, so the
function takes no argument, reads no memory, writes no memory and cleans nothing.
The block it names holds zero bytes in the shipped image over the 0x40 bytes dumped
at 0x00779a40 (same run). Two call sites reference it, both inside FUN_00435e10
(XrefsTo, 2026-12-05): at 0x435e19 the answer becomes ECX of FUN_00432480 with
EDX zeroed, and at 0x4360b3 it is pushed as the second argument of FUN_004135d0
after 0x7fffffff.

The claim, run against game.exe's own code:
  - EAX comes back as 0x00779a40 whatever the incoming EAX held (the cases preload
    a decoy, so a function that passed its EAX through would differ);
  - the block around 0x00779a40 and a scratch buffer keep the bytes the case put
    there, so the function writes nothing;
  - ESP ends one word above where the call started: the RET pops the return
    address and cleans no argument;
  - EIP lands on emu.RET_MAGIC, the function returned.

The function has no argument and no branch, so the cases vary what the checks can
see: the decoy EAX, and the dword left in the block (zero, all ones, the immediate
itself, or the case pattern that holds no zero byte). The mutants patch the six
bytes themselves: return_zero, neighbour_dword and reads_the_block change the
answer, store_at_target and extra_word_popped are trampolines that keep the answer
and break the two side conditions, and never_returns loops inside the function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNCS = ((0x437D00, "char_select_block_addr"),)
FUNC = 0x437D00                           # the function the rows below describe
STOCK = b"\xb8\x40\x9a\x77\x00\xc3"       # MOV EAX,0x00779a40; RET
TARGET = 0x779A40                         # the block the immediate names
WATCH = 0x40                              # bytes watched around TARGET
SCRATCH = 0x80                            # bytes of heap buffer nothing may touch
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ESP_AFTER_RET = SP_INIT                    # the plain RET over the return address
# The decoys: the two ends of the unsigned range and both sides of the signed one.
EAX_IN = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
# What the case leaves in the block: nothing (the pattern), zero, all ones, and
# the immediate itself, so the value check is not carried by one sentinel alone.
SENTINELS = (None, 0, 0xFFFFFFFF, TARGET)
# store_at_target writes this; its zero byte cannot occur in a pattern.
WRITER = 0x00ABCDEF
MUTATIONS = ("return_zero", "neighbour_dword", "reads_the_block",
             "store_at_target", "extra_word_popped", "never_returns")


def pattern(size, seed):
    """A block with no zero byte in it, so a planted write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def trampoline(mutation):
    """(bytes, kind): the replacement code of a mutant, or None for a six-byte patch."""
    if mutation == "return_zero":
        return b"\x31\xc0\xc3\x90\x90\x90", None
    if mutation == "neighbour_dword":
        return b"\xb8\x44\x9a\x77\x00\xc3", None
    if mutation == "reads_the_block":
        return b"\xa1\x40\x9a\x77\x00\xc3", None
    if mutation == "never_returns":
        return b"\xb8\x40\x9a\x77\x00\xeb\xf9", None
    if mutation == "store_at_target":
        code = (b"\xc7\x05" + TARGET.to_bytes(4, "little") + WRITER.to_bytes(4, "little")
                + b"\xb8" + TARGET.to_bytes(4, "little") + b"\xc3")
        return None, code
    if mutation == "extra_word_popped":
        code = b"\xb8" + TARGET.to_bytes(4, "little") + b"\xc2\x04\x00"
        return None, code
    raise SystemExit(f"unknown mutation {mutation}")


class Rig:
    """One emulator, its watched block, its scratch buffer and its mutant code."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        self.watch_at = TARGET - WATCH // 2
        self.scratch = self.machine.alloc(SCRATCH)
        # A mutant that needs more than six bytes gets a stub past the import slots.
        self.stub = emu.STUB + 16 * (len(self.machine.slots) + 8)
        if self.stub >= emu.RET_MAGIC:
            raise SystemExit("no stub slot left for the mutant code")
        self.machine.mu.mem_write(FUNC, STOCK)
        if mutation is not None:
            self.plant(mutation)

    def plant(self, mutation):
        """Replace the six bytes of FUN_00437d00 with the mutant's code."""
        inline, stub = trampoline(mutation)
        if inline is not None:
            self.machine.mu.mem_write(FUNC, inline)
            return
        self.machine.mu.mem_write(self.stub, stub)
        self.machine.mu.mem_write(FUNC,
                                  b"\xe9" + (self.stub - (FUNC + 5)).to_bytes(4, "little", signed=True))

    def run(self, case):
        """(eax_in, sentinel, seed): call the function, return what it did."""
        eax_in, sentinel, seed = case
        machine = self.machine
        machine.mu.mem_write(self.watch_at, pattern(WATCH, seed & 0x7F))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        if sentinel is not None:
            machine.w32(TARGET, sentinel)
        machine.call(FUNC, regs={"eax": eax_in}, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "watch": bytes(machine.read(self.watch_at, WATCH)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
        }


def fixed_cases():
    """(eax_in, sentinel, seed): each decoy over each block content, then the two
    sign extremes over a block that holds the immediate itself."""
    cases = [(eax, sentinel, index)
             for index, (eax, sentinel) in enumerate(
                 (eax, sentinel) for eax in EAX_IN for sentinel in SENTINELS)]
    cases += [
        (0x80000000, TARGET, 200),
        (0xFFFFFFFF, TARGET, 201),
        (TARGET, 0, 202),
    ]
    return cases


def random_case(rng):
    """A decoy from the whole 32-bit range over a block content chosen at random."""
    return (rng.getrandbits(32), rng.choice(SENTINELS), rng.getrandbits(8))


def model(case):
    """What the disassembly says the function leaves behind: the immediate in EAX,
    EBP as the call left it, one word popped, and both watched regions unchanged."""
    eax_in, sentinel, seed = case
    watch = bytearray(pattern(WATCH, seed & 0x7F))
    offset = TARGET - (TARGET - WATCH // 2)
    if sentinel is not None:
        watch[offset:offset + 4] = sentinel.to_bytes(4, "little")
    return {
        "eax": TARGET,
        "esp": ESP_AFTER_RET,
        "ebp": 0,
        "watch": bytes(watch),
        "scratch": pattern(SCRATCH, (seed + 1) & 0x7F),
    }


# EIP is compared on its own line after the loop, so a run that did not return says so.
OBSERVABLES = ("eax", "esp", "ebp", "watch", "scratch")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("watch", "scratch"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got=0x{got:08x} want=0x{want:08x}" if isinstance(got, int) else f"got={got!r} want={want!r}"


def check(func, name, exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{func:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{func:08x} did not return: eip={got['eip']:08x}"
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
    for func, name in FUNCS:
        difference = check(func, name, exe, args.seed, args.count)
        if difference:
            raise SystemExit(f"FAIL {difference}")
        print(f"ok: {args.count} cases for FUN_{func:08x} {name} ({fixed} of them fixed)")
        if args.mutation_check:
            for mutation in MUTATIONS:
                caught = check(func, name, exe, args.seed, args.count, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught FUN_{func:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()