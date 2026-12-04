# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a3150 (spawn a critter burst from the player counter) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python spawn_from_player_counter.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004a3150

FUN_004a3150 takes the entry registers ECX and EDX, reads the gate byte
DAT_0x7c025f and ends with nothing in EAX. With the gate zero nothing at all
happens: no player read, no writes. Otherwise:

    P = client_player() ([0x7a6a70], hooked here)
    full = u32(P+0x20) * 0x6ac690c5                    # wide product
    lo   = low(full) + u32(P+0x24), the add's carry joins high
    P+0x20 := lo and P+0x24 := high (both words replaced in place)
    q     = ((lo * 0xaaaaaaab) >> 32) >> 1
    n     = lo - 3q + 2                                # 2..4 iterations

Per iteration i the maker critter_make (FUN_00466730) gets a type bit t = i & 1:
at the call ECX holds the constant 0x95, EDX equals entry-ECX + t, and the stack
holds entry-EDX + t then 1. A zero maker result stores -1 into DAT_0x7c0261,
otherwise [result+0xc] is stored; DAT_0x7c0260 becomes 1 after every iteration,
so the globals end with the last iteration's outcome.

The harness hooks client_player to a controllable buffer and critter_make to
record (ECX, EDX, both stack words) per call and answer either a fake unit or
zero (the zero forced on the last call of some cases). All 256 gate byte
values run first, then `--count` drawn cases. It checks: gate inertia,
both player-word stores exactly, every recorded call triple against an
independently computed model, the flag byte and the stored id. Mutants: one
iteration short, type bit inverted, no player-word store, and keep-the-previous
id when the maker fails; each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4A3150

PLAYER_GET = 0x463DD0           # client_player: returns [0x7a6a70]
CRITTER_MAKE = 0x466730         # critter_make
GATE_G = 0x7C025F               # byte gate read before anything else
FLAG_G = 0x7C0260               # set to 1 per iteration
ID_G = 0x7C0261                 # -1 or [unit+0xc]

MAGIC_C1 = 0x6AC690C5
MAGIC_M2 = 0xAAAAAAAB
MASK = 0xFFFFFFFF


def s32(value):
    value &= MASK
    return value - 0x100000000 if value >= 0x80000000 else value


def burst(w0, w1, mutation):
    """Model of the hash update; returns (stored_lo, stored_hi, iteration count)."""
    full = w0 * MAGIC_C1
    low_add = (full & MASK) + w1
    lo = low_add & MASK
    hi = ((full >> 32) + int(low_add > MASK)) & MASK
    q = ((lo * MAGIC_M2) >> 32) >> 1
    n = lo - 3 * q + 2
    if mutation == "loop_one_short":                   # bug: the burst runs one iteration short
        n -= 1
    if mutation == "no_hash_store":                    # bug: the words are never replaced
        lo, hi = w0, w1
    return lo, hi, n


UNIT_ID = 0x12345678            # the id of the unit the hooked maker answers with

MUTATIONS = ("loop_one_short", "type_inverted", "no_hash_store", "keep_prev_id_on_fail")


