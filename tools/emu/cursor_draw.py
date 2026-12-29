#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's cursor draw, FUN_004684c0.

    cd tools/emu
    .venv/bin/python cursor_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004684c0

unnamed-frontier.md:83 lists this as `cursor_draw` and calls it an item cursor with "states
5..7"; what follows is the disassembly at 0x4684c0..0x4684be, the table it dispatches through
read out of the image, and each callee's stack cleanup measured, so a case can say which
calls run, in which order and with which registers.

Entry: no stack arguments (`RET`). The body reads six globals and both of its paths end at
the same epilogue.

```asm
004684c6  cmp dword ptr [0x7a6b08], 0 / je end       ; nothing up: the incoming EAX is the answer
004684d3  push esi / mov esi, [0x7a6abc]             ; what the cursor carries
          test esi, esi / je dispatch                ; a null one goes to the table
004684e2  cmp dword ptr [esi], 4 / jne dispatch      ; and so does anything but kind 4
004684eb  mov eax, [0x7a6af0] / cmp eax, 6 / jge dispatch
004684f9  cmp eax, 8 / jge dispatch                  ; reached only below 6 already
          the item path:
0046850a  call 0x681ef0                              ; memset(out=&request, 0, 0x48)
00468525  call 0x4dbb50                              ; (ECX &request, EDX what it carries) + six
                                                     ; words, RET 0x18; its answer decides
          test eax, eax / je end
0046853a  call 0x6001f0                              ; (ECX left as it was, stack &request, 0, 1)
                                                     ; RET 0xc; its answer decides
00468543  mov eax, [ebp - 0x10]                      ; the request's +0x3c; null is an error
0046854a  push 0x27d / call 0x408090                 ; the internal-error trio, then exit -1
0046856a  call 0x6018f0                              ; (that word on the stack) -> a size
0046857e  call 0x6018c0                              ; (ECX [0x7a6aac] - size/2, EDX the word)
                                                     ; with both words pushed; RET 4 leaves one of
                                                     ; them up, and 0x46ee80's RET 4 takes it
00468599  call 0x46ee80                              ; (ECX what it carries, EDX [0x7a6ab4] -
                                                     ; answer/2 + [0x7a6ab0]); its answer is EAX
dispatch:                                            ; 0x4685a3
004685a3  mov eax, [0x7a6adc] / lea ecx, [eax*8] / sub ecx, eax
004685b1  mov edx, dword ptr [ecx*4 + 0x712024]      ; a record's first word, records 0x1c apart
004685b8  call edx                                   ; ECX the record index * 7, EDX itself
```

The table at `0x712024` holds seven records (`0x712024`, `0x712040`, .. `0x7120cc` in the
image); their first words are `FUN_004683c0` for indices 0..5 and `FUN_00468460` for index 6,
and each record's second word is a cursor animation name: `buysell`, `protate`, `ppress`,
`orotate`, `ohand`, `grasp`, `Gaunt` (read at those addresses).

Two of the callees are hooked but their writes matter, so they are measured here too.
`FUN_004dbb50` stores its own stack words at `[ecx+0x34]`, `[ecx+0x40]`, `[ecx]` and the byte
at `+5` (0x4dbb56..0x4dbb67) before calling `FUN_004db7b0`, whose answer it returns; and
`FUN_006001f0` takes that request in its first stack word, zeroes its `+0x3c` (0x600225) and,
when `+0x34` is nonzero, stores `FUN_00601840`'s answer there (0x60022b). The word the caller
then reads at `[ebp-0x10]` is that same `+0x3c`, which is why a request it left empty is an
internal error.

Not traced: what each of those six globals is named in the source, and `FUN_006001f0`'s answer
when `+0x34` is zero (its long path at 0x60024a runs on, so the oracle takes that answer from
the case).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EBP,
                               UC_X86_REG_EDI, UC_X86_REG_ESI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4684C0

CURSOR_UP = 0x7A6B08                     # a cursor up at all
CARRIED = 0x7A6ABC                       # what the cursor carries, null when nothing
KIND_WORD = 4                            # the word that makes it an item
STATE = 0x7A6AF0                         # its state; below 6 keeps the item path
SCREEN_BASE = 0x7A6AAC                   # a screen coordinate, and ECX for the centring call
OFFSET_X = 0x7A6AB0
OFFSET_Y = 0x7A6AB4
STATE_INDEX = 0x7A6ADC                   # which record of the table to draw with
TABLE = 0x712024                         # seven records, 0x1c apart; their first word is one

