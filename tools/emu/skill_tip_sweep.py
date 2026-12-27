# SPDX-License-Identifier: GPL-3.0-or-later
"""Every 1.14d skill's whole tooltip: game.exe's builders against d2d's.

    D2_MPQ_DIR=/path/to/data D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe D2_BUILD=/path/to/build \\
        uv run python skill_tip_sweep.py [--mutation-check] [--levels N] [--show N]

Runs FUN_004eef00 (the tree), FUN_004ef410 (the tree with no points) and
FUN_004ef990 (the buttons) with the installed English tables for every skill
with a SkillDesc row, at several levels, with and without points in the other
skills, and compares each tooltip, lines and colours, with what
test_skill_tip_text --sweep prints for d2d. Hooks stand in for the unit's
skill nodes and levels, its clvl and mastery stats, the learned flag and the
font measure. A button's corner box (FUN_004ed3f0, the scroll or
tome count) is compared after a '^'. Game text: keep the output local.
"""
# gaps-runs: FUN_004eef00 FUN_004ef410 FUN_004ef990 FUN_004edea0
import argparse
import os
import subprocess
import sys
import tempfile

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

import emu
import skill_tips

NODES = 0x40


def wsprintf(e):
    """emu.py's wsprintfA, but "%c" takes its argument's low byte, as Windows' does."""
    if e.cstr(e.arg(1)) == "%c":
        e.mu.mem_write(e.arg(0), bytes((e.arg(2) & 0xff, 0)))
        return 1, 0
    return plain_wsprintf(e)


plain_wsprintf, emu.Emu.w_wsprintfA = emu.Emu.w_wsprintfA, wsprintf
ENTRY = {"tree": 0x4eef00, "need": 0x4ef410, "button": 0x4ef990}
# kind, level, base, other skills' points, mastery %, difficulty, learned
SHAPES = (
    ("tree", 0, 0, 0, 0, 0, 0), ("tree", 0, 0, 7, 0, 0, 1), ("tree", 1, 1, 0, 0, 0, 1), ("tree", 5, 3, 0, 0, 0, 1),
    ("tree", 3, 0, 1, 0, 0, 1), ("tree", 20, 20, 0, 0, 0, 1), ("tree", 25, 20, 20, 35, 0, 1), ("tree", 60, 20, 20, 120, 2, 1),
    ("need", 0, 0, 0, 0, 0, 0), ("need", 0, 0, 20, 0, 0, 1),
    ("button", 1, 1, 0, 0, 0, 1), ("button", 7, 3, 20, 35, 0, 1), ("button", 25, 20, 20, 0, 2, 1),
)


