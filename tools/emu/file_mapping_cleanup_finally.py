#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00516c01: SEH __finally cleanup for file mapping (UnmapViewOfFile, CloseHandle, LastError).

    cd tools/emu && .venv/bin/python file_mapping_cleanup_finally.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00516c01
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00516C01
IAT_GET_LAST_ERR = 0x006CC1B4
IAT_UNMAP_VIEW = 0x006CC2F8
IAT_CLOSE_HANDLE = 0x006CC134
IAT_SET_LAST_ERR = 0x006CC2E4
CALL_LIMIT = 5000

CLAIMS = (
    "skip_unmap",
    "skip_map_close",
    "wrong_file_sentinel_zero",
    "skip_set_last_error",
    "wrong_restored_error",
    "swap_ebp_offsets",
)


def model(last_err, sentinel, view_ptr, map_hdl, file_hdl, defect=None):
    events = [("get_err",)]
    vp, mh = (map_hdl, view_ptr) if defect == "swap_ebp_offsets" else (view_ptr, map_hdl)
    if defect != "skip_unmap" and vp != sentinel:
        events.append(("unmap", vp))
    if defect != "skip_map_close" and mh != sentinel:
        events.append(("close", mh))
    file_bad = 0 if defect == "wrong_file_sentinel_zero" else 0xFFFFFFFF
    if file_hdl != file_bad:
        events.append(("close", file_hdl))
    if defect != "skip_set_last_error":
        restored = 0 if defect == "wrong_restored_error" else last_err
        events.append(("set_err", restored))
    return tuple(events)


def fixed_cases():
    return [
        (5, 0, 0x1000, 0x2000, 0x3000),
        (13, 0, 0, 0, 0xFFFFFFFF),
        (2, 0, 0, 0x2004, 0),
        (99, 0x77, 0x77, 0x88, 0xFFFFFFFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        sent = rng.choice((0, 0, 0x1234))
        vp = sent if rng.choice((True, False)) else rng.getrandbits(32)
        mh = sent if rng.choice((True, False)) else rng.getrandbits(32)
        fh = rng.choice((0xFFFFFFFF, 0, rng.getrandbits(32)))
        out.append((rng.getrandbits(32), sent, vp, mh, fh))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x516C01)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    frame_base = machine.alloc(0x80)
    frame_ebp = frame_base + 0x40
    state = {"events": [], "err": 0}

    def add_iat(iat_addr, name, fn, nstack):
        slot = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[slot] = (name, lambda e: (fn(e), nstack))
        machine.w32(iat_addr, slot)

    add_iat(IAT_GET_LAST_ERR, "GetLastError", lambda e: (state["events"].append(("get_err",)) or state["err"]), 0)
    add_iat(IAT_UNMAP_VIEW, "UnmapViewOfFile", lambda e: (state["events"].append(("unmap", e.arg(0))) or 1), 1)
    add_iat(IAT_CLOSE_HANDLE, "CloseHandle", lambda e: (state["events"].append(("close", e.arg(0))) or 1), 1)
    add_iat(IAT_SET_LAST_ERR, "SetLastError", lambda e: (state["events"].append(("set_err", e.arg(0))) or 0), 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for last_err, sentinel, view_ptr, map_hdl, file_hdl in cases:
        state["events"].clear()
        state["err"] = last_err
        machine.w32(frame_ebp - 0x24, view_ptr)
        machine.w32(frame_ebp - 0x28, map_hdl)
        machine.call(
            FUNC,
            regs={"ebp": frame_ebp, "ebx": sentinel, "edi": file_hdl},
            limit=CALL_LIMIT,
        )
        actuals.append(tuple(state["events"]))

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
