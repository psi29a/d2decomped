# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0065cb60 (param_split_class_tab) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python param_split_class_tab.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0065cb60

FUN_0065cb60 splits one packed word into three outputs. Four stack words and
`RET 0x10`: the word itself, then three pointers (`[EBP+8]`, `[EBP+0xc]`,
`[EBP+0x10]`, `[EBP+0x14]`). A null among the last three takes one error path —
the assert helper `FUN_00408090` with line 0x1aa, the report `FUN_00408a60` with
`DAT_006cc837`, and `-1` to the exit `FUN_00681e09`; the first of those three checks
comes before `PUSH EBX`, `PUSH ESI` and `PUSH EDI`, the other two after, which shows
in `ESP` where the run stops. Past them the low five bits (`v & 0x1f`) are divided
by three through the magic multiply by 0x55555556 — the high word of the product,
plus its own sign bit — that quotient goes to the second pointer, the remainder
(`(v & 0x1f) - 3 * quotient`) to the third, and `(v >> 5) & 0x1f` to the fourth. The
value word itself is never checked.

The one call site is `0x62df5c` in `FUN_0062cbe0`, the extended-item reader of
d2s-items.md (XrefsTo 2026-12-22): it hands over the answer of `FUN_00411020` for id
0xa, clamps the fourth output to 7 and reads an index as third + 8 x second.

The oracle plants three output buffers with a pattern that differs per dword, hooks
the assert helper, the report and the exit — the last one ends the run where it
stops, since game.exe's own exit never returns — and runs a model of the body.
Comparables: the diagnostic calls in order with their words and the three buffers at
that moment, which places each store before or after each gate; then either the
registers at the return (`EAX` = 3 x the quotient, `ECX` = the remainder, `EDX` =
the second pointer) with the buffers afterwards, or the registers where the run
stops (`EBP` the frame, `ESP` per gate). Each bend of `--mutation-check` moves one
decision: `the_first_gate_reads_the_value_word`,
`the_second_gate_reads_the_fourth_word`, `the_quotient_divides_by_four`,
`the_magic_uses_the_low_word`, `the_remainder_is_the_quotient`,
`the_high_field_shifts_by_six`, `the_low_mask_is_a_byte`,
`the_word_returned_is_the_quotient`, `the_two_outputs_are_swapped`,
`the_assert_line_is_one_lower`, `the_tag_word_is_another_one` and
`the_exit_code_is_zero`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x65CB60
SITE_HELPER = 0x408090            # renders the address its own CALL leaves behind
REPORT = 0x408A60                 # the report of an internal error
EXIT = 0x681E09                   # the fatal exit; game.exe never comes back from it
LINE = 0x1AA                      # the line word this function pushes
LOG_WORD = 0x6CC837               # DAT_006cc837, the tag beside it
EXIT_CODE = 0xFFFFFFFF            # the -1 it is given
SITE_ANSWER = 0xCAFEBABE          # what the assert helper hands back
FATAL_RETURN = 0xF00DBEEF         # what the exit hook hands back before it stops us
MAGIC = 0x5555_5556               # IMUL's multiplier for the division by three
LOW_MASK = 0x1F                   # AND EAX,0x1f on the value word
HIGH_SHIFT = 5                    # SAR ESI,0x5 for the third output
DIVISOR = 3                       # LEA EAX,[EAX+EAX*2]: three of the quotient
OUT_SIZE = 0x40                   # each output buffer, planted with a pattern
LIMIT = 4000
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = BASE - 4 * (1 + 4)    # its return word and its four stack words
FINAL_ESP = ENTRY_ESP + 4 + 0x10  # RET 0x10 pops them all
# Where a run stops in the report, per gate: the frame of PUSH EBP for the first one, and
# twelve bytes under it once PUSH EBX, PUSH ESI and PUSH EDI have gone down.
STOP_EARLY_GATE = ENTRY_ESP - 4
STOP_LATER_GATES = ENTRY_ESP - 16
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")}


