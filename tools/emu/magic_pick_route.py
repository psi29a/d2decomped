# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005c1940 (magic_pick_route) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python magic_pick_route.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005c1940

FUN_005c1940 takes the item in ECX, a flag in EDX and five words on the stack,
and returns with `ret 0x14` (drops.md, "Magic and rare affixes"). It pushes the
item into `item_data_30` (FUN_0062a670, which asserts the item, that its word
at +0 is 4, and that its record pointer at +0x14 is filled, then hands back the
word at record +0x30). A zero there picks the classic generator FUN_005c12f0;
any other value picks the expansion generator FUN_005c1560. Both routes push
item, flag and then incoming words in order, but not the same count: the
classic generator takes six words (item, flag and the first four incoming
words, `ret 0x18`), the expansion generator seven (all five incoming words,
`ret 0x1c`), and the generator's answer becomes this call's EAX.

The item and its record are real blocks here, so `item_data_30` runs for real
and the compare reads the fixture's own word. The two generators are hooked
(classic with nstack 6, expansion with nstack 7), logging the words each
received. The comparison covers EAX, that ordered log and both blocks after
the call.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5C1940                # the route itself
CLASSIC = 0x5C12F0             # FUN_005c12f0: hooked, six words (RET 0x18)
EXPANSION = 0x5C1560           # FUN_005c1560: hooked, seven words (RET 0x1c)
CLASSIC_WORDS = 6              # what FUN_005c12f0 pops
EXPANSION_WORDS = 7            # what FUN_005c1560 pops
ITEM_SIZE = 0x20
RECORD_SIZE = 0x40
ITEM_KIND = 4                  # the word item_data_30 insists on
FILL = 0x5A5A
LIMIT = 2000


def wrap32(value):
    return value & 0xFFFFFFFF


class Rig:
    """One case: the item and record blocks, and the call log."""

    def __init__(self, machine, case):
        self.log = []
        machine.hook(CLASSIC, self.on_classic, CLASSIC_WORDS)
        machine.hook(EXPANSION, self.on_expansion, EXPANSION_WORDS)

    def words(self, e, name, count):
        stack = e.mu.reg_read(UC_X86_REG_ESP) + 4
        received = [e.r32(stack + 4 * i) for i in range(count)]
        self.log.append((name, tuple(received)))
        return e.current_answer

    def on_classic(self, e):
        return self.words(e, "classic", CLASSIC_WORDS)

    def on_expansion(self, e):
        return self.words(e, "expansion", EXPANSION_WORDS)


