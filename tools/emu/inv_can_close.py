# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004888c0 (inv_can_close) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inv_can_close.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004888c0

FUN_004888c0 takes no argument and returns through a bare `ret`. The panel mode
DAT_007bcbf0 gates it: a mode outside 1..4 gives 0. Inside that range the client
player of FUN_00463dd0 (`client_player`, the word at DAT_007a6a70) supplies the
inventory at `+0x60`, FUN_0063c1e0 reads it — its `+0x20` word when the block
carries the inventory magic 0x1020304, else 0 — and a nonzero result gives 0.
Otherwise the cursor state of FUN_00468830 (DAT_007a6af0) decides: 1, 4 or 7
give 1, any other state gives 0.

Everything runs here: the three words are scripted, the player block and the
inventory blocks are heap memory the game's own code reads. A decoy inventory
sits at `+0x5c` of the player block so the offset the body reads shows up in
the answer. The comparison covers EAX and the words and blocks after the call.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4888C0                # the gate itself

MODE_WORD = 0x7BCBF0           # DAT_007bcbf0, the panel mode
PLAYER_WORD = 0x7A6A70         # DAT_007a6a70, the client player (FUN_00463dd0)
CURSOR_WORD = 0x7A6AF0         # DAT_007a6af0, the cursor state (FUN_00468830)

PLAYER_SIZE = 0x80
PLAYER_INVENTORY_OFF = 0x60    # the word the body reads
PLAYER_DECOY_OFF = 0x5C        # a word the body leaves alone
BLOCK_SIZE = 0x30
INVENTORY_MAGIC = 0x01020304
INVENTORY_VALUE_OFF = 0x20     # the word FUN_0063c1e0 returns
INVENTORY_DECOY_FIELD = 0x1C   # a word beside it, for the offset bend

MODES = (1, 2, 3, 4)
CLOSE_STATES = (1, 4, 7)
DECOY_VALUE = 0x77
MASK32 = 0xFFFFFFFF
LIMIT = 200


def wrap32(value):
    return value & MASK32


def scenario(machine, case):
    """Script the three words and build the player block with its inventories."""
    player = machine.alloc(PLAYER_SIZE)
    machine.mu.mem_write(player, bytes(PLAYER_SIZE))
    decoy = machine.alloc(BLOCK_SIZE)
    machine.w32(decoy, INVENTORY_MAGIC)
    machine.w32(decoy + INVENTORY_VALUE_OFF, case["decoy_value"])
    machine.w32(player + PLAYER_DECOY_OFF, decoy)

    inventory = 0
    if case["kind"] != "none":
        inventory = machine.alloc(BLOCK_SIZE)
        machine.mu.mem_write(inventory, bytes(BLOCK_SIZE))
        if case["kind"] == "good":
            machine.w32(inventory, INVENTORY_MAGIC)
        machine.w32(inventory + INVENTORY_DECOY_FIELD, case["value_at_1c"])
        machine.w32(inventory + INVENTORY_VALUE_OFF, case["value"])
    machine.w32(player + PLAYER_INVENTORY_OFF, inventory)

    machine.w32(PLAYER_WORD, player)
    machine.w32(CURSOR_WORD, case["cursor"])
    machine.w32(MODE_WORD, case["mode"])
    case["player"] = player
    case["blocks"] = [decoy] + ([inventory] if inventory else [])
    case["images"] = [(base, machine.read(base, size)) for base, size in
                      [(player, PLAYER_SIZE)] + [(base, BLOCK_SIZE) for base in case["blocks"]]]
    case["words"] = [(PLAYER_WORD, machine.r32(PLAYER_WORD)),
                     (CURSOR_WORD, case["cursor"]), (MODE_WORD, case["mode"])]


def cursor_item(case):
    """What FUN_0063c1e0 answers for the block at the player's +0x60."""
    if case["kind"] == "none":
        return 0                          # a null block answers 0
    if case["kind"] == "bad":
        return 0                          # the magic word is not the inventory's
    return case["value"]


