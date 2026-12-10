# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005dca20 (unit align candidate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_align_candidate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005dca20

FUN_005dca20 gates a candidate unit and then answers an alignment-relation question
about it. The unit arrives in ESI, not on the stack; two stack dwords at [ebp+8] and
[ebp+0xc] (it cleans 0x8 bytes) become the ECX and EDX of the second callee. XrefsTo
for the entry came back empty (measured 2026-12-10), matching the TODO's zero-callers
note. It gates on four things in order: a null unit, then the signed first dword at
[ESI] which must be 0 or 1, then FUN_005541b0 (the death test combat.md and
tools/emu/blood_golem.py hook: nonzero when not alive), then bit 2 of the dword at
[ESI+0xc4]. Past the gates it calls FUN_00554200 — the alignment relation
area_damage_walk.py names, hooked elsewhere with a one-dword stack cleanup — with
ECX and EDX from the frame args and the unit pushed as its stack parameter; that
callee's EAX rides out untouched.

The oracle hooks both callees (a plain-RET death test at nstack 0, the alignment
relation at nstack 1) with synthetic answers around each gate, records the calls and
the arguments FUN_00554200 receives, and checks the returned dword. Mutants
`mode_range_wide`, `dead_check_open`, `flag_bit_wrong` and `align_args_swapped` are
each caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5DCA20
DEATH_TEST = 0x5541B0
ALIGN = 0x554200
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
        self.death_calls = []
        self.align_calls = []
        self.dead = 0
        self.align_ret = 1

    def install(self):
        m = self.machine

        def on_death(e):                          # ECX the unit (T277 moves ESI into it)
            self.death_calls.append(_u32(m.mu.reg_read(UC_X86_REG_ECX)))
            return _u32(self.dead)

        def on_align(e):                          # the pushed unit is its stack arg
            self.align_calls.append((_u32(e.arg(0)), _u32(m.mu.reg_read(UC_X86_REG_EDX))))
            return _u32(self.align_ret)

        m.hook(DEATH_TEST, on_death, 0)
        m.hook(ALIGN, on_align, 1)


def expected(cfg, claim=None):
    unit = cfg["unit"]
    mode = _s32(_u32(cfg["mode"]))
    flag_word = _u32(cfg["flag_word"])
    if not unit or (claim != "mode_range_wide" and not 0 <= mode <= 1):
        return [], [], 0
    if cfg["dead"] and claim != "dead_check_open":
        return [unit], [], 0
    bit = 3 if claim == "flag_bit_wrong" else 2
    if not (flag_word >> bit) & 1:
        return [unit], [], 0
    calls = [(unit, _u32(cfg["arg1"]))]
    if claim == "align_args_swapped":
        calls = [(_u32(cfg["arg1"]), unit)]
    return [unit], calls, _s32(cfg["align_ret"])


def verify(machine, rig, cfg, claim=None):
    want_death, want_align, want_ret = expected(cfg, claim)
    rig.death_calls.clear()
    rig.align_calls.clear()
    rig.dead = 1 if cfg["dead"] else 0
    rig.align_ret = _s32(cfg["align_ret"])
    got = machine.call(FUNC, _u32(cfg["arg0"]), _u32(cfg["arg1"]),
                       regs={"ESI": _u32(cfg["unit"]) if cfg["unit"] else 0},
                       limit=CALL_LIMIT)
    if list(rig.death_calls) != want_death:
        raise CaseFailure(f"death test calls {rig.death_calls} want {want_death}")
    if list(rig.align_calls) != want_align:
        raise CaseFailure(f"align calls {rig.align_calls} want {want_align}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


def make_case(machine, seed):
    rng = random.Random(seed)
    unit_ptr = _u32(machine.alloc(0xD0)) if rng.randrange(8) else 0
    mode = rng.choice((0, 1, 2, -1, 7))
    flag_word = rng.randrange(0, 0x10000)
    if unit_ptr:
        machine.w32(unit_ptr, _u32(mode))
        machine.w32(unit_ptr + 0xC4, flag_word)
    return dict(unit=unit_ptr, mode=mode, flag_word=flag_word,
                dead=rng.randrange(2) == 0, align_ret=rng.choice((-1, 0, 1, 5)),
                arg0=_u32(machine.alloc(8)), arg1=_u32(machine.alloc(8)))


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
    print(f"ok: {made} cases for FUN_005dca20 unit_align_candidate")

    if args.mutation_check:
        claims = ("mode_range_wide", "dead_check_open", "flag_bit_wrong", "align_args_swapped")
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
            print(f"caught FUN_005dca20.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()