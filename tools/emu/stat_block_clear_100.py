# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00627410 (stat_block_clear_100) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python stat_block_clear_100.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00627410

FUN_00627410 takes one stack word, a unit (`ret 4`), and does three things to
its stat block. It clears bit 0x100 of the flags dword at [unit + 0x5c] +0x10
with `AND [eax+0x10], 0xfffffeff`, re-reads the same pointer, and when that
block still carries bit 31 it asks FUN_006256e0 (stats.md:381, the sub-list
find with `ret 8`) for the 0x80 sub-list and hands the answer to FUN_00627340
(`ret 4`, the list clear combat.md:539 describes). A null unit word, a null
stat block or a null sub-list answer stops the body; the path past the bit 31
test leaves EAX on the stat block, since that is what the re-read put there.
The caller is FUN_00553220.

Both callees walk live stat lists, so this oracle hooks them: the find answers
a scripted sub-list and the clear answers a scripted value. The comparison
covers EAX, the flags dword afterwards, the two hook calls with their
arguments, and the unit and stat blocks around the one write.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x627410
FIND = 0x6256E0               # stdcall (list, flags), ret 8
CLEAR = 0x627340              # stdcall (list), ret 4
FIND_FLAGS = 0x80
BIT_100 = 0x100
BIT_31 = 0x80000000
MASK32 = 0xFFFFFFFF

UNIT_SIZE = 0x70              # the unit block this test scripts; +0x5c holds the stat block
LIST_SIZE = 0x40              # the stat block; +0x10 holds the flags dword
STAT_OFF = 0x5C
FLAGS_OFF = 0x10
LIMIT = 400
FILL = 0x39


def wrap32(value):
    return value & MASK32


class Rig:
    """Hooks the two callees so the stat-list walk stays out of the picture,
    installed once per emulator."""

    def __init__(self, machine):
        self.log = []
        self.find_answer = 0
        self.clear_answer = 0
        machine.hook(FIND, self.on_find, 2)
        machine.hook(CLEAR, self.on_clear, 1)

    def reset(self, case):
        """Point the hooks at this case's scripted answers and clear the log."""
        self.log = []
        self.find_answer = case["find_answer"]
        self.clear_answer = case["clear_answer"]

    def on_find(self, e):
        self.log.append(("find", wrap32(e.arg(0)), wrap32(e.arg(1))))
        return self.find_answer

    def on_clear(self, e):
        self.log.append(("clear", wrap32(e.arg(0))))
        return self.clear_answer


def prepare(machine, rig, case):
    """Script the blocks, aim the hooks at this case and answer the
    placeholder sub-list."""
    unit = machine.alloc(UNIT_SIZE)
    machine.mu.mem_write(unit, bytes([FILL]) * UNIT_SIZE)
    case["unit"] = unit
    case["stat"] = 0
    if not case["no_unit"] and not case["no_stat"]:
        stat = machine.alloc(LIST_SIZE)
        machine.mu.mem_write(stat, bytes([FILL]) * LIST_SIZE)
        machine.w32(unit + STAT_OFF, stat)
        machine.w32(stat + FLAGS_OFF, case["flags"])
        case["stat"] = stat
    else:
        machine.w32(unit + STAT_OFF, 0)         # the stat block slot reads null
    if case["find_answer"] == "sub":
        case["find_answer"] = machine.alloc(0x20)
    case["before"] = [(base, machine.read(base, size))
                      for base, size in ((unit, UNIT_SIZE), (case["stat"], LIST_SIZE)) if base]
    rig.reset(case)


def run(machine, case, rig):
    """One call; the observables are (eax, flags, calls)."""
    value = machine.call(FUNC, 0 if case["no_unit"] else case["unit"], limit=LIMIT)
    return (wrap32(value),
            machine.r32(case["stat"] + FLAGS_OFF) if case["stat"] else None,
            list(rig.log))


