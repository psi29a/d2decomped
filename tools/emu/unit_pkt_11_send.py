# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00548010 (unit_pkt_11_send) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python unit_pkt_11_send.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00548010

FUN_00548010 picks a unit's x and y either from its path or from its record, then sends them on. ECX the
unit, one stack word (the value byte) and `RET 4`, no assert (`Disasm 0x548010..0x548090`, 2026-12-22):

* A type of 2, 4 or 5 reads `[path+0xc]` for x and `[path+0x10]` for y, with no test on that path word — a
  null one is read through and faults at 0x548043 (`MOV EDI,[EAX+0x10]`, address 0x10) when nothing sits there;
  every other type asks `FUN_00648900` first and then `FUN_006488c0` (both take the path pushed, names.tsv),
  and a null path leaves both words at zero. The two window tests are `CMP 2 / JZ`, then `CMP 3 / JLE` to the
  getters and `CMP 5 / JLE` to the record, so types 0, 1 and 3 take the getters and anything above 5 does too.
* Then five words go to `FUN_0053bc10`, the reassign sender (`RET 0x14`, measured at 0x53bc4d): the unit's
  type word, its id at +0xc, x, y and the value; EDX carries 0x15 in its low byte after `MOV DL,0x15` and
  ECX keeps whatever EDX came in with — not the unit. That answer is nobody's here, so EAX comes back as the
  sender left it.

Two call sites reach it (`XrefsTo 0x548010`, 2026-12-22): `FUN_0054cd50` at 0x54ce20, which pushes its own
stack word, and `FUN_00580860` at 0x5808a3, which pushes 1 when `[unit+0xc8]` has bit 0x10000 set, else 0
when it has bit 0x800 and the unit is not that function's own (loading-screen.md:185).

The oracle plants the unit and its path record, hooks both getters and the sender and records what each is
given. Five fixed cases cover a getter type whose record fields would give another pair, a direct type, a
type above the window, a null path on a getter type, a value byte that must survive into the fifth word and a
second direct type with a decoy at +0x10 of the unit; random cases re-roll them. Twelve bends of
`--mutation-check` each move one decision: `the_x_and_y_change_places`, `the_two_path_getters_change_places`,
`the_record_fields_change_places`, `the_type_window_closes_at_another_number`,
`the_type_and_id_change_places`, `the_send_takes_the_unit_rather_than_the_incoming_word`,
`a_null_path_still_asks_the_getters`, `the_answer_of_the_send_is_not_what_returns`,
`the_opcode_byte_is_not_written_over_the_value`, `the_id_word_is_read_at_another_offset`,
`the_type_word_is_read_at_another_offset` and `esp_comes_back_where_it_was_found`.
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
FUNC = 0x548010

GET_Y = 0x648900                 # path_get_y (names.tsv:3840), called first, into the y word
GET_X = 0x6488C0                 # path_get_x (names.tsv:3839)
SEND = 0x53BC10                  # the reassign sender; five stack words and RET 0x14 (0x53bc4d)

TYPE_OFF = 0x0                   # [unit] is the type word the two windows test
ID_OFF = 0xC                     # the unit's id, the second word sent
PATH_OFF = 0x2C                  # its path record
RECORD_X_OFF = 0xC               # x read straight from that record for types 2, 4 and 5
RECORD_Y_OFF = 0x10              # and y
DECOY_OFF = 0x10                 # a word of the unit's own, so an id read elsewhere shows
UNIT_SIZE = 0x40
PATH_SIZE = 0x20

DIRECT_TYPES = (2, 4, 5)         # CMP 2 / JZ, then CMP 3 / JLE and CMP 5 / JLE at 0x54801f..0x548029
MASK = 0xFFFFFFFF
LIMIT = 400

BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # machine.call's stack base
ENTRY_ESP = BASE - 8                           # one stack word, plus machine.call's own marker
FINAL_ESP = BASE

