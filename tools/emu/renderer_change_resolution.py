# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f5aa0 (renderer_change_resolution) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python renderer_change_resolution.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004f5aa0

FUN_004f5aa0 is stdcall (res_mode, force; RET 8). Assuming renderer vtable
DAT_007c8cc0 is non-null (null hits assert id 0x1e5), when force == 0 and
res_mode == DAT_007c8cb8 it returns 1 immediately. Otherwise it updates
DAT_007c8cb8 = res_mode; if windowed (DAT_007c8cb4 == 1), it queries
GetClientRect and, when client width <= 0x320 and height <= 0x258 (signed),
calls renderer_resolution_size (FUN_004f5570), AdjustWindowRectEx (0xcb0000,
0, 0x40000), and SetWindowPos (hwnd, -2, 0, 0, w, h, 0x16). Finally it calls
[DAT_007c8cc0+0x24](ECX=hwnd, EDX=res_mode), calls FUN_004f8ea0(), and returns
the vtable call result.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F5AA0
RES_SIZE_FN = 0x4F5570
POST_FN = 0x4F8EA0
IAT_GET_CLIENT_RECT = 0x6CC4F8
IAT_ADJUST_RECT = 0x6CC4FC
IAT_SET_WINDOW_POS = 0x6CC4DC
DAT_WINDOWED = 0x7C8CB4
DAT_CUR_MODE = 0x7C8CB8
DAT_HWND = 0x7C8CBC
DAT_VTABLE = 0x7C8CC0
LIMIT = 2000


def s32(x):
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x & 0x80000000 else x


