# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004349b0 (frontend_mcp_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python frontend_mcp_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004349b0

FUN_004349b0 takes its two words in ECX and EDX and returns with a bare `ret`
(src-frontier.md). It asks FUN_00449b30 whether the realm connection is live;
when that answers nonzero it skips ahead. Otherwise FUN_00432480(EDX, 0) names
the game type, and a type of 1 or 2 (the wrapped `add -1` then an unsigned
compare against 1) closes the connection through FUN_00449ad0 and answers 0.

The other route runs FUN_0042f6e0, then FUN_0044a810 on the first word, then
FUN_004fa590 with the screen id 0x433060, and finally reads the realm result
through FUN_00449c00 (`neg`, `sbb`, `add 1`): the answer is 1 while that result
word is 0, and 0 for any other value.

The five helpers with bodies of their own are hooked here, each logging the
words it received and handing back the value the case picks; FUN_00449c00 runs
for real, so the oracle writes the result word at 0x79929c itself. The
comparison covers the answer, the ordered call log and that word after the call.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4349B0                # the check itself
CONNECTION_LIVE = 0x449B30     # FUN_00449b30: hooked, answers the case
GAME_TYPE = 0x432480           # FUN_00432480: hooked, answers the case
CONNECTION_CLOSE = 0x449AD0    # FUN_00449ad0: hooked, logs the call
SCREEN_BEFORE = 0x42F6E0       # FUN_0042f6e0: hooked, answers the case
SCREEN_SETUP = 0x44A810        # FUN_0044a810: hooked, logs its word
SCREEN_NEXT = 0x4FA590         # FUN_004fa590: hooked, pops its one word
RESULT_WORD = 0x79929C         # the dword mcp_result (FUN_00449c00) hands back
SCREEN_ID = 0x433060           # the id pushed for the next screen
LIMIT = 2000


def wrap32(value):
    return value & 0xFFFFFFFF


class Rig:
    """One case: the helper answers, the result word, and the call log."""

    def __init__(self, machine, case):
        self.machine = machine
        self.log = []
        self.answers = {"live": case["live"], "type": case["kind"], "close": 0,
                        "before": case["before"], "setup": case["setup"], "next": 1}
        machine.w32(RESULT_WORD, case["result"])
        machine.hook(CONNECTION_LIVE, self.on_live, 0)
        machine.hook(GAME_TYPE, self.on_type, 0)
        machine.hook(CONNECTION_CLOSE, self.on_close, 0)
        machine.hook(SCREEN_BEFORE, self.on_before, 0)
        machine.hook(SCREEN_SETUP, self.on_setup, 0)
        machine.hook(SCREEN_NEXT, self.on_next, 1)

    def reset(self, case):
        self.log = []
        self.answers = {"live": case["live"], "type": case["kind"], "close": 0,
                        "before": case["before"], "setup": case["setup"], "next": 1}
        self.machine.w32(RESULT_WORD, case["result"])

    def note(self, entry, key):
        """Record one helper call and hand back the answer the case picked."""
        self.log.append(entry)
        return self.answers[key]

    def on_live(self, e):
        return self.note(("live",), "live")

    def on_type(self, e):
        entry = ("type", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX))
        return self.note(entry, "type")

    def on_close(self, e):
        return self.note(("close",), "close")

    def on_before(self, e):
        return self.note(("before",), "before")

    def on_setup(self, e):
        entry = ("setup", e.mu.reg_read(UC_X86_REG_ECX))
        return self.note(entry, "setup")

    def on_next(self, e):
        entry = ("next", e.r32(e.mu.reg_read(UC_X86_REG_ESP) + 4))
        return self.note(entry, "next")


def predict(case):
    """What must happen, from inputs only: (eax, the call log, the word after)."""
    log = [("live",)]
    if not case["live"]:
        log.append(("type", case["edx"], 0))
        if wrap32(case["kind"] - 1) <= 1:
            log.append(("close",))
            return (0, log, case["result"])
    log.append(("before",))
    log.append(("setup", case["ecx"]))
    log.append(("next", SCREEN_ID))
    return (1 if case["result"] == 0 else 0, log, case["result"])


