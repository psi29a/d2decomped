# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041bf00 (selector-keyed slot getter registered by d2d_storm_options_setup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python option_slot_get.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041bf00

FUN_0041bf00 takes three stack dwords (ret $0xc): a selector, an out pointer and a state
pointer. Selector 1..5 fetch the globals 0x77909c, 0x7790a0, 0x779098, 0x7790a4, 0x7790ac
into *out when *state is >= 4 (unsigned compare), then set *state = 4. A NULL out or state
pointer reports error 0x57 and returns 0 without dereferencing; the entry report 0x57 also
runs on every non-NULL path before the switch, and the tail clears the error (report 0) and
returns 1. Any other selector skips the memory writes entirely — not even *state = 4 happens
there. The slots are registered by d2d_storm_options_setup through the setter FUN_0041bfc0;
their domain meaning is not established, so this doc sticks to the observable contract.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41BF00
ERR_ADDR = 0x41C340          # FUN_0041c340: sets Storm's last error, ret $4

# selector -> global slot address (the setter FUN_0041bfc0 writes the same map)
SLOT_ADDRS = {1: 0x77909C, 2: 0x7790A0, 3: 0x779098, 4: 0x7790A4, 5: 0x7790AC}

ERR_INVALID = 0x57           # reported on the NULL path and as the entry report
ERR_CLEAR = 0                # reported at the tail of every non-NULL call
OUT_INIT = 0xDEADBEEF        # sentinel proving *out stayed untouched when nothing is stored


class CaseFailure(Exception):
    pass


def model(sel, state_val, slots, mode=None):
    """Pure semantics for non-NULL pointers: returns (ret, error codes, *out word or None
    if never written, expected final *state word). `mode` plants a bug for --mutation-check."""
    state = state_val & 0xFFFFFFFF

    if sel not in SLOT_ADDRS:          # default selector: jump past *state=4 to the clearing report
        codes = (ERR_INVALID, ERR_CLEAR)
        return 1, codes, None, 4 if mode == "default_writes_state" else state

    gate = ((state ^ 0x80000000) - 0x80000000) < 4 if mode == "signed_state" else state < 4
    if gate:                            # *state below the gate: early return 0, no writes at all
        return 0, (ERR_INVALID,), None, state

    slot_addr = {2: SLOT_ADDRS[3], 3: SLOT_ADDRS[2]}.get(sel, SLOT_ADDRS[sel]) \
        if mode == "swap_slots_2_3" else SLOT_ADDRS[sel]
    return 1, (ERR_INVALID, ERR_CLEAR), slots[slot_addr] & 0xFFFFFFFF, 4


def call_real(machine, codes, sel, out_addr, state_addr):
    """Run the real function on a caller-built frame; return EAX."""
    return machine.call(ADDR, sel & 0xFFFFFFFF, out_addr, state_addr)


