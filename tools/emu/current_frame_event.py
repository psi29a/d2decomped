# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005cdd30 (current_frame_event) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python current_frame_event.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005cdd30

FUN_005cdd30 takes one unit pointer in ECX and ends in a plain `ret`. It asks
FUN_006633b0 whether the unit runs an animation sequence. Without one it
reads the frame index at unit +0x44 (>> 8) and the length at +0x48 (>> 8),
refuses when the unsigned length exceeds the record count at [unit+0x50]+8 or
when index + 1 >= the length, and otherwise examines the single byte at
record +0x10 + index — the loop after that load never reloads it, so later
frames are never looked at (skills-frontier.md). With a sequence it takes the
length word from FUN_006633d0 (>> 8), refuses when unit +0x38's frame index
plus one reaches that length, then asks FUN_006634c0(sequence, index << 8,
&out) about the same start frame until it answers non-zero or the loop count
expires; every question repeats the unchanged offset.

The oracle plants a unit and an animation record in guest memory and hooks
the three helpers as scripted black boxes: the sequence query returns a
planted word, the length query a planted word, and the frame-event helper
writes the next scripted answer to its output slot, logging every call with
its base and offset. Each case diffs the return value, the ordered call log
and the untouched unit bytes against an independent model. `--mutation-check`
plants one defect at a time in the model; every mutant must be caught by a
fixed case. No MPQs are read.
"""
import argparse
import hashlib
import os
import random
import struct
from dataclasses import dataclass
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5CDD30
SEQ_QUERY_F = 0x6633B0         # returns the unit's sequence word, 0 without one
LENGTH_QUERY_F = 0x6633D0      # returns the sequence length word (rows << 8)
FRAME_EVENT_F = 0x6634C0       # (sequence, frame << 8, &out), ret 0xc

M32 = 0xFFFFFFFF
TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call places its words just below here
RECORD_BYTES = 64                          # byte area planted at record +0x10


class CaseFailure(Exception):
    pass


@dataclass
class Case:
    has_sequence: bool         # the sequence query answers non-zero
    seq_word: int              # what it returns when there is one (the base pointer)
    length_word: int           # the length query's answer, used on the sequence path
    pos_word: int              # unit +0x38: the current frame word (sequence path)
    index_word: int            # unit +0x44: the frame index word (data path)
    limit_word: int            # unit +0x48: the length word (data path)
    record_count: int          # the dword at record +8
    record_bytes: tuple        # the bytes at record +0x10 (index space, zeros past them)
    events: tuple              # the frame-event helper's answers, one per question

    seq_base: int = 0          # filled in by prepare()
    record: int = 0
    unit: int = 0


def sar8(word):
    """`SAR Eax, 8` of a memory word: an arithmetic shift, kept signed."""
    return (struct.unpack("<i", struct.pack("<I", word & M32))[0]) >> 8


def simulate(case, mutation=None):
    """Expected (return value, ordered log) from the case description alone.
    Log entries: ("seq_query", unit), ("length_query", unit),
    ("frame_event", base, offset)."""
    log = [("seq_query", case.unit)]
    data_path = not case.has_sequence
    if mutation == "the_sequence_query_is_ignored":
        data_path = True
    if data_path:
        limit = sar8(case.limit_word)
        count = case.record_count
        index = sar8(case.index_word)
        if mutation == "the_fields_are_swapped":
            limit, index = sar8(case.index_word), sar8(case.limit_word)
        if (limit & M32) > count:
            return 0, tuple(log)
        gate = index < limit - 1 if mutation != "the_gate_allows_the_last_frame" else index < limit
        if not gate:
            return 0, tuple(log)
        byte_at = case.record_bytes[index] if 0 <= index < len(case.record_bytes) else 0
        result = byte_at if mutation != "the_current_byte_is_never_examined" else 0
        return result, tuple(log)

    log.append(("length_query", case.unit))
    total = sar8(case.length_word)
    position = sar8(case.pos_word)
    reached = position + 1 >= total if mutation != "the_gate_is_off_by_one" else position + 1 > total
    if reached:
        return 0, tuple(log)
    offset = (position << 8) & M32 if mutation != "the_shift_is_dropped" else case.pos_word & M32
    questions = total - position - 1
    result = 0
    for question in range(max(questions, 1)):
        answer = case.events[question] if question < len(case.events) else (case.events[-1] if case.events else 0)
        log.append(("frame_event", case.seq_base, offset))
        if mutation == "the_loop_stops_after_the_first_query":
            result = answer
            break
        if answer != 0:
            result = answer
            break
        if mutation == "the_zero_answer_is_returned":
            break
    return result, tuple(log)


class Rig:
    """Hooks the three helpers and scripts what they answer."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.sequence_word = 0
        self.length_word = 0
        self.events = ()
        self.questions = 0
        machine.hook(SEQ_QUERY_F, self.seq_query, 1)      # the caller's PUSH is popped by ret 4
        machine.hook(LENGTH_QUERY_F, self.length_query, 1)
        machine.hook(FRAME_EVENT_F, self.frame_event, 3)  # its own ret 0xc pops them

    def seq_query(self, e):
        self.log.append(("seq_query", e.arg(0)))
        return self.sequence_word

    def length_query(self, e):
        self.log.append(("length_query", e.arg(0)))
        return self.length_word

    def frame_event(self, e):
        base, offset, out = e.arg(0), e.arg(1), e.arg(2)
        answer = self.events[self.questions] if self.questions < len(self.events) else (self.events[-1] if self.events else 0)
        self.questions += 1
        e.w32(out, answer & M32)
        self.log.append(("frame_event", base, offset))
        return 0


