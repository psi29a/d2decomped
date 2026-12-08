# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0061c040 (env_step_change_flag) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python env_step_change_flag.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0061c040

FUN_0061c040 takes ret-8 stack arguments: a pointer whose +4 FUN_0061aa60
dereferences into the working record (lighting.md's environment lookup — run
for real here, including its null-result path) and an index that the function
never reads. It saves record [1], runs the already-traced step FUN_0061bee0 on
the record (hooked below as a scripted collaborator), then returns 1 when the
record moved: either |signed(record[8]) / record[0x28] - record[0x34]| exceeded
0x10 — in which case record[0x34] takes the quotient — or the step changed
record[0] or record[1]; 0 when nothing moved. The only caller walks five
pointers at an object's +0xbc with indices 0..4 and acts on a nonzero answer
(FUN_0052d7b0). One store overwrites the dead stack argument slot with record[0];
it is inert after the ret-8 cleanup, so only the record's own cells are checked.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x61C040
AA60 = 0x61AA60           # FUN_0061aa60(game): asserts on null, returns [game + 4]
BEE0 = 0x61BEE0           # FUN_0061bee0: the environment step (hooked here)

REC_SIZE = 0x38           # the working record; only six dwords are meaningful
THRESHOLD = 0x10


class CaseFailure(Exception):
    pass


def read_word(machine, addr):
    return int.from_bytes(machine.read(addr, 4), "little", signed=False)


class Step:
    """What the hooked FUN_0061bee0 does to the record, and what it returns."""

    def __init__(self, set_phase=None, set_type=None, ret=0):
        self.set_phase = set_phase      # None leaves record[0] alone
        self.set_type = set_type        # None leaves record[1] alone
        self.ret = ret


def build_world(machine, step):
    """Game object -> record, the record scripted, and a hook that applies the step."""
    game = machine.alloc(8)
    rec = machine.alloc(REC_SIZE)
    machine.view("env_step_game", game).record = rec
    record = machine.view("env_step_record", rec)   # docs/research/re/structs.tsv
    record.phase = 2
    record.type = 0
    record.counter = 100                        # the step function's counter field
    record.divisor = 1                          # scale-like
    record.last = 95                            # last recorded quotient

    calls = {"n": 0}

    def bee0_hook(current):
        calls["n"] += 1
        if current.mu.reg_read(UC_X86_REG_EAX) != rec:
            raise CaseFailure("the step was called with the wrong record")
        if step.set_phase is not None:
            machine.view("env_step_record", rec).phase = step.set_phase
        if step.set_type is not None:
            machine.view("env_step_record", rec).type = step.set_type
        return step.ret

    machine.hook(BEE0, bee0_hook, 0)            # plain RET (void step per its decompile)
    return game, rec, calls


def model(game_ok, phase0, type0, r8, divisor, last, step):
    """The decision chain from the disassembly. Returns (answer, stores_quotient)."""
    if not game_ok:
        return 0, False                          # FUN_0061aa60 found no record: answer 0
    phase_now = step.set_phase if step.set_phase is not None else phase0
    type_now = step.set_type if step.set_type is not None else type0
    if divisor != 0:
        quotient = _idiv_signed(r8, divisor)     # IDIV truncates toward zero
        distance = abs(quotient - last)
        if distance > THRESHOLD:
            return 1, True                       # record[0x34] := quotient, answer 1
    if type_now != type0 or phase_now != phase0:
        return 1, False                          # the step moved something
    return 0, False


def _idiv_signed(dividend, divisor):
    """x86 IDIV semantics: truncate toward zero."""
    q = abs(dividend) // abs(divisor)
    return -q if (dividend < 0) != (divisor < 0) else q


def script_record(machine, rec, spec):
    """Write the scenario's named fields into a fresh record image."""
    record = machine.view("env_step_record", rec)
    record.phase = spec["phase"]
    record.type = spec["type"]
    record.counter = spec["r8"]
    record.divisor = spec["divisor"]
    record.last = spec["last"]