def close_path(case):
    """The live log of the close route, with the model's own type reading."""
    return [("live",), ("type", case["edx"], 0), ("close",)]


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    answer, log, word = predict(case)
    if name == "live_test_is_inverted":
        if case["live"]:
            if wrap32(case["kind"] - 1) <= 1:
                return (0, close_path(case), word)
            log = [("live",), ("type", case["edx"], 0), ("before",),
                   ("setup", case["ecx"]), ("next", SCREEN_ID)]
    elif name == "kind_test_drops_the_subtraction":
        if not case["live"] and case["kind"] <= 1:
            return (0, close_path(case), word)
    elif name == "kind_range_is_wider":
        if not case["live"] and case["kind"] <= 3:
            return (0, close_path(case), word)
    elif name == "close_call_is_missing":
        if len(log) == 3:
            log = log[:2]
    elif name == "screen_id_is_zero":
        log = [(entry[0], 0) if entry[0] == "next" else entry for entry in log]
    elif name == "result_test_is_inverted":
        answer = 0 if answer else 1
    elif name == "setup_takes_the_other_word":
        log = [("setup", case["edx"]) if entry[0] == "setup" else entry for entry in log]
    elif name == "type_takes_the_other_word":
        log = [("type", case["ecx"], 0) if entry[0] == "type" else entry for entry in log]
    return (answer, log, word)


MUTATIONS = {
    "live_test_is_inverted": "a live connection still runs the game type check",
    "kind_test_drops_the_subtraction": "the type test reads the raw answer, so type 0 closes too",
    "kind_range_is_wider": "types past 2 close the connection as well",
    "close_call_is_missing": "the close path answers without closing",
    "screen_id_is_zero": "the next screen call carries 0 instead of 0x433060",
    "result_test_is_inverted": "the answer flips with the realm result",
    "setup_takes_the_other_word": "the setup helper receives the second word",
    "type_takes_the_other_word": "the game type helper receives the first word",
}


def make_case(rng):
    return {"live": rng.choice([0, 0, 1, 2, 0xFFFFFFFF]),
            "kind": rng.choice([0, 1, 1, 2, 2, 3, 7, 0xFFFFFFFF]),
            "result": rng.choice([0, 0, 1, 2, 0xB]),
            "before": rng.choice([0, 1]),
            "setup": rng.choice([0, 1, 0x100]),
            "ecx": rng.choice([0, 0x11, 0x7795D4]),
            "edx": rng.choice([0, 0x22, 0x433060])}


FIXED_CASES = [
    {"live": 0, "kind": 1, "result": 0, "before": 0, "setup": 0,
     "ecx": 0x11, "edx": 0x22},                    # type 1 closes the connection
    {"live": 0, "kind": 2, "result": 0, "before": 0, "setup": 0,
     "ecx": 0x11, "edx": 0x22},                    # type 2 closes it too
    {"live": 0, "kind": 3, "result": 0, "before": 0, "setup": 0,
     "ecx": 0x11, "edx": 0x22},                    # another type walks on, result 0
    {"live": 1, "kind": 1, "result": 0, "before": 0, "setup": 0,
     "ecx": 0x11, "edx": 0x22},                    # a live connection skips the type check
    {"live": 0, "kind": 1, "result": 2, "before": 0, "setup": 0,
     "ecx": 0x11, "edx": 0x22},                    # the close path ignores the result word
    {"live": 0, "kind": 0, "result": 0xB, "before": 0, "setup": 0,
     "ecx": 0x11, "edx": 0x22},                    # type 0 walks on, result set
    {"live": 0xFFFFFFFF, "kind": 7, "result": 1, "before": 0, "setup": 0,
     "ecx": 0x11, "edx": 0x22},                    # a negative live answer also skips
]


def compare(case, want, got):
    diffs = []
    eax, log, word = got
    want_eax, want_log, want_word = want
    if eax != want_eax:
        diffs.append(f"the answer is {eax:#010x}, the model says {want_eax:#010x}")
    if log != want_log:
        diffs.append(f"the calls are {log}, the model says {want_log}")
    if word != want_word:
        diffs.append(f"the result word is {word:#010x}, the model says {want_word:#010x}")
    return diffs


def run(machine, case, rig):
    """One call; the observables are the answer, the call log and the result word."""
    value = machine.call(FUNC, ecx=case["ecx"], edx=case["edx"], limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return (wrap32(value), list(rig.log), machine.r32(RESULT_WORD))


def rig_for(machine, case):
    """One Rig per emulator: its six hooks are installed once."""
    rig = getattr(machine, "_frontend_mcp_check_rig", None)
    if rig is None:
        rig = machine._frontend_mcp_check_rig = Rig(machine, case)
    rig.reset(case)
    return rig


def check_case(machine, case):
    rig = rig_for(machine, case)
    want = predict(case)
    diffs = compare(case, want, run(machine, case, rig))
    if diffs:
        raise SystemExit(f"case FAIL live={case['live']} kind={case['kind']} "
                         f"result={case['result']}: {'; '.join(diffs)}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    rig = rig_for(machine, case)
    bent = mutated_predict(name, case)
    got = run(machine, case, rig)
    if got == bent:
        return None
    return (f"the real run gave eax {got[0]:#010x}, calls {got[1]}, "
            f"the bent model says eax {bent[0]:#010x}, calls {bent[1]}, "
            f"word differs: {got[2] != bent[2]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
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
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} frontend_mcp_check")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()