# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's composite setter FUN_005052f0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python composite_set_18.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 005052f0

    005052f0  PUSH EBP
    005052f1  MOV EBP,ESP
    005052f3  MOV EAX,dword ptr [EBP + 0x8]       ; the first stack word, a composite
    005052f6  TEST EAX,EAX
    005052f8  JNZ 0x00505319
    005052fa  PUSH 0xd8c                          ; null: the assert helper, line 3468
    005052ff  CALL 0x00408090
    00505304  PUSH EAX
    00505305  PUSH 0x6cc837                       ; and the empty string it names
    0050530a  CALL 0x00408a60
    0050530f  ADD ESP,0xc                         ; those three words go together
    00505312  PUSH -0x1
    00505314  CALL 0x00681e09                     ; and the game stops there
    00505319  MOV ECX,dword ptr [EBP + 0xc]       ; the second stack word, the value
    0050531c  MOV dword ptr [EAX + 0x18],ECX      ; stored as it came, no clamp and no test
    0050531f  POP EBP
    00505320  RET 0x8

(`Disasm 005052F0..00505340`, 80 bytes, read on 2026-12-21; the next entry starts at 0x505330.)
Two stack words and `RET 8`: the first is the composite, fatal when null with exit(-1) at line
0xd8c, the second a dword written to the composite's +0x18 exactly as handed over — the value is
never clamped or compared, which is what tells this entry apart from `composite_set_frame`
(FUN_00505260, whose next word it shares a report with) and from `composite_set_14`
(FUN_005052b0, +0x14, line 0xd81). On the path that stores, EAX still holds the composite it was
given, so that is what comes back.

The report's three calls are the assert pair used across game.exe: `FUN_00408090` takes a line
number and answers a token, `FUN_00408a60` takes that token and a text (`0x6cc837`, the empty
string, as elsewhere), and `FUN_00681e09` ends the game on -1. Neither of the first two removes its
words; the `ADD ESP,0xc` after them is what does.

names.tsv:1800 and src-frontier.md:150 name this `composite_set_18`. `XrefsTo 005052f0` lists five
sites and game-calls.tsv carries all five (the two doc rows that say "only caller FUN_004380f0"
predate them): `FUN_004380f0` at 0x4381e4, `FUN_00438560` at 0x438672, `FUN_00439210` at 0x4395a0,
`FUN_0043dc50` at 0x43dcb5 and `FUN_00449050` at 0x4491fe. Each pushes the figure's composite —
`[ESI + 0x338]`, or `[0x77bbfc]` in the last two — under a word that is 0x23b at three of them,
0x172 at one and a local at another (`Disasm 004381B0..00438200` and its four neighbours). Those
are the words the fixed cases use.

A case lays out a composite block pattern-filled with distinct sentinels at +0xc, +0x14 (what
`composite_set_14` writes), +0x18 and +0x1c, so an entry that wrote one of its neighbours' words
shows up in the bytes. The observables are the ordered report log for a case that stops, whether it
stopped, EAX at the end, every byte of the block and ECX/EDX plus EBX/ESI/EDI/EBP/ESP/EIP on one
that returns. `RET 8` takes both words, so ESP comes back where it was found. `--mutation-check`
plants one defect at a time in the model: `null_check_dropped`, `fatal_line_off_by_one`,
`exit_value_zeroed`, `line_helper_skipped`, `report_skipped`, `report_text_wrong`,
`value_not_stored`, `store_at_plus_0x14`, `store_at_plus_0x1c`, `stores_first_argument`,
`answer_is_the_value` and `callee_keeps_the_words`.

A case that stops ends inside the report, so only the log, the stop itself, EAX and the block are
compared for it; the registers of a call that never returns are the stub's own business.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5052F0
LINE_HELPER = 0x408090            # (one stack word, a line number); a bare RET
REPORT = 0x408A60                 # (two stack words, a text and a token); a bare RET
FATAL_EXIT = 0x681E09             # one stack word; the game does not come back
NULL_LINE = 0xD8C                 # the line constant of this entry
EMPTY_TEXT = 0x6CC837             # the text the report names
FRAME_OFF = 0xC                   # words beside +0x18, planted so a wrong offset shows
NEIGHBOUR_OFF = 0x14              # what composite_set_14 writes
FIELD_OFF = 0x18                  # where the value lands
BELOW_OFF = 0x1C
BLOCK_SIZE = 0x80

