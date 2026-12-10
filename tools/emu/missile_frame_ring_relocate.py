# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005af170 (ring-relocation frame step keyed on a counter) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_frame_ring_relocate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005af170

FUN_005af170 takes ECX (a value handed to the tail step) and EDX (the holder), consumes
no stack slots and has no recorded caller or data reference. It resolves the holder's
[+4] handle through the inlined control-block lookup (0x744304, base +0xb64, limit
+0xb6c, stride 0x1a4): null holder, a negative handle, one at or past the limit, or a
computed row address of zero all answer 2 with no calls.

On the main chain it reads pick = FUN_0064a3b0(holder) - the srvdata delta
word[+0xe]-word[+0x10] of missiles.cpp's picker - and proceeds only when
pick < row[+0x38] (signed) and the truncated remainder of pick / max(1, row[+0x3c])
is zero. Then it takes x = FUN_0064a730(holder) and y = d2d_missile_target_y(holder)
(srvdata +0x28 and +0x2c), halves their difference and sum by truncated division,
adds those halves to two holder reads (FUN_0045ae20 and FUN_0045adf0), calls the
three-slot mover FUN_00648ad0(holder[+0x2c], b, a), then routes through
FUN_00649970(holder[+0x2c], holder, 0) and records both halves with
d2d_missile_set_data_28 / _2c. The answer comes from the tail call into FUN_005ae1f0
with (saved ECX, holder).

The oracle installs a synthetic control block, hooks each callee, and checks every
tuple plus the return against the model below; the mutant claims cover the modulo
gate, the threshold's strictness, floor vs truncated halving, argument order, the
zero-row bail and the sign gate.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5AF170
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
CALL_LIMIT = 1000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def _tdiv(a, b):
    """Signed truncated division like IDIV."""
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


def _trem(a, b):
    r = abs(a) % abs(b)
    return -r if a < 0 else r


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
        self.ty = -2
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
            return _s32(self.ty) & 0xFFFFFFFF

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


def expected(cfg, claim=None):
    """All call tuples plus the returned dword."""
    unit_arg, holder = cfg["unit_arg"], cfg["holder"]
    h2c = _s32(_u32(cfg["h2c"]))

    if not cfg["row_ok"]:
        return [], [], [], [], [], [], [], [], 2

    d = max(1, cfg["f3c"])
    pick = cfg["pick"]
    strict = pick < cfg["f38"] or (claim == "threshold_equality_open" and pick == cfg["f38"])
    proceeds = bool(strict) and (_trem(pick, d) == 0 or claim == "mod_gate_ignored")
    if not proceeds:
        return ([holder], [], [], [], [], [], [], [(unit_arg, holder)],
                _u32(cfg["tail_answer"]))

    if claim == "halfs_floor_div":
        diff = (cfg["tx"] - cfg["ty"]) // 2
        summ = (cfg["tx"] + cfg["ty"]) // 2
    else:
        diff = _tdiv(cfg["tx"] - cfg["ty"], 2)
        summ = _tdiv(cfg["tx"] + cfg["ty"], 2)
    a = _s32(_u32(cfg["read_a"] + summ))
    b = _s32(_u32(cfg["read_b"] + diff))
    if claim == "move_route_args_swapped":
        move = [(h2c, a, b)]
    else:
        move = [(h2c, b, a)]
    route = [(h2c, holder, 0)]
    if claim == "set_data_2c_value_wrong":
        d2c = [(holder, _s32(_u32(diff)))]
    else:
        d2c = [(holder, _s32(_u32(summ)))]
    if claim == "tail_registers_swapped":
        tail = [(holder, unit_arg)]
    else:
        tail = [(unit_arg, holder)]
    return ([holder], [holder for _ in range(2)], [holder, holder], move, route,
            [(holder, _s32(_u32(diff)))], d2c, tail, _u32(cfg["tail_answer"]))


def verify(machine, rig, cfg, claim=None):
    want = expected(cfg, claim)
    rig.pick = cfg["pick"]
    rig.tx = cfg["tx"]
    rig.ty = cfg["ty"]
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


def make_case(machine, rows, seed, claim=None):
    rng = random.Random(seed)
    handle = rng.choice([rng.randrange(0, 8), -1, 8, rng.randrange(8, 16)])
    row_ok = 0 <= handle < 8
    unit_arg = machine.alloc(8)
    holder = machine.alloc(8)
    h2c = _u32(machine.alloc(4))
    pick = rng.choice([rng.randrange(-6, 20), -1, 7])
    f38 = rng.choice([rng.randrange(-5, 25), pick])
    f3c = rng.choice([rng.randrange(-4, 9), 0, -2])
    tx = rng.randrange(-16, 16)
    ty = rng.randrange(-16, 16)
    machine.w32(holder + 4, _u32(handle))
    machine.w32(holder + 0x2C, h2c)
    if row_ok:
        write_row(machine, rows, handle, f38, f3c)
    return dict(unit_arg=unit_arg, holder=holder, handle=handle, row_ok=row_ok,
                h2c=h2c, pick=pick, f38=f38, f3c=f3c, tx=tx, ty=ty,
                read_a=rng.randrange(-0x400, 0x400), read_b=rng.randrange(-0x400, 0x400),
                tail_answer=rng.randrange(-9, 99))


def apply(machine, rows, cfg):
    """Push every mutable field of cfg into memory after a probe override."""
    machine.w32(cfg["holder"] + 4, _u32(cfg["handle"]))
    if cfg["row_ok"] and 0 <= cfg["handle"] < 8:
        write_row(machine, rows, cfg["handle"], cfg["f38"], cfg["f3c"])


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
                             f"f3c={cfg['f3c']}, tx={cfg['tx']}, ty={cfg['ty']}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005af170 missile_frame_ring_relocate")

    if args.mutation_check:
        claims = ("mod_gate_ignored", "threshold_equality_open", "halfs_floor_div",
                  "move_route_args_swapped", "set_data_2c_value_wrong",
                  "zero_row_gate_ignored", "negative_handle_unchecked",
                  "tail_registers_swapped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, rows, args.seed + 9000 + probe)
                if claim == "threshold_equality_open":
                    cfg["row_ok"] = True
                    cfg["pick"] = 4
                    cfg["f38"] = 4
                    cfg["f3c"] = 2
                elif claim == "halfs_floor_div":
                    cfg["row_ok"] = True
                    cfg["pick"] = 0
                    cfg["f38"] = 5
                    cfg["f3c"] = 1
                    cfg["tx"], cfg["ty"] = -3, 0
                elif claim == "move_route_args_swapped":
                    cfg["row_ok"] = True
                    cfg["pick"] = 2
                    cfg["f38"] = 5
                    cfg["f3c"] = 1
                    cfg["tx"], cfg["ty"] = -4, 2
                elif claim == "set_data_2c_value_wrong":
                    cfg["row_ok"] = True
                    cfg["pick"] = 2
                    cfg["f38"] = 5
                    cfg["f3c"] = 1
                    cfg["tx"], cfg["ty"] = -4, 2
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
                elif claim == "tail_registers_swapped":
                    cfg["row_ok"] = True
                    cfg["pick"] = 0
                    cfg["f38"] = 5
                    cfg["f3c"] = 1
                apply(machine, rows, cfg)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            machine.w32(ctrl + 0xB64, rows)
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005af170.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()