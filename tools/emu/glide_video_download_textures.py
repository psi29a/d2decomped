#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050e330: Download left and right Glide video textures via grTexDownloadMipMap.

    cd tools/emu && .venv/bin/python glide_video_download_textures.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050e330
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0050E330
G_TEX0 = 0x00880BE8
G_TEX1 = 0x00880BEC
G_TMU = 0x00880BF4
G_FN_DOWNLOAD = 0x0087EAB8
INFO0 = 0x0072F680
INFO1 = 0x0072F694
MIP_MODE = 3
CALL_LIMIT = 5000

CLAIMS = (
    "skip_second_download",
    "wrong_mip_mode",
    "wrong_first_info",
    "wrong_second_info",
    "swap_tex_addrs",
    "stale_tmu_second_call",
)


def model(tmu0, tmu1, tex0, tex1, defect=None):
    mode = 2 if defect == "wrong_mip_mode" else MIP_MODE
    a0, a1 = (tex1, tex0) if defect == "swap_tex_addrs" else (tex0, tex1)
    i0 = INFO1 if defect == "wrong_first_info" else INFO0
    i1 = INFO0 if defect == "wrong_second_info" else INFO1
    calls = [(tmu0, a0, mode, i0)]
    if defect != "skip_second_download":
        second_tmu = tmu0 if defect == "stale_tmu_second_call" else tmu1
        calls.append((second_tmu, a1, mode, i1))
    return tuple(calls)


def fixed_cases():
    return [
        (0, 0, 0x1000, 0x2000),
        (1, 2, 0x12345678, 0x9ABCDEF0),
        (0, 1, 0, 0xFFFFFFFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        out.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x50E330)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"calls": [], "next_tmu": 0}

    def on_download(e):
        call = (e.arg(0), e.arg(1), e.arg(2), e.arg(3))
        state["calls"].append(call)
        if len(state["calls"]) == 1:
            e.w32(G_TMU, state["next_tmu"])
        return 0

    slot = emu.STUB + 16 * (len(machine.slots) + 1)
    machine.slots[slot] = ("grTexDownloadMipMap", lambda e: (on_download(e), 4))
    machine.w32(G_FN_DOWNLOAD, slot)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for tmu0, tmu1, tex0, tex1 in cases:
        state["calls"].clear()
        state["next_tmu"] = tmu1
        machine.w32(G_TMU, tmu0)
        machine.w32(G_TEX0, tex0)
        machine.w32(G_TEX1, tex1)
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append(tuple(state["calls"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
