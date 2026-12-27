# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00500b50 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python control6_wheel_notch.py --exe /path/to/
game.exe --mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00500b50

`control6_wheel_notch` (the 151 bytes at 0x500b50, plain `RET` at 0x500be8;
ECX a type-6 control, EDX the notches): d2win-messages.md:219 and :238 call it
from the wheel handler FUN_004fa340 (the one call site, 0x4fa3e9), which tries
every button in turn until one answers non-zero - and this always answers 0:

    [+0] must be 6 or the assert triad runs at line 0xe2 (FUN_00408090 with
        the line, FUN_00408a60 against the empty string 0x6cc837, then -1 into
        the exit thunk FUN_00681e09)
    [+8], the control's live word pair d2win-button-new.md:27 builds from
        [0x6ce268]/[0x6ce270], must share a bit with each of those two words
    [+0x44] and [+0x48] must be clear
    notches > 0 needs bit 3 of the [+0x40] flags byte; notches < 0 needs
        bit 4; zero fires nothing - both compares are signed (TEST/JLE, JGE)
    then the +0x34 callback runs with a fresh record - eight stack words,
        the control at [-0x20] and seven zeros - under DAT_007d55c4 raised by
        one and lowered after; a null callback skips it

The two gate words are re-seeded per case because bit-ops.md:57 keeps them
alive past start-up. Hook rationale: the assert triad hooks as in
control6_key_trigger.py (line, string answer 0, fatal raise), the +0x34
callback is a stub cell that logs its record and the depth it sees and pops
its word - the call site leaves no cleanup - and every gate reads planted
memory only. Observables: the event log, the answer, DAT_007d55c4 left behind
and the control's first 0x60 bytes. Fixed cases cover both firing signs, the
bit that must not fire alone, zero notches with both bits, another type, a
live-word miss, each lock field set, and a null callback; random cases vary
every planted value. Every mutant is caught by a fixed case, so `--count 1`
proves the same as the full run. The mutants: type_check_removed,
live_word_test_dropped, field_44_inverted, field_48_dropped,
positive_bit_ignored, negative_bit_ignored, zero_notches_fires,
sign_tests_swapped, depth_not_raised, record_button_missing.

Re-check: Ghidra headless `Disasm 0x500b50 0x500bf0`, `XrefsTo 0x500b50`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x500B50                  # control6_wheel_notch
TYPE = 6                         # the type word the control's +0 must hold
LINE_TYPE = 0xE2                 # the assert's line for another type
OFF_TYPE = 0x0
OFF_LIVE = 0x8                   # the live-word pair, per d2win-button-new.md
OFF_CALLBACK = 0x34              # the callback run with the fresh record
OFF_FLAGS = 0x40                 # bit 3 for notches up, bit 4 for down
OFF_LOCK_LOW = 0x44              # must be clear
OFF_LOCK_HIGH = 0x48             # must be clear
MASK_WORD_LOW = 0x6CE268         # the first live gate word
MASK_WORD_HIGH = 0x6CE270        # the second one
DEPTH_GLOBAL = 0x7D55C4          # raised around the callback, as usual
ASSERT_LINE = 0x408090           # records the line number
ASSERT_TEXT = 0x408A60           # answers 0 against the empty string
EXIT_THUNK = 0x681E09            # does not return
BIT_UP = 0x8
BIT_DOWN = 0x10
CONTROL_WORDS = 0x60             # the control window compared after a run
CALL_LIMIT = 100_000

MUTATIONS = ("type_check_removed", "live_word_test_dropped",
             "field_44_inverted", "field_48_dropped", "positive_bit_ignored",
             "negative_bit_ignored", "zero_notches_fires",
             "sign_tests_swapped", "depth_not_raised", "record_button_missing")

OBSERVABLES = ("events", "ret", "depth", "control")


class ExitThunk(Exception):
    """The exit thunk ran; its argument is the assertion line recorded before it."""




