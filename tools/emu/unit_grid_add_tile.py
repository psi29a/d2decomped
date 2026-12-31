# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004dd550 (unit_grid_add_tile) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python unit_grid_add_tile.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004dd550

`FUN_004DD550` (`0x4dd550..0x4dd5f0`, `EDI` a grid and `EBX` a block of its caller's,
two stack words, `RET 0x8`; unnamed-frontier.md:181 has it as `unit_grid_add_tile`) puts
one tile entry into the grid's array and links it into a cell. Read from
`Disasm.java 0x4dd550 0x4dd600` on 2026-12-23:

    004dd553  the counter at [EDI+0xea64], incremented and stored back before anything
              else; `CMP EAX,0xbb8 / JNC` at 0x4dd55c leaves when it reads 3000 or more,
              so a full array takes no entry and sets no flag
    004dd57a  ESI = [EDI+4] + counter * 20, the slot of that entry index
    004dd580  the slot's first word becomes 1, its +0xc takes EBX and its +0x10 is
              cleared for the link
    004dd590  FUN_00619730 with the second stack word and a slot of this frame: measured
              on it at 0x61977d, it copies eight words out of [its first argument + 0x4c]
              and writes zeros when that argument is 0
    004dd5a9  the slot's +4 and +8 become those first two words each scaled by a block of
              EBX: (word + field * 5) * 8, with [EBX+8] for the first and [EBX+0xc] for
              the second
    004dd5bd  `[EDI] |= [0x6ce274]`, which reads 8 in this game.exe (checked at run time)
    004dd5c5  the cell, the first stack word: its +0x10 takes the slot when it is empty,
              and otherwise the walk reaches the last entry of that chain and links it

The counter is stored before the slot is written; the slot of an accepted entry starts
at `[EDI+4]` plus the counter times 20, below `[EDI+0xea64]` (only index 3000 would reach
that field, and the 0xbb8 guard rejects it).

## Callers

`XrefsTo 0x4dd550` (measured 2026-12-23) lists two sites, both in `FUN_004dd7c0`, at
`0x4dd8f8` and `0x4dda07`. Each pushes a stack word of its own and a pointer taken from
`[EDI+0xea70] + index * 36`, so the first stack word is a cell inside that grid and the
second whatever that caller carries in its own first stack slot.

## The oracle

Every block goes in filled from the case's fill word, so an entry that lands at another
slot or a link left holding what was there shows in the bytes read back afterwards.
Twelve model defects are planted and each has to be caught:
`the_full_test_compares_the_other_way`, `the_entry_base_is_the_grid_itself`,
`the_entry_step_is_sixteen_bytes`, `the_kind_word_is_a_two`, `the_room_words_are_swapped`,
`the_corner_step_is_four_not_five`, `the_spot_scale_is_four_not_eight`,
`the_spot_takes_one_field_for_both`, `the_grid_flag_is_another_bit`,
`the_chain_replaces_the_head`, `the_chain_walk_stops_at_the_first_node` and
`the_entry_link_keeps_what_was_there`.

Eight fixed cases cover an empty chain, chains of one and two, the counter just below
the limit and at it, an interior counter, no source object at all (the helper's zero
branch) and a room that adds nothing. Random cases draw those shapes: 1000
by default and `--seed 7 --count 4000`. The function leaves EAX unspecified on both of
its exits, so the answer is not compared; the blocks are.

d2d has no counterpart for this row yet; run it with `cd tools/emu &&
./.venv/bin/python unit_grid_add_tile.py --exe /path/to/game.exe`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DD550            # unit_grid_add_tile: EDI, EBX, two stack words, RET 8
COUNTER_AT = 0xEA64        # the grid's own entry count
ENTRY_LIMIT = 0xBB8        # CMP EAX,0xbb8 at 0x4dd55c: 3000 entries and no more
ENTRY_BASE = 4             # the array starts there in the grid
ENTRY_STEP = 20            # and each of its entries is that many bytes
ENTRY_KIND = 1             # what a tile entry's first word becomes
ENTRY_ROOM = 0xC           # an entry's +0xc takes EBX
ENTRY_LINK = 0x10          # its +0x10, and the cell's, links it into a chain
CELL_LINK = 0x10
ROOM_FIRST = 0x8           # [EBX+8] scales the first spot word ...
ROOM_SECOND = 0xC          # ... and [EBX+0xc] the second
CORNER_STEP = 5            # field * 4 + field at 0x4dd59b
SPOT_SCALE = 8             # and the sum times 8 at 0x4dd5a1
SOURCE_FIELD = 0x4C        # the words FUN_00619730 copies out of its first argument
GRID_SIZE = 0xF000         # 4 + 2999 * 20 + 20 fits inside, and then some
BLOCK = 0x20               # a cell or one link node
FLAG_AT = 0x6CE274         # the word ORed into [EDI]; it reads 8 here
CALL_LIMIT = 20_000

