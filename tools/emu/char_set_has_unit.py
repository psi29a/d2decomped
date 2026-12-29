#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's character set membership, FUN_00527090.

    cd tools/emu
    .venv/bin/python char_set_has_unit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00527090

tbl-strings.md:120 calls this "ECX narrow set of at most 20 characters, stack a 16-bit unit
pointer; `ret 4`: 1 when the unit is one of the set's characters (widened byte by byte)". What
follows is the disassembly at 0x527090..0x52718f and what the emulator measures out of it, so a
case can say which units survive the copy and where the terminating zero lands.

```asm
00527093  sub esp, 0x2c / [ebp-4] = [0x749de0] ^ ebp   ; the stack cookie, one word above the buffer
005270a2..005270bd  ten words at [ebp-0x2c] .. [ebp-8] zeroed    ; a 20-unit wide buffer
005270c0  dl = [ecx + eax] / test dl, dl / je done       ; widened five characters at a time
005270cb  mov word ptr [ebp + eax*2 - 0x2c], dx         ; and a NUL ends the copy where it stands
          ... four more pairs of loads and stores ...
00527114  add eax, 5 / cmp eax, 0x14 / jl loop         ; and twenty characters end it too
00527130  cmp byte ptr [eax + ecx], 0                  ; is there another character left?
00527136  mov word ptr [ebp + eax*2 - 0x2e], 0 / jmp wide   ; yes: the zero goes one unit below it,
0052713f  mov word ptr [ebp + eax*2 - 0x2c], 0              ; no: at it
          wide:
00527146  lea ecx, [ebp - 0x2c] / call 0x526800         ; wide_length of the buffer itself
0052714e  xor ecx, ecx / test eax, eax / jle not_member  ; an empty set holds nothing
00527154  mov edx, [ebp + 8] / movzx edx, word ptr [edx] ; the unit asked about
00527160  cmp dx, word ptr [ebp + ecx*2 - 0x2c] / je member
00527167  add ecx, 1 / cmp ecx, eax / jl loop          ; over wide_length's count only
          not_member: xor al, al -> __security_check_cookie -> ret 4
          member:     mov al, 1     -> the same check   -> ret 4
```

Measured in the emulator (`tools/emu/char_set_has_unit.py`), for sets of 0..40 characters and
units `0`, above `0xff` and inside the set:

| The set | Units kept | Where the zero lands | The cookie |
|---|---|---|---|
| under 20 characters | them all, widened byte by byte (`movzx`, so a byte above `0x80` widens to itself) | at unit `len`, inside the buffer | intact |
| exactly 20 | all 20 | at unit 20, which is the cookie word's low half | **mismatch** |
| over 20 | the first 19 only | at unit 19 | intact |

A set of exactly 20 characters therefore writes two bytes past the end of its own buffer and
`__security_check_cookie` (`FUN_00681a48`, which compares ECX with `[0x749de0]`) fails on the way
out; in game.exe that is the stack-buffer-overrun handler at `0x6889d6`. A longer set loses its
twentieth character instead, so membership is decided against 19 of them. bugs.md row 170 has the
former.

`FUN_005272b0` (`label_compose`, names.tsv) is the only caller, at `0x52745e` (XrefsTo, measured
2026-12-23), and it passes the table `0x6e038c` ("aeiou") — short enough that neither of those two
rows is reached from there.

Not traced: what the source declares the buffer's length as, which decides whether the twenty-
character row is an off-by-one or a clamp written badly.
"""
import argparse
import hashlib
import random
from pathlib import Path
from struct import pack, unpack_from

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x527090

COOKIE_WORD = 0x749DE0                       # __security_check_cookie compares with this word
COOKIE_CHECK = 0x681A48                      # and jumps to the overrun handler when it differs
WIDE_LENGTH_LIMIT = 40                       # how far wide_length could read past the buffer

BUFFER_UNITS = 20                            # the ten zeroed words, so 40 bytes
ARGUMENTS = 1                                # one stack word: a pointer to the unit
PATTERN = 0xCDCDCDCD                         # what an untouched frame word still reads as
EAX_IN, EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0xBAD_F00D, 0x6162_6364, 0x7172_7374, 0x8182_8384, \
    0x4142_4344
COOKIE_MATCH = "cookie match"                # what the check reports on each path
COOKIE_MISMATCH = "cookie mismatch"          # and on the one that fails
CALL_LIMIT = 400

CLAIMS = (
    "byte_sign_extended",                    # a byte above 0x80 widened through a signed load
    "copy_limit_one_lower",                # the copy loop stopping one character early
    "twenty_second_character_kept",          # a longer set keeping its twentieth character
    "terminator_at_the_index",               # the longer set terminating where the short one does
    "prezero_dropped",                       # the buffer's ten words left as they were found
    "empty_set_answers_one",                 # a zero-length wide string holding something
    "length_check_dropped",                  # the comparison with wide_length's answer removed
    "unit_read_as_a_byte",                   # the asked-about unit narrowed to its low byte
    "first_unit_only",                       # the scan stopping after one comparison
    "membership_inverted",                   # 1 for a unit that is not in the set
    "answer_always_one",                     # the set never deciding anything
    "cookie_word_left_alone",                # the twenty-character case not reaching the check
)


class CaseFailure(Exception):
    pass


def frame_ebp():
    """EBP once game.exe's `push ebp` has run: the arguments sit above it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENTS + 2)


