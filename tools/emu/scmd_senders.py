# SPDX-License-Identifier: GPL-3.0-or-later
"""Check game.exe 1.14d's server-to-client packet builders of GAME/SCmd.cpp.

Every builder takes the client in ECX (it copies ECX to EDI) and hands one packet
buffer to the queue function FUN_0053b280(buffer, size), which reads the client
from EDI. Most builders are fastcall: EDX is the packet id byte or a pointer, the
stack holds the rest (`ret 4 * n`). The oracle runs the stock builders with the
queue hooked (it logs EDI, the buffer bytes and the size) and compares the queued
packet with a model written from the disassembly, over random and boundary
arguments. Garbage in the unused upper bytes of every register and stack word
shows a builder that reads more than its model says.

The queue FUN_0053b280 itself runs unhooked on a fake client (head +0x1b8,
tail +0x1bc, free list +0x1c0; block = u32 length, 0x200 data bytes, u32 next at
+0x204; 0x208 bytes from the pool allocator 0x40b430 with ".\\GAME\\SCmd.cpp", 0xa0).

Covers: FUN_0053b280 queue, 0053b320, 0053b340, 0053b390, 0053b430, 0053b4b0,
0053b520, 0053b570, 0053b9f0, 0053ba40, 0053baa0, 0053bb00, 0053bb70, 0053bc10,
0053bdd0, 0053be40, 0053bee0, 0053bfd0, 0053c0e0, 0053c150, 0053c190, 0053c320,
0053c3f0, 0053c590, 0053c900, 0053cb30, 0053cb80, 0053d2e0, 0053d4d0, 0053d710,
0053d780, 0053d7e0, 0053d8d0, 0053d960, 0053e020, 0053e060, 0053e1a0, 0053e9b0.
Then (their cases follow the others in the fixture): 0053b3d0, 0053bc50,
0053c8d0, 0053ca90, 0053cab0, 0053cbe0, 0053d700, 0053db70 (its four unwritten
bytes are the stack's: filled with 0xaa first), 0053dfb0, 0053dfe0 and the
packet of 0053e8f0 (0x59, names of 0..19 bytes; the calls after its queue,
0x53_7860 / 0x53_87C0 / 0x55_2F60, are hooked to 0, so 0x53_DA90 isn't reached).
Then the unit batch, the builders that read units, rooms and lists (UnitRig says what is real and what scripted),
each run over a stack filled with 0xaa so a byte it never writes shows: 0053bc90, 0053bcd0, 0053bd10, 0053e260, 0053e290,
0053b5f0, 0053b710,
0053c4a0, 0053c5d0, 0053d530,
0053c940, 0053d9c0, 0053db90, 0053ddc0, 0053de50, 0053df00,
0053c750, 0053c850, 0053cad0, 0053d830, 0053d840,
0053b400, 0053b470, 0053c1d0, 0053d220, 0053d370, 0053d3c0, 0053d7b0, 0053d850, 0053d880, 0053d900 (0x62_22C0, the
object's interact type, scripted), 0053da10, 0053da40, 0053db20, 0053dff0, 0053e0a0, 0053e0e0, 0053e110, 0053e8d0,
0053de20 with 0053ddf0, 0053dec0 with 0053de90, 0053df80 with 0053df50 (the walk 0x55_38D0 and its state test real, the
state itself 0x62_5B70 scripted), 0053e130 (into the queue's head block, filled with 0xaa),
0053eae0 through 0053ec00, 0053ec20, 0053ec90, 0053ecf0, 0053ed50, 0053edb0, 0053ee10, 0053ee70, 0053eed0, 0053eef0,
0053ef10 and 0053ef30, 0053cef0 through 0053d090, 0053d0b0, 0053d0d0, 0053d0f0, 0053d110, 0053d2c0, 0053d350, 0053d420
and 0053d4b0, each with 0053ea50 after it (the item's bits 0x63_13E0, its category 0x62_3D60 and its ItemsTxt row
0x63_35F0 scripted; its flags, page byte, place and inventory walk real),
0053e2e0 (the monster's data, path, MonStats2 and ItemStatCost rows and stat list real; its life and maximum, the
player that leads it 0x58_F0D0 and its PetType row 0x57_4A20 scripted).

Hooked (their work is not claimed): 0x53_FD40 (game difficulty seed, returns a
dword), 0x40_B430 / 0x40_B480 (pool, logged), 0x40_8A60 (fatal report, logged),
0x68_1E09 (exit(-1), stops the run). The bit writers 0x41_0E40 / 0x41_0EB0 /
0x41_0E90, the name copy 0x41_35D0 and the CRT memset / memcpy run as stock.

Usage: D2_MPQ_DIR=<MPQ folder> uv run python scmd_senders.py [--mutation-check]
"""
import random
import struct
import sys

import _monster_world as mw
from _monster_world import require
from unicorn.x86_const import UC_X86_REG_EDI

QUEUE = 0x53_B280
FATAL_REPORT = 0x40_8A60
FATAL_EXIT = 0x68_1E09
SEED = 0x53_FD40
FILE_STR = 0x6CC837          # the first argument of every fatal report
BLOCK, DATA, NEXT = 0x208, 4, 0x204
MUTATIONS = (
    "queue-limit-0x1ff", "queue-limit-0x201", "queue-reuses-freelist-ignored", "queue-no-link-to-old-tail",
    "queue-appends-at-zero", "queue-length-not-added", "queue-appends-to-head",
    "fixed-field-swapped", "fixed-width-truncated", "fixed-id-wrong",
    "flags-swapped", "unit-null-id-zero", "unit-id-offset", "fatal-bound-7", "fatal-bound-0x100",
    "delta-signed-compare", "delta-boundary-0x100", "delta-boundary-0xfffe-inclusive", "delta-wide-uses-delta", "tier-value-24-bit",
    "delta2-first-range-includes-zero", "delta2-bound-0xfe", "delta2-wide-uses-delta",
    "ushort-bound-0x100", "stat-bound-32-bit", "ushort-tier-0x100", "ushort-tier-0xfffe", "d2e0-null-byte-zero", "d2e0-null-id-zero",
    "d4d0-flag-id", "copy-one-short", "copy-d7e0-skips-tail", "bits-msb-first", "bits-width-14", "bits-size-no-round",
    "zero-packet-wrong-size", "null-edi-still-copies", "assign-name-15", "7e-tail-zero",
    "object-unknown-sent",
    "move-velocity-wraps", "move-velocity-floor", "move-type-6-kept", "move-target-ignored",
    "move-type-8-kept", "move-unknown-sent", "chase-type-1",
    "cast-last-room-missed", "cast-missing-unseen", "cast-alternate-low-byte", "cast-skill-32-bit",
    "level-tail-zero", "level-leader-ignored", "level-nobody-sent", "list-bound-0xff", "list-bound-0x101", "list-reversed",
    "join-length-short", "join-word-20-zero", "relation-byte",
    "party-null-id-zero", "portal-name-16", "portal-tail-zero", "portal-lost-sent",
    "chat-name-16", "chat-bound-0x101", "event-bound-0x11",
    "stackable-cursor-kept", "stackable-none-minus-one", "equipment-none-zero", "hotkey-skill-16-bit", "hotkey-left-low-byte",
    "player-stat-bound-0x100", "raw-size-byte",
    "everyone-ghosts-too", "everyone-first-only", "places-length-exact", "places-tail-zero", "places-empty-sent",
    "contents-seal-ignored", "contents-owner-player", "store-page-kept",
    "assign-fifteen-stats", "assign-four-choices", "assign-nine-mods-no-end", "assign-owner-31", "assign-empty-one-bit",
)
mutation = None


def mut(name):
    """True while the model carries the deliberate defect `name` (--mutation-check)."""
    return mutation == name


def check(got, want, label):
    """Compare the emulated answer with the model; a mismatch stops the oracle."""
    require(got == want, f"{label}: game.exe {got!r}, model {want!r}")


def u(value, width):
    """`value` as `width` little-endian bytes."""
    return (value & ((1 << (8 * width)) - 1)).to_bytes(width, "little")


# Fixed layouts: address -> (stack words, packet size, [(offset, width, source)]); source is "dl" (EDX low
# byte), "edx" (EDX, its low `width` bytes), "aN" (stack word N) or an integer constant. Written from the disassembly.
FIXED = {
    0x53_B320: (0, 1, [(0, 1, "dl")]),
    0x53_B390: (4, 0xC, [(0, 1, "dl"), (1, 1, "a0"), (2, 4, "a1"), (6, 2, "a3"), (8, 4, "a2")]),
    0x53_B430: (5, 9, [(0, 1, "dl"), (1, 1, "a0"), (2, 4, "a1"), (6, 1, "a2"), (7, 1, "a3"), (8, 1, "a4")]),
    0x53_B520: (7, 0x10, [(0, 1, "dl"), (1, 1, "a0"), (2, 4, "a1"), (6, 1, "a2"), (7, 1, "a3"), (8, 4, "a4"),
                          (0xC, 2, "a5"), (0xE, 2, "a6")]),
    0x53_B9F0: (5, 0xC, [(0, 1, "dl"), (1, 4, "a0"), (5, 1, "a1"), (6, 1, "a2"), (7, 4, "a3"), (0xB, 1, "a4")]),
    0x53_BA40: (6, 0xC, [(0, 1, "dl"), (1, 4, "a0"), (5, 1, "a1"), (6, 2, "a2"), (8, 2, "a3"), (0xA, 1, "a4"),
                         (0xB, 1, "a5")]),
    0x53_BAA0: (7, 0x10, [(0, 1, "dl"), (1, 4, "a0"), (5, 1, "a1"), (6, 1, "a2"), (7, 4, "a3"), (0xB, 1, "a4"),
                          (0xC, 2, "a5"), (0xE, 2, "a6")]),
    0x53_BB00: (8, 0x10, [(0, 1, "dl"), (1, 4, "a0"), (5, 1, "a1"), (6, 2, "a2"), (8, 2, "a3"), (0xA, 1, "a4"),
                          (0xB, 1, "a5"), (0xC, 2, "a6"), (0xE, 2, "a7")]),
    0x53_BB70: (3, 10, [(0, 1, 0x6D), (1, 4, "edx"), (5, 2, "a0"), (7, 2, "a1"), (9, 1, "a2")]),
    0x53_BC10: (5, 0xB, [(0, 1, "dl"), (1, 1, "a0"), (2, 4, "a1"), (6, 2, "a2"), (8, 2, "a3"), (0xA, 1, "a4")]),
    0x53_C0E0: (8, 0x18, [(0, 1, 0xA3), (1, 1, "dl"), (2, 2, "a0"), (4, 2, "a1"), (6, 1, "a2"), (7, 4, "a3"),
                          (0xB, 1, "a4"), (0xC, 4, "a5"), (0x10, 4, "a6"), (0x14, 4, "a7")]),
    0x53_C150: (2, 7, [(0, 1, 0xAB), (1, 1, "dl"), (2, 4, "a0"), (6, 1, "a1")]),
    0x53_C190: (2, 8, [(0, 1, 0xA5), (1, 1, "dl"), (2, 4, "a0"), (6, 2, "a1")]),
    0x53_C590: (4, 0xD, [(0, 1, 0x23), (1, 1, "dl"), (2, 4, "a0"), (6, 1, "a1"), (7, 2, "a2"), (9, 4, "a3")]),
    0x53_CB30: (4, 0xD, [(0, 1, 0x7A), (1, 1, "dl"), (2, 1, "a0"), (3, 2, "a3"), (5, 4, "a2"), (9, 4, "a1")]),
    0x53_CB80: (6, 0x14, [(0, 1, 0x81), (1, 1, "a0"), (2, 2, "a3"), (4, 4, "a2"), (8, 4, "a1"), (0xC, 4, "a4"),
                          (0x10, 4, "a5")]),
    0x53_E1A0: (0, 3, [(0, 1, 0xA4), (1, 2, "edx")]),
}
# Fixed layouts that first reject a byte >= 6 in stack word 0 with the fatal report (call-site address).
FATAL6 = {
    0x53_B4B0: (7, 0xD, [(0, 1, "dl"), (1, 1, "a0"), (2, 4, "a1"), (6, 1, "a2"), (7, 2, "a3"), (9, 2, "a4"),
                         (0xB, 1, "a5"), (0xC, 1, "a6")], 0x53_B4F5),
    0x53_B570: (8, 0x10, [(0, 1, "dl"), (1, 1, "a0"), (2, 4, "a1"), (6, 1, "a2"), (7, 2, "a3"), (9, 2, "a4"),
                          (0xB, 1, "a5"), (0xC, 2, "a6"), (0xE, 2, "a7")], 0x53_B5BF),
}
# Whole-struct copies: address -> bytes copied from the structure EDX points at.
COPIES = {0x53_C900: 10, 0x53_D710: 6, 0x53_D780: 8, 0x53_D7E0: 15, 0x53_D8D0: 7, 0x53_D960: 0x15, 0x53_E060: 0x1A}
# The later batch, kept apart so the cases before them in the fixture stay as they were.
FIXED_LATER = {
    0x53_B3D0: (2, 6, [(0, 1, "dl"), (1, 1, "a0"), (2, 4, "a1")]),
    0x53_BC50: (2, 6, [(0, 1, 0x07), (1, 2, "a0"), (3, 2, "a1"), (5, 1, "dl")]),
    0x53_CA90: (0, 5, [(0, 1, 0x5C), (1, 4, "edx")]),
    0x53_CAB0: (0, 2, [(0, 1, 0x77), (1, 1, "dl")]),
    0x53_CBE0: (1, 6, [(0, 1, 0x79), (1, 1, "a0"), (2, 4, "edx")]),
    0x53_DFB0: (2, 10, [(0, 1, 0x8E), (1, 1, "a1"), (2, 4, "edx"), (6, 4, "a0")]),
}
COPIES_LATER = {0x53_C8D0: 0x28, 0x53_D700: 0x61, 0x53_DFE0: 2}
ASSIGN_PLAYER = 0x53_E8F0
ASSIGN_AFTER = {0x53_7860: 2, 0x53_87C0: 0, 0x55_2F60: 1, 0x53_DA90: 0}   # the calls after 0x59's queue: their pops
STACK_FILL = 0xAA
# Bit-packed packets: address -> (stack words, id, [(source, bits)]); EDX and stack words are 16-bit or 8-bit fields.
BITPACKED = {
    0x53_C320: (6, 0x95, [("dx", 15), ("a0", 15), ("a1", 15), ("a2", 16), ("a3", 16), ("a4", 8), ("a5", 8)]),
    0x53_C3F0: (4, 0x96, [("dx", 15), ("a0", 16), ("a1", 16), ("a2", 8), ("a3", 8)]),
}
EDGES = (0, 1, 0xFE, 0xFF, 0x100, 0xFFFE, 0xFFFF, 0x10000, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFE, 0xFFFFFFFF)


