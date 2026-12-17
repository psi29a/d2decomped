# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044dd20 (handler_tables_install) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python handler_tables_install.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044dd20

FUN_0044dd20 takes no arguments and returns nothing. For the three pairs
(index 1, table 0x70f2c4), (2, 0x70f348) and (2, 0x70f360) it pushes the
index, calls the window-handle getter FUN_004f59a0 (a bare `ret` that reads
DAT_0x7c8cbc and ignores the pushed word), moves the table address to EDX
and the handle to ECX, then calls FUN_00451db0 — which reads the pushed word
as its count argument ([EBP+8], the number of 12-byte handler rows it takes
from the table at EDX) and cleans it up with `ret 4`. So the pushed word
serves the getter as an ignored argument and the installer as its count;
three pairs, three pushes, three `ret 4`s, and the bare RET at the end.
net-join.md's family table lists the shape; the sibling FUN_0044dce0 does
the same with FUN_00451e10. The callers are the screen setup FUN_004a5200
and FUN_004a5de0 (measured 2026-12-16).

## The oracle

Both callees are hooked: the getter (nstack 0, like the real bare `ret`)
records the pushed index and answers a fake HWND; the installer (nstack 1,
like the real `ret 4`) records ECX, EDX and its count argument. Each case
clears the trace, calls the entry and compares the trace against the model —
get/install per pair in order — plus the kept EBX/ESI/EDI sentinels, EIP and
the stack pointer. The entry has one input state, so the fixed cases repeat
the same call. Mutants `pair_order_swapped`, `first_pair_missing`,
`last_pair_missing`, `index_not_passed` (the count reads 1),
`handle_not_passed` (ECX reads 0), `table_off_by_one` (the table reads +4)
and `getter_skipped` plant model faults; each is caught at the default count
and at `--count 1`.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI
from unicorn.x86_const import UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44DD20
GETTER = 0x4F59A0            # bare ret: DAT_0x7c8cbc; ignores its pushed word
INSTALLER = 0x451DB0         # ret 4: ECX handle, EDX table, stack count of 12-byte rows
FAKE_HWND = 0x00ABC123
PAIRS = ((1, 0x70F2C4), (2, 0x70F348), (2, 0x70F360))
CALL_LIMIT = 200
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, machine):
        self.m = machine
        self.trace = []

    def install(self):
        def getter(e):
            self.trace.append(("get", e.arg(0)))
            return FAKE_HWND

        def installer(e):
            self.trace.append(("install", e.mu.reg_read(UC_X86_REG_ECX),
                               e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
            return 0

        self.m.hook(GETTER, getter, 0)
        self.m.hook(INSTALLER, installer, 1)


def model(claim=None):
    pairs = PAIRS
    if claim == "pair_order_swapped":
        pairs = (PAIRS[2], PAIRS[1], PAIRS[0])
    elif claim == "first_pair_missing":
        pairs = PAIRS[1:]
    elif claim == "last_pair_missing":
        pairs = PAIRS[:-1]
    tr = []
    for idx, table in pairs:
        if claim != "getter_skipped":
            tr.append(("get", idx))
        count = 1 if claim == "index_not_passed" else idx
        handle = 0 if claim == "handle_not_passed" else FAKE_HWND
        tab = table + 4 if claim == "table_off_by_one" else table
        tr.append(("install", handle, tab, count))
    return tr


def verify(machine, rig, claim=None):
    rig.trace.clear()
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4    # no stack arguments
    machine.call(FUNC, limit=CALL_LIMIT,
                 regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"eip=0x{machine.mu.reg_read(UC_X86_REG_EIP):08x} want RET_MAGIC")
    want = model(claim)
    if rig.trace != want:
        raise CaseFailure(f"trace {rig.trace} want {want}")
    for reg, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP),
                      (UC_X86_REG_EDI, EDI_KEEP)):
        if machine.mu.reg_read(reg) != keep:
            raise CaseFailure(f"reg 0x{reg:x} clobbered: 0x{machine.mu.reg_read(reg):08x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != entry_sp + 4:
        raise CaseFailure("stack pointer moved")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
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
    rig = Rig(machine)
    rig.install()

    for made in range(args.count):
        try:
            verify(machine, rig)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (case {made}): {err}") from None
    print(f"ok: {args.count} cases for FUN_0044dd20 handler_tables_install")

    if args.mutation_check:
        claims = ("pair_order_swapped", "first_pair_missing", "last_pair_missing",
                  "index_not_passed", "handle_not_passed", "table_off_by_one",
                  "getter_skipped")
        for claim in claims:
            try:
                verify(machine, rig, claim=claim)
            except CaseFailure:
                print(f"caught FUN_0044dd20.{claim}")
                continue
            raise SystemExit(f"mutant {claim} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()