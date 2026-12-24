#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045e610: Handle 7-byte client packet 0x60 (copy, verify player, dispatch).

    cd tools/emu && .venv/bin/python net_pkt60_handle.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045e610
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045E610
FN_GET_PLAYER = 0x00463DE0
FN_FMT_LINE = 0x00408090
FN_LOG_FATAL = 0x00408A60
FN_EXIT = 0x00681E09
FN_DISPATCH = 0x004BDF30
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_fatal_line",
    "wrong_exit_code",
    "skip_null_check",
    "drop_byte_6",
    "corrupt_word_4",
    "corrupt_dword_0",
)


def fixed_cases():
    # (pkt_7bytes, player_ret, disp_ret)
    return [
        (b"\x60\x01\x02\x03\x04\x05\x06", 0, 0x11),
        (b"\x60\x11\x22\x33\x44\x55\x66", 0x20000000, 0x22),
        (b"\x60\xFF\xEE\xDD\xCC\xBB\xAA", 1, 0x33),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            bytes(rng.randint(0, 255) for _ in range(7)),
            0 if rng.random() < 0.25 else (rng.getrandbits(32) | 1),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(pkt, player_ret, disp_ret, defect=None):
    events = [("get_player",)]
    if player_ret == 0 and defect != "skip_null_check":
        line = 0xD22 if defect == "wrong_fatal_line" else 0xD21
        code = 0 if defect == "wrong_exit_code" else 0xFFFFFFFF
        events.extend([("fmt", line), ("fatal", 0x006CC837, 0x77770000), ("exit", code)])
        return (True, None, tuple(events))
    buf = bytearray(pkt)
    if defect == "drop_byte_6":
        buf[6] ^= 0xFF
    elif defect == "corrupt_word_4":
        buf[4] ^= 0xFF
    elif defect == "corrupt_dword_0":
        buf[0] ^= 0xFF
    events.append(("dispatch", bytes(buf)))
    return (False, disp_ret & 0xFFFFFFFF, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x45E610)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pkt_buf = machine.alloc(16)
    state = {"events": [], "exited": False, "player_ret": 0, "disp_ret": 0}

    def on_player(e):
        state["events"].append(("get_player",))
        return state["player_ret"]

    def on_fmt(e):
        state["events"].append(("fmt", e.arg(0)))
        return 0x77770000

    def on_fatal(e):
        state["events"].append(("fatal", e.arg(0), e.arg(1)))
        return 0

    def on_exit(e):
        state["events"].append(("exit", e.arg(0)))
        state["exited"] = True
        e.mu.emu_stop()
        return 0

    def on_dispatch(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        state["events"].append(("dispatch", e.read(ecx, 7)))
        return state["disp_ret"]

    machine.hook(FN_GET_PLAYER, on_player, 0)
    machine.hook(FN_FMT_LINE, on_fmt, 0)
    machine.hook(FN_LOG_FATAL, on_fatal, 0)
    machine.hook(FN_EXIT, on_exit, 0)
    machine.hook(FN_DISPATCH, on_dispatch, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for pkt, player_ret, disp_ret in cases:
        state["events"].clear()
        state["exited"] = False
        state["player_ret"] = player_ret
        state["disp_ret"] = disp_ret
        machine.mu.mem_write(pkt_buf, pkt)
        eax = machine.call(FUNC, ecx=pkt_buf, limit=CALL_LIMIT)
        ret = None if state["exited"] else (eax & 0xFFFFFFFF)
        actuals.append((state["exited"], ret, tuple(state["events"])))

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
