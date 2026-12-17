# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00464e50 (unit_overlay_play) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_overlay_play.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00464e50

FUN_00464e50 plays one overlay on a unit. ECX the unit, EDX the Overlay.txt
row, one stack argument the duration, ending on `RET 0x4`. A null unit
does nothing. Otherwise the body calls FUN_00470390 (GFX_AddOverlayToUnit,
collision.md) with ECX/EDX passed through and six stack words: kind 1 and
the duration when the duration is positive, else kind 2 and 0, then three
zeros. Overlay row 0x97 then queues sound line 0x18c on the unit and row
0x98 queues 0x18d through FUN_004b9a00 (sound ECX, unit EDX, three zeros;
unit-sounds.md:21). EAX comes back as the last callee's return value, or
the incoming 0 for a null unit.

XrefsTo measured five call sites, the five sitting in FUN_004aff60 (the
unit state machine; the queue line counts the one carried caller): the
0x11 packet handler path (net-packets.md, "overlay on a unit") plus
states 0x4f, 0x92, 0xbc and 0xcc, each with duration 0. The prose reading is in
collision.md ("Unit overlay", batch 23).

The oracle hooks both callees and scripts their return values; the
outcome records each call's registers and stack words.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x464E50
OVERLAY_FN = 0x470390                 # GFX_AddOverlayToUnit, six stack words
SOUND_FN = 0x4B9A00                   # sound line player, three stack words
STEAL_ROWS = {0x97: 0x18C, 0x98: 0x18D}
LIMIT = 400
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000   # entry ESP sits 8 below; RET 0x4 pops back


class Rig:
    """Hooks the two callees and scripts what each returns."""

    def __init__(self, machine):
        self.machine = machine
        self.ov_ret = 0
        self.snd_ret = 0
        self.overlays = []
        self.sounds = []
        machine.hook(OVERLAY_FN, self.on_overlay, 6)
        machine.hook(SOUND_FN, self.on_sound, 3)

    def on_overlay(self, machine):
        """GFX_AddOverlayToUnit: record ECX, EDX and the six stack words."""
        self.overlays.append((machine.mu.reg_read(UC_X86_REG_ECX),
                              machine.mu.reg_read(UC_X86_REG_EDX),
                              *[machine.arg(i) for i in range(6)]))
        return self.ov_ret

    def on_sound(self, machine):
        """The sound queue: record ECX, EDX and the three stack words."""
        self.sounds.append((machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            *[machine.arg(i) for i in range(3)]))
        return self.snd_ret


def scenario(machine, case, rig):
    rig.ov_ret = case["ov_ret"]
    rig.snd_ret = case["snd_ret"]
    rig.overlays = []
    rig.sounds = []


def predict(case):
    """What must happen, from inputs only."""
    unit, val, n = case["unit"], case["val"], case["n"]
    if unit == 0:
        return ("done", 0, [], [])
    kind = 1 if n > 0 else 2
    third = n & 0xFFFFFFFF if n > 0 else 0
    overlay = [(unit, val, kind, 0, third, 0, 0, 0)]
    row = STEAL_ROWS.get(val)
    sound = [(row, unit, 0, 0, 0)] if row else []
    eax = case["snd_ret"] if sound else case["ov_ret"]
    return ("done", eax, overlay, sound)