def predict(case):
    """What must happen, from inputs only."""
    if case["no_unit"] or case["no_stat"]:
        return (0, None, [])
    flags = wrap32(case["flags"] & ~BIT_100)
    if not flags & BIT_31:                       # the re-read block answers the stat block
        return (case["stat"], flags, [])
    log = [("find", case["stat"], FIND_FLAGS)]
    if not case["find_answer"]:
        return (0, flags, log)
    log.append(("clear", case["find_answer"]))
    return (case["clear_answer"], flags, log)


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    if case["no_unit"] or case["no_stat"]:
        return predict(case)
    flags = wrap32(case["flags"])
    if name == "mask_clears_bit31":             # the AND takes bit 31 with bit 0x100
        after = flags & ~BIT_100 & ~BIT_31
        return (case["stat"], after, [])
    if name == "mask_off_by_bit":               # 0x200 is cleared where 0x100 sits
        after = wrap32(flags & ~0x200)
    else:
        after = wrap32(flags & ~BIT_100)
    if name == "bit31_test_dropped":
        log = [("find", case["stat"], FIND_FLAGS)]
        if not case["find_answer"]:
            return (case["clear_answer"], after, log)
        log.append(("clear", case["find_answer"]))
        return (case["clear_answer"], after, log)
    if not after & BIT_31:                       # the queue bit still gates the find
        return (case["stat"], after, [])
    find_flags = 0x40 if name == "find_flags_0x40" else FIND_FLAGS
    log = [("find", case["stat"], find_flags)]
    if not case["find_answer"]:
        if name == "find_null_check_dropped":   # the null answer reaches the clear too
            log.append(("clear", 0))
            return (case["clear_answer"], after, log)
        return (0, after, log)
    if name == "clear_takes_list":              # the stat block goes to the clear
        log.append(("clear", case["stat"]))
    else:
        log.append(("clear", case["find_answer"]))
    return (case["clear_answer"], after, log)


MUTATIONS = {
    "mask_clears_bit31": "the AND mask drops bit 31 as well as 0x100",
    "mask_off_by_bit": "the AND clears 0x200 instead of 0x100",
    "bit31_test_dropped": "the queue bit is not tested before the sub-list find",
    "find_flags_0x40": "the find is asked for 0x40 instead of 0x80",
    "find_null_check_dropped": "a null sub-list answer still reaches the clear",
    "clear_takes_list": "the clear runs on the stat block instead of the sub-list",
}


def make_case(rng):
    flags = rng.choice([rng.randrange(1 << 32), rng.randrange(1 << 32) | BIT_31,
                        rng.randrange(1 << 16) | BIT_31, rng.randrange(1 << 32) & ~BIT_31])
    return {"no_unit": rng.random() < 0.08, "no_stat": rng.random() < 0.08,
            "flags": flags,
            "find_answer": rng.choice([0, 0, "sub"]), "clear_answer": rng.randrange(1, 1 << 16)}


def fixed_case(flags, find_answer=0, clear_answer=0, no_unit=False, no_stat=False):
    return {"no_unit": no_unit, "no_stat": no_stat, "flags": flags,
            "find_answer": find_answer, "clear_answer": clear_answer}


FIXED_CASES = [
    fixed_case(BIT_31 | BIT_100, find_answer="sub", clear_answer=0x2A),   # bit 0x100 goes, find then clear
    fixed_case(BIT_31, find_answer="sub", clear_answer=0x11),             # the queue bit alone still finds
    fixed_case(BIT_100, clear_answer=0x77),                               # no queue bit: the stat block comes back
    fixed_case(BIT_100 | 0x200, clear_answer=0x77),                       # a neighbouring bit survives the AND
    fixed_case(BIT_31 | BIT_100, find_answer=0),                          # the find answers nothing
    fixed_case(BIT_31 | BIT_100, no_unit=True),                           # a null unit word
    fixed_case(BIT_31 | BIT_100, no_stat=True),                           # no stat block at unit +0x5c
    fixed_case(MASK32, find_answer="sub", clear_answer=0x5C),             # the two bits inside a full dword
]


def describe(outcome):
    eax, flags, log = outcome
    return f"eax {eax:#010x}, flags {'none' if flags is None else format(flags, '#010x')}, calls {log}"


def expected_image(case):
    """The unit and stat blocks as they must look after the call."""
    images = []
    for base, image in case["before"]:
        data = bytearray(image)
        if base == case["stat"]:
            after = wrap32(case["flags"] & ~BIT_100)
            data[FLAGS_OFF:FLAGS_OFF + 4] = after.to_bytes(4, "little")
        images.append((base, bytes(data)))
    return images


def compare(machine, case, want, got):
    diffs = []
    if got != want:
        diffs.append(f"the run gave {describe(got)}, the model says {describe(want)}")
    for base, image in expected_image(case):
        after = machine.read(base, len(image))
        if after != image:
            spot = next(i for i, (a, b) in enumerate(zip(after, image)) if a != b)
            diffs.append(f"the block at {base:#010x} differs at +{spot:#x}: "
                         f"{after[spot]:#02x} want {image[spot]:#02x}")
    return diffs


def check_case(machine, rig, case):
    prepare(machine, rig, case)
    want = predict(case)
    diffs = compare(machine, case, want, run(machine, case, rig))
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def mutated_check(machine, rig, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    prepare(machine, rig, case)
    bent = mutated_predict(name, case)
    got = run(machine, case, rig)
    if got == bent:
        return None
    return f"the real run gave {describe(got)}, the bent model says {describe(bent)}"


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} stat_block_clear_100")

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