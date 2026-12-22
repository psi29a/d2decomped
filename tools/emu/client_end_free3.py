# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's third leave-game free, FUN_004723C0 (client_end_free3),
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python client_end_free3.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004723C0

    004723c0  MOV ECX,[0x007a8a04]        ; Environment Particles, 0x100 x 0x28
    004723cb  MOV ECX,[0x007a89fc]        ; Environment Splashes,  0x200 x 0x18
    004723d6  JMP   0x006bca90            ; Environment Bubbles,   0x080 x 0x18

`Disasm 004723C0..004723E5`: 33 bytes, no argument, the three globals' pointers
in ECX for `FUN_006BCA90` and a tail jump for the last.  The names and the
capacities are `FUN_00472320`'s pool creations (`Disasm 00472320..004723C0`: the
strings at 0x6D6D58, 0x6D6D40 and 0x6D6D2C read from the exe are "Environment
Particles", "Environment Splashes" and "Environment Bubbles"), so the free runs
in the order the pools were made.  The three globals keep their pointers here:
`XrefsTo 007A8A04` lists one write, at 0x472334 in `FUN_00472320`, which its
caller `FUN_0044E200` reaches from `FUN_0044F360`.
`FUN_006BCA90` runs for real under two hooks: it zeroes each block with
`FUN_00681EF0` (the block, the fill byte 0, 0x120) and its caller drops those
three words (`ADD ESP,0xC`), then the debug free `FUN_0040B3C0` with ECX the block, EDX
the string at 0x6FC430 (`.\\Src\\DataArrays.cpp`) and the two stack words
0x4C and 0.

`XrefsTo 004723C0` lists one call site, 0x44c8ed in `FUN_0044C890`, the client's
leave-game teardown (`client-leave-game-teardown.md`).

