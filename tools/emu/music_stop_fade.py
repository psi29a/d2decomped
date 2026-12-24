#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00514960: Stop current music song, clear playlist flag, and fade out if streaming.

    cd tools/emu && .venv/bin/python music_stop_fade.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00514960
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00514960
DAT_SONG = 0x00881794
DAT_PLAYLIST = 0x00881798
SAMPLE_STREAMING = 0x00515C30
SAMPLE_FADE = 0x00515C60
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_song_check",
    "skip_clear_playlist_flag",
    "invert_streaming_branch",
    "always_fade",
    "wrong_fade_duration",
    "wrong_fade_edx",
)


def model(song, init_playlist, streaming_ret, defect=None):
    song &= 0xFFFFFFFF
    init_playlist &= 0xFFFFFFFF
    if song == 0 and defect != "skip_null_song_check":
        return (init_playlist, ())
    playlist_after = init_playlist if defect == "skip_clear_playlist_flag" else 0
    events = [("streaming", song, playlist_after)]
    is_streaming = streaming_ret != 0
    if defect == "invert_streaming_branch":
        do_fade = not is_streaming
    elif defect == "always_fade":
        do_fade = True
    else:
        do_fade = is_streaming
    if do_fade:
        dur = 0x64 if defect == "wrong_fade_duration" else 0xC8
        edx = 1 if defect == "wrong_fade_edx" else 0
        events.append(("fade", song, edx, dur))
    return (playlist_after, tuple(events))


def fixed_cases():
    return [
        (0, 1, 1),
        (0, 0x55, 0),
        (0x11223344, 1, 0),
        (0x11223344, 1, 1),
        (0xAABBCCDD, 0x77, 5),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        song = rng.choice((0, rng.randint(1, 0x7FFFFFFF), rng.randint(1, 0x7FFFFFFF)))
        cases.append((song, rng.choice((0, 1, 0x42)), rng.choice((0, 1, 2))))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x514960)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "streaming_ret": 0}

    def on_streaming(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        state["events"].append(("streaming", ecx, e.r32(DAT_PLAYLIST)))
        return state["streaming_ret"]

    def on_fade(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("fade", ecx, edx, e.arg(0)))
        return 0

    machine.hook(SAMPLE_STREAMING, on_streaming, 0)
    machine.hook(SAMPLE_FADE, on_fade, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for song, init_playlist, streaming_ret in cases:
        machine.w32(DAT_SONG, song)
        machine.w32(DAT_PLAYLIST, init_playlist)
        state["events"].clear()
        state["streaming_ret"] = streaming_ret
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((machine.r32(DAT_PLAYLIST), tuple(state["events"])))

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