FILL = 0x681EF0                          # (out, a byte, size) memset
BUILD = 0x4DBB50                         # (ECX &request, EDX what it carries) + six words
REQUEST_GATE = 0x6001F0                  # (stack: &request, 0, 1) with ECX left as it was
ASSERT_ADDRESS = 0x408090                # answers its own return address
INTERNAL_ERROR = 0x408A60                # the report of an internal error
EXIT_NOW = 0x681E09                      # exits with a word
CEL_SIZE = 0x6018F0                      # (a word on the stack) -> a size
CENTRE = 0x6018C0                        # (ECX, EDX a word) + two words -> half of something
ITEM_CEL_DRAW = 0x46EE80                 # (ECX what it carries, EDX a coordinate)

FRAME_SIZE = 0x4C                        # what `sub esp` makes room for; the request is inside it
REQUEST_SIZE = 0x48                      # the bytes memset covers
REQUEST_ID_OFFSET = 0x34                 # where the builder stores its first stack word
CEL_WORD_OFFSET = 0x3C                   # and where the gate stores what it resolved
ASSERT_LINE = 0x27D
EXIT_WORD = 0xFFFF_FFFF               # the -1 pushed at 0x468562, read back as this word
EMPTY_STRING = 0x6CC837
TRAMPOLINE = emu.STUB + 0x2000              # a hook of ours, clear of the stub slots

PATTERN = 0xCDCDCDCD                    # what an untouched frame word still reads as
FILL_BYTE = 0                            # and with what
ASSERT_REPORT = 0xA5A5_0001              # what the assert-address hook answers with
INTERNAL_ANSWER = 0xA5A5_0002            # and the report's
EAX_IN, EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0xBAD_F00D, 0x6162_6364, 0x7172_7374, 0x8182_8384, \
    0x4142_4344
CALL_LIMIT = 900

CLAIMS = (
    "cursor_flag_test_dropped",          # the [0x7a6b08] test at 0x4684c6 ignored
    "carried_null_treated_as_item",      # a null carried thing read for its kind word anyway
    "kind_word_test_dropped",            # [carried] not compared with 4
    "state_bound_five",                  # the state has to be below 5, not below 6
    "request_size_smaller",              # 0x44 bytes memset instead of 0x48
    "request_fill_byte_set",             # a nonzero byte filled in instead of zero
    "builder_first_word_set",            # a nonzero id pushed for the builder instead of zero
    "build_answer_forced",               # its answer taken as nonzero whatever it was
    "gate_words_swapped",                # the two words pushed for it exchanged
    "assert_line_wrong",                 # another line in the internal error
    "assert_trio_skipped",               # a null resolved word not reported
    "size_not_halved",                   # CEL_SIZE's answer used whole
    "centred_on_the_screen_base",        # OFFSET_X swapped for SCREEN_BASE in EDX
    "draw_pointer_from_the_index",       # ECX for the item draw taken from the table index
    "dispatch_index_off_by_one",         # the next record's first word
)


class CaseFailure(Exception):
    pass


def frame_base(case):
    """Where the request starts: past the callee's pushed EBP, at the bottom of its frame."""
    return case["entry_stack"] - 4 - FRAME_SIZE


def fill_value(byte):
    """What a byte fill leaves in each word."""
    return (byte & 0xFF) * 0x0101_0101


BUILD_WORDS = (0, 0, 0, None, 1, -1)         # what the caller pushes for the builder: a local's
                                             # address in the fourth slot, filled in per case

