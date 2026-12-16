# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's palette re-upload tick, FUN_004fb0d0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u palette_reupload_tick.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004fb0d0

loading-screen.md:123 calls this the palette re-upload timer: `FUN_004fb130`
(`palette_fade_start`) arms it and this function, run before each frame, uploads the
palette again every 2001 ms or more until the count runs out. `FUN_004f63d0`
(`renderer_set_palette`, names.tsv) is the upload, through slot `+0x70`.

Four globals drive it: `0x72de50` the request, `0x841b68` the active flag,
`0x841b6c` the last tick and `0x7d5638` the remaining count. The tick itself comes
from the GetTickCount import slot the body loads out of `0x6cc260`; the oracle swaps
that slot's handler for a scripted sequence, hooks the upload as a recorder, and
checks the four globals afterwards, the calls made, EAX, the plain `RET` and ESI/EBP.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FB0D0
TICK_SLOT = 0x7F000500                   # the GetTickCount import slot, read from 0x6cc260
TICK_IAT = 0x6CC260
UPLOAD = 0x4F63D0                        # FUN_004f63d0, renderer_set_palette
UPLOAD_SLOT = 0x81E668                   # the word pushed for it
REQUEST, ACTIVE, LAST, COUNT = 0x72DE50, 0x841B68, 0x841B6C, 0x7D5638
STEP = 0x7D0                             # CMP EAX, 0x7d0 / JBE: 2000 ms or less does nothing
ESI_IN, EBP_IN = 0x5150, 0x41424344
UPLOAD_ANSWER = 0x2B4C
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Case:
    """One tick: the four globals and the tick sequence the import answers."""

    def __init__(self, request, active, last, count, ticks):
        self.request = request & 0xFFFFFFFF
        self.active = active & 0xFFFFFFFF
        self.last = last & 0xFFFFFFFF
        self.count = count & 0xFFFFFFFF
        self.ticks = list(ticks)


class World:
    """The rig: a scripted GetTickCount and a palette-upload recorder."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.ticks = []
        self.read = 0
        machine.slots[TICK_SLOT] = ("GetTickCount", self.tick)
        machine.hook(UPLOAD, self.upload, 1)

    def reset(self, case):
        self.calls = []
        self.ticks = case.ticks
        self.read = 0
        self.machine.w32(REQUEST, case.request)
        self.machine.w32(ACTIVE, case.active)
        self.machine.w32(LAST, case.last)
        self.machine.w32(COUNT, case.count)

    def tick(self, machine):
        """One import read: the scripted value, the last one once the list runs out."""
        value = self.ticks[min(self.read, len(self.ticks) - 1)] if self.ticks else 0
        self.read += 1
        return value, 0

    def upload(self, machine):
        self.calls.append(machine.arg(0))
        return UPLOAD_ANSWER


def entry_stack():
    """The ESP machine.call starts FUN_004fb0d0 at: one return word."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def signed(value):
    """A dword as the signed value the count test uses."""
    return value - 0x100000000 if value >= 0x80000000 else value


def model(case, claim=None):
    """The globals afterwards, the uploads and EAX, from the case alone."""
    globals_after = {REQUEST: case.request, ACTIVE: case.active,
                     LAST: case.last, COUNT: case.count}
    calls = []
    reads = 0
    if not case.request:
        if claim == "request_test_dropped":
            pass                            # the request is ignored, the body goes on
        else:
            return globals_after, calls, 0, reads
    if not case.active or (claim == "active_test_inverted" and case.active):
        if claim != "request_not_cleared":
            globals_after[REQUEST] = 0
        calls.append(UPLOAD_SLOT)
        return globals_after, calls, UPLOAD_ANSWER, reads

    first = case.ticks[0] if case.ticks else 0
    second = case.ticks[1] if len(case.ticks) > 1 else first
    elapsed = (first - case.last) & 0xFFFFFFFF
    wait = STEP + 1 if claim == "threshold_low_by_one" else STEP
    reads = 1
    if elapsed <= wait:
        if claim == "too_soon_answer_wrong":
            return globals_after, calls, 0, reads
        return globals_after, calls, elapsed, reads

    if claim != "last_tick_not_stored":
        globals_after[LAST] = first if claim == "second_tick_not_read" else second
    step = 0 if claim == "count_not_decremented" else (-1 if claim == "count_incremented" else 1)
    left = case.count - step
    stored = case.count if claim in ("count_field_offset_wrong", "count_not_decremented") else left
    globals_after[COUNT] = stored & 0xFFFFFFFF
    lasts = signed(left) > 0                              # the count still has runs left
    active_cleared = not lasts
    request_cleared = not lasts
    if lasts and claim == "active_cleared_too_early":
        active_cleared = True
    if claim == "active_cleared_always":
        active_cleared = True
    if not lasts and claim == "active_not_cleared_when_the_count_runs_out":
        active_cleared = False
    if claim == "request_not_cleared":
        request_cleared = False
    if active_cleared:
        globals_after[ACTIVE] = 0
    if request_cleared:
        globals_after[REQUEST] = 0
    if claim != "upload_dropped":
        calls.append(0 if claim == "upload_slot_wrong" else UPLOAD_SLOT)
    answer = 0 if claim == "upload_dropped" else UPLOAD_ANSWER
    reads = 1 if claim == "second_tick_not_read" else 2
    return globals_after, calls, answer, reads


