# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00423540 (sbig_append_word) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sbig_append_word.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00423540

FUN_00423540 appends one word to the small-big number the caller holds in ESI
(sbig_from_unsigned passes its dst, then this). The struct words are L at +0,
used at +4, data pointer D at +8, grow step S at +0xc and count N at +0x10;
one stack word W arrives at [EBP+8] and the function returns void with RET 4.

It runs three blocks. Block A: when N >= used it builds X = N + 1, and if X > L
it takes the step (S, or sbig_grow_step's result when S is zero — that call also
caches 0x40 into +0xc above the threshold), rounds X up to a multiple of the
step and calls sbig_resize with it; then it clears (N − used)*4 + 4 bytes from
D + used*4 and stores X into used. Store: D[N] = W. Block B: when N + 1 exceeds
both used and L it grows again the same way, and in either case writes N + 1
back to used. Block B's grow branch cannot fire on non-wrapping counts (used
already equals or exceeds N + 1 after block A), so the cases exercise its
comparison only; the oracle records the events and checks the final struct words
and buffer bytes against the model either way.

Every callee is hooked: sbig_grow_step computes the real reading in its handler
(highest power of two not above a value below 0x40, else 0x40 with +0xc set),
sbig_resize records the requested size without touching memory, and zero_mem
records dest/size and performs the real clearing so the final buffer check is
independent of the event list. Fixed cases cover the skip path, both grow-free
zero fills, a rounded resize and a cached step; --mutation-check plants one
defect at a time and every mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x423540
M32 = 0xFFFFFFFF
BUF_WORDS = 96                     # the data region; every case stays far inside
THRESHOLD = 0x40                   # sbig_grow_step's cache cutoff


class CaseFailure(Exception):
    pass


def grow_step_model(obj, x):
    """The reading of FUN_004210a0: writes 0x40 into +0xc above the threshold."""
    if x < THRESHOLD:
        q = (x - 1) & x
        while q:
            x = q
            q = (x - 1) & x
        return 1 if x == 0 else x
    obj["machine"].w32(obj["struct"] + 0xC, THRESHOLD)
    return THRESHOLD


class Rig:
    """Hooks the three callees; records events, grows and clears for real."""

    def __init__(self):
        self.case = {}
        self.events = []

    def hook_up(self, machine):
        machine.hook(0x4210A0, self.grow_step, 1)
        machine.hook(0x4216E0, self.resize, 1)
        machine.hook(0x41D300, self.zero_mem, 2)

    def grow_step(self, machine):
        x = machine.arg(0)
        result = grow_step_model(self.case, x)
        self.events.append(("grow_step", x, result))
        return result

    def resize(self, machine):
        self.events.append(("resize", machine.arg(0)))
        return 0

    def zero_mem(self, machine):
        dest = machine.arg(0)
        size = machine.arg(1)
        if size:
            machine.mu.mem_write(dest, bytes(size))
        self.events.append(("zero", dest, size))
        return 0


