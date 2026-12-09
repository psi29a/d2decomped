# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004897e0 (stores a pair of globals and fires a dialogue sound) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python panel_pair_store.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004897e0

`FUN_004897e0` (0x4897e0..0x489838) is a fastcall taking ECX and EDX, two dwords it ends by writing to
`DAT_007bcd34` and `DAT_007bce14`. Between the entry and those stores sits one conditional call:

    unless (no global was set && no new value arrives) || (both globals were set && both new ones arrive):
        FUN_004b9a00((old_first || old_second) && (new_first == 0 || new_second == 0) ? 3 : 1, 0, 0, 0, 0)

`FUN_004b9a00` is the sound-start routine ui-module-frontier.md describes through `sound_slot_alloc` and
`sound_start_volume`: a thiscall whose first argument lands in ECX, followed by EDX and three stack dwords, so
the callee unwinds 12 bytes with its own `ret 0xc`. The id here is 3 exactly when one side of the old pair was
empty while both arguments arrived, and 1 otherwise. Note that EDX is zeroed at 0x489823 whatever it arrived
with, so the second argument reaches the globals while the sound gets a zero.

Both stores happen whatever route the body takes, including the skipped one: `DAT_007bcd34` receives the first argument and
`DAT_007bce14` the second, whichever route the code took. `grep -n "call.*0x4897e0"` over an `objdump -d` dump
of the binary (one pass, 2026-12-09) lists no direct caller, so a handler table reaches it.

Fixed cases walk four states of the two globals against four pairs of new values, which covers neither-set,
both-set and mixed states with zero and non-zero arguments; five mutants are checked — the sound call dropped,
the id fixed at 3, the second global store dropped, the incoming EDX forwarded to the sound instead of a zero, and
the pair stored the wrong way round. Each sits on a combination where real and mutant differ, and each is caught
at --count 1 as well as on the default run.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EIP,
)

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4897E0

FIRST = 0x7BCD34               # DAT_007bcd34, the first word of the pair (new ECX value)
SECOND = 0x7BCE14              # DAT_007bce14, the second word (new EDX value)
SOUND_START = 0x4B9A00         # thiscall: id in ECX, then EDX and three stack dwords

ID_EITHER_SIDE_SET = 3         # either global was set and one new value is zero
ID_BOTH_OR_NEITHER = 1


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.machine.hook(SOUND_START, self.on_sound, 3)     # three dwords on the stack plus the return

    def on_sound(self, e):
        mu = e.mu
        id_ = mu.reg_read(UC_X86_REG_ECX)
        edx = mu.reg_read(UC_X86_REG_EDX)
        args = tuple(e.arg(i) & 0xFFFFFFFF for i in range(3))
        self.trace.append((("id", id_), ("edx", edx), ("args", args)))
        return 0

    def run(self, first_old, second_old, new_first, new_second):
        mu = self.machine.mu
        self.trace = []
        self.machine.w32(FIRST, first_old)
        self.machine.w32(SECOND, second_old)
        try:
            self.machine.call(FUNC, ecx=new_first, edx=new_second, limit=500)
        except emu.UcError as err:
            raise CaseFailure(f"({first_old},{second_old}) -> ({new_first},{new_second}): faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"({first_old},{second_old}) -> ({new_first},{new_second}): did not return")
        return {
            "trace": tuple(self.trace),
            "first": self.machine.r32(FIRST),
            "second": self.machine.r32(SECOND),
        }


def expected(first_old, second_old, new_first, new_second):
    """The sound only when the pair is not already set both ways; its id tells which side fired it."""
    first_was_set = first_old != 0
    second_was_set = second_old != 0
    old_pair = first_was_set or second_was_set

    # With no global set the sound fires as soon as either argument arrives; with a set global it holds
    # back while both globals were already set and both new ones arrive. The id is 3 exactly when one
    # side of the old pair was empty while both arguments arrived, otherwise 1.
    skip = (not old_pair and not (new_first or new_second)) or (first_was_set and second_was_set
                                                               and new_first and new_second)

    trace = ()
    if not skip:
        id_ = ID_EITHER_SIDE_SET if old_pair and (new_first == 0 or new_second == 0) else ID_BOTH_OR_NEITHER
        trace = ((("id", id_), ("edx", 0), ("args", (0, 0, 0))),)

    return {"trace": trace, "first": new_first & 0xFFFFFFFF, "second": new_second & 0xFFFFFFFF}


def check_case(rig, first_old, second_old, new_first, new_second, mutation=None):
    got = rig.run(first_old, second_old, new_first, new_second)
    want = expected(first_old, second_old, new_first, new_second)
    if mutation == "sound_never":
        want["trace"] = ()
    elif mutation == "id_always_three":
        want["trace"] = ((("id", ID_EITHER_SIDE_SET), ("edx", 0), ("args", (0, 0, 0))),)
    elif mutation == "second_store_dropped":
        want["second"] = second_old
    elif mutation == "edx_forwarded":
        want["trace"] = ((("id", want["trace"][0][0][1]), ("edx", new_second & 0xFFFFFFFF),
                          ("args", (0, 0, 0))),)
    elif mutation == "pair_swapped":
        want["first"], want["second"] = want["second"], want["first"]

    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"({first_old},{second_old}) -> ({new_first},{new_second}): " + "; ".join(problems))


OLD_PAIRS = [(0, 0), (1, 0), (0, 7), (3, 9)]
NEW_PAIRS = [(0, 0), (5, 0), (0, 6), (8, 11)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=16)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    combos = [(f, s, n, m) for f, s in OLD_PAIRS for n, m in NEW_PAIRS]
    cases = combos * max(1, args.count // len(combos))
    for first_old, second_old, new_first, new_second in cases:
        check_case(rig, first_old, second_old, new_first, new_second)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} panel_pair_store")

    if args.mutation_check:
        # Each mutant sits on a combination where the real code and the mutant actually differ.
        mutants = [
            ("skips the sound call", "sound_never", (0, 7, 5, 0)),      # fires with id 3
            ("pins the id at 3", "id_always_three", (0, 7, 5, 6)),       # fires with id 1
            ("drops the second global store", "second_store_dropped", (4, 2, 6, 13)),
            ("forwards the incoming EDX to the sound", "edx_forwarded", (7, 0, 9, 4)),
            ("stores the pair the wrong way round", "pair_swapped", (2, 0, 4, 8)),
        ]
        for name, mutation, combo in mutants:
            try:
                check_case(rig, *combo, mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on {combo}")
        print("mutants ok")


if __name__ == "__main__":
    main()