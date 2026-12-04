# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the fastcall setter family FUN_00514cd0 (master_volume_set),
FUN_00514d30 (positional_bias_set) and FUN_00514d60 (npc_speech_set) in stock
game.exe 1.14d.

    cd tools/emu && .venv/bin/python sound_settings_save.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00514cd0
# gaps-runs: 00514d30
# gaps-runs: 00514d60

The three are byte-identical apart from the value name they pass and the global
they store into (Master Volume -> DAT_0x8817b0, Positional Bias -> DAT_0x8817b8,
NPC Speech -> DAT_0x8817bc). The first two have no direct caller: each is
reached only by the tail jump of a thunk (at 0x47cda0 and 0x47ce70, jumping
at 0x47cdb0 and 0x47ce80; neither thunk is in game-functions.tsv, and their
addresses sit at 0x71632c and 0x71786c); FUN_00514d60's only
one is FUN_0047cef0 at 0x47cef9, which afterwards reads [param+0x124],
the same field sound_state_enabled / sound_state_exact check (measured
2026-12-04).

FUN_00514cd0 is a fastcall setter. It takes the value in ECX, pushes that
dword together with flags 0, "Master Volume" and "Diablo II", calls the
registry writer FUN_004150e0 (cdecl: `char* key` at [ebp+8], `char* name` at
[ebp+c], flags 0 at [ebp+10], the pushed value itself at [ebp+14] — only that
value's low byte reaches the registry, and its return value is ignored), then
unconditionally
stores ECX's full dword into DAT_0x8817b0 and returns it (EAX = ECX). No
direct caller: only the thunk at 0x47cda0 tail-jumps here (0x47cdb0), and
that thunk's address sits at 0x71632c (call and pointer scan, 2026-12-04); it is the counterpart of sound_mixer_save /
music_volume_set over Master Volume.

The oracle hooks FUN_004150e0 to check the key, the value name and the pushed
dword the writer receives (its first byte is the registry value; the full dword
proves nothing truncated it), answers 0 or 1 like a real write, and requires
the call to return with DAT_0x8817b0 set to the input dword even when the
writer reports failure. The other five audio globals around it (0x8817ac,
0x8817b4, 0x8817b8, 0x8817bc, 0x8817c0) must keep their preload pattern, and
guards on both sides of the window must be untouched. `--mutation-check`
plants one defect at a time in the model and requires it to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
WRITER = 0x4150E0

# (function address, registry value name, global address); this file covers the
# whole twin family
SETTINGS = ((0x514CD0, "Master Volume", 0x8817B0),
            (0x514D30, "Positional Bias", 0x8817B8),
            (0x514D60, "NPC Speech", 0x8817BC))

GUARD = 8                       # guard bytes on each side of the audio globals
WINDOW_START = 0x8817AC - GUARD
ALL_GLOBALS = (0x8817AC, 0x8817B0, 0x8817B4, 0x8817B8, 0x8817BC, 0x8817C0)


def preload():
    """The pattern the six globals and their guards get before each call."""
    size = GUARD * 2 + len(ALL_GLOBALS) * 4
    return bytes((i * 7 + 5) & 0xFF for i in range(size))


def expected_window(window, value, target, helper_ret, mutation):
    """The window after the call, built from the inputs alone."""
    out = bytearray(window)
    off = GUARD + 4 * ALL_GLOBALS.index(target)

    def store(at):
        out[at:at + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")

    if mutation == "no_store":                                            # bug: never stores
        pass
    elif mutation == "store_masked_byte" and target in [s[2] for s in SETTINGS]:
        out[off:off + 4] = (value & 0xFF).to_bytes(4, "little")           # bug: low byte only
    elif mutation == "wrong_global":
        other = next(a for a in ALL_GLOBALS if a != target and a in (0x8817B4,))
        store(GUARD + 4 * ALL_GLOBALS.index(other))                       # bug: wrong global
    elif mutation == "skips_store_on_helper_failure" and helper_ret == 0:
        pass                                                              # bug: honours the result
    else:
        store(off)
    return bytes(out)


def expected_return(value, mutation):
    if mutation == "returns_zero":
        return 0                                                         # bug: forgets EAX = ECX
    return value & 0xFFFFFFFF


def fixed_values():
    """Byte-domain boundaries plus values that must not be masked or signed."""
    return [0, 1, 127, 128, 254, 255, 256, 0x7FFFFFFF, 0xFFFFFFFE, 0xFFFFFFFF]


def random_values(rng):
    values = [rng.randrange(256) for _ in range(3)]      # inside the byte domain
    values += [rng.getrandbits(32) for _ in range(2)]    # any dword
    return values


def make_writer(state):
    """A one-time FUN_004150e0 hook; state carries the current case's answer."""

    def writer(e):
        key = e.cstr(e.arg(0))
        if key != "Diablo II":
            raise AssertionError(f"writer got key {key!r}")
        got_name = e.cstr(e.arg(1))
        if got_name != state["name"]:
            raise AssertionError(f"writer got name {got_name!r}, expected {state['name']!r}")
        pushed = e.arg(3)                                        # the caller pushes the value itself
        state["calls"] += 1
        state["pushed"] = pushed
        return state["helper_ret"]

    return writer


def run_case(machine, entry, value, helper_ret, state):
    """Call the setter with ECX = value; return (window, eax)."""
    addr, name, target = entry
    state.update(name=name, helper_ret=helper_ret, calls=0, pushed=None)
    window = preload()
    machine.mu.mem_write(WINDOW_START, window)
    machine.call(addr, ecx=value & 0xFFFFFFFF, limit=100_000)
    got_window = machine.read(WINDOW_START, len(window))
    eax = machine.mu.reg_read(emu.UC_X86_REG_EAX)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise AssertionError("did not return (EIP)")
    if state["calls"] != 1:
        raise AssertionError(f"writer called {state['calls']} times, expected 1")
    if state["pushed"] != value & 0xFFFFFFFF:
        raise AssertionError(
            f"writer saw pushed dword {state['pushed']:#x}, expected {value & 0xFFFFFFFF:#x}")
    if got_window[:GUARD] != window[:GUARD] or got_window[-GUARD:] != window[-GUARD:]:
        raise AssertionError("a guard region around the globals was written")
    return got_window, eax


def mismatches(label, entry, value, helper_ret, got_window, got_eax, mutation):
    """The first difference between the real call and the model, as a message."""
    addr, name, target = entry
    want = expected_window(preload(), value, target, helper_ret, mutation)
    if got_window != want:
        for index, global_addr in enumerate(ALL_GLOBALS):
            got = int.from_bytes(got_window[GUARD + 4 * index: GUARD + 4 * (index + 1)], "little")
            at = GUARD + 4 * ALL_GLOBALS.index(global_addr)
            want_here = int.from_bytes(want[at:at + 4], "little")
            if got != want_here:
                return f"{label} global {global_addr:#x}: got=0x{got:08x} want=0x{want_here:08x}"
    want_eax = expected_return(value, mutation)
    if got_eax != want_eax:
        return f"{label} eax: got=0x{got_eax & 0xFFFFFFFF:08x} want=0x{want_eax:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    state = {"name": None, "helper_ret": 1, "calls": 0, "pushed": None}
    machine.hook(WRITER, make_writer(state), 4)          # one hook for every case
    rng = random.Random(args.seed)
    cases = []
    for entry in SETTINGS:
        for value in fixed_values():
            for helper_ret in (0, 1):                    # a failed write must not skip the store
                cases.append((entry, value, helper_ret))
    while len(cases) < args.count:
        cases.append((rng.choice(SETTINGS), rng.choice(random_values(rng)), rng.randrange(2)))

    def describe(case):
        entry, value, helper_ret = case
        return f"0x{entry[0]:x} {entry[1]} value=0x{value & 0xFFFFFFFF:x} helper={helper_ret}"

    for case in cases:
        got_window, eax = run_case(machine, *case, state)
        message = mismatches(describe(case), *case, got_window, eax, None)
        if message is not None:
            raise SystemExit(f"FAIL {message}")
    print("ok: " + f"{len(cases)} cases of " + ", ".join(f"FUN_{e[0]:08x}" for e in SETTINGS))

    if args.mutation_check:
        for mutation in ("no_store", "store_masked_byte", "wrong_global",
                         "skips_store_on_helper_failure", "returns_zero"):
            caught = None
            for case in cases:
                got_window, eax = run_case(machine, *case, state)
                message = mismatches(describe(case), *case, got_window, eax, mutation)
                if message is not None:
                    caught = message
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught}")


if __name__ == "__main__":
    main()
