# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004fd9d0 (d2win_timer_new) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python d2win_timer_new.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fd9d0

FUN_004fd9d0 (`0x4fd9d0..0x4fda47`, 115 bytes, fastcall ECX record and EDX
callback, plain RET) builds the kind-8 control that char-create-table.md's
dispatcher sends to it; `.\Src\D2WinTimer.cpp` is the source tag it passes.

1. The debug allocator FUN_0040b380 runs with the stack dwords 0x1c and 0,
   ECX 0x48 and EDX pointing at the file string; on its block `_memset`
   zeroes 0x48 bytes.
2. The control's fields: +0 = 8 (the kind), the flags word at +8 ORed with
   the two live table words `[0x6ce268]` and `[0x6ce270]`, +0x40 the ECX
   argument, +0x44 the tick GetTickCount hands back through `[0x6cc260]`,
   +0x20 = 0x4fd860 (the kind-8 handler), +0x3c = 0, +0x34 the EDX argument,
   +0x30 = 0x4fd970.
3. FUN_004f9210 links it into the control list at `DAT_007d55bc` through
   the pushed record; EAX hands back the record.

## The oracle

The fixed list covers a plain build, another ECX/EDX pair and two records in
sequence (the second shows fields stay per record). Random cases vary both
arguments and the tick. The block comes back junk-filled so every written word
is observed; expectations are computed from the inputs before the call.

`--mutation-check` flips one expectation per defect: `kind_not_eight`,
`flags_or_skipped`, `start_tick_not_stored`, `handler_pointer_wrong`,
`callback_offset_swapped`, `memset_size_wrong`, `list_link_missing`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FD9D0
ALLOC = 0x40B380            # debug allocator tagged with the source file; hooked
MEMSET = 0x681EF0           # _memset; hooked, records ptr/value/size
LIST_LINK = 0x4F9210        # control list append; hooked, records the pushed record
TICK_TABLE = (0x6CE268, 0x6CE270)   # the two live flag words the record ORs in
HANDLER = 0x4FD860          # stored at +0x20
CHECKER = 0x4FD970          # stored at +0x30
FILE_NAME = 0x6DC870        # ".\Src\D2WinTimer.cpp"
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


