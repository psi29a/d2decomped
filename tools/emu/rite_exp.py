# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: FUN_0058c5c0 FUN_00570880
"""The Rite of Passage's experience (FUN_0058c5c0, its level-up FUN_00570880) as the oracle.

    set -o pipefail   # a failed step stops the chain: no compare of partial outputs
    uv run python rite_exp.py gen 100000 1 > cases.txt &&       # `difficulty exp`
    uv run python rite_exp.py game < cases.txt > game.txt &&     # each case and `| exp lastexp level statpts skillpts sounds`
    ../../build/tests/test_rite_exp --rite-exp < cases.txt | grep ' | ' > d2d.txt &&
    uv run python rite_exp.py compare game.txt d2d.txt           # `N cases, M differ`; exit 1 on a difference or a bad input
    inc=../../tests/rite_exp_cases.inc     # the tracked file replaced only on success
    uv run python rite_exp.py inc 2000 1 > "$inc.tmp" && mv "$inc.tmp" "$inc" || rm -f "$inc.tmp"

A case: the game's difficulty (0 .. 2, game +0x6d) and the player's experience (stat 13, 0 .. CAP). The player is a
Sorceress (class 1) whose level (stat 12) is the one its experience reaches in TABLE and whose stat 30 (nextexp) is
FUN_00611800 of that level, as every level-up leaves it (0x5708dd); TABLE is a made-up Experience table (no game data):
row 0 MaxLvl 99, row L + 1 (FUN_00611800's level L, the experience that ends level L) L * L * L * 3700 up to L = 97,
the cap 3520485254 from L = 98 on, every class alike, at the dword pointer 0x96c8a8. CharStats (data tables
[0x744304] +0xbc4, 7 rows of 0xc4) is made up too: every class's life / stamina / mana per level 2 / 1 / 3 (+0x43 /
+0x44 / +0x45) and stat points per level 5 (+0x50).
FUN_0058c5c0 (ESI the player, the stack the game) runs for real from its start: the quest message FUN_005455b0
(hooked), MaxLvl FUN_00611830, the award (1.4M / 20M / 40M by difficulty) cut to FUN_00611800 of level + 1 less level's,
then its loop: a step whose award reaches stat 30 less stat 13 (FUN_006253b0, hooked) sets stat 13 to stat 30 and stat
29 to that need (FUN_00627260, hooked: the stats kept), and runs FUN_00570880 for real (its level from FUN_00611860,
stat 30, the maxima 7 / 9 / 11 and their refill FUN_00625d10 / 25d60 / 25db0 hooked to 1000 / 2000 / 3000, stat and
skill points by FUN_006272b0 hooked, FUN_00536850, the unit sound event FUN_00553380, FUN_005538d0, FUN_0055f500 and
FUN_0055fde0 hooked and recorded, [0x883d50] 0); a smaller award is added to stat 13. A line prints stat 13, 29
(LASTEXP when not set), 12, 4 and 5 after and the count of FUN_00553380(player, 2) calls.
d2d's side: World::rite_experience on the World's own player (tests/game/test_rite_exp.cpp), the cursor_level_up cues.
"""
import random
import re
import sys

USAGE = "usage: rite_exp.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
FIELDS, OUT = 2, 6
CAP, MAX_LEVEL, CLASS = 3520485254, 99, 1
DIFF, EXP = (0, 2), (0, CAP)
LASTEXP, STATPTS, SKILLPTS = 12345, 7, 3        # stats 29, 4 and 5 before
LIFE, STAMINA, MANA, STAT_PER_LEVEL = 2, 1, 3, 5
RITE, MESSAGE, SET_STAT, ADD_STAT, BASE_STAT, STAT = 0x58C5C0, 0x5455B0, 0x627260, 0x6272B0, 0x6253B0, 0x625480
LEVEL_UP, MAX_LIFE, MAX_MANA, MAX_STAMINA = 0x570880, 0x625D10, 0x625D60, 0x625DB0
TAILS = (0x536850, 1), (0x553380, 1), (0x5538D0, 1), (0x55F500, 0), (0x55FDE0, 1)
EXPERIENCE, TABLES, NOTIFY, SOUND = 0x96C8A8, 0x744304, 0x883D50, 0x553380
PLAYER_ID = 7


def table():
    """Experience rows 0 .. 101 for one class: row 0 MaxLvl, row L + 1 level L's experience."""
    rows = [MAX_LEVEL]
    for level in range(101):
        rows.append(level ** 3 * 3700 if level < MAX_LEVEL - 1 else CAP)
    return rows


TABLE = table()


def level_of(exp):
    """The level `exp` reaches (FUN_00611860's walk: from level 0, one for each row at or under it, at most MaxLvl)."""
    level = 0
    while level < MAX_LEVEL and exp >= TABLE[level + 1]:
        level += 1
    return level


