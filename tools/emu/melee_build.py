# SPDX-License-Identifier: GPL-3.0-or-later
"""A melee blow's physical damage as it is built, FUN_0057b420, as the oracle.

Run: uv run python melee_build.py [--mutation-check]
     uv run python melee_build.py inc --out ../../tests/melee_build_cases.inc

FUN_0057b420 (ECX unit; EDX 1 for its weapon's damage, 0 for the min / max given: Smite's, FUN_005ce9f0; stack: weapon,
min, max, the record's enhanced damage, flat, SrcDam) runs natively with SrcDam 0x80. The claim, checked against rules::melee_physical (tests/test_melee_build.cpp):
  - min / max are stats 21 / 22 with stat 111 on both, in 256ths;
  - one percent: the record's + stat 25 + strength and dexterity by the weapon's bonuses + the mastery, at least -90;
  - then the unit's own stat 18 joins it for min and stat 17 for max (0x57b504..0x57b5da): what armor and jewelry give.
Hooked (inputs, not the claim): the stat getters FUN_00625480 / FUN_00625500, the weapon FUN_00535bc0, the hands
FUN_0063d340 (1), StrBonus / DexBonus FUN_00629860 / FUN_006298a0, the mastery FUN_00645830, and the roll FUN_0045c3e0,
which returns 0 and leaves its span: max - min.
`inc` prints game.exe's answers for the test; `inc --out FILE` writes them only once the whole run has passed.
"""
import argparse
import hashlib
import random
import sys
import tempfile
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
BUILD = 0x57B420
MASK = 0xFFFFFFFF
MUT = set()
FIELDS = ("given", "low", "high", "s111", "ed", "s25", "s18", "s17", "strength", "dexterity", "str_bonus", "dex_bonus", "mastery")


def signed(value):
    """A 32-bit word as a signed int."""
    value &= MASK
    return value - (1 << 32) if value & 0x80000000 else value


def part(value, percent):
    """value * percent / 100, toward zero."""
    product = value * percent
    return abs(product) // 100 * (1 if product >= 0 else -1)


def model(case):
    """rules::melee_physical re-stated: min and max in 256ths."""
    c = dict(zip(FIELDS, case))
    low, high = (c["low"] + c["s111"]) << 8, (c["high"] + c["s111"]) << 8
    percent = c["ed"] + c["s25"] + part(c["strength"], c["str_bonus"]) + part(c["dexterity"], c["dex_bonus"]) + c["mastery"]
    own = (0, 0) if "no_unit_percent" in MUT else (c["s18"], c["s17"])
    if "floor_last" in MUT:
        percents = [max(percent + each, -90) for each in own]
    else:
        percents = [max(percent, -90) + each for each in own]
    low, high = low + part(low, percents[0]), high + part(high, percents[1])
    return low, max(high, low)


class Game:
    """game.exe with a player and a weapon in the fake heap."""

    def __init__(self, exe):
        """Load the exe, lay out the units, hook the inputs."""
        self.machine = machine = emu.Emu(str(exe))
        self.unit, self.weapon = machine.alloc(0x200), machine.alloc(0x200)
        self.case, self.span = {}, 0
        names = {0x15: "low", 0x16: "high", 0x6F: "s111", 0x19: "s25", 0x12: "s18", 0x11: "s17", 0: "strength", 2: "dexterity"}
        stat = lambda e: self.case[names[e.arg(1)]] & MASK
        hooks = {0x625480: (stat, 3), 0x625500: (stat, 3), 0x535BC0: (lambda e: self.weapon, 0), 0x63D340: (lambda e: 1, 2),
                 0x629860: (lambda e: self.case["str_bonus"], 1), 0x6298A0: (lambda e: self.case["dex_bonus"], 1),
                 0x645830: (lambda e: self.case["mastery"], 4), 0x45C3E0: (self.roll, 0)}
        for addr, (fn, nstack) in hooks.items():
            machine.hook(addr, fn, nstack)

    def roll(self, machine):
        """The roll between min and max: its span, and the lowest draw."""
        self.span = machine.mu.reg_read(UC_X86_REG_EDX)
        return 0

    def run(self, case):
        """FUN_0057b420: (min, max) in 256ths."""
        self.case, self.span = dict(zip(FIELDS, case)), 0
        given = self.case["given"]
        ends = (self.weapon, self.case["low"] << 8, self.case["high"] << 8) if given else (0, 0, 0)
        low = signed(self.machine.call(BUILD, *ends, self.case["ed"] & MASK, 0, 0x80, ecx=self.unit, edx=1 - given, limit=200000))
        return low, low + self.span


