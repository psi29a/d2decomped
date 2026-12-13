# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_005be230 (item_identify_gate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_identify_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005be230

FUN_005be230 (0x5be230..0x5be28d) takes ECX and EDX plus five stack words and
returns with `ret 0x14`. It copies ECX to EBX and EDX to ESI, reads its second
stack word into EDI, and runs three steps:

    if (unit_interacts_with_player(ECX, EDX, 1)) return 0;   ; 0x5678a0, ret 4
    if (FUN_006280a0(EDI, 0x10, 0x93, ".\\SKILLS\\SkillItem.cpp")) return 0;
    if (!inventory_item_key_match(EAX = ESI, EDI)) return 0;  ; 0x5be180, plain ret
    item_identify_notify(ECX = EBX, EDX = ESI, EDI);          ; 0x562590, ret 4
    return 1;

`unit_interacts_with_player` does not read the stack word it is given, and
`FUN_006280a0` reads only its first two words: the marker-4 node check at +0,
the data pointer at +0x14 and `[+0x14 + 0x18] & mask`. The last two words are
the source line and the source file the call carries, the same pair the
`.\UI\inv.cpp` call site at 0x483e57 pushes. The push at 0x5be27a both saves EDI
and supplies the one stack word `item_identify_notify` pops.

`XrefsTo 0x5be230` lists no call site (measured 2026-12-13).

The oracle hooks the four callees, records their arguments and answers, and
compares the whole call log with the answer. The stand-ins write nothing, so
the observations are the log and the return value. Fixed cases cover the guard
answering, the node check answering, the inventory match answering, the match
missing and a zero key; the planted bugs are an ignored guard, an inverted guard
result, an inverted node-check test, an inverted match test, a dropped notify, a
wrong answer after the notify, a wrong stack word for the guard, a wrong mask,
line or file in the node check, the wrong object in the match call, swapped
objects in the notify call and a wrong key word.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5BE230
INTERACT = 0x5678A0            # unit_interacts_with_player (ECX, EDX), ret 4
NODE_FLAGS = 0x6280A0          # the marker-4 node check, ret 0x10
MATCH = 0x5BE180               # inventory_item_key_match (EAX object, EDI value)
NOTIFY = 0x562590              # item_identify_notify (ECX, EDX), ret 4
NODE_MASK = 0x10               # the mask the node check is given
NODE_LINE = 0x93               # the source line the call carries
NODE_FILE = 0x6E2FE4           # ".\SKILLS\SkillItem.cpp"
OTHER_FILE = 0x6D9BC0         # ".\UI\inv.cpp", the word a planted bug uses
GUARD_WORD = 1                 # the stack word unit_interacts_with_player pops
LIMIT = 200_000

MUTATIONS = (
    "guard_ignored",            # a nonzero guard answer does not stop the body
    "guard_result_inverted",    # the guard's zero answer stops the body
    "node_test_inverted",       # a nonzero node-check answer runs the match
    "match_test_inverted",      # a missing inventory entry still notifies
    "notify_dropped",           # the notify does not run
    "answer_wrong",             # the answer after the notify is 0
    "guard_word_wrong",         # the guard is given 0 as its stack word
    "node_mask_wrong",          # the node check is given mask 0x11
    "node_line_wrong",          # the node check carries line 0x94
    "node_file_wrong",          # the node check carries the inv.cpp string
    "match_object_wrong",       # the match is handed ECX instead of EDX
    "notify_objects_swapped",   # the notify's ECX and EDX trade places
    "notify_word_wrong",        # the notify's stack word is 0
)

Case = namedtuple("Case", "ecx edx key interacts node matched")