class Rig:
    """The emulated game.exe with the queue hooked and the fatal path logged."""

    def __init__(self):
        """Build the machine, hook the queue, the fatal report, exit and FUN_0053fd40."""
        self.w = mw.World()
        self.m = self.w.m
        self.queued, self.fatals, self.exited = [], [], False
        self.seed = 0
        self.seed_args = []
        self.m.hook(QUEUE, self._queue, 2)
        self.m.hook(FATAL_REPORT, self._report, 2)
        self.m.hook(FATAL_EXIT, self._exit, 1)
        self.m.hook(SEED, self._seed, 0)
        self.client = 0x1234_5670

    def _queue(self, current):
        """The queue hook: log (EDI, bytes, size)."""
        size = current.arg(1)
        self.queued.append((current.mu.reg_read(UC_X86_REG_EDI), bytes(current.read(current.arg(0), size)), size))

    def _report(self, current):
        """The fatal report: log both arguments (the file string and the call-site address)."""
        self.fatals.append((current.arg(0), current.arg(1)))

    def _exit(self, current):
        """exit(-1): stop the run."""
        self.exited = True
        current.mu.emu_stop()

    def _seed(self, current):
        """FUN_0053fd40: log ECX and return the scripted dword."""
        self.seed_args.append(current.mu.reg_read(mw.REGISTERS["ecx"]))
        return self.seed

    def call(self, address, stack, edx, ecx=None):
        """Run one builder; return (queued packets, fatals). Checks the `ret n` pop unless it exited."""
        self.queued.clear()
        self.fatals.clear()
        self.exited = False
        self.seed_args.clear()
        machine = self.m
        sp0 = mw.emu.STACK + mw.emu.STACK_SIZE - 0x1000 - 4 * (len(stack) + 1)
        machine.call(address, *stack, ecx=self.client if ecx is None else ecx, edx=edx, limit=mw.INSTRUCTION_LIMIT)
        if not self.exited:
            require(machine.mu.reg_read(mw.UC_X86_REG_EIP) == mw.emu.RET_MAGIC, f"{address:#x} did not return")
            popped = machine.mu.reg_read(mw.UC_X86_REG_ESP) - sp0 - 4
            require(popped == 4 * len(stack), f"{address:#x} popped {popped} bytes, expected {4 * len(stack)}")
        return list(self.queued), list(self.fatals), self.exited


def rand_word(rng):
    """A random 32-bit word, often an edge value."""
    return rng.choice(EDGES) if rng.random() < 0.4 else rng.getrandbits(32)


def fixed_model(spec, edx, stack):
    """Packet bytes of a fixed layout."""
    size, fields = spec
    out = bytearray(size)
    for offset, width, source in fields:
        if source == "dl":
            value = edx
        elif source == "edx":
            value = edx
        elif isinstance(source, int):
            value = source
        else:
            value = stack[int(source[1:])]
        out[offset:offset + width] = u(value, width)
    if mut("fixed-field-swapped"):
        pairs = [(a, b) for i, a in enumerate(fields[1:]) for b in fields[2 + i:] if a[1] == b[1]]
        if pairs:
            (o1, w1, _), (o2, w2, _) = pairs[0]
            out[o1:o1 + w1], out[o2:o2 + w2] = out[o2:o2 + w2], out[o1:o1 + w1]
    if mut("fixed-width-truncated") and size > 8:
        out[size - 1] = 0
    if mut("fixed-id-wrong"):
        out[0] ^= 1
    return bytes(out)


def bit_pack(values):
    """LSB-first bit packing of [(value, bits)]; returns the packed bytes (size rounded up)."""
    if mut("bits-msb-first"):
        values = [(v, b) for v, b in reversed(values)]
    accumulator = position = 0
    for value, bits in values:
        if mut("bits-width-14") and bits == 15:
            bits = 14
        accumulator |= (value & ((1 << bits) - 1)) << position
        position += bits
    size = position // 8 if mut("bits-size-no-round") else (position + 7) // 8
    return accumulator.to_bytes(max(size, 1) + 1, "little")[:size]


def delta_1a(edx, stack):
    """FUN_0053bdd0: x = EDX, y = stack[0]; the difference picks 0x1a, 0x1b or 0x1c."""
    d = (edx - stack[0]) & 0xFFFFFFFF
    wide = d > 0xFFFE
    if mut("delta-boundary-0xfffe-inclusive"):
        wide = d > 0xFFFF
    signed = d - (1 << 32) if d & 0x80000000 else d
    if mut("delta-signed-compare"):
        wide = signed > 0xFFFE
    narrow = signed < 0xFF
    if mut("delta-boundary-0x100"):
        narrow = signed < 0x100
    if wide:
        return u(0x1C, 1) + u(edx, 4)
    if narrow:
        return u(0x1A, 1) + u(d, 1)
    return u(0x1B, 1) + u(d, 2)


def delta_19(edx, stack):
    """FUN_0053e9b0: x = EDX, y = stack[0]; difference 1..0xfe is 0x19, else x with a 0x0e byte."""
    d = (edx - stack[0]) & 0xFFFFFFFF
    first = 0 < d < 0xFF if not mut("delta2-first-range-includes-zero") else d < 0xFF
    if mut("delta2-bound-0xfe"):
        first = 0 < d < 0xFE
    if first:
        return u(0x19, 1) + u(d, 1)
    if edx < 0xFF:
        return b"\x1d\x0e" + u(edx, 1)
    if edx < 0xFFFF:
        return b"\x1e\x0e" + u(edx, 2)
    return b"\x1f\x0e" + u(d if mut("delta2-wide-uses-delta") else edx, 4)


def ushort_tier(edx, stack):
    """FUN_0053be40: u16 EDX is a byte index (fatal at >= 0xff), stack[0] the value: 1, 2 or 4 bytes."""
    value = stack[0]
    if mut("tier-value-24-bit"):
        value &= 0xFFFFFF
    if value < 0xFF:
        return u(0x1D, 1) + u(edx, 1) + u(value, 1)
    if value < 0xFFFF:
        return u(0x1E, 1) + u(edx, 1) + u(value, 2)
    return u(0x1F, 1) + u(edx, 1) + u(value, 4)


def unit_id(unit_ptr, rig):
    """The u32 at unit+0xc, or 0xffffffff for a null unit."""
    if unit_ptr == 0:
        return 0 if mut("unit-null-id-zero") else 0xFFFFFFFF
    offset = 0x10 if mut("unit-id-offset") else 0xC
    return struct.unpack("<I", rig.m.read(unit_ptr + offset, 4))[0]


def run_fixed(rig, rng, count):
    """The fixed-layout builders over random and edge arguments."""
    cases = 0
    for address, (nstack, size, fields) in FIXED.items():
        for _ in range(count):
            edx = rand_word(rng)
            stack = [rand_word(rng) for _ in range(nstack)]
            ecx = rng.choice((rig.client, 0, 0xFFFFFFFF))
            queued, fatals, _ = rig.call(address, stack, edx, ecx)
            want = fixed_model((size, fields), edx, stack)
            check(queued, [(ecx, want, size)], f"{address:#x} edx={edx:#x} stack={stack}")
            check(fatals, [], f"{address:#x} fatal")
            cases += 1
    for address, (nstack, size, fields, site) in FATAL6.items():
        bound = 7 if mut("fatal-bound-7") else 6
        for _ in range(count):
            edx = rand_word(rng)
            stack = [rand_word(rng) for _ in range(nstack)]
            if rng.random() < 0.5:
                stack[0] = (stack[0] & ~0xFF) | rng.choice((0, 1, 5, 6, 7, 0xFF, rng.getrandbits(8)))
            queued, fatals, exited = rig.call(address, stack, edx)
            if (stack[0] & 0xFF) >= bound:
                check((queued, fatals, exited), ([], [(FILE_STR, site)], True), f"{address:#x} fatal stack0={stack[0]:#x}")
            else:
                want = fixed_model((size, fields), edx, stack)
                check((queued, fatals, exited), ([(rig.client, want, size)], [], False), f"{address:#x} ok")
            cases += 1
    return cases


def run_copies(rig, rng, count):
    """The builders that copy n bytes of the structure at EDX."""
    cases = 0
    for address, length in COPIES.items():
        for _ in range(count):
            data = bytes(rng.getrandbits(8) for _ in range(0x30))
            pointer = rig.m.alloc(0x30)
            rig.m.mu.mem_write(pointer, data)
            queued, fatals, _ = rig.call(address, [], pointer)
            n = length - 1 if mut("copy-one-short") else length
            want = data[:n]
            if mut("copy-d7e0-skips-tail") and address == 0x53_D7E0:
                want = data[:14] + b"\0"
            check((queued, fatals), ([(rig.client, want, length)], []), f"{address:#x} copy {length}")
            cases += 1
    return cases


def run_zero_packet(rig, rng):
    """FUN_0053e020: id 0x8f and 32 zero bytes; ECX only."""
    queued, fatals, _ = rig.call(0x53_E020, [], rng.getrandbits(32))
    zeros = 0x1F if mut("zero-packet-wrong-size") else 0x20
    check((queued, fatals), ([(rig.client, b"\x8f" + bytes(zeros), zeros + 1)], []), "0x8f zero packet")
    return 1


def assign_model(edx, stack, name):
    """FUN_0053e8f0's 26 bytes: 0x59, u32 EDX, u8 a0, the name's first 16 bytes, u16 a2, u16 a3."""
    out = bytearray(0x1A)
    out[0] = 0x59
    out[1:5] = u(edx, 4)
    out[5] = stack[0] & 0xFF
    field = name[:15] if mut("assign-name-15") else name[:16]
    out[6:6 + len(field)] = field
    out[0x16:0x18] = u(stack[2], 2)
    out[0x18:0x1A] = u(stack[3], 2)
    return bytes(out)


def later_rig(rig):
    """The hooks the later batch needs: FUN_0053e8f0's calls after its queue answer 0."""
    if not getattr(rig, "later", False):
        for address, nstack in ASSIGN_AFTER.items():
            rig.m.hook(address, lambda _current: 0, nstack)
        rig.later = True


def call_filled(rig, address, stack, edx, ecx=None):
    """A builder run with the stack below it filled with STACK_FILL (FUN_0053db70's unwritten bytes)."""
    top = mw.emu.STACK + mw.emu.STACK_SIZE - 0x1000
    rig.m.mu.mem_write(top - 0x200, bytes([STACK_FILL]) * 0x200)
    return rig.call(address, stack, edx, ecx)


def call_assign(rig, rng):
    """FUN_0053e8f0 on a random name of 0..19 bytes; returns (args, name, queued, fatals)."""
    edx = rand_word(rng)
    stack = [rand_word(rng), 0, rand_word(rng), rand_word(rng)]
    name = bytes(rng.randrange(1, 256) for _ in range(rng.choice((0, 1, 15, 16, 17, 19, rng.randrange(20)))))
    stack[1] = rig.m.put(name + b"\0")
    queued, fatals, _ = rig.call(ASSIGN_PLAYER, stack, edx)
    return [edx, stack[0], stack[2], stack[3]], name, queued, fatals


def run_later(rig, rng, count):
    """The later batch: fixed layouts, copies, FUN_0053db70's stack bytes and FUN_0053e8f0's packet."""
    later_rig(rig)
    cases = 0
    for address, (nstack, size, fields) in FIXED_LATER.items():
        for _ in range(count):
            edx = rand_word(rng)
            stack = [rand_word(rng) for _ in range(nstack)]
            queued, fatals, _ = rig.call(address, stack, edx)
            check((queued, fatals), ([(rig.client, fixed_model((size, fields), edx, stack), size)], []), f"{address:#x}")
            cases += 1
    for address, length in COPIES_LATER.items():
        for _ in range(count):
            data = bytes(rng.getrandbits(8) for _ in range(0x70))
            pointer = rig.m.alloc(0x70)
            rig.m.mu.mem_write(pointer, data)
            queued, fatals, _ = rig.call(address, [], pointer)
            n = length - 1 if mut("copy-one-short") else length
            check((queued, fatals), ([(rig.client, data[:n], length)], []), f"{address:#x} copy {length}")
            cases += 1
    queued, fatals, _ = call_filled(rig, 0x53_DB70, [], rand_word(rng))
    tail = bytes(4) if mut("7e-tail-zero") else bytes([STACK_FILL]) * 4
    check((queued, fatals), ([(rig.client, b"\x7e" + tail, 5)], []), "0x53db70 stack bytes")
    cases += 1
    for _ in range(count * 2):
        args, name, queued, fatals = call_assign(rig, rng)
        want = assign_model(args[0], [args[1], 0, args[2], args[3]], name)
        check((queued, fatals), ([(rig.client, want, 0x1A)], []), f"0x53e8f0 name {len(name)}")
        cases += 1
    return cases


