#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006b1160 (implode_forward_copy) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python implode_forward_copy.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b1160

FUN_006b1160 is the forward copy of the PKWARE implode family (implode-main-loop.md):
three stack words, plain RET with the callers cleaning them (ADD ESP,0xc after each
call). ECX takes the second stack word, EDX the first and EAX the third: a raw
copy from the source to the destination over size bytes, size>>2 dwords at a time
followed by size&3 single bytes, no overlap handling beyond the forward direction.
It calls nothing; EAX first holds the size, gets masked to the remainder count and
the byte loop's `DEC EAX` walks that down, so it leaves EAX at zero, and no
caller reads it. Both call sites feed it: the builder entry FUN_006b0870 copies the
0x40-byte DISTLENS and DISTCODES tables into the work record, and implode_main_loop
slides its output window by D+0x204 bytes between blocks.

The oracle runs game.exe's own function against a Python model that walks the same
order over mutable memory, so the overlap case pins the sequence too: with the
destination inside or past the source, each dword write lands before later source
reads. The planted defects — dwords rounded up, remainder bytes dropped, the byte
loop run first, a snapshot instead of live source reads, the size mask widened to
seven, and source and destination swapped — diverge on the fixed cases. ESP stays
where the three stack words left it (the callee answers with a plain RET), EAX comes
back at zero and the saved EBX/ESI/EDI are restored. Checks game.exe only: d2d has
no counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B1160
ARG_WORDS = 3                             # the callers clean these up themselves
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
BUF = 0x800                               # one buffer per case; overlap stays inside it
EBX_IN, ESI_IN, EDI_IN = 0x2468ACE0, 0x13579BDF, 0xDECD0DED
RESTORED = {"ebx": UC_X86_REG_EBX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI}


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """A block with no zero byte and no period that buffer offsets could share: the
    slow-varying (i >> 7) term keeps two regions apart by a multiple of 128 from
    looking identical, so an extra copy past the intended size still shows."""
    return bytes((((i * 7 + seed + (i >> 7)) & 0x7F) | 0x80) for i in range(size))


def model_walk(before, src_off, dst_off, size, mutation, snap):
    """The buffer the function must leave behind, walked in its own order."""
    work = bytearray(before)

    def load(off):
        if snap is not None and 0 <= off - src_off < size:
            return snap[off - src_off]
        return work[off]

    def put(off, values):
        for i, v in enumerate(values):
            work[off + i] = v

    nd = (size + 3) >> 2 if mutation == "dword_count_rounds_up" else size >> 2
    rem_mask = 7 if mutation == "rem_mask_widened" else 3
    early = mutation == "bytes_before_dwords"
    if early:
        for k in range(size & rem_mask):
            put(dst_off + (nd << 2) + k, [load(src_off + (nd << 2) + k)])
    for k in range(nd):
        vals = bytes(load(src_off + 4 * k + i) for i in range(4))
        if mutation == "dst_src_swapped":
            put(src_off + 4 * k, vals)
        else:
            put(dst_off + 4 * k, vals)
    if not early and mutation != "remainder_skipped" and size & rem_mask:
        for k in range(size & rem_mask):
            put(dst_off + (nd << 2) + k, [load(src_off + (nd << 2) + k)])
    return bytes(work)


def run_one(machine, case, seed, mutation):
    """One real call plus the model walk on identical buffers; compares everything."""
    buf = machine.alloc(BUF)
    machine.mu.mem_write(buf, pattern(BUF, seed))
    src_off, dst_off, size = case["src"], case["dst"], case["size"]
    before = bytes(machine.mu.mem_read(buf, BUF))

    machine.call(FUNC, buf + dst_off, buf + src_off, size, limit=20000,
                 regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN})
    after = bytes(machine.mu.mem_read(buf, BUF))
    snap = None
    if mutation == "snapshot_source" and dst_off > src_off:
        # only an overlap can tell a snapshot from live reads; elsewhere they agree
        snap = before[src_off: src_off + size]

    expected = model_walk(before, src_off, dst_off, size, mutation, snap)
    diffs = []
    for i in range(BUF):
        if after[i] != expected[i]:
            diffs.append(f"byte {i:#04x}: real {after[i]:#02x} model {expected[i]:#02x}")
            break
    eax_out = machine.mu.reg_read(UC_X86_REG_EAX)
    if eax_out != 0:
        # the byte loop's DEC EAX counts the remainder down; with no remainder the
        # JZ already skipped past it; the register is left at zero either way
        diffs.append(f"EAX {eax_out:#x} != 0")
    for name, want in (("ebx", EBX_IN), ("esi", ESI_IN), ("edi", EDI_IN)):
        got = machine.mu.reg_read(RESTORED[name])
        if got != want:
            diffs.append(f"{name} not restored: {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != STACK_BASE - 4 * ARG_WORDS:
        diffs.append(f"ESP {esp:#x} != {STACK_BASE - 4 * ARG_WORDS:#x}, the three stack words left in place")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("dword_count_rounds_up", "the dword count rounds the size up instead of down"),
    ("remainder_skipped", "the trailing bytes do not get copied"),
    ("bytes_before_dwords", "the remainder loop runs ahead of the dwords"),
    ("snapshot_source", "the source is read from a snapshot taken before any write"),
    ("rem_mask_widened", "the remainder mask is 7 instead of 3"),
    ("dst_src_swapped", "each dword moves back from the destination into the source"),
]


def fixed_cases():
    """Sizes and layouts; each bend diverges on at least one of them."""
    return [
        {"tag": "plain with remainder", "src": 0x40, "dst": 0x240, "size": 0x1F},
        {"tag": "overlapping slide", "src": 0x100, "dst": 0x104, "size": 9},
        {"tag": "single dword", "src": 0x60, "dst": 0x260, "size": 4},
        {"tag": "table seed shape", "src": 0x300, "dst": 0x100, "size": 0x40},
        {"tag": "one byte only", "src": 0x90, "dst": 0x290, "size": 1},
        {"tag": "wide mask residue", "src": 0xB0, "dst": 0x3B0, "size": 5},
    ]


def random_case(rng):
    src = rng.randrange(0, BUF - 0x40) & ~3
    dst = rng.randrange(0, BUF - 0x40) & ~3
    size = rng.choice([rng.randint(0, 0x100), rng.randint(0, 8), 0x204])
    return {"tag": "random", "src": src, "dst": dst, "size": min(size, BUF - max(src, dst))}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        try:
            run_one(machine, case, 0x1000 * (case_index + 1), None)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_006b1160 implode_forward_copy")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            try:
                run_one(machine, case, 0x1000 * (case_index + 1), name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()