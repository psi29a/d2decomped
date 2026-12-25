"""unit_path_pattern — game.exe 1.14d, FUN_00648580 (unit, SizeX; RET 8).

    cd tools/emu && .venv/bin/python unit_path_pattern.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00648580

The pattern a unit's collision takes from its SizeX, run for real with its
two callees (FUN_0063e860, FUN_00457490, and the table at 0x6eb3dc) and a
planted unit and MonStats table behind 0x744304 (count at +0xa80, rows of
0x1a8 bytes at the pointer at +0xa78). Read from the asm (2026-12-25): a
SizeX over 3 gives 1; else the table's 0, 1, 1, 2. A type 1 unit that
FUN_0063e860 takes (its class row's +0xd has bit 1 npc or bit 4 inTown, or
the unit's +0xc4 is negative: a player's pet, bit 31) and whose row's
+0xd bit 2 (interact; FUN_00457490 with EDX 9) is clear takes 1 -> 3 and
2 -> 4. FUN_005c07a0 sets +0xc4 bit 31 (0x5c0900) and then runs
FUN_00649ca0, which calls this with the path's SizeX (+0x44).

The oracle plants a 0x100-byte unit (type +0, class +4, flags +0xc4) and
a MonStats table of four rows, runs the function and claims the EAX and
that the unit and table stay as planted. `--mutation-check` flips one
expectation per defect, the fixed cases first so a probe reaches it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x648580
STOCK = bytes.fromhex("558BEC8B450C83F80377")
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
TABLE_PTR = 0x744304          # the pointer to the block with the MonStats table
UNIT_MEM = emu.HEAP + 0x60000  # the fake unit (0x100 bytes planted)
TABLES = emu.HEAP + 0x80000    # the block behind 0x744304 (+0xa78 rows, +0xa80 count)
ROWS = emu.HEAP + 0x90000      # the MonStats rows, 0x1a8 bytes each
ROW_COUNT = 4
ROW_SIZE = 0x1A8
SIZE_TABLE = (0, 1, 1, 2)      # DAT_006eb3dc
FLAGS_BYTE = 0xD               # the row's +0xd: 1 npc, 2 interact, 4 inTown


class CaseFailure(Exception):
    """A case whose run disagrees with the model."""


def _u32(value):
    """The value as an unsigned 32-bit word."""
    return value & MASK


def filler(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def build(machine, seed, **overrides):
    """Plant the unit, the rows and the table block, each patterned so a stray
    write shows, and return the case's config."""
    rng = random.Random(seed)
    cfg = {"null_unit": rng.choice((False,) * 15 + (True,)),
           "type": rng.choice((1,) * 8 + (0, 2, 4)),
           "cls": rng.choice((0, 1, 2, 3, 0xFFFFFFFF, 4, 0x7FFFFFFF)),
           "flags": rng.choice((0, 0x80000000, 0xC0000000, 0x7FFFFFFF, 0x402000E)),
           "row_flags": [rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 0xF8)) for _ in range(ROW_COUNT)],
           "size": rng.choice((0, 1, 2, 3, 4, 5, 0xFFFFFFFF)),
           "count": rng.choice((ROW_COUNT,) * 4 + (2, 1, 0))}
    cfg.update(overrides)
    machine.mu.mem_write(UNIT_MEM, filler(0x100, seed))
    machine.w32(UNIT_MEM + 0, _u32(cfg["type"]))
    machine.w32(UNIT_MEM + 4, _u32(cfg["cls"]))
    machine.w32(UNIT_MEM + 0xC4, _u32(cfg["flags"]))
    machine.mu.mem_write(ROWS, filler(ROW_COUNT * ROW_SIZE, seed + 1))
    for index, value in enumerate(cfg["row_flags"]):
        machine.mu.mem_write(ROWS + index * ROW_SIZE + FLAGS_BYTE, bytes((value,)))
    machine.mu.mem_write(TABLES, filler(0xB00, seed + 2))
    machine.w32(TABLES + 0xA78, ROWS)
    machine.w32(TABLES + 0xA80, _u32(cfg["count"]))
    machine.w32(TABLE_PTR, TABLES)
    return cfg


def expected(cfg, claim):
    """Replay the size gate, the table, the unit tests and the 1 -> 3, 2 -> 4
    step, one defect planted when `claim` names it."""
    size = _u32(cfg["size"])
    if size > 3 and claim != "size_gate_dropped":
        return 1
    pattern = SIZE_TABLE[size & 3]
    if claim == "size_table_flat":
        pattern = min(size & 3, 1)
    if cfg["null_unit"]:
        return pattern
    if _u32(cfg["type"]) != 1 and claim != "type_gate_dropped":
        return pattern
    cls = _u32(cfg["cls"])
    signed = cls - (1 << 32) if cls >= 0x80000000 else cls
    count = _u32(cfg["count"])
    if not (0 <= signed < count):
        return pattern
    row = cfg["row_flags"][signed]
    town = bool(row & 1) or bool(row & 4)
    if claim == "inTown_missing":
        town = bool(row & 1)
    if claim == "npc_missing":
        town = bool(row & 4)
    owned = bool(_u32(cfg["flags"]) & 0x80000000)
    if claim == "owned_bit_ignored":
        owned = False
    if claim == "owned_bit_wrong":
        owned = bool(_u32(cfg["flags"]) & 0x40000000)
    if not (town or owned):
        return pattern
    interact = bool(row & 2)
    if claim == "interact_ignored":
        interact = False
    if claim == "interact_inverted":
        interact = not interact
    if interact:
        return pattern
    if pattern == 1:
        return 3
    if pattern == 2:
        return 3 if claim == "two_to_three" else 4
    return pattern


