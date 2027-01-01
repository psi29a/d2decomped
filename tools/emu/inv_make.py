# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0063abd0 (inv_make) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inv_make.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0063abd0

FUN_0063abd0(pool, owner) - stdcall, two stack words, `ret 8` - makes an
inventory record (inventory.md "The record": 0x40 bytes, +0 the magic
0x1020304 every entry point checks, +4 the pool, +8 the owner unit; :200 lists
it among "make, empty and free the record"). Its body:

- a zero pool with an owner takes the pool from the owner's +8 (the callers
  pass either a pool or an owner - FUN_0063abd0(0, unit) in the client set-up
  of unit-player-trace.md:27 and client-monster-init.md:18);
- allocates 0x40 bytes through FUN_0040b430 tagged ".\INVENTORY\Inventory.cpp"
  (game-strings.tsv: 0x6ea918) at line 0x22d, and a null answer returns 0 with
  nothing else run;
- zeroes the block through the CRT memset at FUN_00681ef0 (real code), writes
  the magic at +0, the pool it used at +4 and the owner at +8;
- with an owner, stores the record at owner +0x60 and copies the owner's unit
  id from +0xc to the record's +0x24 (corpse-take-permission.md: "the owner
  id"); EBX / ESI / EDI are restored on every path.

Seventeen callers, XrefsTo measured 2026-12-27 (FUN_00541990, FUN_00562660,
FUN_00573b20, FUN_00466360, FUN_004ae8d0, FUN_00460bf0, FUN_004aedd0,
FUN_00533c70, FUN_0056aa50, FUN_00536070, FUN_005348c0, FUN_00536d10,
FUN_00537230, FUN_00578790, FUN_0054ced0, FUN_00573cb0 and FUN_004c1910).

The oracle hooks only the checked allocator; the CRT memset runs for real.
Every case plants sentinel-filled pool-word and owner blocks, then compares
the answer in EAX, the allocation log (pool, size, file, line, flag), the
whole 0x40-byte record and its untouched tail, the owner's bytes, and the
saved registers. Fixed cases cover an owner-only make, a pool-only make, both
words zero, both words set, and the allocator answering null; random cases
re-roll them. Every mutation must be caught by a fixed case, so `--count 1`
proves the same thing as the default run.

