# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's 0x9a skill-at-xy message queue, FUN_00571840.

Run: cd tools/emu; .venv/bin/python -u unit_msg_skill_at_xy.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00571840

The 0x9a builder of net-packets.md's SUnitMsg.cpp table (the one XrefsTo
site, 0x5fddf2, in `FUN_005fdd60`, the xy cast helper of skills.md). ECX
the unit, EDX the skill id, four stack words (the level byte, the x word,
the y word and the flag byte), `RET 0x10`.

It takes 0x14 bytes from `FUN_0040b430` (alloc_checked: the pool at unit +8,
the size in EDX, the .\\UNIT\\SUnitMsg.cpp file tag, line 0x29b, flag 0) and
fills the record: +0 the next link (0), +4 the opcode 0x9a, +8 the skill id
word, +0xa the level byte, +0xc the x word, +0xe the y word, +0x10 the flag
byte. The record joins the unit's message list — head at +0xec, tail at
+0xf0 — and `FUN_0064c040` (the update-list link) runs with the unit on the
stack; its answer is the return value. A null unit would fault at the list
join, so the cases keep one (the callers guard it).

The rig hooks the allocator (returning a poisoned record block, so the
untouched fields stay pinned) and the link call, and reads the record, the
list ends and the guards back after the run. Fixed cases cover the empty
list, a list with both ends, a head-only list, masking with oversized words
and a null pool; more are random. `--mutation-check` plants defects in the
model and requires each to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x571840
ALLOC = 0x40B430                               # alloc_checked(file, line, flag)
LINK = 0x64C040                                # the update-list link (unit)
FILE_TAG = 0x6E1534                            # the .\UNIT\SUnitMsg.cpp tag
LINE = 0x29B
OPCODE = 0x9A
UNIT_SIZE = 0xF4                               # the unit block (up to +0xf0)
REC_SIZE = 0x14                                # the message record
NODE_SIZE = 8                                  # a pre-queued dummy record
GUARD_SIZE = 16
GUARD_FILL = 0x6B
POISON = 0xCC                                  # what the allocator block starts as
POOL_MARKER = 0x33440001                       # what the rig leaves at the unit's pool
FIRST_MARKER = 0x11111111                      # what the rig leaves at a dummy's +0
UNIT_POOL_OFF = 0x08                           # unit +0x8: the allocator pool
UNIT_HEAD_OFF = 0xEC                           # unit +0xec: message list head
UNIT_TAIL_OFF = 0xF0                           # unit +0xf0: message list tail
KEEP_EBX = 0x12345678                           # a register the run must keep
KEEP_ESI = 0x9ABCDEF0                           # a register the run must restore
KEEP_EDI = 0x51525354                           # a register the run must restore
LIMIT = 200
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Case:
    """One queue: the fields, the pool and the list state."""

    def __init__(self, machine, level=0x12, x=0x1234, y=0xABCD, flag=7,
                 skill=0x5678, pool=POOL_MARKER, list_state="empty",
                 link_result=0x33):
        self.level = level & 0xFFFFFFFF
        self.x = x & 0xFFFFFFFF
        self.y = y & 0xFFFFFFFF
        self.flag = flag & 0xFFFFFFFF
        self.skill = skill & 0xFFFFFFFF
        self.pool = pool & 0xFFFFFFFF
        self.list_state = list_state
        self.link_result = link_result & 0xFFFFFFFF
        self.unit = machine.alloc(UNIT_SIZE + GUARD_SIZE)
        self.rec = machine.alloc(REC_SIZE + GUARD_SIZE)
        self.first_node = machine.alloc(NODE_SIZE) if list_state != "empty" else 0
        self.last_node = machine.alloc(NODE_SIZE) if list_state == "both" else 0
        self.arm(machine)

    def arm(self, machine):
        """Put the blocks back the way the queue starts from."""
        machine.mu.mem_write(self.unit + UNIT_SIZE,
                             bytes((GUARD_FILL,)) * GUARD_SIZE)
        machine.w32(self.unit + UNIT_POOL_OFF, self.pool)
        machine.w32(self.unit + UNIT_HEAD_OFF, self.first_node or 0)
        machine.w32(self.unit + UNIT_TAIL_OFF, self.last_node or 0)
        if self.first_node:
            machine.w32(self.first_node, FIRST_MARKER)
        if self.last_node:
            machine.w32(self.last_node, 0)
        machine.mu.mem_write(self.rec, bytes((POISON,)) * REC_SIZE)
        machine.mu.mem_write(self.rec + REC_SIZE,
                             bytes((GUARD_FILL,)) * GUARD_SIZE)


