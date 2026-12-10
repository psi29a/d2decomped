# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b14e0 (record counter, unit rng pair and byte thresholds) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_rng_threshold_step.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005b14e0

FUN_005b14e0 is a cdecl function with one stack argument (the record A), EDX a pointer
to the unit whose +0x20/+0x24 words hold the game's 64-bit rng pair (the LCG multiplier
0x6ac690c5 documented in act1-end.md) and ECX stashed for the later callees. It is
entered ret 4; the returned dword is whatever its final callee left in EAX.

The entry reads v8 = A[+8] and x = A[+0x14] (signed), stores v8 over the argument slot
and calls FUN_005dd2b0 with ECX the unit - a predicate that reads no arguments (its
body just tests FUN_005734e0() against 3 and 0x13). When that answer is non-zero, or x
< 4 signed, the reset branch runs: FUN_005b0e00(A[+0], 0) with ECX the stashed value
and EDX the unit, then FUN_005de080(10) the same way.

Otherwise, when x > 10 signed and A[+0]'s +0x14 word is zero, that word becomes 1 and
FUN_005df530(v8, 0xc) runs with the stashed ECX and EDX the unit. The remaining path
advances the rng pair as u = lo*0x6ac690c5 + hi (a 64-bit product plus add), stored
back into +0x20/+0x24; when u's low byte is under 0x4d it calls FUN_005de200(4) and
returns. Otherwise a second multiply runs on the fresh halves, the pair stores again,
A[+0]'s +0x14 word clears when that low byte is under 0x1a, and FUN_005de080(10)
finishes in both sub-cases.

The oracle hooks all five callees, checks every tuple with the register inputs, reads
back the words the function writes itself (the rng pair and the flag), and compares
the returned dword against a model; mutants cover both control edges, both threshold
comparisons, the flag clear and the argument tuples.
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
FUNC = 0x5B14E0
PREDICATE = 0x5DD2B0
RESET_ONE = 0x5B0E00
FINALIZE = 0x5DE080
SIDE_FX = 0x5DE200
FLAG_SETTER = 0x5DF530
MAGIC = 0x6AC690C5
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 600


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & MASK32


def _s32(v):
    v &= MASK32
    return v - 0x100000000 if v >= 0x80000000 else v


def model_states(lo, hi):
    """(rng words after the run, second block ran?, flag cleared?)."""
    u = (lo * MAGIC + hi) & ((1 << 64) - 1)
    lo_a = u & MASK32
    hi_a = (u >> 32) & MASK32
    if lo_a & 0xFF < 0x4D:
        return lo_a, hi_a, False, None
    u2 = (lo_a * MAGIC + hi_a) & ((1 << 64) - 1)
    return u2 & MASK32, (u2 >> 32) & MASK32, True, (u2 & 0xFF) < 0x1A


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.predicate_ecx = []
        self.reset_calls = []
        self.finalize_calls = []
        self.side_fx_calls = []
        self.flag_setter_calls = []
        self.rng_lo = 0
        self.rng_hi = 0
        self.predicate = 1
        self.reset_ret = 3
        self.finalize_ret = 5
        self.side_fx_ret = 7
        self.flag_setter_ret = 2

    def install(self):
        m = self.machine

        def on_predicate(e):
            self.predicate_ecx.append(_u32(m.mu.reg_read(UC_X86_REG_ECX)))
            return _s32(self.predicate) & MASK32

        def regs(e):
            return (_u32(m.mu.reg_read(UC_X86_REG_ECX)),
                    _u32(m.mu.reg_read(UC_X86_REG_EDX)))

        def on_reset(e):
            self.reset_calls.append((_u32(e.arg(0)), _s32(e.arg(1))) + regs(e))
            return _s32(self.reset_ret) & MASK32

        def on_finalize(e):
            self.finalize_calls.append((_s32(e.arg(0)),) + regs(e))
            return _s32(self.finalize_ret) & MASK32

        def on_side_fx(e):
            self.side_fx_calls.append((_s32(e.arg(0)),) + regs(e))
            return _s32(self.side_fx_ret) & MASK32

        def on_flag_setter(e):
            self.flag_setter_calls.append((_u32(e.arg(0)), _s32(e.arg(1))) + regs(e))
            return _s32(self.flag_setter_ret) & MASK32

        m.hook(PREDICATE, on_predicate, 0)
        m.hook(RESET_ONE, on_reset, 2)
        m.hook(FINALIZE, on_finalize, 1)
        m.hook(SIDE_FX, on_side_fx, 1)
        m.hook(FLAG_SETTER, on_flag_setter, 2)

    def run(self, record, unit, saved_ecx):
        for lst in (self.predicate_ecx, self.reset_calls, self.finalize_calls,
                    self.side_fx_calls, self.flag_setter_calls):
            lst.clear()
        return _u32(self.machine.call(FUNC, record, ecx=saved_ecx, edx=unit,
                                      limit=CALL_LIMIT))


