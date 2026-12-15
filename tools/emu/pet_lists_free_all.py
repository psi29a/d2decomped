# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005746d0 (pet_lists_free_all) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pet_lists_free_all.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005746d0

FUN_005746d0 (`0x5746d0..0x5747ac`, fastcall ECX the player unit and EDX the object
the caller hands down, plain `ret`) releases a player's pet lists.

1. `FUN_006221a0` (`player_data`) reads the unit's player data. A null result is
   fatal: the line 0x14f goes to `FUN_00408090`, its result and the empty tag
   `0x6cc837` go to the diagnostic `FUN_00408a60`, and `FUN_00681e09` exits with
   -1.
2. With no lists pointer at player data +0x44 the function returns.
3. Otherwise the row count at `[[0x744304]+0xbf0]` bounds a loop from row 1: each
   row goes to `FUN_00574570` with the player in EAX, the handed-down object, the
   row header at `*lists + 12 * row` (0 when the row sits outside the count) and
   the flag `row == 7`.
4. Two releases through `FUN_0040b480` follow, both owned by unit +0x1c and
   tagged `.\\PLAYER\\PlayerPets.cpp`: the row array `*lists` at line 0x161 and
   the lists block itself at line 0x162.
5. Player data +0x44 goes to 0.

Callers `FUN_00539da0`, `FUN_00575af0` and `FUN_005349d0`; the first two of them
test +0x44 before the call (PlayerPets.cpp, player-frontier.md).

## The oracle

The player data read, the line helper, the diagnostic, the fatal exit, the row
helper and the release are hooked and logged. The unit, the player data, the
lists block, the row array and the row count global are planted, the call runs,
and the model computes the log and the one dword the call rewrites.

`--mutation-check` flips one expectation per defect, walking the fixed list
first so `--count 1` reaches it.

No counterpart in d2d: its pets are owned values (player-frontier.md).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EAX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5746D0
PLAYER_DATA = 0x6221A0     # player_data: the unit's player data, fatal on a null unit
LINE_OF = 0x408090         # the line helper the diagnostic path runs first
ASSERT = 0x408A60          # the ErrorManager diagnostic
FATAL = 0x681E09           # the fatal exit
PET_ROW = 0x574570         # one pet row's release walk
RELEASE = 0x40B480         # the Storm release (owner, block, file, line, flags)
ASSERT_TAG = 0x6CC837      # the empty tag the diagnostic path passes
FILE_PETS = 0x6E15D8       # .\PLAYER\PlayerPets.cpp
FILE_PETS_TEXT = ".\\PLAYER\\PlayerPets.cpp"
LINE_ASSERT = 0x14F
LINE_ROWS = 0x161          # the row array
LINE_LISTS = 0x162         # the lists block
ROW_COUNT_SLOT = 0x744304  # the pointer the row count hangs off
ROW_COUNT_FIELD = 0xBF0
LISTS_FIELD = 0x44         # player data +0x44, the lists pointer
UNIT_OWNER = 0x1C          # the unit dword the releases are owned by
ROW_SIZE = 12              # bytes per PetType row header
FIRST_ROW = 1              # the loop starts past row 0
MERC_ROW = 7               # the row that gets the flag
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _signed(v):
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.log = []                    # (kind, arguments) in call order
        self.exited = False              # the fatal exit ran
        self.player_data = 0             # what the player data hook answers
        self.line_value = 0              # what the line helper answers

    def install(self):
        m = self.machine

        def player_data(e):
            self.log.append(("player_data", _u32(e.mu.reg_read(UC_X86_REG_ECX))))
            return _u32(self.player_data)

        def line(e):
            self.log.append(("line", _u32(e.arg(0))))
            return _u32(self.line_value)

        def diagnostic(e):
            self.log.append(("diagnostic", e.cstr(_u32(e.arg(0))), _u32(e.arg(1))))
            return 0

        def fatal(e):
            self.log.append(("fatal", _signed(e.arg(0))))
            self.exited = True
            e.mu.emu_stop()
            return 0

        def pet_row(e):
            self.log.append(("pet_row", _u32(e.mu.reg_read(UC_X86_REG_EAX)), _u32(e.arg(0)),
                             _u32(e.arg(1)), _u32(e.arg(2)), _u32(e.arg(3))))
            return 1

        def release(e):
            self.log.append(("release", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                             _u32(e.mu.reg_read(UC_X86_REG_EDX)), e.cstr(_u32(e.arg(0))),
                             _u32(e.arg(1)), _u32(e.arg(2))))
            return 0

        m.hook(PLAYER_DATA, player_data, 0)
        m.hook(LINE_OF, line, 1)
        m.hook(ASSERT, diagnostic, 2)
        m.hook(FATAL, fatal, 1)
        m.hook(PET_ROW, pet_row, 4)
        m.hook(RELEASE, release, 3)


