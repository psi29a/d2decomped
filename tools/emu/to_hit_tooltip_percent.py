# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004A7354 (to_hit_tooltip_percent), the to-hit tooltip arithmetic body.

    cd tools/emu && .venv/bin/python to_hit_tooltip_percent.py --exe <game.exe> --mutation-check

# gaps-runs: 004a7354

One stack word (`ret 4`), entered directly: this is the body FUN_004A7340
falls through into at 0x4a7354 after its zero-rating guard, so a zero word
here runs the whole path instead of answering 0. The frame's EBP comes from
the caller (hit_chance.py reaches it only through the guarded entry); this
oracle supplies it, base() - 0xc, which lines the word up at [ebp+8] and the
RET_MAGIC up for the epilogue's `mov esp, ebp; pop ebp; ret 4`.

The body takes the client player (FUN_00463dd0), checks the difficulty byte
(FUN_0044dcd0, 0..2 or fatal line 0x18e) and the hovered monster's class
(FUN_00466dc0, within MonStats or fatal line 0x193), asks FUN_006538a0 for
the monster's defence (six words: class, the ladder flag of FUN_0044dca0, the
difficulty, the row level word, 2, an output buffer; the answer lands in the
buffer's +8 dword), scales it by 10/12 when the row's align byte at +0x4c is
not 1 and the game is not an expansion and the difficulty is not 0 (the rule
apps/d2d/panels/char_tooltips.cpp:64 cites), adds FUN_004a7300's rating bonus,
shares rating x 100 / (rating + defence) with either negative side moved to
the other and 100 when both are zero, then scales by the player's stat 12
(FUN_00625480) over the row level word: clamp(2 * pct * stat / (level + stat),
5, 0x5f). hit_chance.py runs the same arithmetic through FUN_004A7340; this
oracle pins the direct entry, including what a zero or negative word does.
Every callee is hooked and answers from this script -- checked against
game.exe only.
"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "zero_arg_short_circuit",
    "difficulty_guard_off_by_one",
    "negative_class_kept",
    "scale_align_gate_inverted",
    "scale_expansion_gate_wrong",
    "scale_divisor_ten",
    "negative_defense_kept",
    "negative_rating_kept",
    "both_zero_pct_not_100",
    "final_levels_swapped",
    "clamp_low_four",
    "stat_id_wrong",
)

FUNC = 0x4A7354                 # the body, one stack word; EBP supplied by the caller
NAME = "to_hit_tooltip_percent"
CLIENT_PLAYER = 0x463DD0        # the client's own player; no arguments
DIFFICULTY = 0x44DCD0           # byte [0x7a060c]: 0..2 or the fatal at line 0x18e
IS_EXPANSION = 0x44DCC0         # dword [0x7a04f4]; nonzero blocks the 10/12 scale
GET_CLASS = 0x466DC0            # the hovered monster's class, signed-checked against MonStats
LADDER_OR_ONE = 0x44DCA0        # the ladder flag; becomes monster_stats' second word
MONSTER_STATS = 0x6538A0        # six words (class, flag, difficulty, level, 2, buffer); nstack 6
RATING_BONUS = 0x4A7300         # adds its CharStats bonus to EAX; fastcall, the answer here
UNIT_STAT_VALUE = 0x625480      # (player, 12, 0) cdecl: the player level of the share
ASSERT_LINE = 0x408090          # assert_caller_address: takes the line, returns its own address
APP_ERROR = 0x408A60            # AppError("", ...) with the string at 0x6cc837
FATAL_EXIT = 0x681E09           # the exit; hooked to end the run with a marker

ROWS = 8                        # how many MonStats rows this oracle plants
ROW_SIZE = 0x1A8                # one class row
TABLE_GLOBAL = 0x744304         # [[this] + 0xa78] the rows, [this + 0xa80] their count
BLOCK_BASE_FIELD = 0xA78
BLOCK_COUNT_FIELD = 0xA80
ROW_FLAG_FIELD = 0x4C           # the align byte: 1 keeps a defence unscaled
ROW_LEVEL_FIELD = 0xAA          # three difficulty words; [idx] is the row level
LEVEL_SLOTS = 3
STAT_ID = 0xC                   # the player stat unit_stat_value reads here
ASSERT_DIFFICULTY = 0x18E
ASSERT_CLASS = 0x193
STR_EMPTY = 0x6CC837            # AppError's string
ASSERT_RETURNS = 0xA55A0001     # what assert_caller_address answers here; never dereferenced