def item_path(case, claim=None):
    """The calls the item path makes once it is past the three tests."""
    log = []
    base = frame_base(case)
    size = REQUEST_SIZE - (4 if claim == "request_size_smaller" else 0)
    byte = 3 if claim == "request_fill_byte_set" else FILL_BYTE
    words = [(word if word is not None else case["entry_stack"] - 8) & 0xFFFFFFFF
             for word in BUILD_WORDS]     # the fourth slot is the caller's own [ebp-4]
    if claim == "builder_first_word_set":
        words[0] = case["request_id"]

    log.append(("zero", base, byte, size))
    log.append(("build", base, case["carried_block"]) + tuple(words))
    built = 1 if claim == "build_answer_forced" else case["build_answer"]
    if not built:
        return log, 0, ESI_IN                               # the bail restores it like any epilogue

    above = (0, 1) if claim != "gate_words_swapped" else (1, 0)   # the two words pushed for it
    log.append(("gate", base, base, base, above[0], above[1]))
    if not case["gate_answer"]:                         # 0x468541: its own answer takes it out too
        return log, 0, ESI_IN

    resolved = case["cel_word"]                       # what the gate leaves at request +0x3c
    word = resolved if resolved else fill_value(byte)
    if not resolved and claim != "assert_trio_skipped":
        line = ASSERT_LINE + (1 if claim == "assert_line_wrong" else 0)
        log.append(("assert_line", line))
        log.append(("report", EMPTY_STRING, ASSERT_REPORT))     # the string, then the line it read
        log.append(("exit_now", EXIT_WORD))   # 0x468562 pushes -1; the answer the exit hook gives
                                              # back is what 0x468569 pushes for the size call
        word = case["exit_answer"]                    # the exit hook's answer, pushed on below

    size_answer = case["size_answer"] * (2 if claim == "size_not_halved" else 1)
    half = size_answer // 2
    screen_word = (case["screen_base"] - half) & 0xFFFFFFFF
    log.append(("cel_size", word))
    log.append(("centre", screen_word, resolved, resolved, screen_word))
    coordinate_x = case["screen_base"] if claim == "centred_on_the_screen_base" else case["offset_x"]
    pointer = (case["state_index"] * 7) if claim == "draw_pointer_from_the_index" \
        else case["carried_block"]
    # 0x46858f halves the centring call's own answer for the item draw's Y, not that size again.
    log.append(("item_draw", pointer, (case["offset_y"] - case["centre_answer"] // 2
                                       + coordinate_x) & 0xFFFFFFFF))
    # The centring call takes two words and ends `ret 4`, so its first pushed word is still on the
    # stack when it returns; the item draw's own `ret 4` takes that word as its argument, which is
    # what balances the frame for the epilogue's `pop esi` at 0x46859e.
    return log, case["draw_answer"], ESI_IN


def model(case, claim=None):
    """The recorded calls, the answer and the ESI a run leaves, as a triple."""
    if not case["cursor_up"] or claim == "cursor_flag_test_dropped":
        return [], case["eax_in"], ESI_IN                   # nothing up: no register is touched

    carried = case["carried_block"]
    kind = case["kind_word"] if carried else case["floor_word"]
    item = bool(carried) and kind == KIND_WORD
    if claim == "carried_null_treated_as_item":
        item = True
    elif claim == "kind_word_test_dropped":
        item = bool(carried)
    below = 5 if claim == "state_bound_five" else 6
    if not (item and case["state"] < below):
        return dispatch(case, claim)
    return item_path(case, claim)


def dispatch(case, claim=None):
    """The table's own draw call: ECX the record index * 7 and EDX the pointer it loaded."""
    index = case["state_index"] + (1 if claim == "dispatch_index_off_by_one" else 0)
    return [("dispatch", index * 7, TRAMPOLINE)], case["dispatch_answer"], ESI_IN