class Rig:
    """Runs one case against the real code with the four callees replaced."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(INTERACT, self.on_interact, 1)
        machine.hook(NODE_FLAGS, self.on_node, 4)
        machine.hook(MATCH, self.on_match, 0)
        machine.hook(NOTIFY, self.on_notify, 1)

    def on_interact(self, current):
        self.events.append(("interact", current.mu.reg_read(UC_X86_REG_ECX),
                            current.mu.reg_read(UC_X86_REG_EDX), current.arg(0)))
        return self.case.interacts

    def on_node(self, current):
        self.events.append(("node", current.arg(0), current.arg(1),
                            current.arg(2), current.arg(3)))
        return self.case.node

    def on_match(self, current):
        self.events.append(("match", current.mu.reg_read(UC_X86_REG_EAX),
                            current.mu.reg_read(UC_X86_REG_EDI)))
        return self.case.matched

    def on_notify(self, current):
        self.events.append(("notify", current.mu.reg_read(UC_X86_REG_ECX),
                            current.mu.reg_read(UC_X86_REG_EDX), current.arg(0)))
        return 0x77

    def run(self, case):
        machine = self.machine
        self.events = []
        self.case = case
        answer = machine.call(ADDR, 0x5150, case.key, 0x5250, 0x5350, 0x5450,
                              ecx=case.ecx, edx=case.edx, limit=LIMIT)
        return answer, list(self.events)


def model(case, mutation):
    """What the call leaves, from the case's inputs alone."""
    events = []
    word = 0 if mutation == "guard_word_wrong" else GUARD_WORD
    events.append(("interact", case.ecx, case.edx, word))
    guard = case.interacts
    if mutation == "guard_result_inverted":
        guard = 0 if guard else 1
    if mutation == "guard_ignored":
        guard = 0
    if guard != 0:
        return 0, events
    mask = 0x11 if mutation == "node_mask_wrong" else NODE_MASK
    line = 0x94 if mutation == "node_line_wrong" else NODE_LINE
    file_word = OTHER_FILE if mutation == "node_file_wrong" else NODE_FILE
    events.append(("node", case.key, mask, line, file_word))
    node = case.node
    if mutation == "node_test_inverted":
        node = 0 if node else 1
    if node != 0:
        return 0, events
    obj = case.ecx if mutation == "match_object_wrong" else case.edx
    events.append(("match", obj, case.key))
    matched = case.matched
    if mutation == "match_test_inverted":
        matched = 0 if matched else 1
    if matched == 0 or mutation == "notify_dropped":
        return 0, events
    ecx, edx = (case.edx, case.ecx) if mutation == "notify_objects_swapped" else (case.ecx, case.edx)
    key_word = 0 if mutation == "notify_word_wrong" else case.key
    events.append(("notify", ecx, edx, key_word))
    return 0 if mutation == "answer_wrong" else 1, events


def compare(number, case, got, want):
    """got is (answer, log) from the real code, want the model's."""
    if got[1] != want[1]:
        raise SystemExit(f"case {number} key={case.key:#x}: call log {got[1]}, want {want[1]}")
    if got[0] != want[0]:
        raise SystemExit(f"case {number} key={case.key:#x}: answer {got[0]:#x}, want {want[0]:#x}")


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        Case(0xAAAA, 0xBBBB, 0x1234, 0, 0, 1),     # the whole body runs
        Case(0xAAAA, 0xBBBB, 0x1234, 1, 0, 0),     # the guard stops it
        Case(0xAAAA, 0xBBBB, 0x1234, 0, 1, 0),     # the node check stops it
        Case(0xAAAA, 0xBBBB, 0x1234, 0, 0, 0),     # the inventory match misses
        Case(0, 0, 0, 0, 0, 1),                    # zero object and zero key
        Case(0xFFFF, 1, 0xFFFFFFFF, 0, 0, 1),      # the wide values
    ]


def random_cases(rng, n):
    """Random objects, keys and callee answers, so each step's arms run often."""
    return [Case(rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
                 rng.getrandbits(1), rng.getrandbits(1), rng.getrandbits(1))
            for _ in range(n)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    rng = random.Random(args.seed)
    cases = list(fixed_cases()) + random_cases(rng, args.count - len(fixed_cases()))

    def check(number, case, mutation):
        want = model(case, mutation)
        got = rig.run(case)
        compare(number, case, got, want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (item_identify_gate)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()