class Oracle:
    def __init__(self, exe=None):
        self.game = game = skill_tips.boot(exe)
        self.unit = game.alloc(0x200)
        self.nodes = game.alloc(NODES * 0x400)
        self.queued = []
        game.hook(0x6439b0, self.find_skill, 1)
        game.hook(0x643810, self.best_skill, 0)
        game.hook(0x6442a0, self.skill_level, 3)
        game.hook(0x625480, self.stat, 3)
        game.hook(0x4ed480, self.any_learned, 1)
        game.hook(0x502520, self.measure, 1)
        game.mu.hook_add(UC_HOOK_CODE, self.queue, begin=0x502280, end=0x502280)
        tables = game.r32(0x744304)
        self.rows, self.count = game.r32(tables + 0xb98), game.r32(tables + 0xba0)

    def expect(self, what, got, want):
        if got not in want:
            raise AssertionError(f"{what}: {got:#x} with {self.skill} level {self.level}")

    def find_skill(self, game):
        self.expect("FUN_006439b0 unit", game.mu.reg_read(UC_X86_REG_ECX), (self.unit,))
        self.expect("FUN_006439b0 owner", game.arg(0), (0xffffffff,))
        return self.node(game.mu.reg_read(UC_X86_REG_EDX))

    def best_skill(self, game):
        self.expect("FUN_00643810 unit", game.mu.reg_read(UC_X86_REG_EAX), (self.unit,))
        return self.node(game.mu.reg_read(UC_X86_REG_ESI) & 0xffff)

    def any_learned(self, game):
        self.expect("FUN_004ed480 unit", game.arg(0), (self.unit,))
        return self.learned

    def node(self, skill):
        level, base = self.levels(skill)
        if not (level or base) or skill >= 0x400:
            return 0
        address = self.nodes + skill * NODES
        self.game.w32(address, self.rows + skill * 0x23c)
        return address

    def levels(self, skill):
        return (self.level, self.base) if skill == self.skill else (self.synergy, self.synergy)

    def skill_level(self, game):
        self.expect("FUN_006442a0 unit", game.arg(0), (self.unit,))
        self.expect("FUN_006442a0 flag", game.arg(2), (0, 1))
        node = game.arg(1)
        if not node:
            return 0
        level, base = self.levels((node - self.nodes) // NODES)
        return level if game.arg(2) else base

    def stat(self, game):
        self.expect("FUN_00625480 unit", game.arg(0), (self.unit, 0))     # 0: no local player here
        self.expect("FUN_00625480 layer", game.arg(2), (0,))
        stat = game.arg(1)
        return self.clvl if stat == 12 else self.mastery if 329 <= stat <= 332 else 0

    @staticmethod
    def measure(game):
        game.w32(game.mu.reg_read(UC_X86_REG_EDX), 100)
        game.w32(game.arg(0), 120)
        return 0

    def queue(self, mu, address, size, data):
        self.queued.append(skill_tips.wide(self.game, mu.reg_read(UC_X86_REG_ECX)))

    def described(self, skill):
        return bool(self.game.call(0x4a89d0, ecx=skill))

    def tooltip(self, case):
        kind, self.skill, self.level, self.base, self.synergy, self.mastery, self.clvl, unit_class, difficulty, _, _, self.learned = case
        game = self.game
        game.w32(0x7a060c, difficulty)
        game.w32(self.unit, 0)
        game.w32(self.unit + 4, unit_class)
        self.queued.clear()
        game.call(ENTRY[kind], self.level, 0, 400, 180, ecx=self.unit, edx=self.skill, limit=2_000_000)
        assert game.mu.reg_read(emu.UC_X86_REG_EIP) == emu.RET_MAGIC, case
        # The tooltip is queued last; a scroll's or tome's corner box before it.
        return (self.queued[-1] if self.queued else ""), "".join(self.queued[:-1])


def canonical(text):
    """The queued string (bottom line first, colours carrying on) as test_skill_tip_text prints lines."""
    colour, lines = 0, []
    for line in text.split("\n"):
        runs = []
        for index, part in enumerate(line.split("\xffc")):
            if index:
                colour, part = ord(part[0]) - ord("0"), part[1:]
                colour = colour if colour < 13 else 0
            if part:
                if runs and runs[-1][0] == colour:
                    runs[-1][1] += part
                else:
                    runs.append([colour, part])
        lines.append(runs)
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    return "".join("".join(f"{c}:{t}~" for c, t in runs) + "|" for runs in reversed(lines))


def merge(line):
    """d2d's runs joined where the colour doesn't change."""
    lines = []
    for text in line.split("|")[:-1]:
        runs = []
        for run in text.split("~")[:-1]:
            colour, part = run.split(":", 1)
            if runs and runs[-1][0] == colour:
                runs[-1][1] += part
            else:
                runs.append([colour, part])
        lines.append("".join(f"{c}:{t}~" for c, t in runs) + "|")
    return "".join(lines)


def cases(oracle, every):
    """SHAPES for every skill, and with `every`, each button at every level 1..every."""
    game = oracle.game
    for skill in range(oracle.count):
        if not oracle.described(skill):
            continue
        record = oracle.rows + skill * 0x23c
        unit_class = game.read(record + 0xc, 1)[0]
        classed, unit_class = unit_class < 7, unit_class if unit_class < 7 else 0
        maxlvl = int.from_bytes(game.read(record + 0x12c, 2), "little", signed=True)
        maxlvl = maxlvl if maxlvl > 0 else 20
        for kind, level, base, synergy, mastery, difficulty, learned in SHAPES:
            if kind != "button" and not classed:        # no tree has a skill of no class
                continue
            item = int(level > 0 and base == 0)
            yield (kind, skill, level, base, synergy, mastery, 30, unit_class, difficulty, int(base >= maxlvl), item, learned)
        for level in range(1, every + 1):
            yield ("button", skill, level, level, 0, 0, 30, unit_class, 0, 0, 0, 1)
    # Attack on each class's button: the Assassin's has a line of its own (0x5722).
    for unit_class in range(7):
        yield ("button", 0, 1, 1, 0, 0, 30, unit_class, 0, 0, 0, 1)


def ours(wanted):
    binary = os.path.join(os.environ.get("D2_BUILD", "../../build"), "tests", "test_skill_tip_text")
    with tempfile.NamedTemporaryFile("w", suffix=".cases") as listing:
        for case in wanted:
            listing.write(" ".join(map(str, case)) + "\n")
        listing.flush()
        result = subprocess.run([binary, "--sweep", listing.name], capture_output=True, check=True)
    lines = result.stdout.decode("utf-8", "replace").split("\n")
    out = ["^".join(merge(box) for box in line.split(" ", 8)[8].split("^")) for line in lines if line.startswith("tip ")]
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--levels", type=int, default=0, help="also each button at every level 1..N")
    parser.add_argument("--show", type=int, default=20, help="differences to print")
    args = parser.parse_args()
    oracle = Oracle(args.exe)
    wanted = list(cases(oracle, args.levels))
    theirs = ["^".join(canonical(box) for box in oracle.tooltip(case)) for case in wanted]
    mine = ours(wanted)
    if len(mine) != len(theirs):
        sys.exit(f"d2d printed {len(mine)} tooltips for {len(wanted)} cases")
    differs = [(case, a, b) for case, a, b in zip(wanted, theirs, mine) if a != b]
    for case, a, b in differs[:args.show]:
        print(f"{case}\n  game {a}\n  d2d  {b}")
    print(f"{len(wanted)} tooltips of {len({case[1] for case in wanted})} skills, {len(differs)} differ "
          f"({len({case[1] for case, _, _ in differs})} skills)")
    if args.mutation_check:
        mutants = {
            "a line dropped": lambda text: "|".join(text.split("|")[1:]),
            "white read as red": lambda text: text.replace("0:", "1:"),
            "lines bottom first": lambda text: "|".join(reversed(text.split("|")[:-1])) + "|",
            "no corner box": lambda text: text.split("^")[0] + "^",
        }
        for name, mutant in mutants.items():
            caught = sum(mutant(a) != b for a, b in zip(theirs, mine)) - len(differs)
            if caught <= 0:
                sys.exit(f"mutation survived: {name}")
            print(f"mutation caught: {name} ({caught} more differ)")
        for name, column in (("d2d given no synergy points", 4), ("d2d given no mastery", 5)):
            changed = ours([case[:column] + (0,) + case[column + 1:] for case in wanted])
            caught = sum(a != b for a, b in zip(theirs, changed)) - len(differs)
            if caught <= 0:
                sys.exit(f"mutation survived: {name}")
            print(f"mutation caught: {name} ({caught} more differ)")
    if differs:
        sys.exit(1)


if __name__ == "__main__":
    main()