def check_case(machine, spec):
    """Run the real function; compare EAX, the call count and every record byte."""
    game, rec, calls = build_world(machine, spec["step"])
    script_record(machine, rec, spec)
    if not spec["game_ok"]:
        machine.view("env_step_game", game).record = 0   # null path: returns 0, record untouched

    before = machine.read(rec, REC_SIZE)         # only documented cells may change afterwards
    got = machine.call(ADDR, game, spec["index"], limit=10_000) & 0xFFFFFFFF
    want, stores = model(spec["game_ok"], spec["phase"], spec["type"], spec["r8"],
                         spec["divisor"], spec["last"], spec["step"])

    diffs = []
    if calls["n"] != (1 if spec["game_ok"] else 0):
        diffs.append(f"step called {calls['n']} time(s), model says {1 if spec['game_ok'] else 0}")
    if got != want:
        diffs.append(f"eax {got:#x}, model says {want}")

    expect = bytearray(before)
    if spec["game_ok"]:                          # the step never runs on the null-result path
        step_phase = spec["step"].set_phase if spec["step"].set_phase is not None else spec["phase"]
        step_type = spec["step"].set_type if spec["step"].set_type is not None else spec["type"]
        for off, value in ((0x0, step_phase), (0x4, step_type)):
            expect[off:off + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
    if stores and spec["divisor"]:
        quotient = _idiv_signed(spec["r8"], spec["divisor"])
        expect[0x34:0x38] = (quotient & 0xFFFFFFFF).to_bytes(4, "little")

    after = machine.read(rec, REC_SIZE)
    if after != bytes(expect):
        for off in range(0, REC_SIZE, 4):
            g, w = read_word(machine, rec + off), int.from_bytes(expect[off:off + 4], "little")
            if g != w:
                diffs.append(f"rec+{off:#x} is {g:#x}, model says {w:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def make_spec(rng):
    """Random scenarios over both sides of the distance test and the change checks."""
    divisor = rng.choice((1, 2, 3, -2, 7, 100))
    last = rng.randrange(60, 140)
    r8 = rng.choice((last + THRESHOLD + 1, last - THRESHOLD - 1, last, last + 5,
                     rng.randrange(-300, 400)))
    return {"game_ok": rng.random() < 0.9,
            "phase": rng.randrange(6), "type": rng.randrange(4),
            "r8": r8, "divisor": divisor, "last": last,
            "step": Step(set_phase=rng.choice((None, None, 3)), set_type=rng.choice((None, 1, 2))),
            "index": rng.randrange(5)}


# Fixed scenarios pin the distance edges (0x10 vs 0x11), each change check alone and
# together, the divisor-zero path and the helper's null result.
def _fix(phase=2, type0=0, r8=100, divisor=1, last=95, step=None, game_ok=True):
    return {"phase": phase, "type": type0, "r8": r8, "divisor": divisor, "last": last,
            "step": step or Step(), "index": 3, "game_ok": game_ok}


FIXED_CASES = [
    _fix(),                                                              # distance 5: no movement -> 0
    _fix(r8=111),                                                       # distance exactly 0x10: change checks only -> 0
    _fix(r8=112),                                                       # distance 0x11: store quotient, answer 1
    _fix(last=200, r8=100),                                            # negative side of the distance test -> 1...
    _fix(step=Step(set_phase=3)),                                      # only the phase moved -> 1
    _fix(step=Step(set_type=1)),                                       # only the type moved -> 1
    _fix(step=Step(set_phase=3, set_type=1), r8=200),                  # both moved and far: store path wins -> 1
    _fix(divisor=0),                                                   # no division: nothing changed -> 0
    _fix(divisor=0, step=Step(set_type=2)),                            # no division: type moved -> 1
    _fix(game_ok=False),                                               # helper found no record -> 0
    _fix(last=-5, r8=-100),                                            # both negative: IDIV sign rules -> store path
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("threshold_off_by_one", "the distance must exceed 0x11, not 0x10"),
    ("phase_change_ignored", "record[0]'s change is not part of the answer"),
    ("quotient_store_skipped", "the quotient store on the far path does not happen"),
]


def mutated_check(machine, name, spec):
    """One bent-expectation run against the real function; None when it would match."""
    game, rec, _ = build_world(machine, spec["step"])
    script_record(machine, rec, spec)
    if not spec["game_ok"]:
        machine.view("env_step_game", game).record = 0

    got = machine.call(ADDR, game, spec["index"], limit=10_000) & 0xFFFFFFFF
    divisor = spec["divisor"]
    quotient = _idiv_signed(spec["r8"], divisor) if divisor else 0
    distance = abs(quotient - spec["last"]) if divisor else 0   # no division, no distance test

    phase_now = spec["step"].set_phase if spec["step"].set_phase is not None else spec["phase"]
    type_now = spec["step"].set_type if spec["step"].set_type is not None else spec["type"]
    moved = phase_now != spec["phase"] or type_now != spec["type"]
    far = distance > (THRESHOLD + 1) if name == "threshold_off_by_one" else distance > THRESHOLD
    if name == "phase_change_ignored":
        moved = type_now != spec["type"]

    diffs = []
    if got != (1 if far or moved else 0):
        diffs.append(f"eax {got:#x}, bent model says {1 if far or moved else 0}")
    if name == "quotient_store_skipped":
        # the bent model claims nothing is stored even on the far path
        stored = read_word(machine, rec + 0x34)
        if far and spec["game_ok"] and stored != (spec["last"] & 0xFFFFFFFF):
            diffs.append(f"rec+0x34 {stored:#x}, bent model says unchanged {spec['last']:#x}")
    return None if not diffs else "; ".join(diffs)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261205)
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
        cases.append(make_spec(rng))

    for case_index, spec in enumerate(cases):
        try:
            check_case(machine, spec)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            if mutated_check(machine, name, spec) is not None:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()
