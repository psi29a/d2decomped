# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005aa1c0 (record-driven unique-mods application, always answers 1) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python record_unique_mods_apply.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005aa1c0

FUN_005aa1c0 takes ECX a unit, EDX a holder and one unread stack slot (`ret 4`); its
xref is the callback table slot at 0x73c858. It resolves the holder's [+4] handle
through an inlined lookup of the global control block at 0x744304 (row base at +0xb64,
handle limit at +0xb6c, stride 0x1a4) and answers 1 on every path; the interesting
part is which calls happen. It bails when the holder is null, when the handle is
negative or at/over the limit, and when the row's +0x4c field is outside [0, the
+0xa80 limit of the control block). Otherwise it clamps the row's +0x50 field: a value
in [0, 0xf] passes as-is, anything else becomes 1; then FUN_0045ae20 and FUN_0045adf0
run on the holder (fastcall ECX) and unit_room runs on it (cdecl). The five pushed
dwords balance exactly - unit_room consumes EDI with ret 4, and FUN_0054e600 (fastcall
ECX the unit, EDX the room result, ret 0x10) consumes the row's +0x4c value plus the
two read results and finally the clamp as its four stack parameters.

The oracle installs a synthetic control block so the inlined lookup resolves rows it
filled, hooks the four callees with synthetic answers, and checks every call tuple
plus the returned dword 1. The row-null bail (`test esi,esi`) is unreachable under a
synthetic non-zero row base and is not modeled here.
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
FUNC = 0x5AA1C0
MODE_READ = 0x45AE20
SUB_READ = 0x45ADF0
ROOM_GET = 0x620BB0
MODS_APPLY = 0x54E600
CTRL_BASE = 0x744304
ROW_STRIDE = 0x1A4
CALL_LIMIT = 60


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def _i32_bytes(v):
    return struct.pack("<i", _s32(v) & 0xFFFFFFFF)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.mode_calls = []
        self.sub_calls = []
        self.room_calls = []
        self.mods_calls = []
        self.mode_result = 1
        self.sub_result = 2
        self.room_result = 3
        self.mods_result = 4

    def install(self):
        def on_mode(e):
            self.mode_calls.append(_u32(e.mu.reg_read(UC_X86_REG_ECX)))
            return self.mode_result

        def on_sub(e):
            self.sub_calls.append(_u32(e.mu.reg_read(UC_X86_REG_ECX)))
            return self.sub_result

        def on_room(e):
            self.room_calls.append(_u32(e.arg(0)))
            return self.room_result

        def on_mods(e):
            self.mods_calls.append((_u32(e.mu.reg_read(UC_X86_REG_ECX)),
                                    _u32(e.mu.reg_read(UC_X86_REG_EDX)),
                                    e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
            return self.mods_result

        self.machine.hook(MODE_READ, on_mode, 0)
        self.machine.hook(SUB_READ, on_sub, 0)
        self.machine.hook(ROOM_GET, on_room, 1)
        self.machine.hook(MODS_APPLY, on_mods, 4)

    def run(self, unit, holder):
        for lst in (self.mode_calls, self.sub_calls, self.room_calls, self.mods_calls):
            lst.clear()
        return _u32(self.machine.call(FUNC, 0x5A5A, ecx=unit, edx=holder, limit=CALL_LIMIT))


def setup_ctrl(machine):
    """Synthetic control block: row base, handle limit and the +0x4c bound."""
    ctrl = machine.alloc(0xC00)
    rows = machine.alloc(ROW_STRIDE * 16)
    machine.w32(CTRL_BASE, ctrl)
    machine.w32(ctrl + 0xB64, rows)          # row base (inlined lookup adds handle*stride)
    machine.w32(ctrl + 0xB6C, 8)             # handle limit: handles 0..7 resolve
    machine.w32(ctrl + 0xA80, 0x100)         # the row +0x4c bound used by both gates
    return ctrl, rows


def clamp_of(f50, claim=None):
    if claim == "clamp_range_high_open":
        inside = -0x80000000 <= f50 <= 0x10
    else:
        inside = 0 <= f50 < 0x10
    value = f50 if inside else (0 if claim == "clamp_default_zero" else 1)
    return _s32(value)


def expected(cfg, claim=None):
    """(mode, sub, room, mods call lists, clamp) the real run should produce."""
    handle = cfg["handle"]
    f4c, f50 = cfg["f4c"], cfg["f50"]
    unit, holder = cfg["unit"], cfg["holder"]

    limit_ok = handle < 8 or claim == "handle_limit_gate_ignored"
    sign_ok = handle >= 0 or claim == "handle_sign_gate_ignored"
    code_ok = (0 <= f4c < 0x100) or claim == "rec_code_gate_ignored"

    if holder != 0 and limit_ok and sign_ok:
        clamp = clamp_of(f50, claim)
        mods_mode = cfg["mode_result"] if claim != "mods_args_swapped" else cfg["sub_result"]
        mods_sub = cfg["sub_result"] if claim != "mods_args_swapped" else cfg["mode_result"]
        if code_ok:
            return ([unit], [unit], [holder],
                    [(unit, cfg["room_result"], _u32(f4c), mods_sub, mods_mode, clamp)], clamp)
    return [], [], [], None, 1


def verify(machine, rig, cfg, claim=None):
    want_mode, want_sub, want_room, want_mods, clamp = expected(cfg, claim)
    rig.mode_result = cfg["mode_result"]
    rig.sub_result = cfg["sub_result"]
    rig.room_result = cfg["room_result"]
    got = rig.run(cfg["unit"], cfg["holder"])
    if list(rig.mode_calls) != want_mode:
        raise CaseFailure(f"mode calls {rig.mode_calls} want {want_mode}")
    if list(rig.sub_calls) != want_sub:
        raise CaseFailure(f"sub calls {rig.sub_calls} want {want_sub}")
    if list(rig.room_calls) != want_room:
        raise CaseFailure(f"room calls {rig.room_calls} want {want_room}")
    if list(rig.mods_calls) != (want_mods or []):
        raise CaseFailure(f"mods calls {rig.mods_calls} want {want_mods}")
    if got != 1:
        raise CaseFailure(f"eax=0x{got:08x} want 1")


def write_row(machine, rows, handle, f4c, f50):
    off = ROW_STRIDE * (handle & 0xF) + 0x4C if 0 <= handle < 16 else None
    if off is not None:
        machine.w32(rows + off, _u32(f4c))
        machine.w32(rows + off + 4, _u32(f50))


def make_case(machine, rows, seed):
    rng = random.Random(seed)
    handle = rng.choice([rng.randrange(0, 8), -1, -7, 8, 9, rng.randrange(8, 16)])
    f4c = rng.choice([rng.randrange(0, 0x100), -1, 0x100, 0x7FFFFFFF])
    f50 = rng.choice([-2, -1, 0, 1, 0xF, 0x10, 0x11, 63])
    holder = machine.alloc(8)
    unit = machine.alloc(8)
    machine.w32(holder + 4, _u32(handle))
    write_row(machine, rows, handle if handle < 8 else -99, f4c, f50)
    return dict(unit=unit, holder=holder, handle=handle, f4c=f4c, f50=f50,
                mode_result=rng.randrange(-9, 99), sub_result=rng.randrange(-9, 99),
                room_result=rng.randrange(-9, 99))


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
    ctrl, rows = setup_ctrl(machine)

    made = 0
    seed = args.seed
    while made < args.count:
        cfg = make_case(machine, rows, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (handle={cfg['handle']}, f4c={cfg['f4c']}, "
                             f"f50={cfg['f50']}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005aa1c0 record_unique_mods_apply")

    if args.mutation_check:
        claims = ("handle_limit_gate_ignored", "handle_sign_gate_ignored",
                  "rec_code_gate_ignored", "clamp_range_high_open", "clamp_default_zero",
                  "mods_args_swapped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 300:
                cfg = make_case(machine, rows, args.seed + 5000 + probe)
                # steer each probe at its gate: handle 8 for the limit gate, -3 for
                # the sign gate, an out-of-range f4c for the code gate, and f50 at
                # the top edge (or just past it) for the clamp mutants.
                if claim == "handle_limit_gate_ignored":
                    cfg["handle"] = 8
                elif claim == "handle_sign_gate_ignored":
                    cfg["handle"] = -3
                elif claim == "rec_code_gate_ignored":
                    cfg["handle"] = probe % 8
                    cfg["f4c"] = 0x100 + probe % 5
                elif claim == "clamp_range_high_open":
                    cfg["handle"] = probe % 8
                    cfg["f50"] = 0x10
                elif claim == "clamp_default_zero":
                    cfg["handle"] = probe % 8
                    cfg["f50"] = 0x10 if False else (0x12 if probe % 2 else 0x17)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005aa1c0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()