def base():
    """The stack top machine.call starts at; the plain ret lands back on it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def frame_base():
    """The EBP a direct entry gets: its +8 is the word and its epilogue lands on base()."""
    return base() - 0xC


def run_direct(machine, case):
    """One call at the body's own entry state, which machine.call cannot build.

    The body reads its locals below EBP with no sub of its own: FUN_004A7340's
    `sub esp, 0x40` is what keeps its frame's stack traffic clear of the
    0x38-byte buffer at [ebp-0x40]. machine.call lands ESP one word below EBP,
    so every call's return address would sit inside the buffer and the fill
    would zero them; here ESP starts at [ebp-0x40] instead, exactly as after
    that sub. The word goes at [ebp+8] and RET_MAGIC at [ebp+4], where the
    epilogue's `mov esp, ebp; pop ebp; ret 4` reads them.
    """
    machine.w32(base() - 0x4, case.arg & 0xFFFFFFFF)
    machine.w32(base() - 0x8, emu.RET_MAGIC)
    machine.w32(frame_base(), 0)             # the saved-ebp slot the epilogue pops
    mu = machine.mu
    mu.reg_write(UC_X86_REG_EBP, frame_base())
    mu.reg_write(UC_X86_REG_ESP, base() - 0x4C)
    for register in (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                     UC_X86_REG_ESI, UC_X86_REG_EDI):
        mu.reg_write(register, 0)
    mu.emu_start(FUNC, emu.RET_MAGIC, count=400000)
    return mu.reg_read(UC_X86_REG_EAX)


def signed(value):
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value & 0x80000000 else value


def divide(top, bottom):
    """C signed division (idiv and the x*10/12 magic alike): truncates toward zero."""
    quotient = abs(top) // abs(bottom)
    return quotient if (top < 0) == (bottom < 0) else -quotient


class CaseFailure(Exception):
    pass


class FatalStop(Exception):
    """FUN_00681e09's exit: the run ended in the assert trio, not at a ret."""


class Case:
    """One run: the incoming word and every hooked helper's answers."""

    def __init__(self, arg=0x1234, difficulty=1, cls=2, row_flag=0,
                 row_levels=(10, 20, 30), expansion=0, ladder=0x4444,
                 rating=100, defense=120, player_level=90):
        self.arg = arg
        self.difficulty = difficulty      # the byte FUN_0044dcd0 answers; only its low byte counts
        self.cls = cls                    # as a word: 0xffffffff is the class -1
        self.row_flag = row_flag          # what every planted row's +0x4c holds
        self.row_levels = tuple(row_levels)
        self.expansion = expansion        # what FUN_0044dcc0 answers
        self.ladder = ladder              # what FUN_0044dca0 answers
        self.rating = rating              # what FUN_004a7300 answers (signed)
        self.defense = defense            # what monster_stats writes to its buffer +8 (signed)
        self.player_level = player_level  # what unit_stat_value answers
        self.record = 0
        self.player = 0

    def plant(self, machine):
        block = machine.alloc(0x20)
        array = machine.alloc((ROWS + 1) * ROW_SIZE)     # row -1 stays readable for the record
        rows = array + ROW_SIZE
        flag = bytes([self.row_flag & 0xFF])
        for index in range(-1, ROWS):
            row = rows + index * ROW_SIZE
            machine.mu.mem_write(row, b"\0" * ROW_SIZE)
            machine.mu.mem_write(row + ROW_FLAG_FIELD, flag)
            for slot in range(LEVEL_SLOTS):
                level = self.row_levels[slot] if slot < len(self.row_levels) else 0
                machine.mu.mem_write(row + ROW_LEVEL_FIELD + 2 * slot, struct.pack("<h", level))
        machine.w32(block + BLOCK_BASE_FIELD, rows)
        machine.w32(block + BLOCK_COUNT_FIELD, ROWS)
        machine.w32(TABLE_GLOBAL, block)
        self.player = machine.alloc(0x40)


