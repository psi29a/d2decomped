# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00498930 (belt_hover_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python belt_hover_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00498930

FUN_00498930 takes (EAX=x_arg, ECX=inv, EDX=y_arg) with plain RET and forwards
them to belt_hit_test_box (FUN_004987e0). If the returned slot is < 0 (signed)
it returns. Otherwise it reads cursor item via FUN_0063c1e0(inv) and checks
FUN_00468830() != 6 and != 8. If a cursor item is held, it stores slot into
DAT_0072235c, sets DAT_007bef94 = 1, clears DAT_007befac and DAT_007befa8, and
returns. Otherwise it queries inv_belt_slot_item (FUN_0063c7f0): a null item
clears all three flags; a non-null item sets DAT_007bef94 = 1 and, when it
differs from DAT_007befac, fetches its box via FUN_0045adf0 + belt_box_rect
(FUN_00660d10) and updates DAT_007befa8/DAT_007befac and tooltip coords
DAT_00722360 = rect.left + 0xe, DAT_00722364 = rect.top.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x498930
HIT_TEST = 0x4987E0
CURSOR_ITEM = 0x63C1E0
CURSOR_STATE = 0x468830
BELT_ITEM = 0x63C7F0
ITEM_SLOT = 0x45ADF0
BELT_BOX_RECT = 0x660D10
DAT_SLOT = 0x72235C
DAT_HOVER = 0x7BEF94
DAT_PREV = 0x7BEFAC
DAT_CUR = 0x7BEFA8
DAT_TIP_X = 0x722360
DAT_TIP_Y = 0x722364
DAT_BOX_A = 0x722354
DAT_BOX_B = 0x7A5218
LIMIT = 2000