class Rig:
    """Hooks the assert helper, the report and the exit; records each call."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(SITE_HELPER, self.on_site, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 1)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_site(self, machine):
        """The assert helper: the line it was given and the buffers as they stand then."""
        self.events.append(("site", machine.arg(0), watch(machine, self.case)))
        return SITE_ANSWER

    def on_report(self, machine):
        """The report: its tag, the rendered site, the line, and the buffers then."""
        first, second, third = machine.arg(0), machine.arg(1), machine.arg(2)
        self.events.append(("report", first, second, third, watch(machine, self.case)))
        return 0

    def on_exit(self, machine):
        """The exit: its code. The run stops where game.exe's own would not come back."""
        self.events.append(("exit", machine.arg(0), watch(machine, self.case)))
        machine.w32(machine.mu.reg_read(x86_const.UC_X86_REG_ESP), emu.RET_MAGIC)
        return FATAL_RETURN


def watch(machine, case):
    """The three output buffers as game.exe holds them now."""
    return tuple(sorted((base, machine.read(base, OUT_SIZE)) for base in case["outputs"]))


class World:
    """Plants the three output buffers and keeps a copy for the model."""

    def __init__(self, machine):
        self.machine = machine

    def allocate(self, seed):
        """One output buffer, its words distinct so a wrong store shows up somewhere."""
        base = self.machine.alloc(OUT_SIZE)
        image = bytearray()
        for index in range(0, OUT_SIZE, 4):
            image += ((seed * 31 + index) & 0xFFFFFFFF).to_bytes(4, "little")
        self.machine.mu.mem_write(base, bytes(image))
        return base

    def plant(self, spec):
        """Three buffers with patterns of their own; a case names them or leaves one out.
        The model works from the addresses this resolves to."""
        machine = self.machine
        outputs = tuple(self.allocate(seed) for seed in (0x11, 0x77, 0xd9))
        pointers = [0 if name is None else outputs[name] for name in spec[1:]]
        values = [spec[0], *pointers]
        return {"values": values, "outputs": outputs,
                "initial": tuple(sorted((base, machine.read(base, OUT_SIZE)) for base in outputs))}