class Rig:
    """Every helper answers from the case; each call is recorded with its arguments."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(CLIENT_PLAYER, self.on_client_player, 0)
        machine.hook(DIFFICULTY, self.on_difficulty, 0)
        machine.hook(IS_EXPANSION, self.on_is_expansion, 0)
        machine.hook(GET_CLASS, self.on_get_class, 0)
        machine.hook(LADDER_OR_ONE, self.on_ladder_or_one, 0)
        machine.hook(MONSTER_STATS, self.on_monster_stats, 6)
        machine.hook(RATING_BONUS, self.on_rating_bonus, 0)
        machine.hook(UNIT_STAT_VALUE, self.on_unit_stat_value, 3)
        machine.hook(ASSERT_LINE, self.on_assert_line, 0)
        machine.hook(APP_ERROR, self.on_app_error, 0)
        machine.hook(FATAL_EXIT, self.on_fatal, 1)

    def arm(self, case):
        self.case = case

    @staticmethod
    def args(machine, count):
        return tuple(machine.arg(index) for index in range(count))

    def on_client_player(self, machine):
        self.events.append(("client_player",))
        return self.case.player & 0xFFFFFFFF

    def on_difficulty(self, machine):
        value = self.case.difficulty & 0xFFFFFFFF
        self.events.append(("difficulty", value))
        return value

    def on_is_expansion(self, machine):
        self.events.append(("is_expansion",))
        return self.case.expansion & 0xFFFFFFFF

    def on_get_class(self, machine):
        self.events.append(("get_class",))
        return self.case.cls & 0xFFFFFFFF

    def on_ladder_or_one(self, machine):
        self.events.append(("ladder_or_one",))
        return self.case.ladder & 0xFFFFFFFF

    def on_monster_stats(self, machine):
        answer = self.args(machine, 6)
        self.events.append(("monster_stats", *answer))
        machine.w32(answer[5] + 8, signed(self.case.defense) & 0xFFFFFFFF)
        return 0

    def on_rating_bonus(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        eax = machine.mu.reg_read(UC_X86_REG_EAX)
        self.events.append(("rating_bonus", ecx, eax))
        return self.case.rating & 0xFFFFFFFF

    def on_unit_stat_value(self, machine):
        self.events.append(("unit_stat_value", *self.args(machine, 3)))
        return self.case.player_level & 0xFFFFFFFF

    def on_assert_line(self, machine):
        self.events.append(("assert_line", *self.args(machine, 1)))
        return ASSERT_RETURNS

    def on_app_error(self, machine):
        self.events.append(("app_error", *self.args(machine, 2)))
        return 0

    def on_fatal(self, machine):
        self.events.append(("fatal", *self.args(machine, 1)))
        raise FatalStop


def plan(case, mutation=None):
    """The events and the return game.exe's own code produces; one expectation bends per claim.

    Mirrors 0x4a7354..0x4a7490: both lookups gate everything, the align byte,
    the expansion flag and a zero difficulty each keep a defence unscaled,
    either negative side of the share moves to the other, and the tail holds
    the result to 5..0x5f. A direct entry runs on a zero word too: the guard
    belongs to FUN_004A7340's first five instructions, not to this body.
    """
    word = case.arg & 0xFFFFFFFF
    if mutation == "zero_arg_short_circuit" and word == 0:
        return [], {"fatal": None, "return": 0}

    events = [("client_player",)]
    idx = case.difficulty & 0xFF
    events.append(("difficulty", case.difficulty & 0xFFFFFFFF))
    over = idx > 3 if mutation == "difficulty_guard_off_by_one" else idx >= 3
    if over:
        events.extend([("assert_line", ASSERT_DIFFICULTY),
                       ("app_error", STR_EMPTY, ASSERT_RETURNS), ("fatal", 0xFFFFFFFF)])
        return events, {"fatal": ASSERT_DIFFICULTY, "return": None}

    events.append(("get_class",))
    cls = signed(case.cls)
    if cls >= ROWS or (cls < 0 and mutation != "negative_class_kept"):
        events.extend([("assert_line", ASSERT_CLASS),
                       ("app_error", STR_EMPTY, ASSERT_RETURNS), ("fatal", 0xFFFFFFFF)])
        return events, {"fatal": ASSERT_CLASS, "return": None}

    level = case.row_levels[idx] if idx < len(case.row_levels) else 0
    events.append(("ladder_or_one",))
    events.append(("monster_stats", case.cls & 0xFFFFFFFF, case.ladder & 0xFFFFFFFF,
                   idx, level & 0xFFFFFFFF, 2, frame_base() - 0x40))

    defence = signed(case.defense)
    scale_stage = (case.row_flag != 1) if mutation != "scale_align_gate_inverted" else (case.row_flag == 1)
    if scale_stage:
        events.append(("is_expansion",))
        if case.expansion == 0 or mutation == "scale_expansion_gate_wrong":
            events.append(("difficulty", case.difficulty & 0xFFFFFFFF))
            if idx != 0:
                divisor = 10 if mutation == "scale_divisor_ten" else 12
                defence = divide(defence * 10, divisor)

    events.append(("rating_bonus", case.player & 0xFFFFFFFF, word))
    rating = signed(case.rating)
    stat_id = (STAT_ID + 1) if mutation == "stat_id_wrong" else STAT_ID
    events.append(("unit_stat_value", case.player & 0xFFFFFFFF, stat_id, 0))
    stat = signed(case.player_level)

    if defence < 0 and mutation != "negative_defense_kept":
        rating -= defence
        defence = 0
    if rating < 0 and mutation != "negative_rating_kept":
        defence -= rating
        rating = 0
    if rating == 0 and defence == 0:
        pct = 0 if mutation == "both_zero_pct_not_100" else 100
    else:
        pct = divide(rating * 100, rating + defence)

    first = stat if mutation != "final_levels_swapped" else level
    result = divide(first * pct * 2, level + stat)
    low = 4 if mutation == "clamp_low_four" else 5
    if result < low:
        result = low
    elif result > 0x5F:
        result = 0x5F
    return events, {"fatal": None, "return": result}


def show(events):
    def word(value):
        if isinstance(value, str):
            return value
        return f"{value & 0xFFFFFFFF:#x}"
    return "[" + ", ".join("(" + ", ".join(word(item) for item in event) + ")"
                           for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    case.plant(machine)
    rig.arm(case)
    try:
        want_events, want_end = plan(case, claim)
    except ZeroDivisionError:
        # A bent share denominator of zero is a world the run never divides in.
        raise CaseFailure("the model divides by zero where the run answers") from None
    stopped = False
    try:
        got = run_direct(machine, case)
    except FatalStop:
        stopped = True
        got = None
    diffs = []
    if stopped != (want_end["fatal"] is not None):
        want = ("line %x" % want_end["fatal"]) if want_end["fatal"] else "a plain return"
        diffs.append(f"the run ended {'in the assert trio' if stopped else 'normally'}, "
                     f"the model wants {want}")
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")
    if not stopped:
        if signed(got) != want_end["return"]:
            diffs.append(f"the answer was {signed(got)}, the model wants {want_end['return']}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != base():
            diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(),                                                    # a full path: scale, share, tail
        Case(difficulty=3),                                        # difficulty 3: fatal line 0x18e
        Case(cls=0xFFFFFFFF),                                     # class -1: fatal line 0x193
        Case(row_flag=1),                                          # align 1: no scale stage at all
        Case(expansion=1),                                         # an expansion keeps the defence too
        Case(row_flag=1, rating=10, defense=-5, player_level=5),   # a negative defence moves over
        Case(row_flag=1, rating=-10, defense=3),                   # a negative rating moves under
        Case(row_flag=1, rating=0, defense=0),                     # both zero: the share is 100
        Case(arg=0),                                               # a direct entry runs on zero too
        Case(row_flag=1, rating=1, defense=1000),                  # under the clamp's floor
    ]


def random_cases(rng, count):
    """Words and helper answers of their own."""
    cases = []
    for _ in range(count):
        cls = rng.choice((rng.randrange(ROWS), rng.randrange(ROWS), rng.randrange(-2, ROWS + 2)))
        difficulty = rng.choice((0, 1, 2, 2, 1, rng.randrange(8)))
        player_level = rng.randrange(1, 100)
        levels = [rng.choice((rng.randrange(1, 90), rng.randrange(-40, 90))) for _ in range(LEVEL_SLOTS)]
        if difficulty < LEVEL_SLOTS and levels[difficulty] == -player_level:
            levels[difficulty] += 1                    # the tail's divisor must not be zero
        cases.append(Case(arg=rng.choice((rng.getrandbits(31) | 1, 0)),
                          difficulty=difficulty, cls=cls & 0xFFFFFFFF, row_flag=rng.choice((0, 0, 1, 2)),
                          row_levels=tuple(levels), expansion=rng.choice((0, 0, 1)),
                          ladder=rng.getrandbits(32) | 1,
                          rating=rng.choice((rng.randrange(-300, 3000), rng.randrange(-40, 0), 0,
                                             rng.randrange(0, 60))),
                          defense=rng.choice((rng.randrange(-300, 3000), rng.randrange(-40, 0), 0)),
                          player_level=player_level))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"word {case.arg & 0xFFFFFFFF:#x}, difficulty {case.difficulty}, "
            f"class {signed(case.cls)}, rating {case.rating}, defence {case.defense}, "
            f"level {case.player_level}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()