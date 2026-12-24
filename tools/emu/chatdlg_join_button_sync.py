#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004437e0: Enable ChatDlg join button while join-name editbox holds text.

    cd tools/emu && .venv/bin/python chatdlg_join_button_sync.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004437e0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004437E0
EDITBOX_TEXT = 0x004FDD90
TO_ANSI = 0x00526F70
BTN_ENABLE = 0x004F96F0
G_EDITBOX = 0x00798BD4
G_JOIN_BTN = 0x00798BCC
MAX_LEN = 0xFF
CALL_LIMIT = 20000

CLAIMS = (
    "always_enable",
    "always_disable",
    "enable_on_empty_str",
    "require_len_ge_2",
    "wrong_max_len",
    "wrong_button_global",
)


def model(editbox, btn, text_ptr, ansi_bytes, btn_ret, defect=None):
    events = [("editbox_text", editbox)]
    enable = 0
    if text_ptr != 0:
        ml = MAX_LEN + 1 if defect == "wrong_max_len" else MAX_LEN
        events.append(("to_ansi", text_ptr, ml))
        n = ansi_bytes.index(0) if 0 in ansi_bytes else len(ansi_bytes)
        if defect == "enable_on_empty_str":
            enable = 1
        elif defect == "require_len_ge_2":
            enable = 1 if n >= 2 else 0
        else:
            enable = 1 if n >= 1 else 0
    if defect == "always_enable":
        enable = 1
    elif defect == "always_disable":
        enable = 0
    target_btn = editbox if defect == "wrong_button_global" else btn
    events.append(("btn_enable", target_btn, enable))
    return (btn_ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4437E0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "text_ptr": 0, "ansi": b"\x00", "btn_ret": 0}

    def on_editbox_text(e):
        state["events"].append(("editbox_text", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["text_ptr"]

    def on_to_ansi(e):
        buf = e.mu.reg_read(UC_X86_REG_ECX)
        txt = e.mu.reg_read(UC_X86_REG_EDX)
        ml = e.arg(0)
        state["events"].append(("to_ansi", txt, ml))
        e.mu.mem_write(buf, state["ansi"])
        return buf

    def on_btn_enable(e):
        state["events"].append((
            "btn_enable",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return state["btn_ret"]

    machine.hook(EDITBOX_TEXT, on_editbox_text, 0)
    machine.hook(TO_ANSI, on_to_ansi, 1)
    machine.hook(BTN_ENABLE, on_btn_enable, 0)

    rng = random.Random(args.seed)
    cases = [
        (0x1001, 0x2002, 0, b"\x00", 0xAA),
        (0x1001, 0x2002, 0x3003, b"\x00", 0xBB),
        (0x1001, 0x2002, 0x3003, b"a\x00", 0xCC),
        (0x1001, 0x2002, 0x3003, b"game1\x00", 0xDD),
    ]
    for _ in range(args.count):
        eb = rng.getrandbits(32)
        btn = rng.getrandbits(32)
        tp = rng.choice((0, rng.getrandbits(32) | 1))
        kind = rng.choice(("empty", "one", "multi"))
        if kind == "empty":
            ab = b"\x00"
        elif kind == "one":
            ab = bytes([rng.randint(0x21, 0x7E), 0])
        else:
            ab = bytes(rng.randint(0x21, 0x7E) for _ in range(rng.randint(2, 16))) + b"\x00"
        cases.append((eb, btn, tp, ab, rng.getrandbits(32)))

    actuals = []
    for eb, btn, tp, ab, bret in cases:
        machine.w32(G_EDITBOX, eb)
        machine.w32(G_JOIN_BTN, btn)
        state["events"].clear()
        state["text_ptr"] = tp
        state["ansi"] = ab
        state["btn_ret"] = bret
        eax = machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