def run_case(machine, state, gate, w0, w1, ec_in, ed_in, fail_last, mutation):
    machine.mu.mem_write(GATE_G, bytes([gate & 0xFF]))
    player = machine.view("unit", state["buf"])           # the client player is a unit: seed words
    player.seed_low = w0
    player.seed_high = w1
    previous_id = machine.r32(ID_G)                       # the id before the call, for the failure side
    state["calls"].clear()
    _, _, n_real = burst(w0 & MASK, w1 & MASK, None)
    state["control"] = {"fail_last": fail_last and gate != 0, "seen": 0, "target": n_real}

    machine.call(ADDR, ecx=ec_in, edx=ed_in, limit=20_000)   # the function returns nothing
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{ADDR:08x} did not return within the budget")

    problems = []
    bufw = (player.seed_low, player.seed_high)

    if gate == 0:                                      # the whole function must be inert
        if state["calls"]:
            problems.append(f"gate clear but {len(state['calls'])} maker calls")
        if bufw != (w0, w1):
            problems.append("gate clear but player words changed")
        return problems

    want_lo, want_hi, want_n = burst(w0 & MASK, w1 & MASK, mutation)
    if bufw != (want_lo, want_hi):
        problems.append(f"player words ({bufw[0]:#x}, {bufw[1]:#x}) want ({want_lo:#x}, {want_hi:#x})")

    got_calls = state["calls"]
    if len(got_calls) != want_n:
        return [f"{len(got_calls)} maker calls, model wants {want_n}"] + problems

    for i in range(want_n):
        t_model = (1 - (i & 1)) if mutation == "type_inverted" else i & 1
        want_ecx, want_edx = 0x95, (ec_in + t_model) & MASK
        want_stack = ((ed_in + t_model) & MASK, 1)
        got = got_calls[i]
        if got != (want_ecx, want_edx, want_stack):
            problems.append(f"call {i}: got ({got[0]:#x}, {got[1]:#x}, {got[2][0]:#x}/{got[2][1]:#x}) "
                            f"want ({want_ecx:#x}, {want_edx:#x}, {want_stack[0]:#x}/1)")

    flag = machine.r32(FLAG_G) & 0xFF
    if flag != 1:
        problems.append(f"flag byte {flag:#x} want 1")

    ctl = state["control"]
    last_zero = ctl["fail_last"] and ctl["seen"] == n_real
    want_id = UNIT_ID                                  # a successful maker's unit id, set up in Python
    if last_zero:
        want_id = (-1 & MASK) if mutation != "keep_prev_id_on_fail" else previous_id
    got_id = machine.r32(ID_G)
    if got_id != want_id:
        problems.append(f"id {got_id:#x} want {want_id:#x}")
    return problems


def draw_cases(rng, count):
    counter_pool = (0, 1, 0x7FFFFFFF, -0x80000000 & MASK, -1)
    cases = []
    for _ in range(count + 256):
        w0 = rng.choice(counter_pool + (rng.randrange(0, 1 << 32),)) & MASK
        w1 = rng.choice(counter_pool + (rng.randrange(0, 1 << 32),)) & MASK
        gate = (len(cases) if len(cases) < 256         # every gate byte value first
                else rng.choice((1, 1, 1, 2, 0xFF, 0)))
        ec_in = rng.randrange(-5, 6) & MASK
        ed_in = rng.randrange(0, 300)
        fail_last = rng.random() < 0.4
        cases.append((gate, w0, w1, ec_in, ed_in, fail_last))
    return cases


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

    rng = random.Random(args.seed)
    machine = emu.Emu(str(exe))
    state = {"buf": machine.alloc(0x40, zero=True), "unit": machine.alloc(0x20, zero=True),
             "calls": []}
    machine.view("unit", state["unit"]).id = UNIT_ID   # the value a successful maker would store

    def maker(e):
        esp = e.mu.reg_read(UC_X86_REG_ESP)
        ctl = state.get("control", {})
        state["calls"].append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                               (machine.r32(esp + 4), machine.r32(esp + 8))))
        ctl["seen"] = ctl.get("seen", 0) + 1
        if ctl.get("fail_last") and ctl["seen"] == ctl.get("target", 1):
            return 0
        return state["unit"]

    machine.hook(CRITTER_MAKE, maker, 0)               # no stack pops: the pushed words are read via ESP

    def self_player(e):
        return state["buf"]

    machine.hook(PLAYER_GET, self_player, 0)

    saved_gate = machine.r32(GATE_G) & 0xFF
    try:
        cases = draw_cases(rng, args.count)

        for number, case in enumerate(cases):
            problems = run_case(machine, state, *case, None)
            if problems:
                raise SystemExit(f"case {number}: gate={case[0]:#x} w=({case[1]:#x},{case[2]:#x}) "
                                 f"ec={case[3]} ed={case[4]} fail={case[5]}: " + "; ".join(problems))
        print(f"ok: {len(cases)} cases of FUN_004a3150 (spawn_from_player_counter)")

        if args.mutation_check:
            for mutation in MUTATIONS:
                caught = None
                for number, case in enumerate(cases):
                    problems = run_case(machine, state, *case, mutation)
                    if problems:
                        caught = (number, problems[0])
                        break
                if caught is None:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught {mutation}: case {caught[0]} {caught[1]}")
    finally:
        machine.mu.mem_write(GATE_G, bytes([saved_gate]))


if __name__ == "__main__":
    main()