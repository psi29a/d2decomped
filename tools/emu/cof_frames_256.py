# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004dbe20 (cof_frames_256) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python cof_frames_256.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004dbe20

FUN_004dbe20 asks for a unit's cel request and answers how many frames that takes, times 256. Two registers
and `RET`, no stack words and no assert on any path (`Disasm 0x4dbe20..0x4dbea0`, 2026-12-22):

* A 0x48-byte request at `[EBP-0x4c]` is zeroed by the CRT `FUN_00681ef0`, which runs for real here. The
  second argument's fields go two ways: `[EDX+4]` is saved in the request at +0x14 and, next door, ECX holds
  it while `FUN_00620100` (the frame direction, stdcall: it reads its own pushed word, the caller's ECX)
  answers a direction whose low byte becomes the request's byte at +0x40. `[EDX+0x18]` becomes the request's
  first word, its byte at
  +5 is set to 1 and the word at +0x34 cleared, all before `FUN_004db7b0` runs with that request in ECX, EDX
  zero, EAX minus one and the address of a stack local pushed.
* A zero answer from it answers 1 here, as does a zero answer from `FUN_006001f0`, which is asked for the
  same request with the words 0 and 1 (its own `RET 0xc`). Otherwise the dword at +0x30 of that request is
  shifted left by eight and that is the answer, the packing a frame count reads as elsewhere
  (unnamed-frontier.md:174; src-frontier.md:149).

Only those bytes of the request are read or written by this function; the rest keeps what the memset left.
ESI and EDI come back what they were given. ECX and EDX are not reloaded after 0x4dbe5b, so under these hooks
they read back as the request's address and zero.

One call site reaches it (`XrefsTo 0x4dbe20`, 2026-12-22): `FUN_00470390` at 0x4704ac.

The oracle plants the second argument's block, hooks the three calls — each recording its registers, the
words pushed and a snapshot of the request when it is handed one — and leaves the memset as game.exe wrote
it, so what the request holds before `FUN_004db7b0` runs is measured rather than assumed. The frame count at
+0x30 is planted by that hook, since both of this function's callees are hooked here. Five fixed cases cover
a request that goes through, each of the two calls answering zero, a different pair of fields and an answer
whose low byte is what counts; random cases re-roll them. Twelve bends of `--mutation-check` each move one
decision: `the_request_starts_at_another_offset`,
`the_unit_field_of_the_request_comes_from_another_offset`, `the_request_byte_at_one_is_not_set`,
`the_saved_first_field_goes_to_another_offset`, `the_answer_of_the_object_call_is_not_stored`,
`a_zero_answer_from_the_request_still_gates`, `a_zero_answer_from_the_gate_still_counts`,
`the_frame_count_word_is_read_at_another_offset`, `the_answer_is_shifted_by_another_amount`,
`the_failure_answers_zero_rather_than_one`, `the_last_word_of_the_gate_is_another_number` and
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
FUNC = 0x4DBE20

MEMSET = 0x681EF0               # the CRT one; left as game.exe wrote it, so the request really is zeroed
OBJECT_CALL = 0x620100          # ECX the saved field, the caller's first argument pushed: its byte answers
REQUEST = 0x4DB7B0              # cof_build_params on the request (names.tsv), one stack word
GATE = 0x6001F0                 # asked for the same request with the words 0 and 1

MASK = 0xFFFFFFFF
LIMIT = 400
REQUEST_SIZE = 0x48             # what the memset clears, and all this function reads or writes
UNIT_FIELD_OFF = 0x18           # the second argument's field that becomes the request's first word
SAVED_FIELD_OFF = 0x04          # where that field sits in the caller's block, `[ESI+4]`
SAVED_SLOT_OFF = 0x14           # where it lands in the request, `[EBP-0x38]`, and is passed on
ANSWER_BYTE_OFF = 0x40          # where the object call's low byte lands, `[EBP-0xc]`
ZEROED_WORD_OFF = 0x34          # the word cleared before the request call
FRAME_COUNT_OFF = 0x30          # the word its answer shifts, when both calls go through

REQUEST_OFF = 0x4C                             # where that request sits below EBP, and 0x48 is what is cleared

BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # machine.call's stack base
ENTRY_ESP = BASE - 4                           # this function takes no stack words
FINAL_ESP = BASE
FRAME = ENTRY_ESP - 4                          # EBP after its PUSH EBP; the request hangs below it
BYTE_AT_FIVE_OFF = 5                           # the byte set to 1, `[EBP-0x47]`

KEEP = {"ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP, "esp": UC_X86_REG_ESP}


def _u32(value):
    return value & MASK


class Rig:
    """Hooks the three calls; the memset stays game.exe's, so the request starts truly zeroed."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(OBJECT_CALL, self.on_object_call, 1)
        machine.hook(REQUEST, self.on_request, 1)
        machine.hook(GATE, self.on_gate, 1 + 2)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_object_call(self, machine):
        """The call on the saved field: what it was given in ECX and pushed, then its planted answer."""
        self.events.append(("object", _u32(machine.mu.reg_read(UC_X86_REG_ECX)), machine.arg(0)))
        return _u32(self.case["object_answer"])

    def on_request(self, machine):
        """cof_build_params: the request as it stands, EDX and EAX and the word pushed with it."""
        request = _u32(machine.mu.reg_read(UC_X86_REG_ECX))
        self.events.append(("request", request, _u32(machine.mu.reg_read(UC_X86_REG_EDX)),
                            _u32(machine.mu.reg_read(UC_X86_REG_EAX)), machine.arg(0),
                            bytes(self.machine.read(request, REQUEST_SIZE))))
        address = request + FRAME_COUNT_OFF
        self.machine.w32(address, _u32(self.case["frame_count"]))
        return _u32(self.case["request_answer"])

    def on_gate(self, machine):
        """The gate: the request it is asked for and the two words behind it, then its answer."""
        self.events.append(("gate", _u32(machine.arg(0)), machine.arg(1), machine.arg(2)))
        return _u32(self.case["gate_answer"])


def request_bytes(case, bend=None):
    """The request as `FUN_004db7b0` is handed it: zeroed, with those few bytes set."""
    block = bytearray(REQUEST_SIZE)
    unit_field = _u32(case["unit_field"]) if bend != "the_unit_field_of_the_request_comes_from_another_offset" \
        else _u32(case["saved_field"])
    saved_field = _u32(case["saved_field"])
    answer_byte = _u32(case["object_answer"]) & 0xFF

    def put(offset, value, size):
        block[offset:offset + size] = (value & ((1 << (8 * size)) - 1)).to_bytes(size, "little")

    if bend != "the_unit_field_of_the_request_comes_from_another_offset":
        put(0, unit_field, 4)
    slot = SAVED_SLOT_OFF if bend != "the_saved_first_field_goes_to_another_offset" else SAVED_SLOT_OFF + 4
    put(slot, saved_field, 4)
    if bend != "the_request_byte_at_one_is_not_set":
        put(BYTE_AT_FIVE_OFF, 1, 1)
    if bend != "the_answer_of_the_object_call_is_not_stored":
        put(ANSWER_BYTE_OFF, answer_byte, 1)
    put(ZEROED_WORD_OFF, 0, 4)
    return bytes(block)


def expected_of(case, bend=None):
    """What the call leaves: its calls in order and the eight registers after it."""
    unit = _u32(case["unit"])
    request = (FRAME - REQUEST_OFF if bend != "the_request_starts_at_another_offset"
               else FRAME - REQUEST_OFF + 4)
    local = request + REQUEST_SIZE
    events = [("object", _u32(case["saved_field"]), unit),
                ("request", request, 0, MASK, local, request_bytes(case, bend))]

    gates_on = _u32(case["request_answer"]) != 0 or bend == "a_zero_answer_from_the_request_still_gates"
    if gates_on:
        last_word = 1 if bend != "the_last_word_of_the_gate_is_another_number" else 0
        events.append(("gate", request, 0, last_word))

    # the hook plants the count at +0x30; reading the cleared word instead counts nothing
    read_off = FRAME_COUNT_OFF if bend != "the_frame_count_word_is_read_at_another_offset" else ZEROED_WORD_OFF
    planted = _u32(case["frame_count"]) if read_off == FRAME_COUNT_OFF else 0
    read_counts = _u32(case["request_answer"]) != 0 or bend == "a_zero_answer_from_the_request_still_gates"
    gate_counts = _u32(case["gate_answer"]) != 0 or bend == "a_zero_answer_from_the_gate_still_counts"
    if read_counts and gate_counts:
        shift = 9 if bend == "the_answer_is_shifted_by_another_amount" else 8
        answer = (planted << shift) & MASK
    else:
        answer = 0 if bend == "the_failure_answers_zero_rather_than_one" else 1

    registers = {"eax": _u32(answer), "ecx": request, "edx": 0, **KEEP,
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
        shown = "; ".join(f"{event[0]}" for event in found) or "nothing recorded"
        wanted = "; ".join(event[0] for event in want_events)
        diffs.append(f"the calls are [{shown}], want [{wanted}]")
    for index, (found_event, want_event) in enumerate(zip(found, want_events)):
        if found_event != want_event:
            diffs.append(f"call {index} is {found_event!r}, want {want_event!r}")
    for name, value in want_registers.items():
        if got[name] != _u32(value):
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {_u32(value):#010x}")
    return diffs


def run(machine, case):
    """One request; what it called and the registers after it."""
    try:
        machine.call(FUNC, ecx=case["unit"], edx=case["fields"], limit=LIMIT, regs=dict(KEEP))
    except RuntimeError as stop:
        return {"fault": str(stop)}
    got = {name: _u32(machine.mu.reg_read(register)) for name, register in REGISTERS.items()}
    got.update({"fault": ""})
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
    "the_request_starts_at_another_offset": "the request block starts four bytes further up the frame",
    "the_unit_field_of_the_request_comes_from_another_offset": "the saved field goes into the request's first word",
    "the_request_byte_at_one_is_not_set": "the byte five into the request is left at zero",
    "the_saved_first_field_goes_to_another_offset": "the saved field lands five bytes past where it does",
    "the_answer_of_the_object_call_is_not_stored": "that call's low byte never reaches the request",
    "a_zero_answer_from_the_request_still_gates": "a request that answers zero is gated anyway",
    "a_zero_answer_from_the_gate_still_counts": "a gate that answers zero still counts frames",
    "the_frame_count_word_is_read_at_another_offset": "the count is read from the word cleared before it",
    "the_answer_is_shifted_by_another_amount": "the count is shifted by nine rather than eight",
    "the_failure_answers_zero_rather_than_one": "a path that counts nothing answers 0",
    "the_last_word_of_the_gate_is_another_number": "the gate is asked with 0 rather than 1 as its last word",
    "esp_comes_back_where_it_was_found": "ESP comes back where it was found rather than past the return",
}


def make_case(machine, rng):
    """A unit, a block of fields holding the two words this function reads, and the three answers."""
    fields = machine.alloc(0x40)
    saved_field = rng.choice((0x1234_5678, 0, 0xABCD))
    unit_field = rng.choice((0xDEAD_BEEF, 1, 0x5A5A))
    machine.w32(fields + SAVED_FIELD_OFF, _u32(saved_field))
    machine.w32(fields + UNIT_FIELD_OFF, _u32(unit_field))
    return {"unit": machine.alloc(0x40), "fields": fields,
            "saved_field": saved_field, "unit_field": unit_field,
            "object_answer": rng.choice((0, 1, 0x100, 0xFF00, 0xAABB_CCDD)),
            "request_answer": rng.choice((0, 1, 2, 0x33)),
            "gate_answer": rng.choice((0, 1, 0x77)),
            "frame_count": rng.choice((0, 1, 7, 0xFFFF))}


def fixed_cases(machine):
    """One case per shape worth pinning."""
    def block(seed, **overrides):
        fields = machine.alloc(0x40)
        machine.w32(fields + SAVED_FIELD_OFF, _u32(overrides.get("saved_field", 0x1234_5678)))
        machine.w32(fields + UNIT_FIELD_OFF, _u32(overrides.get("unit_field", 0xDEAD_BEEF)))
        case = {"unit": machine.alloc(0x40), "fields": fields,
                "saved_field": overrides.get("saved_field", 0x1234_5678),
                "unit_field": overrides.get("unit_field", 0xDEAD_BEEF),
                "object_answer": 0xAABB_CCDD, "request_answer": 1, "gate_answer": 3, "frame_count": 9}
        case.update({key: value for key, value in overrides.items() if key not in ("saved_field",
                                                                                   "unit_field")})
        return case

    return [
        block(0),                                                        # both calls go through
        block(1, request_answer=0),                                      # the request answers nothing
        block(2, gate_answer=0),                                         # and neither does the gate
        block(3, saved_field=0, unit_field=0),                           # both fields of that block zeroed
        block(4, object_answer=0x1_0000_00FF),                           # an answer whose only low byte counts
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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} cof_frames_256 ({len(fixed)} of them fixed)")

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