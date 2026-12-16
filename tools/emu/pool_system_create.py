# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00409dd0 of game.exe 1.14d, one pool system taken from the static table,
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python pool_system_create.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00409dd0

`FUN_00409dd0` (0x409dd0..0x409fe9, plain `RET`, three stack words read) hands back one
0x17cc block of the static pool system table at 0x74f104. The words are an out pointer, a
name and a slot count; callers push a fourth word here that no instruction reads.

    PUSH EBP; MOV EBP,ESP; SUB ESP,0x8; PUSH EBX; PUSH ESI; PUSH EDI
        MOV ESI,a1; TEST ESI,ESI; JNE 0x409e08                  ; the init block runs for a null out pointer
            PUSH 0xbea4; PUSH ESI; PUSH 0x74f0e8; CALL 0x681ef0 ; memset of [0x74f0e8, +0xbea4]
            PUSH 0x74f0ec; CALL ds:[0x6cc210]; MOV dword ds:0x74f0e8,1

That region ends at 0x75af8c, so the clear also drops the class counter at 0x75af64 and
the free list (its count at 0x75af88, its indices from 0x75af68). Then:

        MOV EDI,ds:[0x6cc218]; PUSH 0x74f0ec; CALL EDI            ; EnterCriticalSection(global)
        EAX = ds:0x75af88                                          ; a free block left over?
            DEC EAX; ds:0x75af88 = EAX; EBX = [EAX*4+0x75af68]*0x17cc + 0x74f104
        CMP EAX,8 / JGE -> 0x409e45                                ; eight classes is the ceiling
            PUSH "Insufficient pre-allocated pool systems"; CALL 0x409020
            PUSH 0 x3; PUSH 0xe0000001; CALL ds:[0x6cc224]; RET 0   (RaiseException)
        else: EBX = EAX*0x17cc + 0x74f104; ds:0x75af64 = EAX+1

After leaving the global section the block is zeroed through the memset thunk (0x17cc
bytes), stored in the out word when there is one, and its own section at +0x4 is
initialized then entered. A name given goes into +0x17ac through `FUN_004135d0` with a
size of 0x20; that helper runs as game.exe's own code here: it logs code 87 and copies
nothing for a null argument, otherwise it writes the string plus one terminating zero and
answers how many bytes it wrote (probed on its own before this oracle was written). A
given name also gets a zero byte forced at +0x17cb whatever its length.

The slot count comes from the third word: an argument up to 0x10 gives one slot, else the
bit length of the argument minus one, less three (both branches read it signed, so a value
with the top bit set also gives one). More than forty slots would take the assert path
(line 0x866, a "Diablo 2.EXE" box, exit -1); the largest count a 32-bit word can ask for
is 28, so that path stays unexercised here. The loop then runs per slot:

    one slot (j), at 0x409f50:
        LEA ECX,[EDI+EDI*2]; SHL ECX,4; ADD ECX,EBX               ; slot base = block + 0x30j
        PUSH [base+0x20]; CALL ds:[0x6cc210]                       ; its section
        seed = 0x10 for j == 0 else 1 << (j+4); MOV [base+0x38],seed
        granularity: seed > 0xf4240 or seed*0x100 >= 0x40000 -> IDIV by 0x80000;
                     else seed*0x100 >= 0x10000 -> the constant 0x100 (no division here);
                     else IDIV by 0x10000. capacity = seed * that word
        quota -> [base+0x3c]; capacity = seed*quota -> [base+0x40]

Before the loop, +0x1c takes the slot count and +0x7a8 a zero. The tail memsets +0x7ac
for 0xffc bytes (which stops short of the name field), leaves the block section and
returns 0.