def verify(machine, cfg, claim=None):
    """Run FUN_00648580 on the planted case and claim its EAX and an untouched unit and table."""
    unit = 0 if cfg["null_unit"] else UNIT_MEM
    unit_b, rows_b, table_b = machine.read(UNIT_MEM, 0x100), machine.read(ROWS, ROW_COUNT * ROW_SIZE), machine.read(TABLES, 0xB00)
    eax = machine.call(FUNC, unit, _u32(cfg["size"]), limit=CALL_LIMIT)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}")
    want = expected(cfg, claim)
    if _u32(eax) != want:
        raise CaseFailure(f"pattern: got {_u32(eax)} want {want} for {cfg}")
    if (machine.read(UNIT_MEM, 0x100), machine.read(ROWS, ROW_COUNT * ROW_SIZE), machine.read(TABLES, 0xB00)) != (unit_b, rows_b, table_b):
        raise CaseFailure("the unit or the table changed")


FIXED = [
    # the port's claim: bit 31 turns a plain row's 1 and 2 into a pet's 3 and 4
    ("pet_one", {"null_unit": False, "type": 1, "cls": 1, "flags": 0x80000000, "row_flags": [0, 0, 0, 0], "size": 1, "count": 4}),
    ("pet_two", {"null_unit": False, "type": 1, "cls": 1, "flags": 0x80000000, "row_flags": [0, 0, 0, 0], "size": 3, "count": 4}),
    ("plain_one", {"null_unit": False, "type": 1, "cls": 1, "flags": 0x7FFFFFFF, "row_flags": [0, 0, 0, 0], "size": 1, "count": 4}),
    ("other_bits_only", {"null_unit": False, "type": 1, "cls": 2, "flags": 0x402000E, "row_flags": [0, 0, 0, 0], "size": 2, "count": 4}),
    ("npc_row", {"null_unit": False, "type": 1, "cls": 2, "flags": 0, "row_flags": [0, 0, 1, 0], "size": 1, "count": 4}),
    ("intown_row", {"null_unit": False, "type": 1, "cls": 3, "flags": 0, "row_flags": [0, 0, 0, 4], "size": 2, "count": 4}),
    ("npc_interact", {"null_unit": False, "type": 1, "cls": 2, "flags": 0, "row_flags": [0, 0, 3, 0], "size": 2, "count": 4}),
    ("pet_interact", {"null_unit": False, "type": 1, "cls": 1, "flags": 0x80000000, "row_flags": [0, 2, 0, 0], "size": 3, "count": 4}),
    ("size_zero", {"null_unit": False, "type": 1, "cls": 1, "flags": 0x80000000, "row_flags": [0, 0, 0, 0], "size": 0, "count": 4}),
    ("size_over", {"null_unit": False, "type": 1, "cls": 1, "flags": 0x80000000, "row_flags": [0, 0, 0, 0], "size": 4, "count": 4}),
    ("type_player", {"null_unit": False, "type": 0, "cls": 1, "flags": 0x80000000, "row_flags": [0, 0, 0, 0], "size": 1, "count": 4}),
    ("class_out_of_range", {"null_unit": False, "type": 1, "cls": 4, "flags": 0x80000000, "row_flags": [0, 0, 0, 0], "size": 1, "count": 4}),
    ("null_unit", {"null_unit": True, "type": 1, "cls": 1, "flags": 0x80000000, "row_flags": [0, 0, 0, 0], "size": 3, "count": 4}),
]

CLAIMS = [
    "size_gate_dropped", "size_table_flat", "type_gate_dropped", "inTown_missing",
    "npc_missing", "owned_bit_ignored", "owned_bit_wrong", "interact_ignored",
    "interact_inverted", "two_to_three",
]


def main():
    """Run the fixed and random cases, then the mutants when asked."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    machine = emu.Emu(str(exe))
    if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
        raise SystemExit(f"FUN_{FUNC:08x} does not carry the head bytes the oracle reads")

    def probe_cfg(probe):
        """The fixed case for a probe number, then random ones."""
        if probe < len(FIXED):
            return build(machine, 648_580 + probe * 31, **FIXED[probe][1])
        return build(machine, args.seed + 9000 + probe)

    for index in range(min(args.count, len(FIXED))):
        try:
            verify(machine, probe_cfg(index))
        except CaseFailure as err:
            raise SystemExit(f"case failed ({FIXED[index][0]}): {err}") from None
    for index in range(len(FIXED), args.count):
        try:
            verify(machine, build(machine, args.seed + index))
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed + index}): {err}") from None
    print(f"ok: {max(args.count, len(FIXED))} cases for FUN_00648580 unit_path_pattern")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for probe in range(len(FIXED) + 200):
                try:
                    verify(machine, probe_cfg(probe), claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00648580.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()
