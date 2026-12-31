# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058b050 (anya_talk_closed) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python anya_talk_closed.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058b050

FUN_0058b050 (0x0058b050..0x0058b0ac, 93 bytes) is Anya's talk closed,
ECX the quest, EDX the talk event whose +8 is the NPC unit. It does nothing
when the NPC is null or its class word at +4 is not 0x200. Otherwise, with
the quest record at quest +0x18: when the record's byte +0x86 is 1 it clears
the quest's byte +0x14, calls FUN_00544300(0, 0x58aea0, 1) (ECX the quest,
EDX 1) and clears the byte +0x86; then, when the record's byte +0x87 is set
and its byte +0x88 is clear, it calls FUN_0058af90(quest) with ESI the NPC.
The two callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x0058B050
QUEST_EVENT = 0x00544300
ANYA_PORTAL = 0x0058AF90

CALLS = []


def on_event(e):
    CALLS.append(("event", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                  e.arg(0), e.arg(1), e.arg(2)))
    return 0


def on_portal(e):
    CALLS.append(("portal", e.arg(0), e.mu.reg_read(UC_X86_REG_ESI)))
    return 0


def setup(machine):
    machine.hook(QUEST_EVENT, on_event, 3)
    machine.hook(ANYA_PORTAL, on_portal, 1)


def run_case(machine, case):
    CALLS.clear()
    quest = machine.alloc(0x20)
    rec = machine.alloc(0x90)
    event = machine.alloc(0x10)
    npc = machine.alloc(0x10)
    machine.w32(quest + 0x18, rec)
    machine.mu.mem_write(quest + 0x14, bytes([case["q14"]]))
    for off, key in ((0x86, "b86"), (0x87, "b87"), (0x88, "b88")):
        machine.mu.mem_write(rec + off, bytes([case[key]]))
    machine.w32(event + 8, 0 if case["null"] else npc)
    machine.view("unit", npc)["class"] = case["cls"]
    machine.call(FUNC, ecx=quest, edx=event, limit=LIMIT, require_return=True)
    out = (machine.read(quest + 0x14, 1)[0], machine.read(rec + 0x86, 1)[0],
           machine.read(rec + 0x87, 1)[0], machine.read(rec + 0x88, 1)[0], list(CALLS))
    case["_p"] = (quest, npc)
    return out


def model(case, anya=0x200, talk=1):
    quest, npc = case["_p"]
    q14, b86, b87, b88 = case["q14"], case["b86"], case["b87"], case["b88"]
    calls = []
    if not case["null"] and (case["cls"] & 0xFFFF) == anya:
        if b86 == talk:
            calls.append(("event", quest, 1, 0, 0x58AEA0, 1))
            q14 = 0
            b86 = 0
        if b87 != 0 and b88 == 0:
            calls.append(("portal", quest, npc))
    return q14, b86, b87, b88, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "anya_201":
        return model(case, anya=0x201)
    if name == "talk_2":
        return model(case, talk=2)
    if name == "keeps_talk":
        out = list(model(case))
        if any(c[0] == "event" for c in out[4]):
            out[1] = case["b86"]
        return tuple(out)
    if name == "portal_ignores_88":
        quest, npc = case["_p"]
        out = list(model(case))
        if (not case["null"] and (case["cls"] & 0xFFFF) == 0x200 and case["b87"] != 0
                and case["b88"] != 0):
            out[4] = out[4] + [("portal", quest, npc)]
        return tuple(out)
    if name == "dword_class":
        if case["cls"] != (case["cls"] & 0xFFFF):
            return model(dict(case, null=True))
        return model(case)
    raise ValueError(name)


MUTATIONS = {
    "anya_201": "class 0x201 treated as Anya",
    "talk_2": "record +0x86 compared with 2",
    "keeps_talk": "record +0x86 not cleared",
    "portal_ignores_88": "portal opened even when record +0x88 is set",
    "dword_class": "class compared as a 32-bit value",
}

FIXED_CASES = [
    {"null": False, "cls": 0x10200, "q14": 5, "b86": 1, "b87": 1, "b88": 0},
    {"null": False, "cls": 0x200, "q14": 5, "b86": 1, "b87": 1, "b88": 0},
    {"null": False, "cls": 0x200, "q14": 5, "b86": 2, "b87": 1, "b88": 1},
    {"null": False, "cls": 0x201, "q14": 5, "b86": 1, "b87": 1, "b88": 0},
    {"null": True, "cls": 0x200, "q14": 5, "b86": 1, "b87": 1, "b88": 0},
    {"null": False, "cls": 0x200, "q14": 5, "b86": 0, "b87": 0, "b88": 0},
    {"null": False, "cls": 0x200, "q14": 5, "b86": 1, "b87": 3, "b88": 0},
]


def make_case(rng):
    return {"null": rng.randrange(6) == 0, "cls": rng.choice([0x200, 0x200, 0x200, 0x201, 0x1FF, 0x10200]),
            "q14": rng.randrange(256), "b86": rng.choice([0, 1, 1, 2, 3]),
            "b87": rng.choice([0, 1, 2]), "b88": rng.choice([0, 0, 1, 2])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=617)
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
    print(f"PASS: anya_talk_closed ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