def run_difficulty(rig, rng, count):
    """FUN_0053b340: id, difficulty byte, seed dword (FUN_0053fd40 on the game), two flags."""
    cases = 0
    for _ in range(count):
        game = rig.m.alloc(0x100)
        raw = bytes(rng.getrandbits(8) for _ in range(0x100))
        flags = [rng.choice((0, 0, 1, 0x100, 0x80000000)) for _ in range(2)]
        raw = bytearray(raw)
        raw[0x70:0x74] = u(flags[0], 4)
        raw[0x74:0x78] = u(flags[1], 4)
        rig.m.mu.mem_write(game, bytes(raw))
        rig.seed = rng.getrandbits(32)
        edx = rand_word(rng)
        queued, fatals, _ = rig.call(0x53_B340, [game], edx)
        difficulty = raw[0x6D]
        flag_a, flag_b = int(flags[0] != 0), int(flags[1] != 0)
        if mut("flags-swapped"):
            flag_a, flag_b = flag_b, flag_a
        want = u(edx, 1) + bytes([difficulty]) + u(rig.seed, 4) + bytes([flag_a, flag_b])
        check((queued, fatals, rig.seed_args), ([(rig.client, want, 8)], [], [game]), "0x53b340")
        cases += 1
    return cases


def run_delta(rig, rng, count):
    """FUN_0053bdd0, 0053e9b0, 0053be40: the one/two/four-byte tiers."""
    cases = 0
    pairs = []
    for _ in range(count):
        x = rand_word(rng)
        d = rng.choice((0, 1, 0xFE, 0xFF, 0x100, 0xFFFD, 0xFFFE, 0xFFFF, 0x10000, 0xFFFFFFFF, 0x80000000, rng.getrandbits(32)))
        pairs.append((x, (x - d) & 0xFFFFFFFF))
    for x, y in pairs:
        for address, model in ((0x53_BDD0, delta_1a), (0x53_E9B0, delta_19)):
            queued, fatals, _ = rig.call(address, [y], x)
            want = model(x, [y])
            check((queued, fatals), ([(rig.client, want, len(want))], []), f"{address:#x} x={x:#x} y={y:#x}")
            cases += 1
    bound = 0x100 if mut("ushort-bound-0x100") else 0xFF
    for _ in range(count):
        edx = rng.choice((0, 1, 0xFE, 0xFF, 0x100, 0xFFFF, rng.getrandbits(32), (rng.getrandbits(16) << 16) | rng.randrange(0xFF)))
        y = rng.choice(EDGES + (rng.getrandbits(32),))
        queued, fatals, exited = rig.call(0x53_BE40, [y], edx)
        if (edx if mut("stat-bound-32-bit") else edx & 0xFFFF) >= bound:
            check((queued, fatals, exited), ([], [(FILE_STR, 0x53_BE5A)], True), f"0x53be40 fatal edx={edx:#x}")
        else:
            want = ushort_tier(edx & 0xFFFF, [y])
            check((queued, fatals, exited), ([(rig.client, want, len(want))], [], False), f"0x53be40 edx={edx:#x} y={y:#x}")
        cases += 1
    return cases


def run_unit_tiers(rig, rng, count):
    """FUN_0053bee0 and 0053bfd0: the unit id (unit+0xc, or -1 for null) with a 1/2/4-byte value."""
    cases = 0
    unit = rig.m.alloc(0x40)
    for _ in range(count):
        word = rng.getrandbits(32)
        rig.m.mu.mem_write(unit, bytes(rng.getrandbits(8) for _ in range(0x40)))
        pointer = rng.choice((unit, unit, 0))
        ident = unit_id(pointer, rig)
        index = rng.choice((0, 1, 0xFE, 0xFF, 0x100, 0x1FF, word & 0xFFFF, word, (rng.getrandbits(16) << 16) | rng.randrange(0xFF)))
        value = rng.choice(EDGES + (word,))
        fatal = (index & 0xFFFF) >= (0x100 if mut("fatal-bound-0x100") else 0xFF)
        queued, fatals, exited = rig.call(0x53_BEE0, [index, value], pointer)
        if fatal:
            check((queued, fatals, exited), ([], [(FILE_STR, 0x53_BEFE)], True), f"0x53bee0 fatal index={index:#x}")
        else:
            tier1 = 0xFE if mut("ushort-tier-0x100") else 0xFF
            tier2 = 0xFFFE if mut("ushort-tier-0xfffe") else 0xFFFF
            head = u(index, 1) + u(ident, 4)
            if value < tier1:
                want = u(0x9E, 1) + head + u(value, 1)
            elif value < tier2:
                want = u(0x9F, 1) + head + u(value, 2)
            else:
                want = u(0xA0, 1) + head + u(value, 4)
            check((queued, fatals, exited), ([(rig.client, want, len(want))], [], False), f"0x53bee0 v={value:#x}")
        cases += 1
        first = rand_word(rng)
        second = rng.choice((first, (first + rng.choice((0, 1, 0xFE, 0xFF, 0x100, 0xFFFE, 0xFFFF, 0x10000))) & 0xFFFFFFFF,
                             rand_word(rng)))
        queued, fatals, exited = rig.call(0x53_BFD0, [index, first, second], pointer)
        if fatal:
            check((queued, fatals, exited), ([], [(FILE_STR, 0x53_BFF0)], True), f"0x53bfd0 fatal index={index:#x}")
        else:
            d = (second - first) & 0xFFFFFFFF
            head = u(index, 1) + u(ident, 4)
            if d < 0xFF:
                want = u(0xA1, 1) + head + u(d, 1)
            elif d > 0xFFFE:
                want = u(0xA0, 1) + head + u(d if mut("delta-wide-uses-delta") else first, 4)
            else:
                want = u(0xA2, 1) + head + u(d, 2)
            check((queued, fatals, exited), ([(rig.client, want, len(want))], [], False), f"0x53bfd0 d={d:#x}")
        cases += 1
    return cases


def run_misc(rig, rng, count):
    """FUN_0053d2e0 (a null-able record), FUN_0053d4d0 (0x4d / 0x9a by a flag word)."""
    cases = 0
    for _ in range(count):
        record = rig.m.alloc(0x20)
        raw = bytes(rng.getrandbits(8) for _ in range(0x20))
        rig.m.mu.mem_write(record, raw)
        pointer = rng.choice((record, 0))
        if pointer:
            want = b"\x42" + raw[0:1] + raw[12:16]
        else:
            want = b"\x42" + (b"\0" if mut("d2e0-null-byte-zero") else b"\x06") + b"\xff\xff\xff\xff"
            if mut("d2e0-null-id-zero"):
                want = b"\x42\x06\0\0\0\0"
        queued, fatals, _ = rig.call(0x53_D2E0, [], pointer)
        check((queued, fatals), ([(rig.client, want, 6)], []), "0x53d2e0")
        cases += 1
        edx = rand_word(rng)
        stack = [rand_word(rng) for _ in range(7)]
        stack[6] = rng.choice((0, 1, 0x100, 0x80000000, rng.getrandbits(32)))
        queued, fatals, _ = rig.call(0x53_D4D0, stack, edx)
        flag = (stack[6] != 0)
        ident = 0x4D if flag == bool(mut("d4d0-flag-id")) else 0x9A
        want = (u(ident, 1) + u(edx, 1) + u(stack[0], 4) + u(stack[3], 4) + u(stack[5], 1) + u(stack[1], 2) + u(stack[2], 2)
                + u(stack[4], 2))
        check((queued, fatals), ([(rig.client, want, 0x11)], []), f"0x53d4d0 flag={stack[6]:#x}")
        cases += 1
    return cases


def run_bits(rig, rng, count):
    """FUN_0053c320 and 0053c3f0: LSB-first bit fields from the stock bit writer."""
    cases = 0
    for address, (nstack, ident, fields) in BITPACKED.items():
        for _ in range(count):
            edx = rand_word(rng)
            stack = [rand_word(rng) for _ in range(nstack)]
            values = [(ident, 8)]
            for source, bits in fields:
                values.append(((edx if source == "dx" else stack[int(source[1:])]), bits))
            want = bit_pack(values)
            queued, fatals, _ = rig.call(address, stack, edx)
            check((queued, fatals), ([(rig.client, want, len(want))], []), f"{address:#x} bits")
            cases += 1
    return cases


def run_queue(rng, count):
    """FUN_0053b280 unhooked: append, spill to a new block, take a block from the free list, null client."""
    world = mw.World()
    machine = world.m
    cases = 0
    for _ in range(count):
        client = machine.alloc(0x200)
        machine.mu.mem_write(client, bytes(rng.getrandbits(8) for _ in range(0x200)))
        tail_len = rng.choice((None, 0, 1, 0x100, 0x1F0, 0x1FF, 0x200, rng.randrange(0, 0x201)))
        size = rng.choice((1, 8, 0x15, 0x21, 0x100, 0x1FF, 0x200, 1 + rng.randrange(0x40)))
        free_block = rng.random() < 0.5
        if tail_len is None:
            head = tail = 0
            old = 0
        else:
            old = machine.alloc(BLOCK)
            machine.mu.mem_write(old, bytes([0x33]) * BLOCK)
            machine.w32(old, tail_len)
            machine.w32(old + NEXT, 0)
            head = tail = old
            if rng.random() < 0.4:          # a list of two blocks: the queue must work on the tail, not the head
                head = machine.alloc(BLOCK)
                machine.mu.mem_write(head, bytes([0x55]) * BLOCK)
                machine.w32(head, rng.randrange(0, 0x201))
                machine.w32(head + NEXT, old)
        head_before = machine.read(head, BLOCK) if head else b""
        recycled = 0
        free_next = 0
        if free_block:
            recycled = machine.alloc(BLOCK)
            free_next = machine.alloc(BLOCK)
            machine.mu.mem_write(recycled, bytes([0x77]) * BLOCK)
            machine.w32(recycled + NEXT, free_next)
        machine.w32(client + 0x1B8, head)
        machine.w32(client + 0x1BC, tail)
        machine.w32(client + 0x1C0, recycled)
        data = bytes(rng.getrandbits(8) for _ in range(size))
        pointer = machine.put(data)
        world.run(QUEUE, pointer, size, regs={"edi": client}, nstack=2)
        log = [entry for entry in world.log]
        limit = 0x1FF if mut("queue-limit-0x1ff") else (0x201 if mut("queue-limit-0x201") else 0x200)
        fits = tail_len is not None and tail_len + size <= limit
        if fits:
            block, offset = (head if mut("queue-appends-to-head") else tail), tail_len
            check(log, [], "append: no allocation")
            check((machine.r32(client + 0x1B8), machine.r32(client + 0x1BC), machine.r32(client + 0x1C0)),
                  (head, tail, recycled), "append: client lists untouched")
        else:
            if free_block and not mut("queue-reuses-freelist-ignored"):
                block, offset = recycled, 0
                check(log, [], "spill: free list block reused, no allocation")
                check(machine.r32(client + 0x1C0), free_next, "spill: free list head advanced")
            else:
                require(len(log) == 1 and log[0][0] == "alloc", f"spill: pool allocation expected, got {log}")
                _, pool, asked, name, line, flag = log[0]
                check((pool, asked, name, line, flag), (0, BLOCK, ".\\GAME\\SCmd.cpp", 0xA0, 0), "pool allocate arguments")
                block, offset = machine.r32(client + 0x1BC), 0
            check(machine.r32(client + 0x1BC), block, "spill: tail is the new block")
            check(machine.r32(client + 0x1B8), block if tail_len is None else head, "spill: head")
            if tail_len is not None:
                check(machine.r32(old + NEXT), 0 if mut("queue-no-link-to-old-tail") else block,
                      "spill: old tail linked to the new block")
            if size <= 0x200:
                check(machine.r32(block + NEXT), 0, "spill: next pointer cleared")
        if mut("queue-appends-at-zero"):
            offset = 0
        total = machine.r32(block)
        want_total = (tail_len + size) if fits else size
        if mut("queue-length-not-added") and fits:
            want_total = size
        check(total, want_total, "block length")
        check(machine.read(block + DATA + offset, size), data, "payload copied after the previous bytes")
        if head and head != old:
            check(machine.read(head, BLOCK), head_before, "two-block list: the head block is untouched")
        cases += 1
    # no size check: a packet over 0x200 bytes runs past the data area, over the next link, and past the block
    client = machine.alloc(0x200)
    machine.mu.mem_write(client, bytes(0x200))
    big = bytes(range(256)) * 3
    pointer = machine.put(big[:0x205])
    world.run(QUEUE, pointer, 0x205, regs={"edi": client}, nstack=2)
    block = machine.r32(client + 0x1BC)
    check(machine.r32(block), 0x205, "oversize: length is the size")
    check(machine.read(block + DATA, 0x205), big[:0x205], "oversize: all bytes copied, over the next link and past the block")
    check(machine.r32(block + NEXT), struct.unpack("<I", big[0x200:0x204])[0], "oversize: next link clobbered")
    cases += 1
    # a null client queues nothing and touches nothing
    pointer = machine.put(b"x" * 8)
    before_brk = machine.brk
    world.run(QUEUE, pointer, 8, regs={"edi": 0}, nstack=2)
    queued_for_null = [("alloc", 0, BLOCK, ".\\GAME\\SCmd.cpp", 0xA0, 0)] if mut("null-edi-still-copies") else []
    check((world.log, machine.brk), (queued_for_null, before_brk), "null client: nothing")
    return cases + 1


