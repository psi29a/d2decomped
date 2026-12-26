# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00445020 (the game list request) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python chatdlg_game_list_request.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00445020

FUN_00445020 asks for the Battle.net game list again. No argument, plain `RET`, no assert
(`Disasm 0x445020..0x4450a0`, 2026-12-22):

* It takes `[0x77bbd8]` as a record, sets the screen state at `[0x77bbe4]` to 3 and the count at `[0x798ccc]`
  to zero, whichever way it goes. A record whose byte `+0x35e` is 2 sends MCP 0x05: a 0x18-byte filter of six
  zeroed dwords on the stack — its `+0x14` OR'd with 0x800 when record `+0x1ef` has bit 2 — handed to
  `FUN_0044a590` in ECX, with the next request id in EDX. That id is `[0x70cd60]` plus one, looping while it
  comes out zero, so a record of 0xffff asks under 1; it is stored back there and its low word kept at
  `[0x77bbdc]`, which leaves the word beside it alone; nothing else of that block is written, so whatever the
  stack already held would show. Any other byte goes to `FUN_00444e70` instead, with no words behind it, and
  that answer is what returns.
* EAX comes back as the callee's answer with its high half and the new id's low half on one path — `MOV
  AX,[0x70cd60]` at 0x445085 covers only what the hook left in EAX — and as the list call's answer on the
  other; ECX holds the filter or the record, and EDX keeps its own high half around the id (`MOV DX` and
  `ADD DX` at 0x445068..0x445070 touch a word only).

Two call sites reach it (`XrefsTo 0x445020`, 2026-12-22): `FUN_00441500` at 0x4418c4, the chat loop's own
fifteen-second refresh (chatdlg.md "The game list").

The oracle plants the record and both id globals plus a residue pattern over the stack block, hooks the two
callees and reads the filter as it stands at the call. Six fixed cases cover MCP without the hardcore word,
MCP with it, the list path, an id that wraps past 0xffff, an id of zero and a record bit beside the hardcore
one. Twelve bends of `--mutation-check` each move one decision: `the_hardcore_word_is_set_without_the_test`,
`the_hardcore_bit_is_another_one`, `the_hardcore_word_goes_to_another_offset`,
`the_filter_block_is_not_zeroed`, `the_request_id_does_not_skip_zero`, `the_request_id_is_not_stored_back`,
`the_kept_id_overwrites_the_word_beside_it`, `the_state_of_the_screen_is_another_number`,
`the_count_is_not_zeroed`, `the_record_byte_test_takes_another_value`,
`the_request_id_does_not_go_in_edx` and `esp_comes_back_where_it_was_found`.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x445020

RECORD_GLOBAL = 0x77BBD8        # the frontend record both tests read
STATE_GLOBAL = 0x77BBE4         # the screen state, set to 3
COUNT_GLOBAL = 0x798CCC         # the game count, zeroed
REQUEST_ID = 0x70CD60           # the last MCP request id, a word
KEPT_ID = 0x77BBDC              # and its low word, kept after the call

MCP = 0x44A590                  # MCP 0x05: ECX the filter block, EDX the id (chatdlg.md)
LIST_CALL = 0x444E70            # GETADVLISTEX, no words behind it here

RECORD_MODE_OFF = 0x35E         # the byte that chooses between them
RECORD_FLAGS_OFF = 0x1EF        # bit 2 of which sets the hardcore word
HARDCORE_BIT = 0x4
HARDCORE_WORD_OFF = 0x14        # in the filter block, and what it is OR'd with
HARDCORE_WORD = 0x800
FILTER_SIZE = 0x18              # six dwords (SUB ESP,0x18 at 0x44502b)

MASK = 0xFFFF                   # the request id is a word
LIMIT = 400

BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # machine.call's stack base
ENTRY_ESP = BASE - 4                           # no stack words, plus its own return marker
FINAL_ESP = BASE
BLOCK_BOTTOM = BASE - 8 - FILTER_SIZE          # where that filter block sits once EBP is set

