# SPDX-License-Identifier: GPL-3.0-or-later
"""Run game.exe's level generator over every level and require each d2d-ported DRLG function below entered.

    D2_BUILD=<build dir with tools/drlg-dump and tools/mpq-cat> uv run python drlg_entered.py [first-last] [--mutation-check]

drlg_generators.py's method, for the generator's smaller functions: every
level 1..136 is made for seeds 1..3 (the default) by game.exe in the
emulator and by build/tools/drlg-dump (d2d's C++ port), and diff_drlg.compare()
diffs the level dump and tiles, the rooms' units brought up in shuffled
order, and the rooms' seeds. A code hook on each function's first
instruction counts its entries, and every function in ENTERED must have
been entered outside the table load. Equal output on every row is
equivalence of the port's end result for those seeds, not of each function
body step by step: a function's own intermediate state is not compared.
`--mutation-check` corrupts d2d's side three ways on one level and
requires each to be reported.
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

KINDS = ("tiles", "units", "seeds")
LEVELS = range(1, 137)

# entry -> the components/drlg file whose port cites it
ENTERED = {
    0x642240: "maze.cpp",
    0x642520: "maze.cpp",
    0x642590: "maze.cpp",
    0x642920: "outdoor_data.hpp",
    0x666680: "maze.cpp",
    0x666710: "room_tiles.cpp",
    0x6667D0: "room_tiles.cpp",
    0x666ED0: "maze.cpp",
    0x667510: "room_tiles.cpp",
    0x667620: "room_tiles.cpp",
    0x667890: "room_tiles.cpp",
    0x668100: "maze.hpp",
    0x66B3E0: "maze.cpp",
    0x66B560: "maze.cpp",
    0x66B5E0: "maze.cpp",
    0x66B6A0: "outdoor.cpp",
    0x66B800: "drlg.hpp",
    0x66B860: "room_tiles.hpp",
    0x66B880: "outdoor_data.cpp",
    0x66B970: "maze.cpp",
    0x66BC20: "room_tiles.hpp",
    0x66C3D0: "room_tiles.hpp",
    0x66C580: "room_tiles.hpp",
    0x66C870: "room_tiles.hpp",
    0x66CA50: "room_tiles.hpp",
    0x66CCB0: "room_tiles.cpp",
    0x66CF60: "room_tiles.hpp",
    0x66D110: "outdoor.hpp",
    0x66D700: "room_tiles.cpp",
    0x66D960: "room_tiles.hpp",
    0x66D9E0: "room_tiles.cpp",
    0x66DF40: "outdoor.cpp",
    0x66E060: "outdoor.cpp",
    0x66E260: "room_tiles.cpp",
    0x66E4C0: "room_tiles.cpp",
    0x66E580: "room_tiles.cpp",
    0x66E620: "room_tiles.cpp",
    0x66E9B0: "room_tiles.cpp",
    0x66EC10: "room_tiles.cpp",
    0x66EE40: "outdoor.cpp",
    0x66F240: "outdoor_data.hpp",
    0x66F3B0: "outdoor.cpp",
    0x66F520: "outdoor.cpp",
    0x66F690: "outdoor.cpp",
    0x66FA10: "outdoor.cpp",
    0x670170: "outdoor.cpp",
    0x6706A0: "outdoor.cpp",
    0x670750: "outdoor.cpp",
    0x670880: "maze.cpp",
    0x670C70: "maze.cpp",
    0x670EB0: "maze.cpp",
    0x670F60: "maze.cpp",
    0x6711A0: "maze.cpp",
    0x671210: "maze.cpp",
    0x671320: "maze.cpp",
    0x671430: "maze.cpp",
    0x6714D0: "maze.cpp",
    0x6718C0: "maze.cpp",
    0x672340: "maze.cpp",
    0x6723E0: "maze.cpp",
    0x672460: "maze.cpp",
    0x6724A0: "maze.cpp",
    0x6724E0: "maze.cpp",
    0x672550: "maze.cpp",
    0x672610: "maze.cpp",
    0x6726D0: "maze.cpp",
    0x6727A0: "maze.cpp",
    0x672810: "maze.cpp",
    0x672BE0: "maze.cpp",
    0x672DC0: "maze.cpp",
    0x672E50: "maze.cpp",
    0x672EA0: "maze.cpp",
    0x672F00: "maze.cpp",
    0x672F60: "maze.cpp",
    0x673000: "maze.cpp",
    0x6730B0: "maze.cpp",
    0x673120: "maze.cpp",
    0x673320: "maze.cpp",
    0x673530: "maze.cpp",
    0x6735F0: "maze.cpp",
    0x6738C0: "maze.cpp",
    0x673A60: "maze.cpp",
    0x673B30: "maze.cpp",
    0x674040: "outdoor.cpp",
    0x674120: "outdoor.cpp",
    0x674230: "outdoor.cpp",
    0x674320: "outdoor.cpp",
    0x6743C0: "outdoor.cpp",
    0x6744F0: "outdoor.cpp",
    0x674730: "outdoor.cpp",
    0x674920: "outdoor.cpp",
    0x674B70: "outdoor.cpp",
    0x674E40: "outdoor.cpp",
    0x675080: "outdoor.cpp",
    0x6752A0: "outdoor.cpp",
    0x675360: "outdoor.cpp",
    0x675600: "outdoor.cpp",
    0x675670: "outdoor.cpp",
    0x676DD0: "drlg.cpp",
    0x676EB0: "drlg.hpp",
    0x676F50: "drlg.hpp",
    0x677030: "drlg.hpp",
    0x6770A0: "drlg.hpp",
    0x677110: "drlg.hpp",
    0x677180: "drlg.cpp",
    0x6772C0: "drlg.cpp",
    0x6775C0: "outdoor_data.cpp",
    0x6777D0: "drlg.cpp",
    0x678910: "drlg.cpp",
    0x678CF0: "outdoor.cpp",
    0x67C600: "outdoor.cpp",
    0x67C760: "outdoor.cpp",
    0x67C8E0: "outdoor.cpp",
    0x67CE20: "outdoor.cpp",
    0x67D050: "outdoor.cpp",
    0x67D2D0: "outdoor.cpp",
    0x67D8E0: "drlg.cpp",
    0x67DA70: "outdoor.cpp",
    0x67DCF0: "outdoor.cpp",
    0x67DEF0: "outdoor.cpp",
    0x67E000: "outdoor.cpp",
    0x67E080: "outdoor.cpp",
    0x67E0E0: "outdoor.cpp",
    0x67E160: "outdoor.cpp",
    0x67E240: "outdoor.cpp",
    0x67E4B0: "outdoor.cpp",
    0x67E560: "outdoor.cpp",
    0x67E600: "outdoor.cpp",
    0x67E660: "outdoor.cpp",
    0x67E6A0: "outdoor.cpp",
    0x67E840: "outdoor.cpp",
    0x67E890: "outdoor.cpp",
    0x67E910: "outdoor.cpp",
    0x67EAD0: "outdoor.cpp",
    0x67EC30: "outdoor.cpp",
    0x67ED70: "outdoor.cpp",
    0x67EED0: "outdoor.cpp",
    0x67F190: "outdoor.cpp",
    0x67F3B0: "outdoor.cpp",
    0x67F450: "outdoor.cpp",
    0x67F470: "outdoor.cpp",
    0x67F560: "outdoor.cpp",
    0x67F5C0: "outdoor.cpp",
    0x67F630: "outdoor.cpp",
    0x67F670: "outdoor.cpp",
    0x67F6F0: "outdoor.cpp",
    0x67F740: "outdoor.cpp",
    0x67F7D0: "outdoor.cpp",
    0x67F830: "outdoor.cpp",
    0x67F870: "outdoor.cpp",
    0x67F8D0: "outdoor.cpp",
    0x67F920: "outdoor.cpp",
    0x67F980: "outdoor.cpp",
    0x67FC70: "outdoor.cpp",
    0x67FD20: "outdoor.cpp",
    0x67FE90: "outdoor.cpp",
    0x680070: "outdoor.cpp",
    0x6801A0: "outdoor.cpp",
    0x680200: "outdoor.cpp",
    0x6803D0: "outdoor.cpp",
    0x6804E0: "outdoor.cpp",
    0x680580: "outdoor.cpp",
    0x6807F0: "outdoor.cpp",
    0x680C80: "outdoor.cpp",
    0x680CC0: "outdoor.cpp",
    0x680D70: "outdoor.cpp",
    0x681000: "outdoor.cpp",
    0x681240: "outdoor.cpp",
    0x681420: "outdoor.cpp",
    0x681560: "outdoor.cpp",
    0x681630: "outdoor.cpp",
    0x6817D0: "outdoor.cpp",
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
            """Count one entry made by a level's generation, not the table load."""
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
    parser.add_argument("seeds", nargs="?", default="1-3")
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
    e = drlg.boot()
    if args.mutation_check:
        for how in ("value", "drop", "swap"):
            e, bad = run_level(e, 2, "tiles", first, last, env, how)
            if not bad:
                raise SystemExit(f"mutation {how}: NOT caught")
            print(f"mutation {how}: caught")
        print("ok: 3 mutations all caught")
        return 0
    mismatches = []
    for lvl in LEVELS:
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