def expected_of(case, bend=None):
    """What this call leaves: the diagnostic calls and whether it stops in the report, then
    either its stores and the registers at the return or the registers where it stops."""
    value, first_out, second_out, third_out = case["values"]
    events = []
    stopped_by = None
    stopped_gate = 0
    line = LINE - 1 if bend == "the_assert_line_is_one_lower" else LINE
    tag = LOG_WORD + 4 if bend == "the_tag_word_is_another_one" else LOG_WORD
    code = 0 if bend == "the_exit_code_is_zero" else EXIT_CODE

    checked = [first_out if bend != "the_first_gate_reads_the_value_word" else value,
               second_out if bend != "the_second_gate_reads_the_fourth_word" else third_out,
               third_out]
    for index, pointer in enumerate(checked):
        if pointer == 0:
            stopped_gate = index
            stopped_by = STOP_EARLY_GATE if index == 0 else STOP_LATER_GATES
            events.extend([("site", line, case["initial"]),
                           ("report", tag, SITE_ANSWER, line, case["initial"]),
                           ("exit", code, case["initial"])])
            break

    incoming = {"eax": KEEP["eax"], "ebx": KEEP["ebx"], "ecx": KEEP["ecx"], "edx": KEEP["edx"],
                "esi": KEEP["esi"], "edi": KEEP["edi"]}
    if stopped_by is not None:
        # Nothing of the body runs. EBP is PUSH EBP's frame, ESP where that block leaves it and
        # EAX what the exit hook handed back before the run was stopped there.
        registers = dict(incoming)
        # The later gates run after the loads of EBX and EDI, so those two hold what they read.
        pointers = case["values"][1:]
        loaded = ({}, {"ebx": pointers[1]}, {"ebx": pointers[1], "edi": pointers[2]})[stopped_gate]
        registers.update(loaded)
        registers.update({"eax": FATAL_RETURN, "ebp": ENTRY_ESP - 4,
                          "esp": stopped_by, "eip": emu.RET_MAGIC})
        return events, {}, registers, stopped_by

    low_mask = 0xFF if bend == "the_low_mask_is_a_byte" else LOW_MASK
    shift = HIGH_SHIFT + 1 if bend == "the_high_field_shifts_by_six" else HIGH_SHIFT
    low_bits = value & low_mask
    product = low_bits * MAGIC
    high = (product >> 32) & 0xFFFFFFFF
    if bend == "the_magic_uses_the_low_word":
        quotient = product & 0xFFFFFFFF                      # the wrong half of the product
    elif bend == "the_quotient_divides_by_four":
        quotient = low_bits // 4
    else:
        quotient = (high + (high >> 31)) & 0xFFFFFFFF        # the magic divide by three
    remainder = quotient if bend == "the_remainder_is_the_quotient" \
        else (low_bits - DIVISOR * quotient) & 0xFFFFFFFF
    high_field = (value >> shift) & LOW_MASK

    stores = {first_out: quotient, second_out: remainder, third_out: high_field}
    if bend == "the_two_outputs_are_swapped":
        stores[second_out], stores[third_out] = stores[third_out], stores[second_out]
    returned = quotient if bend == "the_word_returned_is_the_quotient" else DIVISOR * quotient
    # POP EDI, POP ESI and POP EBX give the three back as they came in; only EAX, ECX and
    # EDX carry what the stores computed.
    registers = {"eax": returned & 0xFFFFFFFF, "ebx": KEEP["ebx"], "ecx": remainder,
                 "edx": first_out, "esi": KEEP["esi"], "edi": KEEP["edi"], "ebp": 0,
                 "esp": FINAL_ESP, "eip": emu.RET_MAGIC}
    return events, stores, registers, stopped_by


MUTATIONS = {
    "the_first_gate_reads_the_value_word": "the first null check reads the value word rather than the second pointer",
    "the_second_gate_reads_the_fourth_word": "the second null check reads the fourth word rather than the third",
    "the_quotient_divides_by_four": "the packed low bits are divided by four rather than three",
    "the_magic_uses_the_low_word": "the quotient comes from the product's low word rather than its high one",
    "the_remainder_is_the_quotient": "the second output receives the quotient rather than the remainder",
    "the_high_field_shifts_by_six": "the third output is taken six bits along rather than five",
    "the_low_mask_is_a_byte": "eight bits are split off the value rather than five",
    "the_word_returned_is_the_quotient": "EAX returns the quotient rather than three times it",
    "the_two_outputs_are_swapped": "the remainder and the high field change buffers",
    "the_assert_line_is_one_lower": "the assert is given line 0x1a9 rather than 0x1aa",
    "the_tag_word_is_another_one": "the report is given another tag word than DAT_006cc837",
    "the_exit_code_is_zero": "the exit is given 0 rather than -1",
}


def make_case(rng):
    """A random packed word and which buffers take its three outputs, one of them maybe none."""
    names = [rng.randrange(3), rng.randrange(3), rng.randrange(3)]
    if rng.randrange(3) == 0:
        names[rng.randrange(3)] = None
    return [rng.randrange(1 << 32), *names]


def fixed_cases():
    """One case per path and per interesting value; 0, 1 and 2 name the planted buffers."""
    return [
        [0, 0, 1, 2],                              # a zero word: all three outputs are 0
        [0x1F, 0, 1, 2],                           # five bits set: quotient 10, remainder 1
        [(5 << HIGH_SHIFT) | 0x21, 0, 1, 2],       # both fields used at once
        [0xFFFF_FFE1, 0, 1, 2],                    # a negative word: the shift is arithmetic
        [0x21, None, 1, 2],                        # no buffer for the quotient
        [0x21, 0, None, 2],                        # and none for the remainder
        [0x21, 0, 1, None],                        # and none for the high field
    ]