No MPQs are read.
"""
import argparse
import hashlib
import os
import random
import struct
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_EDI, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x63ABD0                # the inventory-record maker itself
ALLOC = 0x40B430               # FUN_0040b430, the checked alloc (names.tsv: alloc_checked)
MEMSET = 0x681EF0              # FUN_00681ef0, the CRT memset; run for real, never hooked
FILE_STRING = 0x6EA918         # ".\INVENTORY\Inventory.cpp" (game-strings.tsv:3152)
LINE = 0x22D                   # the allocation's line
RECORD_SIZE = 0x40             # the record's bytes
MAGIC = 0x01020304             # inventory.md "The record"
BLOCK = 0x80                   # sentinel-filled room for the record block
OWNER_BLOCK = 0x80             # sentinel-filled room for the owner block
OWNER_POOL = 0x8               # the owner's pool word
OWNER_ID = 0xC                 # the owner's unit id (record +0x24 takes it)
OWNER_LINK = 0x60              # the owner's inventory word
RECORD_OWNER_ID = 0x24         # the record's copy of the owner id
FILL = 0xA7                    # the filler byte, never a written value here
KEEP_EBX = 0x40000011          # register sentinels the run must restore
KEEP_ESI = 0x60000033
KEEP_EDI = 0x20000055
POOL_VALUE = 0x3E3E0001        # a pool value nothing dereferences under the hook
OWNER_A = 0x41410007           # planted owner pool and id words
OWNER_B = 0x42420009
MASK = 0xFFFFFFFF
LIMIT = 100_000

MUTATIONS = (
    "the_pool_fallback_is_not_taken",     # a zero pool stays zero instead of the owner's +8
    "the_owner_link_is_skipped",          # owner +0x60 keeps its word, record +0x24 nothing
    "the_magic_word_changes",             # the record's first dword is 0x1020303
    "the_alloc_line_moves",               # the allocation cites line 0x22e
    "the_failed_alloc_is_not_checked",   # a null answer still writes the owner's word
    "the_owner_id_offset_moves",          # record +0x24 takes the owner's +0x10
)

Case = namedtuple("Case", "pool_word owner_addr alloc_answer owner_pool owner_id alt_id")


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


def filled(fill, size):
    """A block of one filler byte."""
    return bytes((fill,) * size)


def model(case, mutation):
    """{answer, log, record, owner} under a mutation; no-mutation is the real flow."""
    pool = case.pool_word
    if pool == 0 and case.owner_addr:
        pool = 0 if mutation == "the_pool_fallback_is_not_taken" else case.owner_pool
    line = 0x22E if mutation == "the_alloc_line_moves" else LINE
    log = [("alloc", pool & MASK, RECORD_SIZE, FILE_STRING, line, 0)]
    owner_pre = (filled(FILL, OWNER_POOL) + struct.pack("<II", case.owner_pool, case.owner_id) +
                 filled(FILL, OWNER_LINK - OWNER_POOL - 8) + struct.pack("<I", 0x5E5E0005) +
                 filled(FILL, OWNER_BLOCK - OWNER_LINK - 4))
    if case.alloc_answer == 0:
        owner_after = owner_pre
        if mutation == "the_failed_alloc_is_not_checked":
            owner_after = owner_pre[:OWNER_LINK] + struct.pack("<I", 0) + \
                owner_pre[OWNER_LINK + 4:]
        return {"answer": 0, "log": log, "record": None, "owner": owner_after}
    magic = 0x01020303 if mutation == "the_magic_word_changes" else MAGIC
    record = struct.pack("<III", magic, pool & MASK, case.owner_addr or 0) + \
        filled(0, RECORD_SIZE - 12)
    owner_after = owner_pre
    id_word = case.alt_id if mutation == "the_owner_id_offset_moves" else case.owner_id
    if case.owner_addr and mutation != "the_owner_link_is_skipped":
        record = record[:RECORD_OWNER_ID] + struct.pack("<I", id_word) + \
            record[RECORD_OWNER_ID + 4:]
        owner_after = owner_pre[:OWNER_LINK] + struct.pack("<I", case.alloc_answer) + \
            owner_pre[OWNER_LINK + 4:]
    return {"answer": case.alloc_answer & MASK, "log": log, "record": record,
            "owner": owner_after}


class Rig:
    """One emulated game.exe with only the checked allocator hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.record_addr = machine.alloc(BLOCK)
        self.owner_addr = machine.alloc(OWNER_BLOCK)

    def on_alloc(self, current):
        """FUN_0040b430(pool in ECX, size in EDX, file, line, flag): the scripted answer."""
        entry = ("alloc", current.mu.reg_read(UC_X86_REG_ECX),
                 current.mu.reg_read(UC_X86_REG_EDX),
                 current.arg(0), current.arg(1), current.arg(2))
        self.log.append(entry)
        return self.answer

    def run(self, case):
        """One call against the real code. Returns every observation."""
        machine = self.machine
        mu = machine.mu
        owner_pre = (filled(FILL, OWNER_POOL) + struct.pack("<II", case.owner_pool, case.owner_id) +
                     filled(FILL, OWNER_LINK - OWNER_POOL - 8) + struct.pack("<I", 0x5E5E0005) +
                     filled(FILL, OWNER_BLOCK - OWNER_LINK - 4))
        mu.mem_write(self.record_addr, filled(FILL, BLOCK))
        if case.owner_addr:
            mu.mem_write(case.owner_addr, owner_pre)
        self.log.clear()
        self.answer = case.alloc_answer
        try:
            ret = machine.call(ADDR, case.pool_word & MASK, case.owner_addr or 0,
                               regs={"ebx": KEEP_EBX, "esi": KEEP_ESI, "edi": KEEP_EDI},
                               limit=LIMIT)
        except RuntimeError as err:
            raise Budget(str(err)) from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call did not stop at the return stub")
        got = {
            "answer": ret & MASK,
            "log": list(self.log),
            "record": machine.read(self.record_addr, BLOCK),
            "owner": machine.read(case.owner_addr, OWNER_BLOCK) if case.owner_addr else owner_pre,
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "esp_ok": mu.reg_read(UC_X86_REG_ESP) == emu.STACK + emu.STACK_SIZE - 0x1000,
        }
        return got


