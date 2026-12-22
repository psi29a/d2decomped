# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00461d60 (pending_interact_is) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pending_interact_is.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00461d60

FUN_00461d60 takes two stack arguments (type at [EBP+8], id at [EBP+0xc]) and
answers RET 8. It reads the client player through FUN_00463dd0, which returns the
global at 0x7a6a70. The answer is 1 only when, in order: the client player is
present; its unit type at +0 is 0; its player-data pointer at +0x14 is present;
that pointer's +0x154 equals 0x13 (the pending-interact action); its +0x158 equals
the first argument (type) and its +0x15c equals the second (id). Any failed test
answers 0. The two XOR branches after the type test stay dead because the unit
type is 0 by the time they run.

The oracle writes the player pointer straight into 0x7a6a70 so FUN_00463dd0 runs
for real, then calls the function with two stack arguments. The single observable
is EAX (0 or 1).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x461D60               # the pending-interact test itself
CLIENT_PLAYER = 0x7A6A70      # the global FUN_00463dd0 returns
ACTION = 0x13                 # the pending-interact action code
UNIT_BLOCK = 0x20
PDATA_BLOCK = 0x170
LIMIT = 2000


def wrap32(value):
    return value & 0xFFFFFFFF


def build_case(machine, case):
    """Lay out the player and player-data blocks and publish the player."""
    machine.w32(CLIENT_PLAYER, 0)
    if case["player_present"]:
        unit = machine.alloc(UNIT_BLOCK)
        machine.mu.mem_write(unit, bytes(UNIT_BLOCK))
        machine.w32(unit + 0x0, case["unit_type"])
        if case["pdata_present"]:
            pdata = machine.alloc(PDATA_BLOCK)
            machine.mu.mem_write(pdata, bytes(PDATA_BLOCK))
            machine.w32(unit + 0x14, pdata)
            machine.w32(pdata + 0x154, case["action"])
            machine.w32(pdata + 0x158, case["stored_type"])
            machine.w32(pdata + 0x15c, case["stored_id"])
        else:
            machine.w32(unit + 0x14, 0)
        machine.w32(CLIENT_PLAYER, unit)


def predict(case):
    """The expected answer, from inputs only."""
    if not case["player_present"]:
        return 0
    if case["unit_type"] != 0:
        return 0
    if not case["pdata_present"]:
        return 0
    if case["action"] != ACTION:
        return 0
    if case["stored_type"] != case["arg_type"]:
        return 0
    if case["stored_id"] != case["arg_id"]:
        return 0
    return 1


def mutated_predict(name, case):
    """What a bent model would answer; each bend must diverge somewhere."""
    if name == "unit_type_test_dropped":
        if case["player_present"] and case["pdata_present"]:
            if case["action"] == ACTION and case["stored_type"] == case["arg_type"] \
                    and case["stored_id"] == case["arg_id"]:
                return 1
        return predict(case)
    if name == "action_code_is_wrong":
        if (case["player_present"] and case["unit_type"] == 0 and case["pdata_present"]
                and case["action"] == 0x14
                and case["stored_type"] == case["arg_type"]
                and case["stored_id"] == case["arg_id"]):
            return 1
        return 0
    if name == "type_argument_ignored":
        if (case["player_present"] and case["unit_type"] == 0 and case["pdata_present"]
                and case["action"] == ACTION
                and case["stored_id"] == case["arg_id"]):
            return 1
        return 0
    if name == "id_argument_ignored":
        if (case["player_present"] and case["unit_type"] == 0 and case["pdata_present"]
                and case["action"] == ACTION
                and case["stored_type"] == case["arg_type"]):
            return 1
        return 0
    if name == "stored_fields_swapped":
        if (case["player_present"] and case["unit_type"] == 0 and case["pdata_present"]
                and case["action"] == ACTION
                and case["stored_type"] == case["arg_id"]
                and case["stored_id"] == case["arg_type"]):
            return 1
        return 0
    if name == "always_one":
        return 1
    return predict(case)


MUTATIONS = {
    "unit_type_test_dropped": "the unit-type 0 test is skipped",
    "action_code_is_wrong": "the pending action 0x13 is checked against 0x14",
    "type_argument_ignored": "the +0x158 field is not compared with the type argument",
    "id_argument_ignored": "the +0x15c field is not compared with the id argument",
    "stored_fields_swapped": "the type and id fields are read the wrong way round",
    "always_one": "the function answers 1 whatever the inputs",
}


def make_case(rng):
    arg_type = rng.choice([0, 1, 7])
    arg_id = rng.choice([0, 3, 0x2a])
    stored_type = rng.choice([arg_type, arg_type, (arg_type + 1) & 0xff])
    stored_id = rng.choice([arg_id, arg_id, (arg_id + 1) & 0xff])
    action = rng.choice([ACTION, ACTION, 0x14])
    return {
        "player_present": rng.choice([True, True, False]),
        "unit_type": rng.choice([0, 0, 1]),
        "pdata_present": rng.choice([True, True, False]),
        "action": action,
        "stored_type": stored_type,
        "stored_id": stored_id,
        "arg_type": arg_type,
        "arg_id": arg_id,
    }


FIXED_CASES = [
    {"player_present": True, "unit_type": 0, "pdata_present": True, "action": ACTION,
     "stored_type": 7, "stored_id": 0x2a, "arg_type": 7, "arg_id": 0x2a},   # full match
    {"player_present": True, "unit_type": 0, "pdata_present": True, "action": ACTION,
     "stored_type": 7, "stored_id": 0x2a, "arg_type": 7, "arg_id": 3},      # id differs
    {"player_present": True, "unit_type": 0, "pdata_present": True, "action": ACTION,
     "stored_type": 1, "stored_id": 0x2a, "arg_type": 7, "arg_id": 0x2a},   # type differs
    {"player_present": True, "unit_type": 0, "pdata_present": True, "action": 0x14,
     "stored_type": 7, "stored_id": 0x2a, "arg_type": 7, "arg_id": 0x2a},   # wrong action
    {"player_present": True, "unit_type": 1, "pdata_present": True, "action": ACTION,
     "stored_type": 7, "stored_id": 0x2a, "arg_type": 7, "arg_id": 0x2a},   # unit type 1
    {"player_present": True, "unit_type": 0, "pdata_present": False, "action": ACTION,
     "stored_type": 7, "stored_id": 0x2a, "arg_type": 7, "arg_id": 0x2a},   # no pdata
    {"player_present": False, "unit_type": 0, "pdata_present": True, "action": ACTION,
     "stored_type": 7, "stored_id": 0x2a, "arg_type": 7, "arg_id": 0x2a},   # no player
]


def run(machine, case):
    """One call; the observable is EAX."""
    build_case(machine, case)
    value = machine.call(FUNC, case["arg_type"], case["arg_id"], limit=LIMIT)
    return wrap32(value)


def check_case(machine, case):
    want = predict(case)
    got = run(machine, case)
    if got != want:
        raise SystemExit(
            f"case {case}: EAX is {got}, the model says {want}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    bent = mutated_predict(name, case)
    got = run(machine, case)
    if got == bent:
        return None
    return f"the real run answered {got}, the bent model says {bent}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} pending_interact_is")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()