def predict(case, claim=None):
    """The calls, the record bytes, the list ends and the answer."""
    pool = 0 if claim == "pool_wrong" else case.pool
    size = 0x18 if claim == "size_wrong" else REC_SIZE
    line = LINE + 1 if claim == "line_wrong" else LINE
    flag = 1 if claim == "alloc_flag_wrong" else 0
    calls = [("alloc", pool, size, FILE_TAG, line, flag)]
    answer = (case.link_result + 1) & 0xFFFFFFFF if claim == "link_answer_wrong" \
        else case.link_result
    if claim != "link_dropped":
        target = case.rec if claim == "link_arg_wrong" else case.unit
        calls.append(("link", target))
    rec = bytearray(bytes((POISON,)) * REC_SIZE)
    rec[0:4] = (1).to_bytes(4, "little") if claim == "next_not_zeroed" \
        else (0).to_bytes(4, "little")
    rec[4] = 0x99 if claim == "opcode_wrong" else OPCODE
    skill = case.skill
    if claim == "skill_id_wrong":
        skill += 1
    if claim == "skill_mask_8":
        skill &= 0xFF
    rec[8:10] = (skill & 0xFFFF).to_bytes(2, "little")
    level = case.level
    if claim == "level_wrong":
        level += 1
    if claim == "level_mask_7f":
        level &= 0x7F
    rec[0xA] = level & 0xFF
    x, y = case.x & 0xFFFF, case.y & 0xFFFF
    if claim == "x_mask_8":
        x &= 0xFF
    if claim == "y_mask_8":
        y &= 0xFF
    if claim == "x_y_swapped":
        x, y = y, x
    rec[0xC:0xE] = x.to_bytes(2, "little")
    rec[0xE:0x10] = y.to_bytes(2, "little")
    flag_byte = case.flag
    if claim == "flag_wrong":
        flag_byte += 1
    if claim == "flag_mask_7f":
        flag_byte &= 0x7F
    rec[0x10] = flag_byte & 0xFF
    if claim == "untouched_fields_zero":
        rec[5:8] = b"\0\0\0"
        rec[0x11:0x14] = b"\0\0\0"
    head = case.first_node or 0
    if claim == "head_always_set" or not case.first_node:
        head = case.rec
    tail = case.last_node or 0
    if claim == "tail_not_moved":
        pass
    else:
        tail = case.rec
    if claim == "empty_list_idle" and not case.first_node and not case.last_node:
        head, tail = 0, 0
    prev_next = 0
    if case.last_node:
        prev_next = 0 if claim == "tail_next_not_set" else case.rec
    return calls, bytes(rec), head, tail, prev_next, answer


def run(machine, case):
    return machine.call(FUNC, case.level, case.x, case.y, case.flag,
                        ecx=case.unit, edx=case.skill, limit=LIMIT,
                        regs={"ebx": KEEP_EBX, "esi": KEEP_ESI, "edi": KEEP_EDI})