RESIDUE = 0xDEADBEEF
STATE_BEFORE = 0x5A
COUNT_BEFORE = 0xC0DE
ENTRY_EAX = 0xC0FFEE01
ENTRY_EDX = 0x5A5A_1234
KEEP = {"eax": ENTRY_EAX, "ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP, "esp": UC_X86_REG_ESP}


def _u32(value):
    return value & 0xFFFFFFFF


class Rig:
    """Hooks both callees and records what each is handed."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(MCP, self.on_mcp, 0)
        machine.hook(LIST_CALL, self.on_list, 0)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_mcp(self, machine):
        """The filter as it stands and the id in EDX, then a planted answer."""
        block = _u32(machine.mu.reg_read(UC_X86_REG_ECX))
        self.events.append(("mcp", block, bytes(self.machine.read(block, FILTER_SIZE)),
                            _u32(machine.mu.reg_read(UC_X86_REG_EDX))))
        return _u32(self.case["answer"])

    def on_list(self, machine):
        """Nothing behind it here; just its planted answer."""
        self.events.append(("list",))
        return _u32(self.case["answer"])


def plant(machine, spec):
    """The record and its two bytes, both id globals, the state and count, and stack residue."""
    record = spec["record"]
    machine.w32(RECORD_GLOBAL, _u32(record))
    machine.mu.mem_write(record + RECORD_MODE_OFF, struct.pack("<B", spec["mode"]))
    machine.mu.mem_write(record + RECORD_FLAGS_OFF, struct.pack("<B", spec["flags"]))
    machine.w32(STATE_GLOBAL, STATE_BEFORE)
    machine.w32(COUNT_GLOBAL, COUNT_BEFORE)
    for address in range(BLOCK_BOTTOM, BASE - 4, 4):
        machine.w32(address, RESIDUE)
    machine.mu.mem_write(REQUEST_ID, struct.pack("<H", _u32(spec["id"]) & MASK))
    machine.w32(KEPT_ID, _u32(spec["kept"]))                 # a word of its own and the one beside it


def expected_of(case, bend=None):
    """What the call leaves: its one callee, the globals and the eight registers."""
    mcp_path = (_u32(case["mode"]) == 2) if bend != "the_record_byte_test_takes_another_value" \
        else _u32(case["mode"]) == 3
    id_word = (_u32(case["id"]) + 1) & MASK
    if mcp_path:
        if id_word == 0 and bend != "the_request_id_does_not_skip_zero":
            id_word = 1                                     # ADD DX,1 / JZ back at 0x445068..0x445074
        block = bytearray(FILTER_SIZE)
        for offset in range(0, FILTER_SIZE, 4):             # what the stack already held there
            struct.pack_into("<I", block, offset, RESIDUE)
        if bend != "the_filter_block_is_not_zeroed":
            block = bytearray(FILTER_SIZE)
        flags = _u32(case["flags"])
        if bend == "the_hardcore_bit_is_another_one":
            sets_word = bool(flags & 0x8)
        elif bend == "the_hardcore_word_is_set_without_the_test":
            sets_word = True
        else:
            sets_word = bool(flags & HARDCORE_BIT)
        if sets_word:
            offset = HARDCORE_WORD_OFF - 4 if bend == "the_hardcore_word_goes_to_another_offset" \
                else HARDCORE_WORD_OFF
            struct.pack_into("<I", block, offset, HARDCORE_WORD)

        stored_id = _u32(case["id"]) & MASK if bend == "the_request_id_is_not_stored_back" else id_word
        kept_word = (stored_id << 16 | stored_id) if bend == "the_kept_id_overwrites_the_word_beside_it" \
            else (_u32(case["kept"]) & 0xFFFF_0000) | stored_id
        # MOV DX,[0x70cd60] and ADD DX leave EDX's high half alone (0x445068), and the callee's answer's high
        # half survives MOV AX,[0x70cd60] (0x445085)
        id_in_edx = ENTRY_EDX if bend == "the_request_id_does_not_go_in_edx" \
            else (ENTRY_EDX & 0xFFFF_0000) | id_word
        events = [("mcp", BLOCK_BOTTOM, bytes(block), id_in_edx)]
        want_globals = {"state": 4 if bend == "the_state_of_the_screen_is_another_number" else 3,
                        "count": COUNT_BEFORE if bend == "the_count_is_not_zeroed" else 0,
                        "request_id": stored_id, "kept_id": kept_word}
        eax = (_u32(case["answer"]) & 0xFFFF_0000) | id_word
        ecx, edx = BLOCK_BOTTOM, id_in_edx
    else:
        events = [("list",)]
        want_globals = {"state": 4 if bend == "the_state_of_the_screen_is_another_number" else 3,
                        "count": COUNT_BEFORE if bend == "the_count_is_not_zeroed" else 0,
                        "request_id": _u32(case["id"]) & MASK, "kept_id": _u32(case["kept"])}
        eax = _u32(case["answer"])
        ecx, edx = _u32(case["record"]), ENTRY_EDX

    registers = {**KEEP, "eax": eax, "ecx": ecx, "edx": edx,
                 "esp": ENTRY_ESP if bend == "esp_comes_back_where_it_was_found" else FINAL_ESP}
    return events, want_globals, registers


def globals_after(machine):
    """The four globals this function writes; the kept one is read as a dword, so its neighbour shows."""
    return {"state": machine.r32(STATE_GLOBAL), "count": machine.r32(COUNT_GLOBAL),
            "request_id": machine.r16(REQUEST_ID), "kept_id": machine.r32(KEPT_ID)}


def compare(case, rig, expectation, got):
    """Every observable that differs: its callee, the globals and the eight registers."""
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    want_events, want_globals, want_registers = expectation
    diffs = []
    found = [tuple(event) for event in rig.events]
    if len(found) != len(want_events):
        shown = "; ".join(str(event[0]) for event in found) or "nothing recorded"
        wanted = "; ".join(str(event[0]) for event in want_events)
        diffs.append(f"the calls are [{shown}], want [{wanted}]")
    for index, (found_event, want_event) in enumerate(zip(found, want_events)):
        if found_event != want_event:
            diffs.append(f"call {index} is {found_event!r}, want {want_event!r}")
    for name, value in want_globals.items():
        if got["globals"][name] != _u32(value):
            diffs.append(f"{name} reads back {got['globals'][name]:#010x}, want {_u32(value):#010x}")
    for name, value in want_registers.items():
        if got[name] != _u32(value):
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {_u32(value):#010x}")
    return diffs


def run(machine, case):
    """Plant the case, then one call: what it asked and the globals after it."""
    plant(machine, case)
    try:
        machine.call(FUNC, ecx=0x0F0F_0F0F, edx=ENTRY_EDX, limit=LIMIT, regs=dict(KEEP))
    except RuntimeError as stop:
        return {"fault": str(stop)}
    got = {name: _u32(machine.mu.reg_read(register)) for name, register in REGISTERS.items()}
    got["globals"] = globals_after(machine)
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
    "the_hardcore_word_is_set_without_the_test": "that word is 0x800 whatever record `+0x1ef` holds",
    "the_hardcore_bit_is_another_one": "a bit beside the hardcore one decides it",
    "the_hardcore_word_goes_to_another_offset": "the word sits a dword earlier in the filter",
    "the_filter_block_is_not_zeroed": "the filter keeps what the stack already held",
    "the_request_id_does_not_skip_zero": "an id that comes out zero is used rather than asked for again",
    "the_request_id_is_not_stored_back": "the global keeps the id it was read with",
    "the_kept_id_overwrites_the_word_beside_it": "the kept word is written wider than itself",
    "the_state_of_the_screen_is_another_number": "the state goes to 4 rather than 3",
    "the_count_is_not_zeroed": "the game count keeps what it was",
    "the_record_byte_test_takes_another_value": "another value of record `+0x35e` sends MCP",
    "the_request_id_does_not_go_in_edx": "the id reaches the callee only through its global",
    "esp_comes_back_where_it_was_found": "ESP comes back where it was found rather than past the return",
}


def make_case(machine, rng):
    """A record with either byte value and an id that may wrap."""
    return {"record": machine.alloc(0x380), "mode": rng.choice((0, 1, 2, 3)),
            "flags": rng.choice((0, 0x4, 0x8, 0xC)), "id": rng.choice((0, 7, 0xFFFE, 0xFFFF)),
            "kept": rng.choice((0, 0x1234, 0xABCD)), "answer": rng.choice((0, 1, 0x1234_5678))}


def fixed_cases(machine):
    """One case per shape worth pinning."""
    def record(**overrides):
        case = {"record": machine.alloc(0x380), "mode": 2, "flags": 0, "id": 7, "kept": 0x1234,
                "answer": 0x1234_5678}
        case.update(overrides)
        return case

    return [
        record(),                                                   # MCP without the hardcore word
        record(flags=HARDCORE_BIT),                                 # and with it
        record(mode=3, flags=HARDCORE_BIT),                         # the list path instead
        record(id=0xFFFF),                                          # an id that wraps past 0xffff
        record(id=0),                                               # an id of zero
        record(flags=0x8),                                          # a bit beside the hardcore one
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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (chatdlg's game list request, {len(fixed)} fixed)")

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