EMU = None                 # set in main: the model reads that flag word from game.exe


class CaseFailure(RuntimeError):
    """A run could not produce its blocks."""


def _u32(value):
    return value & 0xFFFFFFFF


def put_word(block, at, value):
    """A word into a fixed-size block the way memory takes it."""
    start = max(0, min(len(block) - 4, at))
    block[start:start + 4] = _u32(value).to_bytes(4, "little")


def read_word(block, at):
    return int.from_bytes(bytes(block[at:at + 4]), "little")


def bytes_at(address, size):
    """Reads a block out of game.exe memory; the fixture keeps its blocks readable."""
    return bytes(EMU.mu.mem_read(address, size))


def fill_block(machine, size, pattern):
    """A fresh block whose words step with their offset, so an odd slot shows."""
    address = machine.alloc(size)
    stepped = bytearray()
    for offset in range(0, size - 3, 4):
        stepped += _u32(pattern + offset).to_bytes(4, "little")
    machine.mu.mem_write(address, bytes(stepped))
    return address


def seed(machine, case):
    """Build the grid, the room block, the source object and the cell with its chain."""
    grid = fill_block(machine, GRID_SIZE, case["fill"])
    machine.w32(grid + COUNTER_AT, _u32(case["counter"]))
    room = fill_block(machine, BLOCK * 2, case["fill"] + 0x100)
    machine.w32(room + ROOM_FIRST, _u32(case["room_first"]))
    machine.w32(room + ROOM_SECOND, _u32(case["room_second"]))

    source = 0
    if case["spots"] is not None:
        source = fill_block(machine, BLOCK * 4, case["fill"] + 0x200)
        for index, spot in enumerate(case["spots"]):
            machine.w32(source + SOURCE_FIELD + index * 4, _u32(spot))

    chain = [fill_block(machine, BLOCK, case["fill"] + 0x300)
             for _ in range(case["chain_length"])]
    cell = fill_block(machine, BLOCK, case["fill"] + 0x400)
    for index, node in enumerate(chain):
        machine.w32(node + CELL_LINK, chain[index + 1] if index + 1 < len(chain) else 0)
    machine.w32(cell + CELL_LINK, chain[0] if chain else 0)
    return {"grid": grid, "room": room, "source": source, "cell": cell, "chain": chain}


def start_blocks(built):
    """The bytes of every block as it went in, which is where the model starts."""
    blocks = {"grid": bytearray(bytes_at(built["grid"], GRID_SIZE)),
              "cell": bytearray(bytes_at(built["cell"], BLOCK))}
    for index, node in enumerate(built["chain"]):
        blocks[f"node{index}"] = bytearray(bytes_at(node, BLOCK))
    return blocks


def walk(case, blocks, built, flag_word, claim=None):
    """The bytes of every block afterwards, as this module reads the function.

    `claim` names one planted defect; none asks for the faithful transcription.
    """
    expected = {name: bytearray(block) for name, block in blocks.items()}
    counter = read_word(expected["grid"], COUNTER_AT)
    put_word(expected["grid"], COUNTER_AT, counter + 1)     # stored before the test at 0x4dd564
    limit = -1 if claim == "the_full_test_compares_the_other_way" else ENTRY_LIMIT
    if counter >= limit:
        return expected
    base = 0 if claim == "the_entry_base_is_the_grid_itself" else ENTRY_BASE
    step = 16 if claim == "the_entry_step_is_sixteen_bytes" else ENTRY_STEP
    slot = base + counter * step
    first, second = case["room_first"], case["room_second"]
    if claim == "the_room_words_are_swapped":
        first, second = second, first
    spots = list(case["spots"]) if case["spots"] is not None else [0, 0]
    spot_first = spots[1] if claim == "the_spot_takes_one_field_for_both" else spots[0]
    corner_step = 4 if claim == "the_corner_step_is_four_not_five" else CORNER_STEP
    spot_scale = 4 if claim == "the_spot_scale_is_four_not_eight" else SPOT_SCALE
    put_word(expected["grid"], slot, 2 if claim == "the_kind_word_is_a_two" else ENTRY_KIND)
    put_word(expected["grid"], slot + 4, _u32((spot_first + first * corner_step) * spot_scale))
    put_word(expected["grid"], slot + 8, _u32((spots[1] + second * corner_step) * spot_scale))
    put_word(expected["grid"], slot + ENTRY_ROOM, built["room"])
    if claim != "the_entry_link_keeps_what_was_there":
        put_word(expected["grid"], slot + ENTRY_LINK, 0)

    flag = 0x10 if claim == "the_grid_flag_is_another_bit" else flag_word
    put_word(expected["grid"], 0, read_word(expected["grid"], 0) | flag)

    entry = _u32(built["grid"] + slot)
    head = read_word(expected["cell"], CELL_LINK)
    if head == 0 or claim == "the_chain_replaces_the_head":
        put_word(expected["cell"], CELL_LINK, entry)
        return expected

    node_index = 0
    stops_early = claim == "the_chain_walk_stops_at_the_first_node"
    while not stops_early and read_word(expected[f"node{node_index}"], CELL_LINK):
        node_index += 1
    put_word(expected[f"node{node_index}"], CELL_LINK, entry)
    return expected


