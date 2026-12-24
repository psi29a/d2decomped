#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004fa760: D2Win Escape-key handler routing to the Esc button or default key handler.

    cd tools/emu && .venv/bin/python d2win_esc_key_handler.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fa760
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FA760
DEFAULT_HANDLER = 0x004F9BF0
CTRL_DISPATCH = 0x00500AB0
POST_CALL = 0x00420290
DAT_ESC_BTN = 0x007D55D0
DAT_MODAL_HEAD = 0x007D55D4
OFF_NEXT = 0x3C
MAX_MODALS = 4
CALL_LIMIT = 20000

CLAIMS = (
    "always_fallback",
    "always_trigger",
    "trigger_when_esc_null",
    "skip_modal_chain_walk",
    "skip_msg_target_write",
    "skip_post_call",
)


def fixed_cases():
    return [
        ("null_esc", 0, -1, 0x11, 0x22),
        ("no_modal", 0, -1, 0x33, 0x44),
        ("modal_match", 1, 0, 0x55, 0x66),
        ("modal_match", 3, 2, 0x77, 0x88),
        ("modal_miss", 2, -1, 0x99, 0xAA),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        kind = rng.choice(["null_esc", "no_modal", "modal_match", "modal_miss"])
        n = 0 if kind in ("null_esc", "no_modal") else rng.randint(1, MAX_MODALS)
        match_idx = rng.randint(0, n - 1) if kind == "modal_match" else -1
        out.append((kind, n, match_idx, rng.getrandbits(32), rng.getrandbits(32)))
    return out


def model(kind, n, match_idx, ret_fb, ret_post, esc_addr, msg_addr, defect=None):
    if defect == "always_fallback":
        return (ret_fb & 0xFFFFFFFF, 0xDEADBEEF, (("fallback", msg_addr),))
    if defect == "always_trigger":
        tgt = 0 if kind == "null_esc" else esc_addr
        return (ret_post & 0xFFFFFFFF, tgt, (("dispatch", msg_addr), ("post", msg_addr)))
    if kind == "null_esc":
        if defect == "trigger_when_esc_null":
            return (ret_post & 0xFFFFFFFF, 0, (("dispatch", msg_addr), ("post", msg_addr)))
        return (ret_fb & 0xFFFFFFFF, 0xDEADBEEF, (("fallback", msg_addr),))
    if kind == "modal_miss":
        return (ret_fb & 0xFFFFFFFF, 0xDEADBEEF, (("fallback", msg_addr),))
    if kind == "modal_match" and match_idx > 0 and defect == "skip_modal_chain_walk":
        return (ret_fb & 0xFFFFFFFF, 0xDEADBEEF, (("fallback", msg_addr),))
    written = 0xDEADBEEF if defect == "skip_msg_target_write" else esc_addr
    events = [("dispatch", msg_addr)]
    if defect != "skip_post_call":
        events.append(("post", msg_addr))
    return (ret_post & 0xFFFFFFFF, written, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4FA760)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    msg = machine.alloc(0x40)
    esc_btn = machine.alloc(0x50)
    others = [machine.alloc(0x50) for _ in range(MAX_MODALS)]
    state = {"events": [], "ret_fb": 0, "ret_post": 0}

    def on_fb(e):
        state["events"].append(("fallback", e.arg(0)))
        return state["ret_fb"]

    def on_dispatch(e):
        state["events"].append(("dispatch", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_post(e):
        state["events"].append(("post", e.arg(0)))
        return state["ret_post"]

    machine.hook(DEFAULT_HANDLER, on_fb, 1)
    machine.hook(CTRL_DISPATCH, on_dispatch, 0)
    machine.hook(POST_CALL, on_post, 1)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for kind, n, match_idx, ret_fb, ret_post in cases:
        state["events"].clear()
        state["ret_fb"] = ret_fb
        state["ret_post"] = ret_post
        machine.w32(msg, 0xDEADBEEF)
        machine.w32(DAT_ESC_BTN, 0 if kind == "null_esc" else esc_btn)
        if n == 0:
            machine.w32(DAT_MODAL_HEAD, 0)
        else:
            chain = [esc_btn if i == match_idx else others[i] for i in range(n)]
            machine.w32(DAT_MODAL_HEAD, chain[0])
            for i in range(n):
                machine.w32(chain[i] + OFF_NEXT, chain[i + 1] if i + 1 < n else 0)
        ret = machine.call(FUNC, msg, limit=CALL_LIMIT)
        actuals.append((ret, machine.r32(msg), tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, esc_btn, msg)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, esc_btn, msg, defect=defect)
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