A case fills three blocks with its own byte, points the three globals at them and
calls the function.  The observables are the ordered events both hooks saw (each
one's arguments and registers), the three blocks and their guards, the three
globals as they stand afterwards, EAX (the free's answer), ECX, EDX, ESI and EBX
at the `ret`, ESP and EIP == emu.RET_MAGIC.  A null slot stays untested: the
emulator has no page at address 0, so a zero pointer faults where game.exe would
read the pool header.

`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.  d2d keeps its own counts in
`components/rules/world/weather.hpp`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4723C0
MEMSET = 0x681EF0              # FUN_00681EF0: the block, the fill byte, the size
TAGGED_FREE = 0x40B3C0         # ECX the block, EDX the file string, two words
FILE_STRING = 0x6FC430         # "\Src\DataArrays.cpp" (read from the exe)
FREE_WORD = 0x4C               # PUSH 0x4C before the tagged free
ZERO_SIZE = 0x120              # PUSH 0x120 for the memset
FREE_ANSWER = 0x5A5A5A5A       # what the hooked tagged free answers
PARTICLES, SPLASHES, BUBBLES = 0x7A8A04, 0x7A89FC, 0x7A8A00
GLOBALS = (PARTICLES, SPLASHES, BUBBLES)     # in the order the body loads them
POOL_RECORDS = (0x28, 0x18, 0x18)            # weather.md:121, for a defect only
CALL_LIMIT = 10000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
BLOCK_SIZE, GUARD_SIZE = 0x140, 16
GUARD_BYTE = 0xC3


class Rig:
    """One emulator; the three blocks are made once and refilled per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.blocks = [self.machine.alloc(BLOCK_SIZE + GUARD_SIZE) for _ in GLOBALS]
        self.events = []
        # the memset's caller drops its own three arguments (ADD ESP,0xC), the free's callee drops theirs
        self.machine.hook(MEMSET, self.memset, 0)
        self.machine.hook(TAGGED_FREE, self.tagged_free, 2)

    def memset(self, machine):
        at, value, size = machine.arg(0), machine.arg(1), machine.arg(2)
        self.events.append(("memset", at, value, size))
        if 0 < size <= BLOCK_SIZE:
            machine.mu.mem_write(at, bytes([value & 0xFF]) * size)
        return 0

    def tagged_free(self, machine):
        read = machine.mu.reg_read
        self.events.append(("free", read(UC_X86_REG_ECX), read(UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1)))
        return FREE_ANSWER

    def run(self, case):
        """Fill the three blocks with `case`, point the globals at them, call
        FUN_004723C0 and report everything it can be seen to have changed."""
        machine = self.machine
        self.events.clear()
        for index, fill in enumerate(case):
            machine.mu.mem_write(self.blocks[index], bytes([fill]) * BLOCK_SIZE)
            machine.mu.mem_write(self.blocks[index] + BLOCK_SIZE, bytes([GUARD_BYTE]) * GUARD_SIZE)
        for address, block in zip(GLOBALS, self.blocks):
            machine.w32(address, block)
        returned = machine.call(FUNC, limit=CALL_LIMIT)
        state = {
            "events": tuple(self.events),
            "memory": tuple((bytes(machine.read(block, BLOCK_SIZE)),
                             bytes(machine.read(block + BLOCK_SIZE, GUARD_SIZE)))
                            for block in self.blocks),
            "globals": tuple(machine.r32(address) for address in GLOBALS),
            "returned": returned,
            "ecx": machine.mu.reg_read(UC_X86_REG_ECX),
            "edx": machine.mu.reg_read(UC_X86_REG_EDX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }
        return state


def fixed_cases():
    """Three fill bytes, one per block, all different so a permuted order shows:
    nothing zeroed, the guard byte's own value, 0xff and a random spread."""
    return [
        (0x00, 0x00, 0x00),
        (0x11, 0x22, 0x33),
        (0xFF, 0xEE, 0xDD),
        (GUARD_BYTE, 0x01, 0x02),
        (0xA5, 0x5A, 0xC9),
    ]


def random_case(rng):
    return tuple(rng.getrandbits(8) for _ in GLOBALS)


def model(blocks, case, mutation=None):
    """What FUN_004723C0 should do, from the disassembly only.  `blocks` are the
    addresses the harness put in the three globals."""
    order = list(range(len(GLOBALS)))
    if mutation == "order_splash_first":
        order = [1, 2, 0]
    elif mutation == "swap_last_two":
        order = [0, 2, 1]
    elif mutation == "third_dropped":
        order = [0, 1]
    elif mutation == "first_duplicated":
        order = [0, 0, 2]

    bodies = [bytearray([fill]) * BLOCK_SIZE for fill in case]
    guards = [bytearray([GUARD_BYTE]) * GUARD_SIZE for _ in case]
    events = []
    for index in order:
        size = POOL_RECORDS[index] if mutation == "zero_size_pool_record" else ZERO_SIZE
        events.append(("memset", blocks[index], 0, size))
        fill_byte = 0xFF if mutation == "zero_value_ff" else 0
        for offset in range(min(size, BLOCK_SIZE)):
            bodies[index][offset] = fill_byte
        word, second, string = FREE_WORD, 0, FILE_STRING
        if mutation == "free_word_swap":
            word, second = second, FREE_WORD
        elif mutation == "free_line_zero":
            word = 0
        elif mutation == "file_string_other":
            string = 0x6D6D58                       # a pool's name, not the file
        events.append(("free", blocks[index], string, word, second))

    return {
        "events": tuple(events),
        "memory": tuple((bytes(bodies[i]), bytes(guards[i])) for i in range(len(GLOBALS))),
        "globals": (0, 0, 0) if mutation == "globals_cleared" else tuple(blocks),
        "returned": 0 if mutation == "answer_zero" else FREE_ANSWER,
        "ecx": 0 if mutation == "ecx_at_return_zero" else blocks[order[-1]],
        "edx": 0 if mutation == "edx_at_return_cleared" else FILE_STRING,
        "esi": 0,
        "ebx": 0,
        "esp": SP_TOP + 4 if mutation == "ret_cleans_four" else SP_TOP,
    }


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig.blocks, case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


MUTATIONS = (
    "order_splash_first", "swap_last_two", "third_dropped", "first_duplicated",
    "zero_size_pool_record", "zero_value_ff", "globals_cleared", "free_word_swap",
    "free_line_zero", "file_string_other", "answer_zero", "ecx_at_return_zero",
    "edx_at_return_cleared", "ret_cleans_four",
)

KEYS = ("events", "memory", "globals", "returned", "ecx", "edx", "esi", "ebx", "esp")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()