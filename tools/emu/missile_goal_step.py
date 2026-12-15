# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b0640 (seed-step goal move keyed on the row divisor) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_goal_step.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005b0640

FUN_005b0640 takes ECX (a value handed to the step at the end) and EDX (the holder),
consumes no stack slots and has no recorded caller or data reference. It resolves the
holder's [+4] handle through the inlined control-block lookup (0x744304, base +0xb64,
limit +0xb6c, stride 0x1a4): null holder, a negative handle, one at or past the limit,
or a computed row address of zero all answer 2 with no calls.

The divisor is row[+0x38] clamped to at least 1, and pick = FUN_0064a3b0(holder) —
the srvdata delta word[+0xe]-word[+0x10] of missiles.cpp's picker — proceeds only when
its truncated remainder against that divisor is zero; a non-zero remainder answers via
the step call on (saved param, holder).

On the main chain it stores x = FUN_0064a730(holder) into the holder's seed block at
+0x20 with d2d-style 666 in +0x24 through FUN_00650e40 (run natively here), takes one
LCG step on that pair (lo*x magic 0x6ac690c5, hi carries, plus the 666 addend) and keeps
both result words. It then splits the dword returned by d2d_missile_target_y into two
signed halves, picks which half negates from the LCG result's low bit, forms
(-hi + 4*lo) or (+hi + 4*lo) for one value and the mirrored pair for the other, rounds
each through the signed div-by-4 with a +3 bias when negative, clamps zeros to 1, and
adds them to two holder reads (FUN_0045ae20 and FUN_0045adf0). The mover takes
(holder[+0x2c], b + q1, a + q2), the route runs (holder[+0x2c], holder, 0), data 28 is
set from the seed block's low word via FUN_00650e50 and data 2c from the two clamped
halves packed as (q2 & 0xffff) << 16 | (q1 & 0xffff). The answer comes from a call into
FUN_005ae1f0 with (saved param, holder).

The oracle installs a synthetic control block, hooks each callee, and checks every tuple
plus the return against the model below; the mutant claims cover the remainder gate, the
divisor field, the div-by-4 bias, mover argument order, the zero-row bail, the negative
handle check, the tail register pair and the seed addend.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5B0640
PICKER = 0x64A3B0
TARGET_X = 0x64A730
TARGET_Y = 0x64A780
READ_A = 0x45AE20
READ_B = 0x45ADF0
MOVER = 0x648AD0
ROUTE = 0x649970
SET_D28 = 0x64A710
SET_D2C = 0x64A760
TAIL_STEP = 0x5AE1F0
CTRL_BASE = 0x744304
ROW_STRIDE = 0x1A4
LCG_MUL = 0x6AC690C5
SEED_ADD = 0x29A
CALL_LIMIT = 1000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def _s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v


def _trem(a, b):
    r = abs(a) % abs(b)
    return -r if a < 0 else r


def div4(v, claim=None):
    """Signed /4 with the +3-negative bias the code applies, or plain >>2 for the mutant."""
    if claim == "div4_floor_bias":
        q = v >> 2
    else:
        q = (v + (3 if v < 0 else 0)) >> 2
    return q