def frame_after(case):
    """The words a run leaves in the frame: the pattern, then whatever was written over it."""
    base = frame_base(case)
    words = [PATTERN] * (FRAME_SIZE // 4)
    return base, words


class World:
    """Every callee recorded, with the two writes that matter done as game.exe does them."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.case = None
        machine.mu.mem_map(0, 0x1000)                      # a null carried thing still reads +0
        machine.w32(0, PATTERN)
        machine.hook(FILL, self.on_fill, 0)
        machine.hook(BUILD, self.on_build, 6)
        machine.hook(REQUEST_GATE, self.on_gate, 3)
        machine.hook(ASSERT_ADDRESS, self.on_assert_address, 0)
        machine.hook(INTERNAL_ERROR, self.on_internal_error, 0)   # it never returns in game.exe
        machine.hook(EXIT_NOW, self.on_exit_now, 1)
        machine.hook(CEL_SIZE, self.on_cel_size, 1)
        machine.hook(CENTRE, self.on_centre, 1)          # FUN_006018c0 ends `ret 4`
        machine.hook(ITEM_CEL_DRAW, self.on_item_draw, 1)     # and it ends `ret 4` like the last
        machine.hook(TRAMPOLINE, self.on_dispatch, 0)

    def build(self, case):
        """Lay out the globals and the carried thing, and fill the frame with the pattern."""
        self.case = case
        machine = self.machine
        base = frame_base(case)
        for slot in range(-6, FRAME_SIZE // 4 + 6):
            machine.w32(base + slot * 4, PATTERN)
        machine.w32(CURSOR_UP, case["cursor_up"])
        machine.w32(STATE, case["state"])
        machine.w32(SCREEN_BASE, case["screen_base"])
        machine.w32(OFFSET_X, case["offset_x"])
        machine.w32(OFFSET_Y, case["offset_y"])
        machine.w32(STATE_INDEX, case["state_index"])
        carried = machine.alloc(0x40) if case["carried"] else 0
        if carried:
            machine.w32(carried, case["kind_word"])
        machine.w32(CARRIED, carried)
        case["carried_block"] = carried

    def note(self, name, args):
        """Record one call with its arguments as words; a model's -1 is this same word."""
        self.calls.append((name,) + tuple(word & 0xFFFFFFFF for word in args))

    def on_fill(self, callee):
        """The memset: recorded, then done to the frame as game.exe does it."""
        out, byte, size = callee.arg(0), callee.arg(1), callee.arg(2)
        self.note("zero", (out, byte, size))
        for offset in range(0, size, 4):
            self.machine.w32(out + offset, fill_value(byte))
        return out

    def on_build(self, callee):
        """The builder: ECX the request and EDX what it carries, with its six words recorded."""
        self.note("build", (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX))
                 + tuple(callee.arg(index) for index in range(6)))
        identifier = callee.arg(0)
        if identifier:                                             # 0x4dbb56 stores it at +0x34
            self.machine.w32(callee.mu.reg_read(UC_X86_REG_ECX) + REQUEST_ID_OFFSET, identifier)
        return self.case["build_answer"]

    def on_gate(self, callee):
        """The gate: ECX left as it was, the request in EDX with two words pushed above it."""
        base = callee.arg(0)
        self.note("gate", (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX),
                           base, callee.arg(1), callee.arg(2)))
        self.machine.w32(base + CEL_WORD_OFFSET, 0)                # 0x600225 clears it first;
        # with +0x34 nonzero it stores FUN_00601840's answer there (0x60022b), and the long path
        # from 0x60024a is not traced, so both take this case's word.
        self.machine.w32(base + CEL_WORD_OFFSET, self.case["cel_word"])
        return self.case["gate_answer"]

    def on_assert_address(self, callee):
        """The assert's own line: its word stays up for the report below it (0x468554)."""
        self.note("assert_line", (callee.arg(0),))
        return ASSERT_REPORT

    def on_internal_error(self, callee):
        """The report of an internal error; game.exe never comes back from it."""
        self.note("report", (callee.arg(0), callee.arg(1)))      # the string first, then the line
        return INTERNAL_ANSWER

    def on_exit_now(self, callee):
        """Leaving the program with a word."""
        self.note("exit_now", (callee.arg(0),))
        return self.case["exit_answer"]

    def on_cel_size(self, callee):
        """A size asked for from the resolved word."""
        self.note("cel_size", (callee.arg(0),))
        return self.case["size_answer"]

    def on_centre(self, callee):
        """The centring call: ECX and EDX in registers and the same two words below them."""
        self.note("centre", (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX),
                             callee.arg(0), callee.arg(1)))
        return self.case["centre_answer"]

    def on_item_draw(self, callee):
        """The item's cel: ECX what it carries and EDX the coordinate."""
        self.note("item_draw", (callee.mu.reg_read(UC_X86_REG_ECX),
                                callee.mu.reg_read(UC_X86_REG_EDX)))
        return self.case["draw_answer"]

    def on_dispatch(self, callee):
        """The table's own draw: ECX the record index * 7 and EDX the pointer it loaded."""
        self.note("dispatch", (callee.mu.reg_read(UC_X86_REG_ECX),
                               callee.mu.reg_read(UC_X86_REG_EDX)))
        return self.case["dispatch_answer"]


