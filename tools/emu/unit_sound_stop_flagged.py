# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004ca9c0 (unit_sound_stop_flagged) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_sound_stop_flagged.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ca9c0

FUN_004ca9c0 runs the stop-sound entry over a unit's active-sound list. ECX the unit, EDX the
flag, plain RET. A null unit takes the fatal line-0xc2c assert block (not exercised here); a
valid unit reads the list head at [unit+0x78] (structs.tsv: sound_nodes, the head of the
unit's active-sound-node list) and, when it is null, returns 0 without touching anything else.
With a head it walks the chain (each node holds the key at +0 and the next pointer at +4, both
read before the call, so a call that unlinks the node is safe): it pushes the flag, puts the
unit in EDX and the key in ECX and calls the stop-sound entry FUN_004ba790(key, unit, flag),
which collision.md "Five unit sound-field accessors (batch 25)" and the sound_nodes row
describe. The function stores nothing: both paths return EAX 0, on the walk path ECX ends on
the last node's key and EDX on the unit, on the empty path ECX stays on the unit and EDX keeps
the flag. Callers: the disposal dispatcher FUN_00465870 at four sites (0x46589e flag 0,
0x4658e2 and 0x46590f and 0x46594f flag 1; XrefsTo 2026-12-17).

The stop-sound entry is hooked, so this test supplies its values. Observations are the returned
EAX, the ordered hook log with each argument, the +0x78 word after the call and the registers
after the return (EBX/ESI/EDI kept). Fixed cases walk chains of three, one, two, five and four
nodes and the empty list, with flags 0, 1 and 0xFFFFFFFF; each planted defect diverges on at
least one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4CA9C0
STOP_SOUND = 0x4BA790         # FUN_004ba790(ECX key, EDX unit, stack flag): the stop-sound entry
LIST_FIELD = 0x78             # sound_nodes, the active-sound list head
LIMIT = 2000
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED


class CaseFailure(Exception):
    pass


class Rig:
    """Runs one scripted case against the hooked stop-sound entry."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        machine.hook(STOP_SOUND, self.on_stop, 1)

    def on_stop(self, e):
        self.log.append(("stop", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                         e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF, e.arg(0) & 0xFFFFFFFF))
        return 0


def build(machine, spec):
    """Script one case: a unit with a node chain at +0x78, each node a distinct key."""
    unit = machine.alloc(0x200)
    nodes = []
    for _i in range(spec["nodes"]):
        nodes.append(machine.alloc(8))
    pairs = []
    for i, node in enumerate(nodes):
        key = 0x510000 + 0x111 * i
        nxt = nodes[i + 1] if i + 1 < len(nodes) else 0
        machine.w32(node, key)
        machine.w32(node + 4, nxt)
        pairs.append((key, nxt))
    head = nodes[0] if nodes else 0
    machine.w32(unit + LIST_FIELD, head)
    return {"unit": unit, "nodes": nodes, "head": head, "pairs": pairs,
            "flag": spec["flag"] & 0xFFFFFFFF}


def predict(case, mutation):
    """What a model of this function produces for one case; `mutation` bends the logic and must
    diverge on some fixed case. Returns (eax, log, ecx_end, edx_end, head_word)."""
    if case["head"] == 0:
        log = [("stop", 0, case["unit"], case["flag"])] if mutation == "null_head_still_calls" else []
        return (0, log, case["unit"], case["flag"], 0)
    log = []
    for i, (key, _nxt) in enumerate(case["pairs"]):
        used = case["pairs"][0][0] if (mutation == "second_call_reuses_first_key" and i > 0) else key
        flag = 0 if mutation == "flag_dropped" else case["flag"]
        entry = ("stop", used, case["unit"], flag)
        if mutation == "key_unit_swapped":
            entry = ("stop", case["unit"], used, flag)
        log.append(entry)
    if mutation == "first_node_skipped" and log:
        log = log[1:]
    if mutation == "last_node_skipped" and log:
        log = log[:-1]
    eax = case["head"] if mutation == "eax_is_head" else 0
    ecx_end = case["unit"] if mutation == "ecx_end_is_unit" else case["pairs"][-1][0]
    edx_end = case["flag"] if mutation == "edx_end_is_flag" else case["unit"]
    head = 0 if mutation == "head_cleared" else case["head"]
    return (eax, log, ecx_end, edx_end, head)


def check(rig, case, mutation=None):
    want = predict(case, mutation)
    machine = rig.machine
    rig.log = []
    eax = machine.call(ADDR, ecx=case["unit"], edx=case["flag"], limit=LIMIT,
                       regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    got = (eax & 0xFFFFFFFF, list(rig.log),
           machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
           machine.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
           machine.r32(case["unit"] + LIST_FIELD))
    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run did not return to its caller (eip {machine.mu.reg_read(UC_X86_REG_EIP):08x})")
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != base:
        diffs.append(f"stack pointer after return: got {machine.mu.reg_read(UC_X86_REG_ESP):#010x}, want {base:#010x}")
    if got[0] != want[0]:
        diffs.append(f"eax: got {got[0]:#010x}, model says {want[0]:#010x}")
    if got[1] != want[1]:
        diffs.append(f"calls: got {got[1]}, model says {want[1]}")
    if got[2] != want[2]:
        diffs.append(f"ecx: got {got[2]:#010x}, model says {want[2]:#010x}")
    if got[3] != want[3]:
        diffs.append(f"edx: got {got[3]:#010x}, model says {want[3]:#010x}")
    if got[4] != want[4]:
        diffs.append(f"[unit+{LIST_FIELD:#x}]: got {got[4]:#010x}, model says {want[4]:#010x}")
    for register, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP)):
        after = machine.mu.reg_read(register) & 0xFFFFFFFF
        if after != keep:
            diffs.append(f"register {register:#x}: got {after:#010x}, expected {keep:#010x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: chains of three, one, two, five and four nodes, the empty list twice, with
# flags 0, 1 and 0xFFFFFFFF.
FIXED_CASES = [
    {"nodes": 3, "flag": 1},
    {"nodes": 1, "flag": 0},
    {"nodes": 0, "flag": 1},
    {"nodes": 2, "flag": 0},
    {"nodes": 0, "flag": 0},
    {"nodes": 5, "flag": 1},
    {"nodes": 4, "flag": 0xFFFFFFFF},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("flag_dropped", "the stop-sound entry gets flag 0 instead of the EDX flag"),
    ("key_unit_swapped", "the entry gets the unit in ECX and the key in EDX"),
    ("first_node_skipped", "the walk starts at the second node"),
    ("last_node_skipped", "the last node of the chain is skipped"),
    ("second_call_reuses_first_key", "calls after the first one reuse the first key"),
    ("null_head_still_calls", "the empty list still runs one stop-sound call"),
    ("eax_is_head", "the walk path returns the list head instead of 0"),
    ("ecx_end_is_unit", "ECX ends on the unit after the walk"),
    ("edx_end_is_flag", "EDX ends on the flag after the walk"),
    ("head_cleared", "the +0x78 head word is zeroed by the walk"),
]


def random_case(rng):
    return {"nodes": rng.randrange(0, 7),
            "flag": rng.choice((0, 1, 2, 0xFFFFFFFF, rng.randrange(0, 0x1_0000_0000)))}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    rig = Rig(machine)
    for case_index, spec in enumerate(cases):
        case = build(machine, spec)
        try:
            check(rig, case)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            case = build(machine, spec)
            try:
                check(rig, case, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()
