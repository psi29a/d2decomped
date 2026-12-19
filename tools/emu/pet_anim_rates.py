# SPDX-License-Identifier: GPL-3.0-or-later
"""The rate game.exe's client draws a pet's animation at, frame by frame, as the oracle.

    uv run python pet_anim_rates.py player-looks  # class state mode velocity rate68/69 plain-advance disguised-advance
    uv run python pet_anim_rates.py player-modes > expected.txt
    cut -d '|' -f1 expected.txt | ../../build/tests/test_pet_anim_rate --player-modes | grep ' | ' > actual.txt
    uv run python pet_anim_rates.py compare expected.txt actual.txt
    uv run python pet_anim_rates.py gen 100000 1 > cases.txt     # `class mode skill speed move speed_pct buff ias rate68 rate69`
    uv run python pet_anim_rates.py game < cases.txt > game.txt   # each case and `| advance`
    ../../build/tests/test_pet_anim_rate --pet-anim-rate < cases.txt | grep ' | ' > d2d.txt
    uv run python pet_anim_rates.py compare game.txt d2d.txt      # `N cases, M differ`; exit 1 on a difference or a bad input

A pet is a monster unit on the client (S->C 0xac, FUN_00466360), and nothing on the way from the host's mode to the
frame drawn sets it apart:
- its stat 0x43 (velocitypercent) starts at 75, the client's monster stat set-up (FUN_004ae8d0, 0x4ae99a);
- a move command (S->C 0x67 / 0x68) carries the host unit's stat 0x43 (FUN_0053b910 at 0x53b9a9, FUN_0053b7f0 at
  0x53b8c6), and the client's unit command FUN_004aff60 takes a velocity that isn't 0 as its own stat 0x43 and
  re-rates the unit (0x4b0d38..0x4b0d7a: FUN_006272b0 by the difference, then FUN_00623f50);
- a mode's start re-rates it too (FUN_00624390's type-1 arm calls FUN_00623f50, 0x6244c0 / 0x6244de);
- its frame step (FUN_004bcbb0, called by FUN_004bdff0) adds that rate (unit +0x4c, a signed word) to the frame
  position (+0x44) each frame (0x4bcda1); 256 is one AnimData frame.
Run here, game.exe's own code: the command tail 0x4b0d38..0x4b0d7f for a moving mode (WL, RN; the velocity 75 + the
case's move + speed_pct + buff), FUN_00623f50 from its entry for any other mode, then one call of FUN_004bcbb0; each
line prints the frame position it reached from 0. FUN_00623f50's hooks are mode_rates.py's (the case's stats, the
mode record's speed); FUN_006272b0 (add to a stat) adds to the case's stat; FUN_004bcbb0 reads the unit's per-mode
frame length and loop flag through unit +0x14 (its MonStats2-side record): a long looping mode here.
Modelled, not traced (the input, as walk_velocity.py): the host's stat 0x43 as d2d splits it (75 from FUN_00573cb0,
the think's pace, the pet's velocitypercent and its buffs'). The cases leave out what d2d draws on another path
(GH: the get-hit rate; KB, BL, DD, SQ), a walk for a row that can't (Velocity 0: a Hydra), S1..S4 for a class
under 0x19a (a moving mode there, FUN_006214a0, on the stat 0x43 of the last move command, not the current walk),
a stat 0x43 of 0 (FUN_004aff60 skips a velocity of 0 and keeps the last), and FRW (d2d gives a pet none).

A case: the MonStats row `class` (a pet's: the summons' rows and revived monsters'), the monster mode (0 DT .. 15
RN), the Skills.txt row of its current skill, the mode record's AnimData speed, the walk's pace (the think's `move`),
the pet's velocitypercent (speed_pct), its buffs' velocitypercent, stat 93 (IAS), stat 68 (attackrate) and stat 69
(other_animrate). d2d's side: one Fight::pets_turn on the pet in that mode, then the rate World::view hands the
drawing (UnitState::rate_pct: view.cpp's play_rate draws AnimData speed x (100 + rate_pct) / 100 a frame). It
carries a whole percent (rounded up for a moving mode, anim_rate_pct); a case matches when d2d's advance is
game.exe's or above it by less than that step: 0 <= speed x (100 + rate_pct) - 100 x advance < max(speed, 100).
"""
import random
import sys

import emu
from mode_rates import Rig as RateRig
from mode_rates import classes_and_skills

USAGE = "usage: pet_anim_rates.py gen N SEED | game < CASES | compare GAME D2D | player-looks | player-modes"

