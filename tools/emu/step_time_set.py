# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's step_time setter, FUN_004cac30.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u step_time_set.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004cac30

FUN_004cac30 (`step_time_set`) takes the unit in EAX and one stack word: a
null unit runs the internal-error path (line 0xcf2) and exits -1, otherwise the
word is stored at unit +0x84 — collision.md:2567's `step_time`, whose getter
structs.tsv has no row for yet — and the `RET 0x4` pops the argument.
collision.md:2562 reads this family of unit sound-timer accessors: the
getters/setters take EAX as the implicit unit pointer, and the neighbouring
words are +0x7c (`sound_time`) and +0x80 (`neutral_time`, setter
FUN_004cabc0). The only caller is `FUN_004caf60` at 0x4cb15e.

The oracle builds a unit block filled with a word pattern, runs the entry with
the real diagnostic and exit behind hooks, and checks the stored word, that the
rest of the block keeps its pattern, the EAX the `RET` leaves and the ESP the
`RET 0x4` settles on. The null case checks the diagnostic's text, site and line
and the exit code.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4CAC30
REPORT = 0x408A60                          # FUN_00408a60, the diagnostic
EXIT = 0x681E09                            # FUN_00681e09, exit(code)
TEXT = 0x6CC837                            # DAT_0x6cc837, the diagnostic's text
SITE = 0x4CAC41                            # what FUN_00408090 hands back (its CALL's return)
LINE = 0xCF2                               # the message id of this entry
FIELD = 0x84                               # step_time
NEIGHBOUR = 0x80                           # neutral_time, the word beside it
UNIT_SIZE = 0xC0
PATTERN_BASE = 0xC0FF0000


class CaseFailure(Exception):
    pass


class Case:
    """One call: the unit pointer (0 for the null check) and the word to store."""

    def __init__(self, unit, value):
        self.unit = unit
        self.value = value & 0xFFFFFFFF


class Reporter:
    """Stands in for the diagnostic and the exit: records what they were called with."""

    def __init__(self, machine):
        self.fatals = []                   # (text, site, line) of each diagnostic
        self.exited = False
        self.exit_code = None
        machine.hook(REPORT, self._report, 0)
        machine.hook(EXIT, self._exit, 0)

    def _report(self, machine):
        self.fatals.append((machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def _exit(self, machine):
        self.exit_code = machine.arg(0)
        self.exited = True
        machine.mu.emu_stop()
        return 0


def pattern():
    """A unit block whose words are distinguishable, so a stray write shows up."""
    return bytes().join((PATTERN_BASE + index * 4).to_bytes(4, "little")
                        for index in range(UNIT_SIZE // 4))


def pattern_word(offset):
    return PATTERN_BASE + offset


class Scene:
    """The unit block the call is given (a scratch block for the null case)."""

    def __init__(self, machine, case):
        self.machine = machine
        self.block = case.unit if case.unit else machine.alloc(UNIT_SIZE)
        machine.mu.mem_write(self.block, pattern())

    def image(self):
        return self.machine.read(self.block, UNIT_SIZE)


def model(case, claim=None):
    """What the entry answers: the fatal facts, or the word it stores.

    Computed from the case alone, independent of what the run recorded.
    """
    if case.unit == 0 or claim == "null_check_dropped":
        return {
            "exited": True,
            "text": TEXT,
            "site": SITE + 5 if claim == "site_wrong" else SITE,
            "line": LINE + 1 if claim == "line_wrong" else LINE,
            "code": 0 if claim == "exit_code_zero" else 0xFFFFFFFF,
            "eax": None,
            "offset": None,
            "value": None,
        }
    return {
        "exited": False,
        "text": None,
        "site": None,
        "line": None,
        "code": None,
        "eax": case.unit,
        "offset": NEIGHBOUR if claim == "field_offset_wrong" else FIELD,
        # None means the store is claimed to be missing, so the word keeps its pattern
        "value": None if claim == "store_dropped" else case.value,
    }


CLAIMS = (
    "null_check_dropped",
    "line_wrong",
    "site_wrong",
    "exit_code_zero",
    "field_offset_wrong",
    "store_dropped",
)


def fixed_cases(machine):
    unit = machine.alloc(UNIT_SIZE)
    return [
        Case(unit, 0x1234),
        Case(unit, 0),
        Case(unit, 0xFFFFFFFF),
        Case(0, 0x1234),                   # the null unit: the fatal path
    ]


def random_cases(rng, count, machine):
    cases = []
    for _ in range(count):
        if rng.random() < 0.25:
            cases.append(Case(0, rng.getrandbits(32)))
        else:
            cases.append(Case(machine.alloc(UNIT_SIZE), rng.getrandbits(32)))
    return cases


def describe(case):
    return f"unit={case.unit:#x} value={case.value:#x}"


def verify(machine, reporter, scene, case, entry_sp, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    reporter.fatals.clear()
    reporter.exited = False
    reporter.exit_code = None
    before = scene.image()
    eax = machine.call(ADDR, case.value, regs={"eax": case.unit}, limit=200)
    want = model(case, claim)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC and not reporter.exited:
        raise CaseFailure(f"{describe(case)}: the call did not return")
    if want["exited"]:
        if not reporter.exited:
            raise CaseFailure(f"{describe(case)}: no fatal exit")
        if len(reporter.fatals) != 1:
            raise CaseFailure(f"{describe(case)}: {len(reporter.fatals)} diagnostics")
        text, site, line = reporter.fatals[0]
        for name, got, key in (("text", text, "text"), ("site", site, "site"), ("line", line, "line")):
            if got != want[key]:
                raise CaseFailure(f"{describe(case)}: the diagnostic's {name} is {got:#x}, "
                                  f"model wants {want[key]:#x}")
        if reporter.exit_code != want["code"]:
            raise CaseFailure(f"{describe(case)}: the exit code is "
                              f"{reporter.exit_code:#x}, model wants {want['code']:#x}")
        return None
    if reporter.exited:
        raise CaseFailure(f"{describe(case)}: the null check fired on a real unit")
    if eax != want["eax"]:
        raise CaseFailure(f"{describe(case)}: EAX {eax:#x}, model wants {want['eax']:#x}")
    offset = want["offset"]
    got = machine.r32(scene.block + offset)
    old = int.from_bytes(before[offset:offset + 4], "little")
    if got != (old if want["value"] is None else want["value"]):
        raise CaseFailure(f"{describe(case)}: the word at +{offset:#x} is {got:#x}, "
                          f"model wants {(old if want['value'] is None else want['value']):#x}")
    after = scene.image()
    for index in range(0, UNIT_SIZE, 4):
        if index == offset:
            continue                        # the word the store claims
        if after[index:index + 4] != before[index:index + 4]:
            raise CaseFailure(f"{describe(case)}: the block moved at +{index:#x}")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != entry_sp + 8:
        raise CaseFailure(f"{describe(case)}: ESP {sp:#x}, the RET 0x4 wants {entry_sp + 8:#x}")
    return eax


def main():
    parser = argparse.ArgumentParser(description="the step_time setter")
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    reporter = Reporter(machine)
    rng = random.Random(args.seed)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 8      # the return word plus one argument
    cases = fixed_cases(machine)
    extra = max(0, args.count - len(cases))
    cases += random_cases(rng, extra, machine)

    for number, case in enumerate(cases):
        scene = Scene(machine, case)
        try:
            verify(machine, reporter, scene, case, entry_sp)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} step_time_set")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                scene = Scene(machine, case)
                try:
                    verify(machine, reporter, scene, case, entry_sp, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{ADDR:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
