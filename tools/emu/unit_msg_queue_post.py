# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's unit message queue post, FUN_00571c60.

Run: cd tools/emu; .venv/bin/python -u unit_msg_queue_post.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00571c60

A post onto the per-unit queue SUnitMsg.cpp keeps, the sibling of
`unit_msg_queue_push` (FUN_00571a10). ECX carries the unit, EDX a flag byte
and the two stack words (the callee pops them, `RET 0x8`) carry the message
payload. The allocator at `FUN_0040b430` (names.tsv's alloc_checked) hands
back 0x10 bytes for the owner at unit +8, tagged with the string at 0x6e1534,
which reads ".\\UNIT\\SUnitMsg.cpp", at line 0x332 with the flag 0.

The node is then filled: the dword at +0 is zeroed, the byte at +4 takes the
constant 0x23, the dword at +8 the second stack word, the word at +0xc the
low half of the first stack word and the byte at +0xe the low byte of EDX.
The bytes at +5..+7 and +0xf keep whatever the node held.

Then the node joins the queue at unit +0xec (the head, stored only while it
is still null) and unit +0xf0 (the tail). A non-null old tail gets the node
in its first dword, and the new node becomes the tail. `FUN_0064c040` runs
with the unit pushed, and the value left in EAX is the one that call returns.
A null unit would fault at the head compare, so the cases pass a unit.

The rig hooks the allocator and the notify call, reads the node and the three
queue links back after the run, so the allocation quintuple, the node image
with its untouched bytes, the head store, the tail store, the old tail link
and the notify argument are part of what the cases pin. Two call sites were
measured with XrefsTo (2026-12-17), both in `FUN_005616a0`: at 0x561a80 and
0x561ae9. Fixed cases cover an empty queue, a queue with a head and a null
tail, a queue with both ends, zero words, a first word whose high half would
show through a too-wide write, and flag bytes 0xff and 0x23; more are random.
`--mutation-check` plants defects in the model and requires each to be caught.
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
ADDR = 0x571C60
ALLOCATE = 0x40B430                            # alloc_checked(file, line, flag)
NOTIFY = 0x64C040                              # the per-unit notify call
TAG = 0x6E1534                                 # ".\UNIT\SUnitMsg.cpp"
LINE = 0x332                                   # the allocation line
SIZE = 0x10                                    # the node size
NODE_TYPE = 0x23                               # the constant byte at +4
UNIT_SIZE = 0x120                              # the bytes of a unit record
UNIT_OWNER = 0x8                               # the pool owner handed to the allocator
HEAD = 0xEC                                    # the queue head
TAIL = 0xF0                                    # the queue tail
SEED = 0xA5                                    # what the rig leaves in the node
ZERO4 = (0).to_bytes(4, "little")               # the zeroed dword of the node
SEED_BYTES = bytes((SEED,)) * SIZE              # a node the post leaves alone
NOTIFY_RESULT = 0x5A5A0057                     # what the hooked notify gives back
ENTRY_EAX = 0x42430000                         # what the rig hands the entry
KEEP_EBX = 0x12345678                           # a register the run must restore
KEEP_ESI = 0x9ABCDEF0                           # a register the run must restore
KEEP_EDI = 0x51525354                           # a register the run must keep
CALL_LIMIT = 5000


class CaseFailure(Exception):
    pass


class Case:
    """One post: the unit, its queue state and the three payload words."""

    def __init__(self, machine, first=0x0011, second=0x77770022, flag=0x33,
                 owner=0x1000, state="empty", head=0x1234, word0=0x41420000):
        self.unit = machine.alloc(UNIT_SIZE)
        self.node = machine.alloc(SIZE)
        self.old = machine.alloc(SIZE)
        self.first = first & 0xFFFFFFFF
        self.second = second & 0xFFFFFFFF
        self.flag = flag & 0xFFFFFFFF
        self.owner = owner & 0xFFFFFFFF
        self.word0 = word0 & 0xFFFFFFFF
        self.state = state
        self.queue_head = 0 if state == "empty" else head & 0xFFFFFFFF
        self.queue_tail = self.old if state == "linked" else 0
        self.arm(machine)

    def arm(self, machine):
        """Put the unit and the two nodes back the way the post starts from."""
        machine.w32(self.unit, self.word0)
        machine.w32(self.unit + UNIT_OWNER, self.owner)
        machine.w32(self.unit + HEAD, self.queue_head)
        machine.w32(self.unit + TAIL, self.queue_tail)
        machine.w32(self.unit + HEAD - 4, 0)
        machine.w32(self.unit + TAIL + 4, 0)
        machine.mu.mem_write(self.node, bytes((SEED,)) * SIZE)
        machine.mu.mem_write(self.old, bytes((SEED,)) * SIZE)

    @property
    def head(self):
        return self.queue_head

    @property
    def tail(self):
        return self.queue_tail


def node_image(case, claim=None):
    """The 0x10 bytes the node should hold once the post has filled it."""
    image = bytearray((SEED,) * SIZE)
    if claim != "node_next_not_zeroed":
        image[0:4] = ZERO4
    if claim != "node_type_not_stored":
        image[4] = NODE_TYPE + 1 if claim == "node_type_byte_wrong" else NODE_TYPE
    if claim != "node_arg2_not_stored":
        image[8:0xC] = case.second.to_bytes(4, "little")
    if claim != "node_arg1_not_stored":
        if claim == "node_arg1_too_wide":
            image[0xC:0x10] = case.first.to_bytes(4, "little")
            image[0xE] = case.flag & 0xFF
        else:
            image[0xC:0xE] = (case.first & 0xFFFF).to_bytes(2, "little")
    if claim != "node_flag_not_stored":
        image[0xE] = (case.flag + 1) & 0xFF if claim == "node_flag_byte_wrong" else case.flag & 0xFF
    return bytes(image)


def calls_for(case, claim=None):
    """The two callee calls the post should make, with the words each is handed."""
    calls = []
    if claim != "alloc_call_dropped":
        owner = case.word0 if claim == "alloc_owner_wrong" else case.owner
        size = SIZE + 4 if claim == "alloc_size_wrong" else SIZE
        tag = TAG + 4 if claim == "alloc_tag_wrong" else TAG
        line = LINE + 1 if claim == "alloc_line_wrong" else LINE
        flag = 1 if claim == "alloc_flag_wrong" else 0
        calls.append(("alloc", owner, size, tag, line, flag))
    if claim != "notify_dropped":
        calls.append(("notify", case.node if claim == "notify_arg_wrong" else case.unit))
    return calls


def links_for(case, claim=None):
    """The head, the tail and the old tail's first dword after the post."""
    head_address = case.unit + (0xE8 if claim == "head_offset_wrong" else HEAD)
    tail_address = case.unit + (0xF4 if claim == "tail_read_offset_wrong" else TAIL)
    if case.head:
        head = case.node if claim == "head_guard_dropped" else case.head
    else:
        head = 0 if claim == "head_store_dropped" else case.node
    if claim == "tail_store_dropped":
        tail = case.tail
    else:
        tail = case.node
    link_address, link = 0, 0
    if case.tail:
        link_address = case.old + (4 if claim == "tail_link_offset_wrong" else 0)
        if claim in ("tail_link_dropped", "tail_read_offset_wrong"):
            link = SEED_BYTES[:4]
        else:
            link = case.node.to_bytes(4, "little")
    return head_address, head, tail_address, tail, link_address, link


def answer(claim=None):
    """The value EAX should hold: the one the hooked notify call returns."""
    return NOTIFY_RESULT + 4 if claim == "return_value_wrong" else NOTIFY_RESULT


class World:
    """The rig: the allocator and the notify call, each recording what it was handed."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.case = None
        machine.hook(ALLOCATE, self.on_alloc, 3)
        machine.hook(NOTIFY, self.on_notify, 1)

    def reset(self, case):
        self.calls = []
        self.case = case
        case.arm(self.machine)

    def on_alloc(self, machine):
        self.calls.append(("alloc", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX),
                           machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.case.node

    def on_notify(self, machine):
        self.calls.append(("notify", machine.arg(0)))
        return NOTIFY_RESULT


def verify(machine, world, case, claim=None):
    """One real post against the model, or against a bent model when claimed."""
    world.reset(case)
    got = machine.call(ADDR, case.first, case.second, ecx=case.unit, edx=case.flag,
                       limit=CALL_LIMIT,
                       regs={"eax": ENTRY_EAX, "ebx": KEEP_EBX, "esi": KEEP_ESI,
                             "edi": KEEP_EDI})
    want_calls = calls_for(case, claim)
    image = node_image(case, claim)
    head_address, head, tail_address, tail, link_address, link = links_for(case, claim)
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    left_want = base - 8 if claim == "stack_words_wrong" else base
    ebx_want = KEEP_EBX + 1 if claim == "ebx_not_restored" else KEEP_EBX
    esi_want = KEEP_ESI + 1 if claim == "esi_not_restored" else KEEP_ESI
    edi_want = KEEP_EDI + 1 if claim == "edi_clobbered" else KEEP_EDI
    diffs = []
    if world.calls != want_calls:
        diffs.append(f"the calls were {world.calls}, the model wants {want_calls}")
    after = machine.read(case.node, SIZE)
    if after != image:
        diffs.append(f"the node is {after.hex()}, the model wants {image.hex()}")
    for address, wanted, label in ((head_address, head, "the head"),
                                   (tail_address, tail, "the tail")):
        found = machine.r32(address)
        if found != wanted:
            diffs.append(f"{label} at {address:#x} is {found:#x}, the model wants {wanted:#x}")
    if link_address:
        found = machine.read(link_address, 4)
        if found != link:
            diffs.append(f"the old tail's first dword at {link_address:#x} is {found.hex()}, "
                         f"the model wants {link.hex()}")
    for offset, label in ((HEAD - 4, "the word below the head"), (TAIL + 4, "the word past the tail")):
        found = machine.r32(case.unit + offset)
        if found != 0:
            diffs.append(f"{label} at {case.unit + offset:#x} is {found:#x}, the model wants 0")
    if got != answer(claim):
        diffs.append(f"EAX left at {got:#x}, the model wants {answer(claim):#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != left_want:
        diffs.append(f"ESP left at {left:#x}, the model wants {left_want:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, wanted in ((UC_X86_REG_EBX, ebx_want), (UC_X86_REG_ESI, esi_want),
                             (UC_X86_REG_EDI, edi_want), (UC_X86_REG_EBP, 0)):
        if machine.mu.reg_read(register) != wanted:
            diffs.append(f"register {register:#x} is {machine.mu.reg_read(register):#x}, "
                         f"the model wants {wanted:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "alloc_owner_wrong",
    "alloc_size_wrong",
    "alloc_tag_wrong",
    "alloc_line_wrong",
    "alloc_flag_wrong",
    "alloc_call_dropped",
    "node_next_not_zeroed",
    "node_type_not_stored",
    "node_type_byte_wrong",
    "node_arg2_not_stored",
    "node_arg1_not_stored",
    "node_arg1_too_wide",
    "node_flag_byte_wrong",
    "node_flag_not_stored",
    "head_store_dropped",
    "head_guard_dropped",
    "head_offset_wrong",
    "tail_store_dropped",
    "tail_read_offset_wrong",
    "tail_link_dropped",
    "tail_link_offset_wrong",
    "notify_dropped",
    "notify_arg_wrong",
    "return_value_wrong",
    "ebx_not_restored",
    "esi_not_restored",
    "edi_clobbered",
    "stack_words_wrong",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                # an empty queue
        Case(machine, state="queued"),                                 # a head, a null tail
        Case(machine, state="linked"),                                 # both ends set
        Case(machine, first=0x12345678, flag=0xFF, state="linked"),    # the wide-write case
        Case(machine, first=0, second=0, flag=0, owner=0),
        Case(machine, first=0xFFFF, second=0xFFFFFFFF, flag=0x00),
        Case(machine, first=0xABCD, second=0, flag=0x23, state="queued"),
        Case(machine, first=0xFF00, second=0x1234, flag=0xA5, state="linked", owner=0xFFFFFFFF),
    ]


def random_cases(rng, machine, count):
    """Random posts: the unit words, the payload and the queue state."""
    cases = []
    for _ in range(count):
        state = rng.choice(("empty", "queued", "linked"))
        cases.append(Case(machine, first=rng.randrange(0x10000),
                          second=rng.choice((0, 0xFFFFFFFF, rng.randrange(0x10000))),
                          flag=rng.choice((0, 0xFF, 0x23, rng.randrange(0x100))),
                          owner=rng.choice((0, 0x1000, rng.randrange(0x10000))),
                          state=state, head=rng.randrange(1, 0x10000),
                          word0=rng.choice((0, rng.randrange(0x10000)))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"unit {case.unit:#x}, +8 {case.owner:#x}, first {case.first:#x}, "
            f"second {case.second:#x}, flag {case.flag:#x}, state {case.state}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=32)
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
    print(f"ok: {len(cases)} cases for FUN_00571c60 unit_msg_queue_post")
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
                raise SystemExit(f"UNCATCHED FUN_00571c60.{claim}")
            print(f"caught FUN_00571c60.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()