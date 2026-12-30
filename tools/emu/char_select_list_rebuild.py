# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0043adb0 (char_select_list_rebuild) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python char_select_list_rebuild.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0043adb0

FUN_0043adb0 takes an argument in ECX and tail-jumps to FUN_00438560. It clears
DAT_00779dd8 and dispatches on DAT_007795ec:
- mode 1: clears textbox DAT_00779d8c via FUN_004fb6a0, appends ECX with flag 0
  via FUN_004fcff0, calls FUN_0043ad10, FUN_00439210, then FUN_00438560.
- modes 0, 2, 3: calls charsel_list_clear (FUN_00438ea0), queries FUN_00408f20
  and if 0 calls char_select_classic_notice_add (FUN_0043a5d0), calls
  FUN_00438f70, then FUN_00439210 and FUN_00438560.
- any other mode: calls FUN_00439210 and FUN_00438560 directly.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43ADB0
TB_CLEAR = 0x4FB6A0
TB_ADD = 0x4FCFF0
FN_AD10 = 0x43AD10
FN_9210 = 0x439210
FN_8560 = 0x438560
LIST_CLEAR = 0x438EA0
IS_EXP = 0x408F20
CLASSIC_NOTICE = 0x43A5D0
FN_8F70 = 0x438F70
DAT_MODE = 0x7795EC
DAT_FLAG = 0x779DD8
DAT_TB = 0x779D8C
LIMIT = 1500


class Rig:
    def __init__(self, machine, is_exp):
        self.reset(is_exp)
        machine.hook(TB_CLEAR, lambda e: self._rec(("tb_clear", e.mu.reg_read(UC_X86_REG_ECX))), 0)
        machine.hook(TB_ADD, lambda e: self._rec(("tb_add", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0))), 1)
        machine.hook(FN_AD10, lambda e: self._rec(("ad10",)), 0)
        machine.hook(FN_9210, lambda e: self._rec(("9210",)), 0)
        machine.hook(FN_8560, lambda e: self._rec(("8560",)), 0)
        machine.hook(LIST_CLEAR, lambda e: self._rec(("list_clear",)), 0)
        machine.hook(IS_EXP, self._on_exp, 0)
        machine.hook(CLASSIC_NOTICE, lambda e: self._rec(("classic",)), 0)
        machine.hook(FN_8F70, lambda e: self._rec(("8f70",)), 0)

    def reset(self, is_exp):
        self.is_exp = is_exp
        self.log = []

    def _rec(self, item):
        self.log.append(item)
        return 0

    def _on_exp(self, e):
        self.log.append(("is_exp",))
        return self.is_exp


def predict(case):
    log = []
    if case["mode"] == 1:
        log.append(("tb_clear", case["tb"]))
        log.append(("tb_add", case["tb"], case["arg"], 0))
        log.append(("ad10",))
    elif case["mode"] in (0, 2, 3):
        log.append(("list_clear",))
        log.append(("is_exp",))
        if case["is_exp"] == 0:
            log.append(("classic",))
        log.append(("8f70",))
    log.append(("9210",))
    log.append(("8560",))
    return log, 0


MUTATIONS = {
    "flag_not_cleared": "leaves DAT_00779dd8 nonzero",
    "mode_1_skips_ad10": "mode 1 omits FUN_0043ad10",
    "mode_2_excluded": "mode 2 does not rebuild the character list",
    "classic_inverted": "adds classic notice when FUN_00408f20 returns nonzero",
    "mode_4_clears_list": "unknown mode 4 still clears the list",
}


def mutated_predict(name, case):
    log = []
    list_modes = (0, 3) if name == "mode_2_excluded" else ((0, 2, 3, 4) if name == "mode_4_clears_list" else (0, 2, 3))
    if case["mode"] == 1:
        log.append(("tb_clear", case["tb"]))
        log.append(("tb_add", case["tb"], case["arg"], 0))
        if name != "mode_1_skips_ad10":
            log.append(("ad10",))
    elif case["mode"] in list_modes:
        log.append(("list_clear",))
        log.append(("is_exp",))
        want_classic = (case["is_exp"] != 0) if name == "classic_inverted" else (case["is_exp"] == 0)
        if want_classic:
            log.append(("classic",))
        log.append(("8f70",))
    log.append(("9210",))
    log.append(("8560",))
    return log, (case["init_flag"] if name == "flag_not_cleared" else 0)


FIXED_CASES = [
    {"mode": 1, "arg": 0x1234, "tb": 0x5000, "is_exp": 0, "init_flag": 1},
    {"mode": 0, "arg": 0x1234, "tb": 0x5000, "is_exp": 0, "init_flag": 1},
    {"mode": 2, "arg": 0x1234, "tb": 0x5000, "is_exp": 1, "init_flag": 1},
    {"mode": 3, "arg": 0x1234, "tb": 0x5000, "is_exp": 0, "init_flag": 1},
    {"mode": 4, "arg": 0x1234, "tb": 0x5000, "is_exp": 0, "init_flag": 1},
]


def make_case(rng):
    return {
        "mode": rng.choice([0, 1, 2, 3, 4, 5]),
        "arg": rng.randrange(1 << 32),
        "tb": rng.randrange(0x1000, 0x20000, 4),
        "is_exp": rng.choice([0, 1]),
        "init_flag": rng.choice([0, 1, 0x99]),
    }


def run_case(machine, case):
    machine.w32(DAT_MODE, case["mode"])
    machine.w32(DAT_FLAG, case["init_flag"])
    machine.w32(DAT_TB, case["tb"])
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["is_exp"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["is_exp"])
    machine.call(FUNC, ecx=case["arg"], limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return rig.log, machine.r32(DAT_FLAG)


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x43ADB0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        got = run_case(machine, case)
        want = predict(case)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                if run_case(machine, case) != mutated_predict(name, case):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
