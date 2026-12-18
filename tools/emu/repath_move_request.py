#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00650c60 (repath_move_request) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python repath_move_request.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00650c60

FUN_00650c60 is the re-path request a position correction turns into (the
re-path arm of position-correction.md, "a monster re-paths from where it is to
the reported point"; net-packets.md reads the same shape as the resync). Five
stack dwords, RET 0x14: the object at arg1 (the unit's path pointer at call
site FUN_004804e0), the unit at arg2, the room at arg3 and the two reported
coordinates at arg4/arg5. The two coordinates are squeezed into one dword —
each keeps its low word, arg5's word lands above arg4's — and the pair travels
with arg3 on the stack while arg1 rides in EAX to FUN_00650910, the record mover
(grid-entry-relocate-validated.md's neighbour). A nonzero answer stamps 0xf over
arg1's +0x38 and returns 1; a zero answer leaves that word alone and returns 0.
The oracle hooks the mover (its own body is another item) and records what crosses
into it; fixed cases cover a nonzero answer, a zero answer, coordinates with dirty
high words and zero coordinates; each planted defect — the two coordinate words
swapped, neither masked, the helper's stack arguments swapped, the stamped word
wrong or skipped on one arm — diverges on them. Checks game.exe only: d2d has no
counterpart claim here (position-correction.md's own oracle hooks this call).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_ESI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x650C60
MOVE_HELPER = 0x650910                  # the record mover; two stack words in
FLAG_WORD = 0x38                        # what a nonzero answer stamps on arg1
FLAG_VALUE = 0xF
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
OBJ_SIZE = 0x60                         # room for +0x38, patterned so any write shows
EBX_IN, ESI_IN, EDI_IN = 0x0BADC0DE, 0xFEEDFACE, 0x13579BDF


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """A block with no zero byte, so any write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def pack_words(case):
    low = case["x"] & 0xFFFF
    high = case["y"] & 0xFFFF
    return (high << 16) | low


def predict(case, mutation=None):
    """(events, the answer)."""
    packed = pack_words(case)
    if mutation == "pair_halves_swapped":
        packed = ((case["x"] & 0xFFFF) << 16) | (case["y"] & 0xFFFF)
    elif mutation == "words_unmasked":
        packed = (case["y"] << 16) | case["x"]
    events = [("move", case["_obj"], case["room"], packed)]
    if mutation == "stack_args_swapped":
        events = [("move", case["_obj"], packed, case["room"])]
    answer = 1 if case["helper_result"] else 0
    return events, answer


class World:
    """One machine plus the hooked mover's event log; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.scripted_result = 0
        machine.hook(MOVE_HELPER, self._move, 2)

    def _move(self, e):
        self.events.append(("move", e.mu.reg_read(UC_X86_REG_EAX),
                            e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF))
        return self.scripted_result      # the stub pops the two pushed words


def build_obj(machine, case, seed):
    obj = machine.alloc(OBJ_SIZE)
    machine.mu.mem_write(obj, pattern(OBJ_SIZE, seed))
    case["_obj_decoy"] = int.from_bytes(machine.read(obj + FLAG_WORD, 4), "little")
    case["_obj"] = obj
    return obj


def run_one(machine, world, case):
    world.events.clear()
    world.scripted_result = case["helper_result"]
    build_obj(machine, case, case["_seed"])
    machine.call(FUNC, case["_obj"], case["unit"], case["room"], case["x"], case["y"],
                 limit=200, regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN})
    want_events, want_answer = predict(case, case.get("mutation"))
    diffs = []
    if world.events != want_events:
        diffs.append(f"events {world.events} != model {want_events}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
    if eax != want_answer:
        diffs.append(f"EAX {eax:#x} != model answer {want_answer}")
    got_flag = int.from_bytes(machine.read(case["_obj"] + FLAG_WORD, 4), "little")
    mutation = case.get("mutation")
    if want_answer == 0:
        want_flag = FLAG_VALUE if mutation == "zero_answer_still_stamps" else case["_obj_decoy"]
    else:
        want_flag = 0xE if mutation == "flag_value_wrong" else FLAG_VALUE
    if got_flag != want_flag:
        diffs.append(f"+0x38 {got_flag:#x} != model {want_flag:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != STACK_BASE:
        diffs.append(f"ESP {esp:#x} != the entry stack {STACK_BASE:#x}")
    for name, sent in (("ebx", EBX_IN), ("esi", ESI_IN), ("edi", EDI_IN)):
        got = machine.mu.reg_read({"ebx": UC_X86_REG_EBX, "esi": UC_X86_REG_ESI,
                                   "edi": UC_X86_REG_EDI}[name])
        if got != sent:
            diffs.append(f"{name} changed: {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    if diffs:
        raise CaseFailure(f"{case.get('mutation') or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("pair_halves_swapped", "arg4's word goes above and arg5's below in the packed pair"),
    ("words_unmasked", "the high words of both coordinates leak into the packed pair"),
    ("stack_args_swapped", "the packed pair travels where arg3 was and back"),
    ("flag_value_wrong", "a nonzero answer stamps 0xe instead of 0xf"),
    ("zero_answer_still_stamps", "the zero arm stamps the word too"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "nonzero answer", "helper_result": 1, "unit": 0x554E4954, "room": 0x4D4F4F52,
         "x": 0x1234, "y": 0xCAFE},
        {"tag": "dirty high words", "helper_result": 1, "unit": 0x554E4954, "room": 0x4D4F4F52,
         "x": 0xFFFF0001 & 0xFFFFFFFF, "y": 0xABCD0002 & 0xFFFFFFFF},
        {"tag": "zero coordinates", "helper_result": 1, "unit": 0x554E4954, "room": 0x4D4F4F52,
         "x": 0, "y": 0},
        {"tag": "zero answer", "helper_result": 0, "unit": 0x554E4954, "room": 0x4D4F4F52,
         "x": 0x77, "y": 0xEE},
    ]


def random_case(rng):
    return {"tag": "random",
            "helper_result": rng.choice([0, 1, 1, rng.randint(2, 0xFFFF)]),
            "unit": rng.getrandbits(32) | 0x80, "room": rng.getrandbits(32) | 0x80,
            "x": rng.choice([rng.getrandbits(32), -rng.randint(1, 9) & 0xFFFFFFFF,
                             rng.randint(0, 0xFFFF) << 16]) & 0xFFFFFFFF,
            "y": rng.choice([rng.getrandbits(32), rng.randint(-9, 9) & 0xFFFFFFFF,
                             rng.randint(0, 0xFFFF)]) & 0xFFFFFFFF}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        case["_seed"] = 0x1000 * (case_index + 1)
        try:
            run_one(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_00650c60 repath_move_request")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            bent = dict(case)
            bent["mutation"] = name
            bent["_seed"] = 0x1000 * (case_index + 1)
            try:
                run_one(machine, world, bent)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()