CLAIMS = (
    "request_test_dropped",
    "request_not_cleared",
    "active_test_inverted",
    "threshold_low_by_one",
    "last_tick_not_stored",
    "second_tick_not_read",
    "count_not_decremented",
    "count_incremented",
    "count_field_offset_wrong",
    "active_not_cleared_when_the_count_runs_out",
    "active_cleared_always",
    "active_cleared_too_early",
    "upload_dropped",
    "upload_slot_wrong",
    "too_soon_answer_wrong",
)


def fixed_cases():
    """(name, Case): the two flags, the timing edge and the count running out."""
    return [
        ("no_request", Case(0, 1, 1000, 2, [5000, 5000])),
        ("request_idle", Case(1, 0, 1000, 2, [5000])),
        ("too_soon", Case(1, 1, 1000, 2, [2000])),
        ("exactly_the_step", Case(1, 1, 1000, 2, [3000])),
        ("one_past_the_step", Case(1, 1, 1000, 2, [3001, 3001])),
        ("count_two_to_one", Case(1, 1, 1000, 2, [9000, 9000])),
        ("count_one_to_zero", Case(1, 1, 1000, 1, [9000, 9000])),
        ("count_zero", Case(1, 1, 1000, 0, [9000, 9000])),
        ("count_high", Case(1, 1, 1000, 5, [9000, 9000])),
        ("request_and_idle", Case(1, 0, 0, 0, [10])),
        ("ticks_wrap", Case(1, 1, 0xFFFFFFF0, 1, [0x10, 0x10])),
        ("count_negative", Case(1, 1, 1000, 0x80000000, [9000, 9000])),
        ("two_reads_differ", Case(1, 1, 1000, 3, [9000, 9500])),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        last = rng.getrandbits(32)
        base = [last + rng.choice([0, 1, 2000, 2001, 5000, 70000])]
        cases.append(("random", Case(rng.randrange(2), rng.randrange(2), last,
                                     rng.choice([0, 1, 2, 3, 0x7FFFFFFF, 0x80000000]),
                                     base + [base[0]] * rng.randrange(3))))
    return cases


def describe(case):
    return (f"request={case.request} active={case.active} last={case.last:#x} "
            f"count={case.count:#x} ticks={[t & 0xFFFFFFFF for t in case.ticks]}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.reset(case)
    sp = entry_stack()
    globals_after, calls, want_answer, want_reads = model(case, claim)
    answer = machine.call(ADDR, limit=CALL_LIMIT, regs={"esi": ESI_IN, "ebp": EBP_IN})
    diffs = []
    for address, want in globals_after.items():
        left = machine.r32(address)
        if left != want:
            diffs.append(f"[{address:#x}] left at {left:#x}, the model wants {want:#x}")
    if world.calls != calls:
        diffs.append(f"the uploads were {world.calls}, the model wants {calls}")
    if world.read != want_reads:
        diffs.append(f"the tick reads were {world.read}, the model wants {want_reads}")
    if answer != want_answer:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in ((UC_X86_REG_ESI, ESI_IN), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the palette re-upload tick of game.exe")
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
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_004fb0d0 palette_reupload_tick")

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
            print(f"caught FUN_004fb0d0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
