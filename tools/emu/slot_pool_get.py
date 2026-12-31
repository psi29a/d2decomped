# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006bcc10 (slot_pool_get) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python slot_pool_get.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006bcc10

FUN_006bcc10 takes one slot of one async pool: ECX the pool and EDX a handle, no stack word, and a
bare `RET` at every exit. The handle's high word is the index — arithmetic-shifted down and taken as
a 16-bit value, so bit 15 set is a negative index — and its low word is the serial asked for.

A handle of -1 answers 0 before anything is pushed. A negative index goes to the assert at line
0xdb, and so does one that reaches or passes the signed slot count at `+0x100`; both push that line
and jump into the same report. A zero word at `+0x108` is fatal too, on this pool's own line 0xde:
the internal-error path pushes it to FUN_00408090, which answers with the address of the call after
it (runtime-support.md), reports that answer beside the file word at 0x6cc837 through FUN_00408a60
and then leaves through FUN_00681e09, which does not come back.

Past those, the slot is `[+0x11c] + [+0x104] * index`, the address `slot_pool_reset` clears (the same
two fields, names.tsv:4063), and its first word is read as a 16-bit serial. A serial of 0 answers 0 —
an empty slot holds nothing to hand back. A low word of 0 asks for none in particular and takes that
slot whatever its serial; otherwise the serial has to be it. EAX carries the slot's address or 0, ECX
ends up holding that serial, EDX keeps what it was given and ESI and EDI come back from their pushes.

Its only call site is 0x6bccd6 in `FUN_006bccd0`, which asserts at line 0xfd on a 0 answer
(unnamed-frontier.md). d2d has no counterpart to this lookup yet.

The oracle plants the pool block and a real slot array of patterns with one serial per slot, so the
address arithmetic is game.exe's own rather than the model's; it hooks the internal-error reporter
and its exit and leaves FUN_00408090 as game.exe wrote it, so the address in that report is measured
rather than assumed. Nine fixed cases cover the -1 handle, a match, a mismatched serial, a match
whose slot carries on past its own word, an empty slot, a negative index, one at the count, a zero
gate word and a handle asking for none in particular; random cases re-roll all of those. A fatal case is compared by those calls and by nothing
having moved, and one that answers by EAX, ECX, EDX, ESI, EDI and ESP at the return. Twelve bends of
`--mutation-check` each move one decision: `the_minus_one_handle_is_walked`,
`the_index_takes_the_low_word`, `the_negative_index_is_not_fatal`,
`the_count_bound_lets_its_own_slot_through`, `the_gate_test_is_inverted`,
`the_reported_word_is_the_line_rather_than_that_address`,
`the_stride_comes_from_another_offset`, `the_slot_index_is_not_scaled`,
`an_empty_slot_answers_its_own_address`, `a_zero_low_word_still_has_to_match`,
`the_serial_is_compared_with_the_whole_handle` and `ecx_keeps_its_incoming_word`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6BCC10

WORDS = 0                        # no stack word of its own; every exit ends on a bare RET
POOL_SIZE = 0x140                # the fields this function reads sit at +0x100..+0x120
SLOT_SPARE = 1                   # one slot past the count, so an off-by-one lands inside

COUNT_WORD = 0x100               # how many slots the pool has, read signed
STRIDE_WORD = 0x104              # and how far apart they are
GATE_WORD = 0x108                # a zero one is fatal here, on this function's own line
SLOTS_WORD = 0x11C               # the address each slot starts at

REPORTER = 0x408A60              # the internal-error report: a file word and an address
FATAL_EXIT = 0x681E09            # which does not return

FILE_WORD = 0x6CC837             # the file word beside it, as elsewhere on this path
INDEX_LINE = 0xDB                # the line for an index under zero or at the count
GATE_LINE = 0xDE                 # and this one for a pool whose gate word is 0
RETURN_SITE = 0x6BCC43           # the address FUN_00408090 hands back for that path; measured
LIMIT = 4000

ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + WORDS)   # its return word, no stack word
FINAL_ESP = ENTRY_ESP + 4                   # and a bare RET pops nothing but that
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp")}


class Fatal(Exception):
    """Raised inside the FUN_00681E09 hook, from which the real code does not come back."""

    def __init__(self, word):
        super().__init__(f"the lookup ended inside the fatal exit at {word:#x}")
        self.word = word


