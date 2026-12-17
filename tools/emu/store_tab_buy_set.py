# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00487e20 (store_tab_buy_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python store_tab_buy_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00487e20

FUN_00487e20 takes the tab index in EAX and writes the field set of the "buy"
record in the static store-panel table at 0x7bc9e0. The record address is the
index scaled by 20 (LEA *5, then ADD twice: idx*20). Within the 20-byte
record it stores: +0x00 dword 1, +0x08 word 0xd07, +0x0a dword 2, +0x0e word 2,
+0x10 dword 3. The +0x04 dword of the record is left as found. The record
offset — the scaled index, with the table base folded into the addressing mode
of the stores — comes back in EAX; ECX ends as 2 (scratch). A plain RET
follows.

XrefsTo for the entry found three unconditional call sites, 0x487f17,
0x487fd5 and 0x488006, in the panel opener FUN_00487ed0 (measured
2026-12-16); each site XORs EAX first, so the index starts at 0 there. The
sibling at 0x487e60 writes the matching sell record set (0xd08 at +8, 3 at
+0xa, 4 at +0xe, 4 at +0x10), and store_tab_reset (0x487ea0) clears the table.

## The oracle

No callee needs a hook: the body is scale-and-store. Each case writes 0x5a
across the 160 bytes of the table at 0x7bc9e0, calls the entry with the index
in EAX and compares the table image with the model — five field stores in the
slot the index picks, 0x5a elsewhere — plus the returned offset, ECX as 2,
EDX/EBX/ESI/EDI kept at their sentinels and the stack pointer back at entry.
Fixed cases run the indices 0..7; mutants `index_not_scaled`, `stride_wrong`,
`active_not_set`, `glyph_off_by_one`, `state_and_select_swapped`,
`select_not_set` and `last_not_set` plant a raw index, a 24-byte stride, a
skipped +0x00 store, the sell glyph 0xd08, swapped +0xa/+0x10 values, a
skipped +0xe store and a skipped +0x10 store; each is caught at the default
count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EBX
from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP
from unicorn.x86_const import UC_X86_REG_EIP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x487E20
TABLE = 0x7BC9E0           # the static store-panel record table
TABLE_SPAN = 160           # bytes written with the residue below (8 records)
STRIDE = 20                # idx*5 then *2 then *2
GLYPH = 0xD07
RESIDUE = 0x5A
CALL_LIMIT = 200
EDX_KEEP = 0xED5ED5ED
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED


class CaseFailure(Exception):
    pass


def model(idx, claim=None):
    """The table image and returned offset the entry must leave; a claim plants a defect."""
    if claim == "index_not_scaled":
        off = idx
    elif claim == "stride_wrong":
        off = idx * (STRIDE + 4)
    else:
        off = idx * STRIDE
    img = bytearray(TABLE_SPAN)
    img[:] = bytes([RESIDUE]) * TABLE_SPAN
    if claim != "active_not_set":
        img[off:off + 4] = (1).to_bytes(4, "little")
    glyph = 0xD08 if claim == "glyph_off_by_one" else GLYPH
    img[off + 8:off + 10] = glyph.to_bytes(2, "little")
    if claim == "state_and_select_swapped":
        img[off + 0xA:off + 0xE] = (3).to_bytes(4, "little")
        img[off + 0x10:off + 0x14] = (2).to_bytes(4, "little")
    else:
        if claim != "select_not_set":
            img[off + 0xA:off + 0xE] = (2).to_bytes(4, "little")
        if claim != "last_not_set":
            img[off + 0x10:off + 0x14] = (3).to_bytes(4, "little")
    if claim != "select_not_set":
        img[off + 0xE:off + 0x10] = (2).to_bytes(2, "little")
    return bytes(img), off


def verify(machine, idx, claim=None):
    machine.mu.mem_write(TABLE, bytes([RESIDUE]) * TABLE_SPAN)
    want_img, want_eax = model(idx, claim)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4    # no stack arguments
    got = machine.call(FUNC, limit=CALL_LIMIT,
                       regs={"eax": idx, "edx": EDX_KEEP, "ebx": EBX_KEEP,
                             "esi": ESI_KEEP, "edi": EDI_KEEP})
    got = got & 0xFFFFFFFF
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"eip=0x{machine.mu.reg_read(UC_X86_REG_EIP):08x} want RET_MAGIC")
    got_img = bytes(machine.mu.mem_read(TABLE, TABLE_SPAN))
    if got_img != want_img:
        raise CaseFailure(f"table image differs from the model (idx {idx})")
    if got != want_eax:
        raise CaseFailure(f"eax=0x{got:08x} want 0x{want_eax:08x}")
    if machine.mu.reg_read(UC_X86_REG_ECX) != 2:
        raise CaseFailure(f"ecx=0x{machine.mu.reg_read(UC_X86_REG_ECX):08x} want 2")
    for reg, keep in ((UC_X86_REG_EDX, EDX_KEEP), (UC_X86_REG_EBX, EBX_KEEP),
                      (UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP)):
        if machine.mu.reg_read(reg) != keep:
            raise CaseFailure(f"reg 0x{reg:x} clobbered: 0x{machine.mu.reg_read(reg):08x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != entry_sp + 4:
        raise CaseFailure("stack pointer moved")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261245)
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

    made = 0
    seed = args.seed
    while made < args.count:
        idx = (made % 8) if made < 8 else random.Random(seed + made).randrange(8)
        try:
            verify(machine, idx)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (idx {idx}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_00487e20 store_tab_buy_set")

    if args.mutation_check:
        claims = ("index_not_scaled", "stride_wrong", "active_not_set", "glyph_off_by_one",
                  "state_and_select_swapped", "select_not_set", "last_not_set")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 8:
                try:
                    verify(machine, probe, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00487e20.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()