def s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    control = control_image(case)
    depth = case["depth"] & MASK
    if s32(case["type"]) != TYPE and mutation != "type_check_removed":
        return {"events": (("assert", LINE_TYPE),), "ret": 0,
                "depth": depth, "control": control}

    live = case["live"] & MASK
    if mutation == "live_word_test_dropped":
        gates_pass = True
    else:
        gates_pass = ((case["mask_low"] & live) != 0
                      and (case["mask_high"] & live) != 0)
    lock_low = case["lock_low"] & MASK
    lock_high = case["lock_high"] & MASK
    if mutation == "field_44_inverted":
        locks_clear = lock_low != 0
    else:
        locks_clear = lock_low == 0
    if mutation != "field_48_dropped":
        locks_clear = locks_clear and (lock_high == 0)

    notches = s32(case["notches"])
    flags = case["flags"] & MASK
    up_ok = (flags & BIT_UP) != 0 or mutation == "positive_bit_ignored"
    down_ok = (flags & BIT_DOWN) != 0 or mutation == "negative_bit_ignored"
    fires = False
    if mutation == "zero_notches_fires":
        fires = notches == 0 and (flags & (BIT_UP | BIT_DOWN)) != 0
    elif mutation == "sign_tests_swapped":
        fires = ((notches > 0 and flags & BIT_DOWN) or
                 (notches < 0 and flags & BIT_UP)) != 0
    else:
        if notches > 0 and up_ok:
            fires = True
        elif notches < 0 and down_ok:
            fires = True

    if gates_pass and locks_clear and fires:
        callback = case["callback"] & MASK
        record_word = 0 if mutation == "record_button_missing" \
            else case["control_addr"] & MASK
        seen_depth = depth if mutation == "depth_not_raised" \
            else (depth + 1) & MASK
        if callback != 0:
            events.append(("callback", record_word, seen_depth))
            # the call site raises before and lowers after; only a missing
            # raise leaves the depth one below where it started
            depth = (depth - 1) & MASK if mutation == "depth_not_raised" \
                else depth
    return {"events": tuple(events), "ret": 0, "depth": depth,
            "control": control}


def sentinel(seed, count):
    """Non-zero filler, so a write anywhere in the control shows up."""
    return bytes(((i * 31 + seed) % 251) or 0x5B for i in range(count))


def control_image(case):
    """The control bytes before and after: the planted words over filler."""
    image = bytearray(sentinel(17, CONTROL_WORDS))

    def put(offset, value):
        image[offset:offset + 4] = (value & MASK).to_bytes(4, "little")

    put(OFF_TYPE, case["type"])
    put(OFF_LIVE, case["live"])
    put(OFF_CALLBACK, case["callback"])
    put(OFF_FLAGS, case["flags"])
    put(OFF_LOCK_LOW, case["lock_low"])
    put(OFF_LOCK_HIGH, case["lock_high"])
    return tuple(int.from_bytes(image[i:i + 4], "little")
                 for i in range(0, CONTROL_WORDS, 4))


def plan(control_addr, callback, type_, live, mask_low, mask_high, lock_low,
         lock_high, flags, notches, depth):
    """Plant one shape and return the case."""
    return {"control_addr": control_addr & MASK, "callback": callback & MASK,
            "type": type_ & MASK, "live": live & MASK,
            "mask_low": mask_low & MASK, "mask_high": mask_high & MASK,
            "lock_low": lock_low & MASK, "lock_high": lock_high & MASK,
            "flags": flags & MASK, "notches": notches & MASK,
            "depth": depth & MASK}


def fixed_cases(control_addr, callback):
    """The covering configurations; see the module docstring."""
    both = BIT_UP | BIT_DOWN
    live = 0x5A5A_0000
    return [
        # notches up: bit 3 fires the callback under the raised depth
        plan(control_addr, callback, TYPE, live, MASK, MASK, 0, 0, both, 5, 1),
        # notches down: bit 4 fires the callback under the raised depth
        plan(control_addr, callback, TYPE, live, MASK, MASK, 0, 0, both, -7, 3),
        # a null callback runs nothing even with every gate open
        plan(control_addr, 0, TYPE, live, MASK, MASK, 0, 0, both, 5, 1),
        # zero notches fires nothing whatever the flags carry
        plan(control_addr, callback, TYPE, live, MASK, MASK, 0, 0, both, 0, 2),
        # another type takes the assert at line 0xe2
        plan(control_addr, callback, 5, live, MASK, MASK, 0, 0, both, 5, 1),
        # the live word misses the second gate: no callback
        plan(control_addr, callback, TYPE, live, MASK, 0, 0, 0, both, 5, 1),
        # the low lock field set: no callback
        plan(control_addr, callback, TYPE, live, MASK, MASK, 1, 0, both, 5, 1),
        # the high lock field set: no callback
        plan(control_addr, callback, TYPE, live, MASK, MASK, 0, 2, both, 5, 1),
        # notches up with only bit 4: no callback
        plan(control_addr, callback, TYPE, live, MASK, MASK, 0, 0, BIT_DOWN, 5, 1),
        # notches down with only bit 3: no callback
        plan(control_addr, callback, TYPE, live, MASK, MASK, 0, 0, BIT_UP, -7, 1),
    ]