TICK_CELL = {"v": 0x1234ABCD}             # set before Emu(): slots bind w_* at init


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.tick = TICK_CELL["v"]            # what the GetTickCount stub answers
        self.allocs = []                  # (stack word 0, stack word 1, ecx, edx)
        self.memsets = []                 # (ptr, value, size)
        self.links = []                   # records handed to LIST_LINK
        self.block = 0                    # the junk-filled block ALLOC gave back
        self.history = []                 # (block, expected 0x48 bytes) of earlier records

    def install(self):
        m = self.machine

        def alloc(e):
            ecx = _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))
            edx = _u32(e.mu.reg_read(emu.UC_X86_REG_EDX))
            self.allocs.append((_u32(e.arg(0)), _u32(e.arg(1)), ecx, edx))
            block = _u32(m.alloc(0x48))
            for i in range(0x48 // 4):    # junk so every written word shows
                m.w32(block + 4 * i, ((block >> 2) ^ (i * 0x9E3779B9 & 0xFFFFFFFE)) | 1)
            self.block = block
            return block

        def memset(e):
            ptr, value, size = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
            self.memsets.append((ptr, value, size))
            if size:
                m.mu.mem_write(ptr, bytes([value & 0xFF]) * size)
            return 0

        def link(e):
            self.links.append(_u32(e.arg(0)))
            return 0

        m.hook(ALLOC, alloc, 2)
        # MEMSET is cdecl: the caller's own ADD ESP cleans its three words, so the stub pops none
        m.hook(MEMSET, memset, 0)
        # LIST_LINK self-cleans (`ret 4`), so the stub pops the pushed record
        m.hook(LIST_LINK, link, 1)

    def set_tick(self, value):
        self.tick = _u32(value)
        TICK_CELL["v"] = self.tick


def verify(machine, rig, arg_ecx, arg_edx, claim=None):
    for name in ("allocs", "memsets", "links"):
        getattr(rig, name).clear()

    flags_a = _u32(machine.r32(TICK_TABLE[0]))
    flags_b = _u32(machine.r32(TICK_TABLE[1]))

    eax = _u32(machine.call(FUNC, ecx=_u32(arg_ecx), edx=_u32(arg_edx), limit=CALL_LIMIT))
    block = _u32(rig.block)

    def require(label, got, want):
        if got != want:
            raise CaseFailure(f"{label}: got {got} want {want}")

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the call did not reach the return stub")

    require("alloc call", rig.allocs, [(0x1C, 0, 0x48, FILE_NAME)])
    size = 0x44 if claim == "memset_size_wrong" else 0x48           # bug: one word short
    require("memset of the record", rig.memsets, [(block, 0, _u32(size))])

    kind_want = 9 if claim == "kind_not_eight" else 8
    start = _u32(rig.tick) if claim != "start_tick_not_stored" else 0
    handler = HANDLER if claim != "handler_pointer_wrong" else _u32(0x11223344)

    require("kind at +0", machine.r32(block), _u32(kind_want))
    flags_want = (flags_a | flags_b) if claim != "flags_or_skipped" else 0
    require("flags ORed in at +8", machine.r32(block + 8), _u32(flags_want))
    require("record argument at +0x40", machine.r32(block + 0x40), _u32(arg_ecx))
    require("start tick at +0x44", machine.r32(block + 0x44), _u32(start))
    require("kind-8 handler at +0x20", machine.r32(block + 0x20), handler)

    if claim == "callback_offset_swapped":        # bug: the two fields swap sides
        require("callback argument at +0x3c", machine.r32(block + 0x3C), _u32(arg_edx))
        require("slot at +0x34 stays zero", machine.r32(block + 0x34), 0)
        slot34, slot3c = 0, _u32(arg_edx)
    else:
        require("next link zero at +0x3c", machine.r32(block + 0x3C), 0)
        require("callback argument at +0x34", machine.r32(block + 0x34), _u32(arg_edx))
        slot34, slot3c = _u32(arg_edx), 0
    require("checker at +0x30", machine.r32(block + 0x30), CHECKER)

    want = bytearray(0x48)                        # zero background, then the named fields
    struct.pack_into("<I", want, 0x00, _u32(kind_want))
    struct.pack_into("<I", want, 0x08, _u32(flags_want))
    struct.pack_into("<I", want, 0x20, _u32(handler))
    struct.pack_into("<I", want, 0x30, CHECKER)
    struct.pack_into("<I", want, 0x34, _u32(slot34))
    struct.pack_into("<I", want, 0x3C, _u32(slot3c))
    struct.pack_into("<I", want, 0x40, _u32(arg_ecx))
    struct.pack_into("<I", want, 0x44, _u32(start))
    got = bytes(machine.read(block, 0x48))
    if got != bytes(want):
        bad = [o for o in range(0, 0x48, 4) if got[o:o + 4] != bytes(want)[o:o + 4]]
        raise CaseFailure(f"record differs at {[hex(o) for o in bad]}: "
                          f"got {got.hex()} want {bytes(want).hex()}")

    if claim is None:                             # earlier records must still read the same
        for prev, prev_want in rig.history:
            if bytes(machine.read(prev, 0x48)) != prev_want:
                raise CaseFailure(f"the record at {prev:#x} changed after the next constructor")
        rig.history.append((block, bytes(want)))

    want_links = [] if claim == "list_link_missing" else [block]    # bug: never linked
    require("list link", rig.links, want_links)
    require("return value", eax, block)


def run_case(machine, rig, arg_ecx, arg_edx, claim=None):
    try:
        verify(machine, rig, arg_ecx, arg_edx, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed (ecx {arg_ecx}): {err}") from None


FIXED = (
    ("plain", 0xAAAA1234, 0x56789ABC),
    ("pair_two", 0x10, 0x20),
    ("null_callback", 0x99, 0),
    ("second_record", 0x7BEEF00D, 0xC0FFEE),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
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

    emu.Emu.w_GetTickCount = lambda _e: (TICK_CELL["v"], 0)   # slots bind this at init
    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    for _name, ecx, edx in FIXED:
        run_case(machine, rig, ecx, edx)
        made += 1

    rng = random.Random(args.seed)
    while made < args.count:
        rig.set_tick(rng.randrange(1 << 32))
        run_case(machine, rig, rng.randrange(1 << 32), rng.randrange(1 << 32))
        made += 1
    print(f"ok: {made} cases for FUN_004fd9d0 d2win_timer_new")

    if args.mutation_check:
        claims = ("kind_not_eight", "flags_or_skipped", "start_tick_not_stored",
                  "handler_pointer_wrong", "callback_offset_swapped", "memset_size_wrong",
                  "list_link_missing")
        for claim in claims:
            caught = False
            probe = 0
            rig.set_tick(0xDEADBEEF)              # never zero: the tick mutant must differ
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    ecx, edx = FIXED[probe][1], FIXED[probe][2]
                else:
                    rng2 = random.Random(args.seed + 9000 + probe)
                    ecx, edx = rng2.randrange(1 << 32), rng2.randrange(1 << 32)
                try:
                    verify(machine, rig, ecx, edx, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004fd9d0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()