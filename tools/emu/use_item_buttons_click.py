# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c0450 (use_item_buttons_click) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python use_item_buttons_click.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c0450

FUN_004c0450 (0x004c0450..0x004c04df, 144 bytes) handles a click on the
use-item buttons, EBX x and EDI y. It walks the button table, count
[0x7278fc], stride 0x28. A button is hit when its byte +0x727927 is set
and x is within [+0x727912, +0x727916] and y within [+0x72791a,
+0x72791e], inclusive and signed. On a hit it calls FUN_004b9a00(ECX 1,
EDX 0, 0, 0, 0), then FUN_004bfaf0 for button 0 or FUN_004c02f0 for any
other button, and sets EAX to 1. After the loop, when the count is
positive, it clears bytes +0x727926 and +0x727927 of every button. It
answers EAX, 1 when a button was hit. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 8000
SEED = 728
NAME = "use_item_buttons_click"

FUNC = 0x004C0450
PRESS = 0x004B9A00
FIRST = 0x004BFAF0
OTHER = 0x004C02F0
COUNT = 0x007278FC
TABLE = 0x00727900
MAX_BUTTONS = 4


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        machine.hook(PRESS, self._press, 3)
        machine.hook(FIRST, self._first, 0)
        machine.hook(OTHER, self._other, 0)

    def reset(self, case):
        self.case = case
        self.calls = []

    def _press(self, e):
        self.calls.append(("press", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                           e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def _first(self, e):
        self.calls.append(("first",))
        return 0

    def _other(self, e):
        self.calls.append(("other",))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    m = machine
    m.w32(COUNT, case["count"] & 0xFFFFFFFF)
    for i in range(MAX_BUTTONS):
        base = TABLE + i * 0x28
        b = case["buttons"][i]
        m.mu.mem_write(base + 0x26, bytes([b["prev"]]))
        m.mu.mem_write(base + 0x27, bytes([b["active"]]))
        m.w32(base + 0x12, b["x0"] & 0xFFFFFFFF)
        m.w32(base + 0x16, b["x1"] & 0xFFFFFFFF)
        m.w32(base + 0x1A, b["y0"] & 0xFFFFFFFF)
        m.w32(base + 0x1E, b["y1"] & 0xFFFFFFFF)
    answer = m.call(FUNC, limit=LIMIT, require_return=True,
                    regs={"ebx": case["x"] & 0xFFFFFFFF, "edi": case["y"] & 0xFFFFFFFF})
    after = []
    for i in range(MAX_BUTTONS):
        base = TABLE + i * 0x28
        after.append((m.read(base + 0x26, 1)[0], m.read(base + 0x27, 1)[0]))
    return answer, after, list(rig.calls)


def model(case, inclusive=True, clear=True):
    calls = []
    answer = 0
    count = case["count"]
    x, y = case["x"], case["y"]
    if count > 0:
        for i in range(count):
            b = case["buttons"][i]
            if b["active"] == 0:
                continue
            if inclusive:
                hit = b["x0"] <= x <= b["x1"] and b["y0"] <= y <= b["y1"]
            else:
                hit = b["x0"] <= x < b["x1"] and b["y0"] <= y < b["y1"]
            if not hit:
                continue
            calls.append(("press", 1, 0, 0, 0, 0))
            calls.append(("first",) if i == 0 else ("other",))
            answer = 1
    after = []
    for i in range(MAX_BUTTONS):
        b = case["buttons"][i]
        if clear and count > 0 and i < count:
            after.append((0, 0))
        else:
            after.append((b["prev"], b["active"]))
    return answer, after, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "bounds_exclusive":
        return model(case, inclusive=False)
    if name == "flags_kept":
        return model(case, clear=False)
    if name == "active_ignored":
        alt = dict(case, buttons=[dict(b, active=1) for b in case["buttons"]])
        answer, after, calls = model(alt)
        real_after = model(case)[1]
        fixed = []
        for i, (p, a) in enumerate(real_after):
            if case["count"] > 0 and i < case["count"]:
                fixed.append((0, 0))
            else:
                fixed.append((p, a))
        return answer, fixed, calls
    if name == "first_always":
        answer, after, calls = model(case)
        return answer, after, [("first",) if c == ("other",) else c for c in calls]
    raise ValueError(name)


MUTATIONS = {
    "bounds_exclusive": "upper bounds exclusive",
    "flags_kept": "button bytes +0x26 and +0x27 not cleared",
    "active_ignored": "inactive buttons still hit",
    "first_always": "FUN_004bfaf0 called for every button",
}


def button(active=1, x0=0, x1=10, y0=0, y1=10, prev=1):
    return {"active": active, "x0": x0, "x1": x1, "y0": y0, "y1": y1, "prev": prev}


def case(count, x, y, buttons):
    buttons = list(buttons) + [button(prev=1) for _ in range(MAX_BUTTONS - len(buttons))]
    return {"count": count, "x": x, "y": y, "buttons": buttons}


FIXED_CASES = [
    case(2, 5, 5, [button(), button()]),
    case(2, 10, 10, [button(), button(active=0)]),
    case(2, 11, 5, [button(), button()]),
    case(2, 5, 5, [button(active=0), button()]),
    case(0, 5, 5, [button()]),
    case(-1, 5, 5, [button()]),
    case(3, 0, 0, [button(active=0), button(active=0), button()]),
    case(1, -3, -3, [button(x0=-5, x1=-3, y0=-3, y1=2)]),
]


def make_case(rng):
    buttons = [button(active=rng.choice([0, 1, 1]), x0=rng.randrange(-5, 5), x1=rng.randrange(5, 12),
                      y0=rng.randrange(-5, 5), y1=rng.randrange(5, 12), prev=rng.choice([0, 1, 2]))
               for _ in range(MAX_BUTTONS)]
    return {"count": rng.choice([0, 1, 2, 3, 4, -1]), "x": rng.randrange(-6, 13), "y": rng.randrange(-6, 13),
            "buttons": buttons}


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
