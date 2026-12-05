# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041ed90 and FUN_00426b00 on game.exe 1.14d, against a model
written from their disassembly.

Run: cd tools/emu && .venv/bin/python slist_link_copies.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041ed90
# gaps-runs: FUN_00426b00

`FUNCS` holds one row per traced copy of this body, so a further copy joins with
one more row. `FUN_00426b00` (0x426b00..0x426ba0, 161 bytes) is that twin: its
73 instructions match `FUN_0041ed90`'s with the jump targets taken relative to
each function's own start (the two disassemblies, compared 2026-12-05), so the
same cases and the same mutants run on it.

`FUN_0041ed90` is the Storm list relink at 0x41ed90, the same 161 bytes as
`slist_link` (`FUN_00420540`, source-list.md), compared byte for byte in the
image:

    PUSH EBP; MOV EBP,ESP; PUSH EBX; MOV EBX,[EBP+0x8]; TEST EBX,EBX
    PUSH ESI; PUSH EDI; MOV EAX,EBX; JNZ take; LEA EAX,[ECX+0x4]
    take: MOV EDI,[EAX]; TEST EDI,EDI; JZ phase2
    MOV ESI,[EAX+0x4]; TEST ESI,ESI; JGE adjust
    NOT ESI; JMP store
    adjust: MOV EDX,EAX; SUB EDX,[EDI+0x4]; ADD ESI,EDX
    store: MOV [ESI],EDI; MOV EDX,[EAX]; MOV ESI,[EAX+0x4]
    MOV [EDX+0x4],ESI; MOV [EAX],0x0; MOV [EAX+0x4],0x0
    phase2: MOV EDX,[EBP+0x10]; TEST EDX,EDX; JNZ anchor
    anchor: LEA EDX,[ECX+0x4]
    anchor: MOV ESI,[EBP+0xc]; SUB ESI,0x1; JZ after
    before: MOV ECX,[EDX]; MOV [EAX],ECX; MOV ESI,[ECX+0x4]; MOV [EAX+0x4],ESI
    POP EDI; MOV [ECX+0x4],EBX; POP ESI; MOV [EDX],EAX; POP EBX; POP EBP; RET 0xc
    after: MOV [EAX],EDX; MOV ESI,[EDX+0x4]; MOV [EAX+0x4],ESI; MOV ESI,[ECX]
    MOV ECX,[EDX+0x4]; TEST ECX,ECX; JGE far
    near: POP EDI; NOT ECX; MOV [ECX],EAX; POP ESI; MOV [EDX+0x4],EBX
    POP EBX; POP EBP; RET 0xc
    far: TEST ESI,ESI; JGE sum
    MOV EDI,[EDX]; MOV ESI,EDX; SUB ESI,[EDI+0x4]
    sum: ADD ECX,ESI; POP EDI; MOV [ECX],EAX; POP ESI; MOV [EDX+0x4],EBX
    POP EBX; POP EBP; RET 0xc

`ECX` is the Storm list and the three stack words a node, a mode and an anchor
(`RET 0xc`).  The node is the first word, or the list's own `+4` when that word
is 0; the anchor is the third word, or the list's own `+4` when it is 0.

The node's own link is unlinked first: with a `+0` of 0 that part does nothing,
and otherwise the address written is the node's `+4` complemented when it is
negative, else the node's `+4` plus the node minus the previous link's `+4`;
the previous link is stored at that address, the node's two words are read again
after that store, the previous link's `+4` takes the node's `+4` as re-read, and
the node becomes 0, 0.

Then the node is linked around the anchor.  With a mode of 1 the node takes the
anchor at `+0` and the anchor's `+4` at `+4`; the address written is the
anchor's `+4` complemented when it is negative, else that `+4` plus the list's
own link offset at `ECX + 0`, and that offset becomes the anchor minus the
anchor's link's `+4` when it is negative; the node is stored at that address and
the anchor's `+4` takes the first word.  With any other mode the link the
anchor's `+0` names takes the node at `+0` and its `+4` at `+4`, that link's
`+4` takes the first word, and the anchor takes the node.  EAX holds the node at
the `ret`, so the function returns it.

