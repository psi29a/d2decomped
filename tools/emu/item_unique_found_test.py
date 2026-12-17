# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005564d0 (item_unique_found_test) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_unique_found_test.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005564d0

FUN_005564d0 is the found test drops.md names for the unique-item picks:
"quality 7 and the bit". ECX is a game context (or null), EDX an item. It asks
FUN_00627e70 for the item's quality word — anything but 7 (unique) answers 0
without further calls; then FUN_00629da0 for the item's UniqueItems row index,
which with a null game context also answers 0. A row index strictly greater than 0x1000
answers 1 (the real caller rejects such indices before marking anyway).
Otherwise the answer is the found-bit word at [game + 0x1b24 + (index >> 5) * 4]
masked by 1 << (index & 31), the mask table at 0x6ce268 holding 1 << i. The only
caller FUN_00556530 skips this test for quest items and fails the mark on a
nonzero answer. The oracle hooks both callees, scripts quality and index, plants
bits in the fake game's word array and checks the returned dword, the callee log,
ESP after the plain RET and the incoming ESI/EDI sentinels. Six planted defects
— quality gate ignored, index limit off by one, null game answering 1, a wrong
word stride, a constant mask instead of the bit's own, and a failed test
answering 1 — each diverge on a fixed case. Checks game.exe only; d2d has no
counterpart yet (generate_item takes the unique-found check).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_ESI
from unicorn.x86_const import UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5564D0
QUALITY = 0x627E70
ROW_INDEX = 0x629DA0
MASK32 = 0xFFFFFFFF
WORDS_BASE = 0x1B24             # the found-bit words live at game + this offset
UNIQUE_QUALITY = 7              # drops.md: "quality 7 and the bit"
INDEX_LIMIT = 0x1000            # indices strictly greater than this answer 1
LAST_WORD = INDEX_LIMIT >> 5    # word index 0x80 is read for index 0x1000 itself
ITEM_JUNK = 0x3A5B6C7D          # the item pointer the callees only log
ESI_IN, EDI_IN = 0xF1F2F3F4, 0xFEEDFACE

MUTATIONS = ("quality_gate_ignored", "id_limit_off_by_one", "null_game_answers_one",
             "word_stride_wrong", "mask_is_constant", "failed_test_answers_one")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_cases():
    """The gate combinations plus boundary and multi-bit cases."""
    return [
        {"quality": UNIQUE_QUALITY, "index": 0x35, "game": True, "words": {1: 0xFFFFFFFF}},
        {"quality": UNIQUE_QUALITY, "index": 0x35, "game": True, "words": {1: 0x02000000}},
        {"quality": UNIQUE_QUALITY, "index": 0x0, "game": True, "words": {0: 0xDEADBEEF}},
        {"quality": UNIQUE_QUALITY, "index": 0xFFF, "game": True, "words": {LAST_WORD - 1: 1}},
        {"quality": UNIQUE_QUALITY, "index": INDEX_LIMIT, "game": True, "words": {LAST_WORD: 2}},
        {"quality": UNIQUE_QUALITY, "index": 0xFFFF, "game": True},
        {"quality": UNIQUE_QUALITY, "index": 0xC0000000, "game": True},
        {"quality": UNIQUE_QUALITY, "index": 0x35, "game": False},
        {"quality": 5, "index": 0x35, "game": True, "words": {1: 0xFFFFFFFF}},
        {"quality": 2, "index": 0x999, "game": True},
    ]


def random_case(rnd):
    """A case with a random quality, index and planted words."""
    index = rnd.choice([rnd.randrange(INDEX_LIMIT), rnd.getrandbits(32)])
    words = {}
    if rnd.random() < 0.7:
        words[rnd.randrange(LAST_WORD + 1)] = rnd.getrandbits(32)
    return {"quality": rnd.choice([UNIQUE_QUALITY, rnd.randrange(256)]), "index": index,
            "game": rnd.random() < 0.8, "words": words}


def model(case):
    """The (calls, answer) the code should produce for one case."""
    calls = [(ITEM_JUNK,)]
    if case["quality"] != UNIQUE_QUALITY and mutation != "quality_gate_ignored":
        return calls, 1 if mutation == "failed_test_answers_one" else 0
    index = case["index"]
    calls.append((ITEM_JUNK,))
    if not case["game"]:
        return calls, 1 if mutation == "null_game_answers_one" else 0
    above = (index & MASK32) > INDEX_LIMIT
    if above or (mutation == "id_limit_off_by_one" and (index & MASK32) >= INDEX_LIMIT):
        return calls, 1
    word = index >> (4 if mutation == "word_stride_wrong" else 5)
    value = case.get("words", {}).get(word, 0)
    mask = 1 if mutation == "mask_is_constant" else 1 << (index & 31)
    return calls, (value & mask) & MASK32


def check_one(machine, state, case):
    """Run one case and compare the game with the model; raises on a mismatch."""
    state["log"].clear()
    state["quality"] = case["quality"]
    state["index"] = case["index"]
    game_arg = 0
    if case["game"]:
        game_arg = state["game"]
        machine.mu.mem_write(game_arg, b"\0" * (WORDS_BASE + (LAST_WORD + 1) * 4))
        for word_index, value in case.get("words", {}).items():
            machine.w32(game_arg + WORDS_BASE + word_index * 4, value & MASK32)
    got = machine.call(FUNC, ecx=game_arg, edx=ITEM_JUNK, limit=2000,
                       regs={"esi": ESI_IN, "edi": EDI_IN}) & MASK32
    calls, answer = model(case)
    if state["log"] != calls:
        raise CaseFailure(f"case {case!r}: callee calls {state['log']}, model {calls}")
    if got != answer:
        raise CaseFailure(f"case {case!r}: game.exe answered {got:#x}, model {answer:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"case {case!r}: post-call ESP {esp:#x}")
    for register, sentinel in ((UC_X86_REG_ESI, ESI_IN), (UC_X86_REG_EDI, EDI_IN)):
        actual = machine.mu.reg_read(register)
        if actual != sentinel:
            raise CaseFailure(f"case {case!r}: callee-saved register left at {actual:#x}")


def check(machine, count):
    """Run the fixed cases and random padding up to count; returns the case count."""
    state = {"log": [], "game": machine.alloc(WORDS_BASE + (LAST_WORD + 1) * 4),
             "quality": 0, "index": 0}

    def quality(_emu):
        """FUN_00627e70(item): log the item word and answer the scripted quality."""
        state["log"].append((_emu.arg(0),))
        return state["quality"]

    def row_index(_emu):
        """FUN_00629da0(item): log the item word and answer the scripted index."""
        state["log"].append((_emu.arg(0),))
        return state["index"] & MASK32

    machine.hook(QUALITY, quality, 1)
    machine.hook(ROW_INDEX, row_index, 1)
    rnd = random.Random(20261217)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rnd))
    for entry in cases:
        check_one(machine, state, entry)
    return len(cases)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_cases()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_005564d0 item_unique_found_test")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()