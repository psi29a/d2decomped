# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00681540 of game.exe 1.14d, the A* turn row pointer, against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python pathfinder_turn_row.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00681540

`FUN_00681540` is 20 bytes. `DumpBytes 0x681540 0x681560 16` on 2026-12-09:

    55 8b ec 2a 45 08 83 e0 03 8d 04 85 40 28 6f 00 5d c2 04 00 cc ...

so the body is `PUSH EBP`, `MOV EBP,ESP`, `SUB AL,byte ptr [EBP + 0x8]`,
`AND EAX,0x3`, `LEA EAX,[EAX*4 + 0x6f2840]`, `POP EBP` and `RET 0x4`, then
twelve `cc` bytes of padding up to 0x681560. `SUB AL` touches the low byte of
`EAX` only, so the argument's other three bytes and the rest of `EAX` cannot
reach the index, and `AND EAX,0x3` leaves the index at 0..3. The callee cleans
its one stack word, so `ESP` comes back 8 bytes above the entry `ESP`.

The four rows the pointer can land on are `DumpBytes 0x6f2840 0x6f2850 16`:
`00 01 02 03`, `00 01 01 01`, `03 02 01 02` and `00 03 02 01`. drlg.md reads
that table as the A* turn rows: `0x6f2840 + 4*((parent.dir - d) & 3)`, with
`dir = d + row[0]` and each retry taking the next byte of the row, and the
directions 0 +x, 1 +y, 2 -x, 3 -y. So `EAX` is the parent's direction and the
stack word's low byte is the child's.

`XrefsTo 0x681540` on 2026-12-09 lists no reference. `XrefsTo 0x6f2840` lists
DATA references at 0x68179b and 0x6817a5 in `FUN_00681630` and at 0x681990 in
`FUN_006817d0`, the two functions drlg.md names as the A* and the per-end
search, so the table itself is read there and this pointer helper stands on its
own.

The oracle runs the body with no hook: `EAX` the parent's direction, a stack
word whose low byte is the child's direction and three high bytes that stay out
of the way. The observables of a case: the four bytes at the row the pointer
lands on, the 16 bytes of the table (which the call must leave alone), the 16
bytes below and above the entry `ESP`, `ESP`, `EIP` and the seven registers.
`--mutation-check` plants one defect at a time in the model: a pointer it would
aim elsewhere (`row_is_base`, `row_index_is_arg`, `row_index_is_eax`,
`row_index_off_by_one`, `row_index_is_sum`, `row_stride_is_one`), bits it
would leave in `EAX` (`eax_keeps_high_bits`), registers it would clobber or
keep (`ebp_not_kept`, `ecx_is_zero`, `edx_is_zero`, `esi_clobbered`,
`edi_clobbered`), the table and the stack (`table_written`,
`saved_ebp_missing`, `below_written`, `above_written`) and an `ESP` off by four or eight.

`d2d` has no counterpart of this row pointer (not compared).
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
FUNC = 0x00681540
NAME = "pathfinder_turn_row"
TABLE = 0x006F2840                    # the four rows, four bytes apart
STOCK = ((FUNC, "558bec2a450883e0038d048540286f005dc20400", "body"),
         (FUNC + 20, "cc" * 12, "padding"),
         (TABLE, "00010203000101010302010200030201", "table"))
M32 = 0xFFFFFFFF
ROWS = (bytes.fromhex("00010203"), bytes.fromhex("00010101"),
        bytes.fromhex("03020102"), bytes.fromhex("00030201"))
CALL_LIMIT = 1000
STACK_WINDOW = 0x10
TABLE_WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8               # the return word and the one argument
ESP_AFTER_RET = ENTRY_ESP + 8         # the callee cleans its word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def index_of(parent, child, mutation):
    """The row the pair picks: the low two bits of the difference, and nothing
    else reaches it."""
    index = (parent - child) & 3
    if mutation == "row_is_base":
        index = 0
    if mutation == "row_index_is_arg":
        index = child & 3
    if mutation == "row_index_is_eax":
        index = parent & 3
    if mutation == "row_index_off_by_one":
        index = (index + 1) & 3
    if mutation == "row_index_is_sum":
        index = (parent + child) & 3
    return index


