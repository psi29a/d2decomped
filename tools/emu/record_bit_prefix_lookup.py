# SPDX-License-Identifier: GPL-3.0-or-later
"""Record prefix lookup driven by Storm bits on local game.exe 1.14d, against a model.

Run: uv run python record_bit_prefix_lookup.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: FUN_0041ebc0

One case builds an object whose +0x3474 table holds 128 entries of {key, depth,
node}, a topologically ordered arena of small records (+4 child, +8 payload,
+0x14 next), the block behind obj+0x3060 and a bit stream; then it calls
FUN_0041ebc0 (thiscall, ECX = the object, one stack word = an accumulator
pointer {cursor, word, count} in the Storm reader layout of FUN_0041d880) once
or twice, on game.exe and on the model, and compares the object region, the
arena, the accumulator, the stream and the return value. `--mutation-check`
plants defects in the model and requires each to be caught. Checks game.exe
only: the TODO row says one caller (FUN_0041f740), which is unnamed here, so no
d2d counterpart can be claimed yet (record-bit-prefix-lookup.md).

The accumulator's cursor advances by two on the entry-time 16-bit top-up and by
four on each 32-bit refill in the loop, exactly as written in the disassembly. A
node value of 0 walks the zero page mapped at address 0, so the clamp branch
(head <= 0) is exercised instead of faulting.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF

OBJ_SIZE = 0x3A80           # the object size FUN_0041f950 zeroes its table over
NULL_SIZE = 0x1000          # one zero page at address 0 so a 0 node stays readable
NODE_STRIDE = 24            # arena slots: +4 child, +8 payload, +0x14 next


def u32(x):
    return x & M32


def s32(x):
    return struct.unpack("<i", struct.pack("<I", x))[0]


class FlatMem:
    """The mirrors of one case at their real addresses; reads route by region."""

    def __init__(self, obj_addr, arena_addr, pblk_addr, acc_addr, stream_addr):
        self.obj = bytearray(OBJ_SIZE + 0x1000)   # slack absorbs index overshoot
        self.arena = bytearray()
        self.pblk = bytearray(16)
        self.acc = bytearray(12)
        self.stream = bytearray(4096)
        self.null = bytearray(NULL_SIZE)
        self.obj_addr = obj_addr
        self.arena_addr = arena_addr
        self.pblk_addr = pblk_addr
        self.acc_addr = acc_addr
        self.stream_addr = stream_addr

    def _region(self, addr):
        if addr < NULL_SIZE:
            return "null", addr
        spans = (("obj", self.obj_addr, len(self.obj)),
                 ("arena", self.arena_addr, len(self.arena)),
                 ("pblk", self.pblk_addr, 16),
                 ("acc", self.acc_addr, 12),
                 ("stream", self.stream_addr, len(self.stream)))
        for name, base, size in spans:
            if base <= addr < base + size:
                return name, addr - base
        raise KeyError(f"address {addr:#x} outside the case layout")

    def rd32(self, addr):
        name, off = self._region(addr)
        return struct.unpack_from("<I", getattr(self, name), off)[0]

    def wr32(self, addr, val):
        name, off = self._region(addr)
        if name == "null":
            raise ValueError("the function never writes through the null page")
        struct.pack_into("<I", getattr(self, name), off, u32(val))

    def rd16(self, addr):
        name, off = self._region(addr)
        return struct.unpack_from("<H", getattr(self, name), off)[0]

    def clone(self):
        """An identical mirror at the same addresses; the two sides never share bytes."""
        c = FlatMem.__new__(FlatMem)
        c.obj = bytearray(self.obj); c.arena = bytearray(self.arena)
        c.pblk = bytearray(self.pblk); c.acc = bytearray(self.acc)
        c.stream = bytearray(self.stream); c.null = bytearray(NULL_SIZE)
        c.obj_addr, c.arena_addr = self.obj_addr, self.arena_addr
        c.pblk_addr, c.acc_addr, c.stream_addr = self.pblk_addr, self.acc_addr, self.stream_addr
        return c


class Model:
    """FUN_0041ebc0 on a FlatMem; each block below matches the disassembly line by line."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def run(self, mem: FlatMem):
        m = self.mutation
        acc = mem.acc_addr
        cursor, word, count = struct.unpack("<3I", mem.acc)

        def sync():
            struct.pack_into("<3I", mem.acc, 0, u32(cursor), u32(word), u32(count))

        # 0x41ebc6..0x41ebee: one 16-bit top-up while count <= 7, cursor by two like the fetches
        if count <= 7 and m != "phaseA_off":
            word |= u32(mem.rd16(cursor) << (count & 31))
            cursor = u32(cursor + 2)
            count += 32 if m == "topup_adds_32" else 16
        sync()

        # 0x41ebee..0x41ec17: probe the table by the low bits of the held word
        obj_key = mem.rd32(mem.obj_addr + 4)
        keyval = word & 0x7F
        idx3 = u32(keyval * 3 + 0xD1D)
        probe = u32(mem.obj_addr + u32(idx3 * 4))
        if m == "probe_base_3470":
            probe = u32(probe - 4)
        hit = 1 if mem.rd32(probe) == obj_key else 0

        node, slot = None, 0
        if hit:
            e_depth = mem.rd32(probe + 4)
            early = (e_depth < 7) if m == "early_hit_lt" else (e_depth <= 7)
            if early:   # 0x41ec19..0x41ec41: the entry's depth consumes bits, returns its node word
                word >>= e_depth & 31
                count -= u32(e_depth)
                sync()
                return mem.rd32(probe + 8)
            # 0x41ec21..0x41ec2e: seven bits and the entry's node open the walk
            word >>= 7
            count -= u32(7)
            node = mem.rd32(probe + 8)
            sync()

        if node is None:  # 0x41ec44..0x41ec5b (miss): head behind obj+0x3060, clamped positive
            p = mem.rd32(mem.obj_addr + 0x3060)
            head_ptr = mem.rd32(p)
            v = mem.rd32(u32(head_ptr + 4))
            node = u32(v & ~1) if s32(v) > 0 else 0
            if m == "miss_no_clamp":
                node = v

        # 0x41ec5d..0x41eca1: hop and descend, seven-bit counter, u32 refill at a zero count
        depth = 0
        while True:
            word = mem.rd32(acc + 4)
            bit = word & 1
            count = u32(count - 1)                  # the ADD's flags are what JNZ reads
            mem.wr32(acc + 4, u32(word >> 1))
            mem.wr32(acc + 8, u32(count))
            if count == 0:
                c = mem.rd32(acc)
                v = mem.rd32(c)
                mem.wr32(acc + 4, v)
                mem.wr32(acc, u32(c + 4))
                count = 16 if m == "refill_u32_16" else 0x20
                mem.wr32(acc + 8, count)
            node = mem.rd32(u32(node) + 0x14)          # every hop advances first
            if bit:
                node = u32(mem.rd32(u32(node) + 4))    # a set bit descends into the child
            depth += 1
            if depth == 7 and m != "no_slot_store":
                slot = node                           # saved only on the exact 7th hop
            if mem.rd32(u32(node) + 0x14) != 0:
                continue
            break                                    # a null next word ends the walk

        # epilogue, 0x41eca3..: hits return their leaf payload untouched
        if hit:
            return mem.rd32(u32(node) + 8)
        if depth <= 7:   # JBE takes the fill loop: every slot sharing the low depth bits
            shift = u32(0x20 - depth) & 31
            mask = (0xFFFFFFFF >> shift) & keyval     # OR EAX,-1 then SHR is a constant -1
            slotaddr = u32(mem.obj_addr + 0x347C + u32(u32(mask * 3) * 4))
            dx = 1 << (depth & 31)
            stride = u32(u32(dx * 3) * 4)             # LEA *4 then ADD twice: dx * 12, wrapped
            payload = mem.rd32(u32(node) + 8)
            while True:
                if m != "fill_skip":
                    mem.wr32(slotaddr - 8, obj_key)
                    mem.wr32(slotaddr - 4, u32(depth))
                    mem.wr32(slotaddr, payload)
                mask = u32(mask + dx)
                slotaddr = u32(slotaddr + stride)
                if mask > 0x7F:
                    break
        else:            # the deep miss indexes itself into the probed entry instead
            mem.wr32(probe + 4, u32(depth))
            mem.wr32(probe, obj_key)
            mem.wr32(probe + 8, slot)
        return mem.rd32(u32(node) + 8)


