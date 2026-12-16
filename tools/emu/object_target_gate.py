# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's object-target gate, FUN_004815a0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u object_target_gate.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004815a0

collision.md:602 reads this as the type 2 (object) arm of the three target-type gates
`FUN_00481600` calls: the resolved target arrives in EAX, the acting player stays in
ESI, and the stack carries the queue's action, target type and id. A null target, or
one whose `+0xc4` bit 1 is clear, goes to `FUN_00467a70` (abandon) and answers 0;
otherwise `FUN_00480c80` decides, a false answer returning 1 for a retry and a true
one sending `FUN_004812e0` and answering 0.

The body's three callees are hooked here as recorders, so the oracle checks the calls
they receive, the answer EAX, the `RET 0xc` stack, and ESI, the incoming EDI, EBX and EBP kept — the body sets EDI to the target and
restores the caller's on the way out.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4815A0
ABANDON = 0x467A70                      # FUN_00467a70, drops the interaction
POSITION = 0x480C80                     # FUN_00480c80, the range-and-line test
ENGAGE = 0x4812E0                       # FUN_004812e0, sends it
FLAGS_OFF = 0xC4                        # the unit word holding the selectable bit
SELECTABLE = 2                          # bit 1 of that word
DECOY_OFF = 0xC0                        # a word the gate never reads, used by one claim
UNIT_SIZE = 0x200
PLAYER_IN, ACTION_IN, KIND_IN, ID_IN = 0x310000, 0x13, 2, 0x1f
EBX_IN, EDI_IN, EBP_IN = 0x5150, 0x61626364, 0x41424344
STACK_ARGS = 3
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Case:
    """One gate run: the target, the player and the three stack words."""

    def __init__(self, target, flags, player, action, kind, record_id, in_position):
        self.target = target
        self.flags = flags & 0xFFFFFFFF
        self.decoy = 2
        self.player = player
        self.action = action & 0xFFFFFFFF
        self.kind = kind & 0xFFFFFFFF
        self.record_id = record_id & 0xFFFFFFFF
        self.in_position = in_position


class World:
    """The rig: the three callees replaced by recorders."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.in_position = 1
        machine.hook(ABANDON, self.abandon, 0)
        machine.hook(POSITION, self.position, 0)
        machine.hook(ENGAGE, self.engage, 2)

    def reset(self, in_position):
        self.calls = []
        self.in_position = in_position

    def abandon(self, machine):
        self.calls.append(("ABANDON", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def position(self, machine):
        mu = machine.mu
        self.calls.append(("POSITION", mu.reg_read(UC_X86_REG_EAX),
                           mu.reg_read(UC_X86_REG_EBX), mu.reg_read(UC_X86_REG_EDI)))
        return self.in_position

    def engage(self, machine):
        mu = machine.mu
        self.calls.append(("ENGAGE", mu.reg_read(UC_X86_REG_EAX),
                           mu.reg_read(UC_X86_REG_EBX), machine.arg(0), machine.arg(1)))
        return 0

    def build(self, case):
        """Write the target's flags word and the decoy below it."""
        if case.target:
            self.machine.w32(case.target + FLAGS_OFF, case.flags)
            self.machine.w32(case.target + DECOY_OFF, case.decoy)
        return case.target