def watched(cfg):
    """The dwords the model compares: the lists field, the two released blocks' words, the owner."""
    addresses = []
    if cfg["has_data"]:
        addresses.append(_u32(cfg["data"]) + LISTS_FIELD)
    if cfg["has_data"] and cfg["has_lists"]:
        addresses += [_u32(cfg["lists"]), _u32(cfg["rows"]) + ROW_SIZE,
                      _u32(cfg["unit"]) + UNIT_OWNER]
    return addresses


def build(machine, seed, **overrides):
    """A player with pet lists: a unit, player data, a lists block, a row array and the count."""
    rng = random.Random(seed)
    cfg = {"row_count": rng.choice((0, 1, 2, 8, 9)), "has_lists": rng.random() < 0.85,
           "has_data": rng.random() < 0.9, "null_rows": False,
           "owner": rng.choice((0, 0x1234, 0x5678)), "passed": rng.choice((0, 0x2468, 0x9AC))}
    cfg.update(overrides)

    unit = _u32(machine.alloc(0x200))
    machine.w32(unit + UNIT_OWNER, _u32(cfg["owner"]))
    data = _u32(machine.alloc(0x200)) if cfg["has_data"] else 0
    lists = _u32(machine.alloc(0x10)) if (cfg["has_data"] and cfg["has_lists"]) else 0
    count = max(cfg["row_count"], 1)
    rows = _u32(machine.alloc(ROW_SIZE * count + 0x10))
    nodes = [_u32(machine.alloc(0x10)) for _ in range(count)]
    for index in range(count):
        machine.w32(rows + ROW_SIZE * index, nodes[index])
    if data:
        machine.w32(data + LISTS_FIELD, lists)
    if lists:
        machine.w32(lists, 0 if cfg["null_rows"] else rows)

    table = _u32(machine.alloc(0xC00))
    machine.w32(table + ROW_COUNT_FIELD, _u32(cfg["row_count"]))
    machine.w32(ROW_COUNT_SLOT, table)
    cfg["line_value"] = rng.choice((0x5150, 0x77, 0x1_0000))
    return dict(cfg, unit=unit, data=data, lists=lists, rows=rows, nodes=tuple(nodes), table=table)