def expected(cfg, claim=None):
    """All call tuples plus the returned dword."""
    unit_arg, holder = cfg["unit_arg"], cfg["holder"]

    if not cfg["row_ok"]:
        return [], [], [], [], [], [], [], [], 2

    f38 = cfg["f38"]
    div_field = cfg["f3c"] if claim == "divisor_from_f3c" else f38
    d = max(1, div_field)
    pick = cfg["pick"]
    proceeds = _trem(pick, d) == 0 or claim == "remainder_gate_ignored"
    if not proceeds:
        return ([holder], [], [], [], [], [], [], [(unit_arg, holder)],
                _u32(cfg["tail_answer"]))

    x = cfg["tx"]
    addend = SEED_ADD + (1 if claim == "seed_add_wrong" else 0)
    total = _u32(x) * LCG_MUL + addend
    bit = total & 1
    tyr = cfg["tyr"]
    lo = _s16(tyr)
    hi = _s16(tyr >> 16)
    if bit:
        v1 = -hi + 4 * lo
        v2 = lo + 4 * hi
    else:
        v1 = hi + 4 * lo
        v2 = -lo + 4 * hi
    q1 = div4(v1, claim)
    q2 = div4(v2, claim)
    if q1 == 0:
        q1 = 1
    if q2 == 0:
        q2 = 1

    a = _s32(cfg["read_a"] + q2)
    b = _s32(cfg["read_b"] + q1)
    h2c = _s32(_u32(cfg["h2c"]))
    if claim == "move_args_swapped":
        move = [(h2c, a, b)]
    else:
        move = [(h2c, b, a)]
    route = [(h2c, holder, 0)]
    seed_low = total & 0xFFFFFFFF
    if claim == "seed_add_wrong":
        d28 = [(holder, _s32(_u32(x) * LCG_MUL))]
    else:
        d28 = [(holder, _s32(seed_low))]
    packed = ((q2 & 0xFFFF) << 16) | (q1 & 0xFFFF)
    if claim == "set_data_2c_value_wrong":
        d2c = [(holder, _s32(_u32(q1)))]
    else:
        d2c = [(holder, _s32(packed))]
    if claim == "tail_registers_swapped":
        tail = [(holder, unit_arg)]
    else:
        tail = [(unit_arg, holder)]
    return ([holder], [holder for _ in range(2)], [holder, holder], move, route, d28, d2c,
            tail, _u32(cfg["tail_answer"]))


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.picks = []
        self.xy_holders = []
        self.reads = []
        self.move = []
        self.routes = []
        self.d28 = []
        self.d2c = []
        self.tail_calls = []
        self.pick = 3
        self.tx = 4
        self.tyr = -2
        self.read_a = 0x100
        self.read_b = 0x200
        self.tail_answer = 31

    def install(self):
        m = self.machine

        def on_pick(e):
            self.picks.append(_u32(e.arg(0)))
            return _s32(self.pick) & 0xFFFFFFFF

        def on_target_x(e):
            self.xy_holders.append(_u32(e.arg(0)))
            return _s32(self.tx) & 0xFFFFFFFF

        def on_target_y(e):
            self.xy_holders.append(_u32(e.arg(0)))
            return _u32(self.tyr)

        def make_read(value_attr):
            def on_read(e):
                self.reads.append(_u32(m.mu.reg_read(UC_X86_REG_ECX)))
                return _s32(getattr(self, value_attr)) & 0xFFFFFFFF
            return on_read

        def on_mover(e):
            self.move.append((_s32(e.arg(0)), _s32(e.arg(1)), _s32(e.arg(2))))
            return 9

        def on_route(e):
            self.routes.append((_s32(e.arg(0)), _u32(e.arg(1)), _s32(e.arg(2))))
            return 5

        def on_d28(e):
            self.d28.append((_u32(e.arg(0)), _s32(e.arg(1))))
            return 7

        def on_d2c(e):
            self.d2c.append((_u32(e.arg(0)), _s32(e.arg(1))))
            return 8

        def on_tail(e):
            self.tail_calls.append((_u32(m.mu.reg_read(UC_X86_REG_ECX)),
                                    _u32(m.mu.reg_read(UC_X86_REG_EDX))))
            return self.tail_answer

        m.hook(PICKER, on_pick, 1)
        m.hook(TARGET_X, on_target_x, 1)
        m.hook(TARGET_Y, on_target_y, 1)
        m.hook(READ_A, make_read("read_a"), 0)
        m.hook(READ_B, make_read("read_b"), 0)
        m.hook(MOVER, on_mover, 3)
        m.hook(ROUTE, on_route, 3)
        m.hook(SET_D28, on_d28, 2)
        m.hook(SET_D2C, on_d2c, 2)
        m.hook(TAIL_STEP, on_tail, 0)

    def run(self, param1, holder):
        for lst in (self.picks, self.xy_holders, self.reads, self.move, self.routes,
                    self.d28, self.d2c, self.tail_calls):
            lst.clear()
        return _u32(self.machine.call(FUNC, ecx=param1, edx=holder, limit=CALL_LIMIT))


def setup(machine):
    ctrl = machine.alloc(0xC00)
    rows = machine.alloc(ROW_STRIDE * 16)
    machine.w32(CTRL_BASE, ctrl)
    machine.w32(ctrl + 0xB64, rows)
    machine.w32(ctrl + 0xB6C, 8)
    return ctrl, rows


def write_row(machine, rows, handle, f38, f3c):
    off = handle * ROW_STRIDE
    machine.w32(rows + off + 0x38, _u32(f38))
    machine.w32(rows + off + 0x3C, _u32(f3c))


def make_case(machine, rows, seed):
    rng = random.Random(seed)
    handle = rng.choice([rng.randrange(0, 8), -1, 8, rng.randrange(8, 16)])
    row_ok = 0 <= handle < 8
    unit_arg = machine.alloc(8)
    holder = machine.alloc(0x30)  # the native seed setter writes +0x20..+0x27
    h2c = _u32(machine.alloc(4))
    pick = rng.choice([rng.randrange(-6, 20), -1, 7])
    f38 = rng.choice([rng.randrange(-5, 25), pick])
    f3c = rng.choice([rng.randrange(-4, 9), 0, -2])
    tx = rng.randrange(-16, 16)
    tyr = rng.randrange(-1 << 16, 1 << 16)
    machine.w32(holder + 4, _u32(handle))
    machine.w32(holder + 0x2C, h2c)
    if row_ok:
        write_row(machine, rows, handle, f38, f3c)
    return dict(unit_arg=unit_arg, holder=holder, handle=handle, row_ok=row_ok,
                h2c=h2c, pick=pick, f38=f38, f3c=f3c, tx=tx, tyr=tyr,
                read_a=rng.randrange(-0x400, 0x400), read_b=rng.randrange(-0x400, 0x400),
                tail_answer=rng.randrange(-9, 99))