def pattern_image(pattern, size):
    """A planted block: that pattern in every word of it, and no zero byte anywhere."""
    image = bytearray()
    for offset in range(0, size + 3, 4):
        word = ((pattern + offset * 11) & 0x7FFF_FFFF | 0x8000_0000 | 0x0101_0101) & 0xFFFF_FFFF
        image += word.to_bytes(4, "little")
    return bytes(image[:size])


def signed(word):
    """A word read as the signed count game.exe's `JGE` compares."""
    return word - (1 << 32) if word & 0x8000_0000 else word


class World:
    """Plants the pool's own block and a slot array of real words, keeping both images."""

    def __init__(self, machine):
        self.machine = machine

    def plant(self, spec):
        count, stride, gate, serials, handle = spec
        machine = self.machine
        pool = machine.alloc(POOL_SIZE)
        pool_image = bytearray(pattern_image(0xD2D5_0000, POOL_SIZE))

        def put(at, value):
            pool_image[at:at + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")

        put(COUNT_WORD, count)
        put(STRIDE_WORD, stride)
        put(GATE_WORD, gate)
        # One slot past the count, and room for every serial a case plants beside it.
        slot_count = max(max(signed(count), 0) + SLOT_SPARE, len(serials))
        slots_size = stride * slot_count if stride else 16
        slots = machine.alloc(slots_size)
        slots_image = bytearray(pattern_image(0xFACE_0000, slots_size))
        for index, serial in enumerate(serials):
            at = stride * index
            slots_image[at:at + 2] = (serial & 0xFFFF).to_bytes(2, "little")
            # The bytes past that word keep a pattern, so reading wider than the serial shows.
        put(SLOTS_WORD, slots)
        machine.mu.mem_write(pool, bytes(pool_image))
        machine.mu.mem_write(slots, bytes(slots_image))
        return {"pool": pool, "slots": slots, "slots_size": slots_size, "count": count,
                "stride": stride, "gate": gate, "serials": list(serials), "handle": handle,
                "images": {pool: bytearray(pool_image), slots: bytearray(slots_image)}}


class Rig:
    """Hooks the two functions of the error path; each records what it was given."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(REPORTER, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def begin(self):
        self.events = []

    def on_report(self, machine):
        """The internal-error report: the file word and the address beside it."""
        self.events.append(("report", (machine.arg(0), machine.arg(1))))
        return 0

    def on_exit(self, machine):
        """The fatal exit, which the real code does not come back from."""
        self.events.append(("exit", (machine.arg(0),)))
        raise Fatal(machine.arg(0))


def index_of(handle, bend=None):
    """The handle's high word as a 16-bit index; `the_index_takes_the_low_word` reads the other."""
    word = (handle & 0xFFFF) if bend == "the_index_takes_the_low_word" else (handle >> 16) & 0xFFFF
    return word - (1 << 16) if word & 0x8000 else word


def slot_at(case, index, bend=None):
    """Where game.exe's own arithmetic puts that slot; a bend reads another field or no stride."""
    stride_word = COUNT_WORD if bend == "the_stride_comes_from_another_offset" else STRIDE_WORD
    stride = int.from_bytes(case["images"][case["pool"]][stride_word:stride_word + 4], "little")
    step = 1 if bend == "the_slot_index_is_not_scaled" else stride
    return case["slots"] + step * index


def word_at(image, offset, width=2):
    """A word of a planted block as game.exe's own read would find it; nothing there reads 0."""
    if offset < 0 or offset + width > len(image):
        return 0
    return int.from_bytes(image[offset:offset + width], "little")


def answer_of(case, address, serial, wide, bend=None):
    """The slot this lookup answers with: its address or 0."""
    low_word = case["handle"] & 0xFFFF
    if serial == 0:
        return address if bend == "an_empty_slot_answers_its_own_address" else 0
    if low_word == 0 and bend != "a_zero_low_word_still_has_to_match":
        return address                      # a low word of 0 asks for none in particular
    wanted = (case["handle"] & 0xFFFFFFFF) if bend == \
        "the_serial_is_compared_with_the_whole_handle" else low_word
    compared = wide if bend == "the_serial_is_compared_with_the_whole_handle" else serial
    return address if compared == wanted else 0


def expected_of(case, bend=None):
    """What the call leaves: its calls on a fatal path and what each register holds after it."""
    pool_image = case["images"][case["pool"]]
    slot_image = case["images"][case["slots"]]
    count = signed(int.from_bytes(pool_image[COUNT_WORD:COUNT_WORD + 4], "little"))
    index = index_of(case["handle"], bend)

    none_of_them = (case["handle"] & 0xFFFFFFFF) == 0xFFFF_FFFF   # `CMP EDX,-1` reads the whole word
    if none_of_them and bend != "the_minus_one_handle_is_walked":
        return ([], registers_of(case, 0, case["pool"], bend))

    negative = index < 0 and bend != "the_negative_index_is_not_fatal"
    over = index > count if bend == "the_count_bound_lets_its_own_slot_through" else index >= count
    gated = bool(case["gate"]) if bend == "the_gate_test_is_inverted" else not case["gate"]
    if negative or over or gated:
        # The two index tests push this function's own line 0xdb; the gate word pushes 0xde.
        pushed_line = GATE_LINE if gated else INDEX_LINE
        reported = pushed_line if bend == "the_reported_word_is_the_line_rather_than_that_address" \
            else RETURN_SITE
        return ([("report", (FILE_WORD, reported)), ("exit", (-1 & 0xFFFFFFFF,))], None)

    address = slot_at(case, index, bend)
    offset = address - case["slots"]
    serial = word_at(slot_image, offset)
    wide = word_at(slot_image, offset, 4)
    answer = answer_of(case, address, serial, wide, bend)
    ecx = serial if 0 <= offset else case["pool"]
    return ([], registers_of(case, answer, ecx, bend))


def registers_of(case, answer, ecx, bend):
    """The eight registers at the return: EAX the slot and ECX that slot's serial.

    EDX keeps the handle it was given, and ESI and EDI come back from the pushes this function makes.
    """
    registers = dict(KEEP)
    if bend == "ecx_keeps_its_incoming_word":
        ecx = case["pool"]
    registers.update({"eax": answer & 0xFFFFFFFF, "ecx": ecx & 0xFFFFFFFF,
                      "edx": case["handle"] & 0xFFFFFFFF, "esp": FINAL_ESP})
    return registers


def describe(event):
    """One recorded call as words a reader can compare."""
    label, given = event[0], event[1]
    words = given if isinstance(given, tuple) else (given,)
    return f"{label} with {', '.join(f'{word:#x}' for word in words)}"


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls, what each block holds and the registers."""
    events, registers = expectation
    fatal_path = any(event[0] == "exit" for event in events)
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    if bool(got["fatal"]) != fatal_path:
        # Which path ran decides what there is to compare after it, so this diff stands alone.
        found = f"{got['fatal']:#x}" if got["fatal"] is not None else "none at all"
        return [f"the call ended inside the fatal exit at {found}, on a path that "
                f"{'answers' if got['fatal'] else 'walks'} instead"]
    diffs = []
    for index, (got_event, want_event) in enumerate(zip(rig.events, events, strict=False)):
        if tuple(got_event) != tuple(want_event):
            diffs.append(f"call {index + 1} is {describe(got_event)}, want {describe(want_event)}")
    if len(rig.events) != len(events):
        diffs.append(f"{len(rig.events)} calls recorded, {len(events)} expected")
    for name, address, _size in (("the pool", case["pool"], POOL_SIZE),
                                ("the slots", case["slots"], case["slots_size"])):
        if got["memory"][name] != bytes(case["images"][address]):
            diffs.append(f"{name} changed at the end of the call")
    if not got["fatal"]:
        for name, value in registers.items():
            if got[name] != value:
                diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def run(machine, case):
    """One lookup over its pool; the registers and the two blocks after it."""
    try:
        machine.call(FUNC, limit=LIMIT, regs={**KEEP, "ecx": case["pool"], "edx": case["handle"]})
    except Fatal as stop:
        # The error path ends inside the exit that does not return, so there are no registers.
        memory = {name: machine.read(address, size) for name, address, size in blocks(case)}
        return {"fault": "", "fatal": stop.word, "memory": memory}
    except RuntimeError as stop:
        return {"fault": str(stop), "fatal": None, "memory": {}}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got["memory"] = {name: machine.read(address, size) for name, address, size in blocks(case)}
    got.update({"fault": "", "fatal": None})
    return got


def blocks(case):
    """The two planted blocks."""
    return (("the pool", case["pool"], POOL_SIZE), ("the slots", case["slots"], case["slots_size"]))


def attempt(world, rig, machine, spec, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = world.plant(spec)
    events, registers = expected_of(case, bend)
    rig.begin()
    got = run(machine, case)
    return compare(case, rig, (events, registers), got)


def mutated_check(world, rig, machine, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(world, rig, machine, spec, bend)
    return "; ".join(diffs) if diffs else None


def goes_fatal(spec):
    """Whether a plant spec ends inside the fatal exit rather than answering."""
    count, _stride, gate, _serials, handle = spec
    if handle == -1:
        return False
    index = index_of(handle)
    return index < 0 or index >= count or gate == 0


MUTATIONS = {
    "the_minus_one_handle_is_walked": "a handle of -1 goes on to a slot rather than answering 0",
    "the_index_takes_the_low_word": "the index is the handle's low word rather than its high one",
    "the_negative_index_is_not_fatal": "an index under zero answers 0 rather than asserting",
    "the_count_bound_lets_its_own_slot_through": "an index at the count is allowed rather than fatal",
    "the_gate_test_is_inverted": "a pool whose gate word is set is fatal and a zero one answers",
    "the_reported_word_is_the_line_rather_than_that_address": "the report carries the line rather than that call's address",
    "the_stride_comes_from_another_offset": "the slot stride is read at the count's offset",
    "the_slot_index_is_not_scaled": "the index is not multiplied by the stride, so slot one is always it",
    "an_empty_slot_answers_its_own_address": "a slot with no serial answers its own address",
    "a_zero_low_word_still_has_to_match": "a handle asking for none in particular still has to match",
    "the_serial_is_compared_with_the_whole_handle": "the slot's word is compared with the whole handle",
    "ecx_keeps_its_incoming_word": "ECX comes back holding the pool rather than the serial",
}


def make_case(rng):
    """A count, a stride, a gate word and handles over all of its paths."""
    count = rng.choice([0, 1, 2, 3, 5, rng.randrange(6)])
    stride = rng.choice([2, 4, 8])
    gate = rng.choice([0, 1, 7, rng.randrange(1 << 32)])
    serials = [rng.choice([0, rng.randrange(1, 0x1_0000), rng.randrange(1, 0xFFFF)])
               for _ in range(max(count, 0) + SLOT_SPARE)]
    high = rng.choice([rng.randrange(max(count, 1)), -1, -(1 << 15), -(1 << 16)])
    low = rng.choice([rng.randrange(0x1_0000), 0])
    handle = (high << 16 | low) if high >= 0 else (high & 0xFFFF_FFFF)
    return (count, stride, gate, serials, handle)


def fixed_cases():
    """One case per path.

    Each is a plant spec: the signed slot count at +0x100, the stride at +0x104, the gate word at
    +0x108, the serial of every planted slot and the handle asked for — its high word an index and
    its low word the serial wanted.
    """
    return [
        (3, 4, 1, [0x1111, 0x2222, 0x3333, 0], -1),                        # a handle of none
        (3, 4, 1, [0x1111, 0x2222, 0x3333, 0], 0x0002_2222),               # the second slot's serial
        (3, 4, 1, [0x1111, 0x2222, 0x3333, 0], 0x0002_9999),               # and one that is not it
        (3, 4, 1, [0x1111, 0x2222, 0x3333, 0], 0x0002_3333),               # a match whose slot has on
        (3, 4, 1, [0x1111, 0x0000, 0x3333, 0], 0x0001_1111),               # an empty slot
        (3, 4, 1, [0x1111, 0x2222, 0x3333, 0], 0xFFFF_2222),               # an index under zero
        (3, 4, 1, [0x1111, 0x2222, 0x3333, 0], 0x0003_1111),               # one at the count
        (0, 4, 0, [0x1111, 0x2222, 0x3333, 0], 0x0000_1111),               # a pool whose gate is 0
        (3, 4, 1, [0x1111, 0x2222, 0x3333, 0], 0x0002_0000),               # and one asking for none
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
    world = World(machine)
    rig = Rig(machine)
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    fatal_cases = 0
    for index, spec in enumerate(cases):
        try:
            diffs = attempt(world, rig, machine, spec)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        fatal_cases += int(goes_fatal(spec))
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} slot_pool_get "
          f"({len(fixed)} of them fixed, {fatal_cases} on the fatal path)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, spec in enumerate(cases[:len(fixed)]):
            problem = mutated_check(world, rig, machine, spec, name)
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