def cases():
    """Weapons, bonuses and percents, some under the floor."""
    rng = random.Random(0x57B420)
    made = []
    for _ in range(4000):
        low = rng.randint(1, 120)
        percent = lambda: rng.choice((0, 0, rng.randint(1, 400), rng.randint(-80, 60)))
        made.append((rng.randint(0, 1), low, low + rng.randint(1, 200), rng.choice((0, 0, rng.randint(1, 400))), percent(), percent(),
                     rng.choice((0, rng.randint(1, 300))), rng.choice((0, rng.randint(1, 300))), rng.randint(10, 300), rng.randint(10, 300),
                     rng.choice((0, 75, 100, 110)), rng.choice((0, 0, 50, 75)), rng.choice((0, rng.randint(28, 300)))))
    return made


def run(mutation):
    """Compare game.exe to the model; return (bad, results)."""
    MUT.clear()
    MUT.update(mutation)
    exe = Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    game = Game(exe)
    bad, results = 0, []
    for case in cases():
        got = game.run(case)
        results.append((case, got))
        if got != model(case):
            bad += 1
            if bad <= 10 and not mutation:
                print(f"{case}: game {got} model {model(case)}", file=sys.stderr)
    return bad, results


def write_fixture(out, text):
    """Write `text` to `out` through a staging file in the same directory, removed on failure."""
    handle = tempfile.NamedTemporaryFile("w", dir=Path(out).parent, prefix=Path(out).name + ".", suffix=".tmp", delete=False)
    try:
        with handle:
            handle.write(text)
        Path(handle.name).replace(out)
    except BaseException:
        Path(handle.name).unlink(missing_ok=True)
        raise


def main():
    """Run the oracle; `inc` prints the C++ fixture; --mutation-check proves the mutants are caught."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", default="check", choices=("check", "inc"))
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--out", help="with inc: write the fixture here, after the run has passed")
    args = parser.parse_args()
    if args.mode == "inc" and args.mutation_check:
        parser.error("inc and --mutation-check are separate runs")
    if args.out and args.mode != "inc":
        parser.error("--out goes with inc")
    bad, results = run(())
    if bad:
        print(f"FAIL: {bad} of {len(results)} differ", file=sys.stderr)
        sys.exit(1)
    if args.mode == "inc":
        lines = ["// Stock game.exe 1.14d, FUN_0057b420; generated by tools/emu/melee_build.py inc.",
                 "// " + ", ".join(FIELDS) + "; then game.exe's min, max in 256ths"]
        lines += ["    { " + ", ".join(str(value) for value in case + got) + " }," for case, got in results[:1500]]
        text = "\n".join(lines) + "\n"
        if args.out:
            write_fixture(args.out, text)
        else:
            sys.stdout.write(text)
        return
    print(f"ok: {len(results)} FUN_0057b420 melee builds, 0 differ")
    if args.mutation_check:
        for name in ("no_unit_percent", "floor_last"):
            missed, _ = run((name,))
            if not missed:
                print(f"mutation {name}: NOT caught", file=sys.stderr)
                sys.exit(1)
            print(f"mutation {name}: caught ({missed} differ)")
        print("mutation check ok")


if __name__ == "__main__":
    main()