MUTATIONS = [
    "phaseA_off",          # the entry-time top-up never runs
    "topup_adds_32",       # the top-up adds thirty-two bits instead of sixteen
    "early_hit_lt",        # the early-hit test drops the depth-7 entries
    "no_slot_store",       # the node is not saved when the counter hits seven
    "fill_skip",           # a miss leaves the fill region untouched
    "probe_base_3470",     # the probe reads four bytes below the table entry
    "miss_no_clamp",       # a miss takes the head value as-is, negatives included
    "refill_u32_16",       # a mid-loop refill leaves sixteen bits, not thirty-two
]


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        mu = self.machine.mu
        try:
            mu.mem_map(0, NULL_SIZE, 7)       # the clamp branch walks a zero node
        except Exception:                     # noqa: BLE001 - already mapped on some paths
            pass
        self.obj_addr = self.machine.alloc(OBJ_SIZE + 0x1000)
        self.arena_addr = self.machine.alloc(64 * NODE_STRIDE)
        self.pblk_addr = self.machine.alloc(16)
        self.acc_addr = self.machine.alloc(12)
        self.stream_addr = self.machine.alloc(4096)
        self.sp_base = emu.STACK + emu.STACK_SIZE - 0x1000

    def load(self, mem: FlatMem):
        machine = self.machine
        for mirror, addr in ((mem.obj, self.obj_addr), (mem.pblk, self.pblk_addr),
                             (mem.acc, self.acc_addr), (mem.stream, self.stream_addr)):
            machine.mu.mem_write(addr, bytes(mirror))
        n = len(mem.arena) // NODE_STRIDE
        if n:
            machine.mu.mem_write(self.arena_addr, bytes(mem.arena[:n * NODE_STRIDE]))

    def execute(self, calls):
        """Runs the call(s) on game.exe; returns (eax list, regions read back)."""
        machine = self.machine
        eaxs = []
        for _ in range(calls):
            eax = machine.call(0x41EBC0, self.acc_addr, ecx=self.obj_addr, limit=2_000_000)
            if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
                raise SystemExit("FUN_0041ebc0 did not return within the budget")
            esp = machine.mu.reg_read(UC_X86_REG_ESP)
            # Emu.call lays the stack word out below RET_MAGIC at a fixed sp, so a clean
            # RET 4 leaves ESP back exactly at that sp; anything else means the frame or
            # the argument cleanup did not balance.
            if esp != self.sp_base:
                raise SystemExit(f"stack ended at {esp:#x}, expected {self.sp_base:#x}")
            eaxs.append(eax)
        got = (bytes(machine.read(self.obj_addr, OBJ_SIZE + 0x1000)),
               bytes(machine.read(self.arena_addr, 64 * NODE_STRIDE)),
               bytes(machine.read(self.acc_addr, 12)),
               bytes(machine.read(self.stream_addr, 4096)),
               eaxs)
        return got


