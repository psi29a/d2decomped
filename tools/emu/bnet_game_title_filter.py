# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00442b20 (bnet_game_title_filter) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bnet_game_title_filter.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00442b20

FUN_00442b20(name), plain `ret`, no stack argument, answers 1 to refuse a
Battle.net game-list entry by its name's first character (chatdlg.md's table;
the callers are the list builders FUN_004438e0 at 0x4439b1 and FUN_00444e70
at 0x444f8f, XrefsTo measured 2026-12-24). It reads one byte of the name and
one word of the frontend record DAT_0077bbd8: the title bits at +0x1ef give
t = ((word >> 8) & 0x1f) / 5 + 1 through the 0x66666667 magic, and bit 2 of
the same word picks the refusal rule - with the bit set a name is refused
when its first byte c reads below '3' or c - '3' is above t, without it when
c - '0' is above t; both comparisons are signed, so a byte below '0' passes
the second rule. Only the first byte of the name and that one word are read;
the function writes nothing.

The oracle plants the frontend record and a guarded string in allocated
memory, points DAT_0077bbd8 at it and calls with ECX at the string. It
compares the answer in EAX and the whole world byte for byte - a write
anywhere shows up. Fixed cases pin the bit-13-excluded title range, the /5
division, the bit-2 switch between the two rules, the '3' window edge with
its strict above test, the tested byte being the name's first one, the
signed-below-'0' pass and a record word read two bytes off; every mutation
must be caught by a fixed case, so `--count 1` proves the same thing as the
default run.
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
ADDR = 0x442B20
G_FRONT_RECORD = 0x0077BBD8     # DAT_0077bbd8, the frontend record (chatdlg.md)
TITLE_WORD = 0x1EF              # the record's title/product word
REC_SIZE = 0x200                # the planted record covers the word and its neighbours
NEIGHBOR_OFF = TITLE_WORD + 4   # the word after it: the wrong-offset twin
GUARD = 64
MASK = 0xFFFFFFFF
LIMIT = 50_000

REC_OFF = 0
STR_OFF = REC_SIZE + GUARD
WORLD_SIZE = STR_OFF + 16 + GUARD

MUTATIONS = (
    "the_title_shift_takes_the_wrong_bits",   # bits 9..13 instead of 8..12
    "the_title_division_is_a_plus_one",      # t = x + 1, no division by five
    "the_bit_two_test_moves_to_bit_five",    # bit 5 picks the rule instead of bit 2
    "the_reject_window_opens_at_four",       # the set-bit window starts below '4'
    "the_second_byte_of_the_string_is_tested",  # the name's second byte decides
    "the_answers_are_swapped",               # refuse answers 0, accept answers 1
    "the_comparison_goes_unsigned",          # a negative delta no longer passes
    "the_record_word_offset_moves_by_two",   # the word at +0x1f3 is read instead
)

Case = namedtuple("Case", "word name")


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


def sentinel(seed, size):
    """Non-zero filler, so a write anywhere in the world shows up."""
    return bytes(((i * 31 + seed) % 251) or 0x5B for i in range(size))


def neighbor(word):
    """The deterministic twin word planted after the title word."""
    return (word ^ 0x5A5A) & 0xFFFF


def model(case, mutation):
    """The refusal answer under a mutation; False is accept."""
    word = neighbor(case.word) if mutation == "the_record_word_offset_moves_by_two" \
        else case.word
    shift = 9 if mutation == "the_title_shift_takes_the_wrong_bits" else 8
    title = (word >> shift) & 0x1F
    span = title + 1 if mutation == "the_title_division_is_a_plus_one" else title // 5 + 1
    bit = word & (0x20 if mutation == "the_bit_two_test_moves_to_bit_five" else 0x4)
    name = case.name
    c = name[1] if mutation == "the_second_byte_of_the_string_is_tested" else name[0]
    unsigned = mutation == "the_comparison_goes_unsigned"
    if bit:
        base = 0x34 if mutation == "the_reject_window_opens_at_four" else 0x33
        delta = (c - base) & MASK if unsigned else c - base
        refuse = c < base or delta > span
    else:
        delta = (c - 0x30) & MASK if unsigned else c - 0x30
        refuse = delta > span
    answer = int(refuse)
    return 1 - answer if mutation == "the_answers_are_swapped" else answer


