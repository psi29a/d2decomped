# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041f350 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python slist_count_splice.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041f350

`FUN_0041f350` is the 270-byte Storm list splice at 0x41f350, with three
callers (`FUN_0041f510`, `FUN_0041f740`, `FUN_0041f850`, game-calls.tsv):

    PUSH EBP; MOV EBP,ESP; PUSH ECX; EAX = [EBP+0x8]; TEST EAX,EAX
    MOV [EBP-0x4],ECX; JZ done
    PUSH EBX; PUSH ESI; PUSH EDI
    loop: ADD [EAX+0xc],0x1; EDI = [EAX+0xc]; EDX = EAX; ESI = [EDX+0x4]
    walk: TEST ESI,ESI; JLE none; ECX = ESI; CMP [ECX+0xc],EDI; JNC stop
          EDX = ECX; ESI = [EDX+0x4]; JMP walk
    none: XOR ECX,ECX
    stop: CMP EDX,EAX; JZ next
          EBX = [EDX]; TEST EBX,EBX; JZ splice
          EDI = ESI; TEST EDI,EDI; JGE adjust; NOT EDI; JMP store
          adjust: ESI = EDX; SUB ESI,[EBX+0x4]; ADD EDI,ESI
          store: MOV [EDI],EBX; ESI = [EDX]; EDI = [EDX+0x4]; MOV [ESI+0x4],EDI
          MOV [EDX],0x0; MOV [EDX+0x4],0x0
          splice: ESI = [EAX]; MOV [EDX],ESI; EDI = [ESI+0x4]; MOV [EDX+0x4],EDI
          MOV [ESI+0x4],EDX; MOV [EAX],EDX
          (then the unlink again, this time on EAX with EDX as its previous link)
          head: ECX, or [EBP-0x4]+0x3060 when ECX is 0; ESI = [head]
          MOV [EAX],ESI; ECX = [ESI+0x4]; MOV [EAX+0x4],ECX; MOV [ESI+0x4],EAX
          MOV [head],EAX
          siblings: the two +0x14 back pointers of [EAX+0x10] and [EDX+0x10]
          take EAX / EDX when they name them, then the two +0x10 words swap
          and [[EBP-0x4]+0x4] grows by 1
    next: EAX = [EAX+0x10]; TEST EAX,EAX; JNZ loop
    done: POP EDI; POP ESI; POP EBX; MOV ESP,EBP; POP EBP; RET 0x4

`ECX` is the object (a counter at `+4` and a list head at `+0x3060`) and the
single stack word a record.  Per record the disassembly reads `+0` and `+4`
(the Storm links), `+0xc` (a count), `+0x10` (the next record of the walk) and
`+0x14` (a back pointer).  A record whose `+0xc` grows past the count of the
record after it in the `+4` chain is spliced into that record's slot, itself is
linked after the record the `+4` chain stopped at, its `+0x10` swaps with the
spliced record's, and the object's counter grows once per record walked.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import UC_PROT_ALL
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC, NAME = 0x41F350, "slist_count_splice"
M32 = 0xFFFFFFFF
ARENA = 0x3600
REC, STRIDE, NREC = 0x100, 0x20, 4        # four records of 0x18 used bytes each
OBJ, HEAD_OFF = 0x400, 0x3060                 # the object: a counter at +4, a head at +0x3060
SCRATCH_LOW, SCRATCH_LOW_SIZE = 0x0, 0x1000     # reads at [0+0x14] and small links
DATA = 0x31415926                     # a word that names no record
CALL_LIMIT = 200000
GUARD = 64                            # outer iterations before a case is unusable
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8               # the return word plus the one stack argument
ESP_AFTER_RET = ENTRY_ESP + 8         # five frame pops then RET 0x4
SENTINEL = 0x5A5A5A5A
SAVED = (0x22222222, 0x33333333, 0x44444444)      # the incoming EBX, ESI, EDI
ABOVE = 16                                        # caller words checked above the frame
OBSERVABLES = ("arena", "low", "returned", "esp", "regs", "above")
ARENA_BASE = [0]               # the rig's arena, set before the model runs