def expected(cfg, claim=None):
    """(predicate ecxs, reset, finalize, side_fx, flag_setter, returned dword)."""
    unit, saved = cfg["unit"], cfg["saved_ecx"]

    def pair(*args):
        return args + (saved, _s32(_u32(unit)))

    x = _s32(_u32(cfg["x"]))
    a0_ptr = _s32(_u32(cfg["a0_ptr"]))

    reset_gate = ((cfg["predicate"] != 0 and claim != "predicate_zero_ignored")
                  or (x < 4 and claim != "counter_low_edge_open"))
    if reset_gate:
        first = (a0_ptr, 0) if claim != "reset_args_swapped" else (0, a0_ptr)
        return ([unit], [first + pair()], [(10,) + pair()], [], [],
                _u32(cfg["finalize_ret"]))

    v8 = _s32(_u32(cfg["v8"]))
    high_open = x >= 10 if claim == "flag_path_at_ge_10" else x > 10
    flag_path = high_open and cfg["flag_field"] == 0
    if flag_path:
        return ([unit], [], [], [], [(v8, 12) + pair()],
                _u32(cfg["flag_setter_ret"]))

    lo, hi = _u32(cfg["rng_lo"]), _u32(cfg["rng_hi"])
    _, _, second, clear = model_states(lo, hi)
    side_gate = not second and claim != "side_fx_gone"
    if side_gate:
        return ([unit], [], [], [(4,) + pair()], [],
                _u32(cfg["side_fx_ret"]))
    finalize_arg = 0xC if claim == "finalize_arg_wrong" else 10
    return ([unit], [], [(finalize_arg,) + pair()], [], [],
            _u32(cfg["finalize_ret"]))


def expected_flag_after(cfg, claim=None):
    """The flag word value the run should leave behind, per the model (or the claim)."""
    current = cfg["flag_field"]
    x = _s32(_u32(cfg["x"]))
    high_open = x >= 10 if claim == "flag_path_at_ge_10" else x > 10
    reset_gate = ((cfg["predicate"] != 0 and claim != "predicate_zero_ignored")
                  or (x < 4 and claim != "counter_low_edge_open"))
    if reset_gate:
        return current
    if high_open and current == 0:
        return 1
    _, _, second, clear = model_states(_u32(cfg["rng_lo"]), _u32(cfg["rng_hi"]))
    if not second:
        return current
    if claim == "flag_clear_kept":
        return current
    return 0 if clear else current


def verify(machine, rig, cfg, claim=None):
    (want_pred, want_reset, want_finalize, want_side, want_flag, want_ret) = \
        expected(cfg, claim)
    rig.predicate = cfg["predicate"]
    rig.rng_lo = cfg["rng_lo"]
    rig.rng_hi = cfg["rng_hi"]
    rig.reset_ret = cfg["reset_ret"]
    rig.finalize_ret = cfg["finalize_ret"]
    rig.side_fx_ret = cfg["side_fx_ret"]
    rig.flag_setter_ret = cfg["flag_setter_ret"]
    got = rig.run(cfg["record"], cfg["unit"], cfg["saved_ecx"])
    checks = (("predicate", rig.predicate_ecx, want_pred),
              ("reset", rig.reset_calls, want_reset),
              ("finalize", rig.finalize_calls, want_finalize),
              ("side_fx", rig.side_fx_calls, want_side),
              ("flag_setter", rig.flag_setter_calls, want_flag))
    for name, got_l, want_l in checks:
        if list(got_l) != want_l:
            raise CaseFailure(f"{name} calls {got_l} want {want_l}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")
    x = _s32(_u32(cfg["x"]))
    reset_gate = ((cfg["predicate"] != 0 and claim != "predicate_zero_ignored")
                  or (x < 4 and claim != "counter_low_edge_open"))
    high_open = x >= 10 if claim == "flag_path_at_ge_10" else x > 10
    flag_path = high_open and cfg["flag_field"] == 0
    if reset_gate or flag_path:
        want_rng = (_u32(cfg["rng_lo"]), _u32(cfg["rng_hi"]))
    else:
        lo_a, hi_a, _, _ = model_states(_u32(cfg["rng_lo"]), _u32(cfg["rng_hi"]))
        want_rng = (lo_a, hi_a)
    actual = (machine.r32(cfg["unit"] + 0x20), machine.r32(cfg["unit"] + 0x24))
    if actual != want_rng:
        raise CaseFailure(f"rng words ({actual[0]:#x},{actual[1]:#x}) "
                          f"want ({_u32(lo_a):#x},{_u32(hi_a):#x})")
    want_flag = expected_flag_after(cfg, claim)
    actual_flag = _s32(machine.r32(_s32(_u32(cfg["a0_ptr"])) + 0x14))
    if actual_flag != _s32(_u32(want_flag)):
        raise CaseFailure(f"flag word {actual_flag} want {_s32(_u32(want_flag))}")