def apply(machine, rows, cfg):
    """Push every mutable field of cfg into memory after a probe override."""
    machine.w32(cfg["holder"] + 4, _u32(cfg["handle"]))
    if cfg["row_ok"] and 0 <= cfg["handle"] < 8:
        write_row(machine, rows, cfg["handle"], cfg["f38"], cfg["f3c"])


def verify(machine, rig, cfg, claim=None):
    want = expected(cfg, claim)
    rig.pick = cfg["pick"]
    rig.tx = cfg["tx"]
    rig.tyr = cfg["tyr"]
    rig.read_a = cfg["read_a"]
    rig.read_b = cfg["read_b"]
    rig.tail_answer = cfg["tail_answer"]
    got = rig.run(cfg["unit_arg"], cfg["holder"])
    want_picks, want_xy, want_reads, want_move, want_route, want_d28, want_d2c, \
        want_tail, want_ret = want
    checks = (
        ("picks", rig.picks, want_picks),
        ("xy", rig.xy_holders, want_xy),
        ("reads", rig.reads, want_reads),
        ("move", rig.move, want_move),
        ("route", rig.routes, want_route),
        ("d28", rig.d28, want_d28),
        ("d2c", rig.d2c, want_d2c),
        ("tail", rig.tail_calls, want_tail),
    )
    for name, got_l, want_l in checks:
        if list(got_l) != want_l:
            raise CaseFailure(f"{name} calls {got_l} want {want_l}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261211)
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
                             f"row_ok={cfg['row_ok']}, pick={cfg['pick']}, f38={cfg['f38']}, "
                             f"f3c={cfg['f3c']}, tx={cfg['tx']}, tyr={cfg['tyr']}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005b0640 missile_goal_step")

    if args.mutation_check:
        claims = ("remainder_gate_ignored", "divisor_from_f3c", "div4_floor_bias",
                  "move_args_swapped", "zero_row_gate_ignored",
                  "negative_handle_unchecked", "tail_registers_swapped",
                  "seed_add_wrong")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, rows, args.seed + 9000 + probe)
                if claim == "remainder_gate_ignored" or claim == "divisor_from_f3c":
                    cfg["row_ok"] = True
                    cfg["handle"] = 2
                    cfg["pick"] = 6
                    cfg["f38"] = 4
                    cfg["f3c"] = 2
                elif claim == "div4_floor_bias":
                    cfg["row_ok"] = True
                    cfg["handle"] = 3
                    cfg["pick"] = 0
                    cfg["f38"] = 5
                    cfg["f3c"] = 1
                    cfg["tx"] = 2  # even x keeps the LCG bit clear on an odd magic
                    cfg["tyr"] = _u32((1 << 16) | (0xFFFF))  # hi=1, lo=-1 -> v1=-3
                elif claim == "move_args_swapped":
                    cfg["row_ok"] = True
                    cfg["handle"] = 3          # in range, so the stock run reaches the picker
                    cfg["pick"] = 2            # divisible by f38's divisor: remainder 0
                    cfg["f38"] = 2
                    cfg["f3c"] = 1
                    cfg["tx"] = 2
                    cfg["tyr"] = _u32((1 << 16) | 2)   # q1=2, q2=1: the mover's pair differs
                    cfg["read_a"] = 0x100
                    cfg["read_b"] = 0x200
                elif claim == "zero_row_gate_ignored":
                    machine.w32(ctrl + 0xB64, 0)
                    cfg["row_ok"] = True
                    cfg["handle"] = 0
                    cfg["pick"] = 1
                    cfg["f38"] = 5
                    cfg["f3c"] = 1
                elif claim == "negative_handle_unchecked":
                    cfg["row_ok"] = True
                    cfg["handle"] = -1
                    cfg["pick"] = 1
                    cfg["f38"] = 5
                    cfg["f3c"] = 1
                elif claim == "tail_registers_swapped" or claim == "seed_add_wrong":
                    cfg["row_ok"] = True
                    cfg["handle"] = 4          # in range: the main chain and its tail must run
                    cfg["pick"] = 0
                    cfg["f38"] = 5
                    cfg["f3c"] = 1
                apply(machine, rows, cfg)
                if claim in ("move_args_swapped", "tail_registers_swapped", "seed_add_wrong"):
                    try:
                        verify(machine, rig, cfg)       # stock must reach the chain on this fixture
                    except CaseFailure as err:
                        raise SystemExit(f"baseline probe failed (seed {args.seed + 9000 + probe}, "
                                         f"claim {claim}): {err}") from None
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            machine.w32(ctrl + 0xB64, rows)
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005b0640.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()