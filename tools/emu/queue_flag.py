# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/D2QSQueue.cpp's head read: FUN_006c1fd0.

Run: cd tools/emu && .venv/bin/python queue_head.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c1fd0

`FUN_006c1fd0` (28 bytes, 0x6c1fd0..0x6c1feb) is the queue's flag reader:

    006c1fd0  PUSH ESI ; PUSH EDI
    006c1fd2  MOV ESI,ECX
    006c1fd4  LEA EDI,[ESI + 0x4]              ; the critical section
    006c1fd7  PUSH EDI
    006c1fd8  CALL dword ptr [0x6cc218]        ; EnterCriticalSection
    006c1fde  MOV ESI,dword ptr [ESI]          ; the flag at +0, read under the section
    006c1fe0  PUSH EDI
    006c1fe1  CALL dword ptr [0x6cc214]        ; LeaveCriticalSection
    006c1fe7  POP EDI ; MOV EAX,ESI ; POP ESI ; RET

The body reads `[this + 0]` under the section at `+0x4` and answers it; it
touches no other field.  That dword is the flag `FUN_006c2090` sets to 1 when
the head node is longer than the buffer a pop was given; the chain itself
lives at `+0x1c`/`+0x20` and is not read here.  A zero flag comes back as 0.
"""
import sys

import _queue_rig as rig

FUNC = 0x6C1FD0
NAME = "queue_flag"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

MUTATIONS = (
    "read_tail",
    "no_enter",
    "no_leave",
    "leave_first",
    "lock_tail",
    "unlock_head",
    "answer_zero",
    "answer_masked",
    "answer_negated",
)


class Model:
    """The head, read between one enter and one leave of the section at +0x4."""

    def __init__(self):
        self.defect = None

    def lock(self):
        """The section address the body pushes."""
        return self.queue + (0x20 if self.defect == "lock_tail" else rig.CS)

    def unlock(self):
        """The section address the body pops with."""
        return self.queue + (rig.HEAD if self.defect == "unlock_head" else rig.CS)

    def run(self, case):
        self.queue = case.answers["queue"]
        return self.body(case)

    def body(self, case):
        head = case.flag
        if self.defect == "read_tail":
            head = case.tail
        if self.defect == "answer_zero":
            head = 0
        if self.defect == "answer_masked":
            head = head & 0xFF
        if self.defect == "answer_negated":
            head = (-head) & rig.MASK
        calls = []
        enters = self.defect != "no_enter"
        leaves = self.defect != "no_leave"
        if self.defect == "leave_first":
            if leaves:
                calls.append(("LEAVE", self.unlock()))
            if enters:
                calls.append(("ENTER", self.lock()))
        else:
            if enters:
                calls.append(("ENTER", self.lock()))
            if leaves:
                calls.append(("LEAVE", self.unlock()))
        return rig.Run(head & rig.MASK, (case.flag, case.head, case.tail), tuple(calls))


def cases(count):
    """The head and the tail over a handful of queue shapes; the count repeats them."""
    out = []
    shapes = [
        ("empty queue, flag clear", 0, 0, 0),
        ("one node, flag set", 1, 0x1000, 0x1000),
        ("flag set, two nodes", 1, 0x1000, 0x2000),
        ("flag 0x100", 0x100, 0, 0x2000),
        ("flag high bit", 0x80000000, 0x2000, 0),
        ("flag unsigned max", 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF),
        ("flag 1, empty queue", 1, 0, 0),
        ("flag clear, tail set", 0, 0, 0x2000),
    ]
    for index in range(max(count, len(shapes))):
        label, flag, head, tail = shapes[index % len(shapes)]
        out.append(rig.Case(label=label, flag=flag, head=head, tail=tail, answers={"ENTER": 0, "LEAVE": 1}))
    return out


def setup(world, case):
    """The queue's two fields; the body reads them and answers."""
    queue = rig.load(world, case)
    case.answers["queue"] = queue
    return queue


def real_run(world, func, case, queue):
    """Run game.exe's body and collect what it left behind."""
    e = world.e
    result = e.call(func, ecx=queue)
    fields = (e.r32(queue + rig.FLAG), e.r32(queue + rig.HEAD), e.r32(queue + rig.TAIL))
    return rig.Run(result & rig.MASK, fields, tuple(world.calls))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS, real_run, setup))