The function calls nothing, so nothing is hooked and every case runs game.exe's
own code.  The observables are the whole 0x600-byte arena, both scratch pages
(one at 0 and one covering 0x7fffffff, mapped so a complemented `+4` of
0x80000000 and 0xffffffff can run), the returned EAX, the ESP the frame and the
`ret 0xc` leave behind, the three saved registers and the caller's words above
the frame.  `--mutation-check` plants one defect at a time in the model; the
unlink's two zero stores (`MOV [EAX],0x0` and `MOV [EAX+0x4],0x0`) are one
mutant, `node_not_zeroed`, and the `+4` store has none of its own.  A case can
still show that store: in the aliased case the after arm reads the anchor's `+4`
once the unlink has cleared it and writes that value to the node's `+4`.

`d2d` has no counterpart of this function.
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
# One row per traced copy of the body: the address and its names.tsv name.
FUNCS = (
    (0x41ED90, "slist_link_3"),
    (0x426B00, "slist_link_4"),
)
M32 = 0xFFFFFFFF
ARENA = 0x600
OFF_LIST = 0x10                 # ECX: the list, whose own link sits at +4
OFF_NODE = 0x40                 # the node the first stack word names
OFF_ANCHOR = 0x80               # the anchor the third stack word names
OFF_PREV = 0xC0                 # the node's previous link
OFF_HEAD = 0x100                # the link the anchor's +0 names
OFF_TARGET = 0x180              # the dword a computed address is aimed at
TARGETS = (OFF_TARGET, OFF_TARGET + 4, OFF_NODE, OFF_ANCHOR, OFF_PREV,
           OFF_HEAD, OFF_LIST + 4, OFF_LIST + 8)