def scenario(machine, case):
    """Build the item and its record, and park the generator's answer."""
    item = machine.alloc(ITEM_SIZE)
    machine.mu.mem_write(item, struct.pack("<H", FILL) * (ITEM_SIZE // 2))
    record = machine.alloc(RECORD_SIZE)
    machine.mu.mem_write(record, struct.pack("<H", FILL) * (RECORD_SIZE // 2))
    machine.w32(item, ITEM_KIND)
    machine.w32(item + 0x14, record)
    machine.w32(record + 0x30, case["word"])
    machine.current_answer = case["answer"]
    case["item"] = item
    case["record"] = record
    case["item_image"] = machine.read(item, ITEM_SIZE)
    case["record_image"] = machine.read(record, RECORD_SIZE)


def predict(case):
    """What must happen, from inputs only: (eax, the call log, the blocks after)."""
    classic = case["word"] & 0xFFFF == 0
    name = "classic" if classic else "expansion"
    words = case["words"][:CLASSIC_WORDS - 2] if classic else case["words"]
    received = (case["item"], case["flag"], *words)
    log = [(name, received)]
    return (case["answer"], log, case["item_image"], case["record_image"])


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    answer, log, item_image, record_image = predict(case)
    if name == "word_test_is_inverted":
        other = "expansion" if log[0][0] == "classic" else "classic"
        log = [(other, log[0][1])]
    elif name == "word_test_uses_the_dword":
        # the whole dword decides: only a zero dword picks the classic route
        other = "classic" if case["word"] == 0 else "expansion"
        words = case["words"][:CLASSIC_WORDS - 2] if other == "classic" else case["words"]
        log = [(other, (case["item"], case["flag"], *words))]
    elif name == "both_routes_use_the_classic":
        log = [("classic", log[0][1])]
    elif name == "both_routes_use_the_expansion":
        log = [("expansion", log[0][1])]
    elif name == "item_and_flag_swapped":
        received = (case["flag"], case["item"], *log[0][1][2:])
        log = [(log[0][0], received)]
    elif name == "stack_words_reversed":
        words = list(log[0][1][2:])
        received = (case["item"], case["flag"], *reversed(words))
        log = [(log[0][0], received)]
    elif name == "flag_is_zero":
        received = (case["item"], 0, *log[0][1][2:])
        log = [(log[0][0], received)]
    elif name == "classic_keeps_the_fifth_word":
        if log[0][0] == "classic":
            received = (case["item"], case["flag"], *case["words"])
            log = [("classic", received)]
    elif name == "answer_is_zero":
        answer = 0
    return (answer, log, item_image, record_image)


MUTATIONS = {
    "word_test_is_inverted": "the two generators trade places",
    "word_test_uses_the_dword": "the upper half of the record word decides",
    "both_routes_use_the_classic": "the expansion generator is out of reach",
    "both_routes_use_the_expansion": "the classic generator is out of reach",
    "item_and_flag_swapped": "the generator receives the flag as the item",
    "stack_words_reversed": "the incoming words reach the generator the other way round",
    "classic_keeps_the_fifth_word": "the classic route passes the word the real one drops",
    "flag_is_zero": "the generator receives 0 as the flag",
    "answer_is_zero": "the route answers 0 whatever the generator returns",
}


def make_case(rng):
    return {"word": rng.choice([0, 1, 0x10000, 0xFFFF, 0x100, 0x20000]),
            "flag": rng.choice([0, 1, 2]),
            "words": tuple(rng.choice([0, 1, 3, 7, 0x100]) for _ in range(5)),
            "answer": rng.choice([0, 1, 5])}


FIXED_CASES = [
    {"word": 0, "flag": 1, "words": (0, 1, 1, 0, 0), "answer": 1},   # classic
    {"word": 1, "flag": 1, "words": (1, 1, 0, 0, 1), "answer": 1},   # expansion
    {"word": 0x10000, "flag": 0, "words": (2, 3, 4, 5, 6), "answer": 2},  # the word is 0
    {"word": 0x20000, "flag": 2, "words": (6, 5, 4, 3, 2), "answer": 0},  # the word is 0
    {"word": 0xFFFF, "flag": 1, "words": (1, 2, 3, 4, 5), "answer": 3},   # expansion
    {"word": 0x100, "flag": 0, "words": (0, 0, 0, 0, 0), "answer": 1},    # expansion
]


def compare(case, want, got):
    diffs = []
    eax, log, item_image, record_image = got
    want_eax, want_log, want_item, want_record = want
    if eax != want_eax:
        diffs.append(f"EAX is {eax:#010x}, the model says {want_eax:#010x}")
    if log != want_log:
        diffs.append(f"the calls are {log}, the model says {want_log}")
    if item_image != want_item:
        diffs.append("the item block changed")
    if record_image != want_record:
        diffs.append("the record block changed")
    return diffs


def run(machine, case, rig):
    """One call; the observables are EAX, the call log and both blocks."""
    value = machine.call(FUNC, *case["words"], ecx=case["item"], edx=case["flag"], limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return (wrap32(value), list(rig.log), machine.read(case["item"], ITEM_SIZE),
            machine.read(case["record"], RECORD_SIZE))


def check_case(machine, case):
    scenario(machine, case)
    rig = Rig(machine, case)
    want = predict(case)
    diffs = compare(case, want, run(machine, case, rig))
    if diffs:
        raise SystemExit(f"case FAIL word={case['word']:#x} flag={case['flag']}: "
                         f"{'; '.join(diffs)}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case)
    rig = Rig(machine, case)
    bent = mutated_predict(name, case)
    got = run(machine, case, rig)
    if got == bent:
        return None
    return (f"the real run gave eax {got[0]:#010x}, calls {got[1]}, "
            f"the bent model says eax {bent[0]:#010x}, calls {bent[1]}, "
            f"item differs: {got[2] != bent[2]}, record differs: {got[3] != bent[3]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} magic_pick_route")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()