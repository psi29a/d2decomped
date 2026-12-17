# SPDX-License-Identifier: GPL-3.0-or-later
"""Populate every level's rooms in game.exe and require each d2d-ported population function below entered.

    D2_BUILD=<build dir with tools/drlg-dump and tools/mpq-cat> uv run python population_entered.py [first-last] [--mutation-check]

drlg_entered.py's method for the rooms' population: every level but the
towns (as sweep.sh leaves them out) is made for seeds 1..2 (the default),
Normal, and populated by game.exe in the emulator and by
build/tools/drlg-dump (d2d's C++ port); diff_drlg.compare() diffs the
random object groups (objgroups.py), three drops at each group object, the
monsters room by room (monsters.py) and each room's collision grid with the
rooms brought up in shuffled order. Each level gets a fresh boot: one game's
population carries state into the next level's. A code hook on each
function's first instruction counts its entries, and every function in
ENTERED must have been entered outside the table load. Equal output on every
row is equivalence of the port's end result for those seeds, not of each
function body step by step. `--mutation-check` corrupts d2d's side three
ways on level 2's object groups and requires each to be reported.
"""
import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from unicorn import UC_HOOK_CODE

import diff_drlg
import drlg
import drlg_generators
import emu

# monsters first, as sweep.sh runs them: after objgroups and drops in the same boot, game.exe's side shows every
# monster with leader 0 (seen 2026-12-17, not traced)
KINDS = ("monsters", "objgroups", "drops", "collision")
LEVELS = [lvl for lvl in range(2, 137) if lvl not in drlg.TOWNS]

# entry -> the d2d file whose port cites it
ENTERED = {
    0x547330: "objgroups.cpp",
    0x5473A0: "objgroups.cpp",
    0x547430: "objgroups.cpp",
    0x5475E0: "monsters.hpp",
    0x54DAC0: "monsters.hpp",
    0x54DB50: "objgroups.cpp",
    0x54E090: "objgroups.cpp",
    0x54E2A0: "objgroups.cpp",
    0x54E3A0: "objgroups.cpp",
    0x54EBC0: "level.hpp",
    0x54EC40: "objgroups.cpp",
    0x54F180: "objgroups.cpp",
    0x54F370: "gamedata.cpp",
    0x54F490: "objgroups.cpp",
    0x54F770: "objgroups.cpp",
    0x54F9D0: "gamedata.cpp",
    0x54FB40: "gamedata.cpp",
    0x54FBB0: "gamedata.cpp",
    0x54FC50: "gamedata.cpp",
    0x54FCB0: "gamedata.cpp",
    0x54FD90: "gamedata.cpp",
    0x5500F0: "gamedata.cpp",
    0x550220: "objgroups.cpp",
    0x5502F0: "objgroups.cpp",
    0x550380: "objgroups.cpp",
    0x550540: "objgroups.cpp",
    0x550C20: "objgroups.cpp",
    0x551150: "objgroups.cpp",
    0x551200: "objgroups.cpp",
    0x551470: "objgroups.cpp",
    0x551580: "objgroups.cpp",
    0x5516C0: "objgroups.cpp",
    0x551850: "objgroups.cpp",
    0x552400: "objgroups.cpp",
    0x552560: "level.hpp",
    0x552AC0: "objgroups.cpp",
    0x552B50: "objgroups.cpp",
    0x573B20: "objgroups.cpp",
    0x594020: "gamedata.cpp",
    0x59D720: "spawning.hpp",
    0x59D830: "objgroups.cpp",
    0x5A0BB0: "objgroups.cpp",
    0x5A0CE0: "objgroups.cpp",
    0x5A4270: "objgroups.cpp",
    0x5B24E0: "objgroups.cpp",
    0x5B2570: "objgroups.cpp",
    0x5B2700: "gamedata.cpp",
    0x5BBBA0: "objgroups.cpp",
    0x5BD300: "objgroups.cpp",
    0x5BE020: "objgroups.cpp",
    0x619DF0: "gamedata.cpp",
    0x61ABB0: "level.hpp",
    0x61AD50: "gamedata.cpp",
    0x6209D0: "gamedata.cpp",
    0x6423D0: "objgroups.cpp",
    0x642BE0: "objgroups.cpp",
    0x64C4C0: "gamedata.cpp",
    0x64C790: "gamedata.cpp",
    0x64CCE0: "gamedata.cpp",
    0x64CD70: "gamedata.cpp",
    0x64DE30: "gamedata.cpp",
    0x66A5D0: "objgroups.cpp",
    0x66AEC0: "objgroups.cpp",
    0x66AF30: "gamedata.cpp",
    0x66BA90: "objgroups.cpp",
    0x66BD50: "gamedata.cpp",
    0x66BE10: "gamedata.cpp",
}
COUNTS = dict.fromkeys(ENTERED, 0)
COUNTING = [False]