# The player summons' MonStats rows (Skills.txt summon) and revived monsters' (Revive takes any row's corpse). Not the
# Valkyrie or the Decoy: their state (gfxtype 2) has FUN_00645270 rate them as an Amazon, which this hooks out.
PET_ROWS = ["necroskeleton", "necromage", "claygolem", "bloodgolem", "irongolem", "firegolem", "hydra1",
            "druidhawk", "spiritwolf", "fenris", "spiritofbarbs", "heartofwolverine", "oaksage", "plaguepoppy",
            "cycleoflife", "vinecreature", "druidbear", "skeleton1", "zombie1", "fallen1", "goatman1", "sandraider1",
            "vampire1", "minion1"]
LOW_CLASS = 0x19a
MOVING = (2, 15)


def pet_classes():
    """{MonStats row: whether it walks (Velocity above 0; a Hydra stands)} for PET_ROWS."""
    from emu import mpq_cache
    monstats = mpq_cache().read("data\\global\\excel\\monstats.txt").decode("latin1").split("\r\n")
    head = monstats[0].split("\t")
    at_velocity = head.index("Velocity")
    rows = [line.split("\t") for line in monstats[1:] if line.split("\t")[0] not in ("", "Expansion")]
    ids = [row[0] for row in rows]
    return {ids.index(name): int(rows[ids.index(name)][at_velocity] or 0) > 0 for name in PET_ROWS}


def gen(count, seed):
    classes, (_, skills) = pet_classes(), classes_and_skills()
    rng = random.Random(seed)
    made = 0
    while made < count:
        cls = rng.choice(list(classes))
        modes = [0, 1, 4, 5, 7] + (list(MOVING) if classes[cls] else []) + ([8, 9, 10, 11] if cls >= LOW_CLASS else [])
        mode = rng.choice(modes)
        move = rng.choice((0, 0, 15, rng.randint(40, 79), 100, rng.randint(-50, 100)))
        speed_pct, buff = rng.choice((0, 0, rng.randint(-90, 100))), rng.choice((0, 0, rng.randint(-50, 50)))
        if 75 + move + speed_pct + buff == 0:
            continue
        print(cls, mode, rng.choice(skills), rng.choice((256, 256, 128, 200, rng.randint(1, 512))), move, speed_pct, buff,
              rng.choice((0, 0, rng.randint(-100, 200))), rng.choice((100, 100, 150, 50, rng.randint(-100, 300))),
              rng.choice((100, 100, 150, 50, rng.randint(-100, 300))))
        made += 1


class Rig(RateRig):
    def __init__(self, *, native_look=False):
        super().__init__(native_look=native_look)
        self.disguise = None
        self.queried = False
        e = self.e
        e.hook(0x6272b0, self.add_stat, 4)
        self.command, self.frame, self.monster_data, self.lengths = e.alloc(0x40), e.alloc(0x40), e.alloc(0x10), e.alloc(0x200)

    def state(self, e):
        if e.arg(0) == self.unit and e.arg(1) == self.disguise:
            self.queried = True
            return 1
        return super().state(e)

    def add_stat(self, e):
        if e.arg(0) == self.unit:
            self.stats[e.arg(1)] = (self.stats.get(e.arg(1), 0) + e.arg(2)) & 0xffffffff
        return 0

    def run_pet(self, cls, mode, skill, speed, move, speed_pct, buff, ias, rate68, rate69):
        from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_ESP
        e = self.e
        e.mu.mem_write(self.instance, bytes(0x40))
        self.skill, self.held = skill, 0
        self.stats = {0x43: 75, 96: 0, 99: 0, 102: 0, 93: ias, 0x44: rate68, 0x45: rate69}
        e.mu.mem_write(self.unit, bytes(0x200))
        e.mu.mem_write(self.record, bytes(0x40))
        e.w32(self.unit, 1)
        e.w32(self.unit + 4, cls)
        self.queried = False
        if self.disguise is not None:
            e.w32(self.unit + 0xc8, 8)
        e.w32(self.unit + 0x10, mode)
        e.w32(self.unit + 0x2c, self.path)
        e.w32(self.unit + 0x50, self.record)
        e.w32(self.record + 0xc, speed)
        e.call(0x623f50, self.unit, 0, 0)                  # the mode's start (FUN_00624390)
        if mode in MOVING:                                 # the move command's tail in FUN_004aff60
            e.mu.mem_write(self.command, bytes(0x40))
            e.w32(self.command + 0x10, 75 + move + speed_pct + buff)
            e.w32(self.frame + 0x40 - 0x14, 1)             # [ebp - 0x14]: a command with its record
            e.mu.reg_write(UC_X86_REG_EBP, self.frame + 0x40)
            e.mu.reg_write(UC_X86_REG_ESP, emu.STACK + emu.STACK_SIZE - 0x1000)
            e.mu.reg_write(UC_X86_REG_EBX, self.command)
            e.mu.reg_write(UC_X86_REG_ESI, self.unit)
            e.mu.emu_start(0x4b0d38, 0x4b0d7f)
        e.w32(self.unit + 0x14, self.monster_data)       # FUN_004bcbb0: a long looping mode from frame 0
        e.w32(self.monster_data, self.lengths)
        e.mu.mem_write(self.lengths, bytes(0x200))
        e.w32(self.lengths + 0xd8 + 4 * mode, 0x7f00)
        e.mu.mem_write(self.lengths + 0x108 + mode, b"\x01")
        e.w32(self.unit + 0x44, 0)
        e.call(0x4bcbb0, regs={"eax": self.unit})
        return str(e.s32(self.unit + 0x44))