ENTRY_EAX = 0xC0FFEE01                         # what comes in, for a sender answer to show against
ENTRY_EDX = 0x5A5A_1234                        # the word the send ends up taking as its ECX
KEEP = {"eax": ENTRY_EAX, "ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP, "esp": UC_X86_REG_ESP}


def _u32(value):
    return value & MASK


class Rig:
    """Hooks both getters and the sender; each records what it is handed."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(GET_Y, lambda emu_: self.on_get(emu_, "get_y"), 1)
        machine.hook(GET_X, lambda emu_: self.on_get(emu_, "get_x"), 1)
        machine.hook(SEND, self.on_send, 5)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_get(self, machine, label):
        """Which getter it was and the path pushed with it, then its planted answer."""
        self.events.append((label, machine.arg(0)))
        return _u32(self.case["y_answer"] if label == "get_y" else self.case["x_answer"])

    def on_send(self, machine):
        """Its ECX and the five words behind it, then the planted answer."""
        self.events.append(("send", _u32(machine.mu.reg_read(UC_X86_REG_ECX)), machine.arg(0),
                            machine.arg(1), machine.arg(2), machine.arg(3), machine.arg(4)))
        return _u32(self.case["send_answer"])


def plant(machine, spec):
    """The unit's type, id and path word, the record behind that, and a decoy at +0x10."""
    unit = spec["unit"]
    machine.w32(unit + TYPE_OFF, _u32(spec["unit_type"]))
    machine.w32(unit + ID_OFF, _u32(spec["id"]))
    machine.w32(unit + PATH_OFF, _u32(spec["path"]))
    machine.w32(unit + DECOY_OFF, _u32(spec["decoy"]))
    if spec["path"]:
        machine.w32(spec["path"] + RECORD_X_OFF, _u32(spec["record_x"]))
        machine.w32(spec["path"] + RECORD_Y_OFF, _u32(spec["record_y"]))


def direct(unit_type, bend=None):
    """Whether this function reads the pair from the record rather than asking for it."""
    if unit_type in DIRECT_TYPES:
        return True
    return unit_type > 5 and bend == "the_type_window_closes_at_another_number"


def expected_of(case, bend=None):
    """What the call leaves: its calls in order, the five words and the eight registers."""
    unit_type = _u32(case["unit_type"])
    if bend == "the_type_word_is_read_at_another_offset":
        unit_type = _u32(case["decoy_type"])
    read_from_record = direct(unit_type, bend)

    events = []
    x_answer, y_answer = _u32(case["x_answer"]), _u32(case["y_answer"])
    if bend == "the_two_path_getters_change_places":
        x_answer, y_answer = y_answer, x_answer
    if read_from_record:
        pair_x, pair_y = _u32(case["record_x"]), _u32(case["record_y"])
        if bend == "the_record_fields_change_places":
            pair_x, pair_y = pair_y, pair_x
    elif case["path"] or bend == "a_null_path_still_asks_the_getters":
        first, second = (("get_y", case["path"]), ("get_x", case["path"]))
        if bend == "the_two_path_getters_change_places":
            first, second = (("get_x", case["path"]), ("get_y", case["path"]))
        events.extend([first, second])
        pair_x, pair_y = x_answer, y_answer
    else:
        pair_x, pair_y = 0, 0
    if bend == "the_x_and_y_change_places":
        pair_x, pair_y = pair_y, pair_x

    id_word = _u32(case["decoy"]) if bend == "the_id_word_is_read_at_another_offset" else _u32(case["id"])
    type_word = unit_type
    if bend == "the_type_and_id_change_places":
        type_word, id_word = id_word, type_word
    client = _u32(case["client"]) if bend != "the_send_takes_the_unit_rather_than_the_incoming_word" \
        else _u32(case["unit"])
    events.append(("send", client, type_word, id_word, pair_x, pair_y, _u32(case["value"])))

    value = _u32(case["value"])
    if bend != "the_opcode_byte_is_not_written_over_the_value":
        value = (value & ~0xFF) | 0x15              # MOV DL,0x15 at 0x54807d leaves the rest alone
    answer = _u32(case["send_answer"]) if bend != "the_answer_of_the_send_is_not_what_returns" else ENTRY_EAX
    registers = {**KEEP, "eax": answer, "ecx": client, "edx": value,
                 "esp": ENTRY_ESP if bend == "esp_comes_back_where_it_was_found" else FINAL_ESP}
    return events, registers


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls and the eight registers."""
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    want_events, want_registers = expectation
    diffs = []
    found = [tuple(event) for event in rig.events]
    if len(found) != len(want_events):
        shown = "; ".join(str(event[0]) for event in found) or "nothing recorded"
        wanted = "; ".join(str(event[0]) for event in want_events)
        diffs.append(f"the calls are [{shown}], want [{wanted}]")
    for index, (found_event, want_event) in enumerate(zip(found, want_events)):
        if found_event != want_event:
            diffs.append(f"call {index} is {found_event!r}, want {want_event!r}")
    for name, value in want_registers.items():
        if got[name] != _u32(value):
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {_u32(value):#010x}")
    return diffs


def run(machine, case):
    """Plant the unit, then one call: what it asked and the registers after it."""
    plant(machine, case)
    try:
        machine.call(FUNC, _u32(case["value"]), ecx=_u32(case["unit"]), edx=_u32(case["client"]),
                     limit=LIMIT, regs=dict(KEEP))
    except RuntimeError as stop:
        return {"fault": str(stop)}
    got = {name: _u32(machine.mu.reg_read(register)) for name, register in REGISTERS.items()}
    got["fault"] = ""
    return got


def attempt(machine, rig, spec, bend=None):
    """Work out the model's expectation and run the real thing."""
    case = dict(spec)
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, expected_of(case, bend), got)


