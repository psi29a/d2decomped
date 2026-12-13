# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00663750 (hireling_act) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python hireling_act.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00663750

FUN_00663750 (hireling.md's "gets the id's act"; npc-menu.md and collision.md
cite it as the name id's act getter) takes ECX the lookup base — callers pass
game+0x70, the expansion word — EDX a Hireling.txt row id and one stack word
the stdcall `RET 4` pops. It calls hireling_by_id (FUN_00656440, "row +8 ==
id") with the pushed words (ECX's value, EDX, 0); a found row answers
[[row]+0xc] - 1 and nothing else runs. A miss retries through hireling_by_name
(FUN_00656390) with (the base, the stack word, 0), and its row answers the
same way; when both miss the function returns what the last call left in EAX,
zero, without setting it again.

Both callees are hooked here, so this checks FUN_00663750's own flow: which
lookup runs, with which three words each carries, when the retry happens and
what lands in EAX. Rows are synthetic blocks whose +0xc drives the -1; a hit
whose act field is 5 answers 4, so an arithmetic mutant shows on one case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x663750
BY_ID = 0x656440                           # hireling_by_id: (base, id, 0)
BY_NAME = 0x656390                         # hireling_by_name: (base, stack word, 0)
ROW_ACT = 0xC                              # the row field the act reads from


class CaseFailure(Exception):
    pass


def make_row(machine, act_field):
    block = machine.alloc(0x20)
    machine.mu.mem_write(block, b"\xFF" * 0x20)
    machine.w32(block + ROW_ACT, act_field & 0xFFFFFFFF)
    return block


class World:
    """Records each hooked callee's three pushed words; rows are scripted."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []                    # (name, word1, word2, word3) per call
        self.replies = {}                  # "by_id" / "by_name" -> row block or 0
        machine.hook(BY_ID, self._by_id, 3)
        machine.hook(BY_NAME, self._by_name, 3)

    def _by_id(self, e):
        self.calls.append(("by_id", e.arg(0), e.arg(1), e.arg(2)))
        return self.replies.get("by_id", 0)

    def _by_name(self, e):
        self.calls.append(("by_name", e.arg(0), e.arg(1), e.arg(2)))
        return self.replies.get("by_name", 0)


def real_flow(case):
    """The (call log, EAX) the stock entry produces for one case."""
    calls = [("by_id", case["table"], case["id"], 0)]
    if case["by_id_row"]:
        return calls, (case["by_id_act"] - 1) & 0xFFFFFFFF
    calls.append(("by_name", case["table"], case["word"], 0))
    if case["by_name_row"]:
        return calls, (case["by_name_act"] - 1) & 0xFFFFFFFF
    return calls, 0


def mutated_flow(case, mutation):
    """The same for a bent model; `mutation` must diverge on some fixed case."""
    if mutation == "swapped_words":
        table, id_ = case["id"], case["table"]          # the two words arrive swapped
    else:
        table, id_ = case["table"], case["id"]
    calls = [("by_id", table, id_, 0)]
    hit = bool(case["by_id_row"])

    def from_hit():
        if mutation == "retry_on_hit":                  # a hit still runs the name lookup
            return (calls + [("by_name", table, case["word"], 0)],
                    (case["by_id_act"] - 1) & 0xFFFFFFFF)
        act = case["by_id_act"] - 1
        if mutation == "act_is_plus_one":
            act += 2                                   # minus one becomes plus one
        elif mutation == "no_subtract":
            act += 1                                   # the raw field comes back
        return calls, act & 0xFFFFFFFF

    if hit:
        return from_hit()
    if mutation == "no_retry_on_miss":                  # the miss answers at once
        return calls, 0
    calls.append(("by_name", table, case["word"], 0))
    if case["by_name_row"]:
        act = case["by_name_act"] - 1
        if mutation == "act_is_plus_one":
            act += 2                                   # minus one becomes plus one
        elif mutation == "no_subtract":
            act += 1                                   # the raw field comes back
        return calls, act & 0xFFFFFFFF
    return calls, 0


def check_case(world, case, mutation=None):
    world.calls = []
    world.replies = {"by_id": case["by_id_row"], "by_name": case["by_name_row"]}
    want = mutated_flow(case, mutation) if mutation else real_flow(case)
    eax = world.machine.call(ADDR, case["word"], ecx=case["table"], edx=case["id"], limit=200)
    got = (list(world.calls), eax & 0xFFFFFFFF)
    if world.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("instruction cap")
    diffs = []
    if got[0] != want[0]:
        diffs.append(f"calls: got {got[0]}, model says {want[0]}")
    if got[1] != (want[1] & 0xFFFFFFFF):
        diffs.append(f"EAX: got {got[1]:#x}, model says {want[1] & 0xFFFFFFFF:#x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios; each bend below must diverge from at least one of them.
FIXED_CASES = [
    # spec: table, id, word, by_id act, by_name act; then hit flags for by_id / by_name
    ({"table": 0x1000, "id": 7, "word": 0xABCD, "by_id_act": 5, "by_name_act": 9}, True, False),
    ({"table": 0x2000, "id": -2 & 0xFFFFFFFF, "word": 3, "by_id_act": 0, "by_name_act": 2}, False, True),
    ({"table": 0x3000, "id": 9, "word": 1, "by_id_act": 0, "by_name_act": 0}, False, False),
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("retry_on_hit", "a hit still runs the name lookup"),
    ("no_retry_on_miss", "the first miss answers 0 without retrying"),
    ("act_is_plus_one", "the act field comes back plus one instead of minus one"),
    ("no_subtract", "the raw act field is returned"),
    ("swapped_words", "the id and the lookup base arrive swapped"),
]


def build_case(machine, spec, hit_by_id, hit_by_name):
    case = dict(spec)
    case["by_id_row"] = make_row(machine, spec["by_id_act"]) if hit_by_id else 0
    case["by_name_row"] = make_row(machine, spec["by_name_act"]) if hit_by_name else 0
    return case


def random_case(rng):
    specs = ({"table": rng.randrange(0x1000, 0xF0000000), "id": rng.getrandbits(32),
             "word": rng.getrandbits(32), "by_id_act": rng.randrange(8),
             "by_name_act": rng.randrange(8)},
             rng.random() < 0.5, rng.random() < 0.5)
    return specs


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261213)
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
    cases = [(build_case(machine, spec, hit_id, hit_name),) for spec, hit_id, hit_name in FIXED_CASES]
    while len(cases) < args.count:
        spec, hit_id, hit_name = random_case(rng)
        cases.append((build_case(machine, spec, hit_id, hit_name),))

    for case_index, (case,) in enumerate(cases):
        try:
            check_case(world, case)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (spec, hit_id, hit_name) in enumerate(FIXED_CASES):
            case = build_case(machine, spec, hit_id, hit_name)
            try:
                check_case(world, case, mutation=name)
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