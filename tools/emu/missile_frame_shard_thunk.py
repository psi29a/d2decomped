# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005ae8a0 (missile frame thunk: shard-spawn prep into srvdofunc 1) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_frame_shard_thunk.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005ae8a0

FUN_005ae8a0 is a thunk with no direct caller (its xref is the callback table slot at
0x73c904's family around 0x5a9xxx); it takes ECX and EDX only - EBX keeps the incoming
ECX, ESI the holder in EDX. It resolves the holder's [+4] handle through the inlined
control-block lookup (0x744304, row base +0xb64, limit +0xb6c, stride 0x1a4) and, when
the row is missing (null holder or an out-of-range handle), reads a flag word at the
absolute address 0x18: negative answers 2 with no calls; zero or positive would fall
into the main chain against a null row and fault - the game keeps holders valid on
this path.

On the main chain it calls FUN_0064a210(holder) (cdecl), clamps the row's [+0x40] to
at least 1 as a divisor, takes the signed truncated quotient q of that call's answer,
then computes four values for FUN_005a9820 - the shard spawner of missiles.md:

| Value | Formula                                        | Passed as |
|-------|------------------------------------------------|-----------|
| t     | max(q, 2)                                      | inside w  |
| w     | row[+0x38] + t                                 | stack arg 2 |
| u     | max(row[+0x3c] - q, 3)                         | EAX (register input of the callee) |
| v2    | sign-extended word at row[+0x18]               | stack arg 3 |

with stack args (EBX, w, v2, 5) and ESI still the holder. The tail then reloads
EDX = holder and ECX = the saved incoming ECX and JMPs into FUN_005ae1f0 (srvdofunc 1
per missiles.md), so the function's answer is that step's answer.

The oracle installs a synthetic control block, maps page zero to seed the flag word,
hooks the three callees plus the tail target and checks every tuple plus the return.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5AE8A0
SHARD_GET = 0x64A210
SHARD_SPAWN = 0x5A9820
TAIL_STEP = 0x5AE1F0
CTRL_BASE = 0x744304
ROW_STRIDE = 0x1A4
FLAG_ADDR = 0x18
CALL_LIMIT = 60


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


def _tdiv(a, b):
    """Signed truncated division like CDQ/IDIV."""
    q = abs(a) // abs(b)
    if (a < 0) != (b < 0):
        q = -q
    return q


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.shard_calls = []
        self.spawn_calls = []
        self.tail_calls = []
        self.shard_answer = 20
        self.tail_answer = 31

    def install(self):
        def on_shard(e):
            self.shard_calls.append(_u32(e.arg(0)))
            return self.shard_answer

        def on_spawn(e):
            self.spawn_calls.append((_u32(e.arg(0)), _s32(e.arg(1)), _u32(e.arg(2)),
                                     e.arg(3),
                                     _u32(self.machine.mu.reg_read(UC_X86_REG_EAX)),
                                     _u32(self.machine.mu.reg_read(UC_X86_REG_ESI))))
            return 0x77

        def on_tail(e):
            self.tail_calls.append((_u32(self.machine.mu.reg_read(UC_X86_REG_ECX)),
                                    _u32(self.machine.mu.reg_read(UC_X86_REG_EDX))))
            return self.tail_answer

        self.machine.hook(SHARD_GET, on_shard, 1)
        self.machine.hook(SHARD_SPAWN, on_spawn, 4)
        self.machine.hook(TAIL_STEP, on_tail, 0)

    def run(self, unit, holder):
        for lst in (self.shard_calls, self.spawn_calls, self.tail_calls):
            lst.clear()
        return _u32(self.machine.call(FUNC, ecx=unit, edx=holder, limit=CALL_LIMIT))


def setup(machine):
    """Synthetic control block plus the page-zero flag word for the bail path."""
    ctrl = machine.alloc(0xC00)
    rows = machine.alloc(ROW_STRIDE * 16)
    machine.w32(CTRL_BASE, ctrl)
    machine.w32(ctrl + 0xB64, rows)
    machine.w32(ctrl + 0xB6C, 8)
    machine.mu.mem_map(0x0, 0x1000, emu.UC_PROT_ALL)
    machine.mu.mem_write(FLAG_ADDR, struct.pack("<H", 0xFFFF))  # -1: bail answers 2
    return ctrl, rows


def write_row(machine, rows, handle, f38, f3c, f40, w18):
    off = handle * ROW_STRIDE
    machine.w32(rows + off + 0x38, _u32(f38))
    machine.w32(rows + off + 0x3C, _u32(f3c))
    machine.w32(rows + off + 0x40, _u32(f40))
    machine.mu.mem_write(rows + off + 0x18, struct.pack("<H", _i16(w18) & 0xFFFF))


def expected(cfg, claim=None):
    """(shard calls, spawn tuples, tail tuples, returned dword)."""
    unit, holder = cfg["unit"], cfg["holder"]
    if not cfg["row_ok"]:
        if claim == "null_holder_proceeds":
            # wrong model: the bail path would run the main chain against a null row
            return ([holder], [(unit, 0x1111, 0, 5, 3, holder)],
                    [(unit, holder)], _u32(cfg["tail_answer"]))
        return [], [], [], 2

    v = cfg["shard_answer"]
    d_raw = cfg["f40"]
    divisor = max(1, d_raw) if claim != "divisor_raw" else d_raw
    q = _tdiv(v, divisor)
    t = max(q, 3) if claim == "t_min_three" else max(q, 2)
    w = cfg["f38"] + (q if claim == "w_adds_q_directly" else t)
    u_raw = cfg["f3c"] - q if claim != "u_no_subtraction" else cfg["f3c"]
    u = max(u_raw, 1) if claim == "u_default_one" else max(u_raw, 3)
    v2 = _i16(cfg["w18"]) & 0xFFFF if claim == "v2_zero_extend" else _s32(_i16(cfg["w18"])) & 0xFFFFFFFF
    spawn = [(unit, _s32(_u32(w)), v2 & 0xFFFFFFFF, 5, u & 0xFFFFFFFF, holder)]
    tail_pair = (holder, unit) if claim == "tail_registers_swapped" else (unit, holder)
    return ([holder], spawn, [tail_pair], _u32(cfg["tail_answer"]))


def verify(machine, rig, cfg, claim=None):
    want_shard, want_spawn, want_tail, want_ret = expected(cfg, claim)
    rig.shard_answer = cfg["shard_answer"]
    rig.tail_answer = cfg["tail_answer"]
    got = rig.run(cfg["unit"], cfg["holder"])
    if list(rig.shard_calls) != want_shard:
        raise CaseFailure(f"shard calls {rig.shard_calls} want {want_shard}")
    if list(rig.spawn_calls) != want_spawn:
        raise CaseFailure(f"spawn calls {rig.spawn_calls} want {want_spawn}")
    if list(rig.tail_calls) != want_tail:
        raise CaseFailure(f"tail calls {rig.tail_calls} want {want_tail}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


def make_case(machine, rows, seed, claim=None):
    rng = random.Random(seed)
    handle = rng.choice([rng.randrange(0, 8), -1, 8, rng.randrange(8, 16)])
    row_ok = 0 <= handle < 8
    unit = machine.alloc(8)
    holder = machine.alloc(8)
    f38 = rng.randrange(-50, 200)
    f3c = rng.randrange(-10, 40)
    f40 = rng.choice([rng.randrange(1, 9), 0, -3, 1])
    w18 = rng.choice([rng.randrange(0, 0x8000), -(0x8000 + rng.randrange(0x4000)),
                      0x7FFF, -1, 0x8000])
    machine.w32(holder + 4, _u32(handle))
    if row_ok:
        write_row(machine, rows, handle, f38, f3c, f40, w18)
    return dict(unit=unit, holder=holder, handle=handle, row_ok=row_ok, f38=f38,
                f3c=f3c, f40=f40, w18=w18, shard_answer=rng.randrange(-40, 60),
                tail_answer=rng.randrange(-9, 99))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261210)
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
                             f"row_ok={cfg['row_ok']}, f38={cfg['f38']}, "
                             f"f3c={cfg['f3c']}, f40={cfg['f40']}, w18={cfg['w18']}): "
                             f"{err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005ae8a0 missile_frame_shard_thunk")

    if args.mutation_check:
        claims = ("null_holder_proceeds", "t_min_three", "u_default_one",
                  "v2_zero_extend", "tail_registers_swapped", "w_adds_q_directly",
                  "u_no_subtraction", "divisor_raw")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, rows, args.seed + 9000 + probe)
                if claim == "null_holder_proceeds":
                    cfg["row_ok"] = False
                elif claim in ("t_min_three", "u_default_one", "v2_zero_extend"):
                    cfg["row_ok"] = True
                elif claim == "divisor_raw":
                    cfg["row_ok"] = True
                    cfg["f40"] = 1 + probe % 7
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005ae8a0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()