class World:
    """The rig: the allocator hands back the poisoned record, the link records."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.case = None
        self.link_snapshot = None
        machine.hook(ALLOC, self.on_alloc, 3)
        machine.hook(LINK, self.on_link, 1)

    def reset(self, case):
        self.calls = []
        self.link_snapshot = None
        self.case = case
        case.arm(self.machine)

    def on_alloc(self, machine):
        self.calls.append(("alloc", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX),
                           machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.case.rec

    def on_link(self, machine):
        self.calls.append(("link", machine.arg(0)))
        rec = bytes(machine.read(self.case.rec, REC_SIZE))
        head = machine.r32(self.case.unit + UNIT_HEAD_OFF)
        tail = machine.r32(self.case.unit + UNIT_TAIL_OFF)
        prev_next = machine.r32(self.case.last_node) if self.case.last_node else None
        self.link_snapshot = (rec, head, tail, prev_next)
        return self.case.link_result


def verify(machine, world, case, claim=None):
    """One real queue against the model, or against a bent model when claimed."""
    world.reset(case)
    want_calls, want_rec, want_head, want_tail, want_next, answer = \
        predict(case, claim)
    got = run(machine, case)
    diffs = []
    if world.calls != want_calls:
        diffs.append(f"the calls were {world.calls}, the model wants {want_calls}")
    if world.link_snapshot is not None:
        want_snapshot = (want_rec, want_head, want_tail, want_next if case.last_node else None)
        if world.link_snapshot != want_snapshot:
            diffs.append(f"the state at link was {world.link_snapshot}, the model wants {want_snapshot}")
    rec_after = machine.read(case.rec, REC_SIZE)
    for offset in range(REC_SIZE):
        if rec_after[offset] != want_rec[offset]:
            diffs.append(f"the record byte +{offset:#x} is {rec_after[offset]:#x}, "
                         f"the model wants {want_rec[offset]:#x}")
            break
    head_after = machine.r32(case.unit + UNIT_HEAD_OFF)
    if head_after != want_head:
        diffs.append(f"the head is {head_after:#x}, the model wants {want_head:#x}")
    tail_after = machine.r32(case.unit + UNIT_TAIL_OFF)
    if tail_after != want_tail:
        diffs.append(f"the tail is {tail_after:#x}, the model wants {want_tail:#x}")
    if case.last_node:
        next_after = machine.r32(case.last_node)
        if next_after != want_next:
            diffs.append(f"the old tail's next is {next_after:#x}, "
                         f"the model wants {want_next:#x}")
    if case.first_node:
        first_after = machine.r32(case.first_node)
        if first_after != FIRST_MARKER:
            diffs.append(f"the old head's next is {first_after:#x}, "
                         f"the model wants {FIRST_MARKER:#x}")
    tail = machine.read(case.unit + UNIT_SIZE, GUARD_SIZE)
    if tail != bytes((GUARD_FILL,)) * GUARD_SIZE:
        diffs.append(f"the unit guard tail is {tail.hex()}")
    tail = machine.read(case.rec + REC_SIZE, GUARD_SIZE)
    if tail != bytes((GUARD_FILL,)) * GUARD_SIZE:
        diffs.append(f"the record guard tail is {tail.hex()}")
    if got != answer:
        diffs.append(f"EAX left at {got:#x}, the model wants {answer:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != FINAL_ESP:
        diffs.append(f"ESP left at {left:#x}, the model wants {FINAL_ESP:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    ebx_want = KEEP_EBX + 1 if claim == "ebx_clobbered" else KEEP_EBX
    esi_want = KEEP_ESI + 1 if claim == "esi_clobbered" else KEEP_ESI
    edi_want = KEEP_EDI + 1 if claim == "edi_clobbered" else KEEP_EDI
    ebp_want = 1 if claim == "ebp_clobbered" else 0
    for register, wanted in ((UC_X86_REG_EBX, ebx_want), (UC_X86_REG_ESI, esi_want),
                             (UC_X86_REG_EDI, edi_want), (UC_X86_REG_EBP, ebp_want)):
        if machine.mu.reg_read(register) != wanted:
            diffs.append(f"register {register:#x} is {machine.mu.reg_read(register):#x}, "
                         f"the model wants {wanted:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "opcode_wrong",
    "next_not_zeroed",
    "skill_id_wrong",
    "skill_mask_8",
    "level_wrong",
    "level_mask_7f",
    "x_y_swapped",
    "x_mask_8",
    "y_mask_8",
    "flag_wrong",
    "flag_mask_7f",
    "untouched_fields_zero",
    "pool_wrong",
    "size_wrong",
    "line_wrong",
    "alloc_flag_wrong",
    "link_dropped",
    "link_arg_wrong",
    "link_answer_wrong",
    "head_always_set",
    "tail_next_not_set",
    "tail_not_moved",
    "empty_list_idle",
    "ebx_clobbered",
    "esi_clobbered",
    "edi_clobbered",
    "ebp_clobbered",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                             # the empty list
        Case(machine, list_state="both"),                          # both ends set
        Case(machine, list_state="head_only"),                     # a head-only list
        Case(machine, level=0x1FF, x=0x1FFFF, y=0x1ABCD,           # oversized words
             flag=0x1FF, skill=0x1ABCD),
        Case(machine, pool=0),                                     # a null pool
        Case(machine, level=0, x=0, y=0, flag=0, skill=0),         # zeroed fields
        Case(machine, list_state="both", skill=0xABCD,             # both ends set, big skill
             x=0x8000, y=0x7FFF),
    ]


def random_cases(rng, machine, count):
    """Random queues: the fields, the pool and the list state."""
    cases = []
    for _ in range(count):
        cases.append(Case(machine,
                          level=rng.choice((0, 0xFF, 0x1FF, rng.randrange(0x400))),
                          x=rng.choice((0, 0xFFFF, 0x1FFFF, rng.randrange(1 << 20))),
                          y=rng.choice((0, 0xABCD, 0x1ABCD, rng.randrange(1 << 20))),
                          flag=rng.choice((0, 7, 0x1FF, rng.randrange(0x400))),
                          skill=rng.choice((0, 0x5678, 0x1ABCD, rng.randrange(1 << 20))),
                          pool=rng.choice((0, POOL_MARKER, rng.randrange(1 << 24))),
                          list_state=rng.choice(("empty", "empty", "both", "head_only")),
                          link_result=rng.choice((0, 1, 0x33, rng.randrange(0x40)))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"level {case.level:#x}, x {case.x:#x}, y {case.y:#x}, "
            f"flag {case.flag:#x}, skill {case.skill:#x}, pool {case.pool:#x}, "
            f"list {case.list_state}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_00571840 unit_msg_skill_at_xy")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_00571840.{claim}")
            print(f"caught FUN_00571840.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()