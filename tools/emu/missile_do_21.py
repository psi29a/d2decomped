# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005af590 (missile do 21) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_do_21.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005af590

FUN_005af590 is table slot 21 of the pSrvDoFunc base 0x73c768 (data ref at
0x73c7bc). It takes ECX and EDX only - EBX keeps the incoming ECX, ESI the holder in
EDX. The inlined control-block lookup (0x744304, base +0xb64, limit +0xb6c, stride
0x1a4) bails with 2 and no calls on a null holder, a negative handle, one at or past
the limit, or a computed row of zero.

The main path reads the row's skill word at [+0x18] sign-extended; a zero skill skips
to the tail. It then calls d2d_path_flag_8(holder[+0x2c]); a zero flag also skips to
the tail. On the full path it takes two holder reads (FUN_0045ae20 and FUN_0045adf0,
fastcall with ECX the holder), the row's level from FUN_0064a210(holder) and its
skill from FUN_0064a280(holder), looks the owner up with FUN_00552fd0 (ECX the saved
param, EDX the holder, no stack slots), then calls FUN_0056ede0 with ECX the saved
param and EDX the owner while five staged dwords - the skill result, the level
result, the row's skill word, the second read and the first read, lowest address
first - sit as its cdecl arguments. A tail jmp into FUN_005af540 (missile do 20)
with the same registers then answers for the function. The five-arg count is forced
by stack balance: eight dwords get pushed on the main path and every other callee
pops one or none, so FUN_0056ede0's cleanup has to consume the remaining five for
the tail jmp to land back at the caller's return address.

The oracle installs a synthetic control block, hooks each callee and checks every
tuple plus the return against the model below; mutants cover the skill gate, the path
flag gate, the staged order and the register pairs.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5AF590
PATH_FLAG_8 = 0x6505C0
READ_A = 0x45AE20
READ_B = 0x45ADF0
LEVEL_GET = 0x64A210
SKILL_GET = 0x64A280
OWNER_LOOKUP = 0x552FD0
APPLY = 0x56EDE0
TAIL_STEP = 0x5AF540
CTRL_BASE = 0x744304
ROW_STRIDE = 0x1A4
CALL_LIMIT = 1000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def _i16(v):
    v &= 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.pf_calls = []
        self.level_calls = []
        self.skill_calls = []
        self.owner_calls = []
        self.apply_calls = []
        self.apply_regs = []
        self.reads_a = []
        self.reads_b = []
        self.tail_calls = []
        self.pf = 1
        self.level = 11
        self.skill = 7
        self.read_a = 0x30
        self.read_b = -0x20
        self.owner = 0x400
        self.tail_answer = 1

    def install(self):
        m = self.machine

        def on_path_flag(e):
            self.pf_calls.append(_u32(e.arg(0)))
            return _s32(self.pf) & 0xFFFFFFFF

        def on_level(e):
            self.level_calls.append(_u32(e.arg(0)))
            return _s32(self.level) & 0xFFFFFFFF

        def on_skill(e):
            self.skill_calls.append(_u32(e.arg(0)))
            return _s32(self.skill) & 0xFFFFFFFF

        def on_owner(e):
            self.owner_calls.append((_u32(m.mu.reg_read(UC_X86_REG_ECX)),
                                     _u32(m.mu.reg_read(UC_X86_REG_EDX))))
            return _s32(self.owner) & 0xFFFFFFFF

        def on_apply(e):
            self.apply_calls.append(tuple(_s32(e.arg(i)) for i in range(5)))
            self.apply_regs.append((_u32(m.mu.reg_read(UC_X86_REG_ECX)),
                                    _u32(m.mu.reg_read(UC_X86_REG_EDX))))
            return 9

        def on_tail(e):
            self.tail_calls.append((_u32(m.mu.reg_read(UC_X86_REG_ECX)),
                                    _u32(m.mu.reg_read(UC_X86_REG_EDX))))
            return _s32(self.tail_answer) & 0xFFFFFFFF

        def on_read_a(e):
            self.reads_a.append(_u32(m.mu.reg_read(UC_X86_REG_ECX)))
            return _s32(self.read_a) & 0xFFFFFFFF

        def on_read_b(e):
            self.reads_b.append(_u32(m.mu.reg_read(UC_X86_REG_ECX)))
            return _s32(self.read_b) & 0xFFFFFFFF

        m.hook(PATH_FLAG_8, on_path_flag, 1)
        m.hook(READ_A, on_read_a, 0)
        m.hook(READ_B, on_read_b, 0)
        m.hook(LEVEL_GET, on_level, 1)
        m.hook(SKILL_GET, on_skill, 1)
        m.hook(OWNER_LOOKUP, on_owner, 0)
        m.hook(APPLY, on_apply, 5)
        m.hook(TAIL_STEP, on_tail, 0)

    def run(self, param1, holder):
        for lst in (self.pf_calls, self.level_calls, self.skill_calls, self.owner_calls,
                    self.apply_calls, self.apply_regs, self.reads_a, self.reads_b,
                    self.tail_calls):
            lst.clear()
        return _u32(self.machine.call(FUNC, ecx=param1, edx=holder, limit=CALL_LIMIT))


def setup(machine):
    ctrl = machine.alloc(0xC00)
    rows = machine.alloc(ROW_STRIDE * 16)
    machine.w32(CTRL_BASE, ctrl)
    machine.w32(ctrl + 0xB64, rows)
    machine.w32(ctrl + 0xB6C, 8)
    return ctrl, rows


def write_skill(machine, rows, handle, w):
    off = handle * ROW_STRIDE
    machine.mu.mem_write(rows + off + 0x18, struct.pack("<H", _i16(w) & 0xFFFF))


