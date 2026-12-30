# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00594290 (cain_portal_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python cain_portal_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00594290

FUN_00594290 is Tristram Cain portal's InitFn 61 (ECX=ctx with [ctx]=game,
[ctx+4]=obj; plain RET). It sets the object's mode to 1 via FUN_00624690(obj,
1), then schedules event 7 for frame [game+0xa8] + 0x19 (25 frames) via
FUN_005417d0(ECX=game, EDX=obj, stack=(7, frame+25, 0, 0)).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x594290
SET_MODE = 0x624690
SCHED_EVENT = 0x5417D0
LIMIT = 1000


class Rig:
    def __init__(self, machine):
        self.reset()
        machine.hook(SET_MODE, self.on_mode, 2)
        machine.hook(SCHED_EVENT, self.on_ev, 4)

    def reset(self):
        self.log = []

    def on_mode(self, e):
        self.log.append(("mode", e.arg(0), e.arg(1)))
        return 0

    def on_ev(self, e):
        self.log.append((
            "ev",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        ))
        return 0


def predict(case, game):
    return [
        ("mode", case["obj"], 1),
        ("ev", game, case["obj"], 7, (case["frame"] + 0x19) & 0xFFFFFFFF, 0, 0),
    ]


MUTATIONS = {
    "mode_zero": "sets object mode to 0 instead of 1",
    "event_id_6": "schedules event 6 instead of 7",
    "delay_24": "schedules event at frame+24 instead of frame+25",
    "extra_nonzero": "passes nonzero third stack arg to FUN_005417d0",
    "skips_mode": "omits the FUN_00624690 call",
}


def mutated_predict(name, case, game):
    log = [] if name == "skips_mode" else [("mode", case["obj"], 0 if name == "mode_zero" else 1)]
    eid = 6 if name == "event_id_6" else 7
    delay = 24 if name == "delay_24" else 25
    extra = 1 if name == "extra_nonzero" else 0
    log.append(("ev", game, case["obj"], eid, (case["frame"] + delay) & 0xFFFFFFFF, extra, 0))
    return log


FIXED_CASES = [
    {"obj": 0x1000, "frame": 0},
    {"obj": 0x2000, "frame": 1000},
    {"obj": 0x3000, "frame": 0xFFFFFFF0},
]


def make_case(rng):
    return {
        "obj": rng.randrange(0x1000, 0x20000, 4),
        "frame": rng.randrange(0, 1 << 32),
    }


def run_case(machine, case):
    game = machine.alloc(0xB0)
    machine.w32(game + 0xA8, case["frame"])
    ctx = machine.alloc(8)
    machine.w32(ctx + 0, game)
    machine.w32(ctx + 4, case["obj"])
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine)
        machine._oracle_rig = rig
    else:
        rig.reset()
    machine.call(FUNC, ecx=ctx, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return game, rig.log


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x594290)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        game, got = run_case(machine, case)
        want = predict(case, game)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                game, got = run_case(machine, case)
                if got != mutated_predict(name, case, game):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
