# SPDX-License-Identifier: GPL-3.0-or-later
r"""Check the skill body FUN_005d0c40 in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python redemption_apply.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005d0c40

FUN_005d0c40 (`0x5d0c40..0x5d0d67`, four stack words and `ret 0x10`) is the body of skill 0x7c, which
the decompile names Redemption (missiles.md:1322): it raises the life and the mana of the unit it is
handed in EDX. Its first argument is a record that has to pass `FUN_006456d0` (`corpse_selectable_2`)
and that gets a state set at the end.

    005d0c4b  mov esi,edx                                    ; the unit whose stats move; EDX is not
                                                             ; set here, it reaches this function from
                                                             ; its caller's caller
    005d0c53  mov eax,[0x744304] / cmp ebx,[eax+0xba0]        ; the skill id: signed and inside the
    005d0c64  imul edi,edi,0x23c / add edi,[eax+0xb98]        ; Skills table (skills.md:106), else 0
    005d0c78  mov eax,[ebp+8] / call 0x6456d0 / test eax,eax  ; the first argument, and it has to pass
                                                             ; corpse_selectable_2
    005d0c91  cmp dword [ebp+0x14],0 / jne second             ; with the fourth word set there is no
                                                             ; draw check at all
    005d0c97..005d0ca9  calc1, the row's +0x138, evaluated by FUN_00646ca0 on that unit
    005d0cac  mov edx,0x64 / lea ecx,[esi+0x20] / call 0x45c390  ; a draw in [0,100) off the unit's own
    005d0cb9  cmp eax,[ebp+0x14] / jge end                    ; seed (ai-control.md:167): it has to fall
                                                             ; under calc1 or nothing happens
    005d0cc2..005d0ccf  calc2, the row's +0x13c, the same way, and shifted by 8
    005d0cd6  push esi / call 0x625d10                        ; the unit's maximum life
    005d0ce7  push 0 / push 6 / push esi / call 0x625480      ; its life (stat 6, collision.md:1267)
    005d0cef..005d0cfd  the smaller of those two, compared signed, and SetStat (FUN_00627260) with it
    005d0d02..005d0d3c  the same three steps for calc3 (+0x140), the maximum mana (FUN_00625d60) and
                        stat 8, each capped at its own maximum
    005d0d41  mov esi,[ebp+8] / push 1 / push 0x63 / call 0x639db0  ; state 99 set on the first argument
    005d0d4e  and dword [esi+0xc4],0xfffffff9                 ; bits 2 and 3 of its +0xc4 cleared

Two details worth writing down. The unit whose stats move arrives in EDX, which this function never
sets, so it passes through from whoever called the event callbacks that hold this address; and the cap
comparison is signed (`cmp ecx,eax / jge`), so a calc large enough to shift out of 32 bits compares as
negative rather than as the wrap it is. Every failure path answers 0 with nothing left recorded, and
the success path answers 1 after the state and the word are done.

## The oracle

A Skills row carries three planted calc offsets, two units are planted (one of them with a life, a
maximum, a mana and a maximum behind it) and every callee is hooked: `corpse_selectable_2` answers what
the case plants, each `FUN_00646ca0` pops the next planted calc result, the draw answers the planted
roll, the stat getters answer planted values and `SetStat` only records. The model derives the same
calls, the same two new stat values under the same signed cap, the state and the masked word, then
diffs them against the run and reads that word back out of memory.

`--mutation-check` bends the model one defect at a time and requires each to fail; the fixed cases go
first so `--count 1` reaches them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5D0C40
STOCK = bytes.fromhex("558bec53")       # push ebp; mov ebp,esp; push ebx
assert len(STOCK) == 4, f"STOCK is {len(STOCK)} bytes"

TABLES_G = 0x744304            # the data tables (skills.md:106)
SKILL_BASE = 0xB98              # Skills.txt rows
SKILL_COUNT = 0xBA0
ROW_STRIDE = 0x23C
CALC_FIRST = 0x138              # calc1, calc2 and calc3 are the offsets this row carries
CALC_STEP = 4
LIFE_MAX = 0x625D10             # the unit's maximum life (names.tsv)
MANA_MAX = 0x625D60             # its maximum mana
STAT_GET = 0x625480             # unit_stat_value(unit, id, layer)
STAT_SET = 0x627260             # SetStat(unit, id, value, 0)
SELECT = 0x6456D0               # corpse_selectable_2(record), one word
CALC_AT = 0x646CA0              # skill_calc_at(unit, offset, skill, level), four words
DRAW = 0x45C390                 # seed_rand_below's twin: fastcall ECX a seed, EDX an upper bound
STATE_SET = 0x639DB0            # unit_set_state_checked(unit, state, on)
SKILL = 0x7C                    # skill 124, Redemption (missiles.md:1322)
LIFE_STAT = 6
MANA_STAT = 8
STATE = 0x63
UNIT_SIZE = 0xD0
CALL_LIMIT = 20_000


class CaseFailure(Exception):
    pass


def signed(value):
    """A dword as the C comparison of `cmp`/`jge` sees it."""
    return value - (1 << 32) if value >> 31 else value


def capped(ceiling, total):
    """The game's choice between two dwords: the smaller one, compared signed."""
    return min(signed(ceiling), signed(total)) & 0xFFFFFFFF