Each case plants the flag, the class counter, the free list and its indices, fills a
sentinel over the eight table entries plus an out word, runs the real bytes once and
compares the whole table, those globals, the out word, EAX and ESP with the model, plus a
log of what ran: the three section imports (wrapped so emu.py's no-op answers stand), each
memset thunk call with its destination byte and count, the logger strings and any
RaiseException. `--mutation-check` plants one defect at a time in the model:
slot_stride_40, first_seed_doubled, granularity_small_threshold_swapped,
capacity_keeps_the_seed, name_field_shifted, name_copy_skipped, out_word_skipped,
class_count_not_bumped, region_clear_short and tail_clear_reaches_the_name.

`d2d` is left out of the comparison: this oracle checks game.exe against the transcription
above, and the pool system's users are traced in runtime-support.md and src-frontier.md.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESP

import emu

FUNC = 0x409DD0
NAME = "pool_system_create"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M = 0xFFFFFFFF

INIT_FLAG = 0x74F0E8          # set to 1 by the first call whose out pointer is null
GLOBAL_CS = 0x74F0EC          # the section taken around the table
CLASS_COUNT = 0x75AF64        # how many table entries are taken
FREE_LIST = 0x75AF68          # free entries, one index dword each
FREE_COUNT = 0x75AF88         # how many of those indices are live
BLOCK_BASE = 0x74F104         # the table itself
STRIDE = 0x17CC               # bytes per pool system entry
CLASS_LIMIT = 8               # the ninth request takes the error path
REGION = (INIT_FLAG, 0xBEA4)  # what a null out pointer clears: flag, counters, list
REGION_END = REGION[0] + REGION[1]

SLOTS_WORD = 0x1C             # slots an entry was asked for
FIRST_SLOT_WORD = 0x7A8       # written 0 here, read back by the block helpers
TAIL_CLEAR = (0x7AC, 0xFFC)   # the tail memset inside an entry
NAME_FIELD = 0x17AC           # the name copy inside an entry
NAME_LIMIT = 0x20             # its size; its last byte is forced to zero

SLOT_STRIDE = 0x30            # bytes per slot
SEED_OFF = 0x38               # smallest chunk a slot asks for
QUOTA_OFF = 0x3C              # chunks of that size it may hold at once
CAPACITY_OFF = 0x40           # seed * quota

MEMSET_THUNK = 0x681EF0       # memset(dst, byte, count); its caller cleans three words
LOGGER = 0x409020             # one C string, cleaned by its caller
COPY_REJECT = 0x41C340        # what FUN_004135d0 logs for a null argument (ret 4)

SENTINEL_ENTRY = b"\xa5" * STRIDE
SENTINEL_WORD = 0x5A5A5A5A
OVER_LIMIT = "Insufficient pre-allocated pool systems"
CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
# machine.call pushes RET_MAGIC under the three words it takes, so a plain RET of this
# function comes back with ESP one word above that return slot
N_ARGS = 3
ENTRY = SP_INIT - 4 * (N_ARGS + 1)
ESP_AFTER_RET = ENTRY + 4

KINDS = {emu.Emu.w_InitializeCriticalSection: "init",
         emu.Emu.w_EnterCriticalSection: "enter",
         emu.Emu.w_LeaveCriticalSection: "leave"}

# names the cases use; short, long and empty ones, since the copy is bounded at 0x20 bytes
NAME_POOL = (b"", b"G", b"Global Pool System", b"x" * 31, b"x" * 40, b"d2d pool",
             b"\x00tail", b"Q" * 29)
REQUEST_POOL = (0, 1, 2, 0x10, 0x11, 0x17, 0x100, 0x40000, 0x40001, 1 << 20,
                (1 << 30) - 1, 0x7FFFFFFF, 0x80000001, 0xFFFFFFFF)


def s32(value):
    value &= M
    return value - (1 << 32) if value & 0x80000000 else value


def seed_of(index):
    """The size a slot starts at: 0x10 for the first, a doubling after that."""
    return 0x10 if index == 0 else 1 << (index + 4)


def slot_fields(seed, mutation=None):
    """The quota word and the capacity a slot gets from its seed."""
    shifted = (seed * 0x100) & M
    if seed > 0xF4240 or shifted >= 0x40000:            # 0x80000 split into whole chunks
        quota = 0x80000 // seed
        return quota, seed * quota
    if shifted >= 0x10000:                             # this branch stores a constant instead
        if mutation == "middle_case_divides":
            quota = 0x100 // seed
            return quota, seed * quota
        return 0x100, seed * 0x100
    quota = 0x10000 // seed                             # 0x10000 split into whole chunks
    return quota, seed * quota


def slot_count(requested):
    """Slots an entry gets from the third word, which both branches read signed."""
    if s32(requested) <= 0x10:
        return 1
    return ((requested - 1) & M).bit_length() - 3


def fixed_cases():
    # (out pointer given, name or None, slots asked for, then the planted state)
    return [
        (True, b"Global Pool System", 0x40000, (1, 0, 0, ())),   # a fresh entry with 16 slots
        (False, None, 0x10, (0, 3, 2, (1, 4))),                  # the clear drops both counters
        (True, b"d2d pool", 0x11, (1, 2, 1, (5,))),              # recycles entry 5
        (True, None, 0xFFFFFFFF, (1, 8, 0, ())),                 # the ceiling: no entry taken
        (False, b"x" * 40, 1 << 30, (1, 0, 0, ())),              # clear plus a long name
        (True, b"", 0x80000001, (0, 1, 0, (2,))),               # a signed reading gives one slot
    ]


def make_case(rng):
    return (bool(rng.getrandbits(1)), rng.choice(NAME_POOL),
            rng.choice(REQUEST_POOL) if rng.getrandbits(2) else rng.getrandbits(32),
            (rng.choice((0, 1)), rng.randrange(0, CLASS_LIMIT + 2), rng.randrange(0, 4),
             tuple(rng.randrange(0, CLASS_LIMIT) for _ in range(3))))


def untouched(cleared):
    """A table entry the call does not reach: sentinel, or zeroed where the clear ran."""
    def one(slot):
        start = BLOCK_BASE + slot * STRIDE
        cut = max(0, min(REGION_END, start + STRIDE) - start) if cleared else 0
        return b"\x00" * cut + SENTINEL_ENTRY[cut:]
    return tuple(one(slot) for slot in range(CLASS_LIMIT))


def plan(case, mutation=None):
    """Everything the call should leave behind, from the disassembly and the case."""
    gives_out, name, requested, planted = case
    flag, classes, frees, indices = planted
    cleared = not gives_out                                    # a null out pointer clears the region

    memsets, sections, texts, raises = [], [], [], []
    if cleared:
        if mutation != "region_clear_short":                   # what the model believes it covers
            memsets.append((REGION[0], 0, REGION[1]))
            flag, classes, frees = 1, 0, 0
            indices = (0,) * len(indices)                      # the list lives inside the region
        sections.append(("init", GLOBAL_CS))
    sections.append(("enter", GLOBAL_CS))

    if frees:
        index = indices[frees - 1]                             # the counter drops before the read
        frees -= 1
        recycled = True
    elif classes >= CLASS_LIMIT:
        sections.append(("leave", GLOBAL_CS))
        texts.append(OVER_LIMIT)
        raises.append((0xE0000001, 0, 0, 0))
        return {"state": (flag, classes, frees) + indices, "table": b"".join(untouched(cleared)),
                "out_word": SENTINEL_WORD if gives_out else None, "memsets": tuple(memsets),
                "sections": tuple(sections), "texts": tuple(texts), "raises": tuple(raises),
                "eax": 0, "esp": ESP_AFTER_RET}
    else:
        index = classes                                        # a fresh entry, read before it moves
        recycled = False

    if not recycled and mutation != "class_count_not_bumped":
        classes += 1
    sections.append(("leave", GLOBAL_CS))
    base = BLOCK_BASE + index * STRIDE
    memsets.append((base, 0, STRIDE))
    sections.append(("init", base + 4))
    sections.append(("enter", base + 4))

    count = slot_count(requested)
    if count > 0x28:                                           # a 32-bit word cannot ask for that
        raise AssertionError("slot count over the assert limit")
    body = bytearray(STRIDE)                                   # what the entry clear already zeroed
    struct.pack_into("<I", body, SLOTS_WORD, count & M)
    struct.pack_into("<I", body, FIRST_SLOT_WORD, 0)
    step_size = SLOT_STRIDE + (0x10 if mutation == "slot_stride_40" else 0)
    for slot in range(count):
        at = step_size * slot
        sections.append(("init", base + at + 0x20))          # the slot's section, not entered
        seed = seed_of(slot)
        if mutation == "first_seed_doubled" and slot == 0:
            seed = 0x20
        struct.pack_into("<I", body, at + SEED_OFF, seed & M)
        quota, capacity = slot_fields(seed, mutation)
        if mutation == "capacity_keeps_the_seed":
            capacity = seed
        struct.pack_into("<I", body, at + QUOTA_OFF, quota & M)
        struct.pack_into("<I", body, at + CAPACITY_OFF, capacity & M)
    field = NAME_FIELD + 1 if mutation == "name_field_shifted" else NAME_FIELD
    if name is not None and mutation != "name_copy_skipped":
        chars = name.split(b"\0")[0][:NAME_LIMIT - 1]          # the copy stops at a zero byte
        body[field:field + len(chars)] = chars
        body[field + min(len(chars), STRIDE - field - 1)] = 0   # the copy's own terminator
    tail_len = TAIL_CLEAR[1]
    if mutation == "tail_clear_reaches_the_name":               # a memset that runs past it
        tail_len = STRIDE - TAIL_CLEAR[0]
        body[TAIL_CLEAR[0]:TAIL_CLEAR[0] + tail_len] = b"\x00" * tail_len
    sections.append(("leave", base + 4))
    memsets.append((base + TAIL_CLEAR[0], 0, tail_len))

    table = list(untouched(cleared))
    table[index] = bytes(body)
    out_word = SENTINEL_WORD if mutation == "out_word_skipped" else base
    return {"state": (flag, classes, frees) + indices, "table": b"".join(table),
            "out_word": None if not gives_out else out_word, "memsets": tuple(memsets),
            "sections": tuple(sections), "texts": tuple(texts), "raises": tuple(raises),
            "eax": 0, "esp": ESP_AFTER_RET}


MUTATIONS = ("slot_stride_40", "first_seed_doubled", "middle_case_divides",
             "capacity_keeps_the_seed", "name_field_shifted", "name_copy_skipped",
             "out_word_skipped", "class_count_not_bumped", "region_clear_short",
             "tail_clear_reaches_the_name")


class Rig:
    """One emulator with the table state planted and its imports logged."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.memsets = ()
        self.sections = ()
        self.texts = ()
        self.raises = ()
        for addr, entry in list(self.machine.slots.items()):
            kind = KINDS.get(entry[1])
            if kind is not None:
                self.machine.slots[addr] = (kind, self.on_section(kind, entry[1]))
            elif entry[0].endswith("RaiseException"):
                self.machine.slots[addr] = (entry[0], self.on_raise)
        self.machine.hook(MEMSET_THUNK, self.on_memset, 0)
        self.machine.hook(LOGGER, self.on_logger, 0)
        self.machine.hook(COPY_REJECT, self.on_reject, 1)

    def on_raise(self, e):
        """The exception import the ceiling path goes through: a real process raises there,
        so this one answers and the code's own tail unwinds past the call."""
        self.raises += ((e.arg(0), e.arg(1), e.arg(2), e.arg(3)),)
        return 0, 0

    def on_section(self, kind, original):
        """Note which pointer a section import took and keep emu.py's answer for it."""
        def handler(e):
            self.sections += ((kind, e.arg(0)),)
            return original(e)
        return handler

    def on_memset(self, e):
        """0x681ef0: fills its count bytes like the CRT does and answers the buffer."""
        dst, byte, count = e.arg(0), e.arg(1), e.arg(2)
        self.memsets += ((dst, byte, count),)
        e.mu.mem_write(dst, bytes([byte & 0xFF]) * count)
        return dst

    def on_logger(self, e):
        """0x409020: one C string, cleaned by its caller."""
        self.texts += (e.cstr(e.arg(0)),)
        return 0

    def on_reject(self, e):
        """0x41c340: what FUN_004135d0 logs for a null argument; it answers nothing useful."""
        self.texts += (("reject", e.arg(0)),)
        return 0

    def run(self, case):
        machine = self.machine
        gives_out, name, requested, planted = case
        flag, classes, frees, indices = planted
        self.memsets = ()
        self.sections = ()
        self.texts = ()
        self.raises = ()
        for addr, value in ((INIT_FLAG, flag), (CLASS_COUNT, classes), (FREE_COUNT, frees)):
            machine.w32(addr, value)
        for position, index in enumerate(indices):
            machine.w32(FREE_LIST + 4 * position, index)
        machine.mu.mem_write(BLOCK_BASE, SENTINEL_ENTRY * CLASS_LIMIT)
        out_addr = None if not gives_out else machine.alloc(16)
        if out_addr is not None:
            machine.w32(out_addr, SENTINEL_WORD)                # a word the call may replace
        name_ptr = None if name is None else machine.put(name + b"\0")
        machine.call(FUNC, 0 if out_addr is None else out_addr,
                     0 if name_ptr is None else name_ptr, requested,
                     ecx=0x99999999, edx=0x88888888, limit=CALL_LIMIT)
        left = (machine.r32(INIT_FLAG), machine.r32(CLASS_COUNT), machine.r32(FREE_COUNT))
        left += tuple(machine.r32(FREE_LIST + 4 * position) for position in range(len(indices)))
        return {"state": left,
                "table": machine.read(BLOCK_BASE, CLASS_LIMIT * STRIDE),
                "out_word": None if out_addr is None else machine.r32(out_addr),
                "memsets": self.memsets, "sections": self.sections,
                "texts": self.texts, "raises": self.raises,
                "eax": machine.mu.reg_read(UC_X86_REG_EAX),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def describe(key, got, want):
    if key == "table" and isinstance(got, bytes) and isinstance(want, bytes):
        for slot in range(len(want) // STRIDE):
            chunk = slice(slot * STRIDE, (slot + 1) * STRIDE)
            if got[chunk] != want[chunk]:
                for offset in range(STRIDE):
                    if got[chunk][offset] != want[chunk][offset]:
                        return (f"table[{slot}] at +0x{offset:x}: "
                                f"got 0x{got[chunk][offset]:02x} want 0x{want[chunk][offset]:02x}")
    if isinstance(got, bytes) and isinstance(want, bytes):
        return f"{key}: got {len(got)} bytes, want {len(want)}"
    return f"{key}: got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    rig = Rig(exe)
    fixed = fixed_cases()
    rng = random.Random(seed)
    for number in range(1, count + 1):
        case = fixed[number - 1] if number <= len(fixed) else make_case(rng)
        got = rig.run(case)
        want = plan(case, mutation)
        for key in ("state", "table", "out_word", "memsets", "sections", "texts",
                    "raises", "eax", "esp"):
            if got[key] != want[key]:
                return f"case {number} FUN_{FUNC:08x}: {describe(key, got[key], want[key])}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        parser.error("--exe is required")
    if args.count < 0:
        parser.error("--count must not be negative")
    exe = Path(args.exe)
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not the game.exe 1.14d this oracle reads")
    if args.mutation_check:
        effective = max(args.count, 12)
        baseline = check(exe, args.seed, effective)
        if baseline is not None:
            print(f"FAIL baseline: {baseline}")
            return 1
        for mutation in MUTATIONS:
            found = check(exe, args.seed, effective, mutation)
            if found is None:
                print(f"FAIL mutation {mutation} not caught")
                return 1
            print(f"caught {mutation}: {found}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} {NAME}")
        return 0
    found = check(exe, args.seed, args.count)
    if found is not None:
        print(found)
        return 1
    fixed = len(fixed_cases())
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({min(fixed, args.count)} of them fixed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())