# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared by the server skill start / do oracles that plant their own Skills rows (skill_fire_dos.py and kin): not
run by itself. No MPQs are read; the rows are made up, and the calcs the callers hook answer by the calc's number."""
import contextlib
import io
import sys

from unicorn import UcError

RECORD_SIZE, SKILL_COUNT, TABLE_SIZE = 0x23C, 0x200, 0xC00
DATA_TABLE = 0x744304


class Rig:
    """game.exe with an empty Skills table of its own."""
    def __init__(self):
        """Plant the data table's counts and rows."""
        import emu
        self.e = e = emu.Emu()
        self.tables, self.skills = e.alloc(TABLE_SIZE), e.alloc(RECORD_SIZE * SKILL_COUNT)
        e.w32(DATA_TABLE, self.tables)
        e.w32(self.tables + 0xB98, self.skills)
        e.w32(self.tables + 0xBA0, SKILL_COUNT)
        e.w32(self.tables + 0xB6C, 0x400)     # Missiles rows
        e.w32(self.tables + 0xC4, 0x100)      # States rows
        e.w32(self.tables + 0xBC0, 0x200)     # Overlay rows
        e.w32(self.tables + 0xBD4, 0x200)     # ItemStatCost rows

    def row(self, skill):
        """Skills row `skill`'s address."""
        return self.skills + skill * RECORD_SIZE

    def word(self, address, value):
        """Write one 16-bit value."""
        self.e.mu.mem_write(address, (value & 0xFFFF).to_bytes(2, "little"))

    def byte(self, address, value):
        """Write one byte."""
        self.e.mu.mem_write(address, bytes([value & 0xFF]))

    def reg(self, name):
        """A register's value: "ecx" or "edx"."""
        from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
        return self.e.mu.reg_read({"ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX}[name])


def read(path):
    """The case lines of a file."""
    with open(path, encoding="utf-8") as cases:
        return [line.split() for line in cases if line.strip()]


def capture(gen, count, seed):
    """`count` cases from `seed`, as `gen` prints them."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        gen(count, seed)
    return [line.split() for line in out.getvalue().splitlines()]


def mutated(oracle, address, old, new):
    """Patch game.exe's bytes at `address`, checking they were `old` first."""
    found = oracle.e.read(address, len(old))
    if found != old:
        raise SystemExit(f"mutant at {address:#x}: found {found.hex()}, not {old.hex()}")
    oracle.e.mu.mem_write(address, new)
    oracle.e.mu.ctl_flush_tb()


def check_mutants(make, cases, mutants):
    """Each mutant patches game.exe's code; some case that runs to its end must answer differently.
    One the emulator stops doesn't count."""
    baseline = make()
    plain = [baseline.run(case) for case in cases]
    for name, address, old, new in mutants:
        oracle = make()
        mutated(oracle, address, old, new)
        caught = 0
        for case, expected in zip(cases, plain, strict=True):
            with contextlib.suppress(RuntimeError, UcError):     # a patched body may fault: no answer to compare
                caught += oracle.run(case) != expected
        if not caught:
            raise SystemExit(f"mutant not caught: {name}")
        print(f"caught: {name}")


def main(doc, script, gen, make, mutants, mutation_cases=(200, 1)):
    """The shared command line: gen N SEED, game FILE, inc N SEED, --mutation-check."""
    args = sys.argv[1:]
    if args[:1] == ["gen"] and len(args) == 3:
        gen(int(args[1]), int(args[2]))
    elif args[:1] == ["game"] and len(args) == 2:
        oracle = make()
        for case in read(args[1]):
            print(oracle.run(case))
    elif args[:1] == ["inc"] and len(args) == 3:
        oracle = make()
        print(f"// Made by tools/emu/{script} inc {args[1]} {args[2]}: {{case line, game.exe's `game` line}}.")
        for case in capture(gen, int(args[1]), int(args[2])):
            print(f'{{ "{" ".join(case)}", "{oracle.run(case)}" }},')
    elif args == ["--mutation-check"]:
        check_mutants(make, capture(gen, *mutation_cases), mutants)
    else:
        sys.exit(doc)
