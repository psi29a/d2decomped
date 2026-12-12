# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/D2QSSocket.cpp's destructor: FUN_006bc780.

Run: cd tools/emu && .venv/bin/python socket_destroy.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006bc780

`FUN_006bc780` (82 bytes, 0x6bc780..0x6bc7d1) disposes of a socket: it closes
the connection helper, drains the queue it owns, releases the holder and frees
the object itself:

    006bc784  MOV ESI,dword ptr [EBP + 8]      ; the socket, one stack word (RET 4)
    006bc787  TEST ESI,ESI ; JE 0x6bc7cd       ; a null socket returns at once
    006bc78b  CALL 0x6bc2c0                    ; the socket's close helper
    006bc790  LEA ECX,[ESI + 0x170] ; CALL 0x6c1f80    ; the queue's drain
    006bc79b  MOV ECX,[ESI + 0x110]            ; the holder
    006bc7a1  TEST ECX,ECX ; JE 0x6bc7ba
    006bc7a5  CMP dword ptr [ECX + 0x24],0 ; JE 0x6bc7ba
    006bc7ab  CALL 0x40dbd0                    ; the holder's free
    006bc7b0  MOV dword ptr [ESI + 0x110],0    ; only the freed holder is cleared
    006bc7ba  PUSH 0 / PUSH 0x27c / MOV EDX,0x6fc418
    006bc7c8  CALL 0x40b3c0                    ; SMemFree(socket)

The holder at `+0x110` stays as it was when it is null or when its own `+0x24`
is zero: the body clears the field only along the branch that frees it.  The
queue at `+0x170` is the object `FUN_006c1ff0` appends to and `FUN_006c1f80`
drains; this oracle runs that drain for real and checks the calls it makes.
"""
import sys

import _queue_rig as rig

FUNC = 0x6BC780
NAME = "socket_destroy"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

MUTATIONS = (
    "no_close",
    "close_after_queue",
    "free_holder_always",
    "free_holder_when_zero",
    "keep_holder",
    "no_delete",
    "no_socket_free",
    "socket_free_first",
    "clear_holder_always",
    "drain_after_free",
    "double_socket_free",
)


class Model:
    """Close, drain the queue, free the holder if its +0x24 is set, free the socket."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        self.case = case
        return self.body(case)

    def body(self, case):
        if case.answer("NULL"):
            return rig.Run(0, self.fields(0, 0, 0), ())
        calls = []
        queue = case.answer("SOCKET") + rig.SOCKET_QUEUE
        if self.defect != "no_close" and self.defect != "close_after_queue":
            calls.append(("SOCKET_CLOSE",))
        for node in case.chain:
            calls.append(("FREE", node))
        if self.defect != "no_delete":
            calls.append(("DELETE", queue + rig.CS))
        holder = case.holder
        freed_holder = 0
        if self.defect == "free_holder_always":
            free_it = True
        elif self.defect == "free_holder_when_zero":
            free_it = bool(holder) and not case.holder_free
        else:
            free_it = bool(holder) and bool(case.holder_free)
        if free_it:
            calls.append(("HOLDER_FREE", holder))
            if self.defect != "keep_holder":
                freed_holder = 0
            else:
                freed_holder = holder
        else:
            freed_holder = holder
        if self.defect == "clear_holder_always":
            freed_holder = 0
        if self.defect == "close_after_queue":
            calls.append(("SOCKET_CLOSE",))
        if self.defect == "socket_free_first":
            calls.insert(0, ("FREE", case.answer("SOCKET")))
        elif self.defect == "drain_after_free":
            calls = calls[:1] + [("FREE", case.answer("SOCKET"))] + calls[1:]
        else:
            calls.append(("FREE", case.answer("SOCKET")))
        if self.defect == "double_socket_free":
            calls.append(("FREE", case.answer("SOCKET")))
        if self.defect == "no_socket_free":
            calls = [c for c in calls if c[0] != "FREE" or c[1] != case.answer("SOCKET")]
        return rig.Run(1, self.fields(freed_holder, 0, 0), tuple(calls))

    def fields(self, holder, head, tail):
        """The holder field and the queue's head, tail and flag after the run."""
        return (holder, head, tail, self.case.flag)


def cases(count):
    """A null socket, queues of zero to three nodes, and the three holder shapes."""
    out = []
    shapes = [
        ("null socket", True, 0, 0, 0),
        ("empty queue, no holder", False, 0, 0, 0),
        ("one node, no holder", False, 1, 0, 0),
        ("two nodes, holder not marked", False, 2, 1, 0),
        ("three nodes, holder marked", False, 3, 1, 1),
        ("empty queue, holder marked", False, 0, 1, 1),
        ("one node, holder marked", False, 1, 1, 1),
        ("two nodes, holder null at +0x24", False, 2, 1, 0),
    ]
    for index in range(max(count, len(shapes))):
        label, null, length, has_holder, holder_free = shapes[index % len(shapes)]
        out.append(rig.Case(label=label, length=length, holder_free=holder_free,
                            answers={"NULL": null, "HAS_HOLDER": has_holder}))
    return out


def setup(world, case):
    """A socket object with its holder field and the queue's chain already in place."""
    e = world.e
    socket = world.socket
    e.mu.mem_write(socket, b"\xcc" * 0x200)
    holder = world.holder if case.answer("HAS_HOLDER") else 0
    case.holder = holder
    e.w32(socket + rig.SOCKET_HOLDER, holder)
    queue = socket + rig.SOCKET_QUEUE
    e.w32(queue + rig.FLAG, case.flag)
    case.chain = world.nodes[:case.length]
    head = case.chain[0] if case.chain else 0
    tail = case.chain[-1] if case.chain else 0
    e.w32(queue + rig.HEAD, head)
    e.w32(queue + rig.TAIL, tail)
    for index, node in enumerate(case.chain):
        e.w32(node + 4, case.chain[index + 1] if index + 1 < len(case.chain) else 0)
    e.w32(world.holder + 0x24, case.holder_free)
    world.calls = []
    world.case = case
    case.answers["SOCKET"] = socket
    return socket


def real_run(world, func, case, socket):
    """Run game.exe's body and collect the fields, the queue included."""
    e = world.e
    result = e.call(func, 0 if case.answer("NULL") else socket)
    queue = socket + rig.SOCKET_QUEUE
    fields = (e.r32(socket + rig.SOCKET_HOLDER), e.r32(queue + rig.HEAD), e.r32(queue + rig.TAIL),
              e.r32(queue + rig.FLAG))
    return rig.Run(result & rig.MASK, fields, tuple(world.calls))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS, real_run, setup))
