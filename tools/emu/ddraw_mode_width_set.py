# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00511df0 (ddraw_mode_width_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python ddraw_mode_width_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00511df0

FUN_00511df0 stores the driver's mode-width globals from its single argument
in ECX: DAT_0x88129c becomes 0, and DAT_0x8812a0 becomes 0x320 (800) when
ECX is nonzero, else 0x280 (640). EAX ends at 0 on both paths. Plain `ret`.
Only caller: FUN_00511210 at 0x511271, the resolution change path that also
sets DAT_0x7c9138/DAT_0x7c913c (buffer width and height); measured 2026-12-04.

The oracle seeds both globals with sentinels before every call so a mutation
that skips a store cannot hide, runs the function once per case and requires
the two dwords to match the expectation computed from ECX alone, EAX to be 0
and EIP at RET_MAGIC. `--mutation-check` plants one defect at a time in the
model and requires each to be caught on some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x511DF0
G_FLAG = 0x88129C        # receives 0 on every path
G_WIDTH = 0x8812A0       # 0x320 (800) when ECX != 0, else 0x280 (640)
SENTINEL = 0xDEADBEEF

LIMIT = 1_000


def model(ecx, mutation=None):
    """The two dwords the function must leave behind for one value of ECX."""
    wide = ecx != 0
    if mutation == "zero_maps_to_wide":                   # bug: the branches are inverted
        wide = not wide
    return {"G_FLAG": 0, "G_WIDTH": 0x320 if wide else 0x280}


MUTATIONS = (
    "zero_maps_to_wide",   # ecx == 0 gets 800 and nonzero gets 640
    "skip_flag_store",     # never writes DAT_0x88129c (the sentinel would survive)
    "width_always_narrow", # always stores 640 regardless of ECX
    "width_missing",       # never writes DAT_0x8812a0 at all
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 5:
        raise SystemExit("--count must be at least 5 (the four boundary values plus one random)")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    fixed = (0, 1, 0x80000000, 0xFFFFFFFF)        # both sides of the zero test plus extremes
    cases = list(fixed) + [rng.getrandbits(32) for _ in range(args.count - len(fixed))]

    def run_case(ecx):
        machine.w32(G_FLAG, SENTINEL)             # so a skipped store is visible
        machine.w32(G_WIDTH, SENTINEL)
        got_ret = machine.call(ADDR, ecx=ecx & 0xFFFFFFFF, limit=LIMIT)
        eip_after = machine.mu.reg_read(emu.UC_X86_REG_EIP)
        if eip_after != emu.RET_MAGIC:            # the plain ret unwound to a real return
            raise SystemExit(f"ecx={ecx:#x}: did not return (EIP {eip_after:#x})")
        return got_ret & 0xFFFFFFFF, machine.r32(G_FLAG), machine.r32(G_WIDTH)

    def tag(mutation):
        return "" if mutation is None else f"mutation {mutation}"

    def check(mutation):
        for number, ecx in enumerate(cases):
            got_ret, flag_now, width_now = run_case(ecx)
            want = model(ecx, mutation)
            if mutation == "skip_flag_store":     # bug: the store never runs
                want["G_FLAG"] = SENTINEL
            if mutation == "width_missing":       # bug: the width store never runs
                want["G_WIDTH"] = SENTINEL
            if mutation == "width_always_narrow": # bug: 640 always
                want["G_WIDTH"] = 0x280
            if flag_now != want["G_FLAG"]:
                raise SystemExit(f"{tag(mutation)} case {number} ecx={ecx:#x}: DAT_0x88129c is {flag_now:#x}, want {want['G_FLAG']:#x}")
            if width_now != want["G_WIDTH"]:
                raise SystemExit(f"{tag(mutation)} case {number} ecx={ecx:#x}: DAT_0x8812a0 is {width_now:#x}, want {want['G_WIDTH']:#x}")
            if got_ret != 0:                      # EAX survives the prologue as 0 on both paths
                raise SystemExit(f"{tag(mutation)} case {number} ecx={ecx:#x}: returned {got_ret:#x}, want 0")

    check(None)
    print(f"ok: {len(cases)} cases of FUN_00511df0 (ddraw_mode_width_set)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            try:
                check(mutation)
            except SystemExit as err:
                print(f"caught {mutation}: {err}")
            else:
                raise SystemExit(f"FAIL mutation {mutation} not caught")


if __name__ == "__main__":
    main()