def fixed_cases():
    return [
        # the title range stops at bit 12: bit 13 belongs to no shift, c='6'
        # refuses against t=2 but passes a bits-9..13 span of 4
        Case((7 << 8) | (1 << 13) | 0x4, b"6\x00"),
        # no title division: a plain plus one would pass c='5' at t=8
        Case(7 << 8, b"5\x00"),
        # bit 2, not bit 5, picks the rule: the set-bit window accepts '8',
        # the clear-bit rule would refuse it
        Case((30 << 8) | 0x4, b"8\x00"),
        # the set-bit window opens at '3': c='3' passes a base of one below it
        Case((2 << 8) | 0x4, b"3\x00"),
        # the tested byte is the first one: '4' passes where the second byte's
        # '9' refuses
        Case((2 << 8) | 0x4, b"49\x00"),
        # signed comparisons: a space reads below '0' and passes the clear-bit
        # rule, an unsigned comparison would refuse it
        Case(2 << 8, b" \x00"),
        # the twin word at +0x1f3 answers a different verdict than the title
        # word itself: c='5' refuses t=1 where the twin's span is 6
        Case(0x4, b"5\x00"),
        # the strict-above edge: c - '3' equal to t passes at t=2
        Case((7 << 8) | 0x4, b"5\x00"),
    ]


CHARS = bytes(range(0x20, 0x7F))


def random_case(rng):
    """Random shapes: words mixing the two rule bits and the title range with
    plain randomness, names of two to eight printable bytes so every byte can
    be the tested one."""
    if rng.random() < 0.5:
        word = (rng.randrange(0x20) << 8) | rng.choice((0x0, 0x4, 0x20, 0x24)) \
            | rng.getrandbits(3) << 13
    else:
        word = rng.getrandbits(16)
    name = bytes(rng.choice(CHARS) for _ in range(rng.randrange(2, 9)))
    return Case(word, name + b"\x00")


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.base = machine.alloc(WORLD_SIZE)
        machine.w32(G_FRONT_RECORD, self.base + REC_OFF)

    def image(self, case):
        """The world before the call: sentinel everywhere, the title word and
        its deterministic twin in the record, the name past the guard band."""
        mem = bytearray(sentinel(17, WORLD_SIZE))
        mem[TITLE_WORD:TITLE_WORD + 2] = (case.word & 0xFFFF).to_bytes(2, "little")
        mem[NEIGHBOR_OFF:NEIGHBOR_OFF + 2] = neighbor(case.word).to_bytes(2, "little")
        mem[STR_OFF:STR_OFF + len(case.name)] = case.name
        return bytes(mem)

    def run(self, case):
        """One call against the real code. Returns (post-image, pre-image, EAX)."""
        machine = self.machine
        pre = self.image(case)
        machine.mu.mem_write(self.base, pre)
        try:
            ret = machine.call(ADDR, ecx=self.base + STR_OFF, limit=LIMIT)
        except RuntimeError as err:
            raise Budget(str(err)) from None
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call did not stop at the return stub")
        return machine.read(self.base, WORLD_SIZE), pre, ret


def compare(number, case, post, pre, ret, mutation):
    """The answer and the untouched world against the model's."""
    want = model(case, mutation)
    if ret != want:
        raise SystemExit(f"case {number}: word {case.word:#06x} name {case.name!r}: "
                         f"answer differs: got {ret} want {want}")
    if post != pre:
        idx = next(k for k in range(len(post)) if post[k] != pre[k])
        raise SystemExit(f"case {number}: world differs at offset {idx:#x}: "
                         f"got={post[idx]:#02x} want={pre[idx]:#02x}")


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
    cases = list(fixed) + [random_case(rng) for _ in range(max(args.count - len(fixed), 0))]

    def check(number, case, mutation):
        post, pre, ret = rig.run(case)
        compare(number, case, post, pre, ret, mutation)

    try:
        for number, case in enumerate(cases):
            check(number, case, None)
    except SystemExit:
        raise
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (bnet_game_title_filter)")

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