def compare(number, case, got, mutation):
    """The answer, the allocation log, both blocks and the registers against the
    model's. Raises on the first difference."""
    want = model(case, mutation)
    if [tuple(e) for e in got["log"]] != [tuple(e) for e in want["log"]]:
        raise SystemExit(f"case {number}: allocation log differs:\n  got  {got['log']}\n  want {want['log']}")
    if got["answer"] != want["answer"]:
        raise SystemExit(f"case {number}: answer {got['answer']:#x}, model {want['answer']:#x}")
    if want["record"] is not None and got["record"][:RECORD_SIZE] != want["record"]:
        offset = next(k for k in range(RECORD_SIZE) if got["record"][k] != want["record"][k])
        raise SystemExit(f"case {number}: the record differs at offset {offset:#x}")
    tail = filled(FILL, BLOCK - RECORD_SIZE)
    if got["record"][RECORD_SIZE:] != tail and case.alloc_answer:
        raise SystemExit(f"case {number}: the record's tail was written")
    if case.owner_addr and got["owner"] != want["owner"]:
        offset = next(k for k in range(OWNER_BLOCK) if got["owner"][k] != want["owner"][k])
        raise SystemExit(f"case {number}: the owner block differs at offset {offset:#x}")
    for name, keep in (("ebx", KEEP_EBX), ("esi", KEEP_ESI), ("edi", KEEP_EDI)):
        if got[name] != keep:
            raise SystemExit(f"case {number}: {name} is {got[name]:#x}, expected {keep:#x}")
    if not got["esp_ok"]:
        raise SystemExit(f"case {number}: the stack pointer did not come back")


def fixed_cases(rig):
    owner = rig.owner_addr
    return [
        # the usual make: an owner only, its pool and id carried into the record
        Case(0, owner, rig.record_addr, OWNER_A, OWNER_B, 0x4343000B),
        # a pool only: no owner link, record +0x24 stays zero from the memset
        Case(POOL_VALUE, 0, rig.record_addr, OWNER_A, OWNER_B, 0x4343000B),
        # both words zero: the allocation still runs, with pool 0
        Case(0, 0, rig.record_addr, OWNER_A, OWNER_B, 0x4343000B),
        # both set: the owner's pool is not consulted, the link happens anyway
        Case(POOL_VALUE, owner, rig.record_addr, OWNER_A, OWNER_B, 0x4343000B),
        # the allocator answers null: 0 comes back and the owner keeps its words
        Case(0, owner, 0, OWNER_A, OWNER_B, 0x4343000B),
    ]


def random_case(rng, rig):
    """Any pool word, an owner or none, and any answer the allocator gives."""
    has_owner = rng.random() < 0.8
    return Case(rng.choice([0, 0, POOL_VALUE, rng.randrange(1 << 32)]),
                rig.owner_addr if has_owner else 0,
                rng.choice([rig.record_addr, rig.record_addr, 0]),
                OWNER_A, OWNER_B, 0x4343000B)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261227)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    machine.hook(ALLOC, rig.on_alloc, 3)
    fixed = fixed_cases(rig)
    rng = random.Random(args.seed)
    cases = list(fixed) + [random_case(rng, rig) for _ in range(max(args.count - len(fixed), 0))]

    def check(number, case, mutation):
        compare(number, case, rig.run(case), mutation)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (inv_make)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except Budget as err:
                    raise SystemExit(f"FAIL {err}") from None
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()