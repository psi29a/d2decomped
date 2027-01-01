# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f6830 (renderer_scale_reset) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python renderer_scale_reset.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f6830

FUN_004f6830 takes no argument and ends in a tail jump into the driver table
(video-drivers.md, slot `+0x6c`). It first reads the renderer id at 0x7c8cb0:
anything outside 4, 5, 6 and 7 raises the internal error on line 0xa8. Then it
reads 0x72da48, and a zero there raises the same error on line 0xa9. With both
guards passed it loads the driver object at 0x7c8cc0, takes the pointer stored
at its `+0x6c` and jumps to it, so the slot's answer becomes this call's EAX
while ECX carries the pointer itself.

The oracle installs a fake driver table and points 0x7c8cc0 at it; each slot
holds a free STUB entry that logs its own offset, the registers it received and
hands back the case's answer. The two error helpers are hooked as well: the line
helper answers a fixed text pointer and the report helper only logs, while the
fatal call raises so the run stops where game.exe stops. The comparison covers
how the run ended, EAX, and the ordered log.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F6830                # the reset itself
RENDERER_ID = 0x7C8CB0         # the driver id the guards accept
THREE_D = 0x72DA48             # the word that must be nonzero
DRIVER_TABLE = 0x7C8CC0        # the driver object pointer
ENTRY_OFFSET = 0x6C            # the slot this function jumps into
LINE_TEXT = 0x408090           # the line number to its text helper
ASSERT_REPORT = 0x408A60       # the assert itself
FATAL = 0x681E09               # the internal error exit
TABLE_SIZE = 0x90
TEXT = 0x6CC837                # the file name the assert is given
ACCEPTED_IDS = (4, 5, 6, 7)
LIMIT = 2000


class Fatal(Exception):
    """The internal error: game.exe does not come back from it."""

    def __init__(self, line):
        super().__init__(line)
        self.line = line


def wrap32(value):
    return value & 0xFFFFFFFF


def free_stub(machine):
    """One callable address in the STUB region, registered for this machine."""
    address = emu.STUB + 16 * (len(machine.slots) + 1)
    machine.slots[address] = ("slot", None)
    return address


class Rig:
    """The fake driver table, the guards and the call log, built once per
    emulator; each case only rewrites the two globals and clears the log."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.text = machine.alloc(16)
        machine.mu.mem_write(self.text, b"scale reset\x00")
        table = machine.alloc(TABLE_SIZE)
        machine.mu.mem_write(table, bytes(TABLE_SIZE))
        self.table = table
        self.slots = {}
        for offset in range(0, TABLE_SIZE, 4):
            address = free_stub(machine)
            machine.slots[address] = (f"slot_{offset:x}",
                                      lambda e, slot=offset: self.on_entry(e, slot))
            machine.w32(table + offset, address)
            self.slots[offset] = address
        machine.w32(DRIVER_TABLE, table)
        machine.hook(LINE_TEXT, self.on_line, 0)
        machine.hook(ASSERT_REPORT, self.on_report, 0)
        machine.hook(FATAL, self.on_fatal, 0)

    def reset(self, case):
        """Aim the guards at this case's globals and clear the call log."""
        self.log = []
        case["text"] = self.text
        case["table"] = self.table
        case["slots"] = self.slots
        self.machine.w32(DRIVER_TABLE, self.table)
        self.machine.w32(RENDERER_ID, case["renderer"])
        self.machine.w32(THREE_D, case["three_d"])

    def on_entry(self, e, offset):
        self.log.append(("entry", offset, e.mu.reg_read(UC_X86_REG_ECX),
                         e.mu.reg_read(UC_X86_REG_EAX), e.mu.reg_read(UC_X86_REG_EDX)))
        return (e.current_answer, 0)

    def on_line(self, e):
        self.log.append(("line", e.arg(0)))
        return self.text

    def on_report(self, e):
        self.log.append(("report", e.arg(0), e.arg(1)))
        return 0

    def on_fatal(self, e):
        raise Fatal(e.arg(0))


def predict(case):
    """What must happen, from inputs only: (how it ended, eax, the call log)."""
    if case["renderer"] not in ACCEPTED_IDS:
        return ("fatal", None, [("line", 0xA8), ("report", TEXT, case["text"])])
    if not case["three_d"]:
        return ("fatal", None, [("line", 0xA9), ("report", TEXT, case["text"])])
    return ("call", case["answer"], entry_log(case, ENTRY_OFFSET))


def entry_log(case, offset):
    """What the slot at one offset logs: its own address, the table, EDX 0."""
    return [("entry", offset, case["slots"][offset], case["table"], 0)]