def run(machine, case):
    """One call; the registers where it ends, or that it faulted — a bent expectation can
    walk into a store at address 0 that game.exe's own gates keep away from."""
    value, first_out, second_out, third_out = case["values"]
    try:
        machine.call(FUNC, value, first_out, second_out, third_out, limit=LIMIT, regs=dict(KEEP))
    except RuntimeError as fault:
        return {"fault": str(fault)}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got["fault"] = ""
    return got


def events_diff(got_events, want_events):
    """How two recorded call lists differ; empty when they match."""
    notes = []
    for index, (got, want) in enumerate(zip(got_events, want_events, strict=False)):
        if got[:len(want)] != want:
            notes.append(f"the {index + 1}th call is {describe(got)}, want {describe(want)}")
    if len(got_events) != len(want_events):
        notes.append(f"{len(got_events)} calls, want {len(want_events)}")
    return notes


def describe(event):
    """One recorded event as words a reader can compare."""
    if event[0] == "site":
        return f"the assert helper with line {event[1]:#x}"
    if event[0] == "report":
        return f"the report of {event[1]:#x} at site {event[2]:#x}, line {event[3]:#x}"
    return f"the exit with {event[1]:#x}"


def buffer_notes(initial, final):
    """How two sets of output buffers differ."""
    notes = [f"{start:#x} differs at +{spot:#x}"
             for (start, image_got), (_, image_want) in zip(initial, final, strict=True)
             if image_got != image_want
             for spot in [next(index for index, (a, b) in enumerate(zip(image_got, image_want,
                                                                        strict=True)) if a != b)]]
    return notes


def compare(case, rig, events, stores, registers, stopped_by, machine, got):
    """Every observable that differs from the model."""
    diffs = []
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    initial = case["initial"]
    final = tuple(sorted((base, machine.read(base, OUT_SIZE)) for base in case["outputs"]))
    if stopped_by is not None:
        diffs.extend(events_diff(rig.events, events))
        for index, event in enumerate(rig.events):
            diffs.extend(f"the memory at the {index + 1}th call: {note}"
                         for note in buffer_notes(event[-1], initial))
        for name, value in registers.items():
            got_value = registers_get(machine, name)
            if got_value != value:
                diffs.append(f"{name.upper()} stopped at {got_value:#010x}, want {value:#010x}")
        diffs.extend(f"an output moved on the error path: {note}" for note in buffer_notes(initial, final))
        return diffs

    want_final = tuple(sorted((start, replace(image, start, stores)) for start, image in initial))
    diffs.extend(f"the memory after the call: {note}" for note in buffer_notes(want_final, final))
    for name, value in registers.items():
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    for name in ("ebx", "edi"):
        if got[name] != KEEP[name]:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {KEEP[name]:#010x}")
    return diffs


def replace(image, start, stores):
    """One buffer with the modelled stores applied."""
    packed = bytearray(image)
    for address, value in stores.items():
        if start <= address < start + OUT_SIZE:
            offset = address - start
            packed[offset:offset + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
    return bytes(packed)


def registers_get(machine, name):
    """One register as game.exe left it."""
    return machine.mu.reg_read(REGISTERS[name])


def attempt(world, rig, machine, values, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = world.plant(values)
    events, stores, registers, stopped_by = expected_of(case, bend)
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, events, stores, registers, stopped_by, machine, got), stopped_by is not None


def mutated_check(world, rig, machine, values, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs, _ = attempt(world, rig, machine, values, bend)
    return "; ".join(diffs) if diffs else None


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
    world = World(machine)
    rig = Rig(machine)
    cases = fixed_cases()
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    stops = 0
    for index, values in enumerate(cases):
        try:
            diffs, walked_stop = attempt(world, rig, machine, values)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        stops += walked_stop
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} param_split_class_tab "
          f"({len(fixed_cases())} of them fixed, {stops} stopping in the report)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, values in enumerate(cases[:7]):
            problem = mutated_check(world, rig, machine, values, name)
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