# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's app argument init, FUN_0044b6b0.

Run: cd tools/emu; .venv/bin/python -u app_args_init.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0044b6b0

Read from the disassembly (0x44b6b0..0x44b780, RET 4), one stack word that is
the caller's and is reused as a length slot, and storm-cmd.md ("How the game
uses it", which names the eight entries at 0x6d5be8 and this function's two
callbacks): it registers those entries through FUN_006c4e50 (RET 8), runs one
init table entry -- the bound is four against a cursor that starts at zero, so
the second slot at 0x6d5be4 stays behind -- and requires a nonzero answer from
it and from run_option_setters (FUN_0044d9f0) before reading the registry's
"Default Command Line" through FUN_00414e50 (RET 0x14) into a 0x104-byte frame
buffer. A lookup answering 0 skips the parse and carries on; otherwise
FUN_006c4fb0 (RET 0x10) takes that buffer, 0 to skip, and the two callback
labels. Then the name: while the byte at 0x7a05c4 reads 0 it hands GetUserNameA
that buffer with the frame's length word set to 0xf, which is the caller's own
stack argument overwritten, and a failed GetUserNameA leaves wsprintfA to write
"noname" over it. It answers 1 there, or 0 from either early stop.

Everything it calls is hooked here, so the trace says what each call was handed:
the entries' address and count, which init slot ran, run_option_setters' ECX
(the caller's stack word), the five registry words, the four parse words with
the line they were given, then the name pair and the fallback. Thirteen planted
defects are caught by --mutation-check: the_init_table_walks_its_second_slot,
a_zero_answer_from_the_init_entry_is_tolerated, the_option_check_is_dropped,
the_parse_runs_after_a_failed_lookup, the_registry_lookup_asks_for_the_wrong_count,
the_entries_are_registered_at_the_other_slot, the_entry_count_is_one_short,
the_length_word_keeps_the_callers_argument, the_user_name_answer_is_ignored,
the_stored_name_is_never_a_reason_to_stop, the_fallback_takes_its_words_in_the_other_order,
the_parse_is_handed_another_buffer and eax_at_return_is_zero. The rig presets the
name global with a name of its own on one case and leaves it empty on others, so
both sides of that test are run.

Re-check with "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript
Disasm 0x44b6b0 0x44b780 and XrefsTo 0x44b6b0.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x44B6B0
REGISTER = 0x6C4E50                                 # FUN_006c4e50, RET 8
OPTIONS = 0x44D9F0                                  # run_option_setters, plain RET
LOOKUP = 0x414E50                                   # FUN_00414e50, RET 0x14
PARSE = 0x6C4FB0                                    # FUN_006c4fb0, RET 0x10
INIT_TABLE = 0x6D5BE0                               # two slots; the walk reads one
ENTRIES_AT = 0x6D5BE8                               # eight 16-byte entries
ENTRY_COUNT = 8
NAME_AT = 0x7A05C4                                  # the name global, and its room
NAME_ROOM = 0xF                                     # what the frame's length word takes
NAME_BYTES = 0x18                                   # bytes of it this oracle watches
KEY_AT = 0x6CC8B8                                   # the registry key word
VALUE_TEXT = "Default Command Line"                 # the dword at 0x6d5c84
LINE_SIZE = 0x104                                   # the frame buffer's size
CALLBACK_LOW = 0x44B5C0                             # the parse's two callbacks
CALLBACK_HIGH = 0x44B5D0
IN_EAX = 0x11111111                                 # registers the call brings in
IN_EDX = 0x8899aabb
IN_EDI = 0x44556677
IN_ESI = 0x33333333
CALL_LIMIT = 60000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1008     # where the call leaves ESP on entry
FINAL_ESP = ENTRY_ESP + 8                           # and where RET 4 leaves it again
ARG_SLOT = ENTRY_ESP + 4                            # its stack word, reused as a length slot
FRAME_BUFFER = ENTRY_ESP - 0x108                    # [EBP-0x104] with EBP one below

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "the_init_table_walks_its_second_slot",
    "a_zero_answer_from_the_init_entry_is_tolerated",
    "the_option_check_is_dropped",
    "the_parse_runs_after_a_failed_lookup",
    "the_registry_lookup_asks_for_the_wrong_count",
    "the_entries_are_registered_at_the_other_slot",
    "the_entry_count_is_one_short",
    "the_length_word_keeps_the_callers_argument",
    "the_user_name_answer_is_ignored",
    "the_stored_name_is_never_a_reason_to_stop",
    "the_fallback_takes_its_words_in_the_other_order",
    "the_parse_is_handed_another_buffer",
    "eax_at_return_is_zero",
)


class CaseFailure(Exception):
    pass


def pad(text, size=NAME_BYTES):
    """A name global's bytes: the text with NULs over what is watched."""
    out = bytearray(size)
    out[:min(len(text), size)] = text[:size]
    return bytes(out)


