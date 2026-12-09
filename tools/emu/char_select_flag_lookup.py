# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00438030 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python char_select_flag_lookup.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00438030

The 28 bytes of FUN_00438030 (DumpBytes, 2026-12-05) are a bound, a byte table and a
two-entry jump table that sits right behind the code:

    0x438030  83 f8 09             CMP EAX,0x9
    0x438033  77 11                JA 0x438046            ; unsigned above 9
    0x438035  0f b6 80 54 80 43 00 MOVZX EAX,byte ptr [EAX + 0x438054]
    0x43803c  ff 24 85 4c 80 43 00 JMP dword ptr [EAX*4 + 0x43804c]
    0x438043  33 c0 c3             XOR EAX,EAX; RET       ; table entry 0
    0x438046  b8 01 00 00 00 c3    MOV EAX,1; RET         ; table entry 1, and the default

The jump table 0x43804c holds two dwords, 0x00438043 and 0x00438046, and the byte
table 0x438054 holds ten bytes 00 00 01 01 01 01 00 01 01 00. So the answer is the
table byte for EAX 0..9 and 1 for any EAX above 9. No argument is read off the stack,
the function keeps no frame and its RET cleans nothing. One call site references it,
inside FUN_00439210 at 0x439490 (XrefsTo, 2026-12-05): there the argument is the
zero-extended byte at +0x320 of the record in ECX, and the answer picks 8 or 9.

The claim, run against game.exe's own code:
  - EAX comes back as the table byte for 0..9 and as 1 above 9; the ten in-range
    values and both sides of the bound (9 and 10) are fixed cases;
  - the code bytes, the jump table and the byte table keep the bytes measured here,
    and a heap buffer keeps its pattern, so the function writes nothing;
  - ESP ends one word above where the call started and EIP lands on emu.RET_MAGIC.

The mutants patch the code or the tables: table_zeroed and table_default_one rewrite
the ten table bytes, bound_off_by_one moves the bound to 8, default_zero turns the
default arm into a 0, table_written is a trampoline that stores into the padding
behind the tables while answering correctly, extra_word_popped is a trampoline whose
default arm cleans a word, and never_returns loops inside the function.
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
FUNC = 0x438030
NAME = "char_select_flag_lookup"
# The 28 bytes of the function, then the two dwords at 0x43804c and the ten bytes
# at 0x438054, measured by DumpBytes on 2026-12-05.
STOCK = (b"\x83\xf8\x09\x77\x11\x0f\xb6\x80\x54\x80\x43\x00\xff\x24\x85\x4c\x80\x43"
         b"\x00\x33\xc0\xc3\xb8\x01\x00\x00\x00\xc3")
JMP_TABLE = 0x43804C
JUMP_STOCK = (0x00438043, 0x00438046)
BYTE_TABLE = 0x438054
TABLE_STOCK = (0, 0, 1, 1, 1, 1, 0, 1, 1, 0)
BOUND = 9                                  # CMP EAX,0x9 / JA: 0..9 take the table
DEFAULT = 1                                # MOV EAX,1 on the other arm
# The watched region: the two jump-table dwords, the ten table bytes and the two
# 0xcc padding bytes behind them (0x43804c..0x43805f), as measured here.
TABLES_STOCK = (b"\x43\x80\x43\x00\x46\x80\x43\x00" + bytes(TABLE_STOCK) + b"\xcc\xcc")
WATCH = len(TABLES_STOCK)
SCRATCH = 0x80                             # bytes of heap buffer nothing may touch
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ESP_AFTER_RET = SP_INIT                    # the plain RET over the return address
# Where table_written stores, inside the watched range and behind the tables.
PAD = 0x43805E
MUTATIONS = ("table_zeroed", "table_default_one", "bound_off_by_one",
             "default_zero", "table_written", "extra_word_popped", "never_returns")


