# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0059aef0 (palace_guard_let_in) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python palace_guard_let_in.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0059aef0

FUN_0059aef0 (0x0059aef0..0x0059af45, 86 bytes) makes the palace guard stand
aside: EAX the quest record, EDI the event. It sets the record's +0xe byte to
1 and, when its +0x40 word is 0, its +0x46 byte to 1, then sets the +0x40 word
to 2. It calls FUN_005537d0 with ECX the event's +4, EDX 0 and stack 0,
0x59adb0. When the record's +0x11 byte is 1 it looks up the unit
FUN_00552f60(ECX event +4, EDX 2, stack record +0x38); a found unit gets
FUN_00624690(unit, 2) and FUN_00623830(unit). The callees are stubbed and
recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x0059AEF0
FOR_EACH = 0x005537D0
FIND_UNIT = 0x00552F60
SET_MODE = 0x00624690
UPDATE_UNIT = 0x00623830

STATE = {}
CALLS = []


def on_each(e):
    CALLS.append(("each", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                  e.arg(0), e.arg(1)))
    return 0


def on_find(e):
    CALLS.append(("find", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
    return STATE["unit"]


def on_mode(e):
    CALLS.append(("mode", e.arg(0), e.arg(1)))
    return 1


def on_update(e):
    CALLS.append(("update", e.arg(0)))
    return 0


def setup(machine):
    machine.hook(FOR_EACH, on_each, 2)
    machine.hook(FIND_UNIT, on_find, 1)
    machine.hook(SET_MODE, on_mode, 2)
    machine.hook(UPDATE_UNIT, on_update, 1)


def run_case(machine, case):
    CALLS.clear()
    rec = machine.alloc(0x50)
    event = machine.alloc(0x10)
    unit = machine.alloc(0x10)
    machine.mu.mem_write(rec + 0x0E, bytes([case["e"]]))
    machine.mu.mem_write(rec + 0x11, bytes([case["b11"]]))
    machine.mu.mem_write(rec + 0x46, bytes([case["b46"]]))
    machine.mu.mem_write(rec + 0x40, (case["w40"] & 0xFFFF).to_bytes(2, "little"))
    machine.w32(rec + 0x38, case["id"])
    machine.w32(event + 4, case["game"])
    STATE["unit"] = 0 if case["no_unit"] else unit
    machine.call(FUNC, limit=LIMIT, require_return=True, regs={"eax": rec, "edi": event})
    after = (machine.read(rec + 0x0E, 1)[0], machine.read(rec + 0x11, 1)[0],
             machine.read(rec + 0x46, 1)[0], machine.r16(rec + 0x40))
    run = (unit, after, list(CALLS))
    case["_run"] = run
    return after, list(CALLS)


def model(case, unit, mark=0x59ADB0, mode=2, news_always=False):
    b46 = case["b46"]
    if case["w40"] == 0 or news_always:
        b46 = 1
    after = (1, case["b11"], b46, 2)
    calls = [("each", case["game"], 0, 0, mark)]
    if case["b11"] == 1:
        calls.append(("find", case["game"], 2, case["id"]))
        if not case["no_unit"]:
            calls.append(("mode", unit, mode))
            calls.append(("update", unit))
    return after, calls


def predict(case):
    unit = case["_run"][0]
    return model(case, unit)


def mutated_predict(name, case):
    unit = case["_run"][0]
    if name == "mark_59ad50":
        return model(case, unit, mark=0x59AD50)
    if name == "mode_3":
        return model(case, unit, mode=3)
    if name == "news_always":
        return model(case, unit, news_always=True)
    if name == "guard_inverted":
        return model(dict(case, b11=0 if case["b11"] == 1 else 1), unit)
    raise ValueError(name)


MUTATIONS = {
    "mark_59ad50": "callback 0x59ad50 passed instead of 0x59adb0",
    "mode_3": "the guard's mode set to 3",
    "news_always": "+0x46 set even when +0x40 is nonzero",
    "guard_inverted": "the unit looked up when +0x11 is not 1",
}

FIXED_CASES = [
    {"e": 0, "b11": 1, "b46": 0, "w40": 0, "id": 0x1234, "game": 0x5000, "no_unit": False},
    {"e": 0, "b11": 1, "b46": 0, "w40": 0, "id": 0x1234, "game": 0x5000, "no_unit": True},
    {"e": 5, "b11": 0, "b46": 0, "w40": 0, "id": 7, "game": 0x6000, "no_unit": False},
    {"e": 0, "b11": 1, "b46": 0, "w40": 2, "id": 9, "game": 0x7000, "no_unit": False},
    {"e": 0, "b11": 2, "b46": 7, "w40": 1, "id": 9, "game": 0x7000, "no_unit": False},
    {"e": 0, "b11": 1, "b46": 7, "w40": 0xFFFF, "id": 0xFFFFFFFF, "game": 0x8000, "no_unit": False},
]


def make_case(rng):
    return {"e": rng.randrange(256), "b11": rng.choice([0, 1, 1, 2]),
            "b46": rng.randrange(256), "w40": rng.choice([0, 0, 1, 2, 0xFFFF]),
            "id": rng.randrange(1 << 32), "game": rng.randrange(1 << 32),
            "no_unit": rng.randrange(3) == 0}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=602)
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
        case["_actual"] = actual
        exp = predict(case)
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: palace_guard_let_in ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
