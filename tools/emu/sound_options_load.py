# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00514b60 (sound_options_load) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sound_options_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00514b60

FUN_00514b60 is a void loader for six audio options. It first writes the
defaults DAT_0x8817ac = 0, DAT_0x8817b0 = 100, DAT_0x8817b4 = 50,
DAT_0x8817b8 = 50, DAT_0x8817bc = 2 and DAT_0x8817c0 = 1, then calls the
registry helper FUN_00414f10 (cdecl: key at [ebp+8], value name at [ebp+c],
flags 0 at [ebp+10], uint* out at [ebp+14]) six times with the key "Diablo II",
in this order: Sound Mixer, Master Volume, Music Volume, Positional Bias, NPC
Speech, Options Music. A queried value reaches its global only when the helper
returns 1 and an unsigned bound test passes (CMP + JNC or CMP + JA): Sound
Mixer <= 2, Master Volume <= 100, Music Volume <= 100, Positional Bias <= 100,
NPC Speech <= 2, Options Music <= 1. Only caller FUN_005140d0 at 0x51443f
(measured 2026-12-04).

The oracle hooks FUN_00414f10 so each key is answered from the case's input
table (a found answer also writes its value through the helper's out pointer,
like the helper's success path), calls the function, requires that it returned
(EIP == RET_MAGIC) with the query order intact and guards around 0x8817ac left
untouched, then compares each of the six globals against an independent model
built from the defaults. `--mutation-check` plants one defect at a time in the
model and requires it to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x514B60
HELPER = 0x414F10

# value name, global address, default, inclusive unsigned bound; in the order
# FUN_00514b60 queries them
OPTIONS = (
    ("Sound Mixer",    0x8817AC, 0,   2),
    ("Master Volume",  0x8817B0, 100, 100),
    ("Music Volume",   0x8817B4, 50,  100),
    ("Positional Bias", 0x8817B8, 50, 100),
    ("NPC Speech",     0x8817BC, 2,   2),
    ("Options Music",  0x8817C0, 1,   1),
)
NAMES = [o[0] for o in OPTIONS]

GUARD = 8                       # guard bytes on each side of the six globals
WINDOW_START = 0x8817AC - GUARD


def accepts(name, value, bound, mutation):
    """The game's unsigned bound test, with one planted defect at a time."""
    widened = {"mixer_bound_off_one": ("Sound Mixer", 1),
               "master_bound_off_one": ("Master Volume", 1),
               "options_music_bound_off_one": ("Options Music", 1)}
    hit = widened.get(mutation)
    if hit and name == hit[0]:
        bound += hit[1]
    if mutation == "ac_signed_gate" and name == "Sound Mixer":
        signed = value - 0x100000000 if value >= 0x80000000 else value
        return signed < 3                                  # bug: a signed compare
    return (value & 0xFFFFFFFF) <= bound


def expected_globals(registry, mutation):
    """The six globals after the call, computed from the input table alone."""
    defaults = {o[0]: o[2] for o in OPTIONS}
    if mutation == "master_default_wrong":
        defaults["Master Volume"] = 50                     # bug: a wrong default
    out = {}
    for name, _, _, bound in OPTIONS:
        found, value = registry[name]
        if not found and mutation == "miss_overrides_default":
            found = True                                   # bug: ignores the result flag
        if found and accepts(name, value, bound, mutation):
            out[name] = value & 0xFFFFFFFF
        else:
            out[name] = defaults[name]
    return out


def expected_globals_mutated(registry, mutation):
    """The mutant's expectation; music_positional_swapped lives outside accepts."""
    want = expected_globals(registry, None if mutation == "music_positional_swapped" else mutation)
    if mutation == "music_positional_swapped":             # bug: the globals swapped
        want["Music Volume"], want["Positional Bias"] = want["Positional Bias"], want["Music Volume"]
    return want


def fixed_cases():
    """Boundary fixtures on both sides of every bound, before any random case."""
    cases = []

    def bounds():
        return {o[0]: o[3] for o in OPTIONS}

    # every key misses; the away values differ from all defaults
    miss_values = {"Sound Mixer": 9, "Master Volume": 101, "Music Volume": 102,
                   "Positional Bias": 103, "NPC Speech": 3, "Options Music": 2}
    cases.append(("all-miss", {n: (False, miss_values[n]) for n in NAMES}))

    # every key misses, but the value the helper leaves is in range and differs from the
    # default (Master Volume 37, baseline 100): only an in-range miss separates a function
    # that honours the result flag from one that stores the value anyway
    in_range_miss = {"Sound Mixer": 1, "Master Volume": 37, "Music Volume": 13,
                     "Positional Bias": 91, "NPC Speech": 1, "Options Music": 0}
    cases.append(("all-miss-in-range", {n: (False, in_range_miss[n]) for n in NAMES}))

    # every key found exactly at its bound (accepted)
    bound_of = bounds()
    cases.append(("all-at-bound", {n: (True, bound_of[n]) for n in NAMES}))

    # every key one above its bound (rejected; the defaults stand)
    cases.append(("all-over-bound", {n: (True, bound_of[n] + 1) for n in NAMES}))

    # one below each bound with a value distinct from that global's default
    distinct = {"Sound Mixer": 2, "Master Volume": 37, "Music Volume": 13,
                "Positional Bias": 91, "NPC Speech": 1, "Options Music": 0}
    cases.append(("in-range-distinct", {n: (True, distinct[n]) for n in NAMES}))

    # huge unsigned answers and signed negatives at every gate
    cases.append(("all-huge", {n: (True, 0x7FFFFFFF) for n in NAMES}))
    cases.append(("signed-negatives", {n: (True, 0xFFFFFFFD) for n in NAMES}))

    # Music Volume and Positional Bias store into different globals
    cases.append(("music-vs-positional",
                  {"Sound Mixer": (True, 1), "Master Volume": (True, 90),
                   "Music Volume": (True, 7), "Positional Bias": (True, 89),
                   "NPC Speech": (True, 2), "Options Music": (True, 1)}))

    # one key accepted just below its bound; the rest miss or are found over-bound
    for index, name in enumerate(NAMES):
        registry = {}
        for other, (_, _, _, bound) in zip(NAMES, OPTIONS):
            if other == name:
                registry[other] = (True, bound - 1)
            elif index % 2 == 0:
                registry[other] = (False, bound + 7)
            else:
                registry[other] = (True, bound + 1)
        cases.append((f"only-{name}-accepted", registry))

    return cases


def random_registry(rng):
    """Per-key draws spanning a miss and each side of the bound."""
    registry = {}
    for name, _, _, bound in OPTIONS:
        roll = rng.randrange(6)
        if roll == 0:
            entry = (False, rng.randrange(0, 3 * bound + 8))
        elif roll == 1:
            entry = (True, bound - 1)
        elif roll == 2:
            entry = (True, bound)
        elif roll == 3:
            entry = (True, bound + 1)
        elif roll == 4:
            entry = (True, rng.getrandbits(32))            # can be huge or negative as int32
        else:
            entry = (True, rng.randrange(0, 2 * bound + 4))
        registry[name] = entry
    return registry


def run_case(machine, registry, label):
    """Call FUN_00514b60 with the helper answered from the table; return its six globals."""
    seen = []

    def helper(e):
        key = e.cstr(e.arg(0))
        if key != "Diablo II":
            raise AssertionError(f"helper queried key {key!r}")
        name = e.cstr(e.arg(1))
        if name not in registry:
            raise AssertionError(f"helper queried unknown option {name!r}")
        found, value = registry[name]
        seen.append(name)
        if found:
            e.w32(e.arg(3), value)                         # the helper's success path
        return 1 if found else 0

    machine.hook(HELPER, helper, 4)
    size = GUARD * 2 + len(OPTIONS) * 4
    initial = bytes((i * 7 + 5) & 0xFF for i in range(size))
    machine.mu.mem_write(WINDOW_START, initial)
    machine.call(ADDR, limit=100_000)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise AssertionError(f"{label}: did not return (EIP)")
    if seen != NAMES:
        raise AssertionError(f"{label}: query order {seen} != documented order")
    got_window = machine.read(WINDOW_START, size)
    if got_window[:GUARD] != initial[:GUARD] or got_window[-GUARD:] != initial[-GUARD:]:
        raise AssertionError(f"{label}: a guard region around the globals was written")
    return [int.from_bytes(got_window[GUARD + 4 * i: GUARD + 4 * (i + 1)], "little")
            for i in range(len(OPTIONS))]


def mismatch(label, got, want):
    """The first global that differs, as a message with its index."""
    for index, name in enumerate(NAMES):
        if got[index] != want[name]:
            return (f"{label} [{index}] {name}: got=0x{got[index]:08x} "
                    f"want=0x{want[name]:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases()
    while len(cases) < args.count:
        registry = random_registry(rng)
        label = "random:" + ",".join(
            f"{name}={'miss' if not registry[name][0] else hex(registry[name][1] & 0xFFFFFFFF)}"
            for name in NAMES)
        cases.append((label, registry))

    # the real function against the independent model
    for label, registry in cases:
        got = run_case(machine, registry, label)
        message = mismatch(label, got, expected_globals(registry, None))
        if message is not None:
            raise SystemExit(f"FAIL {message}")
    print(f"ok: {len(cases)} cases of FUN_00514b60 (sound_options_load)")

    if args.mutation_check:
        for mutation in ("ac_signed_gate", "mixer_bound_off_one", "master_bound_off_one",
                         "music_positional_swapped", "options_music_bound_off_one",
                         "miss_overrides_default", "master_default_wrong"):
            caught = None
            for label, registry in cases:
                got = run_case(machine, registry, label)
                message = mismatch(label, got, expected_globals_mutated(registry, mutation))
                if message is not None:
                    caught = message
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught}")


if __name__ == "__main__":
    main()