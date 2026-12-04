# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041c900 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python handler_record_append.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041c900

`FUN_0041c900` (`0x41c900..0x41c9b5`, 39 instructions) takes one stack word (the
record's payload) and `ret 0x4`.  It locks (`FUN_0041c1a0`, plain RET), calls
`storm_mem_alloc(0xc, 0x708434 /*".?AUHANDLER@@"*/, -2, 0x8000008)` (`FUN_00413020`,
`RET 0x10`) and then, with `EAX` the link it is about to write:

    a non-null block: [EAX] = 0, [EAX+4] = 0, EBX = EAX   (the link is the record)
    a null block:     EBX = 0, EAX = 0x708424             (the link is the list's terminator)

so the `unlink` of `slist_link` (source-list.md) only runs on the null side,
where `[EAX]` is the list's own word.  The rest, with the anchor `0x708424` (the
terminator of the list whose offset is `[0x708420]`) and `NXT = [0x708428]`:

    unlink: ESI = [EAX]; a zero ESI does nothing, else EDX = NXT complemented when
            negative, else EDX += EAX - [ESI+4]; [EDX] = ESI, [ESI+4] = NXT, then
            [EAX] = 0 and [EAX+4] = 0
    link:   [EAX] = 0x708424, [EAX+4] = NXT; a negative NXT gives EDX = ~NXT, else
            EDX = NXT + the offset [0x708420], recomputed as 0x708424 - [[0x708424]+4]
            (the anchor minus the word at +4 of the record [0x708424] points to)
            when that offset is negative; [EDX] = EAX
    tail:   [0x708428] = EBX and [EBX+8] = the stack word

and it unlocks (`FUN_0041c1e0`, plain RET).  `EAX` at the `ret` is the unlock
hook's answer; the record pointer in `EBX` is not returned.  The null side writes
its payload through the null pointer at address 8, as `FUN_004208e0` does
(storm-file.md); the rig maps the first page so that side runs.

The three callees are hooked and answer random values, and the model propagates
the address the allocation answers with and the unlock answer.  The observables
of a case are the ordered hook events with the `ESP` each callee saw, the three
dwords of the list at `0x708420`, the arena, the record pool, the two mapped
pages and the two guard ranges around the list, the returned `EAX`, `ESP` and
`EIP == emu.RET_MAGIC`.  `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught.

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
FUNC = 0x41C900
LOCK, UNLOCK, ALLOC = 0x41C1A0, 0x41C1E0, 0x413020   # plain RET, plain RET, RET 0x10
GUARD_LOW, GUARD_LOW_SIZE = 0x708400, 0x20   # up to the list (0x70841c is the lock's counter)
OFFSET_AT, LINK_AT, FIRST_AT = 0x708420, 0x708424, 0x708428
GUARD_HIGH, GUARD_HIGH_SIZE = 0x70842C, 8    # past the list, short of the tag at 0x708434
TAG = 0x708434                     # the ".?AUHANDLER@" name SMemAlloc is given
SIZE, LINE, FLAGS = 0xC, 0xFFFFFFFE, 0x8000008
ARENA, ARENA_SIZE = emu.HEAP, 0x400          # the first block of a fresh Emu
POOL, POOL_SIZE = emu.HEAP + 0x400, 0x1000   # the second: where a record lands
PAGE, PAGE_SIZE = 0, 0x1000                  # mapped: the null side writes at address 8
HIGH, HIGH_SIZE = 0x7FFFF000, 0x1000         # mapped: the top of the positive range
SLOTS = tuple(ARENA + 0x40 + 0x20 * index for index in range(8))
MASK = 0xFFFFFFFF
FRAME = 12                          # PUSH EBP, PUSH EBX, PUSH ESI
CALL_PUSH = 4                       # the return address a CALL leaves for a hook
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8             # one stack word plus the return address
KEYS = ("events", "list", "guards", "arena", "pool", "page", "high", "returned", "esp")


def signed(value):
    return value - (1 << 32) if value & 0x80000000 else value


def arena_bytes():
    return bytes((i * 7 + 3) & 0xFF for i in range(ARENA_SIZE))


def pool_bytes():
    return bytes((i * 5 + 9) & 0xFF for i in range(POOL_SIZE))


def guard_low_bytes():
    return b"\x11\x22\x33\x44" + b"\xa5" * (GUARD_LOW_SIZE - 4)


def guard_high_bytes():
    return b"\x5c" * GUARD_HIGH_SIZE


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
    """One emulator with the three callees hooked; each case re-rolls the values
    those hooks answer with and the address the allocation answers with."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        self.node = 0
        machine = self.machine
        if machine.alloc(ARENA_SIZE) != ARENA:
            raise SystemExit("the arena is not the first block of the heap")
        if machine.alloc(POOL_SIZE) != POOL:
            raise SystemExit("the pool is not the second block of the heap")
        machine.mu.mem_map(PAGE, PAGE_SIZE, 7)
        machine.mu.mem_map(HIGH, HIGH_SIZE, 7)
        machine.hook(LOCK, self.lock, 0)
        machine.hook(ALLOC, self.allocate, 4)
        machine.hook(UNLOCK, self.unlock, 0)

    def lock(self, machine):
        self.events.append(("lock", machine.mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP))
        return self.answers["lock"]

    def allocate(self, machine):
        self.events.append(("alloc", machine.arg(0), machine.arg(1), machine.arg(2),
                            machine.arg(3),
                            machine.mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP))
        return self.node

    def unlock(self, machine):
        self.events.append(("unlock", machine.mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP))
        return self.answers["unlock"]

    def run(self, case):
        """Call FUN_0041c900 on the list state `case`; return what it did."""
        machine = self.machine
        offset, link, first, words, argument, null_alloc = case
        self.events = []
        self.node = 0 if null_alloc else POOL + 32 * self.rng.randrange(POOL_SIZE // 32)
        self.answers = {"lock": self.rng.getrandbits(32), "unlock": self.rng.getrandbits(32)}
        machine.mu.mem_write(ARENA, arena_bytes())
        machine.mu.mem_write(POOL, pool_bytes())
        machine.mu.mem_write(PAGE, bytes(PAGE_SIZE))
        machine.mu.mem_write(HIGH, bytes(HIGH_SIZE))
        for address, value in words.items():
            machine.w32(address, value)
        machine.w32(OFFSET_AT, offset)
        machine.w32(LINK_AT, link)
        machine.w32(FIRST_AT, first)
        machine.mu.mem_write(GUARD_LOW, guard_low_bytes())
        machine.mu.mem_write(GUARD_HIGH, guard_high_bytes())
        machine.call(FUNC, argument, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "events": tuple(self.events),
            "list": tuple(machine.r32(address) for address in (OFFSET_AT, LINK_AT, FIRST_AT)),
            "guards": (machine.read(GUARD_LOW, GUARD_LOW_SIZE),
                       machine.read(GUARD_HIGH, GUARD_HIGH_SIZE)),
            "arena": machine.read(ARENA, ARENA_SIZE),
            "pool": machine.read(POOL, POOL_SIZE),
            "page": machine.read(PAGE, PAGE_SIZE),
            "high": machine.read(HIGH, HIGH_SIZE),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


FIRSTS = (*SLOTS, *(~slot & MASK for slot in SLOTS), ~LINK_AT & MASK,
          0x7FFFF000, 0x7FFFFFFC)      # the words [0x708428] takes
MAPPED = (0, *SLOTS, 0x7FFFF000, 0x7FFFFFFC)


def offer_offset(rng):
    """An offset for the list: a negative one, zero, or an address the slot
    arithmetic leaves inside a region the run compares."""
    choice = rng.choice(("negative", "zero", "boundary", "slot"))
    if choice == "negative":
        return 0x80000000 | rng.getrandbits(31)
    if choice == "zero":
        return 0
    if choice == "boundary":
        return rng.choice((0x7FFFF000, 0x7FFFFFFC, 0x80000000, 0xFFFFFFFF))
    return rng.choice(SLOTS)


def build_case(rng, argument=None):
    """One list state whose slots all land inside the compared regions: the case
    picks the slot the arithmetic has to reach and derives the dwords from it.
    A case is (offset, [0x708424], [0x708428], the dwords placed first, the
    stack word, the allocation fails)."""
    target = rng.choice(SLOTS)
    first = rng.choice(FIRSTS)
    words = {}
    null_alloc = rng.random() < 0.35
    if null_alloc:
        # the unlink runs here, on the list's own word
        link = rng.choice([0, *SLOTS])
        if link and signed(first) >= 0:
            words[link + 4] = (first + LINK_AT - target) & MASK
        offset = offer_offset(rng)
        if link and signed(offset) >= 0:
            offset = rng.choice(MAPPED)           # the slot here is the offset
        elif not link and signed(first) >= 0 and signed(offset) >= 0:
            offset = rng.choice((0, 0x80000000))  # the slot here is first
    else:
        # the record's own link is zeroed first; [0x708424] is read only as the
        # base of the negative-offset branch, so keep it a readable slot
        link = rng.choice(SLOTS)
        if signed(first) >= 0:
            words[link + 4] = (first + LINK_AT - target) & MASK
        offset = offer_offset(rng)
        if signed(first) >= 0 and signed(offset) > 0:
            offset = (target - first) & MASK      # the slot here is first + offset
    return (offset, link, first, words,
            rng.getrandbits(32) if argument is None else argument, null_alloc)


def fixed_cases():
    """The grid over the four tests — the allocation, the link's own word, the
    sign of [0x708428] and the sign of the offset — on both sides of each, with
    the boundary words that stay inside the compared regions."""
    cases = [build_case(random.Random(9000 + index)) for index in range(48)]
    for offset in (0, 0x7FFFF000, 0x7FFFFFFC, 0x80000000, 0xFFFFFFFF):
        for first in FIRSTS:
            aimed = {SLOTS[0] + 4: (first + LINK_AT - SLOTS[5]) & MASK}
            # the null side with a link: the unlink runs, the slot is the offset
            cases.append((offset, SLOTS[0], first, dict(aimed), 0x5A5A5A5A, True))
            # the null side without a link: the unlink is skipped
            if signed(first) < 0 or signed(offset) < 0 or offset == 0:
                cases.append((offset, 0, first, dict(aimed), 0x5A5A5A5A, True))
    for offset in (0, 0x80000000, 0xFFFFFFFF):
        for first in FIRSTS:
            # the record side: a negative offset lands on the aimed slot
            aimed = {SLOTS[3] + 4: (first + LINK_AT - SLOTS[6]) & MASK} \
                if signed(first) >= 0 else {}
            cases.append((offset, SLOTS[3], first, aimed, 0x5A5A5A5A, False))
    cases.append(build_case(random.Random(7), argument=0))
    cases.append(build_case(random.Random(8), argument=0xFFFFFFFF))
    return cases


def random_case(rng):
    return build_case(rng)


def model(case, answers, mutation=None):
    """What FUN_0041c900 should do, from the disassembly only.  Every expected
    value comes from the case and the hook answers, never from the run."""
    offset, link, first, words, argument, null_alloc = case
    node = 0 if null_alloc else answers["node"]
    arena = bytearray(arena_bytes())
    pool = bytearray(pool_bytes())
    page = bytearray(PAGE_SIZE)
    high = bytearray(HIGH_SIZE)
    low = bytearray(guard_low_bytes())
    tail = bytearray(guard_high_bytes())
    record = bytearray(12)          # the three dwords of the list
    struct.pack_into("<I", record, 0, offset & MASK)
    struct.pack_into("<I", record, 4, link & MASK)
    struct.pack_into("<I", record, 8, first & MASK)
    for address, value in words.items():
        struct.pack_into("<I", arena, address - ARENA, value & MASK)
    mem = Mem([(PAGE, page), (HIGH, high), (ARENA, arena), (POOL, pool),
               (GUARD_LOW, low), (LINK_AT - 4, record), (GUARD_HIGH, tail)])
    events = [] if mutation == "no_lock" else [("lock", -(FRAME + CALL_PUSH))]
    size, tag, line, flags = SIZE, TAG, LINE, FLAGS
    if mutation == "alloc_size_8":
        size = 8                                    # bug: the record is 8 bytes here
    elif mutation == "alloc_tag_wndrec":
        tag = 0x708850                              # bug: the sibling's ".?AUWNDREC@@" tag
    elif mutation == "alloc_line_zero":
        line = 0                                    # bug: line 0 instead of -2
    elif mutation == "alloc_flags_zero":
        flags = 0                                   # bug: the 0x8 bit dropped
    if mutation != "no_alloc":
        events.append(("alloc", size, tag, line, flags, -(FRAME + 16 + CALL_PUSH)))
    link = LINK_AT if null_alloc else node          # EAX: the record, or the terminator
    if mutation == "link_is_terminator":
        link = LINK_AT                              # bug: the record's link dropped
    if node:
        mem.w(node, 0)
        mem.w(node + 4, 0)
    esi = mem.r(link)
    if esi and mutation != "unlink_skipped":
        edx = mem.r(LINK_AT + 4)
        if mutation == "unlink_slot_is_first":
            slot = edx                              # bug: no offset arithmetic
        elif signed(edx) < 0:
            slot = edx if mutation == "unlink_negative_not_complemented" else ~edx & MASK
        else:
            slot = (edx + link - mem.r(esi + 4)) & MASK
        mem.w(slot, esi)
        if mutation != "unlink_no_store_prev":
            mem.w(esi + 4, mem.r(LINK_AT + 4))
        if mutation != "unlink_keeps_link":
            mem.w(link, 0)
            mem.w(LINK_AT + 4, 0)
    mem.w(link, LINK_AT)
    value = mem.r(LINK_AT + 4)
    mem.w(link + 4, value)                          # the reload the disassembly shows
    edx = mem.r(LINK_AT + 4)
    ecx = mem.r(OFFSET_AT)
    if mutation == "link_slot_is_first":
        slot = edx                                  # bug: the offset arithmetic skipped
    elif signed(edx) < 0:
        slot = ~edx & MASK
    elif signed(ecx) < 0 and mutation != "link_offset_not_recomputed":
        slot = (edx + LINK_AT - mem.r(mem.r(LINK_AT) + 4)) & MASK
    else:
        slot = (edx + ecx) & MASK
    mem.w(slot, link)                             # the slot takes the link, not the anchor
    if mutation != "list_first_kept":
        mem.w(LINK_AT + 4, 0 if null_alloc else node)
    if mutation == "node_store_dropped":
        pass
    elif mutation == "node_arg_offset_4":
        mem.w(node + 4, argument)                   # bug: +4 instead of +8
    elif mutation == "node_arg_is_zero":
        mem.w(node + 8, 0)                          # bug: the stack word dropped
    else:
        mem.w(node + 8, argument)
    if mutation != "no_unlock":
        events.append(("unlock", -(FRAME + CALL_PUSH)))
    result = {
        "events": tuple(events),
        "list": (mem.r(OFFSET_AT), mem.r(LINK_AT), mem.r(LINK_AT + 4)),
        "guards": (bytes(low), bytes(tail)),
        "arena": bytes(arena),
        "pool": bytes(pool),
        "page": bytes(page),
        "high": bytes(high),
        "returned": answers["unlock"],
        "esp": ENTRY_ESP + 8,
    }
    if mutation == "return_zero":
        result["returned"] = 0
    elif mutation == "return_record":
        result["returned"] = node
    elif mutation == "cleanup_0x0":
        result["esp"] = ENTRY_ESP + 4
    elif mutation == "cleanup_0x8":
        result["esp"] = ENTRY_ESP + 12
    elif mutation == "frame_not_popped":
        result["esp"] = ENTRY_ESP - FRAME
    elif mutation == "writes_guard_low":
        result["guards"] = (b"\x11\x22\x33\x44" + b"\xa6" * (GUARD_LOW_SIZE - 4),
                            result["guards"][1])
    elif mutation == "writes_guard_high":
        result["guards"] = (result["guards"][0], b"\x5d" * GUARD_HIGH_SIZE)
    return result


MUTATIONS = (
    "alloc_size_8", "alloc_tag_wndrec", "alloc_line_zero", "alloc_flags_zero", "no_lock",
    "no_alloc", "no_unlock", "link_is_terminator", "unlink_skipped", "unlink_keeps_link",
    "unlink_slot_is_first", "unlink_negative_not_complemented", "unlink_no_store_prev",
    "link_slot_is_first", "link_offset_not_recomputed", "list_first_kept",
    "node_store_dropped", "node_arg_offset_4", "node_arg_is_zero", "return_zero",
    "return_record", "cleanup_0x0", "cleanup_0x8", "frame_not_popped", "writes_guard_low",
    "writes_guard_high",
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
            want = model(case, dict(rig.answers, node=rig.node), mutation)
        except (KeyError, struct.error) as err:
            want = dict.fromkeys(KEYS)
            want["error"] = str(err)
        for key in KEYS:
            if got[key] != want.get(key):
                note = f" model error={want['error']}" if "error" in want else ""
                return (f"case {number} FUN_{FUNC:08x} inputs={case[:3]!r} {key}: "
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (handler_record_append)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