def entry_stack():
    """The ESP machine.call starts FUN_004815a0 at: a return word plus three stack args."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + STACK_ARGS)


def selectable(case, claim):
    """The bit-1 test as one claim bends it."""
    if claim in ("selectable_bit_ignored", "null_target_not_abandoned"):
        return 1
    if claim == "selectable_bit_wrong":
        return case.flags & 1
    if claim == "selectable_field_offset_wrong":
        return (case.decoy >> 1) & 1
    return (case.flags >> 1) & 1


def model(case, claim=None):
    """The recorded calls and the answer, from the case alone."""
    calls = []
    answer = 0
    if claim == "null_target_not_abandoned" or (case.target and selectable(case, claim)):
        if claim != "position_test_dropped":
            calls.append(("POSITION", case.player, case.action, case.target))
        said = (not case.in_position) if claim == "in_position_answer_inverted" else case.in_position
        if not said:
            answer = 0 if claim == "retry_returns_zero" else 1
            return calls, answer
        if claim != "engage_call_dropped":
            calls.append(("ENGAGE",
                          0 if claim == "action_forward_dropped" else case.action,
                          0 if claim == "id_forward_dropped" else case.record_id,
                          0 if claim == "stack_player_dropped" else case.player,
                          0 if claim == "type_forward_dropped" else case.kind))
        answer = case.target if claim == "answer_is_the_target" else 0
        return calls, answer
    if claim != "abandon_call_dropped":
        calls.append(("ABANDON", case.target if claim == "abandon_takes_the_target" else 0))
    answer = 1 if claim == "abandon_returns_one" else 0
    return calls, answer


CLAIMS = (
    "null_target_not_abandoned",
    "selectable_bit_ignored",
    "selectable_bit_wrong",
    "selectable_field_offset_wrong",
    "abandon_call_dropped",
    "abandon_returns_one",
    "abandon_takes_the_target",
    "position_test_dropped",
    "in_position_answer_inverted",
    "retry_returns_zero",
    "engage_call_dropped",
    "stack_player_dropped",
    "action_forward_dropped",
    "id_forward_dropped",
    "type_forward_dropped",
    "answer_is_the_target",
)


def fixed_cases(machine):
    """(name, Case): the abandon legs, then the position split."""
    def unit(flags):
        return machine.alloc(UNIT_SIZE)

    return [
        ("null_target", Case(0, SELECTABLE, PLAYER_IN, ACTION_IN, KIND_IN, ID_IN, 1)),
        ("unselectable_target", Case(unit(0), 0, PLAYER_IN, ACTION_IN, KIND_IN, ID_IN, 1)),
        ("bit_zero_set_bit_one_clear", Case(unit(0), 1, PLAYER_IN, ACTION_IN, KIND_IN, ID_IN, 1)),
        ("decoy_below_the_flags", Case(unit(0), 0, PLAYER_IN, ACTION_IN, KIND_IN, ID_IN, 1)),
        ("high_flags_word", Case(unit(0), 0x80000002, PLAYER_IN, ACTION_IN, KIND_IN, ID_IN, 1)),
        ("selectable_in_position", Case(unit(0), SELECTABLE, PLAYER_IN, ACTION_IN, KIND_IN,
                                        ID_IN, 1)),
        ("selectable_not_in_position", Case(unit(0), SELECTABLE, PLAYER_IN, ACTION_IN,
                                            KIND_IN, ID_IN, 0)),
        ("player_null", Case(unit(0), SELECTABLE, 0, ACTION_IN, KIND_IN, ID_IN, 1)),
        ("action_zero", Case(unit(0), SELECTABLE, PLAYER_IN, 0, KIND_IN, ID_IN, 1)),
        ("type_zero", Case(unit(0), SELECTABLE, PLAYER_IN, ACTION_IN, 0, ID_IN, 1)),
        ("id_zero", Case(unit(0), SELECTABLE, PLAYER_IN, ACTION_IN, KIND_IN, 0, 1)),
        ("action_and_id_set", Case(unit(0), SELECTABLE, PLAYER_IN, 0x40, KIND_IN, 0x7e, 0)),
    ]


def random_cases(rng, machine, count):
    cases = []
    flags = [0, 1, 2, 3, SELECTABLE, 0x80000002, 0xFFFFFFF2, 0x100]
    for _ in range(count):
        target = 0 if rng.randrange(4) == 0 else machine.alloc(UNIT_SIZE)
        cases.append(("random", Case(target, rng.choice(flags), rng.getrandbits(20),
                                     rng.randrange(0x20), rng.randrange(6),
                                     rng.getrandbits(8), rng.randrange(2))))
    return cases


def describe(case):
    return (f"target={case.target:#x} flags={case.flags:#x} player={case.player:#x} "
            f"action={case.action:#x} type={case.kind:#x} id={case.record_id:#x} "
            f"in_position={case.in_position}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.build(case)
    world.reset(case.in_position)
    sp = entry_stack()
    calls, want_answer = model(case, claim)
    answer = machine.call(ADDR, case.action, case.kind, case.record_id, limit=CALL_LIMIT,
                          regs={"eax": case.target, "esi": case.player, "ebx": EBX_IN,
                                "edi": EDI_IN, "ebp": EBP_IN})
    diffs = []
    if world.calls != calls:
        diffs.append(f"the gate made {world.calls}, the model wants {calls}")
    if answer != want_answer:
        diffs.append(f"the answer was {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4 + 4 * STACK_ARGS:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4 + 4 * STACK_ARGS:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in ((UC_X86_REG_ESI, case.player), (UC_X86_REG_EDI, EDI_IN),
                                 (UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the object-target gate of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases(machine)
    cases += random_cases(rng, machine, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_004815a0 object_target_gate")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_004815a0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
