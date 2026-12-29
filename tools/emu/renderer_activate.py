#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004f5fa0: apply a wanted activation state to the game window and to the driver slot.

    cd tools/emu && .venv/bin/python renderer_activate.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x004f5fa0..0x004f6074, no argument, RET or a tail jump):
- `DAT_007c933c` holds the wanted state and `DAT_007c9340` the one in force. Equal means it
  returns at once, and so does a null window handle (`DAT_007c8cbc`).
- A null driver (`DAT_007c8cc0`) takes the fatal trio: `FUN_00408090`, `FUN_00408a60` with
  `0x6cc837` and line `0x169`, then `FUN_00681e09(-1)`; execution carries on from its answer.
- A nonzero state shows the window (`ShowWindow(handle, 6)`), restores the appbar windows
  (`FUN_004f5f60`) and loops `ShowCursor(1)` while it answers below 0. A zero one saves the
  appbar windows (`FUN_004f5ec0`), skips a window that is iconised (`IsIconic`), and loops
  `ShowCursor(0)` while it answers 0 or above. Either way the wanted state is stored in
  `DAT_007c9340`.
- Then the driver's `+0x14` entry runs with ECX the window handle, EDX `DAT_007c8cb8` and the
  new state on the stack. With that global left at 0 it also calls `FUN_004f63d0(0)` and tail
  jumps to `FUN_004f8ea0`.

The three Win32 imports, both appbar helpers, `FUN_004f63d0`, the driver's slot entry and
`FUN_004f8ea0` are hooked with this case's answers. The claim: which gates stop it, the order
of every call and its arguments, the cursor loops' length, the stored state and EAX at each
exit.

# gaps-runs: 004f5fa0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F5FA0
WANTED_STATE = 0x007C933C
CURRENT_STATE = 0x007C9340
WINDOW_HANDLE = 0x007C8CBC
OTHER_WINDOW = 0x007C8CB8
DRIVER_POINTER = 0x007C8CC0

IAT_IS_ICONIC = 0x006CC50C
IAT_SHOW_WINDOW = 0x006CC4EC
IAT_SHOW_CURSOR = 0x006CC4D8

ASSERT_CALLER = 0x00408090
ASSERT_LOG = 0x00408A60
FATAL_EXIT = 0x00681E09
RESTORE_APPBAR = 0x004F5F60
SAVE_APPBAR = 0x004F5EC0
CLEAR_STATE_CALL = 0x004F63D0
TAIL_JUMP_TARGET = 0x004F8EA0
DRIVER_SLOT_ENTRY = 0x004FB000                 # a code address standing in for the driver's +0x14
DRIVER_SLOT_OFFSET = 0x14
SHOW_COMMAND = 0x6
ASSERT_LINE = 0x169
ASSERT_FILE = 0x6CC837
CALL_LIMIT = 50000

CLAIMS = (
    "state_change_gate_ignored",
    "null_window_gate_ignored",
    "iconic_window_still_deactivated",
    "show_command_is_zero",
    "appbar_restore_skipped",
    "cursor_loop_condition_flipped",
    "cursor_arguments_swapped",
    "stored_state_keeps_the_old_one",
    "driver_call_without_a_stack_word",
    "driver_call_gets_the_old_state",
    "window_handles_swapped_in_the_driver_call",
    "clear_call_runs_when_active",
    "tail_jump_not_taken",
    "assert_line_word_is_the_state",
)


class CaseFailure(Exception):
    pass


def signed(value):
    """Read the answer of a call as the TEST/Jcc pair does."""
    return value - 0x100000000 if value & 0x80000000 else value


def scripted(answers):
    """The answers this case's cursor loop gets, its list cycled for as long as the loop runs."""
    index = 0
    while True:
        yield answers[index % len(answers)]
        index += 1


