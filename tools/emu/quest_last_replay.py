# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a27d0 (quest_last_replay) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_last_replay.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a27d0

FUN_004a27d0 (0x004a27d0..0x004a2838, 105 bytes) takes a quest index in ESI.
It walks the DAT_007bf2a0 quest-log entries (stride 0x26a, index byte at
0x7bf60a) for the first whose byte equals ESI. When one is found and its
word at 0x7bf608 is neither 0xe8c nor 0xe8d, it calls FUN_004a1320 with
ECX = that word, EDX = 1 and stack 0, sets the text anchor with
FUN_0049e7e0(0x4a27b0, 0), and sets the byte DAT_007bf2b3 to 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 649
NAME = "quest_last_replay"

FUNC = 0x004A27D0
QUEST_SHOW = 0x004A1320
TEXT_ANCHOR = 0x0049E7E0
ENTRY_COUNT = 0x007BF2A0
ENTRY_WORD = 0x007BF608
ENTRY_INDEX = 0x007BF60A
REPLAYED = 0x007BF2B3
STRIDE = 0x26A


class Rig:
    def __init__(self, machine):
        self.calls = []
        machine.hook(QUEST_SHOW, self._show, 1)
        machine.hook(TEXT_ANCHOR, self._anchor, 0)

    def _show(self, engine):
        self.calls.append(("show", engine.mu.reg_read(UC_X86_REG_ECX), engine.mu.reg_read(UC_X86_REG_EDX),
                           engine.arg(0)))
        return 0

    def _anchor(self, engine):
        self.calls.append(("anchor", engine.mu.reg_read(UC_X86_REG_ECX), engine.mu.reg_read(UC_X86_REG_EDX)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.calls = []
    machine.w32(ENTRY_COUNT, case["count"])
    for slot in range(6):
        machine.mu.mem_write(ENTRY_WORD + STRIDE * slot, bytes(STRIDE))
    for slot, (index, word) in enumerate(case["entries"]):
        machine.mu.mem_write(ENTRY_INDEX + STRIDE * slot, bytes([index]))
        machine.mu.mem_write(ENTRY_WORD + STRIDE * slot, (word & 0xFFFF).to_bytes(2, "little"))
    machine.mu.mem_write(REPLAYED, bytes([case["replayed"]]))
    machine.call(FUNC, limit=LIMIT, require_return=True, regs={"esi": case["esi"]})
    return machine.read(REPLAYED, 1)[0], rig.calls


def model(case, skip=(0xE8C, 0xE8D), stride=STRIDE):
    calls = []
    count = case["count"]
    if count >= 0x80000000:
        count -= 0x100000000
    found = None
    if count > 0:
        for slot in range(count):
            if case["entries"][slot][0] == case["esi"]:
                found = slot
                break
    replayed = case["replayed"]
    if found is not None:
        word = case["entries"][found][1]
        if stride != STRIDE:
            word = case["entries"][0][1]
        if word not in skip:
            calls.append(("show", word, 1, 0))
            calls.append(("anchor", 0x4A27B0, 0))
            replayed = 1
    return replayed, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "skip_e8c_only":
        return model(case, skip=(0xE8C,))
    if name == "skip_none":
        return model(case, skip=())
    if name == "first_entry_word":
        return model(case, stride=0)
    if name == "replay_cleared":
        replayed, calls = model(case)
        return (0 if not calls else replayed), calls
    raise ValueError(name)


MUTATIONS = {
    "skip_e8c_only": "word 0xe8d not excluded",
    "skip_none": "words 0xe8c and 0xe8d replayed too",
    "first_entry_word": "word of entry 0 used instead of the found entry",
    "replay_cleared": "replay flag cleared when nothing is replayed",
}

FIXED_CASES = [
    {"count": 3, "esi": 3, "entries": [[1, 0x100], [3, 0x200], [3, 0x300], [0, 0], [0, 0], [0, 0]], "replayed": 1},
    {"count": 0, "esi": 3, "entries": [[3, 0x100]] * 6, "replayed": 1},
    {"count": 3, "esi": 3, "entries": [[1, 0x100], [3, 0x200], [3, 0x300], [0, 0], [0, 0], [0, 0]], "replayed": 0},
    {"count": 3, "esi": 3, "entries": [[1, 0x100], [3, 0xE8C], [3, 0x300], [0, 0], [0, 0], [0, 0]], "replayed": 0},
    {"count": 3, "esi": 3, "entries": [[1, 0x100], [3, 0xE8D], [3, 0x300], [0, 0], [0, 0], [0, 0]], "replayed": 1},
    {"count": 3, "esi": 9, "entries": [[1, 0x100], [3, 0x200], [4, 0x300], [0, 0], [0, 0], [0, 0]], "replayed": 1},
    {"count": 0xFFFFFFFF, "esi": 1, "entries": [[1, 0x100]] * 6, "replayed": 0},
    {"count": 2, "esi": 0x103, "entries": [[3, 0x100], [3, 0x200], [0, 0], [0, 0], [0, 0], [0, 0]], "replayed": 0},
    {"count": 4, "esi": 5, "entries": [[1, 0xE8C], [2, 0xE8D], [5, 0x321], [5, 0x322], [0, 0], [0, 0]], "replayed": 0},
]


def make_case(rng):
    count = rng.choice([0, 1, 2, 3, 4, 5])
    entries = [[rng.choice([1, 2, 3, 4]), rng.choice([0x100, 0x200, 0xE8C, 0xE8D, 0xE8E])] for _ in range(6)]
    return {"count": count, "esi": rng.choice([1, 2, 3, 4, 5]), "entries": entries, "replayed": rng.choice([0, 1])}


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
