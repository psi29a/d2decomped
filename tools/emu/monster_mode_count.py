# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00547dd0 (monster_mode_count) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python monster_mode_count.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00547dd0

FUN_00547dd0 moves one counter of an area record when a monster changes mode. EDX the unit, ECX the base of
an array of record pointers and two stack words, the old and the new mode; `RET 8`, no assert on any path
(`Disasm 0x547dd0..0x547e50` and the caller's shape at 0x554366, 2026-12-22):

* A null unit answers straight away, and so does anything whose type word is not 1 (the `MOV EAX,[ESI]`
  leaves that word in EAX on its way out). Then `FUN_005541b0` — nonzero answers stop it, with their answer
  in EAX — and `FUN_00573540` with EDX 2, the same again.
* `FUN_00573520` gives an index into the array; the entry there is a record pointer, a null one stops it too,
  and so does that record's byte at +0x2d8 being set. Otherwise:
* with both modes equal nothing happens. With the old mode zero, the counter at +0x2cc drops by one for the
  new modes 1 and 2. With any other old mode it goes to the increment test instead, which wants the new mode
  zero and the old one anything but 4 — so a monster leaving mode 3 for 1 changes nothing, and one entering
  mode 0 from mode 2 raises the counter. That first equality test is redundant: no pair of equal modes can
  satisfy either later condition, so the counter cannot move on an unchanged mode whether it is there or not.

The registers say where it stopped: EAX holds the type word, the dead answer or the record pointer as those
tests go, ECX and EDX the unit and the code 2 until the mode words are loaded at 0x547e14..0x547e1a, after
which they are the new and old modes. ESI, EDI and EBP come back what they were given.

One call site reaches it (`XrefsTo 0x554340`, 2026-12-22 → its own caller at 0x554366): the unit's `[unit+0x80]`
block plus 0xf0 as the array base and EDI/EBX as those two words. frontier-ring.md:146 carries the row.

The oracle plants an array of record pointers and one record block with a counter word, a second word beside
it and the flag byte, hooks the three callees — each recording its registers and answering a planted value —
and lets the array reads be the real thing. Thirteen fixed cases cover every stop and both directions of
that counter; random cases re-roll them. Twelve bends of `--mutation-check` each move one decision:
`the_null_unit_goes_on_anyway`, `the_unit_type_is_not_checked`, `a_dead_monster_still_counts`,
`the_state_check_is_not_made`, `the_state_code_is_another_number`, `the_null_record_is_not_a_stop`,
`the_flag_byte_is_not_read`, `the_death_test_is_not_asked_at_all`, `the_decrement_takes_any_old_mode`,
`the_increment_does_not_check_the_new_mode`, `the_counter_moves_another_word` and
`esp_comes_back_where_it_was_found`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x547DD0

DEAD = 0x5541B0                 # a monster's death test: ECX the unit, plain RET, nonzero answers stop it
STATE = 0x573540                # another gate on the unit: ECX the unit and EDX a code, likewise
INDEX = 0x573520                # which entry of the array this unit's record is, ECX the unit

MASK = 0xFFFFFFFF
LIMIT = 2000
SLOTS = 4                       # entries in the planted array; the index answers within them
COUNTER = 0x2CC                 # the counter word it moves
NEIGHBOUR = 0x2D0               # the word beside it, which this function leaves alone
FLAG = 0x2D8                    # and the byte that stops it
WINDOW_FROM = 0x2C4             # the record bytes compared after a call: COUNTER, NEIGHBOUR and FLAG in one
WINDOW_TO = 0x2E0
RECORD_SIZE = 0x300

BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # machine.call's stack base
ENTRY_ESP = BASE - 4 * 3                       # the return address and this function's own two words
FINAL_ESP = BASE                               # RET 8 hands back past those two words
ARRAY = emu.HEAP + 0x40000                     # the planted array of record pointers
RECORD = emu.HEAP + 0x50000                    # and the one record they point at
UNIT = emu.HEAP + 0x60000                      # a unit stand-in: its type word is the only field read

KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP, "esp": UC_X86_REG_ESP}


def _u32(value):
    return value & MASK


