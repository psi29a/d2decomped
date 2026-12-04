# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041ca10 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python handler_record_delete.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041ca10

`FUN_0041ca10` (`0x41ca10..0x41ca7a`, 44 instructions) takes one stack word (a
record) and `ret 0x4`, with `ECX` the list its caller passes:

    EAX = the word; a non-zero word takes ECX = EAX, a zero word takes ECX = ECX+4
    ECX = [ECX+4];  EDI = that value when it is positive signed, else 0  (SETLE/SUB/AND)
    EDX = [EAX];    a zero EDX skips the unlink
    unlink: ESI = [EAX+4], complemented when negative, else ESI += EAX - [EDX+4];
            [ESI] = EDX, [EDX+4] = [EAX+4], [EAX] = 0 and [EAX+4] = 0
    free:   SMemFree(EAX, 0x708434 /*".?AUHANDLER@@"*/, -2, 0) (FUN_00412650, RET 0x10)
    return  EDI

A zero word therefore reads `[0]` as its previous link and frees 0; the rig maps
the first page so that side runs.  The one caller, `FUN_0041d110`, walks the list
at `0x708420` and passes `ECX = 0x708420` with the record it found (XrefsTo: 1,
2026-12-04), so the zero side is not reached from there.

`FUN_00412650` is hooked and answers a random value the model propagates.  The
unlink store of a case lands on a slot the rig knows: the negative arm takes the
complement of `[record+4]`, so the case only picks complements of mapped slots
(the arena slots, 0 and 0x7fffffff), and the positive arm takes
`next + record - [prev+4]`, so the case writes that offset word to steer the
slot onto any of those targets; the HIGH page is mapped 0x2000 so the 4-byte
store at 0x7fffffff (the complement of 0x80000000) stays inside it.  The
observables of a case are the free call with its four words and the `ESP` the
callee saw, the arena the record and its links live in, the two mapped pages, a
guard range around the cells, the caller's stack word, the returned `EAX`,
`ESP`, `EIP == emu.RET_MAGIC`, and a fault the emulator raises before the
function returns.  `--mutation-check` plants one defect at a time in the model
and requires each of them to be caught; a mutant that faults the emulator is
caught as a fault the model does not predict.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41CA10
FREE = 0x412650                 # SMemFree(ptr, file, line, flags), RET 0x10
TAG = 0x708434                  # the ".?AUHANDLER@" name
LINE, FLAGS = 0xFFFFFFFE, 0
ARENA, ARENA_SIZE = emu.HEAP, 0x200          # the first block of a fresh Emu
PAGE, PAGE_SIZE = 0, 0x1000                  # mapped: the zero word reads [0]
HIGH, HIGH_SIZE = 0x7FFFF000, 0x2000         # mapped: the top of the positive range, two pages
                                    # so the store at 0x7fffffff (~0x80000000) fits
RECORD, PREV, LIST = ARENA + 0x40, ARENA + 0x80, ARENA + 0xC0
SLOTS = tuple(ARENA + 0x100 + 0x20 * index for index in range(4))
TARGETS = (*SLOTS, 0, HIGH + 0x100, 0x7FFFFFFF)  # the slots the unlink store may land on
GUARD = (ARENA + 0x10, 0x20)                  # a range no store of the function may reach
MASK = 0xFFFFFFFF
PUSHES = 28                         # PUSH EBP, PUSH EDI, the four free words and the call;
                                    # the unlink's PUSH ESI is balanced by its POP ESI
BOUNDARY = (0, 1, 0x7FFFFFFF, 0x7FFFF000, 0x7FFFFFFC, 0x80000000, 0xFFFFFFFF)
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8             # one stack word plus the return address
KEYS = ("events", "arena", "page", "high", "guard", "stack", "returned", "esp")


def signed(value):
    return value - (1 << 32) if value & 0x80000000 else value


def arena_bytes():
    return bytes((i * 7 + 3) & 0xFF for i in range(ARENA_SIZE))


class Mem:
    """Dwords of the regions a case owns, by address."""

    def __init__(self, regions):
        self.regions = regions          # [(start, bytearray)]

    def find(self, address, size=4):
        for start, data in self.regions:
            if start <= address and address + size <= start + len(data):
                return start, data
        raise KeyError(f"address {address:#x}+{size} lies outside the regions")

    def r(self, address):
        start, data = self.find(address)
        return struct.unpack_from("<I", data, address - start)[0]

    def w(self, address, value):
        start, data = self.find(address)
        struct.pack_into("<I", data, address - start, value & MASK)