def frame_base():
    """Where the wide buffer starts; two bytes below it are what an overrun reaches."""
    return frame_ebp() - 0x2C


def extended(value, claim=None):
    """One character widened the way a load would widen it: `movzx` keeps its own value."""
    if claim == "byte_sign_extended" and value >= 0x80:
        return value - 0x100
    return value


def copy_limit(claim=None):
    """The copy loop's bound: twenty characters, or one fewer for a planted bound."""
    return BUFFER_UNITS - 1 if claim == "copy_limit_one_lower" else BUFFER_UNITS


def zero_index(case, claim=None):
    """The unit the terminating zero lands in; `BUFFER_UNITS` is the cookie word's low half.

    game.exe writes it one unit below the index when the set was longer than its bound, so a
    twenty-character set is the only length whose zero leaves the buffer.
    """
    limit = copy_limit(claim)
    if claim == "terminator_at_the_index":
        return min(len(case["set"]), BUFFER_UNITS)
    kept = min(len(case["set"]), limit)
    return kept - 1 if len(case["set"]) > limit else kept


def survivor_count(case, claim=None):
    """How many units `wide_length` finds in the buffer afterwards."""
    stop = zero_index(case, claim)
    return BUFFER_UNITS if claim == "length_check_dropped" else stop


def frame_words(case, claim=None):
    """The twenty units and the cookie word's halves as a run leaves them."""
    kept = min(len(case["set"]), copy_limit(claim))
    units = [extended(byte, claim) & 0xFFFF for byte in case["set"][:kept]]
    stop = zero_index(case, claim)
    words = [PATTERN & 0xFFFF if claim == "prezero_dropped" else 0] * BUFFER_UNITS
    for index, unit in enumerate(units):
        words[index] = unit
    if stop < BUFFER_UNITS:
        words[stop] = 0
    # The word above the buffer is the cookie xored with EBP, which is what the check compares.
    stored = case["cookie"] ^ frame_ebp()
    return words + [0 if stop >= BUFFER_UNITS else stored & 0xFFFF, (stored >> 16) & 0xFFFF]


def membership(case, claim=None):
    """Whether game.exe answers 1 for this unit, over the units that survived."""
    count = survivor_count(case, None)
    units = [extended(byte) for byte in case["set"][:count]]
    asked = case["unit"] & 0xFFFF
    found = any(unit == asked for unit in units)
    if claim is None:
        return found
    if claim == "byte_sign_extended":
        return any(extended(byte, claim) == asked for byte in case["set"][:count])
    if claim == "twenty_second_character_kept":
        return any(extended(byte) == case["unit"] & 0xFFFF for byte in case["set"])
    if claim == "unit_read_as_a_byte":
        return any(unit == asked & 0xFF for unit in units)
    if claim == "first_unit_only":
        return bool(units[:1]) and units[0] == (case["unit"] & 0xFFFF)
    if claim == "length_check_dropped":
        words = frame_words(case, None)[:BUFFER_UNITS]
        return any(unit == case["unit"] & 0xFFFF for unit in words)
    if claim == "empty_set_answers_one":
        return True if not units else found
    if claim == "answer_always_one":
        return True
    if claim == "membership_inverted":
        return not found
    return found


def model(case, claim=None):
    """The frame words a run leaves, the answer and what the cookie check reports."""
    stop = zero_index(case, claim)
    mismatch = stop >= BUFFER_UNITS and claim != "cookie_word_left_alone"
    return (frame_words(case, claim), 1 if membership(case, claim) else 0,
            COOKIE_MISMATCH if mismatch else "cookie match")


