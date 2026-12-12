# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared harness for the socket queue of `Src/D2QSQueue.cpp` and the
`Src/D2QSSocket.cpp` destructor that owns one.

The queue object, as the code reads and writes it:

    +0x00  the flag FUN_006c2090 sets when a pop's buffer is too small
    +0x04  CRITICAL_SECTION
    +0x1c  head
    +0x20  tail
    a node: +0x00 a word length, +0x04 the next node, +0x08 the payload

`FUN_006c1fd0` reads the head under the section, `FUN_006c1f80` frees the chain
and deletes the section, `FUN_006c1ff0` appends a node (length in the first
stack word, source in `EDX`, `RET 4`).  `FUN_006bc780` is the socket destructor:
it calls `FUN_006bc2c0`, destroys the queue at `+0x170`, frees the holder at
`+0x110` when that holder's `+0x24` is set, and frees the socket.

The helpers, all scripted here rather than traced:

    0x40b380(size in ECX, file in EDX, line and a zero on the stack)  the block
    0x40b3c0(pointer in ECX, file in EDX, same two words)             the free
    0x6cc218 / 0x6cc214 / 0x6cc1fc  Enter / Leave / DeleteCriticalSection
    0x6bc2c0()                        the socket's close helper
    0x40dbd0(holder in ECX)           the holder's free

Every hook logs its call in the order the body makes it, so an oracle compares
two things: what the body left in memory (the queue's fields, the node it
built) and the call log.  Addresses are logged for what they are, so a model
can predict them.
"""
import struct

import emu
from unicorn.x86_const import UC_X86_REG_ECX

FLAG = 0x00
CS = 4
HEAD = 0x1C
TAIL = 0x20
SOCKET_QUEUE = 0x170
SOCKET_HOLDER = 0x110

ALLOC = 0x40B380
FREE = 0x40B3C0
SOCKET_CLOSE = 0x6BC2C0
HOLDER_FREE = 0x40DBD0
MASK = 0xFFFFFFFF

CRITICAL_SECTION_IMPORTS = ("EnterCriticalSection", "LeaveCriticalSection", "DeleteCriticalSection")


def dword(value):
    """One little-endian dword."""
    return struct.pack("<I", value & MASK)


class Case:
    """One run: the queue's incoming fields, the nodes the allocator hands out, the hooks' answers."""

    def __init__(self, **fields):
        self.flag = fields.get("flag", 0)
        self.head = fields.get("head", 0)
        self.tail = fields.get("tail", 0)
        self.length = fields.get("length", 1)
        self.payload = bytes(fields.get("payload", b""))
        self.chain = list(fields.get("chain", ()))
        self.nodes = list(fields.get("nodes", ()))
        self.holder = fields.get("holder", 0)
        self.holder_free = fields.get("holder_free", 0)
        self.answers = dict(fields.get("answers", {}))
        self.label = fields.get("label", "")

    def answer(self, name, default=0):
        """What the hook called `name` answers."""
        return self.answers.get(name, default)


class Run:
    """What one run produced: the answer in EAX, the fields and the call log."""

    def __init__(self, eax, fields, calls):
        self.eax = eax
        self.fields = fields
        self.calls = calls

    def __eq__(self, other):
        return (self.eax, self.fields, self.calls) == (other.eax, other.fields, other.calls)

    def __repr__(self):
        return f"Run(eax={self.eax:#x}, fields={self.fields!r}, calls={self.calls!r})"


class World:
    """One game.exe process with a queue object and a few pre-placed nodes."""

    def __init__(self, exe):
        self.e = emu.Emu(exe=exe)
        self.queue = self.e.alloc(0x28)
        self.nodes = [self.e.alloc(0x40) for _ in range(8)]
        self.holder = self.e.alloc(0x40)
        self.socket = self.e.alloc(0x200)
        self.calls = []
        self.case = None
        self.handed = []
        self.e.hook(ALLOC, self._alloc, 2)
        self.e.hook(FREE, self._free, 2)
        self.e.hook(SOCKET_CLOSE, self._close, 0)
        self.e.hook(HOLDER_FREE, self._holder_free, 0)
        handlers = {"EnterCriticalSection": self._enter, "LeaveCriticalSection": self._leave,
                    "DeleteCriticalSection": self._delete}
        for slot, (name, _) in list(self.e.slots.items()):
            if name in handlers:
                self.e.slots[slot] = (name, handlers[name])

    def _alloc(self, e):
        size = e.mu.reg_read(UC_X86_REG_ECX)
        if not self.case.nodes:
            raise AssertionError(f"the body asked for {size:#x} bytes with no node left in the case")
        node = self.case.nodes.pop(0)
        self.calls.append(("ALLOC", size, node))
        return node

    def _free(self, e):
        self.calls.append(("FREE", e.mu.reg_read(UC_X86_REG_ECX)))
        return 1

    def _enter(self, e):
        self.calls.append(("ENTER", e.arg(0)))
        return self.case.answer("ENTER", 0), 1

    def _leave(self, e):
        self.calls.append(("LEAVE", e.arg(0)))
        return self.case.answer("LEAVE", 0), 1

    def _delete(self, e):
        self.calls.append(("DELETE", e.arg(0)))
        return self.case.answer("DELETE", 0), 1

    def _close(self, e):
        self.calls.append(("SOCKET_CLOSE",))
        return self.case.answer("SOCKET_CLOSE", 0)

    def _holder_free(self, e):
        self.calls.append(("HOLDER_FREE", e.mu.reg_read(UC_X86_REG_ECX)))
        return 1


def load(world, case):
    """Reset the queue and the nodes to the case's state; returns the queue address."""
    e = world.e
    for off in range(0, 0x28, 4):
        e.w32(world.queue + off, 0)
    e.w32(world.queue + FLAG, case.flag)
    e.w32(world.queue + HEAD, case.head)
    e.w32(world.queue + TAIL, case.tail)
    for node in world.nodes:
        e.w32(node, 0xCCCCCCCC)
        e.w32(node + 4, 0xCCCCCCCC)
    for index, node in enumerate(case.chain):
        nxt = case.chain[index + 1] if index + 1 < len(case.chain) else 0
        e.w32(node, 0)
        e.w32(node + 4, nxt)
    e.mu.mem_write(world.holder, b"\xcc" * 0x40)
    e.w32(world.holder + 0x24, case.holder_free)
    world.calls = []
    world.case = case
    world.nodes_handed = list(case.nodes)
    return world.queue


