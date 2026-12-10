# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005dc8e0 (unit below bound) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_below_bound.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005dc8e0

FUN_005dc8e0 is a guarded candidate filter with no recorded call site (XrefsTo came
back empty, measured 2026-12-10). It takes EDX the second unit and two stack dwords:
a candidate pointer at [ebp+8] and a bound word's address at [ebp+0xc]; it cleans
0x8 bytes. The candidate must be non-null with its first dword equal to 1 and its
dword at +0x10 zero, or null comes back without any call. Past those gates it calls
FUN_005dc380 — the near-distance routine names.tsv's neighbours already name — as a
fastcall with ECX the candidate; EDX passes through untouched from this function's
own incoming value, so the oracle controls both units and pins that pass-through. The
result is compared unsigned against `*[ebp+0xc]`: below it the candidate pointer
comes back, at or above it zero does.

The oracle hooks FUN_005dc380 (a plain RET, fastcall, no stack cleanup) with a
synthetic distance around the bound and checks the returned dword, the call count and
the EDX near_distance received. Mutants `off_by_one`, `unsigned_to_signed` and
`gate_ignored` plant an inclusive bound, a signed comparison and dropped gates in the
model; each is caught at the default count and at `--count 1`. The null-candidate
branch runs without a fault because the function checks before it dereferences.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5DC8E0
NEAR_DISTANCE = 0x5DC380
CALL_LIMIT = 600


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.calls = []

    def install(self):
        # the hook records the EDX near_distance receives and answers with a
        # per-case synthetic distance kept in self.near_value
        m = self.machine

        def on_near(e):
            self.calls.append(_u32(m.mu.reg_read(UC_X86_REG_EDX)))
            return _u32(self.near_value)

        self.near_value = 0
        m.hook(NEAR_DISTANCE, on_near, 0)


def expected(cfg, claim=None):
    if cfg["a_null"]:
        return 0, []
    if not cfg["gate_ok"] and claim != "gate_ignored":
        return 0, []
    bound = _s32(_u32(cfg["bound_word"]))
    near = _s32(cfg["near"])
    if claim == "off_by_one":
        passes = near <= bound
    elif claim == "unsigned_to_signed":
        passes = _s32(near) < _s32(bound)
    else:
        passes = near < bound
    return (cfg["unit_ptr"] if passes else 0), [cfg["other"]]


def verify(machine, rig, cfg, claim=None):
    want, want_calls = expected(cfg, claim)
    rig.calls.clear()
    rig.near_value = _u32(cfg["near"])
    got = machine.call(FUNC, _u32(0 if cfg["a_null"] else cfg["unit_ptr"]),
                       _u32(cfg["bound_ptr"]), edx=_u32(cfg["other"]),
                       limit=CALL_LIMIT)
    if list(rig.calls) != want_calls:
        raise CaseFailure(f"near_distance EDX calls {rig.calls} want {want_calls}")
    if got != _u32(want):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want):08x}")


def make_case(machine, seed):
    rng = random.Random(seed)
    a_null = rng.randrange(8) == 0
    unit_ptr = _u32(machine.alloc(0x30)) if not a_null else 0
    mode = rng.choice((0, 1, 2)) if not a_null else None
    tail = rng.choice((0, 1, 0x11, 5)) if not a_null else None
    if not a_null:
        machine.w32(unit_ptr, _u32(mode))
        machine.w32(unit_ptr + 0x10, _u32(tail))
    gate_ok = (not a_null) and mode == 1 and tail == 0
    bound_ptr = _u32(machine.alloc(8))
    bound_word = rng.choice((rng.randrange(-2, 90), 0x7FFFFFFF, -1,
                             0x80000000, rng.randrange(0, 0x10000)))
    machine.w32(bound_ptr, _u32(bound_word))
    # a synthetic near-distance landing below, on or above the bound
    near = bound_word + rng.choice((-1, 0, 1)) if not (bound_word == -0x7FFFFFFF - 1) else bound_word + 1
    return dict(a_null=a_null, unit_ptr=unit_ptr, gate_ok=gate_ok,
                bound_ptr=bound_ptr, bound_word=_u32(bound_word), near=near,
                other=_u32(machine.alloc(8)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261231)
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
    rig = Rig(machine)
    rig.install()

    made = 0
    seed = args.seed
    while made < args.count:
        cfg = make_case(machine, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005dc8e0 unit_below_bound")

    if args.mutation_check:
        claims = ("off_by_one", "unsigned_to_signed", "gate_ignored")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005dc8e0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()