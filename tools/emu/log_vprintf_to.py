#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00410740 (log_vprintf_to) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python log_vprintf_to.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00410740

FUN_00410740 is the variadic log writer runtime-support.md describes as
`FUN_00410740(log, "%s", ...)` — a format and its arguments go to the log the
first stack word names (exceptions.md: it writes without a line end). Three stack
words, plain RET: the second is the format word and is the one tested — zero runs
the line-0x173 internal error and exit(-1), exactly as its sibling log_record_value
tests a different slot. A null first word falls back to the empty file string
0x6cc837 in ECX for the queue; EDX goes out cleared; the three words handed to
FUN_00410340 (the log queue entry, RET 0xc) are 0, the format word and the address
of the third slot itself, where a caller's varargs sit. Whatever EAX the queue
leaves is the answer. The oracle hooks the queue and records its registers and
words; fixed cases cover a normal hand-off, the null-log fallback, a zero format
and a null log with a zero format; each planted defect — the wrong slot tested,
the fallback wrong, the varargs pointer aimed at the second word, the value being
the varargs word, a shifted error line and a dropped answer — diverges on them.
d2d has no counterpart (no native log backend claim).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x410740
QUEUE = 0x410340                       # the log queue entry: thiscall, RET 0xc
ASSERT_HELPER = 0x408090               # takes the line constant, hands a site back in EAX
REPORT = 0x408A60                      # the internal-error report: site and text
EXIT = 0x681E09                        # exit(-1), does not return in the game
EMPTY_TEXT = 0x6CC837                  # the null-log fallback and the report's file word
FORMAT_WORD = 0x6FFC58                 # "%s", what runtime-support.md's callers pass
SITE_MAGIC = 0xD00DFACE
LINE_KIND = 0x173
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
VARARGS_SLOT = STACK_BASE - 4          # where machine.call puts the third stack word
ENTRY_ESP = STACK_BASE - 16            # return magic plus the three words
ESP_AFTER = ENTRY_ESP + 4              # a plain RET leaves the three for the caller to clean


class CaseFailure(Exception):
    pass


def predict(case, mutation=None):
    """(events, the answer or None when exit stopped the run)."""
    zero_format = case["format"] == 0
    if mutation == "tests_arg1_instead":
        # the bent model gates on the first stack word, like log_record_value does
        zero_format = zero_format or case["log"] == 0
    if zero_format:
        line = 0x172 if mutation == "exit_line_shifted" else LINE_KIND
        code = 0 if mutation == "exit_code_zero" else -1 & 0xFFFFFFFF
        return ([("assert", line), ("report", EMPTY_TEXT, SITE_MAGIC), ("exit", code)], None)
    log = case["log"]
    ecx_target = log if log else EMPTY_TEXT
    if mutation == "null_log_fallback_zeroed":
        ecx_target = 0 if not log else log
    value = case["format"]
    if mutation == "value_is_varargs_word":
        value = case["varargs_word"] & 0xFFFFFFFF
    slot = VARARGS_SLOT
    if mutation == "slot_points_at_second_word":
        slot = VARARGS_SLOT - 4
    events = [("queue", ecx_target, 0, 0, value, slot)]
    answer = case["scripted_answer"] if mutation != "answer_dropped" else 0
    return events, answer


class World:
    """One machine plus the hooked queue's event log; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.scripted_answer = 0
        machine.hook(ASSERT_HELPER, self._assert, 1)
        machine.hook(REPORT, self._report, 2)
        machine.hook(EXIT, self._exit, 1)
        machine.hook(QUEUE, self._queue, 3)

    def _assert(self, e):
        self.events.append(("assert", e.arg(0) & 0xFFFFFFFF))
        return SITE_MAGIC                 # the site the report will see

    def _report(self, e):
        self.events.append(("report", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF))
        return 0                          # stdcall: the caller's ADD ESP would pop two

    def _exit(self, e):
        self.events.append(("exit", e.arg(0) & 0xFFFFFFFF))
        e.mu.emu_stop()
        return 0

    def _queue(self, e):
        self.events.append(("queue", e.mu.reg_read(UC_X86_REG_ECX),
                            e.mu.reg_read(UC_X86_REG_EDX),
                            e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF,
                            e.arg(2) & 0xFFFFFFFF))
        return self.scripted_answer       # the stub pops the three words


def run_one(machine, world, case):
    world.events.clear()
    world.scripted_answer = case["scripted_answer"]
    machine.call(FUNC, case["log"], case["format"], case["varargs_word"],
                 limit=200)
    want_events, want_answer = predict(case, case.get("mutation"))
    diffs = []
    if world.events != want_events:
        diffs.append(f"events {world.events} != model {want_events}")
    exit_path = bool(world.events and world.events[-1][0] == "exit")
    if not exit_path:
        eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
        if want_answer is None or eax != (want_answer & 0xFFFFFFFF):
            diffs.append(f"EAX {eax:#x} != model answer")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != ESP_AFTER:
            diffs.append(f"ESP {esp:#x} != the expected post-call stack {ESP_AFTER:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC and not exit_path:
        diffs.append("EIP is not the return magic")
    if diffs:
        raise CaseFailure(f"{case.get('mutation') or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("tests_arg1_instead", "the first stack word is the one tested, like log_record_value's"),
    ("null_log_fallback_zeroed", "a null first word reaches the queue as 0 instead of 0x6cc837"),
    ("slot_points_at_second_word", "the varargs pointer names the second stack word"),
    ("value_is_varargs_word", "the queue's value word is the varargs word, not the format"),
    ("exit_line_shifted", "the zero-format arm reports line 0x172 instead of 0x173"),
    ("answer_dropped", "a success answers 0 instead of the queue's EAX"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "normal hand-off", "log": 0x6CD278, "format": FORMAT_WORD,
         "varargs_word": 0x13579BDF & 0xFFFFFFFF, "scripted_answer": 0x4242},
        {"tag": "null log fallback", "log": 0, "format": FORMAT_WORD,
         "varargs_word": 7, "scripted_answer": 1},
        {"tag": "zero format", "log": 0x6CD278, "format": 0,
         "varargs_word": 9, "scripted_answer": 5},
        {"tag": "null log and zero format", "log": 0, "format": 0,
         "varargs_word": 0, "scripted_answer": 3},
    ]


def random_case(rng):
    if rng.random() < 0.25:
        fmt = 0
    else:
        fmt = rng.choice([FORMAT_WORD, rng.getrandbits(32) | 0x80]) & 0xFFFFFFFF
    return {"tag": "random",
            "log": rng.choice([0, rng.getrandbits(32) | 0x80]),
            "format": fmt,
            "varargs_word": rng.getrandbits(32),
            "scripted_answer": rng.choice([rng.getrandbits(32), 0])}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        try:
            run_one(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_00410740 log_vprintf_to")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            bent = dict(case)
            bent["mutation"] = name
            try:
                run_one(machine, world, bent)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()