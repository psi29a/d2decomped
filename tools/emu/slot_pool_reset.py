# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006bcac0 (slot_pool_reset) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python slot_pool_reset.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006bcac0

FUN_006bcac0 resets one async slot pool in ECX and takes no stack word; it ends on a bare RET.
A pool whose `+0x108` is 0 is fatal — the `JNZ` at 0x6bcac8 takes the reset only when that word is
not zero. That path pushes its line, 0x68, to FUN_00408090, which answers with the address of the
call after it (`MOV EAX,[ESP] / RET`, runtime-support.md), and reports that answer beside the file
word at 0x6cc837 through FUN_00408a60; then -1 goes to FUN_00681e09, which does not come back.

Otherwise `+0x110` takes -1 (the next handle), `+0x10c` and `+0x114` take 0 and the word at
`+0x118` takes 0x8000, all before any slot is touched. Then, for each index below the signed
count at `+0x100`, the word at `stride * index + [+0x11c]` — the address `slot_pool_get` reads a
slot's serial from (names.tsv:4064) — is cleared to 0: one word of each slot and nothing further.
ESI and EDI are spilled around that loop and restored; EAX comes back holding the count where the
loop ran and 0 where it did not, so a count of zero or under leaves the slots alone.

Nine calls in five functions reach it (unnamed-frontier.md:560); FUN_006bccc0 stores 1 at `+0x108`
before jumping here, which is what lets that caller take the reset at all. d2d has no counterpart to this reset
(slot-pool-reset.md).

The oracle plants a pool block with a pattern in every word but the fields it sets, and a slot
array with one spare slot past the count so an off-by-one lands inside it; each case sets the
count (zero, under zero or not), the stride, the gate word at +0x108 and the words that start off
as they were. It hooks that path's report and exit and records what each was given; FUN_00408090 runs
as game.exe wrote it, so the address in that report is measured rather than assumed. A pool on that path is compared by those calls and
by nothing having moved; one that resets by the pool block, the slot array and the nine registers
at the return. Twelve bends of `--mutation-check` each move one decision, and each of them is
caught by a fixed case: `the_zero_test_reads_another_word`, `the_gate_test_is_inverted`,
`the_reported_word_is_the_line_rather_than_that_address`,
`the_next_handle_lands_at_another_offset`, `the_zero_words_are_left_alone`,
`the_seed_word_lands_at_another_offset`, `the_seed_word_clears_its_neighbour_too`,
`the_first_slot_is_left_alone`, `the_last_slot_is_not_cleared`,
`the_count_comes_from_another_offset`, `the_whole_slot_is_rather_than_its_first_word` and
`every_slot_takes_the_first_slots_address`.

The fatal path has no registers to read: FUN_00681e09 does not return, so what is compared there
is those three calls and the two blocks as they were. d2d: no counterpart (unnamed-frontier.md).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6BCAC0

WORDS = 0                        # no stack word of its own; it ends on a bare RET
POOL_SIZE = 0x140                # the fields this function touches sit at +0x100..+0x120
SLOT_SPARE = 1                   # one slot past the count, so an off-by-one lands inside

COUNT_WORD = 0x100               # how many slots the pool has, read signed
STRIDE_WORD = 0x104              # and how far apart they are
GATE_WORD = 0x108                # a zero one is fatal here; any other value resets
CURSOR_WORD = 0x10C              # two words and the handle's neighbour go to 0 with it
HANDLE_WORD = 0x110
NEXT_WORD = 0x114
SEED_WORD = 0x118                # a word of its own, set to 0x8000
SLOTS_WORD = 0x11C               # the address each slot starts at

REPORTER = 0x408A60              # the internal-error report: a file word and an address
FATAL_EXIT = 0x681E09            # which does not return

RESET_LINE = 0x68                # this function's own line, as pushed to FUN_00408090
RETURN_SITE = 0x6BCAD1            # the address that call hands back, and what is reported
FILE_WORD = 0x6CC837             # the file word beside it
SEED_VALUE = 0x8000
LIMIT = 4000

ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + WORDS)   # its return word, no stack word
FINAL_ESP = ENTRY_ESP + 4                   # and a bare RET pops nothing but that
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")}


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, from which the real code does not come back."""

    def __init__(self, word):
        super().__init__(f"the reset ended inside the fatal exit at {word:#x}")
        self.word = word


def pattern_image(pattern, size):
    """A planted block: that pattern in every word of it, and no zero byte anywhere.

    Every byte carries a 1 bit so a slot whose first word is cleared to 0 differs from what was
    planted even where the pattern's own low half happens to be 0.
    """
    image = bytearray()
    for offset in range(0, size + 3, 4):
        word = ((pattern + offset * 11) & 0x7FFF_FFFF | 0x8000_0000 | 0x0101_0101) & 0xFFFF_FFFF
        image += word.to_bytes(4, "little")
    return bytes(image[:size])


def signed(word):
    """A word read as the signed count game.exe's `JLE` compares."""
    return word - (1 << 32) if word & 0x8000_0000 else word


