# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00404110 (bounded_str_copy) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bounded_str_copy.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00404110

FUN_00404110 copies a string from the pointer in EDI into the buffer at EDX
with ECX as the budget, and returns EAX; plain `RET`. The code
(0x404110..0x40414f) works as follows:

* ECX == 0: nothing is written to the destination, and it scans forward from
  the source start until a NUL.
* otherwise it copies bytes one at a time (a NUL byte is copied too), giving
  up after at most ECX-1 bytes; two exits then diverge:
  - on a NUL with budget left, it returns immediately without any further
    write, EAX = (position just past the NUL - source start) - 1;
  - when the budget ran out instead, it writes one NUL at the end of what was
    copied and scans forward from where the copy stopped until a NUL.
* Every returning path yields (final scan position - source start) - 1.

Callers in the image: FUN_00403fa0 (path building) and FUN_004040b0, which
passes a budget of 0x400 with the source in DAT_006ff940. The oracle builds
source layouts with known bytes past every terminator (including unterminated
ones whose scan runs into a delayed tail), fills destination buffers behind
guard regions, and compares both the destination bytes and EAX against the
model. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x404110
GUARD = 64           # guard regions around the destination buffer


def i32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def model(src_mem, ecx, dst_init, mutation):
    """The expected (dst bytes, EAX) for FUN_00404110.

    `src_mem` is readable exactly as the code would see it and the source
    starts at index 0; `dst_init` is the destination buffer's content before
    the call.
    """
    out = bytearray(dst_init)
    budget = i32(ecx)
    q = start = 0

    def read(i):
        return src_mem[i] & 0xFF

    early_exit = None                # EAX when a NUL was found with budget left
    reach_nullterm = False           # the single NULLTERM write at 0x404139, from either path
    if budget == 0:
        pass                                        # no copy at all; the scan starts at the source
    elif budget - 1 == 0:
        reach_nullterm = True                       # JZ straight into the NULLTERM write
    else:
        left = budget if mutation == "budget_full" else budget - 1   # bug: one byte too many
        q = start + 1 if mutation == "src_off_by_one" else start     # bug: copy starts one byte late
        while True:
            c = read(q)
            assert q - start < len(out), "case writes outside the destination buffer"
            out[q - start] = c
            q += 1
            if c == 0:                                     # TEST CL; JZ to the budget check
                if left != 0:
                    early_exit = (q - start) - 1           # return without further writes
                    break
                reach_nullterm = True                      # NUL on the last allowed byte
            else:
                left -= 1                                  # SUB ESI; JNZ back while positive
                if left == 0:
                    reach_nullterm = True
                    break

    if early_exit is not None:
        return bytes(out), early_exit & 0xFFFFFFFF

    skipped = mutation == "empty_budget_null_term" and budget - 1 == 0   # bug on the ECX==1 path
    if reach_nullterm and mutation != "no_null_terminate" and not skipped:
        out[q - start] = 0                                 # MOV byte [EDX],0 at 0x404139

    while True:                                            # scan until the next NUL
        c = read(q)
        q += 1
        if c == 0:
            break

    return bytes(out), ((q - start) - 1) & 0xFFFFFFFF


def build_src(src):
    """The readable layout for a case source: unterminated sources get a
    delayed tail so the scan always stops at a NUL it can see."""
    if src.endswith(b"\x00"):
        return src + b"\x00" * 8
    return src + b"~" * 5 + b"\x00" + b"\x00" * 8


def fixed_cases():
    """Budgets around the source length on both sides: empty, one-byte,
    exact fits, early NUL with tail after, and truncations."""
    return [
        (b"", 0), (b"", 1), (b"", 2),
        (b"X", 0), (b"X", 1), (b"X", 2), (b"X", 3),
        (b"XY", 1), (b"XY", 2), (b"XY", 3), (b"XY", 4), (b"XY", 5),
        (b"ABC\0DEF", 3),          # budget stops right before the NUL, tail present
        (b"ABC\0DEF", 1),
        (b"ABCDEFGH", 2), (b"ABCDEFGH", 4), (b"ABCDEFGH", 5),   # truncations into a tail
    ]


def random_cases(rng, n):
    cases = []
    for _ in range(n):
        length = rng.randint(0, 12)
        body = bytes(rng.choice(b"ABCDEFG") for _ in range(length))
        kind = rng.randrange(3)
        src = body + b"\x00" if kind == 0 else body           # terminated / unterminated
        budget = rng.randint(0, length + 4)
        cases.append((src, budget))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))

    def run_case(src_raw, budget):
        mem_src = build_src(src_raw)
        dst_len = max(8, i32(budget) if i32(budget) > 0 else 1)
        src_buf = machine.alloc(len(mem_src))
        machine.mu.mem_write(src_buf, mem_src)
        dst_init = bytes((i * 53 + 9) & 0xFF for i in range(dst_len))
        dst = machine.alloc(GUARD + dst_len + GUARD)
        machine.mu.mem_write(dst, b"\xab" * GUARD + dst_init + b"\xab" * GUARD)
        eax = machine.call(ADDR, regs={"EDI": src_buf}, ecx=budget & 0xFFFFFFFF,
                           edx=dst + GUARD, limit=1_000_000)
        return mem_src, dst_init, eax, machine.read(dst + GUARD, dst_len)

    def check_one(src_raw, budget, mutation):
        mem_src, dst_init, eax, got_dst = run_case(src_raw, budget)
        want_dst, want_ret = model(mem_src, budget, dst_init, mutation)
        problems = []
        if got_dst != want_dst:
            index = next(i for i, (g, w) in enumerate(zip(got_dst, want_dst)) if g != w)
            problems.append(f"dst differs at index {index} (want={want_dst[index]:#x}, "
                            f"got={got_dst[index]:#x})")
        if eax != want_ret:
            problems.append(f"EAX={eax & 0xFFFFFFFF:x} want={want_ret:x}")
        return problems

    for number, (src_raw, budget) in enumerate(cases):
        problems = check_one(src_raw, budget, None)
        if problems:
            raise SystemExit(f"case {number} src={src_raw!r} budget={budget}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_00404110 (bounded_str_copy)")

    if args.mutation_check:
        for mutation in ("no_null_terminate", "budget_full", "empty_budget_null_term",
                         "src_off_by_one"):
            caught = None
            for number, (src_raw, budget) in enumerate(cases):
                problems = check_one(src_raw, budget, mutation)
                if problems:
                    caught = (number, src_raw, budget, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, src_raw, budget, problem = caught
            print(f"caught {mutation}: case {number} src={src_raw!r} budget={budget} {problem}")


if __name__ == "__main__":
    main()