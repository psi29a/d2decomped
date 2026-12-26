# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_006c4e50 (scmd_register_array) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python scmd_register_array.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c4e50

FUN_006c4e50(entries, count), stdcall `ret 8`, registers an array of 16-byte
entries {flags, id, name, callback} as Storm command definitions
(storm-cmd.md "Register an array"). A null array takes the error reporter
FUN_0041c340 with code 0x57 - which stores it in DAT_007790f4 before
SetLastError - and answers 0; the null check comes before the count check, so
a null array with count 0 still reports. A non-null array with count 0
registers nothing and answers 1.

Otherwise each entry goes to FUN_006c4580 (register one definition, `ret 0x20`,
eight stack words) as FUN_006c4580(flags, id, name, 0, 0, 1, -1, callback):
the four entry dwords at +0, +4, +8 and +0xc between the constants. The loop
runs while an unsigned index is below count; the first registration answering
zero stops it and the function answers 0 with the entries before it already
registered, any other run answers 1. app_args_init (FUN_0044b6b0) is the only
caller: the eight entries at 0x6d5be8, each id -1 (storm-cmd.md).

The oracle plants both callees as hooks and fills an array of entry words
behind guard bands. It compares the ordered call log (every word FUN_006c4580
receives, and the error code), the answer in EAX and the span byte for byte -
the function only reads the array, so any write shows up. One case fails the
first registration and one a later one, which is what pins "stops at the first
failure" against running on.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C4E50
ERR_REPORTER = 0x41C340      # stdcall ret 4: stores the code, calls SetLastError
REGISTER_ONE = 0x6C4580      # stdcall ret 0x20: eight stack words
ERROR_NULL_ARRAY = 0x57
ENTRY_SIZE = 16
CAPACITY = 8                 # entries the oracle's array holds
GUARD = 64
SPAN = GUARD + CAPACITY * ENTRY_SIZE + GUARD
MASK = 0xFFFFFFFF
LIMIT = 200_000

MUTATIONS = (
    "null_array_not_an_error",       # a null array registers nothing and answers 1
    "empty_array_returns_zero",      # count 0 answers 0 instead of 1
    "first_failure_ignored",         # the loop runs past a failed registration
    "the_step_is_a_dword",           # entries read one dword apart, not four
    "the_callback_comes_from_the_name_slot",  # the name word passes as the callback
    "id_and_name_are_swapped",       # the log's id and name trade places
    "the_fixed_words_are_wrong",     # the constant 1 goes as 0
    "failure_answer_is_one",         # a failed registration still answers 1
)

Case = namedtuple("Case", "null count entries fail_at")


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


def sentinel(seed, size):
    """Non-zero filler, so a write anywhere in the span shows up."""
    return bytes(((i * 31 + seed) % 251) or 0x5B for i in range(size))


def pad_word(index, slot):
    """The deterministic filler of array words past the case's entries."""
    return 0x5A5A_0100 + index * 4 + slot


def array_words(case):
    """The CAPACITY entries of the array as dwords: the case's entry tuples,
    masked, then the padding. The model and the written image share this."""
    words = []
    for index in range(CAPACITY):
        for slot in range(4):
            if index < len(case.entries):
                words.append(case.entries[index][slot] & MASK)
            else:
                words.append(pad_word(index, slot))
    return tuple(words)


def entry_tuple(rng):
    """One random entry: varied flags and ids, a name word, a callback word."""
    return (rng.getrandbits(32),
            rng.choice((-1, -1, 0, 1, rng.getrandbits(31))),
            rng.getrandbits(32),
            rng.getrandbits(32))


def fixed_cases():
    """The cases that pin each claim; the mutation check has to catch its defects
    here so `--count 1` proves the same thing as the default run."""
    rng = random.Random(20261224)
    two = tuple(entry_tuple(rng) for _ in range(2))
    three = tuple(entry_tuple(rng) for _ in range(3))
    four = tuple(entry_tuple(rng) for _ in range(4))
    return [
        # a null array reports 0x57 and answers 0, whatever the count
        Case(True, 3, two, -1),
        Case(True, 0, two, -1),
        # a non-null empty array answers 1 without registering anything
        Case(False, 0, two, -1),
        # both entries register, in order, between the constants, and answer 1
        Case(False, 2, two, -1),
        # one entry on its own carries the same claim for a single registration
        Case(False, 1, three, -1),
        # the first registration fails: it stops there and answers 0
        Case(False, 3, three, 0),
        # a later one fails: the entries before it are registered, answer 0
        Case(False, 4, four, 2),
    ]