def expected(cfg, claim):
    """The call log the six steps produce, one defect planted."""
    log = []
    unit = _u32(cfg["unit"])
    log.append(("player_data", unit))

    if not cfg["has_data"]:
        log.append(("line", LINE_ASSERT + 1 if claim == "assert_line_wrong" else LINE_ASSERT))
        if claim != "assert_skipped":
            log.append(("diagnostic", "", 0 if claim == "assert_arg_wrong" else _u32(cfg["line_value"])))
        if claim != "fatal_skipped":
            log.append(("fatal", -1))
        return log

    lists = _u32(cfg["lists"])
    if not lists:
        return log

    base = 0 if (cfg["null_rows"] or claim == "row_arg_base_wrong") else _u32(cfg["rows"])
    count = _u32(cfg["row_count"])
    start = 0 if claim == "row_start_zero" else FIRST_ROW
    stop = count if claim == "row_count_inclusive" else count - 1
    for row in range(start, stop + 1):
        if claim == "row_last_skipped" and row == count - 1:
            continue
        inside = FIRST_ROW <= row < count
        if claim == "row_arg_dropped" or not inside:
            header = 0
        else:
            header = base + (16 * row if claim == "row_arg_step_wrong" else ROW_SIZE * row)
        if claim == "row_flag_dropped":
            flag = 0
        elif claim == "row_flag_always":
            flag = 1
        else:
            flag = 1 if row == MERC_ROW else 0
        handed = 0 if claim == "row_pass_dropped" else _u32(cfg["passed"])
        this = _u32(cfg["data"]) if claim == "row_this_wrong" else unit
        log.append(("pet_row", this, handed, header, flag, 0))

    owner = unit if claim == "release_owner_wrong" else _u32(cfg["owner"])
    first = lists if claim == "release_first_arg_wrong" else base
    second = base if claim == "release_second_arg_wrong" else lists
    tag = 0 if claim == "release_file_wrong" else FILE_PETS_TEXT
    lines = (LINE_LISTS, LINE_ROWS) if claim == "release_lines_swapped" else (LINE_ROWS, LINE_LISTS)
    first_line = LINE_ROWS - 1 if claim == "release_line_wrong" else lines[0]
    for kind, block, line in (("first", first, first_line), ("second", second, lines[1])):
        if claim == f"release_{kind}_dropped":
            continue
        log.append(("release", owner, block, tag, line, 0))
    return log


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    rig.exited = False
    addresses = watched(cfg)
    before = {a: machine.r32(a) for a in addresses}
    machine.call(FUNC, ecx=_u32(cfg["unit"]), edx=_u32(cfg["passed"]), limit=CALL_LIMIT)

    mem = {}
    if cfg["has_data"] and cfg["has_lists"] and claim not in ("lists_field_kept", "lists_field_offset_wrong"):
        mem[_u32(cfg["data"]) + LISTS_FIELD] = 0   # the offset mutant lands outside the watched words
    want = expected(cfg, claim)
    if rig.log != want:
        raise CaseFailure(f"call log: got {rig.log} want {want}")
    for address in addresses:
        got = machine.r32(address)
        if got != mem.get(address, before[address]):
            raise CaseFailure(f"word {address:08x}: got {got:08x} want {mem.get(address, before[address]):08x}")
    return rig.exited


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one path
FIXED = (
    ("nine_rows", {"row_count": 9, "has_lists": True, "has_data": True}),
    ("eight_rows", {"row_count": 8, "has_lists": True, "has_data": True}),
    ("two_rows", {"row_count": 2, "has_lists": True, "has_data": True}),
    ("one_row", {"row_count": 1, "has_lists": True, "has_data": True}),
    ("no_rows", {"row_count": 0, "has_lists": True, "has_data": True}),
    ("null_rows", {"row_count": 4, "has_lists": True, "has_data": True, "null_rows": True}),
    ("no_lists", {"row_count": 5, "has_lists": False, "has_data": True}),
    ("no_player_data", {"row_count": 3, "has_data": False}),
    ("no_owner", {"row_count": 3, "has_lists": True, "has_data": True, "owner": 0}),
    ("zero_passed", {"row_count": 8, "has_lists": True, "has_data": True, "passed": 0}),
)

CLAIMS = ("assert_line_wrong", "assert_skipped", "assert_arg_wrong", "fatal_skipped",
          "row_start_zero", "row_count_inclusive", "row_last_skipped", "row_arg_base_wrong",
          "row_arg_step_wrong", "row_arg_dropped", "row_flag_dropped", "row_flag_always",
          "row_pass_dropped", "row_this_wrong", "release_first_dropped", "release_second_dropped",
          "release_lines_swapped", "release_line_wrong", "release_file_wrong",
          "release_owner_wrong", "release_first_arg_wrong", "release_second_arg_wrong",
          "lists_field_kept", "lists_field_offset_wrong")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    fixed = []
    for index, (name, over) in enumerate(FIXED):
        cfg = build(machine, 574_613 + index * 97, **over)
        rig.player_data = cfg["data"]
        rig.line_value = cfg["line_value"]
        run_case(machine, rig, cfg, None)
        fixed.append((name, cfg))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made)
        rig.player_data = cfg["data"]
        rig.line_value = cfg["line_value"]
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005746d0 pet_lists_free_all")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, 574_613 + probe * 97, **FIXED[probe][1])
                else:
                    cfg = build(machine, seed + 7000 + probe)
                rig.player_data = cfg["data"]
                rig.line_value = cfg["line_value"]
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {574_613 + probe * 97})"
                    else:
                        label = f"seed {seed + 7000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, 574_613 + probe * 97, **FIXED[probe][1])
                else:
                    cfg = build(machine, seed + 7000 + probe)
                rig.player_data = cfg["data"]
                rig.line_value = cfg["line_value"]
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005746d0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()