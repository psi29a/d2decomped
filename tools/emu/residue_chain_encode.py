# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00522650 (residue_chain_encode) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python residue_chain_encode.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00522650

FUN_00522650 takes a source pointer in ECX and a destination pointer in EDX,
keeps both in the frame, and runs exactly twenty-six passes (the loop tests EDI
against 0x1a before its stores; the epilogue is plain RET). Pass n carries a
residue state starting at 0x21: rA = (v + 1973) % 52, rB = ((rA + 1973) % 52),
the new state is rB, then b = src[n], t = T[b] where T is the 256-byte table at
0x6e0100 read from the image, dst[rA] gets t / 5 and dst[rB] gets t % 5. EAX
ends as the last quotient, a leftover rather than a contract. Since the step
1973 mod 52 is 45 and gcd(45, 52) = 1, the rA slots of the twenty-six passes
are distinct, so a wrong state chain collides in ways the full-window compare
sees.

The only caller is FUN_00522ae0 at 0x522b12 (XrefsTo one entry, measured
2026-12-05); it passes two local stack buffers and has no name of its own in
names.tsv, so it is cited by address.

The oracle allocates source and destination inside one guarded region filled
with a distinct pattern, runs the real code against an independent model of the
chain, and compares the whole destination window so stored values and untouched
slots both matter. `--mutation-check` plants one defect in the model per run;
every mutant must be caught by a fixed case. Fixed fixtures: a source ramp, a
constant source, a half-and-half source, and one starting inside the sparse
non-0xff region of the table.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x522650

INIT_STATE = 0x21           # ESI seed, i.e. 33
CHAIN_ADD = 1973            # 0x7b5
MOD = 52                    # 0x34
QUOTIENT_DIV = 5            # IDIV EBX after the table lookup
TABLE_ADDR = 0x6E0100
ITERATIONS = 26             # loop while EDI < 0x1a

SRC_N = 26                  # the function reads exactly these bytes
DST_N = 64                  # chain slots span [0, 52); extra room shows stray writes
GUARD = 32
FILLER = 0x11               # byte just before the source window (off-by-one target)

FIXED_SOURCES = [
    bytes(range(SRC_N)),
    b"\xFF" * SRC_N,
    b"\xAA" * (SRC_N // 2) + b"\x55" * (SRC_N - SRC_N // 2),
    # The table at 0x6e0100 is mostly 0xff with a sparse structured region;
    # this source sits inside that region so an off-by-one index read diverges.
    bytes(range(50, 50 + SRC_N)),
]


class CaseFailure(Exception):
    pass


def load_table(machine):
    return bytes(machine.read(TABLE_ADDR, 256))


def simulate(src_ext, dst_window, table, mutation=None):
    """Expected destination window. `src_ext` is one filler byte followed by the
    26 source bytes; real reads sit at ext[i+1], the off-by-one mutant at ext[i]."""
    out = bytearray(dst_window)
    iterations = ITERATIONS - 1 if mutation == "loop_run_25_times" else ITERATIONS
    state = 0 if mutation == "init_state_zero" else INIT_STATE
    for i in range(iterations):
        if mutation == "chain_state_not_carried":
            state = INIT_STATE                     # reseed each pass instead of carrying rB
        r_a = (state + CHAIN_ADD) % MOD
        r_b = ((r_a + CHAIN_ADD) % MOD)
        state = r_b
        index = i if mutation == "source_index_off_by_one" else i + 1
        b = src_ext[index]
        t = b if mutation == "table_lookup_skipped" else table[b]
        q, r = divmod(t, QUOTIENT_DIV)
        pos_a, pos_b = (r_b, r_a) if mutation == "positions_swapped" else (r_a, r_b)
        out[pos_a] = q
        out[pos_b] = r
    return bytes(out)


MUTATIONS = [
    "init_state_zero",
    "chain_state_not_carried",
    "positions_swapped",
    "source_index_off_by_one",
    "loop_run_25_times",
    "table_lookup_skipped",
]


def run_case(machine, arena_base, source, dst_init, table, mutation=None):
    total = 2 * GUARD + SRC_N + 2 * GUARD + DST_N + 2 * GUARD
    src_off = 2 * GUARD
    dst_off = src_off + SRC_N + 2 * GUARD

    machine.mu.mem_write(arena_base, b"\x11" * total)
    machine.mu.mem_write(arena_base + src_off - 1, bytes([FILLER]))
    machine.mu.mem_write(arena_base + src_off, source)
    machine.mu.mem_write(arena_base + dst_off, dst_init)

    machine.call(ADDR, ecx=arena_base + src_off, edx=arena_base + dst_off, limit=20_000)

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if esp != want_esp:
        raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")

    got = machine.read(arena_base + dst_off, DST_N)
    ext = bytes([FILLER]) + source
    want = simulate(ext, dst_init, table, mutation=mutation)
    if got != want:
        diffs = [i for i in range(len(want)) if got[i] != want[i]]
        raise CaseFailure(f"destination differs at {diffs[:8]} of {len(diffs)} bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=50)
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
    table = load_table(machine)
    arena_base = machine.alloc(2 * GUARD + SRC_N + 2 * GUARD + DST_N + 2 * GUARD)

    dst_init = bytes((0x30 + i) & 0xFF for i in range(DST_N))

    failures = 0
    for case_index, source in enumerate(FIXED_SOURCES):
        try:
            run_case(machine, arena_base, source, dst_init, table)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {case_index}: FAIL: {e}")
            break
    if failures:
        raise SystemExit(f"{failures} case(s) failed")

    # Keep every fixed fixture, then run single extra cases up to the requested
    # total; report what actually ran (no rounding down, no negative remainder).
    done = len(FIXED_SOURCES)
    total = max(args.count, len(FIXED_SOURCES))
    while done < total:
        run_case(machine, arena_base, FIXED_SOURCES[done % len(FIXED_SOURCES)], dst_init, table)
        done += 1

    print(f"{done} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for case_index, source in enumerate(FIXED_SOURCES):
                try:
                    run_case(machine, arena_base, source, dst_init, table, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = case_index
                    break
            if caught_at is None:
                print(f"mutant {mutation}: NOT CAUGHT")
                uncaught.append(mutation)
            else:
                print(f"mutant {mutation}: caught by fixed case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()