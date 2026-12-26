# SPDX-License-Identifier: GPL-3.0-or-later
r"""The level's SoundEnviron index, on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python sound_env_index.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004817a0

FUN_004817a0 (`0x4817a0..0x4817cd`, 46 bytes, no arguments, plain `RET`)
walks a chain of lookups and returns the byte at the end of it. The
callers (five: `FUN_004b9890`, `FUN_004ba020`, `FUN_004dcaa0`,
`FUN_004e42e0`, `FUN_004cadb0`) pass the answer to `FUN_00481920`, which
turns an index into a SoundEnviron.txt row (`+0x1c` is Material 1,
unit-sounds.md):

- `FUN_00463dd0` (the client player, `DAT_007a6a70`) — zero ends the walk
  with 0.
- `FUN_00620bb0` (the player's room, stack arg) — zero ends the walk.
- `FUN_0061a1b0` (the room's level id, stack arg) — zero ends the walk.
- `FUN_0061db70` (the level record, stack arg) — the return is the byte at
  `record + 0x21c` (`MOVZX EAX, byte ptr [EAX + 0x21c]`), so 0..255.

## The oracle

FUN_004817a0 runs as game.exe wrote it, and `FUN_00463dd0` runs for real
(the client player is set through `DAT_007a6a70`). The three later
lookups are hooked at their entry and answered from the case, with the
stack argument recorded, so the model pins the chain: each lookup is
called exactly once, with the previous answer, and the walk stops at the
first zero. A final record allocated by the oracle carries a known byte
at +0x21c and `0xa5` bytes elsewhere. Fixed cases cover a zero at each
stage of the chain and return bytes 0, 1, 6 and 0xff; random cases re-roll
the chain answers and the byte.
`--mutation-check` plants defects in the model: `stop_at_zero_dropped`,
`level_byte_wrong_offset`, `byte_as_word`, `room_lookup_skipped`,
`chain_arg_wrong` and `zero_return_nonzero`.

No MPQs are read. `floor_material.py` hooked `FUN_004817a0` (returning 1
always) and `FUN_00481920`; this oracle runs the former.
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu

FUNC = 0x4817A0                  # the SoundEnviron index walk
CLIENT_PLAYER = 0x7A6A70         # DAT_007a6a70, read by FUN_00463dd0
ROOM_OF = 0x620BB0               # unit -> room, stack arg, RET 4
LEVEL_OF = 0x61A1B0              # room -> level id, stack arg, RET 4
LEVEL_RECORD = 0x61DB70          # level id -> level record, stack arg, RET 4
INDEX_OFFSET = 0x21C              # the byte inside the level record
RECORD_SIZE = 0x220               # past INDEX_OFFSET
FILLER = 0xA5


class Rig:
    """Runs FUN_004817a0 with the three later lookups hooked and recorded."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.answers = {}
        self.log = []
        self.machine.hook(ROOM_OF, self.on_room, 1)
        self.machine.hook(LEVEL_OF, self.on_level, 1)
        self.machine.hook(LEVEL_RECORD, self.on_record, 1)

    def _answer(self, name, current):
        self.log.append((name, current.arg(0)))
        return self.answers[name]

    def on_room(self, current):
        return self._answer("room", current)

    def on_level(self, current):
        return self._answer("level", current)

    def on_record(self, current):
        return self._answer("record", current)


def expected(case, mutation=None):
    """What the walk must call and return: (log, return value)."""
    player, room, level, record, index = (case["player"], case["room"],
                                          case["level"], case["record"],
                                          case["index"])
    if mutation == "room_lookup_skipped":
        if player == 0:
            return [], 0
        return [("level", player)], (index if level != 0 else 0)
    log = []
    if player == 0 and mutation != "stop_at_zero_dropped":
        return log, 1 if mutation == "zero_return_nonzero" else 0
    log.append(("room", player))
    if room == 0 and mutation != "stop_at_zero_dropped":
        return log, 0
    log.append(("level", room if mutation != "chain_arg_wrong" else player))
    if level == 0 and mutation != "stop_at_zero_dropped":
        return log, 0
    log.append(("record", level if mutation != "chain_arg_wrong" else room))
    if record == 0 and mutation != "stop_at_zero_dropped":
        return ("fault", "004817c6", log)  # the byte at [0 + 0x21c]
    if mutation == "level_byte_wrong_offset":
        return log, FILLER
    if mutation == "byte_as_word":
        return log, index | (FILLER << 8)
    return log, index & 0xFF


def fixed_cases():
    """A zero at each stage of the chain, and return bytes 0, 1, 6 and 0xff."""
    def case(player, room, level, record, index):
        return {"player": player, "room": room, "level": level,
                "record": record, "index": index}

    return [
        case(0x1111, 0x2222, 0x3333, 0x4444, 0x06),   # full chain
        case(0x1111, 0x2222, 0x3333, 0x4444, 0x00),   # byte 0
        case(0x1111, 0x2222, 0x3333, 0x4444, 0x01),   # byte 1
        case(0x1111, 0x2222, 0x3333, 0x4444, 0xFF),   # byte 0xff
        case(0, 0x2222, 0x3333, 0x4444, 0x06),        # no client player
        case(0x1111, 0, 0x3333, 0x4444, 0x06),        # no room
        case(0x1111, 0x2222, 0, 0x4444, 0x06),        # no level id
        case(0x1111, 0x2222, 0x3333, 0, 0x06),        # no level record
    ]


def random_case(rng):
    def maybe():
        return 0 if rng.random() < 0.25 else rng.randrange(1, 0x10000)

    return {"player": maybe(), "room": maybe(), "level": maybe(),
            "record": maybe(), "index": rng.randrange(0x100)}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        machine.w32(CLIENT_PLAYER, one["player"])
        record = machine.alloc(RECORD_SIZE) if one["record"] else 0
        if record:
            machine.mu.mem_write(record, bytes([FILLER]) * RECORD_SIZE)
            machine.mu.mem_write(record + INDEX_OFFSET, bytes([one["index"] & 0xFF]))
        rig.answers = {"room": one["room"], "level": one["level"], "record": record}
        rig.log = []
        want = expected(one, mutation)
        try:
            got = machine.call(FUNC)
        except RuntimeError as error:
            if want[0] != "fault":
                return f"case {number}: faulted ({error}) but the model says {want}"
            if want[1] not in str(error):
                return f"case {number}: fault at {error}, the model says {want[1]}"
            if list(rig.log) != want[2]:
                return f"case {number}: the calls are {list(rig.log)}, the model says {want[2]}"
            continue
        if want[0] == "fault":
            return f"case {number}: returned {got & 0xFFFFFFFF:#x} but the model says a fault at {want[1]}"
        want_log, want_value = want
        if list(rig.log) != want_log:
            return f"case {number}: the calls are {list(rig.log)}, the model says {want_log}"
        if (got & 0xFFFFFFFF) != want_value:
            return f"case {number}: the return is {got & 0xFFFFFFFF:#x}, the model says {want_value:#x}"
    return None


MUTATIONS = [
    "stop_at_zero_dropped",      # a zero answer still walks on to the next lookup
    "level_byte_wrong_offset",   # the byte read one offset away, in the filler
    "byte_as_word",              # a word read at +0x21c instead of a byte
    "room_lookup_skipped",       # the room lookup never happens
    "chain_arg_wrong",           # each lookup handed the previous-previous answer
    "zero_return_nonzero",       # a stopped walk returns 1 instead of 0
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} sound environ index cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
