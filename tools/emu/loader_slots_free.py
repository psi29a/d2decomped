# SPDX-License-Identifier: GPL-3.0-or-later
"""The loader-slot teardown on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python loader_slots_free.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: FUN_005239c0

A small `SOURCE` leaf (unnamed-frontier.md and loader-slot-strings.md describe
the two words it clears):
  * FUN_005239c0: reads the first loader-slot buffer at DAT_00882744; when it
    is non-null, frees it through the SFile free (`FUN_00416710`, one stack
    argument) and stores 0 back. Repeats for the second slot at DAT_00882750.
    Plain RET, no stack words; EAX ends as the last free call's answer when the
    second slot was live, and 0 otherwise.

The free is hooked with a scripted per-case return value (the real code
asserts against a null argument, which the wrapper does not pass), so this
oracle checks the teardown wiring: which pointers reach the free and in what
order, both globals end at 0, and EAX follows the second slot's liveness.
`--mutation-check` plants defects in the model and requires each to be caught.
Checks game.exe only: d2d has no loader slots (loader-slot-strings.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5239C0
FREE = 0x416710       # SFile free: one stack argument, RET 4
GLOB_FIRST = 0x882744
GLOB_SECOND = 0x882750


class Model:
    """The expected calls, cleared globals and EAX from the two slot words.
    The mutation is a planted defect in the model."""

    def __init__(self, free_ret, mutation=None):
        self.free_ret = free_ret
        self.mutation = mutation

    def run(self, first, second):
        m = self.mutation
        calls = [] if m == "second_not_freed" else ([] if not first else [first])
        if not (m == "second_not_freed") and second:
            calls.append(second)
        if m == "free_null_slots":
            calls = [first or 0, second or 0]
        cleared_first = 0 if m != "no_clear_first" else first
        globals_after = (cleared_first, 0 if not m == "second_not_freed" else second)
        if m == "ret_zero":
            want_ret = 0
        elif m == "ret_first_ret":
            want_ret = self.free_ret if first else 0
        else:
            want_ret = self.free_ret if second else 0
        return (tuple(calls), globals_after, want_ret)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.free_ret = 1
        self.freed = []
        self.machine.hook(FREE, self._on_free, 1)

    def _on_free(self, e):
        self.freed.append(e.arg(0))
        return self.free_ret

    def run_teardown(self):
        result = self.machine.call(FUNC, limit=100_000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        esp = self.machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != self.base:
            raise SystemExit(f"FUN_{FUNC:08x} left the stack dirty: {esp:08x} (want {self.base:08x})")
        return result


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    cases = [
        # (first, second): both live, first only, second only, both null.
        # The words are not dereferenced; the free hook just records them.
        (0x1111_1111, 0x2222_2222),
        (0x1111_1111, 0),
        (0, 0x2222_2222),
        (0, 0),
    ]
    for _ in range(count):
        pick = rng.randrange(4)
        cases.append((
            0 if pick == 3 else rig.machine.alloc(0x40),
            0 if pick == 2 else rig.machine.alloc(0x40),
        ))
    for number, (first, second) in enumerate(cases):
        rig.machine.w32(GLOB_FIRST, first or 0)
        rig.machine.w32(GLOB_SECOND, second or 0)
        rig.freed.clear()
        rig.free_ret = rng.randrange(1, 0x1_0000)     # not 0: the EAX mutants need it
        want = Model(rig.free_ret, mutation).run(first, second)
        got_ret = rig.run_teardown()
        globals_after = (rig.machine.r32(GLOB_FIRST), rig.machine.r32(GLOB_SECOND))
        got = (tuple(rig.freed), globals_after, got_ret)
        if got != want:
            return (f"case {number} FUN_{FUNC:08x} first={first:#x} second={second or 0:#x}: "
                    f"{got} != {want}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count + 4} cases of the loader-slot teardown")
    if args.mutation_check:
        for mutation in ("second_not_freed", "no_clear_first", "free_null_slots",
                         "ret_zero", "ret_first_ret"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()