def check(machine, codes, sel, state_val, slots, alias, out_null=False, state_null=False, mode=None):
    for addr in SLOT_ADDRS.values():                # keep the emulated globals in sync with `slots`
        machine.w32(addr, slots[addr] & 0xFFFFFFFF)

    if out_null or state_null:                      # NULL argument path: never dereferenced, nothing stored
        want_ret, want_codes, want_out, want_state = 0, (ERR_INVALID,), None, state_val & 0xFFFFFFFF
    else:
        want_ret, want_codes, want_out, want_state = model(sel, state_val, slots, mode)

    if alias and not (out_null or state_null):      # one shared cell seeded with the *state word
        cell = machine.alloc(4)
        machine.w32(cell, state_val & 0xFFFFFFFF)
        out_addr = state_addr = cell
    else:
        out_addr = 0 if out_null else machine.alloc(4)
        state_addr = 0 if state_null else machine.alloc(4)
        if not state_null:
            machine.w32(state_addr, state_val & 0xFFFFFFFF)
        if not out_null and not alias:
            machine.w32(out_addr, OUT_INIT)

    codes.clear()
    got_ret = call_real(machine, codes, sel, out_addr, state_addr)

    problems = []
    if got_ret != (want_ret & 0xFFFFFFFF):
        problems.append(f"ret {got_ret} != {want_ret}")
    if tuple(codes) != want_codes:
        problems.append(f"codes {tuple(codes)} != {want_codes}")
    if alias and not (out_null or state_null):
        # *state=4 is stored last, so the shared cell ends at 4 whenever anything was written;
        # a reversed store order inside the function would leave the slot value instead
        expected = want_state
        got_cell = machine.r32(out_addr)
        if got_cell != (expected & 0xFFFFFFFF):
            problems.append(f"shared cell {got_cell:#x} != {expected:#x}")
    else:
        if not out_null and want_out is not None:
            got_out = machine.r32(out_addr)
            if got_out != (want_out & 0xFFFFFFFF):
                problems.append(f"*out {got_out:#x} != {want_out:#x}")
        if not state_null:
            got_state = machine.r32(state_addr)
            if got_state != (want_state & 0xFFFFFFFF):
                problems.append(f"*state {got_state:#x} != {want_state:#x}")

    if problems:
        raise CaseFailure(f"sel={sel} state=0x{state_val & 0xFFFFFFFF:08x} "
                          f"alias={alias} out_null={out_null} state_null={state_null}: "
                          + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261208)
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
    codes = []

    def err_stub(e):                     # FUN_0041c340: record the code it was handed, return 1
        codes.append(e.arg(0))
        return 1

    machine.hook(ERR_ADDR, err_stub, 1)

    base_slots = {addr: (0x12340000 + i * 0x100) for i, addr in enumerate(SLOT_ADDRS.values())}
    adversarial_states = [0, 1, 2, 3, 4, 5, 7, 0xFFFFFFFF, 0xFFFFFFFC, 0x80000000, 0x7FFFFFFF]

    fixed = [(sel, 4) for sel in (0, -1, 6, 100, 2 ** 31 - 1)]           # default selector
    fixed += [(s, g) for s in range(1, 6) for g in (3, 4)]               # around the *state gate
    fixed += [(1, 0xFFFFFFFF), (5, 0xFFFFFFFC), (2, 0x80000000)]         # huge unsigned passes

    for sel, state_val in fixed:
        check(machine, codes, sel, state_val, base_slots, alias=False)

    for sel, state_val in [(2, 7), (4, 9)]:                              # aliased pointers: order shows
        check(machine, codes, sel, state_val, base_slots, alias=True)

    null_cases = [(1, 4, True, False), (3, 5, False, True), (9, 6, True, True)]
    for sel, state_val, on, sn in null_cases:
        check(machine, codes, sel, state_val, base_slots, alias=False, out_null=on, state_null=sn)

    rng = random.Random(args.seed)
    made = len(fixed) + 2 + len(null_cases)
    while made < args.count:
        made += 1
        sel = rng.choice([rng.randrange(-8, 48), rng.randrange(0, 2 ** 32)])
        state_val = rng.choice(adversarial_states + [rng.randrange(0, 2 ** 32)])
        slots = {addr: rng.randrange(0, 2 ** 32) for addr in SLOT_ADDRS.values()}
        out_null = rng.random() < 0.1
        state_null = rng.random() < 0.1
        alias = rng.random() < 0.2 and not out_null and not state_null
        check(machine, codes, sel, state_val, slots, alias=alias, out_null=out_null, state_null=state_null)
    print("all scenarios ok")

    if args.mutation_check:
        mutants = [
            ("compares *state signed", "signed_state", 1, 0xFFFFFFFC),
            ("swaps the slots of selectors 2 and 3", "swap_slots_2_3", 2, 4),
            ("writes *state=4 on the default path too", "default_writes_state", 7, 9),
        ]
        for name, mode, sel, state_val in mutants:
            try:
                check(machine, codes, sel, state_val, base_slots, alias=False, mode=mode)
            except CaseFailure as err:
                print(f"mutant {name}: caught on sel={sel} — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught on sel={sel}")
        print("mutants ok")


if __name__ == "__main__":
    main()