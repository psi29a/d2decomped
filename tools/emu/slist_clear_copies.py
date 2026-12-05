# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041ee40 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python slist_clear_copies.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041ee40

`FUNCS` holds one row per traced copy of this body, so a further copy joins with
one more row.

`FUN_0041ee40` is Storm's list drain at 0x41ee40, the same 61 bytes as
`slist_clear` (`FUN_00420750`, source-list.md), compared byte for byte in the
image:

    PUSH ESI; PUSH EDI
    top: MOV EAX,[ECX+0x8]; TEST EAX,EAX; JLE done
    MOV EDI,[EAX]; TEST EDI,EDI; JZ top
    MOV ESI,[EAX+0x4]; TEST ESI,ESI; JGE adjust
    NOT ESI; JMP store
    adjust: MOV EDX,EAX; SUB EDX,[EDI+0x4]; ADD ESI,EDX
    store: MOV [ESI],EDI; MOV EDX,[EAX]; MOV ESI,[EAX+0x4]
    MOV [EDX+0x4],ESI; MOV [EAX],0x0; MOV [EAX+0x4],0x0
    JMP top
    done: POP EDI; POP ESI; RET

`ECX` is the Storm list, whose terminator link sits at `ECX + 4`, so its first
node is the word at `ECX + 8`.  While that word is positive (signed) the node it
names is unlinked as `slist_unlink` takes the node itself as its link: with a
`+0` of 0 the loop simply starts again, otherwise the address written is the
node's `+4` complemented when it is negative, else the node's `+4` plus the node
minus its previous link's `+4`, the previous link is stored at that address, the
node's two words are read again after that store, the previous link's `+4` takes
the node's `+4` as re-read, and the node becomes 0, 0.  The word at `ECX + 8` is
read again on each pass, and the drain ends on 0 or on a negative word, which is
what the complement arm of a well-formed list leaves there.  EAX holds that last
word at the `ret`, so it is what the function returns.