def game():
    rig = Rig()
    for line in sys.stdin:
        field = line.split()
        if not field:
            continue
        print(line.strip(), "|", rig.run_pet(*(int(f) for f in field[:10])))


def integer(field):
    try:
        int(field)
    except ValueError:
        return False
    return True


def rows(path):
    out = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            if "|" not in line:
                sys.exit(f"malformed line in {path}: {line.strip()!r}")
            case, result = line.split("|", 1)
            case, result = case.split(), result.split()
            if len(case) != 10 or len(result) != 1 or not all(integer(field) for field in case + result):
                sys.exit(f"malformed line in {path}: {line.strip()!r} (10 case fields and 1 result, integers)")
            out.append((case, int(result[0])))
    return out


def compare(game_path, d2d_path):
    game_rows, d2d_rows = rows(game_path), rows(d2d_path)
    if not game_rows or len(game_rows) != len(d2d_rows):
        sys.exit(f"empty or unequal: {len(game_rows)} game, {len(d2d_rows)} d2d (an empty file is not a pass)")
    differ = 0
    for (g_case, advance), (d_case, rate_pct) in zip(game_rows, d2d_rows, strict=True):
        if g_case != d_case:
            sys.exit(f"cases out of step: game {' '.join(g_case)}, d2d {' '.join(d_case)}")
        speed = int(g_case[3])
        over = speed * (100 + rate_pct) - 100 * advance
        if not 0 <= over < max(speed, 100):
            differ += 1
            if differ <= 20:
                print(f"DIFF {' '.join(g_case)}: game advance {advance}, d2d rate_pct {rate_pct} ({speed * (100 + rate_pct) / 100:g} a frame)")
    print(f"{len(game_rows)} cases, {differ} differ")
    sys.exit(1 if differ else 0)


def player_looks(as_cases):
    """Compare the same monster with and without its player disguise in FUN_00645270; as_cases prints the disguised
    advance as a case for test_pet_anim_rate --player-modes."""
    rig = Rig(native_look=True)
    for cls, state in ((356, 63), (357, 93), (417, 119), (418, 119)):
        for mode in (1, 2, 4, 5, 7, 15):
            for velocity in ((25, 75, 125, 175) if mode in MOVING else (75,)):
                for rate in (50, 100, 150):
                    case = (cls, mode, 0, 256, velocity - 75, 0, 0, 0, rate, rate)
                    rig.disguise = None
                    plain = rig.run_pet(*case)
                    rig.disguise = state
                    disguised = rig.run_pet(*case)
                    if not rig.queried:
                        sys.exit(f"state {state} was not checked for {cls} mode {mode}")
                    if as_cases:
                        # The command already includes the run bonus. pets_turn adds it to the pace.
                        pace = velocity - 75 - (50 if mode == 15 else 0)
                        print(cls, mode, 0, 256, pace, 0, 0, 0, rate, rate, "|", disguised)
                    else:
                        print(cls, state, mode, velocity, rate, plain, disguised)


def main():
    a = sys.argv[1:]
    if a in (["player-looks"], ["player-modes"]):
        player_looks(a == ["player-modes"])
        return
    if not a or (a[0], len(a)) not in {("gen", 3), ("game", 1), ("compare", 3)}:
        sys.exit(USAGE)
    if a[0] == "gen":
        gen(int(a[1]), int(a[2]))
    elif a[0] == "game":
        game()
    else:
        compare(a[1], a[2])


if __name__ == "__main__":
    main()