def random_cases(rng, n):
    """Random shapes: varied counts including zero and the capacity edge, a
    null array now and then, and failures at random positions or none."""
    out = []
    for _ in range(n):
        count = rng.choice((0, 1, 1, 2, 3, 5, CAPACITY - 1, CAPACITY))
        entries = tuple(entry_tuple(rng) for _ in range(count)) if count else ()
        fail_at = -1 if not count or rng.random() < 0.4 else rng.randrange(count)
        out.append(Case(rng.random() < 0.15, count, entries, fail_at))
    return out


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.state = None
        self.registrations = 0
        base = machine.alloc(SPAN)
        self.base = base
        machine.hook(ERR_REPORTER, self.on_error, 1)
        machine.hook(REGISTER_ONE, self.on_register, 8)

    def on_error(self, current):
        self.log.append(("error", current.arg(0) & MASK))
        return 0

    def on_register(self, current):
        self.registrations += 1
        args = tuple(current.arg(i) & MASK for i in range(8))
        self.log.append(("register",) + args)
        return 0 if self.state.fail_at == self.registrations - 1 else 1

    def image(self, case):
        """The bytes the span holds: guard bands around an array whose words are
        the case's entries and the padding. The call writes nothing to it."""
        body = bytearray()
        for word in array_words(case):
            body += word.to_bytes(4, "little")
        return sentinel(3, GUARD) + bytes(body) + sentinel(9, GUARD)

    def run(self, case):
        """One call against the real code. Returns ("ok", answer, log)."""
        machine = self.machine
        machine.mu.mem_write(self.base, self.image(case))
        self.log = []
        self.registrations = 0
        self.state = case
        entries = 0 if case.null else self.base + GUARD
        try:
            answer = machine.call(ADDR, entries, case.count, limit=LIMIT)
        except RuntimeError as err:
            raise Budget(str(err)) from None
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call did not stop at the return stub")
        return ("ok", answer, list(self.log))


def model(case, mutation):
    """What the call leaves, from the case's inputs alone.
    Returns (answer, log)."""
    words = array_words(case)

    def entry(index, step):
        start = index * step
        return tuple(words[start + k] for k in range(4))

    if case.null and mutation != "null_array_not_an_error":
        return (0, [("error", ERROR_NULL_ARRAY)])
    if case.count == 0:
        return (0 if mutation == "empty_array_returns_zero" else 1, [])

    log = []
    answer = 1
    for index in range(case.count):
        step = 1 if mutation == "the_step_is_a_dword" else 4
        flags, ident, name, callback = entry(index, step)
        if mutation == "id_and_name_are_swapped":
            ident, name = name, ident
        if mutation == "the_callback_comes_from_the_name_slot":
            callback = name
        marker = 0 if mutation == "the_fixed_words_are_wrong" else 1
        log.append(("register", flags, ident, name, 0, 0, marker, MASK, callback))
        if index == case.fail_at and mutation != "first_failure_ignored":
            answer = 1 if mutation == "failure_answer_is_one" else 0
            break
    return (answer, log)


def compare(rig, number, case, got, want):
    """got is Rig.run's result, want the model's. Raises on the first difference."""
    if got[1] != want[0]:
        raise SystemExit(f"case {number}: answer {got[1]:#x}, want {want[0]:#x}")
    if got[2] != want[1]:
        raise SystemExit(f"case {number}: call log {got[2]}, want {want[1]}")
    region = rig.machine.read(rig.base, SPAN)
    want_bytes = rig.image(case)
    if region != want_bytes:
        idx = next(k for k in range(len(region)) if region[k] != want_bytes[k])
        raise SystemExit(f"case {number}: memory differs at offset {idx:#x} of the span: "
                         f"got={region[idx]:#02x} want={want_bytes[idx]:#02x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    fixed = fixed_cases()
    rng = random.Random(args.seed)
    cases = list(fixed) + random_cases(rng, args.count - len(fixed))

    def check(number, case, mutation):
        got = rig.run(case)
        want = model(case, mutation)
        compare(rig, number, case, got, want)

    try:
        for number, case in enumerate(cases):
            check(number, case, None)
    except SystemExit:
        raise
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (scmd_register_array)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except Budget as err:
                    raise SystemExit(f"FAIL {err}") from None
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()