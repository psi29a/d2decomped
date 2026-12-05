# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041d7d0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python strong_sig_context_build.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041d7d0

`FUN_0041d7d0` is the straight-line SSignature.cpp builder at `0x41d7d0`:

    PUSH EBP; MOV EBP,ESP; MOV EAX,[EBP+0x14]; PUSH ESI; PUSH EDI
    MOV ESI,EDX; MOV EDX,[EBP+0xc]; MOV EDI,ECX
    PUSH EAX; LEA ECX,[EBP+0x14]; CALL FUN_0041d3b0        ; ECX = &a4, EDX = a2, word a4
    PUSH ESI; MOV ESI,[EBP+0x14]; MOV EDX,EDI; MOV ECX,ESI; CALL FUN_0041d420
                                                          ; ECX = a4 slot, EDX = ECX entry, word EDX entry
    MOV ECX,[EBP+0x10]; MOV EDX,[EBP+0x8]; PUSH ECX; MOV ECX,ESI; CALL FUN_0041d6d0
                                                          ; ECX = a4 slot, EDX = a1, word a3
    POP EDI; POP ESI; POP EBP; RET 0x10

It has no branch: the four stack words and ECX/EDX only travel into the three
callees, and the value `FUN_0041d3b0` leaves in the `a4` slot is what the second
and third callee get in `ECX`.  Each callee takes one stack word and ends in
`RET 0x4`, so the caller's three pushes are cleaned by the callees and the
`RET 0x10` removes the four stack arguments.  The function returns the EAX of
`FUN_0041d6d0` (`FUN_0041d370`'s `__security_check_cookie`-free tail keeps EAX).

Every case runs game.exe's own code with the three callees hooked; none is
simulated.  `FUN_0041d3b0`'s hook answers a fresh random value and, like the
real callee (`MOV [ESI],EAX` at `0x41d3ce`), stores that value through its
`ECX` pointer, so the model has to propagate it into `ECX` of the two later
calls and into the `a4` slot.  The observables are the ordered events of the
three hooks (ECX, EDX, EAX, the incoming stack word, ESP), the returned EAX,
the ESP after the `ret`, the four argument slots after the call (only the `a4`
slot changes) and two sentinels: a heap buffer and the caller's words above
the frame.  `--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x410000 + 0xd7d0
BUILD = 0x41D3B0            # SMemAlloc 0x78 + sha1_init of the sub-object: the builder
FEED = 0x41D420             # sha1_update / storm_mem_copy into the built object
CHECK = 0x41D6D0            # the large callee whose EAX is returned
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
# emu.call pushes RET_MAGIC plus the four stack words, so it enters at SP_INIT-20.
ENTRY_ESP = SP_INIT - 20
FRAME_EBP = ENTRY_ESP - 4                        # after PUSH EBP; MOV EBP,ESP
SLOT_A1, SLOT_A2, SLOT_A3, SLOT_A4 = (FRAME_EBP + 8, FRAME_EBP + 0xC,
                                      FRAME_EBP + 0x10, FRAME_EBP + 0x14)
HOOK_ESP = ENTRY_ESP - 20                        # each CALL leaves ESP here (ret 0x4 cleans the push)
ESP_AFTER_RET = ENTRY_ESP + 4 + 0x10             # POP x3 then RET 0x10
SENTINEL = 0x5A5A5A5A


class Rig:
    """One emulator with the three callees hooked; each case re-rolls the
    values those hooks answer with."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        machine = self.machine
        machine.hook(BUILD, self.builder, 1)     # RET 0x4 at 0x41d40c
        machine.hook(FEED, self.feeder, 1)       # RET 0x4 at 0x41d47c / 0x41d4c5
        machine.hook(CHECK, self.checker, 1)     # RET 0x4 at 0x41d7c4

    def _event(self, name, machine):
        mu = machine.mu
        self.events.append((
            name,
            mu.reg_read(UC_X86_REG_ECX),
            mu.reg_read(UC_X86_REG_EDX),
            mu.reg_read(UC_X86_REG_EAX),
            mu.reg_read(UC_X86_REG_ESI),
            mu.reg_read(UC_X86_REG_ESP),
            machine.arg(0),
        ))

    def builder(self, machine):
        # The real callee stores its result through ECX (MOV [ESI],EAX at 0x41d3ce).
        self._event("build", machine)
        machine.w32(machine.mu.reg_read(UC_X86_REG_ECX), self.answers["build"])
        return self.answers["build"]

    def feeder(self, machine):
        self._event("feed", machine)
        return self.answers["feed"]

    def checker(self, machine):
        self._event("check", machine)
        return self.answers["check"]

    def run(self, case):
        """Call FUN_0041d7d0; return what it did and left behind."""
        machine = self.machine
        entry_ecx, entry_edx, a1, a2, a3, a4, fixed_answers = case
        self.events = []
        drawn = {key: self.rng.getrandbits(32) for key in ("build", "feed", "check")}
        if fixed_answers is not None:
            drawn.update(zip(("build", "feed", "check"), fixed_answers, strict=True))
        self.answers = drawn
        for slot, value in ((SLOT_A1, a1), (SLOT_A2, a2), (SLOT_A3, a3), (SLOT_A4, a4)):
            machine.w32(slot, value)
        for offset in range(0, 0x40, 4):         # caller words above the frame
            machine.w32(SP_INIT + offset, SENTINEL)
        buffer = machine.alloc(16)
        pattern = bytes((i * 7 + 3) & 0xFF for i in range(16))
        machine.mu.mem_write(buffer, pattern)
        machine.call(FUNC, a1, a2, a3, a4, ecx=entry_ecx, edx=entry_edx, limit=CALL_LIMIT)
        return {
            "events": tuple(self.events),
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "slots": tuple(machine.r32(slot) for slot in (SLOT_A1, SLOT_A2, SLOT_A3, SLOT_A4)),
            "buffer": bytes(machine.read(buffer, 16)) == pattern,
            "above": tuple(machine.r32(SP_INIT + off) for off in range(0, 0x40, 4)),
        }


def fixed_cases():
    """(entry ECX, entry EDX, a1, a2, a3, a4, hook answers or None).  The
    function has no branch, so the bounds are on the words that travel: the
    small and large values of each argument and of each callee answer."""
    extremes = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
    cases = [
        (0, 0, 0, 0, 0, 0, (0, 0, 0)),                        # every word zero
        (0, 0, 0, 0, 0, 0, (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF)),
        (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, (1, 1, 1)),
        (0, 0, 1, 0, 0, 1, (0x80000000, 0x80000000, 0x80000000)),
        (0x12345678, 0x9ABCDEF0, 0x11111111, 0x22222222, 0x33333333, 0x44444444, None),
        (SENTINEL, SENTINEL, SENTINEL, SENTINEL, SENTINEL, SENTINEL, (SENTINEL, SENTINEL, SENTINEL)),
        (0, 0, 0, 0, 0, 0, None),                              # zero slots, random answers
        (0x80000000, 0, 0x7FFFFFFF, 0, 0xFFFFFFFF, 1, (0, 1, 0x7FFFFFFF)),
    ]
    for position in range(6):                                 # one extreme word at a time
        for value in extremes:
            case = [0, 0, 0, 0, 0, 0, None]
            case[position] = value
            cases.append(tuple(case))
    for build in extremes:                                    # the built object pointer
        cases.append((0, 0, 0, 0, 0, 0xDEADBEEF, (build, 0x2468ACE0, build)))
    return cases


def random_case(rng):
    words = [0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF]
    inputs = [rng.choice(words + [rng.getrandbits(32)]) for _ in range(6)]
    answers = tuple(rng.choice(words + [rng.getrandbits(32)]) for _ in range(3))
    return (*inputs, answers)


def model(case, answers, mutation=None):
    """What FUN_0041d7d0 should do, from the disassembly only.  The expected
    values are built from the inputs and the hook answers, never from the log."""
    entry_ecx, entry_edx, a1, a2, a3, a4, _ = case
    build = answers["build"]
    feed = answers["feed"]
    check = answers["check"]
    slot = build                 # the builder stores its answer through the &a4 pointer
    if mutation == "slot_not_written":
        slot = a4                # bug: claims the a4 slot keeps its incoming value
    if mutation == "heap_written":
        buffer = False           # bug: claims the heap buffer changed
    else:
        buffer = True
    esp = ESP_AFTER_RET
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP          # bug: the RET 0x10 argument cleanup ignored
    elif mutation == "pushes_not_cleaned":
        esp = ESP_AFTER_RET + 12  # bug: the three callee pushes counted as caller work
    returned = check
    if mutation == "return_from_feed":
        returned = feed          # bug: the second callee's EAX
    elif mutation == "return_zero":
        returned = 0             # bug: EAX cleared before the ret
    read_slot = a4
    if mutation != "slot_read_before_write":
        read_slot = slot         # ESI is reloaded from [EBP+0x14] after the builder
    if mutation == "esi_keeps_entry_edx":
        read_slot = entry_edx    # bug: the PUSH ESI value reused instead of the slot
    # The three calls, in order.
    build_ecx = SLOT_A4
    build_edx = a2
    build_word = a4
    if mutation == "build_arg_ecx_a3":
        build_ecx = SLOT_A3      # bug: &a3 instead of &a4
    elif mutation == "build_arg_ecx_zero":
        build_ecx = 0            # bug: the value a4 instead of its address
    if mutation == "build_edx_from_ecx":
        build_edx = entry_ecx    # bug: EDX taken from ECX
    elif mutation == "build_edx_a1":
        build_edx = a1           # bug: the first stack word
    if mutation == "build_word_a3":
        build_word = a3          # bug: the wrong pushed word
    feed_ecx = read_slot
    feed_edx = entry_ecx
    feed_word = entry_edx
    if mutation == "feed_ecx_entry_ecx":
        feed_ecx = entry_ecx     # bug: the incoming this, not the built object
    elif mutation == "feed_ecx_a4":
        feed_ecx = a4            # bug: the incoming a4 word
    if mutation == "feed_edx_from_edx":
        feed_edx = entry_edx     # bug: EDX forwarded from EDX
    if mutation == "feed_word_a4":
        feed_word = a4           # bug: the wrong pushed word
    check_ecx = read_slot
    check_edx = a1
    check_word = a3
    if mutation == "check_ecx_a3":
        check_ecx = a3           # bug: the third stack word
    elif mutation == "check_ecx_entry_edx":
        check_ecx = entry_edx    # bug: the incoming EDX
    if mutation == "check_edx_a2":
        check_edx = a2           # bug: the second stack word
    if mutation == "check_word_a4":
        check_word = a4          # bug: the wrong pushed word
    events = (
        ("build", build_ecx, build_edx, a4, entry_edx, HOOK_ESP, build_word),
        ("feed", feed_ecx, feed_edx, build, read_slot, HOOK_ESP, feed_word),
        ("check", check_ecx, check_edx, feed, read_slot, HOOK_ESP, check_word),
    )
    if mutation == "calls_swapped":
        events = (events[1], events[0], events[2])   # bug: feed before build
    return {
        "events": events,
        "returned": returned,
        "esp": esp,
        "slots": (a1, a2, a3, slot),
        "buffer": buffer,
        "above": (SENTINEL,) * 16,
    }


MUTATIONS = (
    "slot_not_written", "heap_written", "frame_not_popped", "pushes_not_cleaned",
    "return_from_feed", "return_zero", "slot_read_before_write", "esi_keeps_entry_edx",
    "build_arg_ecx_a3", "build_arg_ecx_zero", "build_edx_from_ecx", "build_edx_a1",
    "build_word_a3", "feed_ecx_entry_ecx", "feed_ecx_a4", "feed_edx_from_edx",
    "feed_word_a4", "check_ecx_a3", "check_ecx_entry_edx", "check_edx_a2",
    "check_word_a4", "calls_swapped",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.answers, mutation)
        for key in ("events", "returned", "esp", "slots", "buffer", "above"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()