NODE_WORDS = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, "complement")
ANCHOR_WORDS = NODE_WORDS + ("point",)
# the list's own link offset, read at ECX + 0 by the mode-1 arm
LIST_WORDS = ("aim", 0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
HEAD_WORD = 0x31415926          # the data the anchor's link carries in the other arm
SCRATCH_LOW, SCRATCH_LOW_SIZE = 0x0, 0x1000
SCRATCH_HIGH, SCRATCH_HIGH_SIZE = 0x7FFFF000, 0x2000
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
# emu.call pushes RET_MAGIC plus the three stack words, so it enters at SP_INIT-16.
ENTRY_ESP = SP_INIT - 16
ESP_AFTER_RET = ENTRY_ESP + 4 + 0xC               # four frame pops then RET 0xc
SENTINEL = 0x5A5A5A5A
SAVED = (0x22222222, 0x33333333, 0x44444444)      # the incoming EBX, ESI, EDI
ABOVE = 16                                        # caller words checked above the frame
BLANK = struct.pack("<%dI" % (ARENA // 4), *([SENTINEL] * (ARENA // 4)))
OBSERVABLES = ("arena", "low", "high", "returned", "esp", "regs", "above")
ARENA_BASE = [0]               # the rig's arena, set before the model runs


def signed(value):
    return value - 0x100000000 if value & 0x80000000 else value


def blank(size):
    count = size // 4
    return bytearray(struct.pack("<%dI" % count, *([SENTINEL] * count)))


class Mem:
    """The arena and the two scratch pages by address; one object describes the
    case for the rig and for the model."""

    def __init__(self, base):
        self.base = base
        self.arena = bytearray(BLANK)
        self.low = blank(SCRATCH_LOW_SIZE)
        self.high = blank(SCRATCH_HIGH_SIZE)
        self.dropped = []              # writes the run could not take

    def block(self, address):
        if SCRATCH_LOW <= address < SCRATCH_LOW + SCRATCH_LOW_SIZE:
            return self.low, address - SCRATCH_LOW
        if SCRATCH_HIGH <= address < SCRATCH_HIGH + SCRATCH_HIGH_SIZE:
            return self.high, address - SCRATCH_HIGH
        offset = address - self.base
        return (self.arena, offset) if 0 <= offset < ARENA else (None, 0)

    def get(self, address):
        data, offset = self.block(address)
        if data is None or offset + 4 > len(data):
            return 0                       # a read the run cannot take reads 0 here
        return struct.unpack_from("<I", data, offset)[0]

    def put(self, address, value):
        """One dword; a write outside a mapped block is dropped and recorded."""
        data, offset = self.block(address)
        if data is None or not (0 <= offset and offset + 4 <= len(data)):
            self.dropped.append(address)
            return
        data[offset:offset + 4] = struct.pack("<I", value & M32)


def resolve(word, target):
    """The two markers of a case as the dword the layout stores."""
    if word == "complement":
        return ~target & M32
    return target if word == "point" else word


def mapped(address):
    """Whether a dword at this address is inside the arena or the scratch pages."""
    return (ARENA_BASE[0] <= address < ARENA_BASE[0] + ARENA
            or SCRATCH_LOW <= address < SCRATCH_LOW + SCRATCH_LOW_SIZE
            or SCRATCH_HIGH <= address <= SCRATCH_HIGH + SCRATCH_HIGH_SIZE - 4)


def layout(base, case):
    """The memory a case sets up, with the node and anchor addresses.  The rig
    and the model both start from it, so the expectation never comes from a run."""
    from_arg, has_prev, node_word, from_anchor, mode, anchor_word, offset_word, target_off = case
    mem = Mem(base)
    mem.put(base + OFF_LIST + 4, base + OFF_HEAD)   # the list's own link, a link like the rest
    node = base + OFF_NODE if from_arg else base + OFF_LIST + 4
    anchor = base + OFF_ANCHOR if from_anchor else base + OFF_LIST + 4
    prev = base + OFF_PREV
    head = base + OFF_HEAD
    target = base + target_off
    mem.put(anchor, head)
    mem.put(anchor + 4, resolve(anchor_word, target))
    mem.put(node, prev if has_prev else 0)
    mem.put(node + 4, resolve(node_word, target))
    held = mem.get(node + 4)
    # with a non-negative node +4, the previous link's +4 aims the write at the target
    mem.put(prev + 4, SENTINEL if signed(held) < 0 else (held + node - target) & M32)
    if mode == 1:
        # "aim" puts the list's offset where the write lands on the target, whichever arm it takes
        next_word = mem.get(anchor + 4)
        mem.put(base + OFF_LIST, (target - next_word) & M32 if offset_word == "aim" else offset_word)
        # a negative offset is replaced by anchor - [head + 4], which also aims at the target
        aimed = signed(mem.get(base + OFF_LIST)) < 0
        mem.put(head + 4, ((next_word + anchor - target) & M32 if aimed else SENTINEL))
    else:
        mem.put(head + 4, HEAD_WORD)
    return mem, node, anchor


class Rig:
    """One emulator with the arena, the two scratch pages and the caller's frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.arena = self.machine.alloc(ARENA)
        self.machine.mu.mem_map(SCRATCH_LOW, SCRATCH_LOW_SIZE, UC_PROT_ALL)
        self.machine.mu.mem_map(SCRATCH_HIGH, SCRATCH_HIGH_SIZE, UC_PROT_ALL)

    def run(self, func, case):
        """Call one traced function; return what it did and left behind."""
        from_arg, _, _, from_anchor, mode, _, _, _ = case
        mem, _, _ = layout(self.arena, case)
        machine = self.machine
        machine.mu.mem_write(self.arena, bytes(mem.arena))
        machine.mu.mem_write(SCRATCH_LOW, bytes(mem.low))
        machine.mu.mem_write(SCRATCH_HIGH, bytes(mem.high))
        for offset in range(0, ABOVE * 4, 4):        # the caller's words above the frame
            machine.w32(SP_INIT + offset, SENTINEL)
        machine.call(func, self.arena + OFF_NODE if from_arg else 0, mode,
                     self.arena + OFF_ANCHOR if from_anchor else 0,
                     ecx=self.arena + OFF_LIST, limit=CALL_LIMIT,
                     regs=dict(zip(("ebx", "esi", "edi"), SAVED, strict=True)))
        return {
            "arena": bytes(machine.read(self.arena, ARENA)),
            "low": bytes(machine.read(SCRATCH_LOW, SCRATCH_LOW_SIZE)),
            "high": bytes(machine.read(SCRATCH_HIGH, SCRATCH_HIGH_SIZE)),
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "regs": tuple(machine.mu.reg_read(reg) for reg in
                          (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI)),
            "above": tuple(machine.r32(SP_INIT + offset) for offset in range(0, ABOVE * 4, 4)),
        }


def safe_negative(rng):
    """A negative word whose complement is inside the arena, so the complement
    arm's write stays on mapped memory."""
    return ~rng.randrange(ARENA_BASE[0], ARENA_BASE[0] + ARENA - 8) & M32


def usable(case):
    """Whether the model can perform the writes this case asks for: a case that
    would send one outside the mapped blocks is not a case the run can settle."""
    return not model(case)["dropped"]


def fit(case):
    """The case, or the same case aimed at a plain target when its own target
    would be clobbered before the write that uses it."""
    if usable(case):
        return case
    plain = case[:7] + (OFF_TARGET,)
    return plain if usable(plain) else None


def mode1_case(from_arg, has_prev, from_anchor, anchor_word, offset_word, target):
    """A mode-1 case whose write stays on mapped memory: a negative anchor `+4`
    is complemented whatever the offset is, and otherwise a plain offset that
    would leave the mapped blocks becomes "aim"."""
    held = resolve(anchor_word, ARENA_BASE[0] + target)
    if signed(held) >= 0 and offset_word != "aim" and not mapped(held + offset_word):
        offset_word = "aim"
    return (from_arg, has_prev, 0, from_anchor, 1, anchor_word, offset_word, target)


def fixed_cases():
    """(node from the first word, the node has a previous link, the node's +4,
    anchor from the third word, mode, the anchor's +4, the list's link offset,
    the target offset).  Each test is walked from both sides and at its bounds:
    the first word against 0, a previous link against 0, a `+4` that is 0, 1 or
    0x7fffffff against 0x80000000 or 0xffffffff on the sign tests and the
    complement of the target, a mode of 0, 1 and 2, and a link offset that is
    "aim", 0, 1, 0x7fffffff, 0x80000000 or 0xffffffff."""
    cases = []
    for from_arg in (0, 1):
        for has_prev in (0, 1):
            for node_word in NODE_WORDS:
                cases.append((from_arg, has_prev, node_word, 1, 0, "point", "aim", OFF_TARGET))
            for target in TARGETS:
                cases.append((from_arg, has_prev, node_word, 1, 0, "point", "aim", target))
    for from_arg in (0, 1):
        for from_anchor in (0, 1):
            for anchor_word in ANCHOR_WORDS:
                cases.append((from_arg, 1, 0, from_anchor, 0, anchor_word, "aim", OFF_TARGET))
                cases.append((from_arg, 0, 0, from_anchor, 2, anchor_word, "aim", OFF_TARGET))
    for from_arg in (0, 1):
        for anchor_word in ANCHOR_WORDS:
            for offset_word in LIST_WORDS:
                cases.append(mode1_case(from_arg, 1, 1, anchor_word, offset_word, OFF_TARGET))
                cases.append(mode1_case(from_arg, 0, 0, anchor_word, offset_word, OFF_TARGET + 4))
    for target in TARGETS:
        cases.append(mode1_case(1, 0, 1, "point", "aim", target))
        cases.append(mode1_case(0, 1, 0, "complement", "aim", target))
    for mode in (0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF):
        cases.append((1, 1, "complement", 1, mode, "point", "aim", OFF_TARGET))
    return tuple(case for case in cases if fit(case) is not None)


def random_case(rng):
    """A random case whose writes the model can perform."""
    words = (rng.getrandbits(31), safe_negative(rng))
    for _ in range(64):
        target = rng.choice(TARGETS)
        anchor_word = rng.choice(ANCHOR_WORDS + words)
        offset_word = rng.choice(LIST_WORDS + (rng.getrandbits(32),))
        from_arg = rng.choice((0, 1))
        has_prev = rng.choice((0, 1))
        from_anchor = rng.choice((0, 1))
        node_word = rng.choice(NODE_WORDS + words)
        mode = rng.choice((0, 1, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                           rng.getrandbits(32)))
        case = (mode1_case(from_arg, has_prev, from_anchor, anchor_word, offset_word, target)
                if mode == 1 else
                (from_arg, has_prev, node_word, from_anchor, mode, anchor_word, offset_word, target))
        fitted = fit(case)
        if fitted is not None:
            return fitted
    raise RuntimeError("no usable random case")


def model(case, mutation=None):
    """What the traced function should do, from the disassembly only."""
    from_arg, _, _, from_anchor, mode, _, _, _ = case
    mem, node, anchor = layout(ARENA_BASE[0], case)
    word = ARENA_BASE[0] + OFF_NODE if from_arg else 0
    list_link = ARENA_BASE[0] + OFF_LIST + 4
    # --- the node's own link is unlinked
    link = word if from_arg else list_link
    if mutation == "node_ignores_argument":
        link = list_link                             # bug: the TEST / JNZ dropped
    elif mutation == "node_always_argument":
        link = word                                  # bug: the LEA fallback dropped
    previous = mem.get(link)
    if mutation == "zero_previous_works":
        previous = previous or 1                     # bug: a zero previous link still unlinks
    if previous:
        held = mem.get(link + 4)
        negative = signed(held) < 0
        if mutation == "held_sign_inverted":
            negative = not negative                  # bug: the JGE read the other way
        if negative:
            where = ~held & M32
            if mutation == "complement_is_negation":
                where = (-held) & M32                # bug: NEG where the body has NOT
        else:
            where = (held + link - mem.get(previous + 4)) & M32
            if mutation == "adjustment_dropped":
                where = held                         # bug: the SUB / ADD pair skipped
            elif mutation == "adjustment_sign":
                where = (held - link + mem.get(previous + 4)) & M32
            elif mutation == "adjustment_word":
                where = (held + link - previous) & M32      # bug: the link itself
        if mutation == "target_one_word_high":
            where = (where + 4) & M32                # bug: one dword past the address
        if mutation != "first_store_dropped":
            mem.put(where, node if mutation == "first_store_wrong_word" else previous)
        if mutation == "reread_dropped":
            again, again_word = previous, held       # bug: the two words are not read again
        else:
            again, again_word = mem.get(link), mem.get(link + 4)
        if mutation != "previous_next_dropped":
            mem.put(again + 4, again_word)
        if mutation != "node_not_zeroed":
            mem.put(link, 0)                         # MOV [EAX],0 and MOV [EAX+4],0
            mem.put(link + 4, 0)
    # --- the node is linked around the anchor
    slot = anchor if from_anchor else list_link
    if mutation == "anchor_ignores_argument":
        slot = list_link                             # bug: the TEST / JNZ dropped
    after = mode == 1
    if mutation == "mode_test_inverted":
        after = mode != 1                            # bug: the JZ taken on the other side
    elif mutation == "mode_compare_two":
        after = mode == 2                            # bug: the word compared with 2
    if after:
        mem.put(node, mem.get(anchor) if mutation == "mode1_previous_is_word" else anchor)
        next_word = mem.get(anchor + 4)
        if mutation != "mode1_node_next_dropped":
            mem.put(node + 4, next_word)
        offset = mem.get(ARENA_BASE[0] + OFF_LIST)   # the list's own link offset
        negative = signed(next_word) < 0
        if mutation == "mode1_sign_inverted":
            negative = not negative                  # bug: the TEST / JGE read the other way
        if negative:
            where = ~next_word & M32
            if mutation == "mode1_complement_is_negation":
                where = (-next_word) & M32           # bug: NEG where the body has NOT
        else:
            if mutation == "mode1_offset_sign_inverted":
                offset_negative = signed(offset) >= 0
            else:
                offset_negative = signed(offset) < 0
            if offset_negative:
                offset = (anchor - mem.get(mem.get(anchor) + 4)) & M32
                if mutation == "mode1_offset_word":
                    offset = (anchor - mem.get(anchor)) & M32     # bug: the link itself
            if mutation == "mode1_offset_dropped":
                where = next_word                    # bug: the ADD skipped
            else:
                where = (next_word + offset) & M32
        if mutation != "mode1_store_dropped":
            mem.put(where, node)
        if mutation != "anchor_word_dropped":
            mem.put(anchor + 4, word)                # MOV [EDX+0x4],EBX
    else:
        head = mem.get(slot)
        mem.put(node, head)
        mem.put(node + 4, mem.get(head + 4))
        if mutation != "head_next_dropped":
            mem.put(head + 4, word)
        if mutation != "anchor_slot_dropped":
            mem.put(slot, node)
    returned = link
    if mutation == "returned_zero":
        returned = 0                                 # bug: EAX cleared before the ret
    elif mutation == "returned_list":
        returned = ARENA_BASE[0] + OFF_LIST          # bug: ECX instead of the node
    esp = ESP_AFTER_RET
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP                              # bug: the POP EBP dropped
    elif mutation == "ret_no_cleanup":
        esp = ENTRY_ESP + 4                          # bug: the RET 0xc ignored
    elif mutation == "ret_extra_cleanup":
        esp = ESP_AFTER_RET + 4                      # bug: one word too many popped
    above = (SENTINEL,) * ABOVE
    if mutation == "above_frame_written":
        above = (SENTINEL,) * (ABOVE - 1) + (node,)  # bug: a word above the frame
    regs = SAVED
    if mutation == "saved_esi_not_restored":
        regs = (SAVED[0], mem.get(node), SAVED[2])   # bug: the PUSH / POP ESI pair
    return {
        "dropped": tuple(mem.dropped),
        "arena": bytes(mem.arena),
        "low": bytes(mem.low),
        "high": bytes(mem.high),
        "returned": returned,
        "esp": esp,
        "regs": regs,
        "above": above,
    }


MUTATIONS = (
    "node_ignores_argument", "node_always_argument", "zero_previous_works",
    "held_sign_inverted", "complement_is_negation", "adjustment_dropped",
    "adjustment_sign", "adjustment_word", "target_one_word_high",
    "first_store_dropped", "first_store_wrong_word", "reread_dropped",
    "previous_next_dropped", "node_not_zeroed",
    "anchor_ignores_argument", "mode_test_inverted", "mode_compare_two",
    "mode1_previous_is_word", "mode1_node_next_dropped", "mode1_sign_inverted",
    "mode1_complement_is_negation", "mode1_offset_sign_inverted",
    "mode1_offset_word", "mode1_offset_dropped", "mode1_store_dropped",
    "anchor_word_dropped", "head_next_dropped", "anchor_slot_dropped",
    "returned_zero", "returned_list", "frame_not_popped", "ret_no_cleanup",
    "ret_extra_cleanup", "above_frame_written", "saved_esi_not_restored",
)


def check(func, name, rig, seed, count, mutation=None):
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
            got = rig.run(func, case)
        except RuntimeError as error:
            return f"case {number} FUN_{func:08x} {name} inputs={case!r} the run faulted: {error}"[:200]
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{func:08x} {name} inputs={case!r} {key}: "
                        f"got={short(got[key])!r} want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{func:08x} {name} did not return: eip={got['eip']:08x}"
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
    for func, name in FUNCS:
        difference = check(func, name, rig, args.seed, args.count)
        if difference:
            raise SystemExit(f"FAIL {difference}")
        print(f"ok: {rig.cases_run} cases for FUN_{func:08x} {name}")
        if args.mutation_check:
            for mutation in MUTATIONS:
                caught = check(func, name, rig, args.seed, args.count, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught FUN_{func:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()