class Rig:
    def __init__(self, machine, case):
        self.reset(case)
        machine.hook(HIT_TEST, self.on_hit, 1)
        machine.hook(CURSOR_ITEM, self.on_citem, 1)
        machine.hook(CURSOR_STATE, self.on_cstate, 0)
        machine.hook(BELT_ITEM, self.on_bitem, 2)
        machine.hook(ITEM_SLOT, self.on_islot, 0)
        machine.hook(BELT_BOX_RECT, self.on_rect, 4)

    def reset(self, case):
        self.case = case
        self.log = []

    def on_hit(self, e):
        self.log.append(("hit", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return self.case["slot"] & 0xFFFFFFFF

    def on_citem(self, e):
        self.log.append(("citem", e.arg(0)))
        return self.case["citem"]

    def on_cstate(self, e):
        self.log.append(("cstate",))
        return self.case["cstate"]

    def on_bitem(self, e):
        self.log.append(("bitem", e.arg(0), e.arg(1)))
        return self.case["bitem"]

    def on_islot(self, e):
        self.log.append(("islot", e.mu.reg_read(UC_X86_REG_ECX)))
        return self.case["islot"]

    def on_rect(self, e):
        self.log.append(("rect", e.arg(0), e.arg(1), e.arg(3)))
        ptr = e.arg(2)
        e.w32(ptr + 0, self.case["rx"])
        e.w32(ptr + 8, self.case["ry"])
        return 0


def predict(case):
    st = [case["init_slot"], case["init_hover"], case["init_prev"], case["init_cur"], case["init_tx"], case["init_ty"]]
    log = [("hit", case["inv"], case["y"], case["x"])]
    if case["slot"] < 0:
        return log, tuple(st)
    log.append(("citem", case["inv"]))
    log.append(("cstate",))
    if case["cstate"] == 6:
        return log, tuple(st)
    log.append(("cstate",))
    if case["cstate"] == 8:
        return log, tuple(st)
    if case["citem"] != 0:
        st[0], st[1], st[2], st[3] = case["slot"], 1, 0, 0
        return log, tuple(st)
    log.append(("bitem", case["inv"], case["slot"]))
    st[0] = case["slot"]
    if case["bitem"] == 0:
        st[1], st[2], st[3] = 0, 0, 0
        return log, tuple(st)
    st[1] = 1
    if case["bitem"] == case["init_prev"]:
        return log, tuple(st)
    log.append(("islot", case["bitem"]))
    log.append(("rect", case["box_a"], case["box_b"], case["islot"]))
    st[2] = case["bitem"]
    st[3] = case["bitem"]
    st[4] = (case["rx"] + 0xE) & 0xFFFFFFFF
    st[5] = case["ry"] & 0xFFFFFFFF
    return log, tuple(st)


MUTATIONS = {
    "cstate_6_not_skipped": "cursor state 6 does not return early",
    "cstate_8_not_skipped": "cursor state 8 does not return early",
    "same_item_updates_rect": "already-hovered item still queries belt_box_rect",
    "tip_x_no_offset": "tooltip x is written without +0xe",
    "empty_slot_leaves_hover": "empty belt slot leaves DAT_007bef94 unchanged",
}


def mutated_predict(name, case):
    st = [case["init_slot"], case["init_hover"], case["init_prev"], case["init_cur"], case["init_tx"], case["init_ty"]]
    log = [("hit", case["inv"], case["y"], case["x"])]
    if case["slot"] < 0:
        return log, tuple(st)
    log.append(("citem", case["inv"]))
    log.append(("cstate",))
    if case["cstate"] == 6 and name != "cstate_6_not_skipped":
        return log, tuple(st)
    log.append(("cstate",))
    if case["cstate"] == 8 and name != "cstate_8_not_skipped":
        return log, tuple(st)
    if case["citem"] != 0:
        st[0], st[1], st[2], st[3] = case["slot"], 1, 0, 0
        return log, tuple(st)
    log.append(("bitem", case["inv"], case["slot"]))
    st[0] = case["slot"]
    if case["bitem"] == 0:
        if name != "empty_slot_leaves_hover":
            st[1] = 0
        st[2], st[3] = 0, 0
        return log, tuple(st)
    st[1] = 1
    if case["bitem"] == case["init_prev"] and name != "same_item_updates_rect":
        return log, tuple(st)
    log.append(("islot", case["bitem"]))
    log.append(("rect", case["box_a"], case["box_b"], case["islot"]))
    st[2] = case["bitem"]
    st[3] = case["bitem"]
    st[4] = (case["rx"] if name == "tip_x_no_offset" else case["rx"] + 0xE) & 0xFFFFFFFF
    st[5] = case["ry"] & 0xFFFFFFFF
    return log, tuple(st)


FIXED_CASES = [
    {"inv": 0x1000, "x": 10, "y": 20, "slot": -1, "citem": 0, "cstate": 0, "bitem": 0x5000, "islot": 3, "rx": 100, "ry": 200, "box_a": 1, "box_b": 2, "init_slot": 9, "init_hover": 1, "init_prev": 0x4000, "init_cur": 0x4000, "init_tx": 11, "init_ty": 22},
    {"inv": 0x1000, "x": 10, "y": 20, "slot": 2, "citem": 0, "cstate": 6, "bitem": 0x5000, "islot": 3, "rx": 100, "ry": 200, "box_a": 1, "box_b": 2, "init_slot": 9, "init_hover": 0, "init_prev": 0, "init_cur": 0, "init_tx": 11, "init_ty": 22},
    {"inv": 0x1000, "x": 10, "y": 20, "slot": 2, "citem": 0, "cstate": 8, "bitem": 0x5000, "islot": 3, "rx": 100, "ry": 200, "box_a": 1, "box_b": 2, "init_slot": 9, "init_hover": 0, "init_prev": 0, "init_cur": 0, "init_tx": 11, "init_ty": 22},
    {"inv": 0x1000, "x": 10, "y": 20, "slot": 3, "citem": 0x6000, "cstate": 0, "bitem": 0, "islot": 0, "rx": 0, "ry": 0, "box_a": 1, "box_b": 2, "init_slot": 9, "init_hover": 0, "init_prev": 0x4000, "init_cur": 0x4000, "init_tx": 11, "init_ty": 22},
    {"inv": 0x1000, "x": 10, "y": 20, "slot": 4, "citem": 0, "cstate": 0, "bitem": 0, "islot": 0, "rx": 0, "ry": 0, "box_a": 1, "box_b": 2, "init_slot": 9, "init_hover": 1, "init_prev": 0x4000, "init_cur": 0x4000, "init_tx": 11, "init_ty": 22},
    {"inv": 0x1000, "x": 10, "y": 20, "slot": 5, "citem": 0, "cstate": 0, "bitem": 0x4000, "islot": 3, "rx": 100, "ry": 200, "box_a": 1, "box_b": 2, "init_slot": 9, "init_hover": 0, "init_prev": 0x4000, "init_cur": 0x4000, "init_tx": 11, "init_ty": 22},
    {"inv": 0x1000, "x": 10, "y": 20, "slot": 6, "citem": 0, "cstate": 0, "bitem": 0x5000, "islot": 3, "rx": 100, "ry": 200, "box_a": 1, "box_b": 2, "init_slot": 9, "init_hover": 0, "init_prev": 0x4000, "init_cur": 0x4000, "init_tx": 11, "init_ty": 22},
]


def make_case(rng):
    prev = rng.choice([0, 0x4000, 0x5000])
    return {
        "inv": rng.randrange(0x1000, 0x20000, 4),
        "x": rng.randrange(0, 800),
        "y": rng.randrange(0, 600),
        "slot": rng.choice([-1, 0, 1, 2, 7, 15]),
        "citem": rng.choice([0, 0, 0x6000]),
        "cstate": rng.choice([0, 0, 1, 6, 8]),
        "bitem": rng.choice([0, 0x4000, 0x5000, 0x7000]),
        "islot": rng.randrange(0, 16),
        "rx": rng.randrange(0, 800),
        "ry": rng.randrange(0, 600),
        "box_a": rng.randrange(0, 100),
        "box_b": rng.randrange(0, 100),
        "init_slot": rng.randrange(0, 16),
        "init_hover": rng.choice([0, 1]),
        "init_prev": prev,
        "init_cur": prev,
        "init_tx": rng.randrange(0, 800),
        "init_ty": rng.randrange(0, 600),
    }


def run_case(machine, case):
    machine.w32(DAT_SLOT, case["init_slot"])
    machine.w32(DAT_HOVER, case["init_hover"])
    machine.w32(DAT_PREV, case["init_prev"])
    machine.w32(DAT_CUR, case["init_cur"])
    machine.w32(DAT_TIP_X, case["init_tx"])
    machine.w32(DAT_TIP_Y, case["init_ty"])
    machine.w32(DAT_BOX_A, case["box_a"])
    machine.w32(DAT_BOX_B, case["box_b"])
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case)
        machine._oracle_rig = rig
    else:
        rig.reset(case)
    machine.call(FUNC, ecx=case["inv"], edx=case["y"], regs={"eax": case["x"]}, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    st = (
        machine.r32(DAT_SLOT),
        machine.r32(DAT_HOVER),
        machine.r32(DAT_PREV),
        machine.r32(DAT_CUR),
        machine.r32(DAT_TIP_X),
        machine.r32(DAT_TIP_Y),
    )
    return rig.log, st


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x498930)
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
