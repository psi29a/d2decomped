# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005736a0 (monster_free) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python monster_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005736a0

`FUN_005736A0` (`0x5736a0..0x57374f`, fastcall with `ECX` a game and `EDX` a monster,
plain `RET`; unnamed-frontier.md's `monster_free` row) takes a monster apart. Read from
`Disasm.java 0x5736a0..0x573830` on 2026-12-23:

    005736aa  FUN_0057c980 first, with those two registers and nothing else; its answer
              is dropped
    005736b3  the row index at [monster+4]: below 0, or at or above the count at
              [[0x744304]+0xa80], leaves without reading a row (JL / JGE)
    005736c8  otherwise the row is `index * 0x1a8 + [[0x744304]+0xa78]` and its byte at
              +0xd is taken with the mask at [0x6ce26c], which reads 2 here: a bit set
              jumps over both frees below, a clear one falls into them
    005736e4  FUN_00555ae0 on the game and the monster, then FUN_0063ac40 on the word at
              [monster+0x60] — this is also where a null monster lands
    005736f6  the word at [monster+0xa4], when set, goes to FUN_006611a0 with the word at
              [game+0x1c] beside it
    0057370a  a monster whose first word reads 1 hands its AI control block's +0x28,
              +0x2c and +0x30 words to FUN_0058f810, FUN_005A64D0 and FUN_00572BC0, each
              with the game in ECX; any other first word takes none of them
    0057373a  FUN_00540EE0 on the game and the monster last

## The oracle

Every call in the body is game.exe code and all this function does is calls, so its eight
callees are hooked: each records `ECX`, `EDX` and the words it was handed, and answers 0.
Neither global can be set from a fixture's point of view otherwise, so a case writes the
row base and count into the block `[0x744304]` points at; `[0x6ce26c]` is read from
game.exe (it reads 2). The expected call list comes from a model that walks those same
instructions, which is why it tracks `ECX` and `EDX` too: after a hooked callee they hold
what the last `MOV` left there. Twelve defects are planted in that model and each has to
be caught: `the_row_index_gate_drops_its_negative_test`,
`the_row_count_is_not_a_bound`, `the_row_stride_is_420`, `the_mask_is_another_bit`,
`the_row_byte_comes_from_another_offset`, `the_flag_branch_is_inverted`,
`the_overhead_text_frees_another_field`, `the_text_free_takes_another_game_field`,
`the_ai_type_test_takes_any_nonzero_word`, `the_ai_block_comes_from_another_field`,
`the_ai_calls_read_another_offsets` and `the_last_call_is_missing`.

Nine fixed cases cover a row whose bit is clear, one whose bit is set, an index below
zero, one at the count, no row table at all, another bit that this mask does not take,
which row a stride picks, an AI type of 2 and type 1 with no block. Random cases draw
those shapes: 1000 by default and `--seed 7 --count 4000`. A null monster is not among
them: the code reaches `[0+0x60]`, which this harness's map has no page for.

Run it with `cd tools/emu && ./.venv/bin/python monster_free.py --exe /path/to/game.exe`;
d2d frees its monsters in `MonsterFree`, so that call list is what to compare a port of
this row against.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn import UcError

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5736A0            # monster_free: ECX a game, EDX a monster, plain RET
ROWS_GLOBAL = 0x744304     # points at the block carrying the row table's base and count
ROW_BASE_FIELD = 0xA78
ROW_COUNT_FIELD = 0xA80
ROW_BYTE_AT = 0xD          # in each MonStats row, the byte whose bit skips both frees
ROW_STRIDE = 0x1A8
MASK_ADDRESS = 0x6CE26C    # and the mask it is taken with; game.exe reads 2 there
MONSTER_INDEX = 0x4        # [monster+4] is the row index ...
MONSTER_AI_TYPE = 0x0      # ... and [monster+0] decides whether the AI block is used
MONSTER_AI_BLOCK = 0x14
MONSTER_OVERHEAD = 0x60    # the word FUN_0063ac40 is handed
MONSTER_TEXT = 0xA4        # a word that goes to FUN_006611a0 beside [game+0x1c]
GAME_TEXT_SLOT = 0x1C
AI_WORDS = (0x28, 0x2C, 0x30)
AI_CALLS = (0x58F810, 0x5A64D0, 0x572BC0)
MONSTER_BLOCK = 0xC0       # its fields end at +0xb4 here
ROWS_BLOCK = 0x800         # room for three rows of the fixture
CALL_LIMIT = 20_000


class CaseFailure(RuntimeError):
    """A run could not produce its calls."""


class Rig:
    """Runs FUN_005736a0 with each of its callees recorded and answered with 0."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.mask = 0

    def install(self):
        machine = self.machine
        self.mask = machine.r32(MASK_ADDRESS)
        words = {0x63AC40: 1, 0x6611A0: 2}

        def record(name):
            def handler(e):
                pushed = tuple(machine.arg(index) for index in range(words.get(name, 0)))
                self.calls.append((name, e.mu.reg_read(emu.UC_X86_REG_ECX),
                                   e.mu.reg_read(emu.UC_X86_REG_EDX), pushed))
                return 0
            return handler

        for name in (0x57C980, 0x555AE0, 0x63AC40, 0x6611A0) + AI_CALLS + (0x540EE0,):
            machine.hook(name, record(name), words.get(name, 0))


def seed(machine, case):
    """Builds the monster, its AI block and the row table's fixture."""
    machine.alloc(ROW_STRIDE + 0x10)      # room below the table for a negative index
    rows = machine.alloc(ROWS_BLOCK)
    machine.w32(rows - ROW_STRIDE + ROW_BYTE_AT, 0x02)  # its bit skips both frees too
    for index in range(case["rows"]):
        machine.w32(rows + index * ROW_STRIDE + ROW_BYTE_AT, case["row_bytes"][index])

    table = machine.r32(ROWS_GLOBAL)
    machine.w32(table + ROW_BASE_FIELD, rows if case["has_rows"] else 0)
    machine.w32(table + ROW_COUNT_FIELD, case["row_count"])

    monster = machine.alloc(MONSTER_BLOCK)
    machine.w32(monster + MONSTER_INDEX, case["index"] & 0xFFFFFFFF)
    machine.w32(monster + MONSTER_AI_TYPE, case["ai_type"])
    machine.w32(monster + MONSTER_OVERHEAD, case["overhead"])
    machine.w32(monster + MONSTER_TEXT, case["text"])

    ai = 0
    if case["ai_words"] is not None:
        ai = machine.alloc(0x40)
        for offset, word in zip(AI_WORDS, case["ai_words"]):
            machine.w32(ai + offset, word)
    machine.w32(monster + MONSTER_AI_BLOCK, ai)

    game = machine.alloc(0x40)
    machine.w32(game + GAME_TEXT_SLOT, case["game_word"])
    return {"monster": monster, "ai": ai, "game": game}


def row_byte(machine, at):
    """The byte a MonStats row holds at `at`; a planted defect can point below the map."""
    try:
        return machine.read(at, 1)[0]
    except UcError:
        return 0


def model(machine, case, built, mask, table, claim=None):
    """The calls this reading says the function makes, with the registers each finds.

    `claim` names one planted defect; none asks for the faithful transcription.
    """
    calls = []
    game = built["game"]
    monster = built["monster"]
    ecx = game
    edx = monster
    index = case["index"]
    signed_index = index - 0x1_0000_0000 if index >= 0x8000_0000 else index

    calls.append((0x57C980, ecx, edx, ()))

    stride = 0x1A4 if claim == "the_row_stride_is_420" else ROW_STRIDE
    byte_at = ROW_BYTE_AT - 1 if claim == "the_row_byte_comes_from_another_offset" else ROW_BYTE_AT
    mask_here = 0x4 if claim == "the_mask_is_another_bit" else mask
    takes_the_row = signed_index >= 0 \
        if claim != "the_row_index_gate_drops_its_negative_test" else True
    within_count = signed_index < case["row_count"] \
        if claim != "the_row_count_is_not_a_bound" else True

    row_at = 0
    row_says_skip = False
    if takes_the_row and within_count:
        ecx = table                    # the MOV at 0x5736ba, before either test can branch
        row_at = machine.r32(table + ROW_BASE_FIELD) + signed_index * stride
        if row_at:                     # the TEST at 0x5736d4 leaves a zero row untested
            byte = row_byte(machine, row_at + byte_at)
            row_says_skip = bool(byte & mask_here)

    inverted = claim == "the_flag_branch_is_inverted"
    if (not row_says_skip) != inverted:
        overhead_at = MONSTER_OVERHEAD - 4 if claim == "the_overhead_text_frees_another_field" \
            else MONSTER_OVERHEAD
        calls.append((0x555AE0, game, monster, ()))
        ecx = machine.r32(monster + overhead_at)
        calls.append((0x63AC40, ecx, edx, (ecx,)))

    text_slot = GAME_TEXT_SLOT - 4 if claim == "the_text_free_takes_another_game_field" else GAME_TEXT_SLOT
    text_word = machine.r32(monster + MONSTER_TEXT)
    if text_word:
        game_word = machine.r32(game + text_slot)
        calls.append((0x6611A0, ecx, game_word, (game_word, text_word)))

    ai_type = case["ai_type"]
    takes_ai = (ai_type != 0) if claim == "the_ai_type_test_takes_any_nonzero_word" else ai_type == 1
    block_at = MONSTER_AI_BLOCK + 4 if claim == "the_ai_block_comes_from_another_field" \
        else MONSTER_AI_BLOCK
    offsets = (0x24, 0x28, 0x34) if claim == "the_ai_calls_read_another_offsets" else AI_WORDS
    if takes_ai:
        block = machine.r32(monster + block_at)
        if block:                      # the TEST at 0x573713 leaves a null block untested
            for name, offset in zip(AI_CALLS, offsets):
                calls.append((name, game, machine.r32(block + offset), ()))

    if claim != "the_last_call_is_missing":
        calls.append((0x540EE0, game, monster, ()))
    return calls


def check(machine, rig, case, claim):
    """Runs one case and diffs its call list against the model."""
    built = seed(machine, case)
    table = machine.r32(ROWS_GLOBAL)
    rig.calls.clear()
    machine.call(FUNC, ecx=built["game"], edx=built["monster"], limit=CALL_LIMIT)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")

    want = model(machine, case, built, rig.mask, table, claim)
    if want != rig.calls:
        position = next((index for index in range(max(len(want), len(rig.calls)))
                         if index >= len(want) or index >= len(rig.calls)
                         or want[index] != rig.calls[index]), 0)
        return (f"index={case['index']} rows={case['row_count']} ai_type={case['ai_type']}: "
                f"call {position} is {fmt(rig.calls[position] if position < len(rig.calls) else None)} "
                f"where the model says "
                f"{fmt(want[position] if position < len(want) else None)}")
    return None


def fmt(call):
    if call is None:
        return "none"
    name, ecx, edx, pushed = call
    return f"{name:#x}(ecx={ecx:#x}, edx={edx:#x}, {pushed})"


MUTATIONS = ("the_row_index_gate_drops_its_negative_test", "the_row_count_is_not_a_bound",
             "the_row_stride_is_420", "the_mask_is_another_bit",
             "the_row_byte_comes_from_another_offset", "the_flag_branch_is_inverted",
             "the_overhead_text_frees_another_field", "the_text_free_takes_another_game_field",
             "the_ai_type_test_takes_any_nonzero_word", "the_ai_block_comes_from_another_field",
             "the_ai_calls_read_another_offsets", "the_last_call_is_missing")


def make_case(rng):
    rows = rng.choice((0, 1, 2, 3))
    has_rows = rng.random() < 0.85
    index = rng.choice((-1, -3, 0, 1, rows or 1, (rows or 1) + 1, rng.getrandbits(4)))
    if not has_rows and index > 0:
        index = 0          # its row would sit at index * stride, under this harness's map
    return {"has_rows": has_rows, "rows": rows,
            "index": index,
            "row_count": rng.choice((0, 1, rows, rows + 1)),
            "row_bytes": [rng.randrange(0x100) for _ in range(max(rows, 1))],
            "ai_type": rng.choice((0, 1, 1, 2, 3)),
            "ai_words": None if rng.random() < 0.2 else [rng.getrandbits(16) for _ in AI_WORDS],
            "overhead": rng.choice((0, 0x1234)), "text": rng.choice((0, 0x5678)),
            "game_word": rng.getrandbits(16)}


def fixed_cases():
    """Cases whose row, index or AI block make one model defect show."""

    def case(**overrides):
        base = {"has_rows": True, "rows": 1, "index": 0, "row_count": 1, "row_bytes": [0x00],
                "ai_type": 1, "ai_words": [0x11, 0x22, 0x33], "overhead": 0xA, "text": 0xB,
                "game_word": 0xC}
        base.update(overrides)
        return base

    return [
        case(),                                                        # a clear bit: both frees
        case(row_bytes=[0x02]),                                        # the bit set: both skipped
        case(index=-1),                                                # an index below zero
        case(index=1, rows=2, row_count=1,                             # at the count: no row read
             row_bytes=[0x00, 0x02]),                                   # though that row says skip
        case(has_rows=False, row_count=5, row_bytes=[0x02]),           # no row table at all
        case(row_bytes=[0x04]),                                        # another bit this mask drops
        case(rows=2, index=1, row_count=2, row_bytes=[0x00, 0x02]),    # which row a stride picks
        case(ai_type=2),                                               # an AI type it does not take
        case(ai_words=None),                                           # type 1 with no block
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                difference = check(machine, rig, case, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (monster_free, "
          f"{len(fixed)} of them fixed)")

    if not args.mutation_check:
        return
    for mutation in MUTATIONS:
        caught = run(mutation)
        if not caught:
            raise SystemExit(f"FAIL mutation {mutation} was not caught")
        print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:150]}")
    print(f"ok: {len(MUTATIONS)} mutations for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()