def expected(cfg, claim=None):
    """All call tuples plus the returned dword."""
    param1, holder = cfg["param1"], cfg["holder"]

    if not cfg["row_ok"]:
        return [], [], [], [], [], [], [], [], [], 2
    if cfg["w"] == 0 and claim != "zero_skill_gate_ignored":
        return [], [], [], [], [], [], [], [], [(param1, holder)], _u32(cfg["tail_answer"])
    if cfg["pf"] == 0 and claim != "path_flag_zero_proceeds":
        return ([cfg["h2c"]], [], [], [], [], [], [], [], [(param1, holder)],
                _u32(cfg["tail_answer"]))

    level = _s32(_u32(cfg["level"]))
    w = _s32(_u32(cfg["w"]))
    read_a = _s32(_u32(cfg["read_a"]))
    read_b = _s32(_u32(cfg["read_b"]))
    skill_get = _s32(_u32(cfg["skill"]))
    if claim == "staged_order_swapped":
        apply_tuple = (level, skill_get, w, read_b, read_a)
    elif claim == "apply_reads_swapped":
        apply_tuple = (skill_get, level, w, read_a, read_b)
    else:
        apply_tuple = (skill_get, level, w, read_b, read_a)
    owner_pair = ((holder, param1) if claim == "owner_lookup_regs_swapped"
                  else (param1, holder))
    tail_pair = ((holder, param1) if claim == "tail_registers_swapped"
                 else (param1, holder))
    return ([cfg["h2c"]], [holder], [holder], [owner_pair], [apply_tuple],
            [(param1, cfg["owner"] & 0xFFFFFFFF)], [holder], [holder], [tail_pair],
            _u32(cfg["tail_answer"]))


def verify(machine, rig, cfg, claim=None):
    (want_pf, want_level, want_skill, want_owner, want_apply, want_apply_regs,
     want_reads_a, want_reads_b, want_tail, want_ret) = expected(cfg, claim)
    rig.pf = cfg["pf"]
    rig.level = cfg["level"]
    rig.skill = cfg["skill"]
    rig.read_a = cfg["read_a"]
    rig.read_b = cfg["read_b"]
    rig.owner = cfg["owner"]
    rig.tail_answer = cfg["tail_answer"]
    got = rig.run(cfg["param1"], cfg["holder"])
    checks = (("pf", rig.pf_calls, want_pf), ("level", rig.level_calls, want_level),
              ("skill", rig.skill_calls, want_skill), ("owner", rig.owner_calls, want_owner),
              ("apply", rig.apply_calls, want_apply),
              ("apply_regs", rig.apply_regs, want_apply_regs),
              ("reads_a", rig.reads_a, want_reads_a), ("reads_b", rig.reads_b, want_reads_b),
              ("tail", rig.tail_calls, want_tail))
    for name, got_l, want_l in checks:
        if list(got_l) != want_l:
            raise CaseFailure(f"{name} calls {got_l} want {want_l}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


def make_case(machine, rows, seed):
    rng = random.Random(seed)
    handle = rng.choice([rng.randrange(0, 8), -1, 8, rng.randrange(8, 16)])
    row_ok = 0 <= handle < 8
    param1 = machine.alloc(8)
    holder = machine.alloc(8)
    h2c = _u32(machine.alloc(4))
    w = rng.choice([rng.randrange(-500, 500), 0, -1, 0x7FFF])
    machine.w32(holder + 4, _u32(handle))
    machine.w32(holder + 0x2C, h2c)
    if row_ok:
        write_skill(machine, rows, handle, w)
    return dict(param1=param1, holder=holder, handle=handle, row_ok=row_ok, h2c=h2c,
                w=w, pf=rng.choice([0, rng.randrange(1, 0xFFFF)]),
                level=rng.randrange(-30, 40), skill=rng.randrange(-30, 40),
                read_a=rng.randrange(-64, 64), read_b=rng.randrange(-64, 64),
                owner=rng.randrange(-8, 9), tail_answer=rng.randrange(-2, 5))


def force_chain(cfg):
    """Guarantee a full main-chain path and re-sync memory for probe overrides."""
    cfg["row_ok"] = True
    if not (0 <= cfg["handle"] < 8):
        cfg["handle"] = 3
    cfg["w"] = 3
    cfg["pf"] = 1


def apply_case(machine, rows, cfg):
    """Push every mutable field of cfg into memory."""
    machine.w32(cfg["holder"] + 4, _u32(cfg["handle"]))
    if 0 <= cfg["handle"] < 8:
        write_skill(machine, rows, cfg["handle"], cfg["w"])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261212)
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
    ctrl, rows = setup(machine)

    made = 0
    seed = args.seed
    while made < args.count:
        cfg = make_case(machine, rows, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (handle={cfg['handle']}, "
                             f"row_ok={cfg['row_ok']}, w={cfg['w']}, pf={cfg['pf']}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005af590 missile_do_21")

    if args.mutation_check:
        claims = ("zero_skill_gate_ignored", "path_flag_zero_proceeds",
                  "staged_order_swapped", "apply_reads_swapped",
                  "owner_lookup_regs_swapped", "tail_registers_swapped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, rows, args.seed + 9000 + probe)
                if claim == "zero_skill_gate_ignored":
                    force_chain(cfg)
                    cfg["w"] = 0
                elif claim == "path_flag_zero_proceeds":
                    force_chain(cfg)
                    cfg["pf"] = 0
                elif claim in ("staged_order_swapped", "apply_reads_swapped"):
                    force_chain(cfg)
                    cfg["level"], cfg["skill"] = -2, 5
                    cfg["read_a"], cfg["read_b"] = 4, 6
                elif claim in ("owner_lookup_regs_swapped", "tail_registers_swapped"):
                    force_chain(cfg)
                apply_case(machine, rows, cfg)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005af590.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()