def s32(v):
    """The signed view of a 32-bit word, for the unsigned-compare bend."""
    return v - 0x100000000 if v >= 0x80000000 else v


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    unit, val, n = case["unit"], case["val"], case["n"]
    want = predict(case)
    if name == "null_unit_gets_overlay":             # the null check drops out
        if unit == 0:
            kind = 1 if n > 0 else 2
            third = n & 0xFFFFFFFF if n > 0 else 0
            return ("done", case["ov_ret"], [(0, val, kind, 0, third, 0, 0, 0)], [])
        return want
    if name == "kind_inverted":                      # the kind switches on the duration sign
        if unit != 0:
            kind = 2 if n > 0 else 1
            third = n & 0xFFFFFFFF if n > 0 else 0
            row = STEAL_ROWS.get(val)
            sound = [(row, unit, 0, 0, 0)] if row else []
            eax = case["snd_ret"] if sound else case["ov_ret"]
            return ("done", eax, [(unit, val, kind, 0, third, 0, 0, 0)], sound)
        return want
    if name == "kind_zero_is_timed":                 # a duration of 0 counts as timed
        if unit != 0 and n == 0:
            row = STEAL_ROWS.get(val)
            sound = [(row, unit, 0, 0, 0)] if row else []
            eax = case["snd_ret"] if sound else case["ov_ret"]
            return ("done", eax, [(unit, val, 1, 0, 0, 0, 0, 0)], sound)
        return want
    if name == "third_always_n":                     # the third word carries the duration as it came
        if unit != 0:
            kind = 1 if n > 0 else 2
            row = STEAL_ROWS.get(val)
            sound = [(row, unit, 0, 0, 0)] if row else []
            eax = case["snd_ret"] if sound else case["ov_ret"]
            return ("done", eax, [(unit, val, kind, 0, n & 0xFFFFFFFF, 0, 0, 0)], sound)
        return want
    if name == "second_word_is_duration":            # the second stack word carries the duration
        if unit != 0 and n != 0:
            kind = 1 if n > 0 else 2
            third = n & 0xFFFFFFFF if n > 0 else 0
            row = STEAL_ROWS.get(val)
            sound = [(row, unit, 0, 0, 0)] if row else []
            eax = case["snd_ret"] if sound else case["ov_ret"]
            return ("done", eax, [(unit, val, kind, third, third, 0, 0, 0)], sound)
        return want
    if name == "sound_97_row_wrong":                 # row 0x97 plays the 0x98 sound
        if want[3] == [(0x18C, unit, 0, 0, 0)]:
            return ("done", want[1], want[2], [(0x18D, unit, 0, 0, 0)])
        return want
    if name == "sound_98_row_wrong":                 # row 0x98 plays the 0x97 sound
        if want[3] == [(0x18D, unit, 0, 0, 0)]:
            return ("done", want[1], want[2], [(0x18C, unit, 0, 0, 0)])
        return want
    if name == "no_sound":                           # the sound queue drops out
        return ("done", want[1], want[2], [])
    if name == "sound_range_widened":                # row 0x99 also sounds
        if unit != 0 and val == 0x99:
            eax = case["snd_ret"]
            return ("done", eax, want[2], [(0x18D, unit, 0, 0, 0)])
        return want
    if name == "sound_range_lowered":                # row 0x96 also sounds
        if unit != 0 and val == 0x96:
            eax = case["snd_ret"]
            return ("done", eax, want[2], [(0x18C, unit, 0, 0, 0)])
        return want
    if name == "overlay_args_swapped":               # the unit and the row trade places
        if unit != 0:
            row = STEAL_ROWS.get(val)
            sound = [(row, unit, 0, 0, 0)] if row else []
            swapped = [(val, unit, *want[2][0][2:])]
            return ("done", want[1], swapped, sound)
        return want
    if name == "n_checked_unsigned":                 # the duration compares as unsigned
        if unit != 0 and s32(n) < 0:
            row = STEAL_ROWS.get(val)
            sound = [(row, unit, 0, 0, 0)] if row else []
            eax = case["snd_ret"] if sound else case["ov_ret"]
            return ("done", eax, [(unit, val, 1, 0, n & 0xFFFFFFFF, 0, 0, 0)], sound)
        return want
    if name == "eax_ignores_callee":                 # the return value drops to 0
        return ("done", 0, want[2], want[3])


MUTATIONS = {
    "null_unit_gets_overlay": "a null unit still gets the overlay call",
    "kind_inverted": "the kind switches on the duration sign",
    "kind_zero_is_timed": "a duration of 0 counts as timed and gets kind 1",
    "third_always_n": "the third stack word carries the duration even when it is not positive",
    "second_word_is_duration": "the second stack word carries the duration instead of 0",
    "sound_97_row_wrong": "overlay row 0x97 plays the 0x98 sound line",
    "sound_98_row_wrong": "overlay row 0x98 plays the 0x97 sound line",
    "no_sound": "the sound queue drops out",
    "sound_range_widened": "overlay row 0x99 also plays a sound",
    "sound_range_lowered": "overlay row 0x96 also plays a sound",
    "overlay_args_swapped": "the unit and the overlay row trade registers",
    "n_checked_unsigned": "the duration sign test runs as unsigned",
    "eax_ignores_callee": "the return value is 0 instead of the callee's",
}