def describe(case):
    """A line saying which case failed."""
    return (f"up {bool(case['cursor_up'])}, carried {bool(case['carried'])}, "
            f"kind {case['kind_word']}, state {case['state']}")


def make(**overrides):
    """One case over the shared shape."""
    case = {"cursor_up": 1, "carried": 1, "kind_word": KIND_WORD, "state": 3,
            "screen_base": 0x2C0, "offset_x": 0x140, "offset_y": 0xB8, "state_index": 2,
            "request_id": 0x21, "cel_word": 0x1_0000, "build_answer": 1, "gate_answer": 1,
            "size_answer": 0x40, "centre_answer": 0x20,
            "draw_answer": 0x77_0000, "dispatch_answer": 0x33_0000, "exit_answer": 0xE7,
            "floor_word": PATTERN, "eax_in": EAX_IN}
    case.update(overrides)
    return case


def fixed_cases():
    """Each way out of the three tests, both sides of the state bound and the error's word."""
    return [
        ("no cursor up", make(cursor_up=0)),
        ("a cursor with nothing carried", make(carried=0)),
        ("something that is not an item", make(kind_word=7)),
        ("an item one below the state bound", make(state=5, cel_word=0x2_0000)),
        ("an item below it", make()),
        ("the state past the bound", make(state=6)),
        ("the builder that answers zero", make(build_answer=0)),
        ("the gate that answers zero", make(gate_answer=0)),
        ("a request the builder leaves empty", make(request_id=0)),
        ("a request whose word the gate leaves null", make(cel_word=0)),
    ]


def random_cases(rng, count):
    """Random flags, states and words."""
    cases = []
    for number in range(count):
        case = make(cursor_up=rng.choice([1, 1, 0]), carried=rng.choice([1, 1, 0]),
                    kind_word=rng.choice([KIND_WORD, KIND_WORD, rng.randrange(0x20)]),
                    state=rng.choice([rng.randrange(0, 12), -1, 5]),
                    screen_base=rng.randrange(0x80, 0x400), offset_x=rng.randrange(0, 0x300),
                    offset_y=rng.randrange(0, 0x200), state_index=rng.randrange(0, 7),
                    request_id=rng.choice([0x21, 0, rng.randrange(0x100)]),
                    cel_word=rng.choice([0x1_0000, 0, rng.randrange(0x40_0000)]),
                    build_answer=rng.choice([1, 1, 0]), gate_answer=rng.choice([1, 1, 0]),
                    size_answer=rng.randrange(0, 0x80) | 1,
                    centre_answer=rng.randrange(0, 0x40), draw_answer=rng.randrange(0x40_00_0000),
                    dispatch_answer=rng.randrange(0x40_00_0000), exit_answer=rng.randrange(0x100),
                    eax_in=rng.randrange(0x40_00_0000))
        cases.append((f"random {number}", case))
    return cases


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent one when a claim is given."""
    world.calls.clear()
    case["entry_stack"] = emu.STACK + emu.STACK_SIZE - 0x1000 - 4
    world.build(case)
    machine.w32(TABLE + case["state_index"] * 0x1C, TRAMPOLINE)
    calls, want_answer, want_esi = model(case, claim)
    answer = machine.call(ADDR, limit=CALL_LIMIT, ecx=0, edx=0,
                          regs={"eax": case["eax_in"], "ebx": EBX_IN, "esi": ESI_IN,
                                "edi": EDI_IN, "ebp": EBP_IN})
    diffs = []
    if world.calls != calls:
        for index, (got, want) in enumerate(zip(world.calls, calls)):
            if got != want:
                diffs.append(f"call {index} {got} wants {want}")
                break
        else:
            diffs.append(f"{len(world.calls)} calls recorded, the model wants {len(calls)}")
    if answer != (want_answer & 0xFFFFFFFF):
        diffs.append(f"the answer was {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    for register, want_value in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, want_esi),
                                 (UC_X86_REG_EDI, EDI_IN), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register {register:#x} moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))


def main():
    parser = argparse.ArgumentParser(description="the cursor draw of game.exe")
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
    print(f"ok: {len(cases)} cases for FUN_004684c0 cursor_draw")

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
            print(f"caught FUN_004684c0.{claim} — {found}")
        print("mutants ok")


if __name__ == "__main__":
    main()