class UnitRig(Rig):
    """The builders that read units. Real: the path getters, the client getter 0x55_31C0 with 0x62_21A0, the
    skill list walk, the string copy. Scripted: unit lookups, stats, rooms, parties."""

    def __init__(self):
        """Build the machine and script the callees; `asked` logs what they were asked."""
        super().__init__()
        self.game = self.m.alloc(0x40)
        self.m.w32(self.game + 0x1C, 0x3456_7890)
        self.asked, self.units, self.rooms, self.levels = [], {}, {}, {}
        self.stat = self.bonus = self.party = self.viewer = self.owner = self.leader = 0
        self.script(0x53_87C0, 0, "game", ("ecx",), lambda _: self.game)
        self.script(0x55_2F60, 1, "unit", ("ecx", "edx"), lambda e: self.units.get((self.reg("edx"), e.arg(0)), 0))
        self.script(0x62_5480, 3, "stat", (), lambda _: self.stat)
        self.script(0x55_4630, 0, "party", ("ecx",), lambda _: self.party)
        self.script(0x53_7860, 2, "viewer", (), lambda _: self.viewer)
        self.script(0x62_0BB0, 1, "room", (), lambda e: self.rooms[e.arg(0)])
        self.script(0x55_2B10, 0, "portal-owner", ("ecx",), lambda _: self.owner)
        self.script(0x57_4F80, 0, "pets", ("ecx", "edx"), lambda _: 0)
        self.script(0x58_F0D0, 0, "leader", ("ecx",), lambda _: self.leader)
        self.script(0x64_4300, 2, "bonus", (), lambda _: self.bonus)
        self.script(0x64_42A0, 3, "level", (), lambda e: self.levels[e.arg(1)])

    def reg(self, name):
        """An incoming register."""
        return self.m.mu.reg_read(mw.REGISTERS[name])

    def script(self, address, nstack, name, regs, answer_with):
        """Hook a callee: log (name, registers, stack words), answer with answer_with(emu)."""
        def hook(current):
            """Log the question, give the scripted answer."""
            self.asked.append((name, *(self.reg(r) for r in regs), *(current.arg(i) for i in range(nstack))))
            return answer_with(current)
        self.m.hook(address, hook, nstack)

    def _report(self, current):
        """The fatal report with its source line: one site can serve several checks."""
        self.fatals.append((current.arg(0), current.arg(1), current.arg(2)))

    def make(self, rng, kind, size=0xB0, **fields):
        """A unit (or any block) of random bytes: its type at +0, then `x14=value` words."""
        block = self.m.alloc(size)
        self.m.mu.mem_write(block, rng.randbytes(size))
        self.m.w32(block, kind)
        for name, value in fields.items():
            self.m.w32(block + int(name[1:], 16), value)
        return block

    def run(self, address, stack, edx, ecx=None):
        """One builder over a stack filled with STACK_FILL: (queued, fatals), the scripted callees' log cleared."""
        self.asked.clear()
        self.w.log.clear()
        queued, fatals, _ = call_filled(self, address, stack, edx, ecx)
        return queued, fatals


def pick(index, edges, rng, other=None):
    """Every edge value once, in turn, then random ones: no boundary is left to chance."""
    return edges[index] if index < len(edges) else other() if other else rand_word(rng)


def sent(rig, packet, client=None):
    """What a run that queued one packet looks like."""
    return [(rig.client if client is None else client, bytes(packet), len(packet))], []


def text(rng, length):
    """`length` random non-zero bytes."""
    return bytes(rng.randrange(1, 256) for _ in range(length))


def shown(data):
    """A byte string as a fixture argument (`-` for none)."""
    return data.hex() or "-"


FIXED_UNITS = {
    0x53_BC90: (2, 6, [(0, 1, 0x08), (1, 2, "a0"), (3, 2, "a1"), (5, 1, "dl")]),
    0x53_BCD0: (5, 0xB, [(0, 1, "dl"), (1, 1, "a0"), (2, 4, "a1"), (6, 1, "a2"), (7, 2, "a3"), (9, 2, "a4")]),
    0x53_E260: (2, 7, [(0, 1, 0xA7), (1, 1, "dl"), (2, 4, "a0"), (6, 1, "a1")]),
    0x53_E290: (2, 7, [(0, 1, 0xA9), (1, 1, "dl"), (2, 4, "a0"), (6, 1, "a1")]),
}


def fixed_layouts(rig, rng, count, layouts):
    """The unit batch's builders that look nothing up."""
    for address, (nstack, size, fields) in layouts.items():
        for _ in range(count):
            edx = rand_word(rng)
            stack = [rand_word(rng) for _ in range(nstack)]
            got = rig.run(address, stack, edx)
            check((got, rig.asked), (sent(rig, fixed_model((size, fields), edx, stack)), []), f"{address:#x}")
            yield address, [edx, *stack], got


def fixed_cases(rig, rng, count):
    """0x08, 0x09, 0xa7 and 0xa9."""
    yield from fixed_layouts(rig, rng, count, FIXED_UNITS)


def object_cases(rig, rng, count):
    """FUN_0053bd10: 0x51 for a unit the client's game has, else fatal (line 0x341)."""
    for index in range(count):
        edx = rand_word(rng)
        stack = [rand_word(rng) for _ in range(7)]
        known = index % 8 != 7
        rig.units = {(stack[0] & 0xFF, stack[1]): 0x1000} if known else {}
        got = rig.run(0x53_BD10, stack, edx)
        layout = [(0, 1, "dl"), (1, 1, "a0"), (2, 4, "a1"), (6, 2, "a2"), (8, 2, "a3"), (0xA, 2, "a4"), (0xC, 1, "a5"),
                  (0xD, 1, "a6")]
        want = sent(rig, fixed_model((0xE, layout), edx, stack))
        if not known and not mut("object-unknown-sent"):
            want = [], [(FILE_STR, 0x53_BD41, 0x341)]
        check((got, rig.asked), (want, [("game", rig.client), ("unit", rig.game, stack[0] & 0xFF, stack[1])]), "0x53bd10")
        if known:
            yield 0x53_BD10, [edx, *stack], got


PATH_TYPES = (4, 5, 6, 7, 8, 9, 0, 1, 2, 0xB, 0xFF)
VELOCITIES = (0, 1, -1, 100, -0x7FFF, -0x8000, -0x8001, 0x7FFE, 0x7FFF, 0x8000, 0x8001, -0x80000000, 0x7FFFFFFF)


def monster_path(rig, rng, index):
    """A monster's path with an edge path type: (path, type byte, place, target, byte +0x91)."""
    path = rig.make(rng, rng.getrandbits(32), 0x200)
    kind = pick(index, PATH_TYPES, rng, lambda: rng.choice(PATH_TYPES))
    step = rng.choice((0, 1, 2, 7))
    rig.m.w32(path + 0x28, step)
    rig.m.w32(path + 0x3C, (rng.getrandbits(24) << 8) | kind)
    place = rig.m.r16(path + 2), rig.m.r16(path + 6)
    target = (rig.m.r16(path + step * 4 + 0x98), rig.m.r16(path + step * 4 + 0x9A)) if step else (0, 0)
    return path, kind, place, target, rig.m.read(path + 0x91, 1)[0]


def clamped(value):
    """Stat 0x43 as the packets carry it: held to an i16."""
    if mut("move-velocity-wraps"):
        return value
    return max(-0x7FFF if mut("move-velocity-floor") else -0x8000, min(0x7FFF, value))


def move_cases(rig, rng, count):
    """FUN_0053b710 (0x67) and FUN_0053b5f0 (0x68): a monster on its way to x, y or to a unit."""
    for index in range(count):
        path, kind, place, target, last = monster_path(rig, rng, index)
        velocity = pick(index, VELOCITIES, rng, lambda: rng.randrange(-300, 300))
        rig.stat = velocity & 0xFFFFFFFF
        edx = rand_word(rng)
        stack = [rand_word(rng) for _ in range(5)]
        unit = rig.make(rng, 1, x2c=path)
        known = index % 16 != 15
        rig.units = {(1, stack[0]): unit} if known else {}
        looked = [("game", rig.client), ("unit", rig.game, 1, stack[0])]
        asked = [*looked, ("stat", unit, 0x43, 0)]
        chases = kind in ((5,) if mut("move-type-6-kept") else (5, 6))
        got = rig.run(0x53_B710, stack, edx)
        x, y = target if chases and not mut("move-target-ignored") else (stack[2], stack[3])
        sent_kind = 1 if chases else 0xB if kind == 8 and not mut("move-type-8-kept") else kind
        want = (u(edx, 1) + u(stack[0], 4) + u(stack[1], 1) + u(x, 2) + u(y, 2) + u(stack[4], 1) + b"\0" + u(sent_kind, 1)
                + u(clamped(velocity), 2) + u(last, 1))
        if not known and not mut("move-unknown-sent"):
            check((got, rig.asked), (([], []), looked), "0x53b710 without the monster")
            try:
                rig.run(0x53_B5F0, stack, edx)
            except RuntimeError:
                continue                    # no null test here: it reads the missing unit's type (bugs.md)
            raise mw.Mismatch("0x53b5f0 without the monster: expected a fault")
        check((got, rig.asked), (sent(rig, want), asked), f"0x53b710 type {kind}")
        yield 0x53_B710, [edx, *stack, kind, *target, rig.stat, last], got
        stack = [stack[0], *(rand_word(rng) for _ in range(4))]
        got = rig.run(0x53_B5F0, stack, edx)
        sent_kind = (1 if mut("chase-type-1") else 2) if chases else 0xB if kind == 8 else kind
        want = (u(edx, 1) + u(stack[0], 4) + u(stack[1], 1) + u(place[0], 2) + u(place[1], 2) + u(stack[2], 1) + u(stack[3], 4)
                + u(stack[4], 1) + b"\0" + u(sent_kind, 1) + u(clamped(velocity), 2) + u(last, 1))
        check((got, rig.asked), (sent(rig, want), asked), f"0x53b5f0 type {kind}")
        yield 0x53_B5F0, [edx, *stack, kind, *place, rig.stat, last], got


