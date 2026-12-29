# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0057f4f0 (cursor_item_to_corpse) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python cursor_item_to_corpse.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0057f4f0

FUN_0057f4f0 (0x0057f4f0..0x0057f530, 65 bytes): ESI the player, EBX the
item. It keeps the player's inventory at +0x60, asks FUN_005531c0(player,
line 0x27d) for the client, calls FUN_0053d2e0(client, player),
FUN_0063c180(inventory, 0), FUN_00628170(item, 1, 1),
FUN_0063cc70(inventory, item) and FUN_00621000(player, 1). The callees are
stubbed and their register and stack arguments recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0057F4F0
LIMIT = 2000

# address: (label, stack args)
CALLEES = {
    0x005531C0: ("client", 1),
    0x0053D2E0: ("cursor_clear", 0),
    0x0063C180: ("cursor_unset", 2),
    0x00628170: ("item_flag", 3),
    0x0063CC70: ("changed", 2),
    0x00621000: ("refresh", 2),
}
CALLS = []
CLIENT = [0]


def regs(e):
    return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)


def make_hook(label, nargs):
    def hook(e):
        ecx, edx = regs(e)
        stack = tuple(e.arg(i) for i in range(nargs))
        if label in ("client", "cursor_clear"):
            CALLS.append((label, ecx, edx, stack))
        else:
            CALLS.append((label, stack))
        return CLIENT[0] if label == "client" else 0
    return hook


def run_case(machine, case):
    CALLS.clear()
    CLIENT[0] = case["client"]
    player = machine.alloc(0x80)
    machine.w32(player + 0x60, case["inv"])
    machine.call(FUNC, regs={"esi": player, "ebx": case["item"]}, limit=LIMIT, require_return=True)
    return player, list(CALLS)


def model(case, player, line=0x27D, flag=1, refresh=1, unset=0):
    item, inv, client = case["item"], case["inv"], case["client"]
    return [
        ("client", player, 0x006E17E0, (line,)),
        ("cursor_clear", client, player, ()),
        ("cursor_unset", (inv, unset)),
        ("item_flag", (item, flag, flag)),
        ("changed", (inv, item)),
        ("refresh", (player, refresh)),
    ]


def predict(case):
    player, _ = case["_run"]
    return model(case, player)


def mutated_predict(name, case):
    player, _ = case["_run"]
    if name == "line_27c":
        return model(case, player, line=0x27C)
    if name == "flag_zero":
        return model(case, player, flag=0)
    if name == "refresh_zero":
        return model(case, player, refresh=0)
    if name == "unset_one":
        return model(case, player, unset=1)
    if name == "skip_changed":
        return [c for c in model(case, player) if c[0] != "changed"]
    raise ValueError(name)


MUTATIONS = {
    "line_27c": "FUN_005531c0 called with line 0x27c",
    "flag_zero": "FUN_00628170 called with 0 instead of 1",
    "refresh_zero": "FUN_00621000 called with 0 instead of 1",
    "unset_one": "FUN_0063c180 called with 1 instead of 0",
    "skip_changed": "FUN_0063cc70 not called",
}

FIXED_CASES = [
    {"item": 0x11110000, "inv": 0x22220000, "client": 0x33330000},
    {"item": 0, "inv": 0x44440000, "client": 0},
    {"item": 0x55550000, "inv": 0, "client": 0x66660000},
]


def make_case(rng):
    return {"item": rng.randrange(1 << 32), "inv": rng.randrange(1 << 32), "client": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=565)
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
    for addr, (label, nargs) in CALLEES.items():
        machine.hook(addr, make_hook(label, nargs), nargs)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        player, calls = run_case(machine, case)
        case["_run"] = (player, calls)
        actual = calls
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
    print(f"PASS: cursor_item_to_corpse ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