def integer(field):
    """A decimal field as test_rite_exp's `>>` reads it: an optional sign and digits (no `_`, no spaces)."""
    if not re.fullmatch(r"[+-]?[0-9]+", field):
        return False
    try:
        int(field)
    except ValueError:
        return False
    return True


def signed(value):
    return value - (1 << 32) if value & 0x80000000 else value


class Rig:
    def __init__(self):
        import emu
        from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP
        self.emu, self.eip, self.ecx, self.edx = emu, UC_X86_REG_EIP, UC_X86_REG_ECX, UC_X86_REG_EDX
        e = self.e = emu.Emu()
        self.game, self.player = e.alloc(0x100), e.alloc(0x100)
        rows = e.alloc(8 * 4 * len(TABLE))
        e.mu.mem_write(rows, b"".join(v.to_bytes(4, "little") for v in TABLE for _ in range(8)))
        e.w32(EXPERIENCE, rows)
        charstats, tables = e.alloc(7 * 0xC4), e.alloc(0x1000)
        for cls in range(7):
            row = charstats + cls * 0xC4
            e.mu.mem_write(row + 0x43, bytes((LIFE, STAMINA, MANA)))
            e.mu.mem_write(row + 0x50, bytes((STAT_PER_LEVEL,)))
        e.w32(tables + 0xBC4, charstats)
        e.w32(tables + 0xBC8, 7)
        e.w32(TABLES, tables)
        e.w32(NOTIFY, 0)
        e.w32(self.player, 0)                    # a player, class 1, id PLAYER_ID
        e.w32(self.player + 4, CLASS)
        e.w32(self.player + 0xC, PLAYER_ID)
        self.stats, self.calls = {}, []
        hooks = [(MESSAGE, self.message, 0), (SET_STAT, self.set_stat, 4), (ADD_STAT, self.add_stat, 4),
                 (BASE_STAT, self.get_stat, 3), (STAT, self.get_stat, 3),
                 (MAX_LIFE, lambda e: self.maximum(e, 1000), 1), (MAX_MANA, lambda e: self.maximum(e, 2000), 1),
                 (MAX_STAMINA, lambda e: self.maximum(e, 3000), 1)]
        hooks += [(addr, self.tail(addr), nstack) for addr, nstack in TAILS]
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def message(self, e):
        if (e.mu.reg_read(self.ecx), e.mu.reg_read(self.edx)) != (self.game, self.player):
            raise AssertionError("FUN_005455b0 not handed the game and the player")
        self.calls.append("q")
        return 0

    def get_stat(self, e):
        unit, index, layer = e.arg(0), e.arg(1), e.arg(2)
        if unit != self.player or layer != 0 or index not in self.stats:
            raise AssertionError(f"stat read ({unit:#x}, {index:#x}, {layer})")
        return self.stats[index] & 0xFFFFFFFF

    def set_stat(self, e):
        unit, index, value, layer = e.arg(0), e.arg(1), e.arg(2), e.arg(3)
        if unit != self.player or layer != 0:
            raise AssertionError(f"FUN_00627260({unit:#x}, {index:#x}, {value:#x}, {layer})")
        self.stats[index] = value
        return 0

    def add_stat(self, e):
        unit, index, value, layer = e.arg(0), e.arg(1), e.arg(2), e.arg(3)
        if unit != self.player or layer != 0 or index not in (4, 5):
            raise AssertionError(f"FUN_006272b0({unit:#x}, {index:#x}, {value:#x}, {layer})")
        self.stats[index] = (self.stats[index] + value) & 0xFFFFFFFF
        return 0

    def maximum(self, e, value):
        if e.arg(0) != self.player:
            raise AssertionError("a maximum read not of the player")
        return value

    def tail(self, addr):
        def record(e):
            if addr == SOUND:
                if e.mu.reg_read(self.ecx) != self.player:
                    raise AssertionError("FUN_00553380 not on the player")
                self.calls.append(f"s{e.mu.reg_read(self.edx)}")
            else:
                self.calls.append(f"{addr:x}")
            return 0
        return record

    def run(self, difficulty, exp):
        level = level_of(exp)
        self.e.mu.mem_write(self.game + 0x6D, bytes((difficulty,)))
        self.stats = {4: STATPTS, 5: SKILLPTS, 6: 500, 7: 600, 9: 700, 11: 800, 12: level, 13: exp, 0x1D: LASTEXP,
                      0x1E: TABLE[level + 1]}
        self.calls = []
        self.e.call(RITE, self.game, regs={"esi": self.player}, limit=500000)
        if self.e.mu.reg_read(self.eip) != self.emu.RET_MAGIC:   # a cut-off run must not pass for a result
            raise AssertionError(f"{RITE:#x} did not return within its instruction limit")
        if self.calls[:1] != ["q"]:
            raise AssertionError(f"calls {self.calls}")
        steps = self.calls[1:]
        one = ["536850", "s2", "5538d0", "55f500", "55fde0"]
        if len(steps) % len(one) or steps != one * (len(steps) // len(one)):
            raise AssertionError(f"calls {self.calls}")
        sounds = steps.count("s2")
        s = self.stats
        return s[13], signed(s[0x1D]), s[12], signed(s[4]), signed(s[5]), sounds


def gen(count, seed):
    rng = random.Random(seed)
    for difficulty in range(3):                  # the edges: a level's ends, the cap
        for exp in (0, 1, 3699, 3700, TABLE[11] - 1, TABLE[50] - 1, TABLE[97] - 1, TABLE[98] - 1, TABLE[98], CAP):
            print(difficulty, exp)
    for _ in range(count):
        level = rng.randint(1, 98)
        low, high = TABLE[level], TABLE[level + 1]
        exp = rng.choice((rng.randint(low, high - 1), max(high - 1 - rng.randint(0, 40000000), low), rng.randint(*EXP)))
        print(rng.randint(*DIFF), exp)


def parse(line):
    field = line.split()
    if len(field) != FIELDS or not all(integer(f) for f in field):
        sys.exit(f"bad case: {line.strip()!r}")
    difficulty, exp = (int(f) for f in field)
    if not DIFF[0] <= difficulty <= DIFF[1] or not EXP[0] <= exp <= EXP[1]:
        sys.exit(f"case out of range: {line.strip()!r}")
    return difficulty, exp


def cases(lines):
    rig = Rig()
    for line in lines:
        if not line.strip():
            continue
        difficulty, exp = parse(line)
        yield difficulty, exp, rig.run(difficulty, exp)


def rows(path):
    out = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            if line.count("|") != 1:
                sys.exit(f"malformed line in {path}: {line.strip()!r}")
            case, result = line.split("|")
            case, result = case.split(), result.split()
            if len(case) != FIELDS or len(result) != OUT or not all(integer(f) for f in case + result):
                sys.exit(f"malformed line in {path}: {line.strip()!r}")
            parse(" ".join(case))
            out.append((case, result))
    return out


def compare(game_path, d2d_path):
    game_rows, d2d_rows = rows(game_path), rows(d2d_path)
    if not game_rows or len(game_rows) != len(d2d_rows):
        sys.exit(f"empty or unequal: {len(game_rows)} game, {len(d2d_rows)} d2d (an empty file is not a pass)")
    differ = 0
    for (g_case, g_out), (d_case, d_out) in zip(game_rows, d2d_rows, strict=True):
        if g_case != d_case:
            sys.exit(f"cases out of step: game {' '.join(g_case)}, d2d {' '.join(d_case)}")
        if g_out != d_out:
            differ += 1
            if differ <= 20:
                print(f"DIFF {' '.join(g_case)}: game {' '.join(g_out)}, d2d {' '.join(d_out)}")
    print(f"{len(game_rows)} cases, {differ} differ")
    sys.exit(1 if differ else 0)


def inc(count, seed):
    rng = random.Random(f"rite exp inc {seed}")
    lines = [f"{d} {exp}" for d in range(3) for exp in (0, 3699, TABLE[11] - 1, TABLE[97] - 1, TABLE[98] - 1, CAP)]
    while len(lines) < count:
        level = rng.randint(1, 98)
        low, high = TABLE[level], TABLE[level + 1]
        exp = rng.choice((rng.randint(low, high - 1), max(high - 1 - rng.randint(0, 40000000), low)))
        lines.append(f"{rng.randint(*DIFF)} {exp}")
    print("// Stock game.exe 1.14d: the Rite of Passage's experience (FUN_0058c5c0, its level-up FUN_00570880),")
    print(f"// on tools/emu/rite_exp.py's made-up Experience and CharStats tables; generated by tools/emu/rite_exp.py inc {count} {seed}.")
    print(f"// difficulty exp | exp' lastexp' (stat 29, {LASTEXP} when not set) level' statpts' skillpts' sounds (FUN_00553380(player, 2))")
    print("struct RiteExpCase { int difficulty; unsigned exp; unsigned after; int last; int level; int statpts; int skillpts; int sounds; };")
    print("constexpr RiteExpCase kRiteExpCases[] = {")
    for difficulty, exp, (after, last, level, statpts, skillpts, sounds) in cases(lines):
        print(f"    {{ {difficulty}, {exp}u, {after}u, {last}, {level}, {statpts}, {skillpts}, {sounds} }},")
    print("};")


def main():
    a = sys.argv[1:]
    if not a or (a[0], len(a)) not in {("gen", 3), ("game", 1), ("compare", 3), ("inc", 3)}:
        sys.exit(USAGE)
    if a[0] in ("gen", "inc") and not all(integer(f) for f in a[1:]):
        sys.exit(USAGE)
    if a[0] == "gen":
        gen(int(a[1]), int(a[2]))
    elif a[0] == "game":
        for difficulty, exp, out in cases(sys.stdin):
            print(difficulty, exp, "|", *out)
    elif a[0] == "inc":
        inc(int(a[1]), int(a[2]))
    else:
        compare(a[1], a[2])


if __name__ == "__main__":
    main()
