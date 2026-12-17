# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's sound slot stop and release, FUN_004df7b0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u sound_slot_stop_release.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004df7b0

Thiscall with the slot in ECX. The slot keeps its sample at +0 and the sound it
plays at +8 (unit-sounds.md: the state at +0x30, a counter at +0x2c and the
samples-left figure at +0x41 of that sound record). With a sample in the slot
the body asks `stream_samples_left` (FUN_005159b0) of it and stores the answer
at the sound's +0x41, but only when the slot also has a sound; then
`sample_stop` (FUN_00515ee0) runs on the sample. After that, with a sound in
the slot, its state +0x30 becomes 2, its counter +0x2c goes to 0 and the slot's
+8 is cleared. The sound pointer read at 0x4df7d1 stays in EAX.

The oracle hooks the two callees as recorders (thiscall, no stack words),
scripts a slot, a sound record and a sample block, and checks the event order,
the return dword, the three blocks byte for byte, the restored ESI, ESP after
the plain `RET` and the stop at RET_MAGIC.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4DF7B0
SAMPLES_LEFT = 0x5159B0                 # stream_samples_left(sample): thiscall, no stack words
SAMPLE_STOP = 0x515EE0                  # sample_stop(sample): thiscall, no stack words
SAMPLE_OFF, SOUND_OFF = 0x0, 0x8        # the slot's sample and its sound
COUNTER_OFF, STATE_OFF, LEFT_OFF = 0x2C, 0x30, 0x41
STATE_DONE = 2                          # the state the stopped sound lands on
SLOT_SIZE = 0x10                        # the slot bytes the oracle scripts
SOUND_SIZE = 0x50                       # the sound record bytes it scripts
SAMPLE_SIZE = 0x10                      # the sample block it watches
FILL = 0x5A                             # the sentinel byte the three blocks start as
ESI_IN = 0x8182


class CaseFailure(Exception):
    pass


class Case:
    """One call: the slot's two pointers, the scripted fields and the samples-left answer."""

    def __init__(self, sample, sound, answer, state, counter, left):
        self.sample = sample
        self.sound = sound
        self.answer = answer
        self.state = state
        self.counter = counter
        self.left = left
        self.slot = 0
        self.sound_block = 0
        self.sample_block = 0
        self.slot_image = b""
        self.sound_image = b""
        self.sample_image = b""


class World:
    """The rig: the two callees as recorders, samples_left answering from the case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.answer = 0
        machine.hook(SAMPLES_LEFT, self._samples_left, 0)
        machine.hook(SAMPLE_STOP, self._sample_stop, 0)

    def _samples_left(self, machine):
        self.events.append(("samples_left", machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return self.answer

    def _sample_stop(self, machine):
        self.events.append(("sample_stop", machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return 1


def entry_stack():
    """The ESP machine.call starts FUN_004df7b0 at: the return word, no stack arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def model(case, claim=None):
    """(events, EAX, the stored figure, state, counter, the slot's sound, released) from inputs."""
    sample, sound = case.sample, case.sound
    events = []
    stored = case.left
    if sample:
        first = ("samples_left", sound if claim == "samples_left_takes_the_sound" else sample)
        second = ("sample_stop", sound if claim == "sample_stop_takes_the_sound" else sample)
        counted = bool(sound) or claim == "object_gate_ignores"
        if claim == "stop_before_the_count" and counted:
            events.append(second)
            if claim != "samples_left_not_called":
                events.append(first)
        else:
            if counted and claim != "samples_left_not_called":
                events.append(first)
            if claim != "sample_stop_skipped":
                events.append(second)
        if counted and claim not in ("samples_left_not_stored", "samples_left_not_called"):
            stored = case.answer
    released = bool(sound)
    if claim == "teardown_needs_the_sample":
        released = released and bool(sample)
    state, counter, slot_sound = STATE_DONE, 0, 0
    if released:
        if claim == "state_not_written":
            state = case.state
        elif claim == "state_not_two":
            state = 1
        if claim == "counter_not_cleared":
            counter = case.counter
        if claim == "slot_reference_kept":
            slot_sound = sound
    answer = 0 if claim == "return_value_not_the_object" else sound
    return events, answer, stored, state, counter, slot_sound, released


CLAIMS = (
    "samples_left_not_stored",
    "samples_left_not_called",
    "sample_stop_skipped",
    "stop_before_the_count",
    "samples_left_takes_the_sound",
    "sample_stop_takes_the_sound",
    "object_gate_ignores",
    "teardown_needs_the_sample",
    "state_not_written",
    "state_not_two",
    "counter_not_cleared",
    "slot_reference_kept",
    "return_value_not_the_object",
)


