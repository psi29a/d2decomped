# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00571f40 (unit_msg_queue_free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_msg_queue_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00571f40

FUN_00571f40 frees a unit's outbound message queue. ECX the unit, plain RET. It reads the list
head at [unit+0xec]; a null head jumps straight to the epilogue, leaving [unit+0xec], [unit+0xf0]
and the incoming EAX untouched. With a head it loops over the chain (each node's first dword is
the next node): the three words 0x6e1534 (the ".\\UNIT\\SUnitMsg.cpp" tag string), 0x3ce and 0
are pushed, FUN_004dc0b0 (the bare-ret pool getter, EAX = [unit+8], 0 for a null unit) runs with
ECX the unit and leaves the three words pending, then FUN_0040b480 (the pool free, RET 0xc,
which consumes them) runs with ECX the pool answer and EDX the node; the next pointer is read
before the free. After the loop EAX is zeroed and both [unit+0xf0] and [unit+0xec] are set to 0.
net-packets.md "The server's per-unit outbound queue" calls this SERVER_UnitQueuePacketFree over
the pMsgFirst / pMsgLast pair.

Both callees are hooked, so this test supplies the values. Observations are the returned EAX,
the ordered hook log with each argument, the two unit words after the call and the registers
after the return (EBX/ESI/EDI kept; on the walk path ECX ends on the pool answer and EDX on the
last freed node). Fixed cases walk chains of three, one, two, four and five nodes, the null head
with a dirty +0xf0 and the clean empty unit; each planted defect diverges on at least one of
them.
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
ADDR = 0x571F40
POOL_GET = 0x4DC0B0           # FUN_004dc0b0(ECX unit) -> EAX [unit+8], bare ret: args stay pending
POOL_FREE = 0x40B480          # FUN_0040b480(ECX pool, EDX node, tag, line, 0): RET 0xc
HEAD_FIELD = 0xEC             # pMsgFirst
LAST_FIELD = 0xF0             # pMsgLast
TAG = 0x6E1534                # ".\UNIT\SUnitMsg.cpp"
LINE = 0x3CE
LIMIT = 2000
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
EAX_KEEP = 0xE41E41E4
JUNK_LAST = 0xDEADF00D


class CaseFailure(Exception):
    pass


class Rig:
    """Runs one scripted case against the hooked callees."""

    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.log = []
        # The getter leaves its three stack words pending; the free consumes them (RET 0xc).
        machine.hook(POOL_GET, self.on_pool, 0)
        machine.hook(POOL_FREE, self.on_free, 3)

    def on_pool(self, e):
        self.log.append(("pool", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                         e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF, e.arg(2) & 0xFFFFFFFF))
        return self.case["pool"]

    def on_free(self, e):
        self.log.append(("free", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                         e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
                         e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF, e.arg(2) & 0xFFFFFFFF))
        return 1


def build(machine, spec):
    """Script one case: a unit with a node chain at +0xec and a preset +0xf0."""
    unit = machine.alloc(0x200)
    nodes = []
    for _ in range(spec["nodes"]):
        nodes.append(machine.alloc(8))
    for i, node in enumerate(nodes):
        machine.w32(node, nodes[i + 1] if i + 1 < len(nodes) else 0)
    head = nodes[0] if nodes else 0
    pool = machine.alloc(0x40) if spec["pool"] is True else (spec["pool"] & 0xFFFFFFFF)
    machine.w32(unit + HEAD_FIELD, head)
    machine.w32(unit + LAST_FIELD, spec["last"])
    machine.w32(unit + 8, pool)
    return {"unit": unit, "nodes": nodes, "head": head, "pool": pool, "last": spec["last"]}


