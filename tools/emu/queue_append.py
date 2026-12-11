# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/D2QSQueue.cpp's append: FUN_006c1ff0.

Run: cd tools/emu && .venv/bin/python queue_append.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c1ff0

`FUN_006c1ff0` (156 bytes, 0x6c1ff0..0x6c2089) appends one node:

    006c1ff7  MOVZX ESI,word ptr [EBP + 8]     ; the length, a word argument
    006c1ffb  TEST SI,SI ; JA 0x6c2022          ; a zero length is a fatal error
    006c2022  LEA EAX,[EDI + 4] ; PUSH EAX ; CALL dword ptr [0x6cc218]   ; EnterCriticalSection
    006c2037  LEA ECX,[EBX + 8]                 ; the length + the 8-byte header
    006c203a  MOV EDX,0x6fc88c ; CALL 0x40b380  ; SMemAlloc(node)
    006c2049  MOV AX,word ptr [EBP + 8] ; MOV [ESI],AX        ; the length
    006c2056  MOV dword ptr [ESI + 4],0                       ; the next node
    006c205d  CALL 0x6829c0                    ; memcpy(node + 8, EDX, length)
    006c2065  CMP dword ptr [EDI + 0x1c],0
    006c206c  MOV [EDI + 0x1c],ESI              ; an empty queue: the new head
    006c2071  MOV EAX,[EDI + 0x20] ; MOV [EAX + 4],ESI   ; else the old tail's next
    006c207b  MOV [EDI + 0x20],ESI              ; the new tail
    006c207e  CALL dword ptr [0x6cc214]         ; LeaveCriticalSection

`ECX` is the queue, `EDX` the source and the length is the first stack word
(`RET 4`).  A zero length reaches the fatal-error path before the lock, so the
oracle never passes one; everything else is a node of `length + 8` bytes, its
length at `+0`, a zero next at `+4`, the payload at `+8`, linked at the tail
and made the tail.  The queue's flag at `+0` is left alone.
"""
import sys

import _queue_rig as rig

FUNC = 0x6C1FF0
NAME = "queue_append"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

MUTATIONS = (
    "link_at_head",
    "no_tail_update",
    "length_at_next",
    "keep_next",
    "alloc_without_header",
    "no_enter",
    "no_leave",
    "length_byte",
    "copy_at_node",
    "tail_from_head",
    "no_first_link",
)


class Model:
    """A node of length + 8 bytes with the payload at +8, linked at the tail under the section."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        self.queue = case.answers["queue"]
        return self.body(case)

    def body(self, case):
        queue = self.queue
        node = case.answers["node"]
        length = case.length
        calls = []
        if self.defect != "no_enter":
            calls.append(("ENTER", queue + rig.CS))
        size = length if self.defect == "alloc_without_header" else length + 8
        calls.append(("ALLOC", size, node))
        if self.defect != "no_leave":
            calls.append(("LEAVE", queue + rig.CS))
        head = case.head
        tail = case.tail
        linked = 0
        if not head:
            head = node
        else:
            linked = node
            if self.defect == "no_first_link":
                linked = 0
        if self.defect == "link_at_head":
            head = node
            linked = 0
        if self.defect == "tail_from_head":
            tail = head
        elif self.defect != "no_tail_update":
            tail = node
        stored = length
        if self.defect == "length_byte":
            stored = length & 0xFF
        next_word = 0xCCCCCCCC if self.defect == "keep_next" else (length if self.defect == "length_at_next" else 0)
        fields = (case.flag, head, tail, stored & 0xFFFF,
                  next_word,
                  case.payload if self.defect != "copy_at_node" else b"\xcc" * length,
                  linked)
        return rig.Run(case.answer("LEAVE", 0), fields, tuple(calls))


def cases(count):
    """Lengths from one byte to a page, into an empty queue and onto an existing tail."""
    out = []
    shapes = [
        ("one byte, empty queue", 1, False),
        ("two bytes, empty queue", 2, False),
        ("three bytes", 3, False),
        ("eight bytes", 8, False),
        ("sixteen bytes", 16, False),
        ("0x7f bytes", 0x7F, False),
        ("0x100 bytes", 0x100, False),
        ("one byte onto a tail", 1, True),
        ("four bytes onto a tail", 4, True),
        ("0x20 bytes onto a tail", 0x20, True),
    ]
    for index in range(max(count, len(shapes))):
        label, length, existing = shapes[index % len(shapes)]
        payload = bytes(((index + i) * 7 + 3) & 0xFF for i in range(length))
        out.append(rig.Case(label=label, length=length, payload=payload, nodes=[0],
                            answers={"LEAVE": 0, "EXISTING": existing}))
    return out


def setup(world, case):
    """The payload is copied from a mapped buffer; the node comes from the world's first slot."""
    case.answers["queue"] = world.queue
    case.answers["node"] = world.nodes[0]
    case.nodes = [world.nodes[0]]
    case.answers["src"] = world.e.put(case.payload)
    if case.answer("EXISTING"):
        case.chain = [world.nodes[7]]
        case.head, case.tail = world.nodes[7], world.nodes[7]
    else:
        case.chain = []
        case.head, case.tail = 0, 0
    return rig.load(world, case)


def real_run(world, func, case, queue):
    """Run game.exe's body and collect the node it built."""
    e = world.e
    node = case.answers["node"]
    result = e.call(func, case.length, ecx=queue, edx=case.answers["src"])
    linked = e.r32(case.tail + 4) if case.head else 0
    fields = (e.r32(queue + rig.FLAG), e.r32(queue + rig.HEAD), e.r32(queue + rig.TAIL),
              e.r16(node), e.r32(node + 4), e.read(node + 8, case.length), linked)
    return rig.Run(result & rig.MASK, fields, tuple(world.calls))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS, real_run, setup))
