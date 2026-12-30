# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004549f0 (centred_label_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python centred_label_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004549f0

FUN_004549f0 (0x004549f0..0x00454a6d, 126 bytes) draws a label centred on a
span: EBX the wide text, three stack words (ret 0xc), the font, the y and
the colour. It zeroes a 0x200-byte buffer and asks FUN_00454880 for the
span rectangle (left, top, right, bottom). It returns when that answers 0
or the text is null. Otherwise it selects the font with FUN_00502ef0,
copies the text into the buffer with FUN_005267e0, measures it with
FUN_00501820 and draws it with FUN_00502320(buffer, x, y, colour, 1) at
x = (left + right) / 2 - width / 2 (signed halves), then restores the
previous font. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 8000
SEED = 691
NAME = "centred_label_draw"

FUNC = 0x004549F0
SPAN = 0x00454880
SET_FONT = 0x00502EF0
COPY = 0x005267E0
WIDTH = 0x00501820
DRAW = 0x00502320
PREV_FONT = 0x1234
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts
ARGS = 3                                         # font, y, colour (ret 0xc)
BUF_OFF = 0x210                                  # the local buffer under EBP
BUF_LEN = 0x200
POISON = 0xA5                                    # a missing clear leaves its mark

STATE = {}
CALLS = []


def ecx(e):
    return e.mu.reg_read(UC_X86_REG_ECX)


def on_span(e):
    rect = ecx(e)
    STATE["rect"] = rect
    for i, v in enumerate(STATE["span"]):
        e.w32(rect + 4 * i, v)
    label = "span rectangle" if rect == e.mu.reg_read(UC_X86_REG_EBP) - 0x10 else rect
    CALLS.append(("span", label))
    return STATE["span_ok"]


def on_font(e):
    arg = ecx(e)
    if not STATE["font_set"]:
        STATE["font_set"] = True
        CALLS.append(("font", arg == STATE["font"]))
        return PREV_FONT
    CALLS.append(("restore", arg))
    return 0


def on_copy(e):
    buf = ecx(e)
    if buf != e.mu.reg_read(UC_X86_REG_EBP) - 0x210:
        raise RuntimeError(f"copy destination {buf:#x} is not the local buffer")
    STATE["buf"] = buf
    zeroed = all(b == 0 for b in e.read(buf, 0x200))
    CALLS.append(("copy", e.mu.reg_read(UC_X86_REG_EDX) == STATE["text"], zeroed))
    return 0


def on_width(e):
    CALLS.append(("width", ecx(e) == STATE["buf"]))
    return STATE["width"]


def on_draw(e):
    CALLS.append(("draw", ecx(e) == STATE["buf"], e.mu.reg_read(UC_X86_REG_EDX),
                  e.arg(0), e.arg(1), e.arg(2)))
    return 0


def setup(machine):
    machine.hook(SPAN, on_span, 0)
    machine.hook(SET_FONT, on_font, 0)
    machine.hook(COPY, on_copy, 0)
    machine.hook(WIDTH, on_width, 0)
    machine.hook(DRAW, on_draw, 3)


def run_case(machine, case):
    CALLS.clear()
    text = machine.alloc(0x20) if case["text"] else 0
    font = machine.alloc(4)
    STATE.update(text=text, font=font, span=case["span"], span_ok=case["span_ok"],
                 width=case["width"], font_set=False, buf=None)
    # The call reuses the stack: plant the buffer bytes nonzero first, so the
    # copy hook's "all zero" answer comes from this call's own clear.
    ebp = SP_INIT - 4 * (ARGS + 1) - 4
    machine.mu.mem_write(ebp - BUF_OFF, bytes([POISON]) * BUF_LEN)
    machine.call(FUNC, font, case["y"], case["colour"], limit=LIMIT, require_return=True,
                 regs={"ebx": text})
    return list(CALLS)


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def half(v):
    return (s32(v) >> 1) & 0xFFFFFFFF


def model(case, centred=1, use_right=True):
    calls = [("span", "span rectangle")]
    if not case["span_ok"] or not case["text"]:
        return calls
    left, _, right, _ = case["span"]
    mid = (left + (right if use_right else left)) & 0xFFFFFFFF
    x = (half(mid) - half(case["width"])) & 0xFFFFFFFF
    calls += [("font", True), ("copy", True, True), ("width", True),
              ("draw", True, x, case["y"], case["colour"], centred),
              ("restore", PREV_FONT)]
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "not_centred":
        return model(case, centred=0)
    if name == "left_only":
        return model(case, use_right=False)
    if name == "width_not_halved":
        calls = model(case)
        if len(calls) > 1:
            left, _, right, _ = case["span"]
            x = (half((left + right) & 0xFFFFFFFF) - case["width"]) & 0xFFFFFFFF
            d = list(calls[4])
            d[2] = x
            calls[4] = tuple(d)
        return calls
    if name == "null_text_drawn":
        return model(dict(case, text=True))
    raise ValueError(name)


MUTATIONS = {
    "not_centred": "draw flag 0 instead of centred (1)",
    "left_only": "span middle taken from the left edge only",
    "width_not_halved": "full text width subtracted instead of half",
    "null_text_drawn": "null text drawn anyway",
}

FIXED_CASES = [
    {"text": True, "span_ok": 0, "span": [10, 0, 110, 20], "width": 40, "y": 5, "colour": 1},
    {"text": False, "span_ok": 1, "span": [10, 0, 110, 20], "width": 40, "y": 5, "colour": 1},
    {"text": True, "span_ok": 1, "span": [10, 0, 110, 20], "width": 40, "y": 5, "colour": 1},
    {"text": True, "span_ok": 1, "span": [0, 0, 101, 20], "width": 33, "y": 7, "colour": 4},
    {"text": True, "span_ok": 1, "span": [0xFFFFFFF0, 0, 0xFFFFFFF8, 20], "width": 9, "y": 1, "colour": 2},
    {"text": True, "span_ok": 1, "span": [5, 0, 6, 20], "width": 0xFFFFFFFF, "y": 1, "colour": 2},
    {"text": True, "span_ok": 2, "span": [100, 0, 300, 20], "width": 50, "y": 9, "colour": 0},
]


def make_case(rng):
    def pick():
        return rng.choice([rng.randrange(0, 800), rng.randrange(1 << 32)])
    return {"text": rng.random() < 0.85, "span_ok": rng.choice([0, 1, 1, 1]),
            "span": [pick(), pick(), pick(), pick()], "width": pick(),
            "y": rng.randrange(1 << 32), "colour": rng.randrange(0, 8)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    if not args.exe or not Path(args.exe).is_file():
        raise SystemExit("pass --exe /path/to/Game.exe")
    if sha256(args.exe) != GAME_SHA256:
        raise SystemExit("unexpected Game.exe sha256")

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    machine = emu.Emu(args.exe)
    setup(machine)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        try:
            actual = run_case(machine, case)
        except RuntimeError as err:
            fails.append(f"case {idx}: {err}")
            results.append(None)
            continue
        results.append(actual)
        exp = predict(case)
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, case) != actual
                       for case, actual in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
