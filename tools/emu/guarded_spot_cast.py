# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005bf1f0 (guarded spot cast) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python guarded_spot_cast.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005bf1f0

FUN_005bf1f0 is the direct twin of FUN_005bf170's no-target branch. It takes EDX the
caster and one meaningful stack argument at [ebp+8] whose +4 word (−1 when null) goes
through FUN_006335f0, which it already met in the T273 oracle; a zero answer returns at
once carrying that zero. On a pass it zero-extends the low words of the dwords at
[ebp+0x10] and [ebp+0x14], pushes them with (1, 0) on the stack next to skill 0x2f in
EDX and calls FUN_005fdd60 — the spot-cast half of skills.md's phase-6 pair — whose EAX
rides out untouched. Both callees were traced through this entry before it (the TODO
counts one untraced; guarded-skill-cast.md covers both shapes), and XrefsTo for the
entry itself came back empty (measured 2026-12-10).

The oracle hooks both callees with their real stack cleanups (1 and 4 dwords) and checks
each tuple plus the returned dword against the model; mutants cover the code word, the
validator gate, an axis swap of the two coordinates and the skill id.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5BF1F0
CODE_GET = 0x6335F0
CAST_AT_SPOT = 0x5FDD60
SKILL_ID = 0x2F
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
        self.code_calls = []
        self.at_spot = []
        self.valid = 1

    def install(self):
        m = self.machine

        def on_code(e):
            self.code_calls.append(_s32(e.arg(0)))
            return _u32(self.valid)

        def on_at_spot(e):
            edx = _u32(m.mu.reg_read(UC_X86_REG_EDX)) & 0xFF
            self.at_spot.append((_s32(e.arg(0)), _s32(e.arg(1)), _s32(e.arg(2)),
                                 _s32(e.arg(3)), edx))
            return 0x22

        m.hook(CODE_GET, on_code, 1)
        m.hook(CAST_AT_SPOT, on_at_spot, 4)


def expected(cfg, claim=None):
    code = _s32(_u32(cfg["code_w0" if claim == "code_from_word0" else "code"])) \
        if not cfg["a_null"] else -1
    if not cfg["valid"] and claim != "validator_gate_open":
        return [code], [], 0
    x, y = _s32(_u32(cfg["x"])), _s32(_u32(cfg["y"]))
    if claim == "axis_swap":
        x, y = y, x
    skill = SKILL_ID + 1 if claim == "skill_id_wrong" else SKILL_ID
    return [code], [(1, x, y, 0, skill)], 0x22


def verify(machine, rig, cfg, claim=None):
    want_code, want_at, want_ret = expected(cfg, claim)
    rig.code_calls.clear()
    rig.at_spot.clear()
    rig.valid = 1 if cfg["valid"] else 0
    got = machine.call(FUNC, _u32(cfg["a_ptr"] if not cfg["a_null"] else 0), 0,
                       _u32(cfg["x"]), _u32(cfg["y"]), 0,
                       edx=_u32(cfg["caster"]), limit=CALL_LIMIT)
    if list(rig.code_calls) != want_code:
        raise CaseFailure(f"code calls {list(rig.code_calls)} want {want_code}")
    if list(rig.at_spot) != want_at:
        raise CaseFailure(f"at_spot calls {list(rig.at_spot)} want {want_at}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


def make_case(machine, seed):
    rng = random.Random(seed)
    a_ptr = _u32(machine.alloc(16))
    machine.w32(a_ptr, _u32(rng.randrange(-50, 90)))
    machine.w32(a_ptr + 4, _u32(rng.randrange(-50, 90)))
    code = _s32(_u32(machine.r32(a_ptr + 4)))
    return dict(a_ptr=a_ptr, a_null=(rng.randrange(8) == 0), code=code,
                code_w0=_s32(_u32(machine.r32(a_ptr))),
                x=rng.randrange(0, 0x10000), y=rng.randrange(0, 0x10000),
                caster=_u32(machine.alloc(8)), valid=rng.randrange(4) != 0)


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
    print(f"ok: {made} cases for FUN_005bf1f0 guarded_spot_cast")

    if args.mutation_check:
        claims = ("code_from_word0", "validator_gate_open", "axis_swap",
                  "skill_id_wrong")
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
            print(f"caught FUN_005bf1f0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()