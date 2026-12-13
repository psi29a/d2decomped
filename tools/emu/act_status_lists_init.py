# SPDX-License-Identifier: GPL-3.0-or-later
"""The act status-list initialiser of game.exe 1.14d, against a model from its
disassembly.

Run: cd tools/emu && .venv/bin/python act_status_lists_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0061b7e0

`FUN_0061b7e0` (36 bytes, 0x61b7e0..0x61b809) takes one thiscall pointer in ECX —
an act, 0x48c bytes as `drlg.md` describes its allocation site — and initialises
the room2 status-list heads it holds:

    0061b7e0  XOR EDX,EDX                    ; k = 0
    0061b7e2  LEA EAX,[ECX + 0xa0]           ; the first head
    0061b7f0  MOV byte ptr [EAX + 0x44],DL   ; status byte = k
    0061b7f3  MOV dword ptr [EAX + 0x1c],EAX ; empty-list links
    0061b7f6  MOV dword ptr [EAX + 0xe8],EAX
    0061b7fc  ADD EDX,0x1
    0061b7ff  ADD EAX,0xec
    0061b804  CMP EDX,0x4
    0061b807  JC 0x0061b7f0                  ; k = 0..3
    0061b809  RET

For each of the four heads at `act + 0xa0 + k * 0xec` it stores the status byte
`k` at +0x44 and makes both list links (+0x1c and +0xe8) point back at the head,
the empty-list form drlg.md's passage on the room2 statuses names: a room2 sits in
one of those lists (status 0..3), status 4 means none. It reads no field besides
the base pointer, calls nothing and leaves EAX on the address just past the fourth
head; `XrefsTo` on 2026-12-13 lists one caller, `d2d_outdoor_data_act_seed` at
0x642f23, which allocates the act first and follows with FUN_00641f60 and the act
placement of FUN_00678ad0.

The function takes no meaningful input beyond ECX, so a case varies only where the
heap puts its act; twelve stores land inside every buffer at the same offsets. The
observable is the ordered write trace over the 0x48c act bytes (a write hook, so an
out-of-range or missing store shows up as its own entry) plus the EAX the RET leaves.

tools/emu/act_status_lists_init.py runs against game.exe 1.14d; six mutants are
planted in the model only (`loop_count_off_by_one`, `record_stride_wrong`,
`base_offset_wrong`, `link_write_order_swapped`, `status_byte_off_by_one`,
`second_link_dropped`). The first fixed case fires each of them, so a single-case
run covers the set.

Trace date: 2026-12-13.
"""
import argparse
import hashlib
import os
from pathlib import Path

from unicorn import UC_HOOK_MEM_WRITE

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x61B7E0                # the initialiser itself; thiscall, RET with no argument pop
ACT_SIZE = 0x48C               # the act's allocation size at the caller (drlg.md)
HEAD_BASE = 0xA0               # first status-list head inside the act
RECORD_STRIDE = 0xEC           # distance between heads; statuses 0..3, four of them
STATUS_COUNT = 4
FLAG_OFF, LINK_LO_OFF, LINK_HI_OFF = 0x44, 0x1C, 0xE8


class Rig:
    """One emulator per case with a write hook over the act buffer."""

    def __init__(self, exe):
        self.exe = str(exe)
        self.trace = []
        self.act = 0
        e = emu.Emu(exe)
        e.mu.hook_add(UC_HOOK_MEM_WRITE, self._on_write)
        self.e = e

    def _on_write(self, mu, access, addr, size, value, user):
        if self.act <= addr < self.act + ACT_SIZE:
            self.trace.append((addr, int(value) & 0xFFFFFFFF))

    def run(self):
        e = self.e
        act = e.alloc(ACT_SIZE)                   # zero-filled; twelve stores are the only writes expected
        self.act = act
        self.trace = []
        eax = e.call(FUNC, ecx=act, limit=10_000)
        return {"trace": tuple(self.trace), "eax": eax, "act": act}


# ---- the model ----------------------------------------------------------------


def head_addr(act, k, mutation=None):
    base = act + (HEAD_BASE + 8 if mutation == "base_offset_wrong" else HEAD_BASE)
    stride = 0xF0 if mutation == "record_stride_wrong" else RECORD_STRIDE
    return base + k * stride


def model_case(act, mutation=None):
    """The twelve ordered stores and the EAX left at the RET."""
    count = STATUS_COUNT - 1 if mutation == "loop_count_off_by_one" else STATUS_COUNT
    trace = []
    for k in range(count):
        addr = head_addr(act, k, mutation)
        flag = (k + 1) & 0xFF if mutation == "status_byte_off_by_one" else k
        pair = ((addr + LINK_LO_OFF, addr), (addr + LINK_HI_OFF, addr))
        if mutation == "link_write_order_swapped":
            pair = tuple(reversed(pair))
        trace.append((addr + FLAG_OFF, flag))
        for link_addr, value in pair:
            if mutation == "second_link_dropped" and link_addr == addr + LINK_HI_OFF:
                continue
            trace.append((link_addr, value))
    eax = act + HEAD_BASE + RECORD_STRIDE * STATUS_COUNT     # just past the fourth head
    return tuple(trace), eax


MUTATIONS = (
    "loop_count_off_by_one", "record_stride_wrong", "base_offset_wrong",
    "link_write_order_swapped", "status_byte_off_by_one", "second_link_dropped",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig.cases_run = count
    for number in range(count):
        got = rig.run()
        want_trace, want_eax = model_case(got["act"], mutation)
        if got["trace"] != want_trace:
            first = next((k for k, (g, w) in enumerate(zip(got["trace"], want_trace)) if g != w),
                         min(len(got["trace"]), len(want_trace)))
            return (f"case {number} FUN_{FUNC:08x}: trace[{first}] got={got['trace'][first:first+1]} "
                    f"want={want_trace[first:first+1]}")
        if got["eax"] != want_eax:
            return f"case {number} FUN_{FUNC:08x}: eax got={got['eax']:#x} want={want_eax:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    data = exe.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()