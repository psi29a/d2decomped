# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4ca200 effect-without-mode wrapper of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python unit_effect_play.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004CA200

`FUN_004ca200` (0x4ca200..0x4ca22c, `RET 0xc`) is the pair of `unit_sound_effect_mode_play` without a mode
(net-packets.md lines 304 and 943), measured at the disassembly:

    TEST ECX,ECX / JZ                     ; a null unit answers zero
    EAX = [EBP+0xc] / TEST / JZ           ; a null second stack word answers zero too
    PUSH ESI(=[EBP+0x10]) / PUSH 0 / PUSH 0 / PUSH EAX(=[EBP+0xc]) / PUSH EAX(=[EBP+8])
    CALL FUN_004ca060                     ; the same ECX and EDX pass straight through; RET 0x14 pops
                                          ; five words, so the callee sees (arg0, arg1, 0, 0, arg2)
    POP ESI / POP EBP / RET 0xc           ; the apply's answer is the function's answer

The caller `scmd_99_skill_effect` (FUN_0045de80) passes ECX the caster, EDX u16 [pkt+6], then stack
u8 [pkt+8], target and u16 [pkt+0xe]; d2d cites no line. `FUN_004ca060`'s own guards are outside this
wrapper; its disassembly head reads a table at 0x744304 with the id in EDX.

## The oracle

The single callee is hooked, logging ECX, EDX and its five stack words and answering a planted status that
becomes the function's answer, so no unit state or packet data is touched. Named cases cover a live forward,
a null unit and a null second word; random builds vary every field including zeros. `--mutation-check`
plants one defect at a time in the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x4CA200
APPLY = 0x4CA060                        # fastcall on ECX/EDX plus five words; RET 0x14
CALL_LIMIT = 20000
NAME = "unit_effect_play"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose events or answer are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def model(spec, claim=None):
    """The event and the answer as the disassembly says."""
    unit, mode = spec["unit"], spec["mode"]
    word0, word1, word2 = spec["word0"], spec["word1"], spec["word2"]

    if claim == "unit_guard_skipped":
        blocked = word1 == 0
    elif claim == "guard_first_word":
        blocked = word0 == 0
    elif claim == "mode_guarded_instead":
        blocked = mode == 0
    else:
        blocked = unit == 0 or word1 == 0
    if blocked:
        return [], wrap(0)

    first, last = (wrap(word2), wrap(word0)) if claim == "push_order_swapped" \
        else (wrap(word0), wrap(word2))
    middle = (1, 1) if claim == "zero_slots_set" else (0, 0)
    passed_mode = 0 if claim == "mode_dropped" else wrap(mode)
    events = [("apply", wrap(unit), passed_mode, first, wrap(word1), *middle, last)]

    answer = 0 if claim == "answer_dropped" else spec["status"]
    return events, wrap(answer)


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        box = {"status": 0}

        def on_apply(e):
            """the effect apply: ECX and EDX pass through, its five words logged, the planted status."""
            ecx = e.mu.reg_read(UC_X86_REG_ECX)
            edx = e.mu.reg_read(UC_X86_REG_EDX)
            args = [e.arg(i) for i in range(5)]
            self.events.append(("apply", wrap(ecx), wrap(edx),
                                *(wrap(a) for a in args)))
            return box["status"]

        machine.hook(APPLY, on_apply, 5)       # the real callee's RET 0x14 pops five words
        self.box = box

    def run(self, spec):
        """Call the wrapper and read back what it observed."""
        self.box["status"] = spec["status"] & 0xFFFFFFFF
        self.events = []
        answer = self.machine.call(FUNC, spec["word0"], spec["word1"], spec["word2"],
                                   ecx=spec["unit"], edx=spec["mode"], limit=CALL_LIMIT)
        return self.events, wrap(answer)


def prepare(spec):
    """The shared fields."""
    for field in ("unit", "mode", "word0", "word1", "word2", "status"):
        spec.setdefault(field, 0)
    return spec


def build(rig, seed):
    """A case with random fields; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)

    def pick():
        return rng.choice((0, 1, -1, rng.getrandbits(32)))

    spec = prepare({field: pick() for field in ("unit", "mode", "word0", "word1", "word2")})
    spec["status"] = rng.choice((-1, 0, 1, rng.getrandbits(32)))
    model(spec)
    return spec


NAMED_CASES = (
    ("a live unit and second word forward with the mode passed through",
     {"unit": 0x1111, "mode": 5, "word0": 7, "word1": 0x2222, "word2": 9, "status": -4}),
    ("a null unit answers zero without the apply",
     {"unit": 0, "mode": 3, "word0": 1, "word1": 2, "word2": 3}),
    ("a null second word answers zero without the apply",
     {"unit": 0x4444, "mode": 6, "word0": 8, "word1": 0, "word2": 9}),
)


CLAIMS = ("unit_guard_skipped", "guard_first_word", "mode_guarded_instead", "mode_dropped",
          "push_order_swapped", "zero_slots_set", "answer_dropped")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the event log", "the answer")
    for index, name in enumerate(names):
        if got[index] != wanted[index]:
            raise CaseFailure(f"{name} differs: got {got[index]!r:.400}, want {wanted[index]!r:.400}")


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

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for label, overrides in NAMED_CASES:
        try:
            verify(rig, dict(overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {label} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            candidates = [dict(given, claim=claim) for _label, given in NAMED_CASES]
            while not caught and probe < 80:
                candidate = dict(candidates[probe % len(candidates)]) if probe < len(candidates) else \
                    build(rig, args.seed + 9000 + probe)
                candidate["claim"] = claim
                try:
                    verify(rig, candidate)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()