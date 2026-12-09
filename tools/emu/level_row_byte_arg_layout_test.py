# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004dde00 (a row byte, a stack argument and the layout word) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python level_row_byte_arg_layout_test.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004dde00

`FUN_004dde00` (`0x4dde00..0x4dde3a`, 61 bytes with its `int3` padding after it) takes one stack dword (`ret 4`) and
returns 1 or 0 in EAX. Three tests decide it:

    room = FUN_004646a0()                 ; the room getter; this call site sets up no argument
    if room == 0:                return 0
    level_id = FUN_0061a1b0(room)         ; the room's level id (act1-end.md:870)
    row = FUN_0061db70(level_id)          ; the level's Levels.txt record (critters.md:12)
    if [row+9] == 0:             return 0 ; a byte of that record, no meaning traced here
    if arg != 0:                 return 0 ; this function's own stack argument
    if FUN_004f5160() != 2:      return 0 ; DAT_0x7c8cb8, the layout word (help-screen-close-release.md)
    return 1

The three getters are hooked with per-case values, so what this oracle measures is the target's own chain and its two
exits. `FUN_0061db70` is not tested for a null result before `[row+9]` is read, so the hook hands it a pointer to a fake
record; a null one would fault in the game too.

```sh
cd tools/emu
.venv/bin/python level_row_byte_arg_layout_test.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DDE00

ROOM_GETTER = 0x4646A0          # mov eax,[ds:0x7a6a70]; FUN_00620bb0 on it; the room or 0
LEVEL_ID = 0x61A1B0             # the room's level id, DUNGEON/Dungeon.cpp:208
ROW_GETTER = 0x61DB70           # index into the Levels table at PTR_DAT_0x744304, stride 0x220
LAYOUT_GETTER = 0x4F5160        # mov eax,[ds:0x7c8cb8]; ret
LAYOUT_WORD = 0x7C8CB8

ROW_BYTES = 16                  # how much of each fake record is watched
GUARD = 0x20                    # guards around it, so a store past +9 would show up
BYTE_FIELD, BYTE_NEXT_FIELD = 9, 10   # the byte this function reads, and the one beside it


class Rig:
    """One emulator per case; the two fake records are refilled and the layout word set."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.main_row = self.machine.alloc(ROW_BYTES + 2 * GUARD)
        self.alt_row = self.machine.alloc(ROW_BYTES + 2 * GUARD)
        self.calls = {}
        self.events = []
        self.machine.hook(ROOM_GETTER, self.on_room, 0)
        self.machine.hook(LEVEL_ID, self.on_level_id, 1)
        self.machine.hook(ROW_GETTER, self.on_row, 1)
        self.machine.hook(LAYOUT_GETTER, self.on_layout, 0)

    def on_room(self, e):
        self.events.append(("room",))
        return self.calls["room"] & 0xFFFFFFFF

    def on_level_id(self, e):
        argument = e.arg(0) & 0xFFFFFFFF
        self.calls["level_id_argument"] = argument
        answer = (argument * 3 + 1) & 0xFFFFFFFF      # a value distinct from its own argument
        self.events.append(("level_id", argument))
        return answer

    def on_row(self, e):
        argument = e.arg(0) & 0xFFFFFFFF
        self.calls["row_argument"] = argument
        self.events.append(("row", argument))
        return self.alt_ptr if self.calls["use_alt"] else self.main_ptr

    def on_layout(self, e):
        self.events.append(("layout",))
        return self.machine.r32(LAYOUT_WORD)          # what the real instruction reads

    def run(self, case):
        (room_value, main_bytes, alt_bytes, arg, layout, use_alt, seed) = case
        machine = self.machine
        self.main_ptr = self.main_row + GUARD
        self.alt_ptr = self.alt_row + GUARD
        for target, pair in ((self.main_row, main_bytes), (self.alt_row, alt_bytes)):
            machine.mu.mem_write(target, fake_block(seed, *pair))
        machine.w32(LAYOUT_WORD, layout & 0xFFFFFFFF)
        self.calls = {"room": room_value & 0xFFFFFFFF, "use_alt": bool(use_alt)}
        self.events = []
        eax = machine.call(FUNC, arg & 0xFFFFFFFF, limit=100000)
        return {"events": tuple(self.events), "eax": eax & 0xFFFFFFFF,
                "main_block": fake_block(seed, *main_bytes),
                "alt_block": fake_block(seed, *alt_bytes),
                "level_id_argument": self.calls.get("level_id_argument"),
                "row_argument": self.calls.get("row_argument")}


def fake_block(seed, byte_at_nine, byte_at_ten):
    """The record this oracle hands the getter: a pattern with no zero byte, two bytes set by the case."""
    block = bytearray(bytes((((i * 7 + (seed & 0x3F)) & 0x7F) | 0x80) for i in range(ROW_BYTES + 2 * GUARD)))
    block[GUARD + BYTE_FIELD] = byte_at_nine & 0xFF
    block[GUARD + BYTE_NEXT_FIELD] = byte_at_ten & 0xFF
    return bytes(block)


def row_bytes(case):
    """The two bytes of the record this case's getter points at, whichever pointer it returns."""
    return case[2] if case[5] else case[1]        # (alt, main) picked by the use_alt flag


def passes_under_real_code(case):
    """Whether the chain runs to the layout read: three facts about game.exe's own code path."""
    (room_value, _main, _alt, arg, _layout, use_alt, _seed) = case[:7]
    return room_value != 0 and row_bytes(case)[0] != 0 and arg == 0


def want(case, mutation=None):
    """What the function should return, with one planted defect applied to this model."""
    (room_value, _main, _alt, arg, layout) = case[:5]

    if not ((room_value != 0) if mutation != "room_test_inverted" else (room_value == 0)):
        return 0

    row_byte = row_bytes(case)[1 if mutation == "row_byte_read_one_field_away" else 0]
    if not ((row_byte != 0) if mutation != "row_byte_test_inverted" else (row_byte == 0)):
        return 0

    if mutation != "arg_test_dropped":
        if not ((arg == 0) if mutation != "arg_test_inverted" else (arg != 0)):
            return 0

    if mutation != "layout_call_dropped":
        if mutation == "layout_test_inverted":          # the test runs the other way round
            if (layout & 0xFFFFFFFF) == 2:
                return 0
        elif mutation == "layout_compares_against_one":  # against 1 instead of 2
            if (layout & 0xFFFFFFFF) != 1:
                return 0
        elif (layout & 0xFFFFFFFF) != 2:
            return 0

    return 0 if mutation == "exit_values_swapped" else 1


MUTATIONS = ("room_test_inverted", "row_byte_test_inverted", "row_byte_read_one_field_away", "arg_test_dropped",
             "arg_test_inverted", "layout_call_dropped", "layout_test_inverted", "layout_compares_against_one",
             "exit_values_swapped")


def expected_events(case):
    """Which getters the real code reaches, and with which argument."""
    events = [("room",)]
    if case[0] != 0:
        answer = (case[0] * 3 + 1) & 0xFFFFFFFF
        events.append(("level_id", case[0] & 0xFFFFFFFF))
        events.append(("row", answer))
        if passes_under_real_code(case):
            events.append(("layout",))
    return tuple(events)


def cases(count, seed):
    """Fixed cases first: each test's failing side, both records' bytes, both pointer choices."""
    rng = random.Random(seed)
    fixed = [
        (0x700000, (9, 3), (9, 3), 0, 2, 0, 1),        # the room value is empty: the chain ends there
        (0x700000, (0, 3), (0, 3), 0, 2, 0, 2),       # the record byte is empty
        (0x700000, (9, 0), (9, 0), 1, 2, 0, 3),       # the stack argument is not zero
        (0x700000, (9, 9), (9, 9), 0, 0, 0, 4),       # the layout word is not 2
        (0x700000, (9, 9), (9, 9), 0, 1, 0, 5),       # it is 1, next to the value that passes
        (0x700000, (9, 9), (9, 9), 0, 2, 0, 6),       # every test passes
        (0x700000, (9, 9), (0, 4), 0, 2, 1, 7),       # the getter points at the other record, whose byte is empty
        (0x700000, (0, 3), (9, 9), 0, 2, 1, 8),       # the same read on a record whose first byte would have passed
        (0x700000, (3, 4), (5, 6), 0, 3, 0, 9),       # two bytes above zero and a layout away from both constants
    ]
    out = fixed + [(rng.choice([0, 0x700000, 1, 0x80000000]),
                    (rng.choice([0, 1, 9, 0xFF, 0x80]), rng.choice([0, 2, 9, 0xFF])),
                    (rng.choice([0, 3, 9, 0xFE]), rng.choice([1, 4, 0x7F])),
                    rng.choice([0, 0, 0, 1, 2, -1]),
                    rng.choice([0, 1, 2, 3, 0x7FFFFFFF, 0x80000000]),
                    rng.randrange(2), rng.getrandbits(6)) for _ in range(max(0, count - len(fixed)))]
    return out


def describe(field, got, want_value):
    if field == "events":
        for i in range(max(len(got), len(want_value))):
            left = got[i] if i < len(got) else None
            right = want_value[i] if i < len(want_value) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want_value)}"
    for i in range(min(len(got), len(want_value))):
        if got[i] != want_value[i]:
            return (f"{field} first difference at +0x{i:x}: got=0x{got[i]:02x} want=0x{want_value[i]:02x}")
    return f"{field}: length got={len(got)} want={len(want_value)}"


def check(exe, cases_to_run, mutation=None):
    for number, case in enumerate(cases_to_run):
        rig = Rig(exe)
        got = rig.run(case)
        expected_return = want(case, mutation)
        problems = []
        if got["events"] != expected_events(case):
            problems.append(describe("events", got["events"], expected_events(case)))
        if got["eax"] != expected_return:
            problems.append(f"eax={got['eax']:x} want={expected_return:x}")
        installed = {"main_block": fake_block(case[6], *case[1]), "alt_block": fake_block(case[6], *case[2])}
        for field in ("main_block", "alt_block"):     # the two records must come back untouched
            if got[field] != installed[field]:
                problems.append(describe(field, got[field], installed[field]))
        if problems:
            return (f"case {number} room={case[0]:#x} bytes={case[1]}/{case[2]} arg={case[3]:#x} "
                    f"layout={case[4]:#x} use_alt={case[5]}: " + "; ".join(problems))
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    sweep = cases(args.count, args.seed)
    difference = check(exe, sweep)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} level_row_byte_arg_layout_test")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()