MASK32 = 0xFFFFFFFF
STOPPED_VALUE = -1 & MASK32       # what the game is told to stop with
LINE_ANSWER = 0xCAFE0001          # what the line helper answers for one case
REPORT_ANSWER = 0xF00DBEEF        # and what the report answers, which EAX then holds
# The planted words, all different so a neighbour's write cannot be mistaken for this one's.
FRAME_WORD = 0x172                # one of the constants a caller passes
NEIGHBOUR_WORD = 0xCAFEF00D       # what composite_set_14 left there
FIELD_WORD = 0xFEEDFACE           # whatever an earlier store left in +0x18
BELOW_WORD = 0xFACEFEED
# Registers a caller leaves behind. This function saves none of them but EBP, which it restores.
INCOMING_EAX = 0x1D2ADA
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x5052F0A
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0xBEEFBAAD


class Fatal(Exception):
    """Raised by the hooked exit, so a report ends the call as it does in the game."""


def fill(size, step):
    """The bytes a composite holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


def fixture():
    """A composite block's bytes before the call: pattern, then the words beside +0x18."""
    data = bytearray(fill(BLOCK_SIZE, 0x2A))
    for offset, word in ((FRAME_OFF, FRAME_WORD), (NEIGHBOUR_OFF, NEIGHBOUR_WORD),
                         (FIELD_OFF, FIELD_WORD), (BELOW_OFF, BELOW_WORD)):
        data[offset:offset + 4] = (word & MASK32).to_bytes(4, "little")
    return bytes(data)


class Case:
    """The value handed over and whether the composite pointer is null."""

    def __init__(self, value=0x23B, null_composite=False):
        self.value = value & MASK32
        self.null_composite = null_composite

    def __repr__(self):
        composite = "null" if self.null_composite else "a block"
        return f"{composite}, value={self.value:#x}"


