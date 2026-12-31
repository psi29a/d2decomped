# SPDX-License-Identifier: GPL-3.0-or-later
"""Baal's acts and the Ancients' throws: the two bodies mon_ais.py runs inside
its "BaalCrab" / "BaalCrabClone" and "Ancient" thinks, checked case for case.

    uv run python mon_ais_baal.py [cases] [seed] --all cases.txt && test_mon_ais --cases cases.txt
    uv run python mon_ais_baal.py --mutation-check

FUN_005fcb60 (the act Baal's chooser picked, FUN_005fcfe0 / FUN_005fd210) and
FUN_005eeb70 (the Ancient that throws, MonAI 134's by class, FUN_005ef1a0) run
natively on mon_ais.py's random scenes, with its hooks: FUN_005fc860 (the
Vile Effigy) is logged, not run. d2d's side is rules::mon_think, replayed by
tests/monsters/test_mon_ais.cpp. `--mutation-check` flips a branch in each
body and expects a different outcome from the same scenes.
"""
# gaps-runs: FUN_005eeb70 FUN_005fcb60
import contextlib
import io
import random
import sys

import branch_mutants
import emu
import mon_ais

THINKS = ("BaalCrab", "BaalCrabClone", "Ancient")
MUTATED = ((0x5fcb60, 912), (0x5eeb70, 550))


def answers(e, ais, cases, seed):
    """Every case's line: the scene and what game.exe did with it."""
    lines = io.StringIO()
    rng = random.Random(seed)
    with contextlib.redirect_stdout(io.StringIO()):
        for ai in ais: mon_ais.check(e, ai, cases, rng, None, lines)
    return lines.getvalue()


def main():
    """Check Baal's and the Ancient's cases, or mutation-check."""
    args = [a for i, a in enumerate(sys.argv[1:], 1) if not a.startswith("--") and sys.argv[i - 1] != "--all"]
    cases = int(args[0]) if args else 2000
    seed = int(args[1]) if len(args) > 1 else 1
    e = emu.Emu()
    mon_ais.install(e)
    if "--mutation-check" in sys.argv:
        mark = e.brk
        def run(start):
            """Each case of these AIs through game.exe."""
            e.brk = mark
            return answers(e, ("Ancient",) if start == 0x5eeb70 else THINKS[:2], 400, seed)
        before = {start: run(start) for start, _ in MUTATED}
        return 1 if branch_mutants.check(e, MUTATED, lambda start: run(start) != before[start]) else 0
    text = answers(e, THINKS, cases, seed)
    if "--all" in sys.argv:
        with open(sys.argv[sys.argv.index("--all") + 1], "w") as f: f.write(text)
    print(f"ok: {text.count(chr(10))} cases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
