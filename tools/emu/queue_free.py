# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/D2QSQueue.cpp's drain: FUN_006c1f80.

Run: cd tools/emu && .venv/bin/python queue_free.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c1f80

`FUN_006c1f80` (67 bytes, 0x6c1f80..0x6c1fc2) empties the queue:

    006c1f84  MOV EDI,[ESI + 0x1c]             ; the head
    006c1f89  JE  0x6c1fab                     ; nothing to free
    006c1f90  MOV ECX,[ESI + 0x1c]             ; the node to free
    006c1f93  MOV EDI,[EDI + 4]                ; its successor, read before the free
    006c1f96  PUSH 0 / PUSH 0x27 / MOV EDX,0x6fc88c
    006c1f9f  CALL 0x40b3c0                    ; SMemFree(node)
    006c1fa4  TEST EDI,EDI ; MOV [ESI + 0x1c],EDI ; JNE 0x6c1f90
    006c1fab  MOV dword ptr [ESI + 0x20],0     ; the tail
    006c1fb2  MOV dword ptr [ESI + 0x1c],0     ; the head
    006c1fb9  LEA ESI,[ESI + 4] ; PUSH ESI ; CALL dword ptr [0x6cc1fc]   ; DeleteCriticalSection

The body walks the chain from the head, frees each node once, then clears the
tail, clears the head and deletes the section at `+0x4`.  It takes no lock and
does not touch the flag at `+0`: the caller is expected to be alone with the
queue when it drains it.
"""
import sys

import _queue_rig as rig

FUNC = 0x6C1F80
NAME = "queue_free"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

MUTATIONS = (
    "free_tail_first",
    "no_delete",
    "delete_first",
    "keep_head",
    "keep_tail",
    "free_the_queue",
    "double_free",
    "delete_the_flag",
    "stop_one_early",
    "clear_only_head",
)


class Model:
    """Every node freed once from the head, head and tail zeroed, the section deleted."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        self.queue = case.answers["queue"]
        return self.body(case)

    def body(self, case):
        chain = list(case.chain)
        calls = []
        if self.defect == "free_tail_first":
            chain.reverse()
        if self.defect == "stop_one_early":
            chain = chain[:-1]
        if self.defect == "delete_first":
            calls.append(("DELETE", self.section()))
        for node in chain:
            calls.append(("FREE", self.queue if self.defect == "free_the_queue" else node))
            if self.defect == "double_free":
                calls.append(("FREE", node))
        if self.defect != "delete_first" and self.defect != "no_delete":
            calls.append(("DELETE", self.section()))
        head = case.head if self.defect in ("keep_head", "clear_only_head") else 0
        tail = case.tail if self.defect == "keep_tail" else 0
        return rig.Run(0, (case.flag, head, tail), tuple(calls))

    def section(self):
        """The critical section the body deletes: the queue's `+0x4`."""
        return self.queue + (0 if self.defect == "delete_the_flag" else rig.CS)


def cases(count):
    """Chains of zero to four nodes, with the flag and the stale tail varied."""
    out = []
    shapes = [
        ("empty queue", 0, 0, 0),
        ("one node", 0, 1, 0),
        ("two nodes", 1, 2, 0),
        ("three nodes", 0, 3, 0),
        ("four nodes", 1, 4, 0),
        ("empty queue, stale tail", 1, 0, 0x2000),
        ("two nodes, stale tail", 0, 2, 0x3000),
        ("flag set, one node", 0x100, 1, 0),
    ]
    for index in range(max(count, len(shapes))):
        label, flag, length, tail = shapes[index % len(shapes)]
        out.append(rig.Case(label=label, flag=flag, length=length, tail=tail))
    return out


def setup(world, case):
    """The chain comes from the world's pre-placed nodes, sliced to the case's length."""
    case.answers["queue"] = world.queue
    case.chain = world.nodes[:case.length]
    case.head = world.nodes[0] if case.length else 0
    return rig.load(world, case)


def real_run(world, func, case, queue):
    """Run game.exe's body and collect what it left behind."""
    e = world.e
    result = e.call(func, ecx=queue)
    fields = (e.r32(queue + rig.FLAG), e.r32(queue + rig.HEAD), e.r32(queue + rig.TAIL))
    return rig.Run(result & rig.MASK, fields, tuple(world.calls))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS, real_run, setup))