def fixed_cases():
    """(seed, parent, child, high): the four rows through one pair each, the
    wrap at 0, a parent carrying bits above the low two and a child whose high
    bytes are set."""
    return ((0, 0, 0, 0), (1, 1, 0, 0), (2, 2, 1, 0), (3, 3, 2, 0),
            (4, 0, 3, 0), (5, 0x102, 0x300, 0), (6, 7, 9, 0xFFFFFF00))


def random_case(rng):
    """A seed, a parent and a child of their own and three high bytes."""
    return (rng.getrandbits(16), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(24))


def model(case, mutation):
    """What the body should do, from the disassembly and the case inputs only."""
    (seed, parent, child, high) = case
    index = index_of(parent, child, mutation)
    pointer = TABLE + 4 * index
    if mutation == "row_stride_is_one":
        pointer = TABLE + index
    registers = {"eax": pointer, "ebx": 0x2B000000 + (seed & 0xFFFF),
                 "ecx": 0x20000000 + (seed & 0xFFFF),
                 "edx": 0x60000000 + (seed & 0xFFFF),
                 "esi": 0x5E000000 + (seed & 0xFFFF),
                 "edi": 0x6F000000 + (seed & 0xFFFF),
                 "ebp": 0x7FFE0000 + (seed & 0xFFFF)}
    if mutation == "eax_keeps_high_bits":
        registers["eax"] = pointer | (parent & ~3)
    if mutation == "ebp_not_kept":
        registers["ebp"] = 0
    if mutation == "ecx_is_zero":
        registers["ecx"] = 0
    if mutation == "edx_is_zero":
        registers["edx"] = 0
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[STACK_WINDOW - 4:] = dword(registers["ebp"])      # what PUSH EBP saves
    below = bytes(below)
    above = (dword(emu.RET_MAGIC) + dword(child | (high << 8))
             + pattern(STACK_WINDOW, seed)[8:])
    if mutation == "saved_ebp_missing":
        below = bytearray(pattern(STACK_WINDOW, seed))
        below = bytes(below)
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    table = bytearray(b"".join(ROWS))
    if mutation == "table_written":
        table[0:4] = dword(0)
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 4
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP
    return {"row": ROWS[index], "table": bytes(table), "esp": esp,
            "below": below, "above": above, **registers}


OBSERVABLES = ("row", "table", "esp", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("row_is_base", "row_index_is_arg", "row_index_is_eax",
             "row_index_off_by_one", "row_index_is_sum", "row_stride_is_one",
             "eax_keeps_high_bits", "ebp_not_kept", "ecx_is_zero",
             "edx_is_zero", "esi_clobbered", "edi_clobbered", "table_written",
             "saved_ebp_missing", "below_written", "above_written", "esp_off_by_four",
             "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("row", "table", "below", "above"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; the table is game.exe's own and the stack windows are
    refilled per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")

    def run(self, case):
        """(seed, parent, child, high): run the row pointer and read back what
        it left."""
        (seed, parent, child, high) = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, child | (high << 8), regs={"eax": parent,
                                                      "ebp": 0x7FFE0000 + (seed & 0xFFFF),
                                                      "ebx": 0x2B000000 + (seed & 0xFFFF),
                                                      "ecx": 0x20000000 + (seed & 0xFFFF),
                                                      "edx": 0x60000000 + (seed & 0xFFFF),
                                                      "esi": 0x5E000000 + (seed & 0xFFFF),
                                                      "edi": 0x6F000000 + (seed & 0xFFFF)},
                     limit=CALL_LIMIT)
        result = {"esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                  "table": bytes(mu.mem_read(TABLE, TABLE_WINDOW))}
        pointer = mu.reg_read(UC_X86_REG_EAX)
        result["row"] = (bytes(mu.mem_read(pointer, 4))
                         if TABLE <= pointer < TABLE + TABLE_WINDOW else b"")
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())