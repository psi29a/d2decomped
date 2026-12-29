# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a9d70 (hotkeys_unbind_skill) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python hotkeys_unbind_skill.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a9d70

FUN_004a9d70 (0x004a9d70..0x004a9de2, 115 bytes) is stdcall(skill_rec, count)
with ret 8. For each of the 60 picker entries at 0x7c04e0..0x7c05cc equal to
the signed 16-bit skill id at [skill_rec], it scans the 16 hotkey slots
0x7c06c8..0x7c0704; whenever a slot equals that skill id and signed(count) <= 0,
it writes 0xffffffff to 0x7c06c8[slot], 0x7c07b8[slot], and 0x7c0768[slot], and
calls FUN_004786a0(cl=0x51, edx=(slot<<16)|0xffff, stack0=0xffffffff).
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
FUNC = 0x004A9D70
NOTIFY_FN = 0x004786A0
PICKER_BASE = 0x007C04E0
PICKER_LEN = 60
HK_SKILL = 0x007C06C8
HK_B = 0x007C07B8
HK_C = 0x007C0768
HK_LEN = 16
LIMIT = 40000


class Rig:
    def __init__(self, machine):
        self.notifies = []
        machine.hook(NOTIFY_FN, self._on_notify, 1)

    def reset(self):
        self.notifies = []

    def _on_notify(self, e):
        cl = e.mu.reg_read(UC_X86_REG_ECX) & 0xFF
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        arg0 = e.arg(0)
        self.notifies.append((cl, edx, arg0))
        return 0


def run_case(machine, rig, case):
    rig.reset()
    rec = machine.alloc(0x10)
    machine.mu.mem_write(rec, struct.pack("<h", case["skill_id"]))
    for i, v in enumerate(case["picker"]):
        machine.w32(PICKER_BASE + 4 * i, v)
    for i in range(HK_LEN):
        machine.w32(HK_SKILL + 4 * i, case["hk_skill"][i])
        machine.w32(HK_B + 4 * i, case["hk_b"][i])
        machine.w32(HK_C + 4 * i, case["hk_c"][i])
    machine.call(FUNC, rec, case["count"] & 0xFFFFFFFF, limit=LIMIT, require_return=True)
    hk_skill_out = [machine.r32(HK_SKILL + 4 * i) for i in range(HK_LEN)]
    hk_b_out = [machine.r32(HK_B + 4 * i) for i in range(HK_LEN)]
    hk_c_out = [machine.r32(HK_C + 4 * i) for i in range(HK_LEN)]
    return hk_skill_out, hk_b_out, hk_c_out, rig.notifies


def predict(case):
    sid = case["skill_id"] & 0xFFFFFFFF
    hk_s = [v & 0xFFFFFFFF for v in case["hk_skill"]]
    hk_b = [v & 0xFFFFFFFF for v in case["hk_b"]]
    hk_c = [v & 0xFFFFFFFF for v in case["hk_c"]]
    notifies = []
    for pv in case["picker"]:
        pv32 = pv & 0xFFFFFFFF
        if pv32 != sid:
            continue
        for slot in range(HK_LEN):
            if hk_s[slot] == pv32 and case["count"] <= 0:
                hk_s[slot] = 0xFFFFFFFF
                hk_b[slot] = 0xFFFFFFFF
                hk_c[slot] = 0xFFFFFFFF
                notifies.append((0x51, (slot << 16) | 0xFFFF, 0xFFFFFFFF))
    return hk_s, hk_b, hk_c, notifies


def mutated_predict(name, case):
    sid = (case["skill_id"] & 0xFFFF) if name == "zero_extend_id" else (case["skill_id"] & 0xFFFFFFFF)
    hk_s = [v & 0xFFFFFFFF for v in case["hk_skill"]]
    hk_b = [v & 0xFFFFFFFF for v in case["hk_b"]]
    hk_c = [v & 0xFFFFFFFF for v in case["hk_c"]]
    notifies = []
    for pv in case["picker"]:
        pv32 = pv & 0xFFFFFFFF
        if pv32 != sid:
            continue
        for slot in range(HK_LEN):
            cond = (
                case["count"] < 0 if name == "count_zero_skips"
                else True if name == "count_ignored"
                else case["count"] <= 0
            )
            if hk_s[slot] == pv32 and cond:
                hk_s[slot] = 0xFFFFFFFF
                if name != "skip_hk_b":
                    hk_b[slot] = 0xFFFFFFFF
                if name != "skip_hk_c":
                    hk_c[slot] = 0xFFFFFFFF
                edx = ((slot << 16) | 0xFFFE) if name == "wrong_notify_edx" else ((slot << 16) | 0xFFFF)
                notifies.append((0x51, edx, 0xFFFFFFFF))
    return hk_s, hk_b, hk_c, notifies


MUTATIONS = {
    "zero_extend_id": "skill_id zero-extended instead of sign-extended from int16",
    "count_zero_skips": "count == 0 skips unbinding instead of count <= 0",
    "count_ignored": "positive count still unbinds hotkeys",
    "skip_hk_b": "array 0x7c07b8 not cleared",
    "skip_hk_c": "array 0x7c0768 not cleared",
    "wrong_notify_edx": "FUN_004786a0 receives wrong EDX slot encoding",
}


def base_case(skill_id, count, picker_hits, hk_hits):
    picker = [0x1234] * PICKER_LEN
    for idx in picker_hits:
        picker[idx] = skill_id & 0xFFFFFFFF
    hk_s = [0x5678] * HK_LEN
    for idx in hk_hits:
        hk_s[idx] = skill_id & 0xFFFFFFFF
    return {
        "skill_id": skill_id,
        "count": count,
        "picker": picker,
        "hk_skill": hk_s,
        "hk_b": [0x100 + i for i in range(HK_LEN)],
        "hk_c": [0x200 + i for i in range(HK_LEN)],
    }


FIXED_CASES = [
    base_case(42, 0, [0, 59], [0, 7, 15]),       # count == 0 unbinds
    base_case(42, -3, [10], [3]),                 # negative count unbinds
    base_case(42, 1, [5], [2, 8]),                # positive count keeps bindings
    base_case(-2, 0, [1], [4]),                   # negative int16 sign-extends to 0xfffffffe
    base_case(99, 0, [], [0, 1]),                 # not in picker: untouched
]


def make_case(rng):
    sid = rng.choice([-10, -2, 0, 1, 36, 120, 300])
    count = rng.choice([-5, -1, 0, 1, 2, 10])
    p_hits = rng.sample(range(PICKER_LEN), rng.randint(0, 3))
    h_hits = rng.sample(range(HK_LEN), rng.randint(0, 4))
    return base_case(sid, count, p_hits, h_hits)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=25)
    ap.add_argument("--seed", type=int, default=468)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    if not args.exe or not Path(args.exe).is_file():
        raise SystemExit("pass --exe /path/to/Game.exe")
    if sha256(args.exe) != GAME_SHA256:
        raise SystemExit("unexpected Game.exe sha256")

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    machine = emu.Emu(args.exe)
    rig = Rig(machine)
    actuals = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, rig, case)
        exp = predict(case)
        actuals.append((case, actual))
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c) != a for c, a in actuals):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: hotkeys_unbind_skill ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