class State:
    """What the hooks answer and what they have seen, replaced per case."""

    def __init__(self):
        self.case = None
        self.events = []
        self.claim = None


class Case:
    """One call: how each hook answers, and what the name global holds first."""

    def __init__(self, machine, argument=0x1234, preset=b"", line=b"-wide",
                 written=b"hero\x00", init_answers=None, options=1, lookup=1,
                 user_name=1):
        self.argument = argument                    # the caller's stack word
        self.preset = pad(preset)                   # the name global before the call
        self.line = line                            # what a good lookup puts in the buffer
        self.written = written                      # what GetUserNameA leaves behind
        self.init_answers = dict(init_answers or {})
        self.options = options                      # run_option_setters' answer
        self.lookup = lookup                        # FUN_00414e50's answer
        self.user_name = user_name                  # GetUserNameA's answer

    def holds_a_name(self):
        """Whether the global already reads nonzero at +0, which skips the name."""
        return self.preset[0] != 0


class Rig:
    """The init table's two entries as game.exe's data holds them."""

    def __init__(self, machine):
        self.first = machine.r32(INIT_TABLE)
        self.second = machine.r32(INIT_TABLE + 4)


def text_at(machine, address):
    """A NUL-terminated string the rig or game.exe holds at an address."""
    return machine.cstr(address).encode("latin-1").decode("latin-1")


def install(machine, state, rig):
    """Answer what the function calls and record each call it makes."""

    def register(current):
        state.events.append(("register", current.arg(0), current.arg(1)))
        return state.case.init_answers.get("register", 1)

    def options(current):
        state.events.append(("options", machine.mu.reg_read(UC_X86_REG_ECX)))
        return state.case.options

    def lookup(current):
        key, name, reserved, buffer, size = (current.arg(index) for index in range(5))
        if state.case.lookup:
            block = bytearray(LINE_SIZE)
            block[:len(state.case.line)] = state.case.line
            current.mu.mem_write(buffer, bytes(block))
        state.events.append(("lookup", key, text_at(machine, name), reserved, buffer, size))
        return state.case.lookup

    def parse(current):
        buffer, skip, low, high = (current.arg(index) for index in range(4))
        state.events.append(("parse", buffer, skip, low, high, text_at(machine, buffer)))
        return 1

    def user_name(current):
        buffer, length = current.arg(0), current.arg(1)
        room = machine.r32(length)
        if state.case.user_name:
            current.mu.mem_write(buffer, pad(state.case.written))
            machine.w32(length, len(state.case.written.rstrip(b"\0")))
        state.events.append(("user_name", buffer, room))
        return state.case.user_name, 2

    def fallback(current):
        dest, format_at, other = (current.arg(index) for index in range(3))
        state.events.append(("fallback", dest, text_at(machine, format_at),
                             text_at(machine, other)))
        current.mu.mem_write(dest, pad(b"noname"))
        return len(b"noname"), 0                                  # the caller adds 0xc itself

    machine.hook(REGISTER, register, 2)
    machine.hook(OPTIONS, options, 0)
    machine.hook(LOOKUP, lookup, 5)
    machine.hook(PARSE, parse, 4)
    for name, handler in (("GetUserNameA", user_name), ("wsprintfA", fallback)):
        slot = [found for found, (label, _) in machine.slots.items() if label == name][0]
        machine.slots[slot] = (name, handler)          # an import's own slot, replaced

    def make(slot):
        def entry(current):
            state.events.append(("init", slot))
            return state.case.init_answers.get(slot, 1)
        return entry

    for slot in (rig.first, rig.second):             # the init table's two entries
        machine.hook(slot, make(slot), 0)


def model(case, rig, claim=None):
    """What one call leaves: its events, EAX, the name's bytes and the slot word."""
    events = []
    register_at = INIT_TABLE if claim == "the_entries_are_registered_at_the_other_slot" \
        else ENTRIES_AT
    count = ENTRY_COUNT - 1 if claim == "the_entry_count_is_one_short" else ENTRY_COUNT
    events.append(("register", register_at, count))

    slots = [rig.first]
    if claim == "the_init_table_walks_its_second_slot":
        slots.append(rig.second)
    for slot in slots:
        events.append(("init", slot))
        answers_zero = case.init_answers.get(slot, 1) == 0
        tolerated = claim == "a_zero_answer_from_the_init_entry_is_tolerated"
        if answers_zero and not tolerated:
            return events, 0, case.preset, case.argument

    room = case.argument if claim == "the_length_word_keeps_the_callers_argument" else NAME_ROOM
    events.append(("options", case.argument))
    slot_word = case.argument
    if case.options == 0 and claim != "the_option_check_is_dropped":
        return events, 0, case.preset, slot_word

    size = LINE_SIZE - 4 if claim == "the_registry_lookup_asks_for_the_wrong_count" else LINE_SIZE
    events.append(("lookup", KEY_AT, VALUE_TEXT, 0, FRAME_BUFFER, size))
    got_line = case.lookup != 0
    parse_at = FRAME_BUFFER + 4 if claim == "the_parse_is_handed_another_buffer" else FRAME_BUFFER
    if got_line or claim == "the_parse_runs_after_a_failed_lookup":
        events.append(("parse", parse_at, 0, CALLBACK_LOW, CALLBACK_HIGH,
                       case.line.decode("latin-1") if got_line else ""))

    slot_word = room
    if case.holds_a_name() and claim != "the_stored_name_is_never_a_reason_to_stop":
        return events, 1, case.preset, slot_word            # the name section is skipped

    events.append(("user_name", NAME_AT, room))
    if case.user_name and claim != "the_user_name_answer_is_ignored":
        slot_word = len(case.written.rstrip(b"\0"))
        stored = pad(case.written)
    else:
        words = ("noname", "%s") if claim == "the_fallback_takes_its_words_in_the_other_order" \
            else ("%s", "noname")
        events.append(("fallback", NAME_AT, words[0], words[1]))
        stored = pad(b"noname")
    answer = 1 if claim != "eax_at_return_is_zero" else 0
    return events, answer, stored, slot_word