# Shapes a mutation sweep can force on the first case of every run: each shape puts one
# function path in front of the mutant that would otherwise need luck to reach, so the
# single-case check stays meaningful. Random cases keep covering everything else.
SHAPE_FOR_MUTATION = {
    "phaseA_off": "topup",
    "topup_adds_32": "topup",
    "early_hit_lt": "hit_depth7",
    "probe_base_3470": "hit_depth7",
    "no_slot_store": "deep_miss",
    "refill_u32_16": "deep_miss",
    "fill_skip": "shallow_fill_miss",
    "miss_no_clamp": "odd_head_miss",
}


def make_case(rng, mem: FlatMem, shape=None):
    """Fill the mirrors with one well-formed case; returns the number of calls to run."""
    obj = mem.obj
    n = 14 if shape == "deep_miss" else 12 if shape == "shallow_fill_miss" else rng.randint(4, 14)
    flat_children = shape in ("deep_miss", "shallow_fill_miss")
    mem.arena = bytearray(64 * NODE_STRIDE)   # the rig's arena size; slots past n stay zero

    def node(i):
        return mem.arena_addr + i * NODE_STRIDE

    for i in range(n):
        nxt = (i + 1) if i + 1 < n else None
        # a self-child keeps a descent on the spine, so the shaped walks stay their full
        # length no matter which bits come out of the stream
        child = i if flat_children else rng.choice([None, None] + list(range(i + 1, n)))
        struct.pack_into("<I", mem.arena, i * NODE_STRIDE + 4, node(child) if child is not None else 0)
        struct.pack_into("<I", mem.arena, i * NODE_STRIDE + 8, rng.getrandbits(32))
        struct.pack_into("<I", mem.arena, i * NODE_STRIDE + 0x14, node(nxt) if nxt is not None else 0)

    key = rng.randint(0, 3)                    # the object's own key field
    obj[4:8] = struct.pack("<I", key)
    for i in range(128):                       # entry keys: shaped misses or mostly matches
        slot = 0x3474 + i * 12
        if shape in ("deep_miss", "shallow_fill_miss", "odd_head_miss"):
            e_key = rng.randint(0, 3)
            while e_key == key:
                e_key = rng.randint(0, 3)          # every entry mismatches the object's key
        else:
            e_key = key if (shape in ("hit_depth7",) or rng.random() < 0.6) else rng.randint(0, 3)
        depth = 7 if shape == "hit_depth7" else rng.choice([rng.randint(0, 11), 7, 9])
        e_node = node(i % n) if shape == "hit_depth7" else node(rng.randrange(n))
        struct.pack_into("<III", obj, slot, e_key, depth & 0xFF, e_node)

    # the block behind obj+0x3060: its own address at +0; shaped heads keep a miss's walk
    # deterministic (flat children, spine links), random cases cover the clamp branch too
    struct.pack_into("<Q", mem.pblk, 0, mem.pblk_addr)
    head = {"deep_miss": node(0), "shallow_fill_miss": node(6),
            "odd_head_miss": node(3) + 1}.get(shape)
    if head is None:
        head = rng.choice([node(0), node(0), node(rng.randrange(4)), node(rng.randrange(n)), 0, -1])
    struct.pack_into("<I", mem.pblk, 4, head & M32)   # packed as bits; the function reads it signed
    struct.pack_into("<I", obj, 0x3060, mem.pblk_addr)

    for b in range(256):                       # a patterned stream: refills see real bits
        v = (b * 7 + (b >> 1)) & 0xFF
        struct.pack_into("<H", mem.stream, 2 * b, v | ((v ^ 0x5A) << 8))

    pos = rng.randint(0, 64)
    word = 0 if rng.random() < 0.5 else rng.getrandbits(32)
    if shape == "topup":
        count = rng.randint(0, 7)
    elif shape == "deep_miss":
        count = 9                             # above the top-up gate, below the walk length:
                                              # one refill fires inside the long spine walk
    else:
        count = rng.choice([rng.randint(0, 7), rng.randint(1, 31)])
    struct.pack_into("<3I", mem.acc, 0, mem.stream_addr + pos, word, count)
    return 2 if shape is None and rng.random() < 0.4 else 1