def fixed_cases(machine):
    """(name, Case): a sound with its sample, each gate shut and the fields set."""
    sample, sound = machine.alloc(SAMPLE_SIZE), machine.alloc(SOUND_SIZE)
    return [
        ("sample_and_sound", Case(sample, sound, 0x1234, 1, 5, 0x77)),
        ("wide_answer", Case(sample, sound, 0xFFFFFFFF, 0, 0, 0)),
        ("no_sound_in_the_slot", Case(sample, 0, 0x1234, 1, 5, 0x77)),
        ("no_sample_with_a_sound", Case(0, sound, 9, 2, 3, 0x11)),
        ("empty_slot", Case(0, 0, 0x1234, 1, 5, 0x77)),
        ("zero_answer", Case(sample, sound, 0, 1, 2, 0x42)),
        ("state_two_already", Case(sample, sound, 0x20, 2, 0, 0x20)),
    ]


def random_cases(machine, rng, count):
    cases = []
    for _ in range(count):
        sample = machine.alloc(SAMPLE_SIZE) if rng.randrange(4) else 0
        sound = machine.alloc(SOUND_SIZE) if rng.randrange(4) else 0
        cases.append(("random", Case(sample, sound,
                                     rng.choice((0, rng.randrange(1 << 32))),
                                     rng.randrange(0, 3),
                                     rng.randrange(0, 16),
                                     rng.randrange(0, 1 << 16))))
    return cases


def describe(case):
    return (f"sample={'yes' if case.sample else 'no'} sound={'yes' if case.sound else 'no'} "
            f"answer={case.answer:#x} state={case.state} counter={case.counter} left={case.left:#x}")


def write_case(world, case):
    """Script the three blocks and keep their bytes for the comparison."""
    machine = world.machine
    case.slot = machine.alloc(SLOT_SIZE)
    machine.mu.mem_write(case.slot, bytes([FILL]) * SLOT_SIZE)
    for _name, address, size in (("sample_block", case.sample, SAMPLE_SIZE),
                                ("sound_block", case.sound, SOUND_SIZE)):
        if address:
            machine.mu.mem_write(address, bytes([FILL]) * size)
    machine.w32(case.slot + SAMPLE_OFF, case.sample)
    machine.w32(case.slot + SOUND_OFF, case.sound)
    if case.sound:
        machine.w32(case.sound + COUNTER_OFF, case.counter)
        machine.w32(case.sound + STATE_OFF, case.state)
        machine.w32(case.sound + LEFT_OFF, case.left)
    case.slot_image = machine.read(case.slot, SLOT_SIZE)
    case.sound_image = machine.read(case.sound, SOUND_SIZE) if case.sound else b""
    case.sample_image = machine.read(case.sample, SAMPLE_SIZE) if case.sample else b""


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    write_case(world, case)
    world.events = []
    world.answer = case.answer
    sp = entry_stack()
    answer = machine.call(ADDR, ecx=case.slot, limit=200, regs={"esi": ESI_IN})
    (want_events, want_answer, want_stored, want_state, want_counter,
     want_slot_sound, released) = model(case, claim)
    got = list(world.events)
    if got != want_events:
        raise CaseFailure(f"{describe(case)}: the callees saw {got}, the model wants {want_events}")
    if answer != want_answer:
        raise CaseFailure(f"{describe(case)}: EAX left at {answer:#x}, the model wants "
                          f"{want_answer:#x}")
    want_slot = bytearray(case.slot_image)
    want_slot[SOUND_OFF:SOUND_OFF + 4] = want_slot_sound.to_bytes(4, "little")
    if machine.read(case.slot, SLOT_SIZE) != bytes(want_slot):
        raise CaseFailure(f"{describe(case)}: the slot changed beyond +{SOUND_OFF:#x}")
    if case.sound:
        want_sound = bytearray(case.sound_image)
        if released:
            want_sound[LEFT_OFF:LEFT_OFF + 4] = want_stored.to_bytes(4, "little")
            want_sound[STATE_OFF:STATE_OFF + 4] = want_state.to_bytes(4, "little")
            want_sound[COUNTER_OFF:COUNTER_OFF + 4] = want_counter.to_bytes(4, "little")
        if machine.read(case.sound, SOUND_SIZE) != bytes(want_sound):
            raise CaseFailure(f"{describe(case)}: the sound record changed beyond its three fields")
    if case.sample:
        if machine.read(case.sample, SAMPLE_SIZE) != case.sample_image:
            raise CaseFailure(f"{describe(case)}: the sample block moved")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4:
        raise CaseFailure(f"{describe(case)}: ESP left at {left:#x}, the model wants {sp + 4:#x}")
    if machine.mu.reg_read(UC_X86_REG_ESI) != ESI_IN:
        raise CaseFailure(f"{describe(case)}: ESI moved")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="the sound slot stop and release of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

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
    cases += random_cases(machine, rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_004df7b0 sound_slot_stop_release")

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
            print(f"caught FUN_004df7b0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()