class Rig:
    def __init__(self, machine, case, stubs):
        self.reset(case, stubs)
        machine.hook(RES_SIZE_FN, self.on_res_size, 3)
        machine.hook(POST_FN, self.on_post, 0)
        machine.hook(stubs["gcr"], self.on_gcr, 2)
        machine.hook(stubs["adj"], self.on_adj, 4)
        machine.hook(stubs["swp"], self.on_swp, 7)
        machine.hook(stubs["vt"], self.on_vt, 0)

    def reset(self, case, stubs):
        self.case = case
        self.log = []

    def on_gcr(self, e):
        hwnd, rect = e.arg(0), e.arg(1)
        self.log.append(("gcr", hwnd))
        e.w32(rect + 0, self.case["cl"])
        e.w32(rect + 4, self.case["ct"])
        e.w32(rect + 8, self.case["cr"])
        e.w32(rect + 12, self.case["cb"])
        return 1

    def on_res_size(self, e):
        mode, pw, ph = e.arg(0), e.arg(1), e.arg(2)
        self.log.append(("res_size", mode))
        e.w32(pw, self.case["rw"])
        e.w32(ph, self.case["rh"])
        return 0

    def on_adj(self, e):
        rect, style, menu, exstyle = e.arg(0), e.arg(1), e.arg(2), e.arg(3)
        self.log.append(("adj", style, menu, exstyle, e.r32(rect), e.r32(rect + 4), e.r32(rect + 8), e.r32(rect + 12)))
        e.w32(rect + 0, (e.r32(rect + 0) - 4) & 0xFFFFFFFF)
        e.w32(rect + 4, (e.r32(rect + 4) - 20) & 0xFFFFFFFF)
        e.w32(rect + 8, (e.r32(rect + 8) + 4) & 0xFFFFFFFF)
        e.w32(rect + 12, (e.r32(rect + 12) + 4) & 0xFFFFFFFF)
        return 1

    def on_swp(self, e):
        self.log.append(("swp", e.arg(0), s32(e.arg(1)), e.arg(2), e.arg(3), s32(e.arg(4)), s32(e.arg(5)), e.arg(6)))
        return 1

    def on_vt(self, e):
        self.log.append(("vt", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return self.case["vt_ret"] & 0xFFFFFFFF

    def on_post(self, e):
        self.log.append(("post",))
        return 0


def predict(case):
    if case["force"] == 0 and case["mode"] == case["cur_mode"]:
        return 1, [], case["cur_mode"]
    log = []
    if case["windowed"] == 1:
        log.append(("gcr", case["hwnd"]))
        cw = s32(case["cr"] - case["cl"])
        ch = s32(case["cb"] - case["ct"])
        if cw <= 0x320 and ch <= 0x258:
            log.append(("res_size", case["mode"]))
            log.append(("adj", 0xCB0000, 0, 0x40000, 0, 0, case["rw"], case["rh"]))
            log.append(("swp", case["hwnd"], -2, 0, 0, case["rw"] + 8, case["rh"] + 24, 0x16))
    log.append(("vt", case["hwnd"], case["mode"]))
    log.append(("post",))
    return case["vt_ret"] & 0xFFFFFFFF, log, case["mode"]


MUTATIONS = {
    "no_shortcircuit": "same mode with force=0 still runs the full change",
    "force_ignored": "same mode with force=1 still short-circuits to 1",
    "width_gate_ignored": "windowed client width > 800 still resizes window",
    "height_gate_ignored": "windowed client height > 600 still resizes window",
    "mode_not_saved": "DAT_007c8cb8 is not updated to the new mode",
}


def mutated_predict(name, case):
    short = (case["mode"] == case["cur_mode"]) if name == "force_ignored" else (case["force"] == 0 and case["mode"] == case["cur_mode"])
    if short and name != "no_shortcircuit":
        return 1, [], case["cur_mode"]
    log = []
    if case["windowed"] == 1:
        log.append(("gcr", case["hwnd"]))
        cw = s32(case["cr"] - case["cl"])
        ch = s32(case["cb"] - case["ct"])
        w_ok = True if name == "width_gate_ignored" else (cw <= 0x320)
        h_ok = True if name == "height_gate_ignored" else (ch <= 0x258)
        if w_ok and h_ok:
            log.append(("res_size", case["mode"]))
            log.append(("adj", 0xCB0000, 0, 0x40000, 0, 0, case["rw"], case["rh"]))
            log.append(("swp", case["hwnd"], -2, 0, 0, case["rw"] + 8, case["rh"] + 24, 0x16))
    log.append(("vt", case["hwnd"], case["mode"]))
    log.append(("post",))
    end_mode = case["cur_mode"] if name == "mode_not_saved" else case["mode"]
    return case["vt_ret"] & 0xFFFFFFFF, log, end_mode


FIXED_CASES = [
    {"mode": 2, "cur_mode": 2, "force": 0, "windowed": 1, "hwnd": 0x1111, "cl": 0, "ct": 0, "cr": 800, "cb": 600, "rw": 800, "rh": 600, "vt_ret": 7},
    {"mode": 2, "cur_mode": 2, "force": 1, "windowed": 1, "hwnd": 0x1111, "cl": 0, "ct": 0, "cr": 800, "cb": 600, "rw": 800, "rh": 600, "vt_ret": 7},
    {"mode": 1, "cur_mode": 0, "force": 0, "windowed": 1, "hwnd": 0x2222, "cl": 0, "ct": 0, "cr": 801, "cb": 600, "rw": 640, "rh": 480, "vt_ret": 3},
    {"mode": 1, "cur_mode": 0, "force": 0, "windowed": 1, "hwnd": 0x2222, "cl": 0, "ct": 0, "cr": 800, "cb": 601, "rw": 640, "rh": 480, "vt_ret": 4},
    {"mode": 2, "cur_mode": 0, "force": 0, "windowed": 0, "hwnd": 0x3333, "cl": 0, "ct": 0, "cr": 640, "cb": 480, "rw": 800, "rh": 600, "vt_ret": 5},
]


def make_case(rng):
    return {
        "mode": rng.choice([0, 1, 2]),
        "cur_mode": rng.choice([0, 1, 2]),
        "force": rng.choice([0, 1]),
        "windowed": rng.choice([0, 1, 2]),
        "hwnd": rng.randrange(0x1000, 0x20000, 4),
        "cl": 0,
        "ct": 0,
        "cr": rng.choice([640, 800, 801, 1024]),
        "cb": rng.choice([480, 600, 601, 768]),
        "rw": rng.choice([640, 800]),
        "rh": rng.choice([480, 600]),
        "vt_ret": rng.randrange(1 << 16),
    }


def run_case(machine, case, stubs, vt_ptr):
    machine.w32(DAT_WINDOWED, case["windowed"])
    machine.w32(DAT_CUR_MODE, case["cur_mode"])
    machine.w32(DAT_HWND, case["hwnd"])
    machine.w32(DAT_VTABLE, vt_ptr)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case, stubs)
        machine._oracle_rig = rig
    else:
        rig.reset(case, stubs)
    ret = machine.call(FUNC, case["mode"], case["force"], limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return ret, rig.log, machine.r32(DAT_CUR_MODE)


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x4F5AA0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)
    stub_page = 0x0C000000
    machine.mu.mem_map(stub_page, 0x1000)
    stubs = {
        "gcr": stub_page,
        "adj": stub_page + 0x10,
        "swp": stub_page + 0x20,
        "vt": stub_page + 0x30,
    }
    machine.w32(IAT_GET_CLIENT_RECT, stubs["gcr"])
    machine.w32(IAT_ADJUST_RECT, stubs["adj"])
    machine.w32(IAT_SET_WINDOW_POS, stubs["swp"])
    vt_ptr = machine.alloc(0x30)
    machine.w32(vt_ptr + 0x24, stubs["vt"])

    for i, case in enumerate(cases):
        got = run_case(machine, case, stubs, vt_ptr)
        want = predict(case)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                if run_case(machine, case, stubs, vt_ptr) != mutated_predict(name, case):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