def want_tuple(mem: FlatMem, eaxs):
    return (bytes(mem.obj), bytes(mem.arena), bytes(mem.acc), bytes(mem.stream), eaxs)


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and the model; returns the first difference or None."""
    rng = random.Random(seed)
    for number in range(count):
        a = FlatMem(0, 0, 0, 0, 0)
        a.obj_addr, a.arena_addr = rig.obj_addr, rig.arena_addr
        a.pblk_addr, a.acc_addr, a.stream_addr = rig.pblk_addr, rig.acc_addr, rig.stream_addr
        shape = SHAPE_FOR_MUTATION.get(mutation) if number == 0 else None
        calls = make_case(rng, a, shape=shape)
        b = a.clone()
        model = Model(mutation)
        try:
            eaxs_m = []
            for _ in range(calls):
                eaxs_m.append(model.run(a))
            rig.load(b)
            got = rig.execute(calls)
        except Exception as err:  # noqa: BLE001 - a crash under the mutant is caught too
            print(f"  (case {number}: model or game errored: {type(err).__name__})")
            return f"case {number}: {type(err).__name__}"
        want = want_tuple(a, eaxs_m)
        if got != want:
            detail = ""
            for i, name in enumerate(("obj", "arena", "acc", "stream", "eaxs")):
                if got[i] != want[i]:
                    detail = f"{name}"
                    break
            return f"case {number}: mismatch in {detail} on call count {calls}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=250)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases against {len(MUTATIONS)} planted mutants"
          + ("" if args.mutation_check else " (run with --mutation-check to sweep)"))
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()