def check(machine, case, built, flag_word, claim):
    """Runs one case and diffs every block it wrote against the model."""
    before = start_blocks(built)
    machine.call(FUNC, built["cell"], built["source"], regs={"edi": built["grid"],
                                                            "ebx": built["room"]},
                 limit=CALL_LIMIT)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")

    want = walk(case, before, built, flag_word, claim)
    got = {"grid": bytes(machine.read(built["grid"], GRID_SIZE)),
           "cell": bytes(machine.read(built["cell"], BLOCK))}
    for index, node in enumerate(built["chain"]):
        got[f"node{index}"] = bytes(machine.read(node, BLOCK))

    for name, expected in want.items():
        actual = got[name]
        position = next((index for index in range(len(expected))
                         if actual[index] != expected[index]), None)
        if position is not None:
            return (f"counter={case['counter']} chain={len(built['chain'])}: {name} byte "
                    f"{position:#x} is {actual[position]:#04x} where the model says "
                    f"{expected[position]:#04x}")
    return None


MUTATIONS = ("the_full_test_compares_the_other_way", "the_entry_base_is_the_grid_itself",
             "the_entry_step_is_sixteen_bytes", "the_kind_word_is_a_two",
             "the_room_words_are_swapped", "the_corner_step_is_four_not_five",
             "the_spot_scale_is_four_not_eight", "the_spot_takes_one_field_for_both",
             "the_grid_flag_is_another_bit", "the_chain_replaces_the_head",
             "the_chain_walk_stops_at_the_first_node", "the_entry_link_keeps_what_was_there")


def make_case(rng):
    return {"counter": rng.choice((0, 1, ENTRY_LIMIT - 1, ENTRY_LIMIT, ENTRY_LIMIT + 5,
                                   0x77E + rng.randrange(8), rng.getrandbits(16))),
            "chain_length": rng.choice((0, 0, 1, 2, 3)),
            "room_first": rng.choice((0, 1, rng.getrandbits(16))),
            "room_second": rng.choice((0, 1, rng.getrandbits(16))),
            "spots": (None if rng.random() < 0.15 else
                      [rng.getrandbits(rng.choice((8, 16, 32))) for _ in range(2)]),
            "fill": rng.randrange(0x40)}


def fixed_cases():
    """Cases whose counter, chain or blocks make one model defect show."""

    def case(**overrides):
        base = {"counter": 3, "chain_length": 0, "room_first": 2, "room_second": 5,
                "spots": [7, 9], "fill": 0}
        base.update(overrides)
        return base

    return [
        case(),                                             # an entry on an empty chain
        case(chain_length=1),                               # and on a chain of one
        case(chain_length=2),                               # where the walk goes further
        case(counter=ENTRY_LIMIT - 1),                      # the last entry that fits
        case(counter=ENTRY_LIMIT),                          # a full array: nothing at all
        case(counter=0x780),                                # an entry in the middle of the array
        case(spots=None),                                   # no source object: zeros
        case(room_first=0, room_second=0),                  # a room that adds nothing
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

    global EMU
    machine = emu.Emu(str(exe))
    EMU = machine
    flag_word = machine.r32(FLAG_AT)
    if flag_word != 8:
        raise SystemExit(f"[{FLAG_AT:#x}] reads {flag_word:#x}, not the 8 this row cites")

    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                built = seed(machine, case)
                difference = check(machine, case, built, flag_word, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (unit_grid_add_tile, "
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