def pattern(size, seed):
    """A block with no zero byte in it, so a planted write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator: the function and its two tables are checked against the bytes
    measured here, then a mutant may replace the code or a table."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for address, stock in ((FUNC, STOCK), (JMP_TABLE, b"".join(
                value.to_bytes(4, "little") for value in JUMP_STOCK)),
                (BYTE_TABLE, bytes(TABLE_STOCK))):
            if bytes(machine.read(address, len(stock))) != stock:
                raise SystemExit(f"FUN_{FUNC:08x} at {address:#08x} is not the bytes the oracle rebuilds")
        self.scratch = machine.alloc(SCRATCH)
        self.stub = emu.STUB + 16 * (len(machine.slots) + 8)
        if self.stub >= emu.RET_MAGIC:
            raise SystemExit("no stub slot left for the mutant code")
        if mutation is not None:
            self.plant(mutation)

    def plant(self, mutation):
        """Patch the function's code or tables the way the mutant names."""
        machine = self.machine
        if mutation == "table_zeroed":
            machine.mu.mem_write(BYTE_TABLE, bytes(len(TABLE_STOCK)))
        elif mutation == "table_default_one":
            machine.mu.mem_write(BYTE_TABLE, bytes([DEFAULT]) * len(TABLE_STOCK))
        elif mutation == "bound_off_by_one":
            machine.mu.mem_write(FUNC, b"\x83\xf8\x08" + STOCK[3:])
        elif mutation == "default_zero":
            machine.mu.mem_write(FUNC, STOCK[:0x438046 - FUNC]
                                 + b"\x31\xc0\x90\x90\x90" + STOCK[0x438046 - FUNC + 5:])
        elif mutation == "table_written":
            self.trampoline(b"\xc6\x05" + PAD.to_bytes(4, "little") + b"\x00" + STOCK)
        elif mutation == "extra_word_popped":
            self.trampoline(STOCK[:-1] + b"\xc2\x04\x00")
        elif mutation == "never_returns":
            machine.mu.mem_write(FUNC, b"\xeb\xfe" + STOCK[2:])
        else:
            raise SystemExit(f"unknown mutation {mutation}")

    def trampoline(self, code):
        """Run `code` from a stub instead: the five-byte jump leaves the rest of the
        six bytes of the first instruction unused."""
        self.machine.mu.mem_write(self.stub, code)
        self.machine.mu.mem_write(FUNC,
                                  b"\xe9" + (self.stub - (FUNC + 5)).to_bytes(4, "little", signed=True))

    def run(self, index, seed):
        machine = self.machine
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, seed & 0x7F))
        machine.call(FUNC, regs={"eax": index}, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "tables": bytes(machine.read(JMP_TABLE, WATCH)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
        }


def fixed_cases():
    """Every in-range index 0..9, then both sides of the bound and the ends of the
    32-bit range: 9 is the last index the table answers and 10 the first it refuses."""
    return list(range(BOUND + 1)) + [BOUND + 1, BOUND + 2, 0x7FFFFFFF,
                                     0x80000000, 0xFFFFFFFF]


def random_case(rng):
    """Four cases out of five take the table arm with an index in 0..9, the fifth a
    value above the bound."""
    if rng.randrange(5):
        return rng.randrange(BOUND + 1)
    return rng.choice([BOUND + 1, 0x8000, 0x7FFFFFFF, rng.getrandbits(32)])


def model(index, seed):
    """What the disassembly says the function leaves behind: the table byte for
    0..BOUND, the default above it, one word popped, and both watched regions as
    the case left them."""
    return {
        "eax": TABLE_STOCK[index] if index <= BOUND else DEFAULT,
        "esp": ESP_AFTER_RET,
        "ebp": 0,
        "tables": TABLES_STOCK,
        "scratch": pattern(SCRATCH, seed & 0x7F),
    }


OBSERVABLES = ("eax", "esp", "ebp", "tables", "scratch")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, bytes):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got=0x{got:08x} want=0x{want:08x}"


def check(func, exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, index in enumerate(cases):
        got = rig.run(index, number)
        want = model(index, number)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{func:08x} index={index} {key}: "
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
    difference = check(FUNC, exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(FUNC, exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()