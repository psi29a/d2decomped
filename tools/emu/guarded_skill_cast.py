# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005bf170 (guarded skill cast) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python guarded_skill_cast.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005bf170

FUN_005bf170 takes EDX the caster unit and ECX a context pointer, with one stack
argument at [ebp+8] whose +4 word (or −1 when null) is validated through FUN_006335f0.
A zero answer returns at once carrying that zero in EAX. Otherwise FUN_00553540 derives
a target word from the context and the caster; a nonzero target reaches FUN_005fdca0
with ECX the caster, EDX skill 0x2f and the stack triple (1, target, 0), while a zero
target reads two ushorts out of the pointer at caster +0x2c through FUN_00648a10 and
FUN_00648a00 and hands both plus (1, 0) to FUN_005fdd60 in the same fastcall shape. The
skill pair is documented as the cast helpers in skills.md; the trailing rows are not
verified against data tables. XrefsTo for the entry came back empty (measured 2026-12-10).

The return value comes from whichever helper ran last: the invalid-code path returns
the validator's zero, and both dispatch paths pass their callee's EAX through untouched.
The oracle hooks all six callees with their real stack cleanups — note the null-target
path leaves one getter word on the stack so FUN_005fdd60 receives four dwords there —
and checks each tuple plus the returned dword against the model; mutants cover the code
derivation, the validator gate and both dispatch shapes.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5BF170
CODE_GET = 0x6335F0
TARGET_OF = 0x553540
GET_P12 = 0x648A10
GET_P10 = 0x648A00
CAST_TO_TARGET = 0x5FDCA0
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
        self.target_calls = []
        self.g12_calls = []
        self.g10_calls = []
        self.to_target = []
        self.at_spot = []
        self.valid = 1
        self.target_word = 0x4321
        self.w12 = 0x1234
        self.w10 = 0xabc

    def install(self):
        m = self.machine

        def on_code(e):
            self.code_calls.append(_s32(e.arg(0)))
            return _u32(self.valid)

        def on_target(e):
            self.target_calls.append((_u32(e.arg(0)), _u32(e.arg(1))))
            return _u32(self.target_word)

        def on_g12(e):
            self.g12_calls.append(_u32(e.arg(0)))
            return _u32(self.w12) & 0xFFFF

        def on_g10(e):
            self.g10_calls.append(_u32(e.arg(0)))
            return _u32(self.w10) & 0xFFFF

        def on_to_target(e):
            self.to_target.append((_s32(e.arg(0)), _s32(e.arg(1)), _s32(e.arg(2)),
                                   _u32(m.mu.reg_read(UC_X86_REG_EDX)) & 0xFF))
            return 0x11

        def on_at_spot(e):
            self.at_spot.append((_s32(e.arg(0)), _s32(e.arg(1)), _s32(e.arg(2)),
                                 _s32(e.arg(3)),
                                 _u32(m.mu.reg_read(UC_X86_REG_EDX)) & 0xFF))
            return 0x22

        m.hook(CODE_GET, on_code, 1)
        m.hook(TARGET_OF, on_target, 2)
        m.hook(GET_P12, on_g12, 1)
        m.hook(GET_P10, on_g10, 1)
        m.hook(CAST_TO_TARGET, on_to_target, 3)
        m.hook(CAST_AT_SPOT, on_at_spot, 4)


def expected(cfg, claim=None):
    """(code, target, g12, g10, to_target, at_spot, ret); lists of recorded tuples."""
    code = _s32(_u32(cfg["code_w0" if claim == "code_from_word0" else "code"])) \
        if not cfg["a_null"] else -1
    out_code = [code]
    ctx, unit = _u32(cfg["ctx"]), _u32(cfg["unit"])
    if not cfg["valid"] and claim != "validator_gate_open":
        return out_code, [], [], [], [], [], 0
    target_calls = [(ctx, unit)]
    # `validator_gate_open` keeps going even when the validator said no; it is
    # only exercised on cases where the real run stopped at zero.
    if cfg["valid"] or claim == "validator_gate_open":
        if _u32(cfg["target_word"]):
            tt = [(1, _s32(_u32(cfg["target_word"])), 0, SKILL_ID)]
            if claim == "skill_id_wrong":
                tt = [(1, _s32(_u32(cfg["target_word"])), 0, SKILL_ID + 1)]
            return out_code, target_calls, [], [], tt, [], 0x11
        ptr = _u32(cfg["ptr"])
        w12, w10 = _u32(cfg["w12"]) & 0xFFFF, _u32(cfg["w10"]) & 0xFFFF
        if claim == "spot_getter_swapped":
            w12, w10 = w10, w12
        at = [(1, w10, w12, 0, SKILL_ID)]
        return out_code, target_calls, [ptr], [ptr], [], at, 0x22
    return out_code, [], [], [], [], [], 0


def verify(machine, rig, cfg, claim=None):
    want = expected(cfg, claim)
    for lst in (rig.code_calls, rig.target_calls, rig.g12_calls, rig.g10_calls,
                rig.to_target, rig.at_spot):
        lst.clear()
    rig.valid = 1 if cfg["valid"] else 0
    rig.target_word = _u32(cfg["target_word"])
    rig.w12, rig.w10 = _u32(cfg["w12"]), _u32(cfg["w10"])
    got = machine.call(FUNC, _u32(cfg["a_ptr"] if not cfg["a_null"] else 0),
                       0, 0, 0, 0, ecx=_u32(cfg["ctx"]), edx=_u32(cfg["unit"]),
                       limit=CALL_LIMIT)
    checks = (("code", rig.code_calls, want[0]), ("target", rig.target_calls, want[1]),
              ("g12", rig.g12_calls, want[2]), ("g10", rig.g10_calls, want[3]),
              ("to_target", rig.to_target, want[4]), ("at_spot", rig.at_spot, want[5]))
    for name, got_l, want_l in checks:
        if list(got_l) != list(want_l):
            raise CaseFailure(f"{name} calls {list(got_l)} want {list(want_l)}")
    if got != _u32(want[6]):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want[6]):08x}")


def make_case(machine, seed):
    rng = random.Random(seed)
    a_ptr = _u32(machine.alloc(16))
    machine.w32(a_ptr, _u32(rng.randrange(-50, 90)))
    machine.w32(a_ptr + 4, _u32(rng.randrange(-50, 90)))
    code = _s32(_u32(machine.r32(a_ptr + 4)))
    ctx = _u32(machine.alloc(8))
    unit = _u32(machine.alloc(0x30))
    ptr = _u32(machine.alloc(8))
    machine.w32(unit + 0x2C, ptr)
    return dict(a_ptr=a_ptr, a_null=(rng.randrange(8) == 0), code=code,
                code_w0=_s32(_u32(machine.r32(a_ptr))), ctx=ctx,
                unit=unit, ptr=ptr, valid=rng.randrange(4) != 0,
                target_word=_u32(rng.choice([rng.randrange(1, 1 << 31), 0])),
                w12=rng.randrange(0, 0x10000), w10=rng.randrange(0, 0x10000))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261227)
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
    print(f"ok: {made} cases for FUN_005bf170 guarded_skill_cast")

    if args.mutation_check:
        claims = ("code_from_word0", "validator_gate_open", "spot_getter_swapped",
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
            print(f"caught FUN_005bf170.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()