def mutated_check(machine, rig, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(machine, rig, spec, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "the_x_and_y_change_places": "the pair goes out with its two halves swapped",
    "the_two_path_getters_change_places": "the first getter asked answers the x word instead of the y one",
    "the_record_fields_change_places": "x and y are read from each other's offsets in that record",
    "the_type_window_closes_at_another_number": "a type above the window takes the record like 2, 4 and 5 do",
    "the_id_word_is_read_at_another_offset": "the id comes from a word of the unit past its own",
    "the_type_and_id_change_places": "the two words go out with each other's places",
    "the_send_takes_the_unit_rather_than_the_incoming_word": "the sender is handed the unit instead of EDX",
    "a_null_path_still_asks_the_getters": "a null path is asked anyway rather than answering zero",
    "the_answer_of_the_send_is_not_what_returns": "EAX comes back as it went in, whatever the sender answers",
    "the_opcode_byte_is_not_written_over_the_value": "EDX keeps the value's own low byte rather than 0x15",
    "the_type_word_is_read_at_another_offset": "the windows test another word of the unit",
    "esp_comes_back_where_it_was_found": "ESP comes back where it was found rather than past the return",
}


def make_case(machine, rng):
    """A unit with a type and an id, a path record when one is asked for, and planted answers."""
    unit_type = rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 9))
    needs_path = direct(unit_type)          # those three dereference it with no test at all
    return _case(machine, {
        "unit_type": unit_type,
        "path": machine.alloc(PATH_SIZE) if needs_path or rng.randrange(2) else 0,
        "x_answer": rng.choice((0x1111, 5, 0xABCD)), "y_answer": rng.choice((0x2222, 6, 0xDCBA)),
        "record_x": rng.choice((0x3333, 0, 7)), "record_y": rng.choice((0x4444, 1, 8)),
    })


def _case(machine, overrides):
    """One case: a fresh unit and client block plus the planted answers."""
    case = {"unit": machine.alloc(UNIT_SIZE), "client": machine.alloc(0x20),
            "decoy_type": 6, "id": 0x77, "decoy": 0x999,
            "x_answer": 0x1111, "y_answer": 0x2222, "record_x": 0x3333, "record_y": 0x4444,
            "value": 0xABCD_5678, "send_answer": 0x2A00_0007}
    case.update(overrides)
    return case


def fixed_cases(machine):
    """One case per shape worth pinning."""
    def unit(**overrides):
        block = {"path": machine.alloc(PATH_SIZE)}
        block.update(overrides)
        return _case(machine, block)

    return [
        unit(unit_type=3),                                      # a getter type; its record would give another pair
        unit(unit_type=2),                                      # types 2, 4 and 5 read the record
        unit(unit_type=7),                                      # above the window: back to the getters
        unit(unit_type=0, path=0),                              # no path at all on a getter type
        unit(unit_type=2, value=0x0000_00FF),                   # a value byte whose high half is empty
        unit(unit_type=4, id=0x1234_0000 >> 8),                 # a second direct type with a decoy beside the id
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
    fixed = fixed_cases(machine)
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(machine, rng))

    for index, case in enumerate(cases):
        try:
            diffs = attempt(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_pkt_11_send ({len(fixed)} of them fixed)")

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