class Rig:
    """Hooks the three gates and records what each was given; the array reads stay game.exe's."""

    def __init__(self, machine):
        self.events = []
        self.case = None
        machine.hook(DEAD, self.on_dead, 0)
        machine.hook(STATE, self.on_state, 0)
        machine.hook(INDEX, self.on_index, 0)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_dead(self, machine):
        """The death test: the unit in ECX, then the planted answer."""
        self.events.append(("dead", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return _u32(self.case["dead_answer"])

    def on_state(self, machine):
        """The other gate: the unit in ECX and its code in EDX, then the planted answer."""
        self.events.append(("state", _u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                            _u32(machine.mu.reg_read(UC_X86_REG_EDX))))
        return _u32(self.case["state_answer"])

    def on_index(self, machine):
        """Which entry of the array this unit's record is: the unit in ECX, then the planted index."""
        self.events.append(("index", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return _u32(self.case["index_answer"])


def plant(machine, case):
    """A fresh array and record for every case, so a counter that moved shows from its start."""
    for slot in range(SLOTS):
        machine.w32(ARRAY + 4 * slot, RECORD)
    if case["null_entry"]:
        machine.w32(ARRAY + 4 * (_u32(case["index_answer"]) % SLOTS), 0)
    machine.mu.mem_write(RECORD, bytes(RECORD_SIZE))
    machine.w32(RECORD + COUNTER, _u32(case["counter"]))
    machine.w32(RECORD + NEIGHBOUR, _u32(case["neighbour"]))
    machine.mu.mem_write(RECORD + FLAG, bytes([_u32(case["flag"])]))
    machine.w32(UNIT, _u32(case["type_word"]))


def record_window(machine):
    """The record's words around the counter, so a wrong offset shows as a wrong byte."""
    return machine.read(RECORD + WINDOW_FROM, WINDOW_TO - WINDOW_FROM)


def expected_of(case, bend=None):
    """What the call leaves: its calls in order, the record and the eight registers."""
    unit = _u32(case["unit"])
    array = _u32(case["array"])
    counter, neighbour, flag = (_u32(case[k]) for k in ("counter", "neighbour", "flag"))
    old, new = _u32(case["old_mode"]), _u32(case["new_mode"])
    record = RECORD if not case["null_entry"] else 0

    def registers(eax, ecx, edx):
        return {"eax": _u32(eax), "ecx": _u32(ecx), "edx": _u32(edx),
                **{k: v for k, v in KEEP.items() if k != "eax"},
                "esp": ENTRY_ESP if bend == "esp_comes_back_where_it_was_found" else FINAL_ESP}

    def moved(by):
        """The counter's bytes after it moves by `by`, another word if that is the bent one."""
        words = bytearray(machine_window(case))
        target = NEIGHBOUR if bend == "the_counter_moves_another_word" else COUNTER
        start = _u32(neighbour if target == NEIGHBOUR else counter)
        value = (start + by) & MASK
        offset = target - WINDOW_FROM
        words[offset:offset + 4] = value.to_bytes(4, "little")
        return bytes(words)

    def machine_window(_case):
        """The record's compared bytes as they were planted."""
        window = bytearray(RECORD_SIZE)
        window[COUNTER:COUNTER + 4] = counter.to_bytes(4, "little")
        window[NEIGHBOUR:NEIGHBOUR + 4] = neighbour.to_bytes(4, "little")
        window[FLAG] = flag & 0xFF
        return bytes(window[WINDOW_FROM:WINDOW_TO])

    untouched = machine_window(case)
    if unit == 0 and bend != "the_null_unit_goes_on_anyway":
        return [], untouched, registers(KEEP["eax"], array, unit)
    if case["type_word"] != 1 and bend != "the_unit_type_is_not_checked":
        return [], untouched, registers(case["type_word"], array, unit)

    gates = [] if bend == "the_death_test_is_not_asked_at_all" else [("dead", unit)]
    if (_u32(case["dead_answer"]) != 0 and bend not in ("a_dead_monster_still_counts",
                                                        "the_death_test_is_not_asked_at_all")):
        return gates, untouched, registers(case["dead_answer"], unit, unit)
    code = 1 if bend == "the_state_code_is_another_number" else 2
    gates.append(("state", unit, code))
    if _u32(case["state_answer"]) != 0 and bend != "the_state_check_is_not_made":
        return gates, untouched, registers(case["state_answer"], unit, code)

    gates.append(("index", unit))
    if record == 0 and bend != "the_null_record_is_not_a_stop":
        return gates, untouched, registers(0, unit, code)
    if flag != 0 and bend != "the_flag_byte_is_not_read":
        return gates, untouched, registers(record, unit, code)

    if old == new:
        by = 0
    elif old != 0:
        if bend == "the_decrement_takes_any_old_mode":
            by = -1 if new in (1, 2) else 0
        elif bend == "the_increment_does_not_check_the_new_mode":
            by = 1 if old != 4 else 0
        else:
            by = 1 if (new == 0 and old != 4) else 0
    else:
        by = -1 if new in (1, 2) else 0
    after = untouched if by == 0 else moved(by)
    return gates, after, registers(record, new, old)


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls, the record and the eight registers."""
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    want_events, want_record, want_registers = expectation
    diffs = []
    found = [tuple(event) for event in rig.events]
    if found != want_events:
        shown = "; ".join(f"{event[0]} with {event[1:]}" for event in found) or "nothing recorded"
        diffs.append(f"the calls are [{shown}], want {want_events}")
    if got["record"] != want_record:
        diffs.append(f"the record is {got['record'].hex()}, want {want_record.hex()}")
    for name, value in want_registers.items():
        if got[name] != _u32(value):
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {_u32(value):#010x}")
    return diffs


def run(machine, case):
    """One mode change; what it called, the record afterwards and the registers."""
    try:
        machine.call(FUNC, case["old_mode"], case["new_mode"], ecx=case["array"], edx=case["unit"],
                     limit=LIMIT, regs=dict(KEEP))
    except RuntimeError as stop:
        return {"fault": str(stop), "record": b""}
    got = {name: _u32(machine.mu.reg_read(register)) for name, register in REGISTERS.items()}
    got.update({"record": record_window(machine), "fault": ""})
    return got


def attempt(machine, rig, spec, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = dict(spec)
    plant(machine, case)
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, expected_of(case, bend), got)


def mutated_check(machine, rig, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(machine, rig, spec, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "the_null_unit_goes_on_anyway": "a null unit is walked through anyway",
    "the_unit_type_is_not_checked": "a unit of another type still counts",
    "a_dead_monster_still_counts": "a monster the death test answers stops nothing",
    "the_state_check_is_not_made": "the other gate on the unit is not asked",
    "the_state_code_is_another_number": "that gate is asked with code 1 rather than 2",
    "the_null_record_is_not_a_stop": "an array entry of zero still counts",
    "the_flag_byte_is_not_read": "a record whose flag byte is set still counts",
    "the_death_test_is_not_asked_at_all": "the death test is not asked before counting",
    "the_decrement_takes_any_old_mode": "the counter drops for the modes 1 and 2 from any old mode",
    "the_increment_does_not_check_the_new_mode": "the counter rises whatever the new mode is",
    "the_counter_moves_another_word": "the word at +0x2d0 moves rather than the one at +0x2cc",
    "esp_comes_back_where_it_was_found": "ESP comes back where it was found rather than past its words",
}


def make_case(rng):
    """A unit, an array entry and a record, with any two modes."""
    return {"unit": rng.choice((UNIT, 0)), "array": ARRAY, "type_word": rng.choice((1, 1, 0, 2, 5)),
            "dead_answer": rng.choice((0, 0, 1, 7)), "state_answer": rng.choice((0, 0, 3)),
            "index_answer": rng.randrange(SLOTS), "null_entry": rng.randrange(8) == 0,
            "flag": rng.choice((0, 0, 0, 1)), "counter": rng.choice((0, 5, 0x7FFFFFFF, 0xFFFFFFF9)),
            "neighbour": rng.choice((0x1111_2222, 3, 0)),
            "old_mode": rng.randrange(6), "new_mode": rng.randrange(6)}


def fixed_cases():
    """One case per stop and for both directions of the counter."""
    base = {"unit": UNIT, "array": ARRAY, "type_word": 1, "dead_answer": 0, "state_answer": 0,
            "index_answer": 1, "null_entry": False, "flag": 0, "counter": 9, "neighbour": 0x1111_2222}
    return [
        {**base, "old_mode": 0, "new_mode": 1},                # from mode 0 to 1: the counter drops
        {**base, "old_mode": 0, "new_mode": 2},                # and to 2 the same
        {**base, "counter": 0, "old_mode": 2, "new_mode": 0},   # leaving mode 2 for none: it rises
        {**base, "counter": 3, "old_mode": 5, "new_mode": 0},   # and from 5 too
        {**base, "unit": 0, "old_mode": 0, "new_mode": 1},      # a null unit
        {**base, "type_word": 5, "old_mode": 0, "new_mode": 1},  # another kind of unit
        {**base, "dead_answer": 4, "old_mode": 0, "new_mode": 1},   # the death test answers
        {**base, "state_answer": 2, "old_mode": 0, "new_mode": 1},  # the other gate answers
        {**base, "null_entry": True, "old_mode": 0, "new_mode": 1},   # no record in that entry
        {**base, "flag": 1, "old_mode": 0, "new_mode": 1},      # a record already marked
        {**base, "old_mode": 3, "new_mode": 3},                 # the two modes equal
        {**base, "counter": 6, "old_mode": 3, "new_mode": 1},   # out of mode 3 for 1: nothing happens
        {**base, "counter": 6, "old_mode": 4, "new_mode": 0},   # into none from mode 4: the gate on 4
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            diffs = attempt(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} monster_mode_count "
          f"({len(fixed)} of them fixed)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(cases[:len(fixed)]):
            problem = mutated_check(machine, rig, case, name)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at[:200]}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()