class World:
    """Plants the pool's own block and its slot array; keeps each block's image."""

    def __init__(self, machine):
        self.machine = machine

    def plant(self, spec):
        count, stride, gate, cursor, handle, next_word = spec
        machine = self.machine
        pool = machine.alloc(POOL_SIZE)
        pool_image = bytearray(pattern_image(0xD2D5_0000, POOL_SIZE))

        def put(at, value):
            pool_image[at:at + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")

        put(COUNT_WORD, count)
        put(STRIDE_WORD, stride)
        put(GATE_WORD, gate)
        put(CURSOR_WORD, cursor)
        put(HANDLE_WORD, handle)
        put(NEXT_WORD, next_word)
        pool_image[SEED_WORD:SEED_WORD + 2] = (count & 0xFFFF).to_bytes(2, "little")

        slot_count = max(signed(count), 0) + SLOT_SPARE
        slots_size = stride * slot_count if stride else 16
        slots = machine.alloc(slots_size)
        slots_image = bytearray(pattern_image(0xFACE_0000, slots_size))
        case_slots_size = slots_size
        machine.mu.mem_write(pool, bytes(pool_image))
        machine.mu.mem_write(slots, bytes(slots_image))
        put(SLOTS_WORD, slots)
        machine.w32(pool + SLOTS_WORD, slots)
        return {"pool": pool, "slots": slots, "slots_size": case_slots_size,
                "count": count, "stride": stride, "gate": gate,
                "images": {pool: bytearray(pool_image), slots: bytearray(slots_image)}}


class Rig:
    """Hooks the three functions of the fatal path; each records what it was given."""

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


def expected_of(case, bend=None):
    """What the call leaves: its calls on the fatal path and what each block holds after it."""
    images = {address: bytearray(image) for address, image in case["images"].items()}
    pool, slots = images[case["pool"]], images[case["slots"]]
    events = []

    pool_image = images[case["pool"]]
    if bend == "the_zero_test_reads_another_word":
        gated = int.from_bytes(pool_image[CURSOR_WORD:CURSOR_WORD + 4], "little")   # the wrong word
    else:
        gated = case["gate"]
    fatal = not gated if bend != "the_gate_test_is_inverted" else bool(gated)
    if fatal:
        # A pool with a zero gate word goes out through its own line; nothing of it is touched.
        reported = RESET_LINE if bend == "the_reported_word_is_the_line_rather_than_that_address" \
            else RETURN_SITE
        events.append(("report", (FILE_WORD, reported)))
        events.append(("exit", (-1 & 0xFFFFFFFF,)))
        return (events, images, None)

    # One that resets loses its handle, then its two counts and its seed word.
    at = NEXT_WORD if bend == "the_next_handle_lands_at_another_offset" else HANDLE_WORD
    pool[at:at + 4] = (-1 & 0xFFFFFFFF).to_bytes(4, "little")
    if bend != "the_zero_words_are_left_alone":
        for word_at in (CURSOR_WORD, NEXT_WORD):
            pool[word_at:word_at + 4] = (0).to_bytes(4, "little")
    seed_at = SEED_WORD + 2 if bend == "the_seed_word_lands_at_another_offset" else SEED_WORD
    for offset in range(4 if bend == "the_seed_word_clears_its_neighbour_too" else 2):
        pool[seed_at + offset] = (SEED_VALUE >> (8 * offset)) & 0xFF

    if bend == "the_count_comes_from_another_offset":
        count_word = int.from_bytes(pool_image[STRIDE_WORD:STRIDE_WORD + 4], "little")   # the wrong word
    else:
        count_word = case["count"]
    count = signed(count_word)
    stride = case["stride"]
    first = 1 if bend == "the_first_slot_is_left_alone" else 0
    stop = count - 1 if bend == "the_last_slot_is_not_cleared" else count
    for index in range(first, max(stop, 0)):
        # Each slot's own word; a bend that clears a whole slot or reuses the first one shows.
        which = 0 if bend == "every_slot_takes_the_first_slots_address" else index
        width = stride if bend == "the_whole_slot_is_rather_than_its_first_word" else 2
        at_slot = stride * which
        for offset in range(min(width, len(slots) - at_slot)):
            slots[at_slot + offset] = 0

    return (events, images, registers_of(case, count))


def registers_of(case, count):
    """The nine registers at the return: EAX holds the count where the loop ran."""
    registers = dict(KEEP)
    registers.update({"eax": max(count, 0) & 0xFFFFFFFF, "ecx": case["pool"], "edx": 0,
                      "esp": FINAL_ESP, "eip": emu.RET_MAGIC})
    return registers


def blocks(case):
    """The two planted blocks: the pool's own and its slot array."""
    return (("the pool", case["pool"], POOL_SIZE), ("the slots", case["slots"], case["slots_size"]))


def describe(event):
    """One recorded call as words a reader can compare."""
    label, given = event[0], event[1]
    if label == "line":
        return f"the line formatter with {given[0]:#x}"
    if label == "report":
        return f"the reporter with {given[0]:#x} and {given[1]:#x}"
    return f"the fatal exit with {given[0]:#x}"


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls, what each block holds and the registers."""
    events, images, registers = expectation
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    if bool(got["fatal"]) != bool(events):
        found = f"{got['fatal']:#x}" if got["fatal"] is not None else "none at all"
        diffs = [f"the call ended inside the fatal exit at {found}, on a path that "
                 f"{'reports' if got['fatal'] else 'resets'} instead"]
    else:
        diffs = []
    for index, (got_event, want_event) in enumerate(zip(rig.events, events, strict=False)):
        if tuple(got_event) != tuple(want_event):
            diffs.append(f"call {index + 1} is {describe(got_event)}, want {describe(want_event)}")
    if len(rig.events) != len(events):
        diffs.append(f"{len(rig.events)} calls recorded, {len(events)} expected")
    for name, address, _size in blocks(case):
        if got["memory"][name] != bytes(images[address]):
            diffs.append(f"{name} changed at the end of the call")
    if not got["fatal"]:
        for name, value in (registers or {}).items():
            if got[name] != value:
                diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def run(machine, case):
    """One call over its pool; what the blocks and the registers hold after it."""
    try:
        machine.call(FUNC, limit=LIMIT, regs={**KEEP, "ecx": case["pool"]})
    except Fatal as stop:
        # The locked path ends inside the fatal exit, so there is nothing to read afterwards.
        memory = {name: machine.read(address, size) for name, address, size in blocks(case)}
        return {"fault": "", "fatal": stop.word, "memory": memory}
    except RuntimeError as stop:
        return {"fault": str(stop), "fatal": None, "memory": {}}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got["memory"] = {name: machine.read(address, size) for name, address, size in blocks(case)}
    got.update({"fault": "", "fatal": None})
    return got


def attempt(world, rig, machine, spec, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = world.plant(spec)
    events, images, registers = expected_of(case, bend)
    rig.begin()
    got = run(machine, case)
    return compare(case, rig, (events, images, registers), got)


def mutated_check(world, rig, machine, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(world, rig, machine, spec, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "the_zero_test_reads_another_word": "the gate word is read at +0x10c rather than +0x108",
    "the_gate_test_is_inverted": "a pool whose gate word is set is fatal and a zero one resets",
    "the_reported_word_is_the_line_rather_than_that_address": "the report carries the source line rather than that call's address",
    "the_next_handle_lands_at_another_offset": "the -1 lands at +0x114 rather than at the handle's +0x110",
    "the_zero_words_are_left_alone": "the two counts keep what was there rather than going to 0",
    "the_seed_word_lands_at_another_offset": "that seed word is written at +0x11a rather than +0x118",
    "the_seed_word_clears_its_neighbour_too": "that seed word is written as a dword, over +0x11a too",
    "the_first_slot_is_left_alone": "the loop starts past the pool's first slot",
    "the_last_slot_is_not_cleared": "the loop stops short of the pool's last slot",
    "the_count_comes_from_another_offset": "the slot count is read at the stride's +0x104 rather than +0x100",
    "the_whole_slot_is_rather_than_its_first_word": "each slot loses every byte rather than its first word",
    "every_slot_takes_the_first_slots_address": "each slot is cleared at the first one's address",
}


def make_case(rng):
    """A count of none, under zero or some; any stride; a zero gate word now and then."""
    # A count past the planted slots would run game.exe out of its own loop and the heap alike.
    return [rng.choice([0, 1, 2, 3, 5, 8, -1, -6, -(1 << 28), rng.randrange(24)]),
            rng.choice([2, 4, 8, 0x34, 0]), rng.choice([0, 0, 1, 7, rng.randrange(1 << 32)]),
            rng.randrange(1 << 32), rng.choice([-1, -2, rng.randrange(1 << 32)]),
            rng.randrange(1 << 32)]


def fixed_cases():
    """One case per path and per interesting count.

    Each is a plant spec: the slot count (signed, as `JLE` reads it), the stride, whether the pool
    is locked, then the three words that start off as they were. The pool's own block is planted
    with a pattern in every word, so a field left alone shows.
    """
    return [
        (3, 4, 1, 0x1111_1111, 7, 0x2222_2222),               # three slots of four, all cleared
        (0, 4, 1, 0x3333_3333, -1, 0x4444_4444),              # a count of none: the fields only
        (-6, 2, 1, 0x5555_5555, 9, 0x6666_6666),              # and one under zero
        (1, 2, 0, 0x7777_7777, 0x8888_8888, 0x9999_9999),     # a zero gate word: the fatal path
        (2, 0, 1, 0xAAAA_BBBB, -1, 0xCCCC_DDDD),              # a stride of none writes one address
        (5, 0x34, 7, 1, 2, 3),                                 # and a wide stride clears its words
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
        fatal_cases += int(spec[2] == 0)
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} slot_pool_reset "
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