def verify(machine, case, rig, state, claim=None):
    """One real call against the model, or against a bent one when claimed."""
    state.case = case
    state.claim = claim
    del state.events[:]
    machine.mu.mem_write(NAME_AT, case.preset)
    want_events, want_answer, want_name, want_slot = model(case, rig, claim)
    machine.call(FUNC, case.argument, limit=CALL_LIMIT,
                 regs={"eax": IN_EAX, "edx": IN_EDX, "edi": IN_EDI, "esi": IN_ESI})
    diffs = []
    if state.events != want_events:
        diffs.append(f"the calls are {state.events}, the model wants {want_events}")
    for label, register, keep in (("EAX", UC_X86_REG_EAX, want_answer),
                                  ("ESI", UC_X86_REG_ESI, IN_ESI),
                                  ("EDI", UC_X86_REG_EDI, IN_EDI),
                                  ("ESP", UC_X86_REG_ESP, FINAL_ESP),
                                  ("EIP", UC_X86_REG_EIP, emu.RET_MAGIC)):
        got = machine.mu.reg_read(register)
        if got != keep:
            diffs.append(f"{label} is {got:#x}, the model wants {keep:#x}")
    got = bytes(machine.read(NAME_AT, NAME_BYTES))
    if got != want_name:
        diffs.append(f"the name global holds {got!r}, the model wants {want_name!r}")
    got = machine.r32(ARG_SLOT)
    if got != (want_slot & 0xFFFFFFFF):
        diffs.append(f"the caller's stack word reads {got:#x}, the model wants "
                     f"{want_slot & 0xFFFFFFFF:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs[:4]))


def fixed_cases(machine, rig):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                    # the whole path
        Case(machine, argument=0, preset=b"stored name\x00"),             # a name already there
        Case(machine, lookup=0, line=b""),                                # the lookup fails
        Case(machine, init_answers={rig.first: 0}),                       # the init entry fails
        Case(machine, init_answers={rig.second: 0}, options=0),           # its spare slot
        Case(machine, options=0),                                         # no option setters
        Case(machine, user_name=0, written=b""),                          # GetUserNameA fails
        Case(machine, user_name=0, preset=b"\x01\x02"),                   # and a name is stored
        Case(machine, line=b"-w -x 4 -h", written=b"a much longer player name\x00"),
        Case(machine, argument=0xABCD, init_answers={rig.first: 1, rig.second: 1}),
    ]


def random_cases(rng, machine, count, rig):
    """Calls with other answers, presets and registry lines."""
    cases = []
    for _ in range(count):
        preset = rng.choice([b"", b"hero\x00", b"a longer stored name\x00"])
        line = bytes(rng.randrange(ord("a"), ord("z") + 1) for _ in range(rng.randrange(0, 14)))
        answers = {}
        if rng.randrange(3) == 0:
            answers[rng.choice([rig.first, rig.second])] = rng.randrange(2)
        cases.append(Case(machine, argument=rng.randrange(1, 0x10000), preset=preset, line=line,
                          written=rng.choice([b"x\x00", b"player one\x00", b"", b"q\x00"]),
                          init_answers=answers, options=rng.randrange(2),
                          lookup=rng.randrange(4) != 0, user_name=rng.randrange(2)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    answers = "/".join(str(value) for value in (case.options, case.lookup, case.user_name))
    return (f"argument {case.argument:#x}, name {case.preset.rstrip(bytes(1))!r}, "
            f"answers options/lookup/user_name {answers}, init {case.init_answers}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--count", type=int, default=40)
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
    state = State()
    install(machine, state, rig)
    cases = fixed_cases(machine, rig)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)), rig)
    for index, case in enumerate(cases):
        try:
            verify(machine, case, rig, state)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} app_args_init")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, case, rig, state, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()