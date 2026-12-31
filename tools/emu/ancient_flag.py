# SPDX-License-Identifier: GPL-3.0-or-later
"""The Ancients' scratch flag, FUN_005ef1f0: sets or clears `mask` in AI
control +0x18 (docs/research/re/monster-ai.md).

    uv run python ancient_flag.py [--dump tests/ancient_flag_cases.inc]
    uv run python ancient_flag.py --mutation-check

The body runs natively (ECX &the control, EDX mask, the stack: set or clear)
on every case; `--dump` writes them for tests/monsters/test_monster_ai.cpp,
which runs d2d's ancient_flag_apply on them.
"""
# gaps-runs: FUN_005ef1f0
import random
import sys

import branch_mutants
import emu


def answers(e, cases, seed):
    """(flags, mask, set, game.exe's flags after) per case."""
    rng = random.Random(seed)
    pointer, ctrl = e.alloc(4), e.alloc(0x40)
    e.w32(pointer, ctrl)
    out = []
    for _ in range(cases):
        flags, mask, on = rng.getrandbits(32), 1 << rng.randrange(32) if rng.random() < 0.7 else rng.getrandbits(32), rng.choice((0, 1, 2))
        e.w32(ctrl + 0x18, flags)
        e.call(0x5ef1f0, on, ecx=pointer, edx=mask, limit=1000, require_return=True)
        out.append((flags, mask, on, e.r32(ctrl + 0x18)))
    return out


def differs(e):
    """Whether a case's flags after aren't the set or cleared mask."""
    return any(after != (flags | mask if on else flags & ~mask) for flags, mask, on, after in answers(e, 100, 1))


def main():
    """Check, dump or mutation-check."""
    e = emu.Emu()
    if "--mutation-check" in sys.argv:
        return 1 if branch_mutants.check(e, ((0x5ef1f0, 27),), lambda _: differs(e)) else 0
    cases = answers(e, 100, 1)
    if differs(e):
        print("differs")
        return 1
    if "--dump" in sys.argv:
        with open(sys.argv[sys.argv.index("--dump") + 1], "w") as f:
            f.write("// tools/emu/ancient_flag.py --dump: game.exe's own FUN_005ef1f0: flags, mask, set, after.\n")
            f.write("".join(f"{{ {flags}u, {mask}u, {on}, {after}u }},\n" for flags, mask, on, after in cases))
    print(f"ok: {len(cases)} cases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