class World:
    """Records whether the stack cookie check passes and reads the frame afterwards."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.case = None
        machine.hook(COOKIE_CHECK, self.on_cookie_check, 0)

    def build(self, case):
        """Plant the frame with the pattern and hand game.exe its two pointers."""
        self.case = case
        case["cookie"] = self.machine.r32(COOKIE_WORD)
        base = frame_base()
        for offset in range(-4, (BUFFER_UNITS + 1) * 2, 4):     # the two bytes under it as well
            self.machine.w32(base + offset, PATTERN)
        case["set_pointer"] = self.machine.put(case["set"])
        unit_word = self.machine.alloc(8)
        self.machine.mu.mem_write(unit_word, pack("<H", case["unit"]) + pack("<I", PATTERN))
        case["unit_pointer"] = unit_word

    def on_cookie_check(self, callee):
        """The stack cookie check: ECX against the word at 0x749de0."""
        got = callee.mu.reg_read(UC_X86_REG_ECX)
        answer = callee.mu.reg_read(UC_X86_REG_EAX)
        matched = got == self.machine.r32(COOKIE_WORD)
        self.log.append(("cookie", COOKIE_MATCH if matched else COOKIE_MISMATCH))
        return answer

    def frame_after(self):
        """The buffer and the cookie word as the run left them."""
        return list(unpack_from("<22H", self.machine.read(frame_base(), BUFFER_UNITS * 2 + 4)))


def describe(case):
    """A line saying which case failed."""
    return f"set {case['set']!r}, unit {case['unit']:#06x}"


def make(**overrides):
    """One case over the shared shape."""
    case = {"set": b"aeiou", "unit": 0x75}
    case.update(overrides)
    return case


def fixed_cases():
    """A member, a non-member, both ends of the copy limit and an empty set."""
    return [
        ("a unit in the set", make()),
        ("a unit above the set", make(unit=0x76)),
        ("the empty set", make(set=b"")),
        ("a single character", make(set=b"x", unit=0x78)),
        ("a byte above 0x80", make(set=b"\xc3\xe9", unit=0xC3)),
        ("nineteen characters", make(set=b"a" * 19, unit=0x61)),
        ("twenty characters", make(set=b"a" * 20, unit=0x61)),
        ("twenty-one characters", make(set=b"a" * 21, unit=0x61)),
        ("a longer set whose dropped character is asked about",
         make(set=b"abcdefghijklmnopqrstu", unit=0x74)),
        ("a unit whose high byte is not in the set", make(set=b"aeiou", unit=0x175)),
        ("a unit of zero", make(unit=0)),
    ]


def random_cases(rng, count):
    """Random sets and units."""
    cases = []
    for number in range(count):
        length = rng.choice([rng.randrange(0, 24), rng.randrange(0, 3)])
        alphabet = rng.choice([b"aeiou", b"abcdefghijklmnopqrstuvwxyz", bytes(range(1, 0x80))])
        cases.append((f"random {number}", make(
            set=bytes(rng.choice(alphabet) for _ in range(length)),
            unit=rng.choice([rng.randrange(0, 0x100), rng.randrange(0x4E00, 0x4E00 + 8)]))))
    return cases


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent one when a claim is given."""
    world.log.clear()
    case["claim"] = claim
    world.build(case)
    want_words, want_answer, want_cookie = model(case, claim)
    answer = machine.call(ADDR, case["unit_pointer"], limit=CALL_LIMIT, ecx=case["set_pointer"],
                          edx=0, regs={"eax": EAX_IN, "ebx": EBX_IN, "esi": ESI_IN,
                                       "edi": EDI_IN, "ebp": 0})
    diffs = []
    got_words = world.frame_after()
    if got_words != list(want_words):
        for index, (got, want) in enumerate(zip(got_words, want_words)):
            if got != want:
                diffs.append(f"frame unit {index} is {got:#06x}, the model wants {want:#06x}")
                break
        else:
            diffs.append(f"{len(got_words)} frame words read, the model wants {len(want_words)}")
    if answer != (want_answer & 0xFFFF):
        diffs.append(f"the answer was {answer}, the model wants {want_answer}")
    if world.log != [("cookie", want_cookie)]:
        diffs.append(f"the cookie check reported {world.log}, the model wants [('cookie', "
                     f"{want_cookie!r})]")
    for register, want_value in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN),
                                 (UC_X86_REG_EDI, EDI_IN)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register {register:#x} moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))


def main():
    parser = argparse.ArgumentParser(description="the character set membership of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    fixed = fixed_cases()
    cases = fixed + random_cases(random.Random(args.seed), max(0, args.count - len(fixed)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_00527090 char_set_has_unit")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = f"case {number} {name}: {err}"
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00527090.{claim} — {found}")
        print("mutants ok")


if __name__ == "__main__":
    main()