def model(case, claim=None):
    """The call log, the state left behind and EAX at the exit."""
    log = []
    eax = case["wanted"] & 0xFFFFFFFF
    wanted = eax
    current = case["current"] & 0xFFFFFFFF
    window = case["window"] & 0xFFFFFFFF
    stored = current

    def ask(name, *args, answer):
        """Record one call with its arguments and answer as words."""
        entry = (name,) + tuple(word & 0xFFFFFFFF for word in args) + (answer & 0xFFFFFFFF,)
        log.append(entry)
        return entry[-1]

    if (wanted != current or claim == "state_change_gate_ignored") and (window or claim == "null_window_gate_ignored"):
        if not case["driver"]:
            line = ask("line", ASSERT_LINE, answer=case["line_answer"])
            assert_word = wanted if claim == "assert_line_word_is_the_state" else line
            ask("assert", ASSERT_FILE, assert_word, ASSERT_LINE, answer=case["format_answer"])
            ask("exit", -1, answer=case["fatal_answer"])
            return log, current, case["fatal_answer"] & 0xFFFFFFFF

        if eax == 0:
            iconic = ask("iconic", window, answer=case["iconic_answer"])
            if iconic and claim != "iconic_window_still_deactivated":
                return log, stored, iconic
        stores_old = claim == "stored_state_keeps_the_old_one"
        stored = current if stores_old else (wanted & 0xFFFFFFFF)

        if stored:
            show_word = 0 if claim == "show_command_is_zero" else SHOW_COMMAND
            ask("show_window", window, show_word, answer=case["show_answer"])
            if claim != "appbar_restore_skipped":
                ask("restore_appbar", answer=case["restore_answer"])
            argument = 1 if claim != "cursor_arguments_swapped" else 0
            for answer in scripted(case["cursor_answers"]):
                stop = ask("cursor", argument, answer=answer)
                breaks = signed(stop) < 0 if claim == "cursor_loop_condition_flipped" else signed(stop) >= 0
                if breaks:
                    break
        else:
            ask("save_appbar", answer=case["save_answer"])
            argument = 0 if claim != "cursor_arguments_swapped" else 1
            for answer in scripted(case["cursor_answers"]):
                stop = ask("cursor", argument, answer=answer)
                breaks = signed(stop) >= 0 if claim == "cursor_loop_condition_flipped" else signed(stop) < 0
                if breaks:
                    break

        driver_state = stored if claim != "driver_call_gets_the_old_state" else current
        if claim == "window_handles_swapped_in_the_driver_call":
            other, handle = window, case["other_window"] & 0xFFFFFFFF
        else:
            other, handle = case["other_window"] & 0xFFFFFFFF, window
        state_word = driver_state if claim != "driver_call_without_a_stack_word" else None
        entry = ("driver_slot", other, handle) + ((state_word,) if state_word is not None else ())
        entry += (case["driver_answer"] & 0xFFFFFFFF,)
        log.append(entry)
        eax = entry[-1]

        if not stored or claim == "clear_call_runs_when_active":
            ask("clear_state", 0, answer=case["clear_answer"])
            if claim != "tail_jump_not_taken":
                ask("tail", answer=case["tail_answer"])
                return log, stored, case["tail_answer"] & 0xFFFFFFFF
    return log, stored, eax


def driver_args(callee):
    """The three registers and stack words the driver's slot entry gets."""
    mu = callee.mu
    return (mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_ECX), callee.arg(0))


def install(machine, state):
    """Answer every callee from the running case and record what each got."""

    def note(name, args, answer):
        """Append one recorded call with its arguments and answer as words."""
        entry = (name,) + tuple(word & 0xFFFFFFFF for word in args) + (answer & 0xFFFFFFFF,)
        state["log"].append(entry)
        return entry[-1]

    machine.hook(ASSERT_CALLER, lambda callee: note("line", (callee.arg(0),), state["line_answer"]), 0)
    machine.hook(ASSERT_LOG, lambda callee: note("assert", (callee.arg(0), callee.arg(1), callee.arg(2)),
                                                state["format_answer"]), 0)
    def on_fatal(callee):
        """FUN_00681e09(-1) does not return: the run stops where it was called."""
        callee.w32(callee.mu.reg_read(UC_X86_REG_ESP), emu.RET_MAGIC)
        return note("exit", (callee.arg(0),), state["fatal_answer"])

    machine.hook(FATAL_EXIT, on_fatal, 1)
    machine.hook(RESTORE_APPBAR, lambda callee: note("restore_appbar", (), state["restore_answer"]), 0)
    machine.hook(SAVE_APPBAR, lambda callee: note("save_appbar", (), state["save_answer"]), 0)
    machine.hook(CLEAR_STATE_CALL, lambda callee: note("clear_state", (callee.arg(0),), state["clear_answer"]), 1)
    machine.hook(DRIVER_SLOT_ENTRY, lambda callee: note("driver_slot", driver_args(callee), state["driver_answer"]), 1)
    machine.hook(TAIL_JUMP_TARGET, lambda callee: note("tail", (), state["tail_answer"]), 0)

    def import_handler(name, answers, depth):
        """Answer one Win32 import from the case and record its arguments."""

        def handler(callee):
            """Record the call this import got and answer it with the next scripted value."""
            args = (callee.arg(0), callee.arg(1)) if name == "show_window" else (callee.arg(0),)
            return note(name, args, answers()), depth

        return handler

    machine.slots[machine.r32(IAT_IS_ICONIC)] = ("iconic", import_handler("iconic", lambda: state["iconic_answer"], 1))
    machine.slots[machine.r32(IAT_SHOW_WINDOW)] = ("show_window", import_handler("show_window", lambda: state["show_answer"], 2))

    def next_cursor():
        """The next answer of this case's cursor loop, its list cycled once the last is used."""
        answers = state["cursor_answers"]
        index = state["cursor_index"]
        state["cursor_index"] = (index + 1) % len(answers)
        return answers[index]

    machine.slots[machine.r32(IAT_SHOW_CURSOR)] = ("cursor", import_handler("cursor", next_cursor, 1))


