# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00472c80 (rain_splash_tick) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python rain_splash_tick.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00472c80

FUN_00472c80 (0x00472c80..0x00472d08, 137 bytes) takes no argument
(plain RET). It walks the rain splash list of the manager DAT_007a89fc: count
+0x110, entries of 0x18 bytes at +0x11c, from index 0 through the count
inclusive. An entry whose word +0 is 0 is skipped. When FUN_004f51d0()
is 0 the entry's x +4 and y +8 move by -DAT_007a0678 and -DAT_007a067c.
Its wait +0x14 drops by 1; while that stays above 0 the entry is done.
Otherwise its frame +0x10 grows by 1, the wait becomes 2, and when the
frame is not below the frame count 0x007a89c8[kind +0xc] the entry is
removed with FUN_006bccd0(manager, index << 16).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 715
NAME = "rain_splash_tick"

FUNC = 0x00472c80
ENTRY_REMOVE = 0x006BCCD0
MANAGER_PTR = 0x007a89fc
FRAME_COUNTS = 0x007a89c8
SHIFT_X = 0x007A0678
SHIFT_Y = 0x007A067C
HELD_A = 0x0072DA48
HELD_B = 0x0072DA4C
ENTRY = 0x18


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.manager = machine.alloc(0x140)
        self.entries = machine.alloc(ENTRY * 8)
        machine.hook(ENTRY_REMOVE, self._remove, 0)

    def _remove(self, engine):
        self.calls.append((engine.mu.reg_read(UC_X86_REG_ECX) == self.manager,
                           engine.mu.reg_read(UC_X86_REG_EDX)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def read_entries(machine, base, count):
    out = []
    for i in range(count + 1):
        a = base + ENTRY * i
        out.append((machine.r16(a), machine.r32(a + 4), machine.r32(a + 8), machine.r32(a + 0xC),
                    machine.s32(a + 0x10), machine.s32(a + 0x14)))
    return out


def run_case(machine, case):
    rig = RIG
    rig.calls = []
    machine.w32(MANAGER_PTR, rig.manager)
    machine.w32(rig.manager + 0x110, case["count"] & 0xFFFFFFFF)
    machine.w32(rig.manager + 0x11C, rig.entries)
    machine.w32(SHIFT_X, case["sx"])
    machine.w32(SHIFT_Y, case["sy"])
    machine.w32(HELD_A, 1 if case["held"] else 0)
    machine.w32(HELD_B, 1)
    for k in range(4):
        machine.w32(FRAME_COUNTS + 4 * k, case["limits"][k])
    for i, e in enumerate(case["entries"]):
        a = rig.entries + ENTRY * i
        machine.mu.mem_write(a, bytes(ENTRY))
        machine.mu.mem_write(a, e["active"].to_bytes(2, "little"))
        machine.w32(a + 4, e["x"])
        machine.w32(a + 8, e["y"])
        machine.w32(a + 0xC, e["kind"])
        machine.w32(a + 0x10, e["frame"])
        machine.w32(a + 0x14, e["wait"])
    machine.call(FUNC, limit=LIMIT, require_return=True)
    n = max(case["count"], 0)
    return rig.calls, read_entries(machine, rig.entries, n)


def signed(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def model(case, reset=2, inclusive=True):
    entries = [dict(e) for e in case["entries"]]
    calls = []
    count = signed(case["count"])
    if count >= 0:
        last = count if inclusive else count - 1
        for i in range(last + 1):
            e = entries[i]
            if e["active"] == 0:
                continue
            if not case["held"]:
                e["x"] = (e["x"] - case["sx"]) & 0xFFFFFFFF
                e["y"] = (e["y"] - case["sy"]) & 0xFFFFFFFF
            e["wait"] = signed(e["wait"] - 1)
            if e["wait"] > 0:
                continue
            e["frame"] = signed(e["frame"] + 1)
            e["wait"] = reset
            if e["frame"] < signed(case["limits"][e["kind"]]):
                continue
            calls.append((True, (i << 16) & 0xFFFFFFFF))
    n = max(count, 0)
    out = []
    for e in entries[:n + 1]:
        out.append((e["active"], e["x"], e["y"], e["kind"], signed(e["frame"]), signed(e["wait"])))
    return calls, out


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "wait_reset_1":
        return model(case, reset=1)
    if name == "count_exclusive":
        return model(case, inclusive=False)
    if name == "held_inverted":
        return model(dict(case, held=not case["held"]))
    if name == "frame_limit_strict":
        calls, out = model(case)
        alt_calls = []
        count = signed(case["count"])
        # recompute removals with frame > limit, using the recorded calls is not enough:
        entries = [dict(e) for e in case["entries"]]
        if count >= 0:
            for i in range(count + 1):
                e = entries[i]
                if e["active"] == 0:
                    continue
                wait = signed(e["wait"] - 1)
                if wait > 0:
                    continue
                frame = signed(e["frame"] + 1)
                if frame <= signed(case["limits"][e["kind"]]):
                    continue
                alt_calls.append((True, (i << 16) & 0xFFFFFFFF))
        return alt_calls, out
    raise ValueError(name)


MUTATIONS = {
    "wait_reset_1": "wait reset to 1 instead of 2",
    "count_exclusive": "last index count not processed",
    "held_inverted": "scroll applied only while held",
    "frame_limit_strict": "entry removed only past the frame count",
}


def entry(active=1, x=100, y=200, kind=0, frame=0, wait=3):
    return {"active": active, "x": x, "y": y, "kind": kind, "frame": frame, "wait": wait}


FIXED_CASES = [
    {"count": 0, "sx": 3, "sy": 4, "held": False, "limits": [4, 4, 4, 4],
     "entries": [entry(), entry(active=0)]},
    {"count": 1, "sx": 3, "sy": 4, "held": True, "limits": [4, 2, 4, 4],
     "entries": [entry(wait=1, frame=1, kind=1), entry(wait=1, frame=3), entry()]},
    {"count": 2, "sx": 1, "sy": 2, "held": False, "limits": [1, 4, 4, 4],
     "entries": [entry(wait=1), entry(active=0, wait=1), entry(wait=2, kind=2), entry()]},
    {"count": -1, "sx": 1, "sy": 2, "held": False, "limits": [4, 4, 4, 4],
     "entries": [entry(wait=1), entry()]},
    {"count": 0, "sx": 5, "sy": 6, "held": False, "limits": [4, 4, 4, 4],
     "entries": [entry(wait=0), entry()]},
]


def make_case(rng):
    count = rng.choice([-1, 0, 1, 2, 3])
    entries = [entry(active=rng.choice([0, 1, 1, 1]), x=rng.randrange(0, 500), y=rng.randrange(0, 500),
                     kind=rng.randrange(0, 4), frame=rng.randrange(0, 4), wait=rng.randrange(0, 4))
               for _ in range(5)]
    return {"count": count, "sx": rng.randrange(0, 8), "sy": rng.randrange(0, 8),
            "held": rng.random() < 0.4, "limits": [rng.randrange(1, 5) for _ in range(4)],
            "entries": entries}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=SEED)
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
    setup(machine)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        try:
            actual = run_case(machine, case)
        except RuntimeError as err:
            fails.append(f"case {idx}: {err}")
            results.append(None)
            continue
        results.append(actual)
        exp = predict(case)
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, case) != actual
                       for case, actual in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
