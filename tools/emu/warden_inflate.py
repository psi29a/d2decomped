# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c79c0 (warden_inflate) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python warden_inflate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c79c0

`FUN_006c79c0` (its last instruction a `RET 0x8` at `0x6c7a52`; the gap map
lists it as 149 bytes) builds a zlib stream
on its own frame and runs one inflate over it. Its inputs are the compressed
bytes' pointer on the stack, their length in the second stack word, the output
buffer in ECX and the address of the caller's size cell in EDX; from
`Disasm.java 0x6c79c0..0x6c7a52` on 2026-12-22:

    006c79cf  a frame of 0x38 bytes, which is a z_stream (zlib.md: "Sizes"):
              +0x00 the first stack word, +0x04 the second, +0x0c ECX and
              +0x10 the dword at *EDX; +0x20 and +0x24 cleared. The rest of
              the frame keeps what the stack held
    006c79da  PUSH 0x38, EDX = 0x6d3870 (the version string), ECX = that frame
              and FUN_00429a10 (`inflateInit_`, RET 4). A nonzero answer comes
              straight back out through the epilogue
    006c79ff  otherwise EDX = EAX + 4 — the init's own 0 plus four, so flush 4,
              Z_FINISH — and FUN_00429bb0 (`inflate`) runs on that frame
    006c7a0a  its answer 1 (Z_STREAM_END) writes the stream's +0x14 into *EDX
              and then calls FUN_0042b170 (`inflateEnd`); the function's own
              answer is what that call gives back
    006c7a11  any other answer runs `inflateEnd` too, and comes back as 2
              (Z_NEED_DICT), or as -5 with +0x04 zero, wrapped to -3; otherwise
              it comes back as it stands

Its one caller is `FUN_0047fc70`, the Warden module loader at `0x47fdbd`: it
pushes a pointer into the data at `+4` and its length minus 4, puts the output
buffer in ECX and a stack cell's address in EDX, then treats 0 as success.
zlib.md:52 lists this function among zlib's users; SCOMP.CPP's own unpacker at
`0x41e2dc` derives the same flush value from an init answer of 0.

## The oracle

The rig owns the caller's size cell and hooks the three callees, recording the
whole 0x38-byte stream at each one: what `inflateInit_` is handed (its version
pointer and stack word included), what `inflate` sees with its flush value, and
what `inflateEnd` finds after the inflate answer. The frame's untouched fields
start zeroed before each run, so a field this function does not write shows.

The observables are those three snapshots, the size cell afterwards and the
answer in EAX. Nine fixed cases cover a stream end with room in the cell, one
with no input left, Z_NEED_DICT, a buffer error both with and without input, an
incomplete answer, a data error, and an init that fails at each of its two
checks; random cases draw answers across zlib's codes. `--mutation-check` plants
twelve model defects and requires a run to catch one:
`the_first_stack_word_lands_in_the_length_field`,
`the_available_out_field_gets_nothing`, `the_stream_size_handed_the_init_is_another_number`,
`the_version_pointer_goes_to_another_address`, `the_flush_value_is_another_number`,
`the_stream_end_is_not_a_success`, `the_produced_size_is_not_written_back`,
`another_field_holds_the_produced_size`, `the_end_call_is_not_made_on_success`,
`the_streams_own_answer_comes_back_instead_of_the_end_calls`,
`the_needs_dict_answer_is_passed_through` and
`the_input_length_tested_is_another_field`.

Run it with `cd tools/emu && ./.venv/bin/python warden_inflate.py --exe
/path/to/game.exe [--count N] [--mutation-check]`. The d2d side is not compared
here: d2d has no Warden client (unnamed-frontier.md).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6C79C0
NAME = "warden_inflate"

INFLATE_INIT = 0x429A10       # inflateInit_(strm, version, stream_size): RET 4
INFLATE = 0x429BB0            # inflate(strm, flush), no stack words
INFLATE_END = 0x42B170        # inflateEnd(strm), no stack words

STREAM_BYTES = 0x38           # a z_stream (zlib.md "Sizes")
FIELD_INPUT = 0x0             # the first stack word: where to read the compressed bytes
FIELD_LENGTH = 0x4            # the second: how many of them there are
FIELD_TOTAL_IN = 0x8          # and out, both written here to stand in for zlib's bookkeeping
FIELD_OUTPUT = 0xC            # ECX: where the bytes go
FIELD_SPACE = 0x10            # *EDX: room there, and the produced size comes back into it
FIELD_TOTAL_OUT = 0x14
FIELD_ZEROED = (0x20, 0x24)   # the two dwords this function clears itself

VERSION_STRING = 0x6D3870     # what goes out in EDX to inflateInit_
STREAM_SIZE = 0x38            # and its stack word
FLUSH_FINISH = 4              # the init's answer of 0 plus four: Z_FINISH

STREAM_END = 1                # zlib's codes, as this function reads them
NEEDS_DICT = 2
BUFFER_ERROR = -5
WRAPPED_ERROR = -3