def fixed_cases():
    """Hand-picked cases: no change, no window, no driver, each state and loop length."""
    quiet = {"cursor_answers": [-1, 0], "iconic_answer": 0, "show_answer": 1, "restore_answer": 1, "save_answer": 1,
             "driver_answer": 5, "clear_answer": 6, "tail_answer": 7, "line_answer": 0, "format_answer": 0,
             "fatal_answer": 0}
    base = {"window": 0x1A0, "other_window": 0x1B0, "driver": 0x2C0, **quiet}
    return [
        dict(base, wanted=1, current=1),                                        # nothing to change
        dict(base, wanted=0, current=1, cursor_answers=[-3, 2], iconic_answer=1),  # an iconised window is left alone
        dict(base, wanted=1, current=0, window=0, cursor_answers=[4, -6]),       # no window handle
        dict(base, wanted=1, current=0, driver=0, cursor_answers=[-1, -2, 0]),   # the fatal trio, then the process is gone
        dict(base, wanted=0, current=1, cursor_answers=[0, -2], line_answer=11, format_answer=12, fatal_answer=13),
        dict(base, wanted=1, current=0, cursor_answers=[-9, 3]),                # the activate loop runs twice
    ]


def random_cases(count, seed):
    """Random states, handles and loop answers carrying a negative and a positive one."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        wanted = rng.choice((0, 1, rng.randrange(0x20)))
        current = rng.choice((0, 1, rng.randrange(0x20)))
        answers = [rng.randrange(-8, 9) for _ in range(rng.randrange(2, 5))]
        if not any(answer < 0 for answer in answers):
            answers[0] = -1
        if not any(answer >= 0 for answer in answers):
            answers[-1] = 3
        cases.append(dict(wanted=wanted, current=current, window=rng.choice([0x1A0, 0x1B0, 0]),
                          other_window=rng.choice([0x1B0, 0x1C0, 0]), driver=rng.choice([0x2C0, 0x2D0, 0]),
                          cursor_answers=answers, iconic_answer=rng.choice((0, 0, 1)), show_answer=rng.randrange(0x10),
                          restore_answer=rng.randrange(0x10), save_answer=rng.randrange(0x10), driver_answer=rng.randrange(0x10),
                          clear_answer=rng.randrange(0x10), tail_answer=rng.randrange(0x10), line_answer=rng.randrange(0x20),
                          format_answer=rng.randrange(0x20), fatal_answer=rng.randrange(0x20)))
    return cases


def verify(machine, state, case, claim=None):
    """Run one case and diff its call log, the stored state, EAX and the stack."""
    machine.w32(WANTED_STATE, case["wanted"] & 0xFFFFFFFF)
    machine.w32(CURRENT_STATE, case["current"] & 0xFFFFFFFF)
    machine.w32(WINDOW_HANDLE, case["window"] & 0xFFFFFFFF)
    machine.w32(OTHER_WINDOW, case["other_window"] & 0xFFFFFFFF)
    machine.w32(DRIVER_POINTER, state["driver_record"] if case["driver"] else 0)
    state["log"].clear()
    state.update(case)
    state["cursor_answers"] = list(case["cursor_answers"])
    state["cursor_index"] = 0

    eax = machine.call(FUNC, limit=CALL_LIMIT, regs={"esi": 0x5A5A, "edi": 0xA5A5})

    want_log, want_stored, want_eax = model(case, claim)
    diffs = []
    if state["log"] != want_log:
        for index, (got, want) in enumerate(zip(state["log"], want_log)):
            if got != want:
                diffs.append(f"call {index}: {got} want {want}")
                break
        else:
            diffs.append(f"log has {len(state['log'])} calls, the model wants {len(want_log)}")

    stored = machine.r32(CURRENT_STATE)
    if stored != want_stored:
        diffs.append(f"stored state={stored:#x} want {want_stored:#x}")
    if eax != want_eax:
        diffs.append(f"eax={eax:#x} want {want_eax:#x}")

    mu = machine.mu
    for register, want in ((UC_X86_REG_ESI, 0x5A5A), (UC_X86_REG_EDI, 0xA5A5)):
        got = mu.reg_read(register)
        if got != want:
            diffs.append(f"register {register}={got:#x} want {want:#x}")
    left_over = 4 * int(bool(want_log and any(entry[0] == "exit" for entry in want_log)))
    expected_end = emu.STACK + emu.STACK_SIZE - 0x1000 - left_over
    if mu.reg_read(UC_X86_REG_ESP) != expected_end:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {expected_end:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, cases, claim=None):
    for case in cases:
        verify(machine, state, case, claim)


def main():
    """Install the hooks, run the cases and the planted-defect check."""
    parser = argparse.ArgumentParser(description="Oracle for FUN_004f5fa0 (renderer_activate)")
    parser.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    parser.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    parser.add_argument("--seed", type=int, default=20261223, help="PRNG seed")
    parser.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = parser.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    driver_record = machine.alloc(0x80)
    machine.w32(driver_record + DRIVER_SLOT_OFFSET, DRIVER_SLOT_ENTRY)
    state = {"log": [], "driver_record": driver_record}
    install(machine, state)
    cases = random_cases(args.count, args.seed)
    run_suite(machine, state, cases)
    print(f"FUN_004f5fa0 (renderer_activate): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())