def guard_log(line, case):
    """What the internal-error path logs: the line helper's line, then the
    report with its text."""
    return [("line", line), ("report", TEXT, case["text"])]


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    end, answer, log = predict(case)
    if name == "renderer_set_is_wrong":
        # the accepted renderer ids are the low ones: 0..3 accepted, 4..7 fatal
        if case["renderer"] in ACCEPTED_IDS:
            return ("fatal", None, guard_log(0xA8, case))
        if case["renderer"] in (0, 1, 2, 3):
            if not case["three_d"]:
                return ("fatal", None, guard_log(0xA9, case))
            return ("call", case["answer"], entry_log(case, ENTRY_OFFSET))
    elif name == "renderer_check_is_missing":
        if case["renderer"] not in ACCEPTED_IDS and case["three_d"]:
            return ("call", case["answer"], entry_log(case, ENTRY_OFFSET))
    elif name == "three_d_test_is_inverted":
        if case["renderer"] in ACCEPTED_IDS:
            if case["three_d"]:
                return ("fatal", None, guard_log(0xA9, case))
            return ("call", case["answer"], entry_log(case, ENTRY_OFFSET))
    elif name == "three_d_check_is_missing":
        if case["renderer"] in ACCEPTED_IDS and not case["three_d"]:
            return ("call", case["answer"], entry_log(case, ENTRY_OFFSET))
    elif name == "entry_offset_is_wrong":
        return ("call", answer, entry_log(case, ENTRY_OFFSET - 4))
    elif name == "entry_ecx_is_the_object":
        return ("call", answer, [("entry", ENTRY_OFFSET, case["table"], case["table"], 0)])
    elif name == "answer_is_zero":
        return (end, 0 if end == "call" else None, log)
    elif name == "line_number_is_the_other":
        if end == "fatal":
            return ("fatal", None, guard_log(0xA9, case))
    return (end, answer, log)


MUTATIONS = {
    "renderer_set_is_wrong": "the accepted renderer ids are the low ones",
    "renderer_check_is_missing": "an unknown renderer id runs on to the driver slot",
    "three_d_test_is_inverted": "a zero at 0x72da48 lets the reset through",
    "three_d_check_is_missing": "the second guard does not fire",
    "entry_offset_is_wrong": "the reset jumps into the slot above 0x6c",
    "entry_ecx_is_the_object": "the slot runs with the driver object in ECX",
    "answer_is_zero": "the reset answers 0 whatever the slot returns",
    "line_number_is_the_other": "both guards report line 0xa9",
}


def make_case(rng):
    return {"renderer": rng.choice([4, 5, 6, 7, 0, 1, 2, 3, 8, 0xFFFFFFFF]),
            "three_d": rng.choice([1, 1, 0]),
            "answer": rng.choice([0, 1, 0x100])}


FIXED_CASES = [
    {"renderer": 4, "three_d": 1, "answer": 0},    # glide: both guards pass
    {"renderer": 7, "three_d": 1, "answer": 1},    # direct3d, slot answers 1
    {"renderer": 6, "three_d": 1, "answer": 0x100},
    {"renderer": 5, "three_d": 1, "answer": 0x100},
    {"renderer": 0, "three_d": 1, "answer": 0},    # an id outside the set
    {"renderer": 8, "three_d": 1, "answer": 0},    # the same, above the set
    {"renderer": 4, "three_d": 0, "answer": 0},    # the second guard
    {"renderer": 0, "three_d": 0, "answer": 0},    # the first guard fires first
]


def compare(case, want, got):
    diffs = []
    end, eax, log = got
    want_end, want_eax, want_log = want
    if end != want_end:
        diffs.append(f"the run ended with {end}, the model says {want_end}")
    if end == "call" and eax != want_eax:
        diffs.append(f"EAX is {eax:#010x}, the model says {want_eax:#010x}")
    if log != want_log:
        diffs.append(f"the calls are {log}, the model says {want_log}")
    return diffs


def run(machine, case, rig):
    """One call; the observables are how it ended, EAX and the call log."""
    try:
        value = machine.call(FUNC, limit=LIMIT)
    except Fatal:
        return ("fatal", None, list(rig.log))
    return ("call", wrap32(value), list(rig.log))


def check_case(machine, rig, case):
    rig.reset(case)
    machine.current_answer = case["answer"]
    want = predict(case)
    diffs = compare(case, want, run(machine, case, rig))
    if diffs:
        raise SystemExit(f"case FAIL renderer={case['renderer']} three_d={case['three_d']}: "
                         f"{'; '.join(diffs)}")


def mutated_check(machine, rig, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    rig.reset(case)
    machine.current_answer = case["answer"]
    bent = mutated_predict(name, case)
    got = run(machine, case, rig)
    if got == bent:
        return None
    return (f"the real run ended {got[0]} with eax {got[1]}, calls {got[2]}, "
            f"the bent model says {bent[0]} with eax {bent[1]}, calls {bent[2]}")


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
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} renderer_scale_reset")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, rig, name, case)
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