class Rig:
    """One emulator; the three report calls are hooked and the exit stops the run."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = ()
        self.stopped = False
        # Neither helper removes its words, so nstack is 0 for both; the exit takes its -1.
        self.machine.hook(LINE_HELPER, lambda current: self.on_line(current), 0)
        self.machine.hook(REPORT, lambda current: self.on_report(current), 0)
        self.machine.hook(FATAL_EXIT, lambda current: self.on_exit(current), 1)

    def on_line(self, machine):
        self.events += (("line", machine.arg(0)),)
        return LINE_ANSWER

    def on_report(self, machine):
        self.events += (("report", machine.arg(0), machine.arg(1)),)
        return REPORT_ANSWER

    def on_exit(self, machine):
        self.events += (("exit", machine.arg(0)),)
        self.stopped = True
        raise Fatal()

    def run(self, case):
        """Lay out the composite and call FUN_005052f0 with it."""
        machine = self.machine
        composite = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(composite, fixture())
        before = bytes(machine.read(composite, BLOCK_SIZE))     # what it held before the call

        self.events = ()
        self.stopped = False
        returned = INCOMING_EAX
        try:
            returned = machine.call(FUNC, 0 if case.null_composite else composite, case.value,
                                    limit=1000,
                                    regs={"eax": INCOMING_EAX, "ebx": INCOMING_EBX,
                                          "esi": INCOMING_ESI, "edi": INCOMING_EDI,
                                          "ebp": INCOMING_EBP})
        except Fatal:
            # The game stops inside the report, so EAX is whatever that left behind.
            returned = machine.mu.reg_read(UC_X86_REG_EAX)

        read = machine.mu.reg_read
        return {
            "composite": composite,
            "before": before,
            "events": self.events,
            "stopped": self.stopped,
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "composite_after": bytes(machine.read(composite, BLOCK_SIZE)),
        }


# Both words are taken by `RET 8`, so the stack is where the call left it.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def report_log(line):
    """The three entries a report leaves behind."""
    # The text is pushed last, so it is the report's first stack word and the token its second.
    return (("line", line), ("report", EMPTY_TEXT, LINE_ANSWER), ("exit", STOPPED_VALUE))


def stored_block(got, value, mutation=None):
    """The block a correct call leaves: the value in +0x18 and nothing else changed."""
    data = bytearray(got["before"])
    if mutation == "value_not_stored":                  # one that never writes
        return bytes(data)
    offsets = {"store_at_plus_0x14": NEIGHBOUR_OFF, "store_at_plus_0x1c": BELOW_OFF}
    offset = offsets.get(mutation, FIELD_OFF)
    word = value if mutation != "stores_first_argument" else (got["composite"] & MASK32)
    data[offset:offset + 4] = (word & MASK32).to_bytes(4, "little")
    return bytes(data)


def model(case, got, mutation=None):
    """What it does: a null composite reports at line 0xd8c and stops with -1; otherwise the value
    goes to +0x18 as it came, EAX still holds the composite, and `RET 8` takes both words."""
    stopping = case.null_composite
    if mutation == "null_check_dropped":                # one that stores into a null composite
        stopping = False

    events = ()
    if stopping:
        line = NULL_LINE if mutation != "fatal_line_off_by_one" else NULL_LINE + 1
        events = report_log(line)
        if mutation == "line_helper_skipped":           # one that reports without the line
            events = events[1:]
        elif mutation == "report_skipped":              # and one that skips the report itself
            events = (events[0], events[2])
        elif mutation == "exit_value_zeroed":
            events = events[:2] + (("exit", 0),)
        elif mutation == "report_text_wrong":           # one that names a text of its own
            events = events[:1] + (("report", INCOMING_EBX, LINE_ANSWER), events[2])

    if stopping:
        block, answer = got["composite_after"], REPORT_ANSWER     # nothing written; EAX is the report's
    else:
        block = stored_block(got, case.value, mutation)
        answer = case.value if mutation == "answer_is_the_value" else (got["composite"] & MASK32)

    return {
        "events": events,
        "stopped": stopping,
        "eax": answer,
        "ecx": case.value,
        "edx": got["edx"],
        "ebx": INCOMING_EBX,
        "esi": INCOMING_ESI,
        "edi": INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (8 if mutation == "callee_keeps_the_words" else 0),
        "eip": emu.RET_MAGIC,
        "composite_after": block,
    }


MUTATIONS = (
    "null_check_dropped", "fatal_line_off_by_one", "exit_value_zeroed", "line_helper_skipped",
    "report_skipped", "report_text_wrong", "value_not_stored", "store_at_plus_0x14",
    "store_at_plus_0x1c", "stores_first_argument", "answer_is_the_value", "callee_keeps_the_words",
)

# A case that stops ends inside the report, so only these are compared for it.
STOP_KEYS = ("events", "stopped", "eax", "composite_after")
KEYS = STOP_KEYS + ("ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        keys = STOP_KEYS if got["stopped"] else KEYS
        for key in keys:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


def fixed_cases():
    """The words the five call sites push, a zero and a word read as negative, then two null
    composites."""
    return (
        Case(0x23B),                           # what three of the five callers pass
        Case(0x172),                           # what FUN_00439210 passes
        Case(0),                               # the value itself zero
        Case(MASK32),                          # one read as negative; stored as it is
        Case(FRAME_WORD),                      # equal to the word at +0xc, so a wrong offset shows
        Case(NEIGHBOUR_WORD),                  # and likewise for composite_set_14's word
        Case(BELOW_WORD),
        Case(0x23B, null_composite=True),      # a null composite stops at line 0xd8c
        Case(0, null_composite=True),
    )


def random_case(rng):
    value = rng.choice((0, 1, 0x23B, 0x172, MASK32, rng.getrandbits(32)))
    return Case(value, null_composite=rng.random() < 0.2)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} composite_set_18")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