def prepare(machine, case):
    """Plant the unit and the animation record; fill in seq_base, record, unit."""
    case.seq_base = machine.alloc(0x20)
    record = bytearray(RECORD_BYTES + 0x14)
    struct.pack_into("<I", record, 8, case.record_count & M32)
    for index, byte_at in enumerate(case.record_bytes):
        record[0x10 + index] = byte_at
    case.record = machine.put(record)
    unit = bytearray(0x60)
    struct.pack_into("<I", unit, 0x30, case.seq_base)
    struct.pack_into("<I", unit, 0x38, case.pos_word & M32)
    struct.pack_into("<I", unit, 0x44, case.index_word & M32)
    struct.pack_into("<I", unit, 0x48, case.limit_word & M32)
    struct.pack_into("<I", unit, 0x50, case.record)
    case.unit = machine.put(unit)
    return case


def run_case(machine, rig, case, mutation=None):
    before = bytes(machine.read(case.unit, 0x60))
    want_result, want_log = simulate(case, mutation)

    rig.log.clear()
    rig.questions = 0
    rig.sequence_word = case.seq_base if case.has_sequence else 0
    rig.length_word = case.length_word & M32
    rig.events = tuple(case.events)

    eax = machine.call(ADDR, ecx=case.unit, limit=100_000)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != TOP:                                   # no stack words: a plain ret leaves them all
        raise CaseFailure(f"stack after return: ESP = {esp:#x}, want {TOP:#x}")

    if rig.log != list(want_log):
        raise CaseFailure(f"log differs:\n  got  {rig.log}\n  want {want_log}")
    if eax != (want_result & M32):
        raise CaseFailure(f"EAX = {eax:#x}, want {want_result & M32:#x}")
    after = bytes(machine.read(case.unit, 0x60))
    if after != before:
        raise CaseFailure("the unit was written to")


MUTATIONS = [
    "the_current_byte_is_never_examined",
    "the_gate_allows_the_last_frame",
    "the_fields_are_swapped",
    "the_shift_is_dropped",
    "the_gate_is_off_by_one",
    "the_loop_stops_after_the_first_query",
    "the_zero_answer_is_returned",
    "the_sequence_query_is_ignored",
]


def fixed_cases():
    return [
        # The data path with a non-zero byte at the index: it is returned.
        Case(False, 0, 0, 0, 0 << 8, 3 << 8, 4, tuple([9] + [0] * (RECORD_BYTES - 1)), ()),
        # index + 1 == limit: the non-zero byte at the index exists but is never examined.
        Case(False, 0, 0, 0, 1 << 8, 2 << 8, 4, tuple([0, 7] + [0] * (RECORD_BYTES - 2)), ()),
        # Swapping the two words changes which gate runs and what comes back.
        Case(False, 0, 0, 0, 0 << 8, 5 << 8, 4, tuple([6, 0] + [0] * (RECORD_BYTES - 2)), ()),
        # The sequence path with a noisy position word: the offset keeps its shift.
        Case(True, 0x1234_0000, 4 << 8, (2 << 8) | 0xAB, 0, 0, 4, tuple([0] * RECORD_BYTES), (7,)),
        # All answers zero: every remaining frame is asked about, then 0.
        Case(True, 0x1234_0000, 5 << 8, 0, 0, 0, 4, tuple([0] * RECORD_BYTES), (0, 0, 0)),
        # The position reaches the length: no question is asked at all.
        Case(True, 0x1234_0000, 3 << 8, 2 << 8, 0, 0, 4, tuple([0] * RECORD_BYTES), (5,)),
        # A zero answer first, a non-zero one second: the loop continues.
        Case(True, 0x1234_0000, 6 << 8, 0, 0, 0, 4, tuple([0] * RECORD_BYTES), (0, 7)),
        # Both paths carry data; the sequence result wins.
        Case(True, 0x1234_0000, 4 << 8, 0, 0 << 8, 3 << 8, 4, tuple([9] + [0] * (RECORD_BYTES - 1)), (7,)),
    ]


def random_case(rng):
    has_sequence = rng.random() < 0.5
    record_bytes = tuple(rng.choice([0, 0, 3, 9, 255]) for _ in range(RECORD_BYTES))
    events = tuple(rng.choice([0, 0, 1, 7, 255]) for _ in range(rng.randrange(0, 4)))
    return Case(
        has_sequence,
        0x1234_0000 if has_sequence else 0,
        rng.randrange(0, 8) << 8,
        (rng.randrange(0, 6) << 8) | rng.choice([0, 0xAB]),
        rng.randrange(0, 6) << 8,
        rng.randrange(0, 8) << 8,
        rng.randrange(0, 12),
        record_bytes,
        events,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261227)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    specs = [prepare(machine, case) for case in fixed_cases()]
    rng = random.Random(args.seed)
    for _ in range(max(0, args.count - len(specs))):
        specs.append(prepare(machine, random_case(rng)))

    failures = 0
    for index, case in enumerate(specs):
        try:
            run_case(machine, rig, case)
        except (CaseFailure, RuntimeError) as error:
            failures += 1
            print(f"case {index} seq={case.has_sequence}: FAIL: {error}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"ok: {len(specs)} cases for FUN_5cdd30 (current_frame_event)")

    if args.mutation_check:
        fixed_count = len(fixed_cases())
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, case in enumerate(specs):
                try:
                    run_case(machine, rig, case, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= fixed_count:
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"caught {mutation} at case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"ok: {len(MUTATIONS)} mutations caught")


if __name__ == "__main__":
    main()