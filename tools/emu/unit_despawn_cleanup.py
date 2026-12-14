# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004cd390 (unit_despawn_cleanup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_despawn_cleanup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004cd390

FUN_004cd390 (`0x4cd390..0x4cd41b`, ECX a unit pointer, fastcall, plain `RET`)
is the shared despawn cleanup collision.md reads for the missile step: its 42
callers remove units through it. A null unit does nothing; otherwise three
blocks run in order:

* Sounds: `a = [u+4]`, and when `0 <= a` is under the count at `[[0x744304]+0xb6c]`,
  the record base is `[[0x744304]+0xb64] + a*0x1a4`; its word at `+0x12`, read
  signed, gates FUN_004ca900 (`unit` and that word, fastcall). A non-zero answer
  goes into FUN_004ba790 with the unit on EDX and a pushed 0 (that helper
  self-cleans, so this hook pops one word).
* Light: the stack-call at `0x621150` takes the unit and returns what it held
  at `u+0x64`; non-zero goes into FUN_00474470 (light_restart, fastcall).
* Table: `u+0xc4` bit 21 picks FUN_00465f00 (table B) or FUN_00465ee0
  (table A), called with `[u+0xc]` in ECX and `[u+0]` in EDX.

## The oracle

Every helper is hooked, so the game's own gates are what runs: the rig points
`0x744304` at a fake table (count and record base of its choice), builds the
unit in scratch and scripts each lookup and take answer. Fixed cases cover the
null unit, an out-of-range `+4`, an in-range row with a negative sound word, a
full path on table B and a lookup that answers zero; random cases re-roll
everything.

`--mutation-check` flips one formula per defect: `range_checks_skipped`,
`word_sign_check_dropped`, `drop_without_lookup`, `table_bit_inverted` and
`take_first`.

d2d has no counterpart of this function as a whole (the pieces live in
object_sounds.hpp and world code; not compared here).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4CD390            # the cleanup itself; fastcall ECX, plain RET
SOUND_TABLE_PTR = 0x744304 # where the record table's base pointer lives
ROW_SIZE = 0x1A4           # bytes per record row of that table
LOOKUP = 0x4CA900          # sounds list lookup: fastcall unit + word, plain RET
DROP = 0x4BA790            # drop the sound queue: fastcall answer + unit, stack 0
TAKE = 0x621150            # cdecl on the unit; returns and clears u+0x64
RESTART = 0x474470         # light_restart(light), fastcall, plain RET
TABLE_A = 0x465EE0         # remove from table A: ECX id, EDX type
TABLE_B = 0x465F00         # remove from table B: same shape
BIT_21 = 1 << 21           # u+0xc4's bit choosing between the two tables
CALL_LIMIT = 4000


def _u32(v):
    return v & 0xFFFFFFFF


def _s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