def predict(case):
    """What must happen, from inputs only."""
    if case["mode"] not in MODES:
        return 0
    if cursor_item(case):
        return 0
    return 1 if case["cursor"] in CLOSE_STATES else 0


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    if name == "mode_five_allowed":
        modes = MODES + (5,)
    elif name == "mode_zero_allowed":
        modes = (0,) + MODES
    else:
        modes = MODES
    if case["mode"] not in modes:
        return 0
    item = cursor_item(case)
    if name == "cursor_item_block_ignores_magic":
        item = 0 if case["kind"] == "none" else case["value"]
    if name == "value_offset_is_1c":
        item = 0 if case["kind"] == "none" else case["value_at_1c"]
    if item:
        return 0
    if name == "owner_offset_is_5c":
        return 0 if case["decoy_value"] else (1 if case["cursor"] in CLOSE_STATES else 0)
    if name == "null_owner_field_stops" and case["kind"] == "none":
        return 0
    states = CLOSE_STATES
    if name == "state_set_drops_seven":
        states = (1, 4)
    elif name == "state_set_adds_two":
        states = CLOSE_STATES + (2,)
    return 1 if case["cursor"] in states else 0


MUTATIONS = {
    "mode_five_allowed": "the mode gate lets 5 through",
    "mode_zero_allowed": "the mode gate lets 0 through",
    "state_set_drops_seven": "the cursor state 7 does not close the panel",
    "state_set_adds_two": "the cursor state 2 closes the panel",
    "cursor_item_block_ignores_magic": "the inventory block is read without its magic check",
    "value_offset_is_1c": "the block word read is +0x1c",
    "owner_offset_is_5c": "the inventory comes from the player's +0x5c",
    "null_owner_field_stops": "a null inventory word answers 0 from the whole gate",
}


def make_case(rng):
    return {"mode": rng.choice([0, 1, 2, 3, 4, 5, 9, rng.randrange(0, 0x14)]),
            "kind": rng.choice(["good", "bad", "none"]),
            "value": rng.choice([0, 0, rng.randrange(1, 1 << 16)]),
            "value_at_1c": rng.choice([0, rng.randrange(1, 1 << 16)]),
            "cursor": rng.randrange(0, 13),
            "decoy_value": rng.choice([DECOY_VALUE, 0])}


FIXED_CASES = [
    {"mode": 3, "kind": "good", "value": 0, "value_at_1c": 0, "cursor": 4,
     "decoy_value": DECOY_VALUE},
    {"mode": 1, "kind": "none", "value": 0, "value_at_1c": 0, "cursor": 7,
     "decoy_value": DECOY_VALUE},
    {"mode": 4, "kind": "bad", "value": 0x55, "value_at_1c": 0, "cursor": 1,
     "decoy_value": DECOY_VALUE},
    {"mode": 5, "kind": "good", "value": 0, "value_at_1c": 0, "cursor": 4,
     "decoy_value": DECOY_VALUE},
    {"mode": 0, "kind": "good", "value": 0, "value_at_1c": 0, "cursor": 4,
     "decoy_value": DECOY_VALUE},
    {"mode": 2, "kind": "good", "value": 0x33, "value_at_1c": 0, "cursor": 4,
     "decoy_value": DECOY_VALUE},
    {"mode": 1, "kind": "good", "value": 0, "value_at_1c": 0, "cursor": 2,
     "decoy_value": DECOY_VALUE},
]


def compare(machine, case, want, got):
    diffs = []
    if got != want:
        diffs.append(f"the run gave {got:#010x}, the model says {want:#010x}")
    for address, before in case["words"]:
        after = machine.r32(address)
        if after != before:
            diffs.append(f"the word {address:#010x} is {after:#010x}, was {before:#010x}")
    for base, image in case["images"]:
        after = machine.read(base, len(image))
        if after != image:
            spot = next(i for i, (a, b) in enumerate(zip(after, image)) if a != b)
            diffs.append(f"the block at {base:#010x} differs at +{spot:#x}")
    return diffs


def run(machine, case):
    """One call; the observable is EAX."""
    return wrap32(machine.call(FUNC, limit=LIMIT))


def check_case(machine, case):
    scenario(machine, case)
    want = predict(case)
    diffs = compare(machine, case, want, run(machine, case))
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case)
    bent = mutated_predict(name, case)
    got = run(machine, case)
    if got == bent:
        return None
    return f"the real run gave {got:#010x}, the bent model says {bent:#010x}"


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} inv_can_close")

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