The function calls nothing, so nothing is hooked and each case runs game.exe's
own code.  Because the drain ends on the word at `ECX + 8`, a case whose first
node has a `+0` of 0 would take the `JZ` back to `top` with that word unchanged
and so would not return; those cases are left out, and a case the model shows
running away is dropped for the same reason.  The observables are the whole
0x400-byte arena, both scratch pages (one at 0 and one covering 0x7fffffff,
mapped so a complemented `+4` of 0x80000000 and 0xffffffff can run), the
returned EAX, the ESP the two frame pops and the plain `RET` leave behind, the
two saved registers and the caller's words above the frame.  `--mutation-check`
plants one defect at a time in the model.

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
    (0x41EE40, "slist_clear_3"),
)
M32 = 0xFFFFFFFF
ARENA = 0x400
OFF_LIST = 0x10                 # ECX: the list, its terminator link at +4
TERM = OFF_LIST + 4             # the terminator link, whose +4 is the first node
OFF_FIRST = 0x8                 # the word the drain reads and the unlink updates
NODE_SLOTS = (0x40, 0xB0, 0x120, 0x190)      # where the chain's nodes sit
# the word a well-formed list leaves in its terminator: the terminator itself, complemented
TERM_MARK = "term"
SELF_MARK = "self4"              # the chain's last +4: the last node's own second word
TAILS = (TERM_MARK, SELF_MARK, 0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
HEADS = (None, 0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
BOGUS = {1: 0x1, 0x7FFFFFFF: 0x7FFFFFFF}     # a head that is not a node, read out of a page
SCRATCH_LOW, SCRATCH_LOW_SIZE = 0x0, 0x1000
SCRATCH_HIGH, SCRATCH_HIGH_SIZE = 0x7FFFF000, 0x2000
CALL_LIMIT = 100000
STEPS = 40                      # a case that has not drained by then does not drain
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
# emu.call pushes RET_MAGIC plus no stack word here, so it enters at SP_INIT-4.
ENTRY_ESP = SP_INIT - 4
ESP_AFTER_RET = ENTRY_ESP + 4                   # two frame pops then RET (no cleanup)
SENTINEL = 0x5A5A5A5A
SAVED = (0x22222222, 0x33333333)                # the incoming ESI, EDI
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


def resolve(word, term, last):
    """A case's word as the dword it stands for: the terminator mark is the
    terminator itself complemented, and the self mark the last node's own +4."""
    if word == TERM_MARK:
        return ~term & M32
    return (last + 4) & M32 if word == SELF_MARK else word


def layout(base, case):
    """The memory a case sets up: a chain of 0 to 3 nodes on the terminator link,
    its last `+4` from the case's tail, and an optional first node of its own.
    The rig and the model both start from it."""
    count, tail, head, slots = case
    mem = Mem(base)
    term = base + TERM
    nodes = [base + slot for slot in slots[:count]]
    links = [term] + nodes
    for index, node in enumerate(nodes):
        mem.put(node, links[index])                       # its previous link
        mem.put(node + 4, nodes[index + 1] if index + 1 < count
                 else resolve(tail, term, nodes[-1] if nodes else term))
    mem.put(term, nodes[-1] if nodes else term)          # the terminator's previous link
    mem.put(term + 4, nodes[0] if nodes else resolve(tail, term, term))
    if head is not None:
        mem.put(base + OFF_LIST + OFF_FIRST, head)
        if head in BOGUS:                                # the drain runs on that word itself
            mem.put(head, term)
            mem.put(head + 4, 0)
    return mem, term, nodes


class Rig:
    """One emulator with the arena, the two scratch pages and the caller's frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.arena = self.machine.alloc(ARENA)
        self.machine.mu.mem_map(SCRATCH_LOW, SCRATCH_LOW_SIZE, UC_PROT_ALL)
        self.machine.mu.mem_map(SCRATCH_HIGH, SCRATCH_HIGH_SIZE, UC_PROT_ALL)

    def run(self, func, case):
        """Call one traced function; return what it did and left behind."""
        mem, _, _ = layout(self.arena, case)
        machine = self.machine
        machine.mu.mem_write(self.arena, bytes(mem.arena))
        machine.mu.mem_write(SCRATCH_LOW, bytes(mem.low))
        machine.mu.mem_write(SCRATCH_HIGH, bytes(mem.high))
        for offset in range(0, 64, 4):              # the caller's words above the frame
            machine.w32(SP_INIT + offset, SENTINEL)
        machine.call(func, ecx=self.arena + OFF_LIST, limit=CALL_LIMIT,
                     regs=dict(zip(("esi", "edi"), SAVED, strict=True)))
        return {
            "arena": bytes(machine.read(self.arena, ARENA)),
            "low": bytes(machine.read(SCRATCH_LOW, SCRATCH_LOW_SIZE)),
            "high": bytes(machine.read(SCRATCH_HIGH, SCRATCH_HIGH_SIZE)),
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "regs": tuple(machine.mu.reg_read(reg) for reg in
                          (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI)),
            "above": tuple(machine.r32(SP_INIT + offset) for offset in range(0, 64, 4)),
        }


def fixed_cases():
    """(the node count, the chain's last `+4`, the first node the drain starts
    from, the slots).  The count walks 0 to 3 nodes, the tail is the well-formed
    terminator plus 0, 1, 0x7fffffff, 0x80000000 and 0xffffffff, the head is the
    chain's own first node or a word of its own, and the slots move the nodes."""
    cases = []
    for count in (0, 1, 2, 3):
        for tail in TAILS:
            for head in HEADS:
                cases.append((count, tail, head, NODE_SLOTS[:count]))
            moved = tuple(reversed(NODE_SLOTS[:count])) if count else ()
            cases.append((count, tail, None, moved))
    for count in (1, 2, 3):
        for slots in (NODE_SLOTS, NODE_SLOTS[::-1], (NODE_SLOTS[2], NODE_SLOTS[1], NODE_SLOTS[0])):
            cases.append((count, TERM_MARK, None, tuple(slots[:count])))
    return tuple(fit(case) for case in cases if fit(case) is not None)


def random_case(rng):
    """A random case the model drains, if one turns up."""
    for _ in range(64):
        count = rng.choice((0, 1, 1, 2, 2, 3))
        slots = tuple(rng.sample(NODE_SLOTS, count))
        case = (count, rng.choice(TAILS), rng.choice(HEADS), slots)
        fitted = fit(case)
        if fitted is not None:
            return fitted
    raise RuntimeError("no usable random case")


def drain(case, mutation=None):
    """What the traced function should do, from the disassembly only.  Returns
    None when the case does not drain, which is not a case the run can settle."""
    mem, term, _ = layout(ARENA_BASE[0], case)
    list_word = ARENA_BASE[0] + OFF_LIST + OFF_FIRST
    held_word = mem.get(list_word)
    steps = 0
    # the JLE leaves the drain on 0 or below; the defect also runs on 0
    while (signed(held_word) > 0
           or (mutation == "loop_test_includes_zero" and held_word == 0)):
        steps += 1
        if steps > STEPS:
            return None                             # the drain does not end: not a case
        node = held_word
        previous = mem.get(node)
        if previous:
            held = mem.get(node + 4)
            negative = signed(held) < 0
            if mutation == "held_sign_inverted":
                negative = not negative             # bug: the JGE read the other way
            if negative:
                where = ~held & M32
                if mutation == "complement_is_negation":
                    where = (-held) & M32           # bug: NEG where the body has NOT
            else:
                where = (held + node - mem.get(previous + 4)) & M32
                if mutation == "adjustment_word":
                    where = (held + node - previous) & M32     # bug: the previous link itself
            if mutation == "target_one_word_high":
                where = (where + 4) & M32           # bug: one dword past the address
            if mutation != "first_store_dropped":
                mem.put(where, node if mutation == "first_store_wrong_word" else previous)
            if mutation == "reread_dropped":
                again, again_word = previous, held  # bug: the two words are not read again
            else:
                again, again_word = mem.get(node), mem.get(node + 4)
            if mutation != "previous_next_dropped":
                mem.put(again + 4, again_word)
            if mutation != "node_not_zeroed":
                mem.put(node, 0)                    # MOV [EAX],0 and MOV [EAX+4],0
                if mutation != "node_half_zeroed":
                    mem.put(node + 4, 1 if mutation == "zero_stored_is_one" else 0)
        held_word = mem.get(list_word)
        if mutation == "head_read_at_zero":
            held_word = mem.get(ARENA_BASE[0] + OFF_LIST)       # bug: the list's +0
        elif mutation == "drain_after_one":
            held_word = 0                           # bug: the loop ends after one node
    returned = held_word
    if mutation == "returned_zero":
        returned = 0                                # bug: EAX cleared before the ret
    elif mutation == "returned_first":
        returned = case[3][0] + ARENA_BASE[0] if case[3] else held_word
    esp = ESP_AFTER_RET
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP                             # bug: the POP ESI dropped
    elif mutation == "ret_extra_cleanup":
        esp = ESP_AFTER_RET + 4                     # bug: the RET popped a word
    above = (SENTINEL,) * 16
    if mutation == "above_frame_written":
        above = (SENTINEL,) * 15 + (node if steps else 0,)     # bug: a word above the frame
    regs = (0, SAVED[0], SAVED[1])
    if mutation == "saved_esi_not_restored":
        regs = (0, term, SAVED[1])                  # bug: the PUSH / POP ESI pair
    elif mutation == "saved_edi_not_restored":
        regs = (0, SAVED[0], mem.get(ARENA_BASE[0] + OFF_FIRST))    # bug: the same for EDI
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


def fit(case):
    """The case, or None when the model cannot drain it."""
    return case if drain(case) is not None else None


MUTATIONS = (
    "loop_test_includes_zero", "held_sign_inverted", "complement_is_negation",
    "adjustment_word", "target_one_word_high", "first_store_dropped",
    "first_store_wrong_word", "reread_dropped", "previous_next_dropped",
    "node_not_zeroed", "node_half_zeroed", "zero_stored_is_one",
    "head_read_at_zero", "drain_after_one", "returned_zero", "returned_first",
    "frame_not_popped", "ret_extra_cleanup", "above_frame_written",
    "saved_esi_not_restored", "saved_edi_not_restored",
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
            return f"case {number} FUN_{func:08x} {name} inputs={case!r} faulted: {error}"[:200]
        want = drain(case, mutation)
        if want is None:
            return (f"case {number} FUN_{func:08x} {name} inputs={case!r}: the model "
                    f"does not drain, the run returns")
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