class Rig:
    """Runs FUN_004cd390 on game.exe with the six helpers scripted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []           # one record per case
        self.unit = 0              # the unit pointer the last case built
        self.lookup_answer = 0
        self.take_answer = 0

    def install(self):
        m = self.machine

        def lookup(e):
            self.events.append(("lookup", e.mu.reg_read(UC_X86_REG_ECX), _s16(e.mu.reg_read(UC_X86_REG_EDX))))
            return self.lookup_answer

        def drop(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("drop", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), _u32(e.r32(esp + 4))))
            return 0

        def take(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("take", e.r32(esp + 4)))   # the caller pushed the unit
            return self.take_answer

        def restart(e):
            self.events.append(("restart", e.mu.reg_read(UC_X86_REG_ECX)))
            return 0

        def table(name):
            def handler(e):
                self.events.append((name, e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
                return 0
            return handler

        m.hook(LOOKUP, lookup, 0)
        m.hook(DROP, drop, 1)
        m.hook(TAKE, take, 1)
        m.hook(RESTART, restart, 0)
        m.hook(TABLE_A, table("table_a"), 0)
        m.hook(TABLE_B, table("table_b"), 0)

    def setup_tables(self):
        """Point 0x744304 at a fake table and hand back the record base."""
        m = self.machine
        page = m.alloc(ROW_SIZE * 8 + 0x2000)
        rows = page + 0x1000                     # room for eight rows above the dword offsets
        m.w32(page + 0xB64, rows)                # record base
        m.w32(SOUND_TABLE_PTR, page)
        return page, rows

    def run_case(self, case):
        """Build the fake table and unit, call the function, hand back events."""
        m = self.machine
        self.events.clear()
        page, rows = self.setup_tables()
        m.w32(page + 0xB6C, case["count"])
        for row in range(8):
            m.w32(rows + row * ROW_SIZE + 0x12, case["word"] & 0xFFFFFFFF)
        unit = 0 if case["null_unit"] else m.alloc(0xD8)
        self.unit = unit
        if unit:
            for off in range(0, 0xD8, 4):       # dirty it; only the gate fields may matter
                m.w32(unit + off, 0xDEADBEEF)
            m.w32(unit, case["type"])           # +0 type
            m.w32(unit + 4, case["a"])          # +4 row index
            m.w32(unit + 0xC, case["id"])       # +0xc id
            flags = _u32(case["flag_word"]) | (BIT_21 if case["bit21"] else 0)
            m.w32(unit + 0xC4, flags)
        self.lookup_answer = case["lookup_ret"]
        self.take_answer = case["take_ret"]
        m.call(FUNC, regs={"ecx": unit}, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return list(self.events)


DEFAULTS = {"null_unit": False, "type": 3, "id": 4, "a": 0, "count": 3, "word": 666,
            "lookup_ret": 0, "take_ret": 0, "bit21": False, "flag_word": 0}


def mask_pointers(events, unit):
    """Swap the expected unit pointer for a placeholder; any other pointer stays raw."""
    out = []
    for event in events:
        if event[0] == "lookup" or event[0] == "take":
            out.append((event[0], "<unit>" if event[1] == unit else event[1], *event[2:]))
        elif event[0] == "drop":
            out.append((event[0], event[1],
                        "<unit>" if event[2] == unit else event[2], event[3]))
        else:
            out.append(event)
    return out


def model(case, mutation=None):
    """The expected event list for one case; pointers stay out (events carry the real ones)."""
    if case["null_unit"]:
        return []

    word_ok = _s16(case["word"]) >= 0 or mutation == "word_sign_check_dropped"
    in_range = case["a"] != 0 if mutation == "range_checks_skipped" else 0 <= case["a"] < case["count"]

    sound = []
    if in_range and word_ok:
        sound.append(("lookup", "<unit>", _s16(case["word"])))
        if case["lookup_ret"] != 0 or mutation == "drop_without_lookup":
            sound.append(("drop", case["lookup_ret"], "<unit>", 0))
    light = [("take", "<unit>")]
    if case["take_ret"]:
        light.append(("restart", case["take_ret"]))
    table_name = "table_b" if (case["bit21"] ^ (mutation == "table_bit_inverted")) else "table_a"
    tail = [(table_name, case["id"], case["type"])]

    events = sound + light + tail if mutation != "take_first" else light + sound + tail
    return mask_pointers(events, None)


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES))
    for number in range(total):
        fixed = FIXED_CASES[number] if number < len(FIXED_CASES) else random_case(rng)
        case = {**DEFAULTS, **fixed}
        want_events = model(case, mutation)
        events = mask_pointers(rig.run_case(case), rig.unit)
        if events != want_events:
            return f"case {number}: events {events} != expected {want_events}"
    return None


FIXED_CASES = [
    {"a": -1, "count": 3, "word": 666, "lookup_ret": 7, "take_ret": 9},          # out of range: no sound block
    {"a": 5, "count": 3, "word": 666, "lookup_ret": 7, "take_ret": 9, "bit21": True},
    {"a": 2, "count": 3, "word": -1, "lookup_ret": 7, "take_ret": 9, "flag_word": 0x1234},
    {"a": 1, "count": 3, "word": 666, "lookup_ret": 0, "take_ret": 9, "bit21": True},
    {"null_unit": True},                                                          # null pointer: nothing at all
]


def random_case(rng):
    return {
        "a": rng.randrange(-3, 9), "count": rng.choice((1, 3, 8)),
        "word": rng.choice((666, -1, 0, -7, 2047)),
        "lookup_ret": rng.choice((0, 11, 25)), "take_ret": rng.choice((0, 13)),
        "bit21": rng.random() < 0.5, "flag_word": rng.randrange(0x000FFFFF),
    }


MUTATIONS = [
    "range_checks_skipped",      # +4's sign and bound no longer gate the lookup
    "word_sign_check_dropped",   # the row word's sign no longer gates the lookup
    "drop_without_lookup",       # the sound queue dropped even when the lookup missed
    "table_bit_inverted",        # u+0xc4 bit 21 picks the opposite table
    "take_first",                # the light pass runs before the sound block
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()