def check(world, func, model, cases, run_real, setup):
    """Run every case through game.exe and the model; return the first disagreement."""
    for index, case in enumerate(cases):
        queue = setup(world, case)
        real = run_real(world, func, case, queue)
        expected = model.run(case)
        if real != expected:
            return f"case {index} {case.label!r}: real {real!r} != model {expected!r}"
    return None


def cli(func, name, sha256, model_class, case_builder, mutations, run_real, setup):
    """The command line every queue oracle shares: run the cases, then the mutants."""
    import argparse
    import hashlib
    import os
    from pathlib import Path

    parser = argparse.ArgumentParser(description=f"oracle for FUN_{func:08x} {name}")
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != sha256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    world = World(exe=str(exe))
    all_cases = case_builder(options.count)
    message = check(world, func, model_class(), all_cases, run_real, setup)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {len(all_cases)} cases for FUN_{func:08x} {name}")
    if options.mutation_check:
        uncaught = []
        for mutant in mutations:
            model = model_class()
            model.defect = mutant
            if check(world, func, model, all_cases, run_real, setup):
                print(f"caught FUN_{func:08x}.{mutant}")
            else:
                uncaught.append(mutant)
        if uncaught:
            raise SystemExit(f"MUTATION NOT CAUGHT: {', '.join(uncaught)}")
        print(f"ok: {len(mutations)} mutations caught for FUN_{func:08x}")