def make_case(machine, seed):
    rng = random.Random(seed)
    record = machine.alloc(0x18)  # uses +0x00 (A), +0x08 (v8), +0x14 (counter)
    unit = machine.alloc(0x28)    # uses +0x20 and +0x24 (rng pair words)
    a0_ptr = _u32(machine.alloc(0x18))  # *A target; flag word at +0x14
    saved_ecx = _u32(machine.alloc(8))
    v8 = rng.randrange(-40, 60)
    x = rng.choice([rng.randrange(-5, 20), 4, 10, 11])
    flag_field = rng.choice([0, 1])
    lo = rng.randrange(0, 0xFFFFFFFF)
    hi = rng.randrange(0, 0xFFFFFFFF)
    write_all(machine, record, unit, a0_ptr, v8, x, flag_field, lo, hi)
    return dict(record=record, unit=unit, a0_ptr=a0_ptr, saved_ecx=saved_ecx,
                v8=v8, x=x, flag_field=flag_field, rng_lo=lo, rng_hi=hi,
                predicate=rng.choice([0, rng.randrange(1, 5)]),
                reset_ret=rng.randrange(-4, 9), finalize_ret=rng.randrange(-4, 9),
                side_fx_ret=rng.randrange(-4, 9), flag_setter_ret=rng.randrange(-4, 9))


def write_all(machine, record, unit, a0_ptr, v8, x, flag_field, lo, hi):
    machine.w32(record + 0x00, a0_ptr)
    machine.w32(record + 0x08, _u32(v8))
    machine.w32(record + 0x14, _u32(x))
    machine.mu.mem_write(_s32(a0_ptr) + 0x14, struct.pack("<I", _u32(flag_field)))
    machine.w32(unit + 0x20, lo)
    machine.w32(unit + 0x24, hi)


def find_side_boundary():
    """A state whose first low byte is exactly 0x4d (the threshold edge)."""
    hi = (_u32((0x4D - (MAGIC & 0xFF)) & 0xFF)) | (0x11 << 8)
    return 1, _u32(hi)


def find_clear_state(probe):
    """A state entering the second block whose low byte lands under 0x1a."""
    for lo in range(1 + probe % 4096, 4096):
        u = lo * MAGIC
        if u & 0xFF >= 0x4D:
            lo_a, hi_a, _, clear = model_states(_u32(lo), 0)
            if clear:
                return _u32(lo), 0
    raise RuntimeError("no clear-state found")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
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
            raise SystemExit(f"base case failed (x={cfg['x']}, predicate={cfg['predicate']}, "
                             f"flag_field={cfg['flag_field']}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005b14e0 unit_rng_threshold_step")

    if args.mutation_check:
        claims = ("predicate_zero_ignored", "counter_low_edge_open", "flag_path_at_ge_10",
                  "threshold_a_inclusive", "flag_clear_kept", "reset_args_swapped",
                  "finalize_arg_wrong", "side_fx_gone")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, args.seed + 9000 + probe)
                if claim == "predicate_zero_ignored":
                    cfg["predicate"] = 1
                    cfg["x"] = max(cfg["x"], 4)
                elif claim == "counter_low_edge_open":
                    cfg["predicate"] = 0
                    cfg["x"] = -2
                elif claim == "flag_path_at_ge_10":
                    cfg["predicate"] = 0
                    cfg["x"] = 10
                    cfg["flag_field"] = 0
                elif claim == "threshold_a_inclusive":
                    cfg["predicate"] = 0
                    lo, hi = find_side_boundary()
                    cfg["rng_lo"], cfg["rng_hi"] = lo, hi
                elif claim == "flag_clear_kept":
                    cfg["predicate"] = 0
                    lo, hi = find_clear_state(probe)
                    cfg["rng_lo"], cfg["rng_hi"] = lo, hi
                write_all(machine, cfg["record"], cfg["unit"], cfg["a0_ptr"], cfg["v8"],
                          cfg["x"], cfg["flag_field"], cfg["rng_lo"], cfg["rng_hi"])
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005b14e0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()