def simulate(case, mutation=None):
    """Expected (events, final {L, used, S, N}, final buffer) from the inputs."""
    fields = {"L": case["l"], "used": case["m"], "S": case["s"], "N": case["n"]}
    events = []
    buffer = list(case["buffer"])

    n, m, l, s = case["n"], case["m"], case["l"], case["s"]

    if n >= m:
        x = (n + 1) & M32
        grown = False
        if x > l:
            step = s
            if step == 0:
                grow_arg = case["n"] if mutation == "grow_step_arg_is_count" else x
                result = grow_step_model(case, grow_arg)
                events.append(("grow_step", grow_arg, result))
                step = result
                if grow_arg >= THRESHOLD:       # the real call caches above 0x40 only
                    fields["S"] = result
            r = x % step
            if mutation == "align_never_round":
                t = x
            else:
                t = x if r == 0 else (step - r + x) & M32
            events.append(("resize", t))
            grown = True
        if not (grown and mutation == "skip_zero_when_grown"):
            dest = case["data"] + m * 4
            size = ((n - m) * 4 + 4) & M32
            if mutation == "zero_size_no_plus4":
                size = ((n - m) * 4) & M32
            for rel in range(m, m + size // 4):
                buffer[rel] = 0
            events.append(("zero", dest, size))
        fields["used"] = x

    write_index = n + (1 if mutation == "store_index_off_by_one" else 0)
    buffer[write_index] = case["w"] & M32

    x2 = (n + 1) & M32
    condition_b = fields["used"] < x2 and l < x2
    if mutation == "block_b_or_condition":
        condition_b = fields["used"] < x2 or l < x2
    if condition_b:
        step = s
        if step == 0:
            result = grow_step_model(case, x2)
            events.append(("grow_step", x2, result))
            step = result
            if x2 >= THRESHOLD:
                fields["S"] = result
        r = x2 % step
        t = x2 if r == 0 else (step - r + x2) & M32
        events.append(("resize", t))

    if mutation != "final_used_write_skipped":
        fields["used"] = x2
    return events, fields, buffer


def run_case(machine, rig, case, mutation=None):
    layout(machine, case)        # every run starts from the documented state
    rig.case = case
    want_events, want_fields, want_buffer = simulate(case, mutation)

    rig.events.clear()
    machine.call(ADDR, case["w"], regs={"esi": case["struct"]}, limit=10_000)

    if rig.events != want_events:
        raise CaseFailure(f"events {rig.events}, want {want_events}")

    got = {"L": machine.r32(case["struct"]),
           "used": machine.r32(case["struct"] + 4),
           "S": machine.r32(case["struct"] + 12),
           "N": machine.r32(case["struct"] + 16)}
    for name in ("L", "used", "S", "N"):
        if got[name] != want_fields[name]:
            raise CaseFailure(f"field {name} = {got[name]:#x}, want {want_fields[name]:#x}")

    got_buffer = [machine.r32(case["data"] + i * 4) for i in range(BUF_WORDS)]
    if got_buffer != want_buffer:
        for i, (g, w) in enumerate(zip(got_buffer, want_buffer, strict=True)):
            if g != w:
                raise CaseFailure(f"buffer word {i} = {g:#x}, want {w:#x}")


FIXED_SPECS = [
    # (n, m, l, s)
    (3, 3, 7, 2),      # block A fills the last word without growing
    (5, 3, 8, 2),      # N > used, X under L: zero fill of two words plus four
    (5, 3, 4, 4),      # X over L, step 4 rounds up to 8
    (5, 3, 4, 0),      # step zero: grow_step returns 4 for the count 6... arg is 6
    (1, 5, 1, 8),      # N < used skip path; block B then rewrites used to 2
    (0, 0, 2, 3),      # empty vector: a four-byte clear at the base
]


def make_case(machine, n, m, l, s):
    """One self-contained case: struct and data region, laid out per the code."""
    base = machine.alloc(0x1200, zero=True)
    return {"struct": base, "data": base + 0x1000, "n": n, "m": m, "l": l,
            "s": s, "w": 0x1234ABCD, "machine": machine,
            "buffer": [(i * 2654435761) & M32 for i in range(BUF_WORDS)]}


def random_case(machine, rng):
    base = machine.alloc(0x1200, zero=True)
    l = rng.choice([rng.randrange(4), rng.randrange(1 << 8), M32 - rng.randrange(3)])
    return {"struct": base, "data": base + 0x1000,
            "n": rng.randrange(10), "m": rng.randrange(10),
            "l": l, "s": rng.choice([0] + [rng.randrange(1, 9)]),
            "w": rng.randrange(M32), "machine": machine,
            "buffer": [(i * 2654435761) & M32 for i in range(BUF_WORDS)]}


MUTATIONS = [
    "store_index_off_by_one",     # the word lands at N+1 instead of N
    "zero_size_no_plus4",         # clear (N-used)*4 bytes, not +4 more
    "align_never_round",          # resize to X even when the step divides it
    "grow_step_arg_is_count",     # grow_step asked for N instead of N+1
    "skip_zero_when_grown",       # grown path skips the clear entirely
    "block_b_or_condition",       # block B grows on either bound instead of both
    "final_used_write_skipped",   # block B never writes used back
]


def layout(machine, case):
    """Put the struct words and the initial data pattern into emulated memory."""
    machine.w32(case["struct"], case["l"])
    machine.w32(case["struct"] + 4, case["m"])
    machine.w32(case["struct"] + 8, case["data"])   # buffer pointer at +0x8...
    machine.w32(case["struct"] + 12, case["s"])     # ...and the step at +0xc
    machine.w32(case["struct"] + 16, case["n"])
    for i, word in enumerate(case["buffer"]):
        machine.w32(case["data"] + i * 4, word)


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
    rig = Rig()
    rig.hook_up(machine)

    cases = [make_case(machine, n, m, l, s) for (n, m, l, s) in FIXED_SPECS]
    rng = random.Random(args.seed)
    n_random = max(0, args.count - len(cases))
    cases += [random_case(machine, rng) for _ in range(n_random)]
    for case in cases:
        layout(machine, case)

    failures = 0
    for index, case in enumerate(cases):
        try:
            run_case(machine, rig, case)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} (n={case['n']} m={case['m']} l={case['l']:#x} "
                  f"s={case['s']}): FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(cases)} cases failed")
    print(f"{len(cases)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, case in enumerate(cases):
                try:
                    run_case(machine, rig, case, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(FIXED_SPECS):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()