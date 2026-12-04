# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00511a80 (direct3d_release) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python direct3d_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00511a80

FUN_00511a80 releases the Direct3D state and clears the driver globals when
DAT_0x881264 is nonzero; with that global at 0 it returns without touching
anything. On the releasing path it first calls FUN_00512ed0 then FUN_00511870,
three rounds in a row (ECX zero each time); then it releases the interface
pointers DAT_0x881280, DAT_0x88127c and DAT_0x881278 in that order — for each
non-null pointer p it calls the function at [p] vtable slot +0x8 with ECX = p
and one stack argument also equal to p, then stores 0 at that global; then it
reads the pointer at DAT_0x7c914c, takes its first dword as a function and
calls it with ECX, EDX and both stack arguments zero. Finally it zeroes
DAT_0x881264 and DAT_0x881268. Plain `ret`. Callers: inside FUN_00511c20 at
0x511c68, FUN_00511b80 at 0x511b8f and the driver thunks at 0x511b1c, 0x511b30 and 0x511b6c (XrefsTo
measured 2026-12-04), the shutdown and mode-change paths video-drivers.md
describes. The two helpers take no stack arguments in these calls.

The oracle hooks both helpers, plants hooked scratch stubs as the vtable slot
+0x8 target and as the final indirect target, then runs one case per gate
value and every null/non-null combination of the three interface globals, plus
random cases with live gate values. The expected call sequence and all five
global dwords come from the case's inputs alone; nothing is built from the
hook log. `--mutation-check` plants one defect at a time in the model and
requires each to be caught on some case.
"""
import argparse
import hashlib
import itertools
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x511A80
HELPER_A = 0x512ED0      # first call of each round, no stack arguments
HELPER_B = 0x511870      # second call of each round, plain cdecl with no arguments
G_ACTIVE = 0x881264      # gate; zero means "nothing to release" and it stays untouched
G_CLEAR2 = 0x881268      # second global, only zeroed on the releasing path
G_OBJ_A = 0x881278       # released last
G_OBJ_B = 0x88127C       # released second
G_OBJ_C = 0x881280       # released first
TABLE_PTR = 0x7C914C     # its first dword is the final indirect target
SENTINEL = 0xC1C2C3C4    # initial value of DAT_0x881268, kept when the gate is 0

LIMIT = 20_000


def model(gate, o1, o2, o3, mutation=None):
    """The expected call records and post-call globals for one case, built only
    from the inputs. Records are ("helper_a"/"helper_b", None) or
    ("release", obj pointer) or ("final", None)."""
    gate_active = (gate != 0)
    if mutation == "gate_ignored":
        gate_active = True                                # bug: ignores the gate

    calls = []
    if not gate_active:
        return calls, {"G_ACTIVE": gate & 0xFFFFFFFF, "G_CLEAR2": SENTINEL, "o1": o1, "o2": o2, "o3": o3}

    rounds = 2 if mutation == "helper_loop_two" else 3    # bug: two rounds instead of three
    for _ in range(rounds):
        calls.append(("helper_a", None))
        calls.append(("helper_b", None))

    ordered = [("o3", o3), ("o2", o2), ("o1", o1)]        # release order 0x881280, 0x88127c, 0x881278
    if mutation == "release_order_swapped":              # bug: ascending instead of that order
        ordered = [("o1", o1), ("o2", o2), ("o3", o3)]
    for _name, obj in ordered:
        if obj:                       # 0 means "no interface stored": nothing released there
            calls.append(("release", obj))

    if mutation != "final_missing":                      # bug: never makes the final call
        calls.append(("final", None))

    globals_after = {"G_ACTIVE": 0}
    if mutation == "keep_clear2":                        # bug: forgets to zero DAT_0x881268
        globals_after["G_CLEAR2"] = SENTINEL
    else:
        globals_after["G_CLEAR2"] = 0
    for name, _obj in ordered:                           # every released slot becomes 0
        globals_after[name] = 0
    return calls, globals_after


MUTATIONS = (
    "gate_ignored",          # runs the whole body even when DAT_0x881264 is 0
    "helper_loop_two",       # two rounds of helpers instead of three
    "release_order_swapped", # releases in ascending address order
    "final_missing",         # skips the final indirect call
    "keep_clear2",           # leaves DAT_0x881268 at its sentinel
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=120)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the 128 fixed combinations always run)")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    state = {"calls": None}

    def helper_a(e):               # FUN_00512ed0: this round's first call, ECX zero
        state["calls"].append(("helper_a", e.mu.reg_read(emu.UC_X86_REG_ECX)))
        return 0

    def helper_b(e):               # FUN_00511870: this round's second call
        state["calls"].append(("helper_b", e.mu.reg_read(emu.UC_X86_REG_ECX)))
        return 0

    machine.hook(HELPER_A, helper_a, 0)
    machine.hook(HELPER_B, helper_b, 0)

    def stub_release(e):           # fake vtable slot +0x8: thiscall on one of our objects
        state["calls"].append(("release", e.arg(0)))
        return 0

    def stub_final(e):             # the function DAT_0x7c914c's table points at
        state["calls"].append(("final", None))
        return 0

    obj_a = machine.alloc(4)       # interface stand-ins: each block holds its vtable pointer
    obj_b = machine.alloc(4)
    obj_c = machine.alloc(4)
    vtable = machine.alloc(16)
    rel_stub = machine.alloc(8)
    final_stub = machine.alloc(8)
    table = machine.alloc(4)       # DAT_0x7c914c points here; its first dword is the target
    machine.w32(obj_a, vtable)
    machine.w32(obj_b, vtable)
    machine.w32(obj_c, vtable)
    machine.w32(vtable + 8, rel_stub)
    machine.w32(table, final_stub)
    machine.w32(TABLE_PTR, table)
    machine.hook(rel_stub, stub_release, 1)   # one stack argument (the object) on top of ECX
    machine.hook(final_stub, stub_final, 2)   # two zero stack arguments on top of ECX/EDX

    def run_case(gate, o1, o2, o3):
        state["calls"] = []
        machine.w32(G_ACTIVE, gate & 0xFFFFFFFF)
        machine.w32(G_CLEAR2, SENTINEL)
        for addr, value in ((G_OBJ_A, o1), (G_OBJ_B, o2), (G_OBJ_C, o3)):
            machine.w32(addr, 0 if value is None else value & 0xFFFFFFFF)
        got_ret = machine.call(ADDR, limit=LIMIT)
        eip_after = machine.mu.reg_read(emu.UC_X86_REG_EIP)
        if eip_after != emu.RET_MAGIC:      # the plain ret unwound to a real return
            raise SystemExit(f"gate={gate:#x} o1={o1!r}: did not return (EIP {eip_after:#x}, eax {got_ret:#x})")
        globals_now = tuple(machine.r32(x) for x in (G_ACTIVE, G_CLEAR2, G_OBJ_A, G_OBJ_B, G_OBJ_C))
        for obj, value in ((obj_a, vtable), (obj_b, vtable), (obj_c, vtable)):
            if machine.r32(obj) != value:  # nothing released writes into the stand-ins themselves
                raise SystemExit(f"gate={gate:#x}: interface stand-in at {obj:#x} was modified")
        return list(state["calls"]), globals_now

    def tag(mutation):
        return "" if mutation is None else f"mutation {mutation}"

    pools = (0, obj_a, obj_b, obj_c)
    fixed = [(gate, a, b, c) for gate in (0, 1)
             for a, b, c in itertools.product(pools, repeat=3)]     # every combination, both gates
    random_cases = []
    while len(random_cases) < max(args.count - len(fixed), 1):
        random_cases.append((rng.choice((0, rng.getrandbits(32))),
                             rng.choice(pools), rng.choice(pools), rng.choice(pools)))

    def check(mutation):
        for number, (gate, o1, o2, o3) in enumerate(fixed + random_cases):
            got_calls, globals_now = run_case(gate, o1, o2, o3)
            want_calls, want_globals = model(gate, o1, o2, o3, mutation)
            if len(got_calls) != len(want_calls):
                raise SystemExit(f"{tag(mutation)} case {number}: got {len(got_calls)} calls, want {len(want_calls)}")
            for i, (g, w) in enumerate(zip(got_calls, want_calls)):
                if g[0] != w[0] or (w[1] is not None and g[1] != w[1]):
                    raise SystemExit(f"{tag(mutation)} case {number}: call {i} differs: got[{i}]={g!r} want[{i}]={w!r}")
            want_tuple = (want_globals["G_ACTIVE"], want_globals["G_CLEAR2"],
                          want_globals["o1"], want_globals["o2"], want_globals["o3"])
            if globals_now != want_tuple:
                raise SystemExit(f"{tag(mutation)} case {number}: globals differ: got {tuple(hex(v) for v in globals_now)}, want {tuple(hex(v) for v in want_tuple)}")

    check(None)
    print(f"ok: {len(fixed) + len(random_cases)} cases of FUN_00511a80 (direct3d_release)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            try:
                check(mutation)
            except SystemExit as err:
                print(f"caught {mutation}: {err}")
            else:
                raise SystemExit(f"FAIL mutation {mutation} not caught")


if __name__ == "__main__":
    main()