def signed(value):
    return value - 0x100000000 if value & 0x80000000 else value


def blank(size):
    count = size // 4
    return bytearray(struct.pack("<%dI" % count, *([SENTINEL] * count)))


def record(base, index):
    return base + REC + STRIDE * index


class Mem:
    """The arena and the low scratch page by address; one object describes the
    case for the rig and for the model."""

    def __init__(self, base):
        self.base = base
        self.arena = bytearray(blank(ARENA))
        self.low = bytearray(blank(SCRATCH_LOW_SIZE))
        self.dropped = []              # writes the run could not take
        self.bad = []                  # reads the run could not take

    def block(self, address):
        if SCRATCH_LOW <= address < SCRATCH_LOW + SCRATCH_LOW_SIZE:
            return self.low, address - SCRATCH_LOW
        offset = address - self.base
        return (self.arena, offset) if 0 <= offset < ARENA else (None, 0)

    def get(self, address):
        data, offset = self.block(address)
        if data is None or offset + 4 > len(data):
            self.bad.append(address)   # a read the run cannot take faults here
            return 0
        return struct.unpack_from("<I", data, offset)[0]

    def put(self, address, value):
        """One dword; a write outside a mapped block is dropped and recorded."""
        data, offset = self.block(address)
        if data is None or not (0 <= offset and offset + 4 <= len(data)):
            self.dropped.append(address)
            return
        data[offset:offset + 4] = struct.pack("<I", value & M32)


def resolve(word, mem):
    """A case marker as the dword it names: "z" 0, "d" DATA, "q" the object's
    own head, "p<i>" the record i, "~x" the complement of x, an int itself."""
    if isinstance(word, int):
        return word & M32
    if word.startswith("~"):
        return ~resolve(word[1:], mem) & M32
    if word == "z":
        return 0
    if word == "d":
        return DATA
    if word == "q":
        return mem.base + OBJ + HEAD_OFF
    if word.startswith("p"):
        return record(mem.base, int(word[1:]))
    raise ValueError(f"unknown marker {word!r}")


DEF = {
    "prev": ("z", "p0", "p1", "p2"),          # a chain R0 <- R1 <- R2 <- R3
    "next": ("p1", "p2", "p3", "~q"),         # R3 ends at the complement of the head
    "count": (0x400, 0x100, 0x200, 0x300),
    "sib": ("p1", "z", "p3", "z"),
    "back": ("p0", "p1", "p2", "p3"),         # each record's back pointer names itself
    "head": "p0",
    "counter": 0x1234,
    "low": 0,
}


def world(a1, **fields):
    """A case: the record the argument names (None for 0) with the fields it
    does not name taken from DEF."""
    case = {"a1": a1}
    case.update({key: DEF[key] for key in DEF})
    case.update(fields)
    return case


def build(case):
    """The memory a case sets up.  The rig writes it and the model starts from
    it, so the expectation never comes from a run."""
    mem = Mem(ARENA_BASE[0])
    for index in range(NREC):
        address = record(mem.base, index)
        mem.put(address, resolve(case["prev"][index], mem))
        mem.put(address + 4, resolve(case["next"][index], mem))
        mem.put(address + 0xC, case["count"][index] & M32)
        mem.put(address + 0x10, resolve(case["sib"][index], mem))
        mem.put(address + 0x14, resolve(case["back"][index], mem))
    mem.put(mem.base + OBJ + 4, case["counter"] & M32)
    mem.put(mem.base + OBJ + HEAD_OFF, resolve(case["head"], mem))
    mem.put(0x14, resolve(case["low"], mem))
    return mem


