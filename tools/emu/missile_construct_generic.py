# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's general missile-constructor wrapper (FUN_004cdd10).

Run: cd tools/emu && .venv/bin/python missile_construct_generic.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004cdd10

FUN_004cdd10 (fastcall ECX the source unit, EDX a row id, two stack words,
`ret 8`, 153 bytes 0x4cdd10..0x4cdda6; missiles.md "Shared creation and data
helpers") builds one missile from its source:

    004cdd1a  TEST ESI,ESI                ; a null unit answers 0 at once
    004cdd2a  MOV EAX,[ESI]; CMP 0/1      ; another type word replaces the unit
              CALL 0x4639d0               ; through the owner lookup (null -> 0)
    004cdd43  LEA EDX,[EBP-4] / PUSH &local ; unit_target_point(unit, x-out, y-out), ret 4
              CALL 0x4c52e0                ; a zero answer stops the build (no block at all)
    004cdd68  CALL 0x681ef0               ; memset(block, 0, 0x5c); caller add esp, 0xc
              MOV [EBP-0x64], 0x420       ; flags; +4 the normalized unit, +8 the
                                          ; original one, +0x10 the row id, +0x1c/+0x20
                                          ; x/y from the target point, +0x2c/+0x30 the stack words
    004cdd9b  CALL 0x4cd540               ; the maker gets the block in ECX; its answer returns

The two out slots are frame locals at block+0x60 (x, through EDX) and
block+0x5c (y, pushed), just past what the memset zeroes.  Every other word
of the 0x5c block stays zero.  The unit lookup, the target point and the
maker are hooked callees (their semantics live elsewhere); this oracle claims
the wrapper's own: the null-unit and failed-lookup early outs, the {0,1} type
gate, the zero-target-stop rule, the block layout and the direct answer
propagation.  No MPQs are read.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x4CDD10
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
OWNER, TARGET, MEMSET, MAKER = 0x4639D0, 0x4C52E0, 0x681EF0, 0x4CD540
FLAGS = 0x420                                  # the constant at block +0
BLOCK_SIZE = 0x5C                              # the request block's size
MAKE_ANSWER_DEFAULT = 0xFACE0001               # what the hooked maker answers
CALL_LIMIT = 100_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def w32(block, offset, value):
    struct.pack_into("<I", block, offset, value & 0xFFFFFFFF)


def x_of(case):
    """The scripted target-point x (default when the case omits one)."""
    return case.get("x", 0x1100)


def y_of(case):
    """The scripted target-point y (default when the case omits one)."""
    return case.get("y", 0x2200)


def owner_of(case):
    """The scripted lookup answer for this case."""
    return case.get("owner") or 0


def fixed_cases():
    """Hand-picked inputs.  Each mutant below diverges on at least one of
    these: the {0,1} type gate, the normalized unit replacing the original,
    the zero-target stop, the x/y slots, the flags word and the row-id slot."""
    return [
        {"unit": None, "row": 0x21, "a3": 4, "a4": 5},                       # null unit: 0, no calls
        {"unit_type": 0, "row": 0x21, "a3": 4, "a4": 5},                     # type 0 keeps the unit
        {"unit_type": 1, "row": 0x7F, "a3": 9, "a4": 0xABCD},                # type 1 too
        {"unit_type": 2, "owner": 0xDEAD0001, "row": 0x30, "a3": 1, "a4": 2},  # replaced unit
        {"unit_type": 7, "owner": 0, "row": 0x31, "a3": 3, "a4": 4},         # lookup fails: 0
        {"unit_type": 5, "owner": 0xBEEF0002, "row": 0x32, "a3": 7, "a4": 8,  # target point refuses
         "target_answer": 0},
    ]


def random_case(rng):
    """A random unit or none, a random type word (usually kept), an owner
    that may be null, a target point that usually answers and random row id
    and stack words."""
    if rng.random() < 0.1:
        return {"unit": None, "row": rng.getrandbits(32), "a3": rng.getrandbits(32),
                "a4": rng.getrandbits(32)}
    unit_type = rng.choice([0, 1, 1, rng.randrange(2, 32)])
    owner = 0 if rng.random() < 0.2 else (rng.getrandbits(31) | 0x10000)
    case = {"unit_type": unit_type, "owner": owner, "row": rng.getrandbits(32),
            "a3": rng.getrandbits(32), "a4": rng.getrandbits(32)}
    if rng.random() < 0.15:
        case["target_answer"] = 0
    if rng.random() < 0.3:
        case["x"] = rng.getrandbits(32)
        case["y"] = rng.getrandbits(32)
    return case


class Rig:
    """One emulator; each case builds the unit block, poisons the frame's
    locals, then calls FUN_004cdd10.  The three callees log and answer from
    the case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = []
        self.owner_answer = 0
        self.target_answer = 1
        self.x_value = 0
        self.y_value = 0

        def owner_lookup(current):
            """FUN_004639d0: ECX the unit, plain RET."""
            self.events.append(("owner", current.mu.reg_read(UC_X86_REG_ECX)))
            return self.owner_answer

        def target_point(current):
            """FUN_004c52e0: ECX the unit, EDX the x-out pointer, the y-out
            pointer on the stack (ret 4)."""
            x_ptr = current.mu.reg_read(UC_X86_REG_EDX)
            y_ptr = current.arg(0)
            self.events.append(("target", current.mu.reg_read(UC_X86_REG_ECX), x_ptr, y_ptr))
            current.mu.mem_write(x_ptr, struct.pack("<I", self.x_value))
            current.mu.mem_write(y_ptr, struct.pack("<I", self.y_value))
            return self.target_answer

        def memset_stub(current):
            """memset(dest, value, size), cleaned by the caller."""
            dest = current.arg(0) & 0xFFFFFFFF
            value = current.arg(1) & 0xFF
            size = current.arg(2) & 0xFFFFFFFF
            self.events.append(("memset", dest, value, size))
            current.mu.mem_write(dest, bytes([value]) * size)
            return dest

        def maker(current):
            """FUN_004cd540: ECX the block; capture its bytes."""
            block = current.mu.reg_read(UC_X86_REG_ECX)
            self.events.append(("make", bytes(current.mu.mem_read(block, BLOCK_SIZE))))
            return MAKE_ANSWER_DEFAULT

        machine.hook(OWNER, owner_lookup, 0)
        machine.hook(TARGET, target_point, 1)
        machine.hook(MEMSET, memset_stub, 0)
        machine.hook(MAKER, maker, 0)

    def run(self, case):
        machine = self.machine
        del self.events[:]
        require(case.get("unit", True) is not None or "row" in case, "a case needs a unit or a row id")
        unit_addr = 0 if case.get("unit", True) is None else \
            machine.put(struct.pack("<I", case["unit_type"]) + b"\0" * 60)
        case["_unit_addr"] = unit_addr
        # The frame's locals sit at a fixed offset from the stack machine.call
        # sets (its RET sentinel, two argument words and the pushed EBP), so
        # the block and both out slots can be poisoned up front: any word of
        # the block the code fails to zero shows up in the captured bytes.
        case["_block_addr"] = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * 4 - BLOCK_SIZE - 8
        machine.mu.mem_write(case["_block_addr"], b"\xa5" * (BLOCK_SIZE + 8))
        self.owner_answer = owner_of(case)
        self.target_answer = case.get("target_answer", 1)
        self.x_value, self.y_value = x_of(case), y_of(case)
        ret = machine.call(FUNC, case["a3"], case["a4"], ecx=unit_addr, edx=case["row"], limit=CALL_LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        return {"events": list(self.events), "eip": eip, "esp": esp, "ret": ret & 0xFFFFFFFF}


def model(case, mutation=None):
    """The events and the answer game.exe should produce: nothing for a null
    unit or a failed lookup, nothing past the target point when it refuses,
    otherwise the memset, the fully described block and the maker's answer.
    Mutants bend one detail each."""
    unit = case["_unit_addr"]
    if unit == 0:
        return {"events": [], "ret": 0}
    events = []
    keep = case["unit_type"] in ((0, 1) if mutation != "type_two_keeps_unit" else (0, 1, 2))
    normalized = unit
    if not keep:
        owner = owner_of(case)
        events.append(("owner", unit))
        normalized = owner
        if owner == 0:
            return {"events": events, "ret": 0}
    block_addr = case["_block_addr"]
    events.append(("target", normalized, block_addr + 0x60, block_addr + 0x5C))
    stop_at_target = case.get("target_answer", 1) == 0
    if stop_at_target and mutation != "target_zero_still_builds":
        return {"events": events, "ret": 0}
    events.append(("memset", block_addr, 0, BLOCK_SIZE))
    block = bytearray(BLOCK_SIZE)
    w32(block, 0, 0 if mutation == "flags_missing" else FLAGS)
    w32(block, 4, unit if mutation == "normalization_dropped" else normalized)
    w32(block, 8, unit)
    id_slot = 0x0C if mutation == "id_slot_wrong" else 0x10
    w32(block, id_slot, case["row"])
    x_slot, y_slot = (0x20, 0x1C) if mutation == "x_y_swapped" else (0x1C, 0x20)
    w32(block, x_slot, x_of(case))
    w32(block, y_slot, y_of(case))
    w32(block, 0x2C, case["a3"])
    w32(block, 0x30, case["a4"])
    events.append(("make", bytes(block)))
    return {"events": events, "ret": MAKE_ANSWER_DEFAULT}


MUTATIONS = ("type_two_keeps_unit", "normalization_dropped", "target_zero_still_builds",
             "x_y_swapped", "flags_missing", "id_slot_wrong")


def describe(got, want):
    """A short line naming the first difference."""
    for index in range(max(len(got), len(want))):
        left = got[index] if index < len(got) else None
        right = want[index] if index < len(want) else None
        if left != right:
            return f"first difference at event {index}: got={left!r} want={right!r}"
    return ""


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        message = describe(got["events"], want["events"])
        if message:
            return f"case {number} FUN_{FUNC:08x} row=0x{case['row']:x}: {message}"
        if got["ret"] != want["ret"]:
            return (f"case {number} FUN_{FUNC:08x} row=0x{case['row']:x}: "
                    f"answer got=0x{got['ret']:08x} want=0x{want['ret']:08x}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
        if got["esp"] != SP_INIT:
            return (f"case {number} FUN_{FUNC:08x} row=0x{case['row']:x}: "
                    f"esp got=0x{got['esp']:08x} want=0x{SP_INIT:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} missile_construct_generic ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()