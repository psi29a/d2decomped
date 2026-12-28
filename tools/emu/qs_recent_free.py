# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006bf320 (qs_recent_free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python qs_recent_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006bf320

FUN_006bf320 (0x006bf320..0x006bf36d, 78 bytes) takes the QServer object in EDI.
It enters the critical section at [EDI+0x854], walks the singly linked list at
[EDI+0x84c] (next pointer at [node+0xc]), frees each node via FUN_0040b3c0 with
(ecx=node, edx=0x6fc460, stack=[0x9b0, 0]), clears [EDI+0x84c] to 0, and leaves
the critical section at [EDI+0x854].
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006BF320
FREE_FN = 0x0040B3C0
IAT_ENTER_CS = 0x006CC218
IAT_LEAVE_CS = 0x006CC214
TAG_STR = 0x006FC460
TAG_LINE = 0x9B0
LIST_OFF = 0x84C
CS_OFF = 0x854
LIMIT = 4000


class Rig:
    def __init__(self, machine):
        self.events = []
        enter_stub = machine.r32(IAT_ENTER_CS)
        leave_stub = machine.r32(IAT_LEAVE_CS)
        machine.slots[enter_stub] = ("EnterCriticalSection", self._on_enter)
        machine.slots[leave_stub] = ("LeaveCriticalSection", self._on_leave)
        machine.hook(FREE_FN, self._on_free, 2)

    def reset(self):
        self.events = []

    def _on_enter(self, e):
        self.events.append(("enter", e.arg(0)))
        return 0, 1

    def _on_leave(self, e):
        self.events.append(("leave", e.arg(0)))
        return 0, 1

    def _on_free(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("free", ecx, edx, e.arg(0), e.arg(1)))
        return 0


def run_case(machine, rig, case):
    rig.reset()
    obj = machine.alloc(0x900)
    nodes = []
    for _ in range(case["n_nodes"]):
        nodes.append(machine.alloc(0x20))
    for i, node in enumerate(nodes):
        nxt = nodes[i + 1] if i + 1 < len(nodes) else 0
        machine.w32(node + 0xC, nxt)
    head = nodes[0] if nodes else 0
    machine.w32(obj + LIST_OFF, head)
    machine.call(FUNC, regs={"edi": obj}, limit=LIMIT, require_return=True)
    head_after = machine.r32(obj + LIST_OFF)
    return {"events": rig.events, "head_after": head_after, "obj": obj, "nodes": nodes}


def predict(obj, nodes):
    events = [("enter", obj + CS_OFF)]
    for node in nodes:
        events.append(("free", node, TAG_STR, TAG_LINE, 0))
    events.append(("leave", obj + CS_OFF))
    return events, 0


def mutated_predict(name, obj, nodes):
    events = []
    if name != "no_enter_cs":
        events.append(("enter", obj + CS_OFF))
    if name == "skip_free":
        pass
    elif name == "only_first_node":
        for node in nodes[:1]:
            events.append(("free", node, TAG_STR, TAG_LINE, 0))
    elif name == "wrong_line_tag":
        for node in nodes:
            events.append(("free", node, TAG_STR, TAG_LINE + 1, 0))
    else:
        for node in nodes:
            events.append(("free", node, TAG_STR, TAG_LINE, 0))
    if name != "no_leave_cs":
        events.append(("leave", obj + CS_OFF))
    head_after = (nodes[0] if nodes else 0) if name == "head_not_cleared" else 0
    return events, head_after


MUTATIONS = {
    "no_enter_cs": "EnterCriticalSection is not called",
    "no_leave_cs": "LeaveCriticalSection is not called",
    "head_not_cleared": "head pointer at +0x84c is not zeroed",
    "skip_free": "list nodes are never freed",
    "only_first_node": "only the first node is freed instead of walking +0xc",
    "wrong_line_tag": "free call passes wrong source line number",
}

FIXED_CASES = [
    {"n_nodes": 0},
    {"n_nodes": 1},
    {"n_nodes": 3},
    {"n_nodes": 5},
]


def make_case(rng):
    return {"n_nodes": rng.choice([0, 1, 2, 3, 4, 6])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=466)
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
    results = []
    fails = []
    for idx, case in enumerate(cases):
        got = run_case(machine, rig, case)
        exp = predict(got["obj"], got["nodes"])
        actual = (got["events"], got["head_after"])
        results.append((got, actual))
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            caught = False
            for got, actual in results:
                if mutated_predict(mname, got["obj"], got["nodes"]) != actual:
                    caught = True
                    break
            if not caught:
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: qs_recent_free ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