def make_case(rng):
    unit = 0 if rng.randrange(6) == 0 else rng.randrange(0x7A0000, 0x7B0000) | 1
    val = rng.choice((0x96, 0x97, 0x98, 0x99, rng.randrange(0, 0x160),
                      rng.randrange(0x40, 0xD0)))
    n = rng.choice((-2, -1, 0, 1, 2, rng.randrange(-0x80000000, 0x80000000)))
    return {"unit": unit, "val": val, "n": n,
            "ov_ret": rng.randrange(1, 0x100000000),
            "snd_ret": rng.randrange(1, 0x100000000)}


FIXED_CASES = [
    {"unit": 0x7A0001, "val": 0x4F, "n": 0, "ov_ret": 0x11223344, "snd_ret": 0x55667788},
    {"unit": 0x7A0001, "val": 0x97, "n": 0, "ov_ret": 0x0A0B0C0D, "snd_ret": 0x1E2F3031},
    {"unit": 0x7A0003, "val": 0x98, "n": -1, "ov_ret": 0x44556677, "snd_ret": 0x8899AABB},
    {"unit": 0, "val": 0x97, "n": 5, "ov_ret": 0x12345678, "snd_ret": 0x9ABCDEF0},
    {"unit": 0x7A0001, "val": 0x97, "n": 3, "ov_ret": 0x0F0F0F0F, "snd_ret": 0xABCDEFAB},
    {"unit": 0x7A0005, "val": 0xCC, "n": 1, "ov_ret": 0x77777777, "snd_ret": 0x13572468},
    {"unit": 0x7A0001, "val": 0x96, "n": 0, "ov_ret": 0x2468ACE0, "snd_ret": 0x0BADC0DE},
    {"unit": 0x7A0001, "val": 0x99, "n": 0, "ov_ret": 0x10203040, "snd_ret": 0x5A5CA5C0},
    {"unit": 0x7A0007, "val": 0x98, "n": 0, "ov_ret": 0x66666666, "snd_ret": 0x77777777},
]


def describe(outcome):
    kind, eax, overlays, sounds = outcome
    parts = [f"EAX {eax:#010x}", f"{len(overlays)} overlay call(s)", f"{len(sounds)} sound call(s)"]
    for call in overlays:
        parts.append("overlay " + " ".join(f"{v:#x}" for v in call))
    for call in sounds:
        parts.append("sound " + " ".join(f"{v:#x}" for v in call))
    return ", ".join(parts)


def run(machine, case):
    """One call. Returns the left-behind registers."""
    mu = machine.mu
    machine.call(FUNC, case["n"], ecx=case["unit"], edx=case["val"], limit=LIMIT,
                 regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    return {"eax": mu.reg_read(UC_X86_REG_EAX), "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX), "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI), "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP), "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP)}


def check_case(machine, case, rig):
    scenario(machine, case, rig)
    want = predict(case)
    got = run(machine, case)
    outcome = ("done", got["eax"], rig.overlays, rig.sounds)
    diffs = []
    if outcome != want:
        diffs.append(f"the run gave {describe(outcome)}, the model says {describe(want)}")
    want_ecx = want[3][0][0] if want[3] else want[2][0][0] if want[2] else case["unit"]
    want_edx = case["unit"] if want[3] else want[2][0][1] if want[2] else case["val"]
    if got["ecx"] != want_ecx:
        diffs.append(f"ECX came back {got['ecx']:#010x}, want {want_ecx:#010x}")
    if got["edx"] != want_edx:
        diffs.append(f"EDX came back {got['edx']:#010x}, want {want_edx:#010x}")
    for name, keep in (("ebx", EBX_KEEP), ("esi", ESI_KEEP), ("edi", EDI_KEEP)):
        if got[name] != keep:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {keep:#010x}")
    if got["ebp"] != 0:
        diffs.append(f"EBP came back {got['ebp']:#010x}, want 0")
    if got["esp"] != FINAL_ESP:
        diffs.append(f"ESP came back {got['esp']:#010x}, want {FINAL_ESP:#010x}")
    if got["eip"] != emu.RET_MAGIC:
        diffs.append(f"EIP came back {got['eip']:#010x}, want {emu.RET_MAGIC:#010x}")
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def mutated_check(machine, name, case, rig):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case, rig)
    bent = mutated_predict(name, case)
    got = run(machine, case)
    outcome = ("done", got["eax"], rig.overlays, rig.sounds)
    if outcome == bent:
        return None
    return f"the real run gave {describe(outcome)}, the bent model says {describe(bent)}"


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
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case, Rig(machine))
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_overlay_play")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            rig = Rig(machine)
            problem = mutated_check(machine, name, case, rig)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()