def predict(case, mutation):
    """What a model of this function produces for one case; `mutation` bends the logic and must
    diverge on some fixed case. Returns (eax, log, last_word, head_word, ecx_end, edx_end)."""
    if case["head"] == 0:
        eax = 0 if mutation == "eax_zero_on_null_path" else EAX_KEEP
        last = 0 if mutation == "head_null_zeroes_fields" else case["last"]
        return (eax, [], last, 0, case["unit"], EDI_KEEP)
    nodes = list(case["nodes"])
    if mutation == "first_node_skipped" and nodes:
        nodes = nodes[1:]
    if mutation == "skip_last_node" and nodes:
        nodes = nodes[:-1]
    log = []
    for node in nodes:
        pool_ecx = case["head"] if mutation == "pool_ecx_is_head" else case["unit"]
        tag = 0x6EB534 if mutation == "tag_wrong" else TAG
        line = 0x3CF if mutation == "line_wrong" else LINE
        log.append(("pool", pool_ecx, tag, line, 0))
        free_ecx = case["unit"] if mutation == "free_ecx_is_unit" else case["pool"]
        log.append(("free", free_ecx, node, tag, line, 0))
    last = case["last"] if mutation == "last_field_only" else 0
    head = case["head"] if mutation == "last_field_kept" else 0
    edx_end = nodes[-1] if nodes else 0
    return (0, log, last, head, case["pool"], edx_end)


def check(rig, case, mutation=None):
    want = predict(case, mutation)
    machine = rig.machine
    rig.case = case
    rig.log = []
    eax = machine.call(ADDR, ecx=case["unit"], edx=EDI_KEEP, limit=LIMIT,
                       regs={"eax": EAX_KEEP, "ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    got = (eax & 0xFFFFFFFF, list(rig.log),
           machine.r32(case["unit"] + LAST_FIELD), machine.r32(case["unit"] + HEAD_FIELD),
           machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
           machine.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF)
    names = ("eax", "calls", f"[unit+{LAST_FIELD:#x}]", f"[unit+{HEAD_FIELD:#x}]", "ecx", "edx")
    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run did not return to its caller (eip {machine.mu.reg_read(UC_X86_REG_EIP):08x})")
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != base:
        diffs.append(f"stack pointer after return: got {machine.mu.reg_read(UC_X86_REG_ESP):#010x}, want {base:#010x}")
    for index, name in enumerate(names):
        if got[index] != want[index]:
            if name == "calls":
                diffs.append(f"calls: got {got[index]}, model says {want[index]}")
            else:
                diffs.append(f"{name}: got {got[index]:#010x}, model says {want[index]:#010x}")
    for register, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP)):
        after = machine.mu.reg_read(register) & 0xFFFFFFFF
        if after != keep:
            diffs.append(f"register {register:#x}: got {after:#010x}, expected {keep:#010x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: chains of three, one, two, four and five nodes, the null head with a dirty
# +0xf0, and the clean empty unit.
FIXED_CASES = [
    {"nodes": 3, "last": JUNK_LAST, "pool": True},
    {"nodes": 1, "last": 0, "pool": True},
    {"nodes": 0, "last": JUNK_LAST, "pool": True},
    {"nodes": 2, "last": 0xB03BA005, "pool": 0x12345678},
    {"nodes": 0, "last": 0, "pool": True},
    {"nodes": 4, "last": JUNK_LAST, "pool": True},
    {"nodes": 5, "last": 0, "pool": True},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("head_null_zeroes_fields", "the null head also zeroes +0xec and +0xf0"),
    ("eax_zero_on_null_path", "the null head path answers 0 instead of keeping EAX"),
    ("last_field_only", "the +0xf0 word keeps its value"),
    ("last_field_kept", "the +0xec head word keeps its value"),
    ("free_ecx_is_unit", "the free gets the unit in ECX instead of the pool answer"),
    ("pool_ecx_is_head", "the pool getter gets the head instead of the unit"),
    ("skip_last_node", "the last node of the chain is not freed"),
    ("first_node_skipped", "the walk starts at the second node"),
    ("tag_wrong", "the debug tag word is the Path.cpp one"),
    ("line_wrong", "the debug line word is 0x3cf"),
]


def random_case(rng):
    return {"nodes": rng.randrange(0, 7),
            "last": rng.choice((0, rng.randrange(1, 0x1_0000_0000))),
            "pool": rng.choice((True, rng.randrange(1, 0x1_0000_0000)))}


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