CELL_SENTINEL = 0x5A5C_5A00   # what the caller's size cell would still hold
FRAME_CLEAR = 0x400           # stack cleared below the entry point before each run
CALL_LIMIT = 400


class CaseFailure(Exception):
    """A difference between a run and the model."""


def _u32(value):
    return value & 0xFFFF_FFFF


class Rig:
    """The emulated game with zlib's three entry points hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(INFLATE_INIT, self.on_init, 1)
        machine.hook(INFLATE, self.on_inflate, 0)
        machine.hook(INFLATE_END, self.on_end, 0)

    def begin(self, case):
        self.events = []
        self.case = case

    def snapshot(self, machine):
        """The stream frame as it stands, dword by dword."""
        stream = _u32(machine.mu.reg_read(UC_X86_REG_ECX))
        return tuple(_u32(word) for word in struct_iter(machine, stream))

    def on_init(self, machine):
        """The frame it is given, the version pointer and its stack word."""
        self.events.append(("init", self.snapshot(machine),
                            _u32(machine.mu.reg_read(UC_X86_REG_EDX)), _u32(machine.arg(0))))
        return _u32(self.case["init_answer"])

    def on_inflate(self, machine):
        """The same frame again and the flush value."""
        self.events.append(("inflate", self.snapshot(machine),
                            _u32(machine.mu.reg_read(UC_X86_REG_EDX))))
        # zlib's own bookkeeping in the stream: what it produced, and a total_in of its own
        stream = _u32(machine.mu.reg_read(UC_X86_REG_ECX))
        machine.w32(stream + FIELD_TOTAL_IN, _u32(self.case["total_in"]))
        machine.w32(stream + FIELD_TOTAL_OUT, _u32(self.case["produced"]))
        return _u32(self.case["inflate_answer"])

    def on_end(self, machine):
        self.events.append(("end", self.snapshot(machine)))
        return _u32(self.case["end_answer"])


def struct_iter(machine, stream):
    """The stream's dwords in order."""
    return (_u32(machine.r32(stream + 4 * index)) for index in range(STREAM_BYTES // 4))


def s32(value):
    """A dword read as signed, the way this function compares its answers."""
    value &= 0xFFFF_FFFF
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def slot(offset):
    """The frame's word holding a stream field, its byte offset over four."""
    return offset // 4


def initial_frame(case):
    """What the prologue leaves in the stream: its inputs where it puts them, zeros elsewhere."""
    frame = [0] * (STREAM_BYTES // 4)
    for offset, value in ((FIELD_INPUT, case["input"]), (FIELD_LENGTH, case["length"]),
                          (FIELD_OUTPUT, case["output"]), (FIELD_SPACE, case["space"])):
        frame[slot(offset)] = _u32(value)
    return tuple(frame)


def expected(case, claim=None):
    """What one case hands over and gets back: its calls, the size cell and EAX."""
    frame = list(initial_frame(case))
    if claim == "the_first_stack_word_lands_in_the_length_field":
        first, second = slot(FIELD_INPUT), slot(FIELD_LENGTH)
        frame[first], frame[second] = frame[second], frame[first]
    without_space = claim == "the_available_out_field_gets_nothing"

    events = [("init", tuple(frame),
               0x6D3874 if claim == "the_version_pointer_goes_to_another_address" else VERSION_STRING,
               STREAM_SIZE + 4 if claim == "the_stream_size_handed_the_init_is_another_number"
               else STREAM_SIZE)]

    init_answer = _u32(case["init_answer"])
    if init_answer:                       # neither of the two later calls happens then
        return {"events": tuple(events), "cell": _u32(case["space"]), "eax": init_answer}

    events.append(("inflate", tuple(0 if (without_space and index == slot(FIELD_SPACE)) else value
                                    for index, value in enumerate(frame)),
                   case["flush"] + (1 if claim == "the_flush_value_is_another_number" else 0)))

    # zlib's own bookkeeping in the stream, which this function reads back afterwards
    after = list(frame)
    after[slot(FIELD_TOTAL_IN)] = _u32(case["total_in"])
    after[slot(FIELD_TOTAL_OUT)] = _u32(case["produced"])
    if without_space:
        after[slot(FIELD_SPACE)] = 0
    events.append(("end", tuple(after)))
    if claim == "the_end_call_is_not_made_on_success" and _u32(case["inflate_answer"]) == STREAM_END:
        events = events[:2]

    answer = s32(case["inflate_answer"])
    if answer != STREAM_END or claim == "the_stream_end_is_not_a_success":
        # a Z_NEED_DICT, or a buffer error with no input left, comes back wrapped
        length_field = after[slot(FIELD_TOTAL_OUT)] if claim == "the_input_length_tested_is_another_field" \
            else frame[slot(FIELD_LENGTH)]
        wrapped = answer == NEEDS_DICT or (answer == BUFFER_ERROR and not _u32(length_field))
        if claim == "the_needs_dict_answer_is_passed_through":
            wrapped = answer == BUFFER_ERROR and not _u32(length_field)
        return {"events": tuple(events), "cell": _u32(case["space"]),
                "eax": _u32(WRAPPED_ERROR if wrapped else answer)}

    cell = _u32(case["produced"])
    if claim == "another_field_holds_the_produced_size":
        cell = _u32(case["total_in"])
    elif claim == "the_produced_size_is_not_written_back":
        cell = _u32(case["space"])
    answer_out = STREAM_END if claim == "the_streams_own_answer_comes_back_instead_of_the_end_calls" \
        else _u32(case["end_answer"])
    return {"events": tuple(events), "cell": cell, "eax": _u32(answer_out)}


def verify(machine, rig, case, claim=None):
    """Clear the frame's ground, then one run against the model's expectation."""
    machine.mu.mem_write(emu.STACK + emu.STACK_SIZE - 0x1000 - FRAME_CLEAR,
                         b"\0" * FRAME_CLEAR)
    cell = _u32(case["cell"])
    machine.w32(cell, _u32(case["space"]))       # the caller's own capacity in its cell

    rig.begin(case)
    machine.call(FUNC, _u32(case["input"]), _u32(case["length"]), ecx=_u32(case["output"]),
                 edx=cell, limit=CALL_LIMIT)

    want = expected(case, claim)
    if tuple(rig.events) != want["events"]:
        raise CaseFailure(f"calls: got {tuple(rig.events)!r} want {want['events']!r}")
    found_cell = _u32(machine.r32(cell))
    if found_cell != want["cell"]:
        raise CaseFailure(f"the size cell holds {found_cell:#010x}, want {want['cell']:#010x}")
    found_eax = _u32(machine.mu.reg_read(UC_X86_REG_EAX))
    if found_eax != want["eax"]:
        raise CaseFailure(f"EAX is {found_eax:#010x}, want {want['eax']:#010x}")


def make_case(machine, rng, **overrides):
    """An input block, an output buffer and a size cell, with scripted answers."""
    case = {"input": _u32(machine.alloc(0x80)), "length": rng.choice((0, 1, 8, 0x40)),
            "output": _u32(machine.alloc(0x100)), "cell": _u32(machine.alloc(8)),
            "space": CELL_SENTINEL, "init_answer": 0, "inflate_answer": rng.choice((1, 1, 2, -5, -3, 0, -2)),
            "end_answer": rng.choice((0, 0, -7)), "produced": rng.randrange(1 << 16),
            "total_in": rng.randrange(1 << 16), "flush": FLUSH_FINISH}
    case.update(overrides)
    return case


def fixed_cases(machine):
    """One case per answer this function reads and each of its two init failures."""
    def case(**overrides):
        base = {"input": _u32(machine.alloc(0x80)), "length": 8, "output": _u32(machine.alloc(0x100)),
                "cell": _u32(machine.alloc(8)), "space": CELL_SENTINEL, "init_answer": 0,
                "inflate_answer": STREAM_END, "end_answer": -7, "produced": 0x1_0000,
                "total_in": 0x2_0000, "flush": FLUSH_FINISH}
        base.update(overrides)
        return base

    return [
        case(),                                        # a stream end: the produced size comes back
        case(length=0),                                # a stream end with no input left
        case(inflate_answer=NEEDS_DICT),               # wrapped to -3
        case(inflate_answer=BUFFER_ERROR, length=0),   # a buffer error with no input: wrapped
        case(inflate_answer=BUFFER_ERROR, length=4),   # and with input: it comes back as it stands
        case(inflate_answer=-3),                       # a data error
        case(inflate_answer=0),                        # an incomplete answer
        case(init_answer=-1),                          # inflateInit_'s stream size check fails
        case(init_answer=-6),                          # and its version check
    ]


MUTATIONS = ("the_first_stack_word_lands_in_the_length_field", "the_available_out_field_gets_nothing",
             "the_stream_size_handed_the_init_is_another_number",
             "the_version_pointer_goes_to_another_address", "the_flush_value_is_another_number",
             "the_stream_end_is_not_a_success", "the_produced_size_is_not_written_back",
             "another_field_holds_the_produced_size", "the_end_call_is_not_made_on_success",
             "the_streams_own_answer_comes_back_instead_of_the_end_calls",
             "the_needs_dict_answer_is_passed_through", "the_input_length_tested_is_another_field")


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

    def run(claim):
        for index, case in enumerate(cases):
            try:
                verify(machine, rig, case, claim)
            except CaseFailure as err:
                return f"case {index} answer={case['inflate_answer']}: {err}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} ({NAME}, {len(fixed)} of them fixed)")

    if not args.mutation_check:
        return
    for mutation in MUTATIONS:
        caught = run(mutation)
        if not caught:
            raise SystemExit(f"FAIL mutation {mutation} was not caught")
        print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:150]}")
    print(f"ok: {len(MUTATIONS)} mutations for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()