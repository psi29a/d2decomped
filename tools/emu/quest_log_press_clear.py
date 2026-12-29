# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a2390 (quest_log_press_clear) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_log_press_clear.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a2390

FUN_004a2390 (0x004a2390..0x004a23c4, 53 bytes) takes no argument and
returns nothing meaningful. It clears the quest log's press state: the bytes
DAT_007bf2b0, DAT_007bf2b1, DAT_007bf2b2 and DAT_007bf2b4 become 0, the dword
DAT_007bf2b5 becomes 0xffffffff, and the four bytes DAT_007c025d..DAT_007c0260
become 0. The neighbouring bytes DAT_007bf2b3 and DAT_007c025c / DAT_007c0261
are left alone.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 1000

FUNC = 0x004A2390
BYTES = [0x007BF2B0, 0x007BF2B1, 0x007BF2B2, 0x007BF2B4,
         0x007C025D, 0x007C025E, 0x007C025F, 0x007C0260]
DWORD = 0x007BF2B5
WATCH = list(range(0x007BF2B0, 0x007BF2BA)) + list(range(0x007C025C, 0x007C0262))


def run_case(machine, case):
    for i, a in enumerate(WATCH):
        machine.mu.mem_write(a, bytes([(case["fill"] + 7 * i) & 0xFF or 0x5A]))
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return [machine.read(a, 1)[0] for a in WATCH]


def model(case, skip=None, dword=0xFFFFFFFF, extra=None):
    before = [(case["fill"] + 7 * i) & 0xFF or 0x5A for i in range(len(WATCH))]
    out = list(before)
    cleared = [b for b in BYTES if b != skip]
    if extra is not None:
        cleared.append(extra)
    for a in cleared:
        out[WATCH.index(a)] = 0
    d = WATCH.index(DWORD)
    for k in range(4):
        out[d + k] = (dword >> (8 * k)) & 0xFF
    return out


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "keep_b4":
        return model(case, skip=0x007BF2B4)
    if name == "keep_7c025d":
        return model(case, skip=0x007C025D)
    if name == "dword_zero":
        return model(case, dword=0)
    if name == "clear_b3":
        return model(case, extra=0x007BF2B3)
    if name == "clear_7c0261":
        return model(case, extra=0x007C0261)
    raise ValueError(name)


MUTATIONS = {
    "keep_b4": "DAT_007bf2b4 not cleared",
    "keep_7c025d": "DAT_007c025d not cleared",
    "dword_zero": "DAT_007bf2b5 set to 0 instead of -1",
    "clear_b3": "DAT_007bf2b3 cleared too",
    "clear_7c0261": "DAT_007c0261 cleared too",
}

FIXED_CASES = [{"fill": 0x11}, {"fill": 0xA0}, {"fill": 0x01}]


def make_case(rng):
    return {"fill": rng.randrange(256)}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=542)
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
    results = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, case)
        results.append(actual)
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
    print(f"PASS: quest_log_press_clear ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