def install_counters():
    """Make every Emu created from now on count entries into ENTERED while COUNTING is on."""
    original = emu.Emu.__init__

    def counted(self, *args, **kwargs):
        """Emu.__init__ plus one code hook per entry."""
        original(self, *args, **kwargs)

        def hit(uc, address, size, user):
            """Count one entry made by a level's population, not the table load."""
            if COUNTING[0]:
                COUNTS[address] += 1
        for addr in ENTERED:
            self.mu.hook_add(UC_HOOK_CODE, hit, None, addr, addr)
    emu.Emu.__init__ = counted


def run_level(e, lvl, kind, first, last, env, mutation=None):
    """One level and kind for the seeds; returns (emulator, mismatching seeds)."""
    with tempfile.TemporaryDirectory() as out:
        ours = Path(out, kind)
        ours.mkdir()
        dump = emu.BUILD / "tools/drlg-dump/drlg-dump"
        if subprocess.run([str(dump), emu.data_path(), f"{first}-{last}", str(lvl), str(ours), kind],
                          env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode:
            raise SystemExit(f"drlg-dump failed for level {lvl} {kind}")
        if mutation:
            drlg_generators.mutate(Path(ours, f"{first}.txt"), mutation)
        COUNTING[0] = True
        e, bad = diff_drlg.compare(e, first, last, lvl, kind, ours, env)
        COUNTING[0] = False
    return e, bad


def main():
    """Run every level and kind, require ENTERED entered, and report; or run the three corruptions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seeds", nargs="?", default="1-2")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    first, last = (int(v) for v in args.seeds.split("-"))
    if not 0 <= first <= last <= 0xFFFFFFFF:
        parser.error(f"seeds must be FIRST-LAST with 0 <= FIRST <= LAST: {args.seeds}")
    env = dict(os.environ)
    env["DIFFICULTY"] = "0"                             # Normal, as game.exe's side runs
    env.setdefault("D2_PATCH_INSTALLER", str(Path.home() / "Downloads/Diablo II + LoD/patch/LODPatch_114d.exe"))
    env.setdefault("ORDER", "shuffle")
    install_counters()
    if args.mutation_check:
        e = drlg.boot(fresh=True)
        for how in ("value", "drop", "swap"):
            e, bad = run_level(e, 2, "objgroups", first, last, env, how)
            if not bad:
                raise SystemExit(f"mutation {how}: NOT caught")
            print(f"mutation {how}: caught")
        print("ok: 3 mutations all caught")
        return 0
    mismatches = []
    for lvl in LEVELS:
        e = drlg.boot(fresh=True)
        for kind in KINDS:
            e, bad = run_level(e, lvl, kind, first, last, env)
            if bad:
                mismatches.append((lvl, kind, bad))
    missing = [f"FUN_{addr:08x}" for addr, n in COUNTS.items() if n == 0]
    if mismatches or missing:
        raise SystemExit(f"mismatch {mismatches}; never entered: {missing}")
    print(f"ok: {len(ENTERED)} functions entered; port output equals game.exe on {len(LEVELS) * len(KINDS)} level runs of seeds {first}-{last}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