class Rig:
    """One emulator with the arena and the low scratch page."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.arena = self.machine.alloc(ARENA)
        self.machine.mu.mem_map(SCRATCH_LOW, SCRATCH_LOW_SIZE, UC_PROT_ALL)

    def run(self, case):
        """Call FUN_0041f350 once; return what it did and left behind."""
        mem = build(case)
        machine = self.machine
        machine.mu.mem_write(self.arena, bytes(mem.arena))
        machine.mu.mem_write(SCRATCH_LOW, bytes(mem.low))
        for offset in range(0, ABOVE * 4, 4):        # the caller's words above the frame
            machine.w32(SP_INIT + offset, SENTINEL)
        machine.call(FUNC, 0 if case["a1"] is None else record(self.arena, case["a1"]),
                     ecx=self.arena + OBJ, limit=CALL_LIMIT,
                     regs=dict(zip(("ebx", "esi", "edi"), SAVED, strict=True)))
        return {
            "arena": bytes(machine.read(self.arena, ARENA)),
            "low": bytes(machine.read(SCRATCH_LOW, SCRATCH_LOW_SIZE)),
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "regs": tuple(machine.mu.reg_read(reg) for reg in
                          (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI)),
            "above": tuple(machine.r32(SP_INIT + offset) for offset in range(0, ABOVE * 4, 4)),
        }


def model(case, mutation=None):
    """What the function should do, from the disassembly only.  The writes it
    could not take are recorded so a case that asks for one is not run."""
    mem = build(case)
    obj = mem.base + OBJ
    head_default = obj + HEAD_OFF
    node = 0 if case["a1"] is None else record(mem.base, case["a1"])
    steps = 0
    while node:
        steps += 1
        if steps > GUARD:
            mem.bad.append(-steps)        # a walk that does not end is no case
            break
        cur = node
        before = mem.get(cur + 0xC)
        if mutation != "count_increment_dropped":
            mem.put(cur + 0xC, (before + 1) & M32)
        target = before if mutation == "count_target_before_increment" else mem.get(cur + 0xC)
        walker, found = cur, 0
        link = mem.get(walker + 4)
        reached = 0
        while True:
            past_end = signed(link) <= 0
            if mutation == "walk_sign_inverted":
                past_end = not past_end
            if past_end:
                found = 0                 # the XOR at 0x41f386
                break
            reached += 1
            if reached > GUARD:
                mem.bad.append(-reached)  # a +4 chain that does not end
                break
            found = link
            held = mem.get(found + 0x8) if mutation == "walk_offset_wrong" else mem.get(found + 0xC)
            stop = held >= target
            if mutation == "walk_stop_inverted":
                stop = not stop
            if mutation == "walk_bound_signed":
                stop = signed(held) >= signed(target)
            if stop:
                break
            walker, link = found, mem.get(found + 4)
        if walker == cur and mutation != "no_follower_skip_inverted":
            node = mem.get(cur + 0x10)    # 0x41f44a
            continue
        if walker != cur:
            previous = mem.get(walker)                     # EBX
            if previous or mutation == "d_prev_zero_test_inverted":
                held = mem.get(walker + 4)                 # ESI, the link of the record
                negative = signed(held) < 0
                if mutation == "d_sign_inverted":
                    negative = not negative
                if negative:
                    word = ~held & M32
                    if mutation == "d_complement_is_negation":
                        word = (-held) & M32
                else:
                    word = (held + walker - mem.get(previous + 4)) & M32
                    if mutation == "d_target_wrong_word":
                        word = (held + walker - mem.get(previous)) & M32
                    if mutation == "d_adjustment_dropped":
                        word = held
                    if mutation == "d_target_one_word_high":
                        word = (word + 4) & M32
                if mutation != "d_store_dropped":
                    mem.put(word, previous)
                if mutation != "d_relink_dropped":
                    mem.put(mem.get(walker) + 4, mem.get(walker + 4))
                mem.put(walker, 0)                    # the splice relinks both words
                mem.put(walker + 4, 0)
        anchor = mem.get(cur)                              # ESI = [EAX]
        if mutation != "splice_prev_dropped":
            mem.put(walker, anchor)
        if mutation != "splice_next_dropped":
            mem.put(walker + 4, mem.get(anchor + 4))
        if mutation != "splice_link_dropped":
            mem.put(anchor + 4, walker)
        if mutation != "splice_slot_dropped":
            mem.put(cur, walker)
        held = mem.get(cur + 4)                            # the link of the record walked
        negative = signed(held) < 0
        if mutation == "e_sign_inverted":
            negative = not negative
        if negative:
            word = ~held & M32
            if mutation == "e_complement_is_negation":
                word = (-held) & M32
        else:
            word = (held + cur - mem.get(walker + 4)) & M32
            if mutation == "e_target_wrong_word":
                word = (held + cur - mem.get(cur)) & M32
            if mutation == "e_adjustment_dropped":
                word = held
        if mutation != "e_store_dropped":
            mem.put(word, walker)
        if mutation != "e_relink_dropped":
            mem.put(mem.get(cur) + 4, mem.get(cur + 4))
        if mutation != "e_zero_dropped":
            mem.put(cur, 0)
            mem.put(cur + 4, 0)
        head = found or head_default
        if mutation == "head_ignores_found":
            head = head_default
        if mutation == "head_always_found":
            head = found
        first = mem.get(head)
        if mutation != "head_prev_dropped":
            mem.put(cur, first)
        if mutation != "head_next_dropped":
            mem.put(cur + 4, mem.get(first + 4))
        if mutation != "head_link_dropped":
            mem.put(first + 4, cur)
        if mutation != "head_slot_dropped":
            mem.put(head, cur)
        sib_a = mem.get(cur + 0x10)
        back_a = mem.get(sib_a + 0x14)
        sib_d = mem.get(walker + 0x10)
        back_d = mem.get(sib_d + 0x14)          # read before the first store lands
        take = back_a == cur
        if mutation == "sib_back_test_inverted":
            take = not take
        if take and mutation != "sib_back_store_dropped":
            mem.put(sib_a + 0x14, walker)
        take = back_d == walker
        if mutation == "sib_back_second_inverted":
            take = not take
        if take and mutation != "sib_back_second_dropped":
            mem.put(sib_d + 0x14, cur)
        if mutation != "sib_swap_dropped":
            mem.put(cur + 0x10, sib_d)
            mem.put(walker + 0x10, sib_a)
        if mutation != "object_counter_dropped":
            mem.put(obj + 4, (mem.get(obj + 4) + 1) & M32)
        node = sib_a if mutation == "sib_continue_original" else mem.get(cur + 0x10)
    returned = record(mem.base, 0) if mutation == "returned_first_record" else 0
    esp = ESP_AFTER_RET
    if mutation == "ret_no_cleanup":
        esp -= 4
    elif mutation == "ret_extra_cleanup":
        esp += 4
    elif mutation == "frame_not_popped":
        esp -= 4
    regs = SAVED
    if mutation == "saved_esi_not_restored":
        regs = (SAVED[0], 0, SAVED[2])
    above = [SENTINEL] * ABOVE
    if mutation == "above_frame_written":
        above[-1] = 0x41414141
    return {
        "arena": bytes(mem.arena),
        "low": bytes(mem.low),
        "returned": returned,
        "esp": esp,
        "regs": regs,
        "above": tuple(above),
        "dropped": mem.dropped,
        "bad": mem.bad,
    }


def usable(case):
    """Whether the model can perform what this case asks for: a case that would
    send a write outside the mapped blocks, read one, or walk a record that does
    not end, is not a case the run can settle."""
    want = model(case)
    return not want["dropped"] and not want["bad"]


def fit(case):
    """The case, or the plain chain when the fields of this one would send a
    write or a read outside the mapped blocks."""
    if usable(case):
        return case
    plain = world(case["a1"])
    return plain if usable(plain) else None


def fixed_cases():
    """The cases each test is walked from both sides and at its bounds: the
    argument against 0, a `+4` of 0, 0x80000000 and 0xffffffff against a record
    on the walk's sign test, a count of 0, 1 and 0xffffffff against 0x7fffffff
    on the unsigned compare and on the increment, a previous link against 0, a
    link that is the complement of the object's head, of a record, or a record
    itself, the head taken from the walked record or from the object, both arms
    of the two back-pointer compares and the walk continued over two records."""
    stop = (0x400, 0x100, 0x100, 0x300)       # a1 = R1 walks to R2 and stops at R3
    far = (0x400, 0x60000000, 0x70000000, 0x300)
    cases = [
        world(None),                                              # the argument is 0
        world(1, next=("p1", "z", "p3", "~q")),                   # the walk starts at 0
        world(1, next=("p1", 0x80000000, "p3", "~q")),            # ... at 0x80000000
        world(1, next=("p1", 0xffffffff, "p3", "~q")),            # ... at 0xffffffff
        world(1),                                                 # the first candidate stops it
        world(1, count=stop),                                     # the record R2 is spliced
        world(1, count=stop, prev=("z", "p0", "p0", "p2")),       # ... with another previous link
        world(1, count=stop, prev=("z", "p2", "p1", "p2")),
        world(1, count=(0x400, 0xffffffff, 0x100, 0x300)),        # the count wraps to 0
        world(1, count=(0x400, 0xfffffffe, 0x100, 0x300)),        # ... to 0xffffffff
        world(1, count=(0x400, 0x100, 0x80000000, 0x300)),        # a candidate count 0x80000000
        world(1, count=far),                                      # the target above SENTINEL
        world(1, count=(0x400, 0x400, 0x100, 0x300)),             # the target below SENTINEL
        world(1, count=(0x400, 0x100, 0x101, 0x300)),             # the candidate equal to it
        world(1, count=stop, prev=("z", "p0", "z", "p2")),        # the spliced record has no link
        world(1, next=("p1", "p2", "p3", "~p0")),                 # the complement of a record
        world(1, count=stop, next=("p1", "p2", "~q", "~q")),      # the walked record's link 0
        world(1, count=stop, sib=("p1", "p1", "p2", "z")),        # both back pointers name them
        world(1, count=stop, back=("z", "d", "z", "d")),          # ... and neither does
        world(1, count=stop, sib=("z", "z", "p2", "z"),           # only the second back pointer
              back=("z", "z", "p2", "z")),                        # names the walked record
        world(1, low="p3"),                                       # a back pointer of the low page
        world(1, head="z"),                                       # the head slot starts at 0
        world(1, head="p3"),
        world(1, count=stop, next=("p1", "p2", "p1", "~q")),      # the walk stops on the walked record
        world(1, count=stop, sib=("z", "z", "p3", "z")),          # the walk over two records
        world(1, count=stop, sib=("z", "z", "p3", "z"), low="p1"),
        world(2),                                                 # the argument names R2
        world(3),                                                 # ... R3
        world(0, prev=("p3", "p0", "p1", "p2")),                  # ... R0
    ]
    fitted = [fit(case) for case in cases]
    return tuple(case for case in fitted if case is not None)


PREV_MARKS = ("z", "p0", "p1", "p2", "p3")
NEXT_MARKS = ("z", "p0", "p1", "p2", "p3", "~q", "~p0", "~p1", "~p2", "~p3", "~z",
              0x80000000, 0xffffffff, 0x7fffffff)
COUNT_WORDS = (0, 1, 0x7fffffff, 0x80000000, 0xffffffff, SENTINEL, DATA, 0x100, 0x400)
SIB_MARKS = ("z", "p0", "p1", "p2", "p3")
BACK_MARKS = ("z", "d", "p0", "p1", "p2", "p3")
HEAD_MARKS = ("z", "p0", "p1", "p2", "p3")
LOW_MARKS = (0, SENTINEL, DATA, "p0", "p1", "p2", "p3")


def random_case(rng):
    """A random case whose reads and writes the model can perform: a shuffled
    chain of the four records, with one field of it replaced by a random marker."""
    for _ in range(200):
        order = list(range(NREC))
        rng.shuffle(order)
        prev, link = ["z"] * NREC, ["~q"] * NREC
        for step, index in enumerate(order):
            if step:
                prev[index] = "p%d" % order[step - 1]
            if step + 1 < NREC:
                link[index] = "p%d" % order[step + 1]
        case = world(rng.choice((None, 0, 1, 2, 3)),
                     prev=tuple(prev), next=tuple(link),
                     count=tuple(rng.choice(COUNT_WORDS + (rng.getrandbits(32),))
                                 for _ in range(NREC)),
                     sib=tuple(rng.choice(SIB_MARKS) for _ in range(NREC)),
                     back=tuple(rng.choice(BACK_MARKS) for _ in range(NREC)),
                     head=rng.choice(HEAD_MARKS), counter=rng.getrandbits(32),
                     low=rng.choice(LOW_MARKS))
        if rng.randrange(2):
            key = rng.choice(("prev", "next", "sib", "back", "head", "low"))
            index = rng.randrange(NREC) if key != "low" else 0
            pool = {"prev": PREV_MARKS, "next": NEXT_MARKS, "sib": SIB_MARKS,
                    "back": BACK_MARKS, "head": HEAD_MARKS, "low": LOW_MARKS}[key]
            if key in ("head", "low"):                # one word each, not a field per record
                case[key] = rng.choice(pool)
            else:
                field = list(case[key])
                field[index] = rng.choice(pool)
                case[key] = tuple(field)
        fitted = fit(case)
        if fitted is not None:
            return fitted
    raise RuntimeError("no usable random case")


MUTATIONS = (
    "count_increment_dropped", "count_target_before_increment",
    "walk_sign_inverted", "walk_stop_inverted", "walk_bound_signed",
    "walk_offset_wrong", "no_follower_skip_inverted",
    "d_prev_zero_test_inverted", "d_sign_inverted", "d_complement_is_negation",
    "d_target_wrong_word", "d_adjustment_dropped", "d_target_one_word_high",
    "d_store_dropped", "d_relink_dropped",
    "splice_prev_dropped", "splice_next_dropped", "splice_link_dropped",
    "splice_slot_dropped",
    "e_sign_inverted", "e_complement_is_negation", "e_target_wrong_word",
    "e_adjustment_dropped", "e_store_dropped", "e_relink_dropped",
    "e_zero_dropped",
    "head_ignores_found", "head_always_found", "head_prev_dropped",
    "head_next_dropped", "head_link_dropped", "head_slot_dropped",
    "sib_back_test_inverted", "sib_back_store_dropped",
    "sib_back_second_inverted", "sib_back_second_dropped", "sib_swap_dropped",
    "sib_continue_original", "object_counter_dropped",
    "returned_first_record", "frame_not_popped", "ret_no_cleanup",
    "ret_extra_cleanup", "saved_esi_not_restored", "above_frame_written",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    global ARENA_BASE
    ARENA_BASE = [rig.arena]
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            got = rig.run(case)
        except RuntimeError as error:
            return f"case {number} FUN_{FUNC:08x} {NAME} inputs={case!r} the run faulted: {error}"[:200]
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {NAME} inputs={case!r} {key}: "
                        f"got={short(got[key])!r} want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} {NAME} did not return: eip={got['eip']:08x}"
    return None


def short(value):
    """A byte image is too long to print: show the dwords that differ."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
    return value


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
    global ARENA_BASE
    ARENA_BASE = [rig.arena]
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