def random_case(rng, control_addr, callback):
    """A random shape within the bounds the fixed cases cover."""
    return plan(control_addr,
                callback if rng.random() < 0.85 else 0,
                TYPE if rng.random() < 0.8 else rng.getrandbits(32),
                rng.choice((0x5A5A_0000, rng.getrandbits(32), 0)),
                rng.choice((MASK, rng.getrandbits(32))),
                rng.choice((MASK, rng.getrandbits(32))),
                rng.choice((0, 0, rng.getrandbits(32))),
                rng.choice((0, 0, rng.getrandbits(32))),
                rng.choice((both_flags(rng), rng.getrandbits(8))),
                rng.choice((0, 1, -1, rng.getrandbits(31), -(rng.getrandbits(31) + 1))),
                rng.choice((0, 1, 2, 0x7FFF_FFFF, 0x8000_0000)))


def both_flags(rng):
    """A flags byte with either firing bit or neither."""
    return rng.choice((BIT_UP, BIT_DOWN, BIT_UP | BIT_DOWN, 0))


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class Rig:
    """One emulator; each case plants its control and globals. The callback is
    a stub cell logging its record's first word and the depth it runs under,
    popping its word as the call site leaves that to the callee."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.control_addr = machine.alloc(CONTROL_WORDS + 16)
        self.callback_addr = machine.alloc(16)
        machine.hook(self.callback_addr, self.on_callback, 1)
        self.events = []
        self.lines = []
        machine.hook(ASSERT_LINE, self.on_line, 0)
        machine.hook(ASSERT_TEXT, lambda current: 0, 0)
        machine.hook(EXIT_THUNK, self.on_exit, 0)

    def on_line(self, c):
        """The assert's line recorder; the answer feeds the next push."""
        self.lines.append(c.arg(0) & MASK)
        return 0

    def on_exit(self, c):
        """The exit thunk: it does not return, so raise with the recorded line."""
        raise ExitThunk(self.lines[-1] if self.lines else None)

    def on_callback(self, c):
        """The +0x34 stub: log the record's first word and the depth."""
        record = c.arg(0) & MASK
        self.events.append(("callback", c.r32(record), c.r32(DEPTH_GLOBAL)))
        return 0

    def control_words(self, case):
        """Read the control window back from emulated memory."""
        raw = self.machine.read(case["control_addr"], CONTROL_WORDS)
        return tuple(int.from_bytes(raw[i:i + 4], "little")
                     for i in range(0, CONTROL_WORDS, 4))

    def setup(self, case):
        """Write the control image and seed the globals."""
        machine = self.machine
        self.events = []
        self.lines = []
        for offset in range(0, CONTROL_WORDS, 4):
            machine.w32(case["control_addr"] + offset,
                        control_image(case)[offset // 4])
        machine.w32(MASK_WORD_LOW, case["mask_low"])
        machine.w32(MASK_WORD_HIGH, case["mask_high"])
        machine.w32(DEPTH_GLOBAL, case["depth"])

    def run(self, case):
        """Call FUN_00500b50 with the control in ECX and the notches in EDX."""
        machine = self.machine
        try:
            eax = machine.call(FUNC, ecx=case["control_addr"],
                               edx=case["notches"], limit=CALL_LIMIT)
        except ExitThunk as err:
            line = err.args[0]
            if line is None:
                raise RuntimeError("exit thunk without an assertion line") from None
            return {"events": tuple(self.events) + (("assert", line),),
                    "ret": 0, "depth": machine.r32(DEPTH_GLOBAL),
                    "control": self.control_words(case)}
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        return {"events": tuple(self.events), "ret": eax & MASK,
                "depth": machine.r32(DEPTH_GLOBAL),
                "control": self.control_words(case)}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.control_addr, rig.callback_addr)
    while len(cases) < count:
        cases.append(random_case(rng, rig.control_addr, rig.callback_addr))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} control6_wheel_notch")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught}")


if __name__ == "__main__":
    main()