class Rig:
    """One emulator with FUN_00412650 hooked; each case re-rolls the value that
    hook answers with."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answer = 0
        machine = self.machine
        if machine.alloc(ARENA_SIZE) != ARENA:
            raise SystemExit("the arena is not the first block of the heap")
        machine.mu.mem_map(PAGE, PAGE_SIZE, 7)
        machine.mu.mem_map(HIGH, HIGH_SIZE, 7)
        machine.hook(FREE, self.smfree, 4)

    def smfree(self, machine):
        self.events.append(("free", machine.arg(0), machine.arg(1), machine.arg(2),
                            machine.arg(3),
                            machine.mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP))
        return self.answer

    def run(self, case):
        """Call FUN_0041ca10 with `case` as the record and the list; return what
        it did and left behind."""
        machine = self.machine
        argument, ecx, words = case
        self.events = []
        self.answer = self.rng.getrandbits(32)
        machine.mu.mem_write(ARENA, arena_bytes())
        machine.mu.mem_write(PAGE, bytes(PAGE_SIZE))
        machine.mu.mem_write(HIGH, bytes(HIGH_SIZE))
        for address, value in words.items():
            machine.w32(address, value)
        machine.call(FUNC, argument, ecx=ecx, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "events": tuple(self.events),
            "arena": machine.read(ARENA, ARENA_SIZE),
            "page": machine.read(PAGE, PAGE_SIZE),
            "high": machine.read(HIGH, HIGH_SIZE),
            "guard": machine.read(*GUARD),
            "stack": machine.r32(ENTRY_ESP + 4),   # the argument word the frame read
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def next_values(rng):
    """The words [record+4] and [list+8] take: the boundary values, slots of the
    arena and their complements (a negative next is the terminator)."""
    return [*SLOTS, *(~slot & MASK for slot in SLOTS), *BOUNDARY]


def build_case(rng):
    """One case: (the record word, ECX, the dwords placed first).
    Every address the function reads or writes is a slot, the record, the previous
    link, the list, the mapped page at 0 or the mapped page at 0x7ffff000."""
    null = rng.random() < 0.3
    nxt = rng.choice(next_values(rng))
    prev = rng.choice([0, PREV, *SLOTS])
    target = rng.choice(TARGETS)
    words = {}
    if null:
        words[LIST + 8] = nxt
        return (0, LIST, words)
    words[RECORD] = prev
    words[RECORD + 4] = nxt
    if prev and signed(nxt) >= 0:
        words[prev + 4] = (nxt + RECORD - target) & MASK  # the slot is nxt + record - [prev+4]
    return (RECORD, rng.getrandbits(32), words)


def fixed_cases():
    """The grid over the four tests — the record word, the sign of the next, the
    zero previous link and the sign of the next inside the unlink — with the
    boundary values on both sides of each."""
    cases = []
    for prev in (0, PREV, SLOTS[1]):
        for nxt in next_values(random.Random(31)):
            words = {RECORD: prev, RECORD + 4: nxt}
            if prev and signed(nxt) >= 0:
                words[prev + 4] = (nxt + RECORD - SLOTS[3]) & MASK
            cases.append((RECORD, 0, words))
            cases.append((0, LIST, {LIST + 8: nxt}))
    # the ECX-choice group: the record link is 0 here, so the words only feed
    # the EDI clamp -- with an empty dict the arena pattern would be the link
    # and the unlink store would aim at an unmapped slot
    for argument, ecx in ((RECORD, LIST), (0, LIST), (RECORD, 0), (0, 0)):
        cases.append((argument, ecx, {RECORD: 0, RECORD + 4: 5, LIST + 8: 6}))
    cases.append(build_case(random.Random(77)))
    return cases


def random_case(rng):
    return build_case(rng)


def model(case, answer, mutation=None):
    """What FUN_0041ca10 should do, from the disassembly only.  Every expected
    value comes from the case and the hook answer, never from the run."""
    argument, ecx, words = case
    arena = bytearray(arena_bytes())
    page = bytearray(PAGE_SIZE)
    high = bytearray(HIGH_SIZE)
    for address, value in words.items():
        struct.pack_into("<I", arena, address - ARENA, value & MASK)
    mem = Mem([(ARENA, arena), (PAGE, page), (HIGH, high)])
    link = argument if argument else (ecx + 4) & MASK
    if mutation == "link_is_argument":
        link = argument                              # bug: the ECX+4 arm dropped
    nxt = mem.r(link + 4)
    result = (nxt if signed(nxt) > 0 else 0) & MASK
    if mutation == "edi_is_next":
        result = nxt                                 # bug: the SETLE clamp dropped
    elif mutation == "edi_is_link":
        result = link
    elif mutation == "edi_always_zero":
        result = 0
    elif mutation == "clamp_test_le":
        result = (nxt if signed(nxt) <= 0 else 0) & MASK   # bug: the SETLE arm inverted
    prev = mem.r(argument)
    unlinked = prev != 0
    if unlinked and mutation != "unlink_skipped":
        nxt = mem.r(argument + 4)
        if mutation == "unlink_slot_is_next":
            slot = nxt                               # bug: no offset arithmetic
        elif signed(nxt) < 0:
            slot = nxt if mutation == "unlink_negative_not_complemented" else ~nxt & MASK
        else:
            base = prev if mutation == "unlink_prev_offset_zero" else prev + 4
            slot = (nxt + argument - mem.r(base)) & MASK
        mem.w(slot, prev)
        if mutation != "unlink_no_store_next":
            mem.w(prev + 4, mem.r(argument + 4))
        if mutation != "unlink_keeps_link":
            mem.w(argument, 0)
            mem.w(argument + 4, 0)
    events = [("free", argument if mutation != "free_zero" else 0,
               0 if mutation == "free_tag_zero" else TAG,
               0 if mutation == "free_line_zero" else LINE,
               1 if mutation == "free_flags_one" else FLAGS,
               -PUSHES)]
    if mutation == "no_free":
        events = []
    out = {
        "events": tuple(events),
        "arena": bytes(arena),
        "page": bytes(page),
        "high": bytes(high),
        "guard": arena[GUARD[0] - ARENA:GUARD[0] - ARENA + GUARD[1]],
        "stack": argument,
        "returned": result,
        "esp": ENTRY_ESP + 8,
    }
    if mutation == "stack_word_plus_one":
        out["stack"] = (argument + 1) & MASK     # bug: the frame's word misread
    elif mutation == "page_zeroed":
        out["page"] = bytes(PAGE_SIZE)           # bug: a slot-0 store expected lost
    elif mutation == "high_zeroed":
        out["high"] = bytes(HIGH_SIZE)           # bug: a 0x7fffffff store expected lost
    elif mutation == "return_zero":
        out["returned"] = 0
    elif mutation == "cleanup_0x0":
        out["esp"] = ENTRY_ESP + 4
    elif mutation == "cleanup_0x8":
        out["esp"] = ENTRY_ESP + 12
    elif mutation == "esi_unbalanced":
        out["esp"] = ENTRY_ESP + 4 if unlinked else ENTRY_ESP + 8
    elif mutation == "writes_guard":
        out["guard"] = b"\x00" * GUARD[1]
    return out


MUTATIONS = (
    "link_is_argument", "edi_is_next", "edi_is_link", "edi_always_zero", "clamp_test_le",
    "unlink_skipped", "unlink_keeps_link", "unlink_slot_is_next",
    "unlink_negative_not_complemented", "unlink_no_store_next", "unlink_prev_offset_zero",
    "free_zero", "free_tag_zero", "free_line_zero", "free_flags_one", "no_free",
    "stack_word_plus_one", "page_zeroed", "high_zeroed",
    "return_zero", "cleanup_0x0", "cleanup_0x8", "esi_unbalanced", "writes_guard",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        try:
            want = model(case, rig.answer, mutation)
        except (KeyError, struct.error) as err:
            want = dict.fromkeys(KEYS)
            want["error"] = str(err)
        for key in KEYS:
            if got[key] != want.get(key):
                note = f" model error={want['error']}" if "error" in want else ""
                return (f"case {number} FUN_{FUNC:08x} inputs={case[:2]!r} {key}: "
                        f"got={got[key]!r} want={want.get(key)!r}{note}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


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
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (handler_record_delete)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