def plant(machine, case):
    """A Skills row with three calc offsets and two units, one of them carrying a word."""
    machine.w32(TABLES_G, case["tables"])
    machine.w32(case["tables"] + SKILL_BASE, case["rows"])
    machine.w32(case["tables"] + SKILL_COUNT, case["row_count"])
    if case["rows"]:                              # address 0 is unmapped here, and that is the case
        for index in range(case["row_count"]):   # where the row table sits at 0: nothing to plant
            row = case["rows"] + index * ROW_STRIDE
            for slot in range(3):
                machine.w32(row + CALC_FIRST + slot * CALC_STEP, case["offsets"][slot])
    machine.w32(case["stats_unit"] + 0xC4, case["word"])
    if case["guard"]:
        machine.w32(case["guard"] + 0xC4, case["word"])


class World:
    """One emulator's hooks: every callee records and answers what the case plants."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} head bytes "
                             f"the oracle reads")
        machine.hook(SELECT, self._select, 1)
        machine.hook(CALC_AT, self._calc, 4)
        machine.hook(DRAW, self._draw, 0)
        machine.hook(LIFE_MAX, self._life_max, 1)
        machine.hook(MANA_MAX, self._mana_max, 1)
        machine.hook(STAT_GET, self._stat_get, 3)
        machine.hook(STAT_SET, self._stat_set, 4)
        machine.hook(STATE_SET, self._state, 3)

    def _select(self, event):
        """corpse_selectable_2: the record it is given."""
        self.log.append(("select", event.arg(0)))
        return event.select_answer

    def _calc(self, event):
        """skill_calc_at: the unit, the calc offset, the skill and its level."""
        words = tuple(event.arg(index) for index in range(4))
        self.log.append(("calc",) + words)
        if event.calcs:
            return event.calcs.pop(0)
        return 0

    def _draw(self, event):
        """The seed draw: the seed it takes and its upper bound."""
        registers = event.mu
        self.log.append(("draw", registers.reg_read(UC_X86_REG_ECX),
                         registers.reg_read(UC_X86_REG_EDX)))
        return event.roll

    def _life_max(self, event):
        """The maximum-life getter."""
        self.log.append(("maximum", LIFE_MAX))
        return event.maximums[LIFE_MAX]

    def _mana_max(self, event):
        """The maximum-mana getter."""
        self.log.append(("maximum", MANA_MAX))
        return event.maximums[MANA_MAX]

    def _stat_get(self, event):
        """unit_stat_value: the unit, the stat and its layer."""
        words = tuple(event.arg(index) for index in range(3))
        self.log.append(("stat",) + words)
        return event.stats[words[1]]

    def _stat_set(self, event):
        """SetStat: the unit, the stat, the value and the last word."""
        self.log.append(("set",) + tuple(event.arg(index) for index in range(4)))
        return 0

    def _state(self, event):
        """unit_set_state_checked: the unit, the state and whether it goes on."""
        self.log.append(("state",) + tuple(event.arg(index) for index in range(3)))
        return 1


class Machine(emu.Emu):
    """The emulator with the fields these hooks read."""

    def __init__(self, path):
        super().__init__(path)
        self.select_answer = 0
        self.calcs = []
        self.roll = 0
        self.maximums = {}
        self.stats = {}


def claim_on(case, name):
    """Whether this run plants that defect in the model."""
    return case.get("claim") == name


def expected(machine, case):
    """The rows one case should record and the answer it should hand back.

    The gates read what was planted, so a bent gate shows up as rows the run does not make or misses
    ones it does.
    """
    log = []
    skill = signed(case["skill"])
    count = machine.r32(case["tables"] + SKILL_COUNT)
    if skill < 0 or skill >= count:
        return log, 0
    row = case["rows"] + skill * ROW_STRIDE
    if not row and not claim_on(case, "row_gate_dropped"):
        return log, 0                            # its row pointer came out zero (0x5d0c72)
    if not case["guard"]:
        return log, 0
    log.append(("select", case["guard"]))
    if case["select_answer"] == 0:
        return log, 0

    # the row's own words at +0x138..+0x140 are the calc offsets this body is handed; a table at
    # address 0 is not mapped here, so that one case reads what was planted instead
    offsets = ([machine.r32(row + CALC_FIRST + slot * CALC_STEP) for slot in range(3)]
               if case["rows"] else list(case["offsets"]))
    answers = list(case["calcs"])

    def next_calc():
        return answers.pop(0) if answers else 0

    draws_run = (case["flag"] == 0 or claim_on(case, "flag_block_always_runs")) \
        and not claim_on(case, "flag_block_never_runs")
    if draws_run:
        first = next_calc()
        log.append(("calc", case["stats_unit"], offsets[0], skill, case["level"]))
        log.append(("draw", case["stats_unit"] + 0x20, 0x64))
        if signed(case["roll"]) >= signed(first) and not claim_on(case, "roll_gate_dropped"):
            return log, 0

    second = next_calc() * (1 if claim_on(case, "calc2_not_shifted") else 0x100)
    life_max = machine.maximums[LIFE_MAX]
    log.append(("calc", case["stats_unit"], offsets[1], skill, case["level"]))
    log.append(("maximum", LIFE_MAX))
    log.append(("stat", case["stats_unit"], 5 if claim_on(case, "life_stat_bent") else LIFE_STAT, 0))
    log.append(("set", case["stats_unit"], LIFE_STAT,
                capped(life_max, (machine.stats[LIFE_STAT] + second) & 0xFFFFFFFF), 0))

    third = next_calc()
    mana_max = machine.maximums[MANA_MAX] if not claim_on(case, "mana_cap_from_life") else life_max
    log.append(("calc", case["stats_unit"], offsets[2], skill, case["level"]))
    log.append(("maximum", MANA_MAX))
    log.append(("stat", case["stats_unit"], MANA_STAT, 0))
    log.append(("set", case["stats_unit"], MANA_STAT,
                capped(mana_max, (machine.stats[MANA_STAT] + third * 0x100) & 0xFFFFFFFF), 0))
    if not claim_on(case, "state_not_set"):
        log.append(("state", case["guard"], STATE, 1))
    return log, 1


def verify(machine, world, case, claim=None):
    """Run the body and diff its rows, its answer and the word against the model."""
    planted = dict(case)
    planted["claim"] = claim
    machine.select_answer = case["select_answer"]
    machine.calcs = list(case["calcs"])
    machine.roll = case["roll"]
    machine.maximums = {LIFE_MAX: case["life_max"], MANA_MAX: case["mana_max"]}
    machine.stats = {LIFE_STAT: case["life"], MANA_STAT: case["mana"]}
    plant(machine, planted)
    world.log.clear()
    got = machine.call(FUNC, case["guard"], case["skill"], case["level"], case["flag"],
                       regs={"edx": case["stats_unit"]}, limit=CALL_LIMIT) & 0xFFFFFFFF
    want, answer = expected(machine, planted)
    if world.log != want:
        raise CaseFailure(diff(world.log, want))
    if got != (answer & 0xFFFFFFFF):
        raise CaseFailure(f"the answer is {got:#x}, the model says {answer & 0xFFFFFFFF:#x}")
    masked = case["word"]
    if answer and not claim_on(planted, "guard_word_left_alone"):
        masked &= 0xFFFFFFF9                     # bits 2 and 3, on the success path only
    if case["guard"]:
        word = machine.r32(case["guard"] + 0xC4)
        if word != masked:
            raise CaseFailure(f"the word at +0xc4 is {word:#x}, the model says {masked:#x}")
    return case


def diff(rows, want):
    """The first row that disagrees, for the failure text."""
    for index in range(max(len(rows), len(want))):
        got = rows[index] if index < len(rows) else None
        asked = want[index] if index < len(want) else None
        if got != asked:
            return f"row {index}: got {got} want {asked}"
    return "the run and the model differ past their last row"


def make(machine, seed, **overrides):
    """A case: a skill id, a level, two units and every answer a callee gives.

    `rows_base_zero` plants the table at address 0, which is where the body's own `je` at 0x5d0c72
    sends a skill whose row pointer comes out zero.
    """
    rng = random.Random(seed)
    case = {"seed": seed, "skill": SKILL if rng.random() < 0.8 else rng.randrange(-2, 8),
            "level": rng.choice((1, 3, rng.randrange(40))), "flag": rng.choice((0, 0, 1)),
            "select_answer": rng.choice((1, 1, 2)),
            "calcs": tuple(rng.choice((0, 5, 60, 1 << 20, (1 << 31) - 1)) for _ in range(4)),
            "roll": rng.randrange(100),
            "life": rng.choice((0, 17, 200, (1 << 31) - 8)),
            "life_max": rng.choice((0, 17, 200, (1 << 31) - 8)),
            "mana": rng.choice((0, 9, 120)), "mana_max": rng.choice((0, 9, 120)),
            "word": rng.getrandbits(32), "row_count": rng.choice((128, 130)), "rows_base_zero": False,
            "offsets": tuple(rng.randrange(0x400) for _ in range(3)), "claim": None}
    case.update(overrides)
    if case["rows_base_zero"]:
        case["rows"] = 0
    else:
        case["rows"] = machine.alloc((case["row_count"] + 1) * ROW_STRIDE)
    case["tables"] = machine.alloc(0xC00)
    if "guard" not in overrides:
        case["guard"] = machine.alloc(UNIT_SIZE)
    case["stats_unit"] = machine.alloc(UNIT_SIZE)
    return case


FIXED = (
    ("both_stats_raised", {"skill": SKILL, "flag": 0, "calcs": (50, 4, 6), "roll": 10}),
    ("draw_over_calc1", {"flag": 0, "calcs": (10, 4, 6), "roll": 40}),
    ("flag_skips_the_draw", {"flag": 1, "calcs": (0, 4, 6), "roll": 99}),
    ("skill_past_the_table", {"skill": 400}),
    ("negative_skill", {"skill": -1}),
    ("no_record", {"guard": 0}),
    ("record_rejected", {"select_answer": 0}),
    ("empty_row_table", {"rows_base_zero": True, "skill": 0}),
    ("life_already_full", {"flag": 1, "calcs": (0, 4, 6), "life": 200, "life_max": 200}),
    ("mana_capped", {"flag": 1, "calcs": (0, 4, 200), "mana": 9, "mana_max": 120}),
    ("calc_shifts_out_of_range", {"flag": 1, "calcs": (0, 1 << 24, 6)}),
    ("mana_cap_is_not_the_life_cap", {"flag": 1, "calcs": (0, 4, 300), "life_max": 200,
                                      "mana_max": 9, "mana": 9}),
)

CLAIMS = ("roll_gate_dropped", "flag_block_always_runs", "flag_block_never_runs",
          "calc2_not_shifted", "life_stat_bent", "mana_cap_from_life", "state_not_set",
          "guard_word_left_alone", "row_gate_dropped")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = Machine(str(exe))
    world = World(machine)

    fixed = []
    for index, (name, overrides) in enumerate(FIXED):
        case = make(machine, 640_000 + index * 57, **overrides)
        run_case(machine, world, case)
        fixed.append((name, case))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        case = make(machine, seed + made)
        run_case(machine, world, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} redemption_apply")

    if args.mutation_check:
        for claim in CLAIMS:
            caught, probe = False, 0
            while not caught and probe < 60:      # the fixed cases first, then random probes
                if probe < len(fixed):
                    case, label = fixed[probe][1], f"fixed {fixed[probe][0]}"
                else:
                    step = seed + 9_000 + probe
                    case = make(machine, step)
                    label = f"seed {step}"
                baseline(machine, world, case, label)
                try:
                    verify(machine, world, case, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


def baseline(machine, world, case, label):
    """The model and the run agree before any defect is planted."""
    try:
        verify(machine, world, case)
    except CaseFailure as err:
        raise SystemExit(f"baseline probe failed ({label}): {err}") from None


def run_case(machine, world, case):
    try:
        verify(machine, world, case)
    except CaseFailure as err:
        raise SystemExit(f"case failed (seed {case['seed']}): {err}") from None


if __name__ == "__main__":
    main()