def cast_cases(rig, rng, count):
    """FUN_0053d530: 0x4c / 0x99 on a unit the client sees (or the host can't find), else 0x4d / 0x9a at its place."""
    for index in range(count):
        edx = rand_word(rng)
        stack = [rand_word(rng) for _ in range(7)]
        stack[6] = pick(index // 6, (0, 1, 0x100, 0x80000000), rng)
        path = rig.make(rng, rng.getrandbits(32), 0x40)
        unit = rig.make(rng, stack[1] & 0xFF, x2c=path)
        near = [rng.getrandbits(32) | 1 for _ in range(rng.choice((1, 2, 9)))]
        # missing, in the first room, in the last, in none, no rooms near, the viewer in no room
        case = index % 6
        rooms = rig.m.put(struct.pack(f"<{len(near)}I", *near))
        room = rig.make(rng, rooms, 0x30, x24=0 if case == 4 else len(near))
        rig.viewer = rig.make(rng, 0)
        rig.units = {(stack[1] & 0xFF, stack[2]): unit} if case else {}
        rig.rooms = {rig.viewer: 0 if case == 5 else room, unit: near[0] if case in (1, 4) else near[-1] if case == 2 else 2}
        got = rig.run(0x53_D530, stack, edx)
        seen = case in (0, 1) or (case == 2 and not (mut("cast-last-room-missed") and len(near) > 1))
        if mut("cast-missing-unseen") and case == 0:
            seen = False
        other = stack[6] != 0
        if mut("cast-alternate-low-byte"):
            other = stack[6] & 0xFF != 0
        x, y = rig.m.r16(path + 0x10), rig.m.r16(path + 0x12)
        if seen:
            want = (u(0x99 if other else 0x4C, 1) + u(edx, 1) + u(stack[0], 4) + u(stack[3], 2) + u(stack[5], 1) + u(stack[1], 1)
                    + u(stack[2], 4) + u(stack[4], 2))
        else:
            skill = stack[3] if mut("cast-skill-32-bit") else stack[3] & 0xFFFF
            want = (u(0x9A if other else 0x4D, 1) + u(edx, 1) + u(stack[0], 4) + u(skill, 4) + u(stack[5], 1) + u(x, 2) + u(y, 2)
                    + u(stack[4], 2))
        check(got, sent(rig, want), f"0x53d530 case {case}")
        check(rig.asked[:2], [("game", rig.client), ("unit", rig.game, stack[1] & 0xFF, stack[2])], "0x53d530 lookup")
        yield 0x53_D530, [edx, *stack, int(not seen), x, y], got


def skill_level_cases(rig, rng, count):
    """FUN_0053c4a0: 0x21; its last byte is never written. No client: a monster's leader's, or nothing."""
    for index in range(count):
        stack = [rand_word(rng) for _ in range(3)]
        rig.bonus = rand_word(rng)
        # a client given (the usual), a monster's leader with a client, no leader, not a monster, no unit
        case = {3: 1, 4: 2, 5: 3, 6: 4}.get(index % 8, 0)
        unit = rig.make(rng, 1 if case in (1, 2) else rng.choice((0, 2, 0xFF)) if case == 3 else rng.choice((0, 1, 0x105)))
        led_by = 0x4567_8900
        rig.leader = rig.make(rng, 0, x14=rig.make(rng, 0, 0x100, x9c=led_by)) if case == 1 else 0
        got = rig.run(0x53_C4A0, stack, 0 if case == 4 else unit, 0 if case in (1, 2, 3) else rig.client)
        kind, ident = rig.m.r32(unit), rig.m.r32(unit + 0xC)
        want = (b"\x21" + u(kind, 1) + u(stack[2], 1) + u(ident, 4) + u(stack[0], 2) + u(stack[1], 1) + u(rig.bonus, 1)
                + (b"\0" if mut("level-tail-zero") else bytes([STACK_FILL])))
        if case in (0, 1):
            to = rig.client if case == 0 or mut("level-leader-ignored") else led_by
            check(got, sent(rig, want, to), f"0x53c4a0 case {case}")
            check(rig.asked[-1], ("bonus", unit, stack[0] & 0xFFFF), "0x53c4a0 bonus")
            yield 0x53_C4A0, [kind, ident, *stack, rig.bonus], got
        else:
            check(got, sent(rig, want) if mut("level-nobody-sent") else ([], []), f"0x53c4a0 case {case}")


def skill_list_cases(rig, rng, count):
    """FUN_0053c5d0: 0x94, every skill of the unit's list in its order with its base level; 256 or more is fatal."""
    for index in range(count // 2):
        held = pick(index, (0, 1, 2, 0xFE, 0xFF, 0x100, 0x101), rng, lambda: rng.randrange(40))
        skills = [(rng.getrandbits(16), rand_word(rng) if held < 0x40 else rng.randrange(20)) for _ in range(held)]
        node, rig.levels = 0, {}
        for skill, level in reversed(skills):
            node = rig.make(rng, rig.m.put(u(skill, 2)), 0x40, x4=node)
            rig.levels[node] = level
        unit = rig.make(rng, 0, xa8=rig.make(rng, 0, 0x10, x4=node))
        ident = rig.m.r32(unit + 0xC)
        got = rig.run(0x53_C5D0, [], unit)
        size = 6 + 3 * held
        pool = [("alloc", 0x3456_7890, size, ".\\GAME\\SCmd.cpp", 0x568, 0)]
        if held >= (0xFF if mut("list-bound-0xff") else 0x101 if mut("list-bound-0x101") else 0x100):
            check((got, rig.w.log), (([], [(FILE_STR, 0x53_C5EE, 0x56E)]), pool), f"0x53c5d0 {held} skills")
        else:
            order = reversed(skills) if mut("list-reversed") else skills
            want = b"\x94" + u(held, 1) + u(ident, 4) + b"".join(u(skill, 2) + u(level, 1) for skill, level in order)
            check(got, sent(rig, want), f"0x53c5d0 {held} skills")
            check([entry[:3] for entry in rig.w.log], [pool[0][:3], ("free", 0x3456_7890, rig.w.log[1][2])], "0x53c5d0 pool")
            check([entry for entry in rig.asked if entry[0] == "level"][:1], [("level", unit, rig.m.r32(rig.m.r32(unit + 0xA8) + 4), 0)]
                  if held else [], "0x53c5d0 base level")
        yield 0x53_C5D0, [ident, *(word for pair in skills for word in pair)], got
    check(rig.run(0x53_C5D0, [], 0), ([], [(FILE_STR, 0x53_C5EE, 0x55A)]), "0x53c5d0 no unit")
    check(rig.run(0x53_C5D0, [], rig.make(rng, 0, xa8=0)), ([], [(FILE_STR, 0x53_C5EE, 0x55D)]), "0x53c5d0 no skill list")


FIXED_PARTY = {
    0x53_D9C0: (1, 7, [(0, 1, 0x65), (1, 4, "edx"), (5, 2, "a0")]),
    0x53_DDC0: (1, 6, [(0, 1, 0x8B), (1, 4, "edx"), (5, 1, "a0")]),
}


def player(rig, rng, name=b""):
    """A player whose data holds its name (+0) and its client (+0x9c)."""
    data = rig.make(rng, 0, 0x100, x9c=rig.client)
    rig.m.mu.mem_write(data, name + b"\0")
    return rig.make(rng, 0, x14=data)


def join_cases(rig, rng, count):
    """FUN_0053c940: 0x5b, the player's name in 16 bytes and the client's two strings; then its pets (0x57_4F80)."""
    for index in range(count):
        name = text(rng, pick(index, (0, 1, 14, 15), rng, lambda: rng.randrange(16)))
        first = text(rng, pick(index, (4, 3, 0, 1, 2), rng, lambda: rng.randrange(5)))
        second = text(rng, pick(index, (0, 27, 1), rng, lambda: rng.randrange(28)))
        unit = player(rig, rng, name)
        other = rig.make(rng, rng.getrandbits(32), 0x500)
        four = (first + b"\0\x77\x77\x77")[:4]                # whole, as the client keeps them: what follows a NUL is not text
        rig.m.mu.mem_write(other + 0x460, four + second + b"\0")
        rig.stat, rig.party = rand_word(rng), rng.choice((0, 0xFFFF, rng.getrandbits(16)))
        word = rig.m.r16(other + 0x45E)
        got = rig.run(0x53_C940, [other], unit)
        size = 0x24 + len(first) + len(second) - (1 if mut("join-length-short") else 0)
        want = (b"\x5b" + u(size, 2) + u(rig.m.r32(unit + 0xC), 4) + u(rig.m.r32(unit + 4), 1) + name.ljust(16, b"\0")
                + u(rig.stat, 2) + u(rig.party, 2) + bytes(4) + u(0 if mut("join-word-20-zero") else word, 2)
                + first + b"\0" + second + b"\0")
        check((got, rig.asked), (sent(rig, want), [("stat", unit, 0xC, 0), ("party", unit), ("pets", rig.client, unit)]), "0x53c940")
        yield (0x53_C940, [rig.m.r32(unit + 0xC), rig.m.r32(unit + 4), rig.stat, rig.party, word, shown(name), shown(four),
                           shown(second)], got)


def relation_cases(rig, rng, count):
    """FUN_0053de50 (0x8c) and FUN_0053df00 (0x8d): ECX is the player told, whose client gets the packet. And 0x65, 0x8b."""
    yield from fixed_layouts(rig, rng, count, FIXED_PARTY)
    for index in range(count):
        told = player(rig, rng)
        edx = rand_word(rng)
        stack = [rand_word(rng), rand_word(rng)]
        got = rig.run(0x53_DE50, stack, edx, told)
        check(got, sent(rig, b"\x8c" + u(edx, 4) + u(stack[0], 4) + u(stack[1], 1 if mut("relation-byte") else 2)), "0x53de50")
        yield 0x53_DE50, [edx, *stack], got
        about = 0 if index % 8 == 7 else rig.make(rng, 0)
        rig.party = rng.choice((0, 0xFFFF, rng.getrandbits(16)))
        ident = rig.m.r32(about + 0xC) if about else 0 if mut("party-null-id-zero") else 0xFFFFFFFF
        got = rig.run(0x53_DF00, [], about, told)
        check((got, rig.asked), (sent(rig, b"\x8d" + u(ident, 4) + u(rig.party, 2)), [("party", about)]), "0x53df00")
        yield 0x53_DF00, [ident, rig.party], got


def portal_cases(rig, rng, count):
    """FUN_0053db90: 0x82 when the portal and its owner are both in the game; what follows the name is the stack's."""
    for index in range(count):
        name = text(rng, pick(index, (0, 1, 14, 15, 16, 17), rng, lambda: rng.randrange(16)))
        owner, portal = player(rig, rng, name), rig.make(rng, 2)
        stack = [rand_word(rng), rand_word(rng)]
        rig.owner = rig.m.r32(owner + 0xC)
        rig.units = {(2, stack[0]): portal, (0, rig.owner): owner}
        lost = {6: (2, stack[0]), 7: (0, rig.owner)}.get(index % 8)
        rig.units.pop(lost, None)
        got = rig.run(0x53_DB90, stack, rig.client, rig.game)
        kept = name[:16 if mut("portal-name-16") else 15]
        fill = b"\0" if mut("portal-tail-zero") else bytes([STACK_FILL])
        want = b"\x82" + u(rig.owner, 4) + (kept + b"\0").ljust(16, fill)[:16] + u(stack[0], 4) + u(stack[1], 4)
        check(got, sent(rig, want) if lost is None or mut("portal-lost-sent") else ([], []), "0x53db90")
        if lost is None:
            yield 0x53_DB90, [rig.owner, *stack, shown(name)], got


COPIES_UNITS = {0x53_CAD0: 0x15, 0x53_D830: 0x26, 0x53_D840: 0x2A}


def copy_cases(rig, rng, count):
    """0x78, 0x5e and 0x52: the caller's record."""
    for address, length in COPIES_UNITS.items():
        for _ in range(count // 4):
            data = rng.randbytes(0x30)
            got = rig.run(address, [], rig.m.put(data))
            check(got, sent(rig, data[:length]), f"{address:#x} copy {length}")
            yield address, [data.hex()], got


def chat_cases(rig, rng, count):
    """FUN_0053c750: 0x26 from the caller's record: name at +0xa (16 bytes), message at +0x1a (fatal from 256 bytes)."""
    for index in range(count):
        name = text(rng, pick(index, (0, 1, 15, 16), rng, lambda: rng.randrange(16)))
        message = text(rng, pick(index, (0, 1, 0xFE, 0xFF, 0x100, 0x101), rng, lambda: rng.randrange(60)))
        head = rng.randbytes(10)
        field = (name + b"\0" + rng.randbytes(16))[:16]         # whole: what follows the NUL is not text
        record = rig.m.put(head + field + (message + b"\0").ljust(0x110, b"\x77"))
        got = rig.run(0x53_C750, [], record)
        kept = name[:16 if mut("chat-name-16") else 15]
        if len(message) >= (0x101 if mut("chat-bound-0x101") else 0x100):
            check(got, ([], [(FILE_STR, 0x53_C78F, 0x5BA)]), f"0x53c750 message {len(message)}")
        else:
            check(got, sent(rig, head + kept + b"\0" + message + b"\0"), f"0x53c750 message {len(message)}")
        yield (0x53_C750, [*head[:4], int.from_bytes(head[4:8], "little"), *head[8:], shown(field), shown(message)], got)


def event_cases(rig, rng, count):
    """FUN_0053c850: 0x5a, 40 bytes of the caller's record; a name (+8) of 16 bytes or more is fatal."""
    for index in range(count):
        length = pick(index, (0, 1, 0xE, 0xF, 0x10, 0x11, 0x1F), rng, lambda: rng.randrange(16))
        data = (rng.randbytes(8) + text(rng, length) + b"\0" + rng.randbytes(0x20))[:0x28]
        got = rig.run(0x53_C850, [], rig.m.put(data + b"\0"))
        bound = 0x11 if mut("event-bound-0x11") else 0x10
        check(got, ([], [(FILE_STR, 0x53_C88A, 0x5DA)]) if length >= bound else sent(rig, data), f"0x53c850 name {length}")
        yield 0x53_C850, [data.hex()], got


FIXED_REST = {
    0x53_B400: (1, 5, [(0, 1, "dl"), (1, 4, "a0")]),
    0x53_B470: (5, 0xC, [(0, 1, "dl"), (1, 1, "a0"), (2, 4, "a1"), (6, 1, "a2"), (7, 1, "a3"), (8, 4, "a4")]),
    0x53_D850: (2, 8, [(0, 1, 0x11), (1, 1, "dl"), (2, 4, "a0"), (6, 2, "a1")]),
    0x53_D880: (5, 0xE, [(0, 1, 0x57), (1, 4, "edx"), (5, 1, "a0"), (6, 2, "a1"), (8, 2, "a2"), (0xA, 2, "a3"), (0xC, 2, "a4")]),
    0x53_E0A0: (1, 7, [(0, 1, 0x98), (1, 4, "edx"), (5, 2, "a0")]),
    0x53_E0E0: (1, 7, [(0, 1, 0x9B), (1, 2, "edx"), (3, 4, "a0")]),
    0x53_E110: (0, 1, [(0, 1, 0x97)]),
}
COPIES_REST = {0x53_D7B0: 7, 0x53_DA10: 0x20, 0x53_DFF0: 6}


def rest_fixed_cases(rig, rng, count):
    """0x5f's shape, 0x0e, 0x11, 0x57, 0x98, 0x9b, 0x97; and 0x20, fatal from stat 0xff on (line 0x4b8)."""
    yield from fixed_layouts(rig, rng, count, FIXED_REST)
    for index in range(count):
        edx = rand_word(rng)
        stat = pick(index, (0, 0xFE, 0xFF, 0x100, 0xFFFF, 0x10000, 0x100FE), rng, lambda: rng.randrange(0xFF))
        stack = [rand_word(rng), stat, rand_word(rng)]
        got = rig.run(0x53_C1D0, stack, edx)
        want = sent(rig, u(edx, 1) + u(stack[0], 4) + u(stat, 1) + u(stack[2], 4))
        if stat & 0xFFFF >= (0x100 if mut("player-stat-bound-0x100") else 0xFF):
            want = [], [(FILE_STR, 0x53_C1EA, 0x4B8)]
        check(got, want, f"0x53c1d0 stat {stat:#x}")
        yield 0x53_C1D0, [edx, *stack], got


def rest_copy_cases(rig, rng, count):
    """The caller's record: 0x4e's 7 bytes, 0x73's 32, 0x8a's 6; FUN_0053e8d0's as many as it is told."""
    for address, length in COPIES_REST.items():
        for _ in range(count // 4):
            data = rng.randbytes(0x30)
            got = rig.run(address, [], rig.m.put(data))
            check(got, sent(rig, data[:length]), f"{address:#x} copy {length}")
            yield address, [data.hex()], got
    for index in range(count // 2):
        size = pick(index, (1, 2, 0xFF, 0x100, 0x1FF, 0x200), rng, lambda: rng.randrange(1, 0x40))
        data = rng.randbytes(size)
        got = rig.run(0x53_E8D0, [size], rig.m.put(data + b"\x77" * 8))
        check(got, sent(rig, data[:size & 0xFF] if mut("raw-size-byte") else data), f"0x53e8d0 {size} bytes")
        yield 0x53_E8D0, [data.hex()], got


def rest_unit_cases(rig, rng, count):
    """0x3f, 0x47, 0x48, 0x60, 0x74 (each about a unit, or none) and the hotkey 0x7b."""
    none = 0 if mut("equipment-none-zero") else 0xFFFFFFFF
    rig.script(0x62_22C0, 1, "interact", (), lambda _: rig.state)
    for index in range(count):
        unit = 0 if index % 4 == 3 else rig.make(rng, pick(index, (0, 4, 0xFF, 0x105), rng))
        kind, ident = (rig.m.r32(unit), rig.m.r32(unit + 0xC)) if unit else (6, none)
        stack = [rand_word(rng), pick(index, (0, 1, 0x100, 0x80000000, 0), rng, lambda: rng.choice((0, 1))), rand_word(rng), rand_word(rng)]
        item = ident if unit else 0xFFFFFFFF if mut("stackable-none-minus-one") else 0
        got = rig.run(0x53_D220, stack, unit)
        cursor = stack[0] if not stack[1] or mut("stackable-cursor-kept") else 0xFF
        check(got, sent(rig, b"\x3f" + u(cursor, 1) + u(item, 4) + u(stack[3], 2)), "0x53d220")
        yield 0x53_D220, [*stack, item], got
        got = rig.run(0x53_D370, [], unit)
        check(got, sent(rig, b"\x47" + u(kind, 1) + b"\0" + u(ident, 4) + bytes(4)), "0x53d370")
        yield 0x53_D370, [kind, ident], got
        byte = rand_word(rng)
        got = rig.run(0x53_D3C0, [byte], unit)
        check(got, sent(rig, b"\x48" + u(kind, 1) + u(byte, 1) + u(ident, 4) + bytes(4)), "0x53d3c0")
        yield 0x53_D3C0, [kind, ident, byte], got
        other = 0 if index % 3 == 2 else rig.make(rng, 0)
        other_id = rig.m.r32(other + 0xC) if other else none
        got = rig.run(0x53_DA40, [other, byte], unit)
        check(got, sent(rig, b"\x74" + u(byte, 1) + u(ident, 4) + u(other_id, 4)), "0x53da40")
        yield 0x53_DA40, [ident, other_id, byte], got
        data = rig.make(rng, rng.getrandbits(32), 0x20)
        portal = rig.make(rng, 2, x14=data)
        rig.state = rand_word(rng)
        got = rig.run(0x53_D900, [], portal)
        area, ident = rig.m.r32(data + 4), rig.m.r32(portal + 0xC)
        check((got, rig.asked), (sent(rig, b"\x60" + u(rig.state, 1) + u(area, 1) + u(ident, 4)), [("interact", portal)]), "0x53d900")
        yield 0x53_D900, [rig.state, area, ident], got
        edx = rand_word(rng)
        stack = [pick(index, (0xFFF, 0x1000, 0x8000, 0xFFFF, 0), rng), pick(index, (0, 1, 0x100, 0x80000000), rng), rand_word(rng)]
        got = rig.run(0x53_DB20, stack, edx)
        left = stack[1] & 0xFF if mut("hotkey-left-low-byte") else stack[1]
        skill = (stack[0] & (0xFFFF if mut("hotkey-skill-16-bit") else 0xFFF)) | (0x8000 if left else 0)
        check(got, sent(rig, b"\x7b" + u(edx, 1) + u(skill, 2) + u(stack[2], 4)), "0x53db20")
        yield 0x53_DB20, [edx, *stack], got


def everyone_cases(rig, rng, count):
    """0x8c, 0x8d and 0x8e to every player of the game but those with state 7: the walk over its 0x80 unit lists."""
    tables = rig.make(rng, 0, 0x100, xc4=0x100)                  # the States count the state test asks for
    ghosts = set()
    rig.script(0x62_5B70, 2, "state", (), lambda e: int(e.arg(0) in ghosts))
    rig.m.w32(0x74_4304, tables)
    for index in range(count):
        heads = rig.m.alloc(0x200)
        game = heads - 0x1120
        rig.m.mu.mem_write(heads, bytes(0x200))
        ghosts.clear()
        chains = {slot: rng.randrange(1, 4) for slot in {0, 0x7F, rng.randrange(0x80)}} if index % 8 != 7 else {}
        clients, players = [], []
        for slot in sorted(chains):
            chain = []
            for _ in range(chains[slot]):
                client = rng.choice((0, 0x4000_0000 + 0x100 * len(clients)))
                clients.append(client)
                chain.append((rig.make(rng, 0, 0x100, x14=rig.make(rng, 0, 0x100, x9c=client)), client))
            for (unit, _), after in zip(chain, [*(unit for unit, _ in chain[1:]), 0], strict=True):
                rig.m.w32(unit + 0xE4, after)
            rig.m.w32(heads + 4 * slot, chain[0][0])
            ghosts.update(unit for unit, _ in chain if rng.random() < 0.2)
            players += [(unit, client) for unit, client in chain if unit not in ghosts or mut("everyone-ghosts-too")]
        if mut("everyone-first-only"):
            players = players[:1]
        edx, stack = rand_word(rng), [rand_word(rng), rand_word(rng)]
        about = 0 if index % 5 == 4 else rig.make(rng, 0)
        rig.party = rng.choice((0, 0xFFFF, rng.getrandbits(16)))
        ident = rig.m.r32(about + 0xC) if about else 0xFFFFFFFF
        told = [int(client != 0) for _, client in players]
        for address, regs, words, args, packet in (
                (0x53_DE20, edx, stack, [edx, *stack], b"\x8c" + u(edx, 4) + u(stack[0], 4) + u(stack[1], 2)),
                (0x53_DEC0, about, [], [ident, rig.party, 0], b"\x8d" + u(ident, 4) + u(rig.party, 2)),
                (0x53_DF80, edx, stack, [edx, *stack], b"\x8e" + u(stack[1], 1) + u(edx, 4) + u(stack[0], 4))):
            queued, fatals = rig.run(address, words, regs, game)
            check((queued, fatals), ([(client, packet, len(packet)) for _, client in players], []), f"{address:#x} to {told}")
            # the queue drops a null client's (run_queue): what each player's client gets
            yield address, [*args, *told], ([entry for entry in queued if entry[0]], [])


def places_cases(rig, rng, count):
    """FUN_0053e130: the client's records into its queue's head block, nine bytes more than it writes."""
    for index in range(count):
        held = pick(index, (0, 1, 2, 0x37, 0), rng, lambda: rng.randrange(1, 12))
        records = rng.randbytes(9 * held)
        client = rig.make(rng, 0, 0x400, x3bc=held)
        used = rng.randrange(0x1F3 - 9 * held + 1)
        before = rng.randbytes(used)
        block = rig.m.put(u(used, 4) + before + bytes([STACK_FILL]) * (0x200 - used))
        rig.m.w32(client + 0x1B8, block)
        rig.m.mu.mem_write(client + 0x1CC, records)
        got = rig.run(0x53_E130, [], 0, client)
        size = 9 * held + (4 if mut("places-length-exact") else 13)
        want = b"\x16" + u(size, 2) + u(held, 1) + records + (b"\0" if mut("places-tail-zero") else bytes([STACK_FILL])) * 9
        if not held and not mut("places-empty-sent"):
            want = b""
        total = rig.m.r32(block)
        check((got, rig.m.read(block + 4, total)), (([], []), before + want), f"0x53e130 {held} records")
        yield 0x53_E130, [shown(records)], (sent(rig, rig.m.read(block + 4 + used, total - used)) if total > used else got)


IN_WORLD = {0x53_EC00: 0, 0x53_EC20: 1, 0x53_EC90: 2, 0x53_ECF0: 3, 0x53_ED50: 4, 0x53_EDB0: 0xA, 0x53_EE10: 0xD,
            0x53_EE70: 0xE, 0x53_EED0: 0xF, 0x53_EEF0: 0x10, 0x53_EF10: 0x12}
OF_PLAYER = (0x53_EC20, 0x53_EC90, 0x53_ECF0, 0x53_ED50, 0x53_EDB0, 0x53_EE10, 0x53_EE70)  # EDX the client's player
OWNED = {0x53_D090: 6, 0x53_D0B0: 7, 0x53_D0D0: 8, 0x53_D0F0: 9, 0x53_D110: 0x17, 0x53_D2C0: 0x11, 0x53_D350: 0x14,
         0x53_D420: 0x15, 0x53_D4B0: 0x16}
STORE = {0x38: 0xB, 0x39: 0xC}


class Items:
    """Items with their data, path and inventory. The writer 0x63_13E0 answers random bytes and logs what it saw of the
    item (flags, bytes +0x45 / +0x47, place); the category 0x62_3D60 and the ItemsTxt row 0x63_35F0 are scripted."""

    def __init__(self, rig, rng):
        self.rig, self.rng, self.bits, self.rows, self.wrote = rig, rng, {}, {}, []
        rig.script(0x62_3D60, 2, "category", (), lambda e: 0xAB00 | self.rig.m.r32(e.arg(1) + 4) & 0xFF if e.arg(1) else 0x55)
        rig.script(0x63_13E0, 6, "writer", (), self.write)
        rig.script(0x63_35F0, 1, "row", (), lambda e: self.rows[e.arg(0)])

    def data(self, item):
        """What the writer can see of an item."""
        m = self.rig.m
        data, path = m.r32(item + 0x14), m.r32(item + 0x2C)
        return m.r32(data + 0x18), bytes(m.read(data + 0x45, 1)), bytes(m.read(data + 0x47, 1)), m.r32(path + 0xC), m.r32(path + 0x10)

    def write(self, current):
        """FUN_006313e0(item, buffer, 0xf4, 0, 0, header only)."""
        item, buffer = current.arg(0), current.arg(1)
        require([current.arg(i) for i in (2, 3, 4)] == [0xF4, 0, 0], "the writer's arguments")
        self.wrote.append((item, current.arg(5), self.data(item) if item else None))
        current.mu.mem_write(buffer, self.bits[item][:0xF4])
        return len(self.bits[item])

    def make(self, size, inside=None, hasinv=1):
        """An item of `size` written bytes; `inside` its inventory's items (None: no inventory)."""
        rig, rng = self.rig, self.rng
        data = rig.make(rng, rng.randrange(12), 0x100, x18=rng.getrandbits(32) & ~0x10 | rng.choice((0, 0x10)))
        item = rig.make(rng, 4, 0x100, x14=data, x2c=rig.make(rng, 0, 0x40), x60=0, x4=rng.getrandbits(32))
        row = rig.make(rng, 0, 0x200)
        rig.m.mu.mem_write(row + 0x137, bytes([hasinv]))
        self.rows[rig.m.r32(item + 4)] = row
        self.bits[item] = rng.randbytes(size)
        if inside is not None:
            rig.m.w32(item + 0x60, rig.make(rng, 0x1020304, 0x40, xc=inside[0] if inside else 0))
            for held, after in zip(inside, [*inside[1:], 0], strict=False):   # nothing inside: one 0
                rig.m.w32(rig.m.r32(held + 0x14) + 0x64, after)
        return item

    def piece(self, item):
        """The item as the test reads it, category:id:bits, and as its packet's middle holds it."""
        ident = self.rig.m.r32(item + 0xC) if item else 0xFFFFFFFF
        category = self.rig.m.r32(item + 4) & 0xFF if item else 0x55
        return category, ident, self.bits[item]

    def packet(self, item, event, owner=None):
        """One 0x9c, or 0x9d with an `owner` (type, id)."""
        category, ident, bits = self.piece(item)
        body = u(ident, 4) + (u(owner[0], 1) + u(owner[1], 4) if owner else b"") + bits
        return bytes([0x9D if owner else 0x9C, event]) + u(len(body) + 4, 1) + u(category, 1) + body


def item_cases(rig, rng, count):
    """0x9c and 0x9d through every sender: the event, the item's bits under the added flags, what it holds after it."""
    items = Items(rig, rng)
    items.bits[0] = b"\x11\x22"
    senders = [*IN_WORLD, *OWNED, *(-code for code in (*STORE, 0x37, 0x3A))]
    for index in range(count):
        for address in senders:
            code, address = (-address, 0x53_EF30) if address < 0 else (None, address)
            event = STORE.get(code) if code else IN_WORLD.get(address, OWNED.get(address))
            owned = address in OWNED
            limit = 0xFC - (13 if owned else 8)
            size = pick(index, (limit, limit + 1, 1, 0xF4 if owned else 0xF5), rng, lambda: rng.randrange(1, 40))
            inside = [items.make(pick(index - 6, (0xEF, 0xF0), rng, lambda: rng.randrange(1, 20)) if index >= 6 else 9)
                      for _ in range(rng.randrange(1, 4))]
            inside = rng.choice((inside, inside, None, [])) if index not in (6, 7) else inside
            hasinv = rng.choice((0, 1, 0xFF, 1)) if index not in (6, 7) else 1
            item = items.make(size, inside, hasinv)
            flags = pick(index, (0, 0x20, 0x10, 8, 0xFFFFFFFF), rng, lambda: rng.choice((0, 0x20, rng.getrandbits(32))))
            if index in (6, 7):
                flags = 0
            who = rig.make(rng, 0, 0x100, x14=rig.make(rng, 0, 0x100, x9c=rig.client))
            before = [items.data(i) for i in (item, *(inside or ()))]
            items.wrote.clear()
            rig.viewer, header_only, owner = who, 0, None
            if code:
                quality, own = rig.m.r32(rig.m.r32(item + 0x14)), before[0][0]
                header_only = int(code == 0x38 and 4 <= quality <= 9 and not own & 0x10)
                got, flags = rig.run(0x53_EF30, [item, rand_word(rng) & ~0xFF | code], rand_word(rng)), 0
            elif owned:
                held = index % 5 != 4
                owner = (rig.m.r32(who), rig.m.r32(who + 0xC)) if held else (6, 0xFFFFFFFF)
                got = rig.run(address, [item, flags], who if held else 0)
            elif address == 0x53_EC00:
                got = rig.run(address, [flags], item)
            elif address == 0x53_EF10:
                got, flags = rig.run(address, [item], rand_word(rng)), 0
            else:
                got = rig.run(address, [item, flags], who if address in OF_PLAYER else rand_word(rng))
            sealed = bool(flags & 0x20)
            told = [] if sealed and not mut("contents-seal-ignored") or not hasinv else inside or []
            if event is None:
                check((got, items.wrote), (([], []), []), f"0x53ef30 code {code:#x}")
                yield 0x53_EF30, [code], got
                continue
            want, fatal, wrote = [], [], []
            seen = before[0]
            place = (0, 0) if address == 0x53_EC20 else seen[3:]
            shown_page = seen[2] if code == 0x39 and not mut("store-page-kept") else seen[1]
            wrote.append((item, header_only, (seen[0] | flags, shown_page, seen[2], *place)))
            if size > limit:
                fatal = [(FILE_STR, 0x53_CFA8 if owned else 0x53_EB10, 0x7B4 if owned else 0x78C)]
            else:
                want.append(items.packet(item, event, owner))
                for held, was in zip(told, before[1:], strict=False):   # sealed: none told
                    wrote.append((held, 0, (was[0] | flags | 8, *was[1:])))
                    if len(items.bits[held]) > 0xEF:
                        fatal = [(FILE_STR, 0x53_CFA8, 0x7B4)]
                        break
                    parent = rig.m.r32(item + 0xC)
                    want.append(items.packet(held, 0x13, (0 if mut("contents-owner-player") else 4, parent)))
            check(got, ([(rig.client, p, len(p)) for p in want], fatal), f"{address:#x} event {event:#x}")
            check(items.wrote, wrote, f"{address:#x} what the writer saw")
            if not fatal:
                after = [items.data(i) for i in (item, *(inside or ()))]
                check(after, [(*before[0][:3], *place), *before[1:]], f"{address:#x} the items after")
            pieces = [":".join((f"{c:x}", f"{i:x}", b.hex())) for c, i, b in map(items.piece, (item, *((inside or []) if hasinv else [])))]
            yield address, [code or 0, *(owner or (0, 0)), int(sealed), *pieces], got
    for address in OF_PLAYER:                   # another client than its player's stops the game
        item = items.make(4)
        who = rig.make(rng, 0, 0x100, x14=rig.make(rng, 0, 0x100, x9c=rig.client + 4))
        queued, fatals = rig.run(address, [item, 0], who)
        check((queued, len(fatals)), ([], 1), f"{address:#x} another's client")
    got = rig.run(0x53_EC00, [0], 0)            # no item: id -1, whatever the writer answers
    check(got, sent(rig, b"\x9c\x00\x0a\x55" + b"\xff" * 4 + b"\x11\x22"), "0x53ec00 without an item")
    yield 0x53_EC00, [0, 0, 0, 0, "55:ffffffff:1122"], got


def monster_stats(rig, rng, tables, index):
    """The monster's stat list (flag 0x40, behind another) and ItemStatCost rows; returns ([entry], count) or None."""
    rows, mask = rig.m.r32(tables + 0xBCC), rig.m.read(0x6C_E268, 1)[0]
    full = index % 8 == 4                       # seventeen, each sent at its widest
    count = 0x200 if full else rng.randrange(1, 0x200)
    rig.m.w32(tables + 0xBD4, count)
    held = 0x11 if full else rng.choice((1, 2, 3, 0x11, rng.randrange(1, 0x10)))
    entries = [(rng.getrandbits(16), pick(entry, (count - 1, count, 0), rng, lambda: rng.randrange(0x200)), rng.getrandbits(32))
               for entry in range(held)]
    rng.shuffle(entries)
    shown_stats = []
    for _, stat, _ in entries:
        row = rows + 0x144 * stat
        flags = rng.getrandbits(8) & ~mask | rng.choice((mask, mask, mask, 0) if index % 5 else (0,))
        width, extra = rng.choice((1, 8, 32, 17, 0)), rng.choice((0, 0, 1, 16))
        if full:
            flags, width, extra = 0xFF, 32, 16
        rig.m.mu.mem_write(row + 4, bytes([flags, 0xFF, 0xFF, 0xFF, width, extra]))
    for param, stat, value in entries[:15 if mut("assign-fifteen-stats") else 16]:
        flags, *_, width, extra = rig.m.read(rows + 0x144 * stat + 4, 6)
        shown_stats.append((stat, param, value, width if flags & mask and stat < count else 0, extra))
    size = -1 if index % 7 == 6 else held
    data = rig.m.put(b"".join(struct.pack("<HHI", *entry) for entry in entries))
    found = rig.make(rng, 0, 0x40, x10=0x40, x14=0, x24=data, x28=size & 0xFFFF, x2c=0)
    other = rig.make(rng, 0, 0x40, x10=rng.getrandbits(32) & ~0x40, x14=0, x2c=found)
    return rig.make(rng, 0, 0x60, x10=0x80000000, x3c=other), shown_stats if size > 0 else []


def assign_bits(comps, boss, owner, stats, mode):
    """The bits after 0xac's header, as [(value, width)]."""
    fields = [(mode if mode in (0, 8, 9, 0xC) else 1, 4), (int(bool(comps)), 1)]
    fields += [(value, 1 if choices < (4 if mut("assign-four-choices") else 3) else (choices - 1).bit_length()) for value, choices in comps]
    fields.append((int(boss is not None), 1))
    if boss is not None:
        flags, row, mods, seed, hirer = boss
        fields += [(int(flags & bit != 0), 1) for bit in (4, 8, 2, 0x10, 0x40)]
        fields += [(row, 16)] if flags & 2 else []
        fields += [(mod, 8) for mod in mods] + ([] if len(mods) == 9 and mut("assign-nine-mods-no-end") else [(0, 8)]) + [(seed, 16)]
        fields += [(0, 1)] if hirer is None else [(1, 1), (hirer, 32)]
    fields += [(0, 1)] if owner is None else [(1, 1), (owner & (0x7FFFFFFF if mut("assign-owner-31") else 0x0FFFFFFF), 31)]
    told = [entry for entry in stats or [] if entry[3]]
    if told:
        fields.append((1, 1))
        for stat, param, value, width, extra in told:
            fields += [(stat, 9), (param, extra), (value, width)]
        return [*fields, (0x1FF, 9)]
    return fields + [(0, 1)] * (1 if stats is None or mut("assign-empty-one-bit") else 2)


def assign_cases(rig, rng, count):
    """0xac: every block of the bits there and not, and no packet for anything but a monster."""
    tables = rig.make(rng, 0, 0x1000, xbcc=rig.m.alloc(0x144 * 0x200), xa80=0x10, xa98=0x10,
                      xa78=rig.m.alloc(0x1A8 * 0x10), xa90=rig.m.alloc(0x134 * 0x10))
    rig.m.w32(0x74_4304, tables)
    most = 0
    rig.script(0x62_5D10, 1, "max-life", (), lambda _: rig.max_life)
    rig.script(0x57_4A20, 0, "pet-row", ("ecx", "edx"), lambda _: rig.pet_row)
    for index in range(4 * count):
        cls = rng.randrange(0x10)
        looks_row = rng.randrange(0x10)
        rig.m.mu.mem_write(rig.m.r32(tables + 0xA78) + 0x1A8 * cls + 0x18, struct.pack("<h", looks_row))
        choices = [pick(slot, (0, 1, 2, 3, 4, 5, 0xFF, 0x80, 0x81), rng, lambda: rng.randrange(1, 40)) for slot in range(16)]
        rng.shuffle(choices)
        rig.m.mu.mem_write(rig.m.r32(tables + 0xA90) + 0x134 * looks_row + 0x15, bytes(choices))
        values = bytes(16) if index % 3 == 2 else bytes(15) + b"\x01" if index % 3 == 1 else rng.randbytes(16)
        mods = bytes(rng.randrange(1, 256) for _ in range(pick(index, (9, 0, 1, 8, 9), rng, lambda: rng.randrange(10))))
        flags = rng.getrandbits(16) if index % 4 else rng.choice((0, 2, 4, 8, 0x10, 0x40, 0xFFFF, 0xFFA1))
        seed, row = rng.getrandbits(16), rng.getrandbits(16)
        data = rig.make(rng, 0, 0x60)
        rig.m.mu.mem_write(data + 4, values + struct.pack("<HH", seed, flags))
        rig.m.mu.mem_write(data + 0x1C, (mods + b"\0")[:9])
        rig.m.mu.mem_write(data + 0x26, u(row, 2))
        path = rig.make(rng, 0, 0x40) if index % 6 else 0
        extra = rng.getrandbits(32) & ~0x200 | rng.choice((0, 0, 0x200))
        extra2, held = rng.getrandbits(32) & ~0x400 | rng.choice((0, 0x400, 0x400)), rng.choice((0, 0, 1))
        listed = monster_stats(rig, rng, tables, index) if index % 5 != 3 else (rng.choice((0, rig.make(rng, 0, 0x60, x10=0))), None)
        unit = rig.make(rng, 1, 0x100, x4=cls, x10=pick(index, (0, 1, 2, 8, 9, 0xC, 0xD, 0x10, 0xFFFFFFFF), rng, lambda: rng.randrange(16)),
                        x14=data, x2c=path, x5c=listed[0], xc4=extra, xc8=extra2, x94=held)
        rig.stat = pick(index, (0, 0x7FFF, 0x100, 0xFFFFFF00), rng, lambda: rng.randrange(0x20000))
        rig.max_life = pick(index, (0x100, 0x8000, 0xFF, 0x10000), rng, lambda: rng.randrange(0x20000))
        rig.leader = rng.choice((0, rig.make(rng, 0), rig.make(rng, 0), rig.make(rng, 1)))
        rig.pet_row = rng.choice((7, 7, 0, 8))
        got = rig.run(0x53_E2E0, [], unit)
        now, whole = (rig.stat - (rig.stat >> 31 << 32)) >> 8, rig.max_life >> 8
        life = 0x80 if whole <= 0 or now >= whole else int(now * 128 / whole) & 0xFF
        place = struct.unpack("<HxxH", rig.m.read(path + 2, 6)) if path else (0, 0)
        comps = list(zip(values, choices, strict=True)) if any(values) else []
        mode = rig.m.r32(unit + 0x10)
        boss = None
        if mods or extra & 0x200:
            hired = rig.leader and rig.m.r32(rig.leader) == 0 and rig.pet_row == 7
            hirer = rig.m.r32(rig.leader + 0xC) if hired else None
            boss = (flags, row, mods, seed, hirer)
        owner = rig.m.r32(unit + 0x98) if extra2 & 0x400 and not held else None
        tail = bit_pack(assign_bits(comps, boss, owner, listed[1], mode))
        ident = rig.m.r32(unit + 0xC)
        head = b"\xac" + u(ident, 4) + u(cls, 2) + u(place[0], 2) + u(place[1], 2) + u(life, 1)
        check(got, sent(rig, head + u(0xD + len(tail), 1) + tail), f"0x53e2e0 case {index}")
        most = max(most, 0xD + len(tail))
        yield 0x53_E2E0, [
            ident, cls, *place, life, mode, ",".join(f"{v:x}:{c:x}" for v, c in comps) or "-",
            "-" if boss is None else ":".join((f"{flags:x}", f"{row:x}", shown(mods), f"{seed:x}", "-" if hirer is None else f"{hirer:x}")),
            "-" if owner is None else owner,
            "-" if listed[1] is None else ",".join(":".join(f"{part:x}" for part in entry) for entry in listed[1]) or "none"], got
    require(most > 0x90, f"the longest 0xac is {most} bytes")
    for unit in (0, *(rig.make(rng, kind) for kind in (0, 2, 3, 4, 5, 0x101))):
        check(rig.run(0x53_E2E0, [], unit), ([], []), "0x53e2e0 of another unit")


UNIT_GROUPS = (
    fixed_cases, object_cases,
    move_cases,
    cast_cases, skill_level_cases, skill_list_cases,
    join_cases, relation_cases, portal_cases,
    copy_cases, chat_cases, event_cases,
    rest_fixed_cases, rest_copy_cases, rest_unit_cases,
    everyone_cases, places_cases,
    item_cases, assign_cases,
)


def unit_cases(count):
    """The unit batch, each case checked: yields (address, the fixture's arguments, game.exe's answer)."""
    rig = UnitRig()
    for group in UNIT_GROUPS:       # a seed each: a new group leaves the others' cases as they are
        yield from group(rig, random.Random(group.__name__), count)


def answer(queued, fatals):
    """One builder run as the test reads it: the packet's hex, `fatal <site>`, or `-` for nothing queued."""
    if fatals:
        return f"fatal {fatals[0][1]:x}"
    if not queued:
        return "-"
    return " ".join(packet.hex() for _, packet, _ in queued)


def fixture_lines(rng, count):
    """game.exe's own answers for tests/test_scmd_builders.cpp: `addr args... | answer`, args in hex."""
    rig = Rig()
    lines = []

    def emit(address, args, queued, fatals):
        lines.append(f"{address:x} {' '.join(f'{a:x}' for a in args)} | {answer(queued, fatals)}")

    for address, (nstack, _, _) in FIXED.items():
        for _ in range(count):
            edx = rand_word(rng)
            stack = [rand_word(rng) for _ in range(nstack)]
            queued, fatals, _ = rig.call(address, stack, edx)
            emit(address, [edx] + stack, queued, fatals)
    for address, (nstack, _, _, _) in FATAL6.items():
        for _ in range(count):
            edx = rand_word(rng)
            stack = [rand_word(rng) for _ in range(nstack)]
            if rng.random() < 0.5:
                stack[0] = (stack[0] & ~0xFF) | rng.choice((0, 1, 5, 6, 7, 0xFF, rng.getrandbits(8)))
            queued, fatals, _ = rig.call(address, stack, edx)
            emit(address, [edx] + stack, queued, fatals)
    for address in COPIES:
        for _ in range(count // 4):
            data = bytes(rng.getrandbits(8) for _ in range(0x30))
            pointer = rig.m.alloc(0x30)
            rig.m.mu.mem_write(pointer, data)
            queued, fatals, _ = rig.call(address, [], pointer)
            lines.append(f"{address:x} {data.hex()} | {answer(queued, fatals)}")
    queued, fatals, _ = rig.call(0x53_E020, [], rng.getrandbits(32))
    emit(0x53_E020, [], queued, fatals)
    for _ in range(count):
        game = rig.m.alloc(0x100)
        raw = bytearray(rng.getrandbits(8) for _ in range(0x100))
        raw[0x70:0x74] = u(rng.choice((0, 0, 1, 0x100, 0x80000000)), 4)
        raw[0x74:0x78] = u(rng.choice((0, 0, 1, 0x100, 0x80000000)), 4)
        rig.m.mu.mem_write(game, bytes(raw))
        rig.seed = rng.getrandbits(32)
        edx = rand_word(rng)
        queued, fatals, _ = rig.call(0x53_B340, [game], edx)
        flags = [struct.unpack("<I", raw[at:at + 4])[0] for at in (0x70, 0x74)]
        emit(0x53_B340, [edx, raw[0x6D], rig.seed] + flags, queued, fatals)
    for _ in range(count * 2):
        x = rand_word(rng)
        d = rng.choice((0, 1, 0xFE, 0xFF, 0x100, 0xFFFD, 0xFFFE, 0xFFFF, 0x10000, 0xFFFFFFFF, 0x80000000, rng.getrandbits(32)))
        y = (x - d) & 0xFFFFFFFF
        for address in (0x53_BDD0, 0x53_E9B0):
            queued, fatals, _ = rig.call(address, [y], x)
            emit(address, [x, y], queued, fatals)
        edx = rng.choice((0, 1, 0xFE, 0xFF, 0x100, 0xFFFF, rng.getrandbits(32), (rng.getrandbits(16) << 16) | rng.randrange(0xFF)))
        value = rng.choice(EDGES + (rng.getrandbits(32),))
        queued, fatals, _ = rig.call(0x53_BE40, [value], edx)
        emit(0x53_BE40, [edx, value], queued, fatals)
    unit = rig.m.alloc(0x40)
    for _ in range(count * 2):
        word = rng.getrandbits(32)
        rig.m.mu.mem_write(unit, bytes(rng.getrandbits(8) for _ in range(0x40)))
        pointer = rng.choice((unit, unit, 0))
        ident = struct.unpack("<I", rig.m.read(unit + 0xC, 4))[0] if pointer else 0
        index = rng.choice((0, 1, 0xFE, 0xFF, 0x100, 0x1FF, word & 0xFFFF, word, (rng.getrandbits(16) << 16) | rng.randrange(0xFF)))
        value = rng.choice(EDGES + (word,))
        queued, fatals, _ = rig.call(0x53_BEE0, [index, value], pointer)
        emit(0x53_BEE0, [int(pointer != 0), ident, index, value], queued, fatals)
        first = rand_word(rng)
        second = rng.choice((first, (first + rng.choice((0, 1, 0xFE, 0xFF, 0x100, 0xFFFE, 0xFFFF, 0x10000))) & 0xFFFFFFFF,
                             rand_word(rng)))
        queued, fatals, _ = rig.call(0x53_BFD0, [index, first, second], pointer)
        emit(0x53_BFD0, [int(pointer != 0), ident, index, first, second], queued, fatals)
    for _ in range(count):
        record = rig.m.alloc(0x20)
        raw = bytes(rng.getrandbits(8) for _ in range(0x20))
        rig.m.mu.mem_write(record, raw)
        pointer = rng.choice((record, 0))
        queued, fatals, _ = rig.call(0x53_D2E0, [], pointer)
        emit(0x53_D2E0, [int(pointer != 0), raw[0], struct.unpack("<I", raw[12:16])[0]], queued, fatals)
        edx = rand_word(rng)
        stack = [rand_word(rng) for _ in range(7)]
        stack[6] = rng.choice((0, 1, 0x100, 0x80000000, rng.getrandbits(32)))
        queued, fatals, _ = rig.call(0x53_D4D0, stack, edx)
        emit(0x53_D4D0, [edx] + stack, queued, fatals)
    for address, (nstack, _, _) in BITPACKED.items():
        for _ in range(count):
            edx = rand_word(rng)
            stack = [rand_word(rng) for _ in range(nstack)]
            queued, fatals, _ = rig.call(address, stack, edx)
            emit(address, [edx] + stack, queued, fatals)
    world = mw.World()
    machine = world.m
    for _ in range(count * 2):
        client = machine.alloc(0x200)
        machine.mu.mem_write(client, bytes(0x200))
        tail_len = rng.choice((None, 0, 1, 0x100, 0x1F0, 0x1FF, 0x200, rng.randrange(0, 0x201)))
        size = rng.choice((1, 8, 0x15, 0x21, 0x100, 0x1FF, 0x200, 0x201, 0x205, 1 + rng.randrange(0x40)))
        old = 0
        if tail_len is not None:
            old = machine.alloc(BLOCK)
            machine.w32(old, tail_len)
            machine.w32(old + NEXT, 0)
        machine.w32(client + 0x1B8, old)
        machine.w32(client + 0x1BC, old)
        machine.w32(client + 0x1C0, 0)
        pointer = machine.put(bytes(rng.getrandbits(8) for _ in range(size)))
        world.run(QUEUE, pointer, size, regs={"edi": client}, nstack=2)
        tail = machine.r32(client + 0x1BC)
        where = "append" if tail == old and old else "new"
        before = "-1" if tail_len is None else f"{tail_len:x}"
        lines.append(f"{QUEUE:x} {before} {size:x} | {where} {machine.r32(tail):x}")
    later_rig(rig)
    for address, (nstack, _, _) in FIXED_LATER.items():
        for _ in range(count):
            edx = rand_word(rng)
            stack = [rand_word(rng) for _ in range(nstack)]
            queued, fatals, _ = rig.call(address, stack, edx)
            emit(address, [edx] + stack, queued, fatals)
    for address in COPIES_LATER:
        for _ in range(count // 4):
            data = bytes(rng.getrandbits(8) for _ in range(0x70))
            pointer = rig.m.alloc(0x70)
            rig.m.mu.mem_write(pointer, data)
            queued, fatals, _ = rig.call(address, [], pointer)
            lines.append(f"{address:x} {data.hex()} | {answer(queued, fatals)}")
    queued, fatals, _ = call_filled(rig, 0x53_DB70, [], rand_word(rng))
    emit(0x53_DB70, [], queued, fatals)
    for _ in range(count):
        args, name, queued, fatals = call_assign(rig, rng)
        lines.append(f"{ASSIGN_PLAYER:x} {' '.join(f'{a:x}' for a in args)} {name.hex() or '-'} | {answer(queued, fatals)}")
    for address, args, (queued, fatals) in unit_cases(count // 2):
        shown_args = " ".join(arg if isinstance(arg, str) else f"{arg:x}" for arg in args)
        lines.append(f"{address:x} {shown_args} | {answer(queued, fatals)}")
    return lines


def inc(count):
    """Print tests/scmd_builders_cases.inc: the fixture lines as C string literals."""
    lines = fixture_lines(random.Random(0x5C3E), count)
    print(f"// Stock game.exe 1.14d's SCmd.cpp builders and queue; generated by tools/emu/scmd_senders.py inc {count}.")
    print("// Each line: the address, its arguments in hex, `|`, what game.exe did. The arguments by address:")
    print("// a builder: EDX, then the stack words (`fatal <site>` where it exits), but 53b340: EDX, the game's byte")
    print("// +0x6d, the seed, its dwords +0x70 and +0x74; 53bee0 and 53bfd0: 1 with a unit (else 0), its id, then the")
    print("// stack words; 53d2e0: 1 with a record (else 0), its byte +0 and dword +0xc; 53e020: none. A record copy")
    print("// (53c900, 53d710, 53d780, 53d7e0, 53d8d0, 53d960, 53e060): the record's bytes. The queue (53b280): the")
    print("// tail block's length before (-1: no block) and the packet's size, answered `append` or `new` and the")
    print("// length after. Then the later batch: its fixed layouts and copies (53c8d0, 53d700, 53dfe0) as above;")
    print("// 53db70 with the stack filled with 0xaa; 53e8f0: EDX, stack words 0, 2, 3, then the name's bytes (- none).")
    print("// Then the unit batch, over a stack filled with 0xaa: 53bc90, 53bcd0, 53bd10, 53e260, 53e290 as a builder;")
    print("// 53b710, 53b5f0: EDX, the stack words, the path's type, its end (53b710) or the monster's place, stat 0x43,")
    print("// the path's byte +0x91; 53d530: EDX, the stack words, 1 when the client can't see the target, its place;")
    print("// 53c4a0: the unit's type and id, the stack words, the bonus; 53c5d0: the unit's id, then a skill and its")
    print("// level each; 53d9c0, 53ddc0, 53de50 as a builder; 53df00: the id, party; 53c940: the id, class, level, party,")
    print("// word, name, the client's four bytes and string; 53db90: the owner's id, the stack words, its name; 53cad0,")
    print("// 53d830, 53d840, 53c850: the record's bytes; 53c750: the record's bytes 0..3, dword, bytes 8, 9, name field,")
    print("// message (- an empty string). 53b400, 53b470, 53c1d0, 53d850, 53d880, 53e0a0, 53e0e0, 53e110, 53db20 as a")
    print("// builder; 53d7b0, 53da10, 53dff0, 53e8d0: the record's bytes; 53d220: the stack words, the item's id (0 none);")
    print("// 53d370, 53d3c0: the unit's type and id, the stack word; 53da40: the two ids, the flag; 53d900: the state, the")
    print("// area, the object's id. 53de20, 53dec0, 53df80 (each what its callback queued): the two ids and the flags (the id,")
    print("// party and 0 for 53dec0), then a player each, 1 with a client; 53e130: the records' bytes.")
    print("// The senders of 0x9c and 0x9d: 53ef30's code (else 0), the owner's type and id (0 0 for 0x9c), 1 when the")
    print("// flags keep the contents back, then the item and what is in it as category:id:bits; answered a packet each.")
    print("// 53e2e0: the id, class, x, y, life, mode, the components value:choices, the boss flags:row:mods:seed:hirer, the")
    print("// owner and the stats stat:param:value:value bits:param bits (- none, an empty stat list `none`).")
    for line in lines:
        print(f'    "{line}",')


def run_all():
    """Run every group; returns the case count."""
    rng = random.Random(0x5C3D)
    rig = Rig()
    cases = run_fixed(rig, rng, 60)
    cases += run_copies(rig, rng, 20)
    cases += run_zero_packet(rig, rng)
    cases += run_difficulty(rig, rng, 40)
    cases += run_delta(rig, rng, 150)
    cases += run_unit_tiers(rig, rng, 150)
    cases += run_misc(rig, rng, 60)
    cases += run_bits(rig, rng, 80)
    cases += run_queue(rng, 150)
    cases += run_later(rig, rng, 60)
    cases += sum(1 for _ in unit_cases(60))
    return cases


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "inc":
        inc(int(sys.argv[2]))
        sys.exit(0)
    mw.drive(__doc__, sys.modules[__name__], run_all, "SCmd.cpp builder and queue cases match the stock code")
