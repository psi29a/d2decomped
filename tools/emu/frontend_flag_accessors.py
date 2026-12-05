# SPDX-License-Identifier: GPL-3.0-or-later
"""The front-end flag accessors of game.exe 1.14d, against a model from their disassembly.

Run: cd tools/emu && .venv/bin/python frontend_flag_accessors.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043b820
# gaps-runs: FUN_0043b830
# gaps-runs: FUN_0043b840

Each row is a small no-argument accessor of a front-end flag dword; the flags are the
two dwords 0x0077ac04 and 0x0077ac08 that frontend-mainmenus.md reads as the create
cancel and the logged-in state. The bytes below come from DumpBytes on 2026-12-05:

  FUN_0043b820  c7 05 04 ac 77 00 00 00 00 00 c3   MOV dword ptr [0x0077ac04],0; RET
              Eleven bytes: the flag is cleared, EAX keeps whatever the caller had, no
              frame and a plain RET. One call site, 0x4374fe (XrefsTo, 2026-12-05), where
              Ghidra holds no function: the code there calls FUN_00436ad0, tests
              DAT_007799b4 and jumps over the call when it is nonzero.
  FUN_0043b830  a1 04 ac 77 00 c3                  MOV EAX,[0x0077ac04]; RET
              Six bytes: the flag is read into EAX and nothing is written. One call site,
              0x437528 (XrefsTo, 2026-12-05), in the same unmapped region: the answer is
              tested and a nonzero one reaches the call through [DAT_0077abf0]+0x10.
  FUN_0043b840  a1 08 ac 77 00 c3                  MOV EAX,[0x0077ac08]; RET
              The same six bytes on the flag next door. One call site, FUN_00435330 at
              0x435354 (XrefsTo, 2026-12-05): the answer is tested and a zero one skips
              the call to FUN_0043b9a0.

The claim, run against game.exe's own code:
  - the flag dword holds 0 after the call, whatever it held before, and the incoming EAX
    comes back unchanged;
  - the 0x40 bytes watched around the flags and a heap buffer keep the bytes the case put
    there, so nothing beside the flag is written;
  - ESP ends one word above where the call started and EIP lands on emu.RET_MAGIC.

The mutants patch the functions' own bytes: store_one and store_to_neighbour change what
is stored, wrong_flag and return_zero change what the getter answers, and the stub mutants
(eax_cleared, nothing_stored, flag_written, extra_word_popped, never_returns) keep the
correct answer and break one of the other conditions.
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
# (function, name, kind, the flag dword it acts on)
FUNCS = ((0x43B820, "frontend_flag_77ac04_clear", "clear", 0x77AC04),
         (0x43B830, "frontend_flag_77ac04_get", "get", 0x77AC04),
         (0x43B840, "frontend_flag_77ac08_get", "get", 0x77AC08))
ROWS = {func: (name, kind, flag) for func, name, kind, flag in FUNCS}
STOCK = {0x43B820: b"\xc7\x05\x04\xac\x77\x00\x00\x00\x00\x00\xc3",
         0x43B830: b"\xa1\x04\xac\x77\x00\xc3",
         0x43B840: b"\xa1\x08\xac\x77\x00\xc3"}
# The flag next door: a read or a write aimed there is a wrong-address bug.
NEIGHBOUR = {0x77AC04: 0x77AC08, 0x77AC08: 0x77AC04}
WATCH_AT = 0x77ABF0                          # the watched window holding both flags
WATCH = 0x40
SCRATCH = 0x80                               # bytes of heap buffer nothing may touch
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ESP_AFTER_RET = SP_INIT                      # the plain RET over the return address
# The value the store mutants write, and the padding they may not touch.
ONE = 1
WRITER = 0x00ABCDEF
MUTATIONS = {
    "clear": ("store_one", "store_to_neighbour", "eax_cleared", "nothing_stored",
              "extra_word_popped", "never_returns"),
    "get": ("wrong_flag", "return_zero", "flag_written", "extra_word_popped",
            "never_returns"),
}


def pattern(size, seed):
    """A block with no zero byte in it, so a planted write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator: the function's bytes are checked against the measurement here."""

    def __init__(self, exe, func, mutation=None):
        self.machine = emu.Emu(exe)
        stock = STOCK[func]
        if bytes(self.machine.read(func, len(stock))) != stock:
            raise SystemExit(f"FUN_{func:08x} is not the {len(stock)} bytes the oracle rebuilds")
        self.func, self.mutation = func, mutation
        self.scratch = self.machine.alloc(SCRATCH)
        self.stub = emu.STUB + 16 * (len(self.machine.slots) + 8)
        if self.stub >= emu.RET_MAGIC:
            raise SystemExit("no stub slot left for the mutant code")
        if mutation is not None:
            self.plant()

    def plant(self):
        """Patch the function the way the mutation names."""
        machine, func, stock = self.machine, self.func, STOCK[self.func]
        flag = ROWS[func][2]
        neighbour = NEIGHBOUR[flag]
        mutation = self.mutation
        if mutation == "store_one":
            machine.mu.mem_write(func, stock[:6] + ONE.to_bytes(4, "little") + stock[10:])
        elif mutation == "store_to_neighbour":
            machine.mu.mem_write(func, stock[:2] + neighbour.to_bytes(4, "little") + stock[6:])
        elif mutation == "wrong_flag":
            machine.mu.mem_write(func, b"\xa1" + neighbour.to_bytes(4, "little") + b"\xc3")
        elif mutation == "return_zero":
            machine.mu.mem_write(func, b"\x31\xc0\xc3" + stock[3:])
        elif mutation == "never_returns":
            machine.mu.mem_write(func, b"\xeb\xfe" + stock[2:])
        else:
            code = {"eax_cleared": b"\x31\xc0" + stock,
                    "nothing_stored": b"\x90" * len(stock),
                    "flag_written": (stock[:5] + b"\xc7\x05" + flag.to_bytes(4, "little")
                                     + WRITER.to_bytes(4, "little") + b"\xc3"),
                    "extra_word_popped": stock[:-1] + b"\xc2\x04\x00"}[mutation]
            machine.mu.mem_write(self.stub, code)
            machine.mu.mem_write(func,
                                 b"\xe9" + (self.stub - (func + 5)).to_bytes(4, "little", signed=True))

    def run(self, case):
        """(flag_in, neighbour, eax_in, seed): call the function, return what it did."""
        flag_in, neighbour, eax_in, seed = case
        machine = self.machine
        flag = ROWS[self.func][2]
        image = bytearray(pattern(WATCH, seed & 0x7F))
        offset = flag - WATCH_AT
        image[offset:offset + 4] = flag_in.to_bytes(4, "little")
        machine.mu.mem_write(WATCH_AT, bytes(image))
        machine.w32(NEIGHBOUR[flag], neighbour)
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(self.func, regs={"eax": eax_in}, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "watch": bytes(machine.read(WATCH_AT, WATCH)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
        }


def fixed_cases():
    """(flag_in, neighbour, eax_in, seed): the first case holds a value that is
    neither 0 nor 1, so a store of 1 and a store of 0 both differ from it; then the
    two ends of the range, a case where the flag and its neighbour agree, and the
    sign extremes."""
    return [
        (0x7FFFFFFF, 0x80000000, 0x7FFFFFFF, 0),
        (0, 0xFFFFFFFF, 0, 1),
        (1, 0, 1, 2),
        (0xFFFFFFFF, 1, 0xFFFFFFFF, 3),
        (0x80000000, 0x7FFFFFFF, 0x80000000, 4),
        (0x1234, 0x1234, 0x1234, 5),
    ]


def random_case(rng):
    """A flag, a neighbour that differs from it and an incoming EAX from the range."""
    flag = rng.getrandbits(32)
    neighbour = (flag + rng.getrandbits(8) + 1) & 0xFFFFFFFF
    return (flag, neighbour, rng.getrandbits(32), rng.getrandbits(8))


def model(func, case):
    """What the disassembly says the call leaves behind: the flag cleared, EAX as it
    came in, one word popped, and the watched window with only the flag changed."""
    flag_in, neighbour, eax_in, seed = case
    _, kind, flag = ROWS[func]
    image = bytearray(pattern(WATCH, seed & 0x7F))
    offset = flag - WATCH_AT
    image[offset:offset + 4] = (0 if kind == "clear" else flag_in).to_bytes(4, "little")
    neighbour_offset = NEIGHBOUR[flag] - WATCH_AT
    image[neighbour_offset:neighbour_offset + 4] = neighbour.to_bytes(4, "little")
    return {
        "eax": eax_in if kind == "clear" else flag_in,
        "esp": ESP_AFTER_RET,
        "ebp": 0,
        "watch": bytes(image),
        "scratch": pattern(SCRATCH, (seed + 1) & 0x7F),
    }


OBSERVABLES = ("eax", "esp", "ebp", "watch", "scratch")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, bytes):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got=0x{got:08x} want=0x{want:08x}"


def check(exe, func, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe), func, mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(func, case)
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
    for func, name, _, _ in FUNCS:
        difference = check(exe, func, args.seed, args.count)
        if difference:
            raise SystemExit(f"FAIL {difference}")
        print(f"ok: {args.count} cases for FUN_{func:08x} {name} ({fixed} of them fixed)")
        if args.mutation_check:
            for mutation in MUTATIONS[ROWS[func][1]]:
                caught = check(exe, func, args.seed, args.count, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught FUN_{func:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()