# SPDX-License-Identifier: GPL-3.0-or-later
"""Drain a hash-table bucket array on local game.exe 1.14d, against a model.

Run: uv run python stpl_bucket_drain.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: FUN_0060eb70

One case builds a table object (ECX) with a vtable pointer at +0, a bucket
array of 12-byte records at +0x1c and a record count at +0x18, then calls
FUN_0060eb70 once with one stack word = the mode flag, on game.exe and on the
model, and compares the object, the bucket array, the node pool, the vtable,
the recorded dependency events and the return value. `--mutation-check` plants
defects in the model and requires each to be caught. Checks game.exe only: the
three callers (FUN_0060fd90, FUN_00610aa0, FUN_00610020) sit in unnamed
destructor wrappers, so no d2d counterpart can be claimed yet.

The walker mirrors the disassembly line by line: it zeroes +0x10, calls
FUN_0060e820(obj+4) through a recording stand-in (h_lists.py verified that
helper separately), then walks the buckets while a local counter stays below
the count. A record whose signed +8 word is not positive runs in place: mode 0
invokes the first vtable entry with ECX = obj and the record's +8 word as the
stack argument — the stand-in unlinks its own bucket header, the same deleting
callback ignorelist_remaining.py uses for FUN_0060ee60 — while any other mode
splices the entry at P+c out of its chain with the complement-aware link
arithmetic below. The empty-table path returns whatever FUN_0060e820 left in
EAX; the stand-in pins that to 0 so both sides agree. Coverage follows the
verified shape of ignorelist_remaining.py: one node per populated bucket, its
links at node+0/node+4 and the record's link slots pointing at it. The mode-0
walk only converges because the callback empties its own header; a callback
that leaves the record positive would keep re-invoking it, exactly as written.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
FUNC = 0x60EB70
UNLINK_ALL = 0x60E820          # the sub-object drain at obj+4; h_lists.py verifies it apart
REC_SIZE = 12                  # the bucket record stride the walker advances by
NODE_SIZE = 16                 # one synthetic node per populated bucket
OBJ_SIZE = 0x60
BKT_SIZE = REC_SIZE * 8 + 64   # slack so an over-run read stays inside the mapped region
NODE_POOL = NODE_SIZE * 8


def u32(x):
    return x & M32


def s32(x):
    return struct.unpack("<i", struct.pack("<I", x))[0]


class FlatMem:
    """Mirrors of one case at their real addresses; reads route by region."""

    def __init__(self, addrs):
        self.obj = bytearray(OBJ_SIZE)
        self.buckets = bytearray(BKT_SIZE)
        self.nodes = bytearray(NODE_POOL)
        self.vtbl = bytearray(8)
        self.addrs = addrs                       # name -> (addr, size)

    def _region(self, addr):
        for name, (base, size) in self.addrs.items():
            if base <= addr < base + size:
                return name, addr - base
        raise KeyError(f"address {addr:#x} outside the case layout")

    def rd32(self, addr):
        name, off = self._region(addr)
        return struct.unpack_from("<I", getattr(self, name), off)[0]

    def wr32(self, addr, val):
        name, off = self._region(addr)
        struct.pack_into("<I", getattr(self, name), off, u32(val))

    def clone(self):
        c = FlatMem.__new__(FlatMem)
        for name in ("obj", "buckets", "nodes", "vtbl"):
            setattr(c, name, bytearray(getattr(self, name)))
        c.addrs = self.addrs
        return c


class Model:
    """FUN_0060eb70 on a FlatMem; each block below matches the disassembly."""

    def __init__(self, mutation=None, node_map=None, flag=1):
        self.mutation = mutation
        self.node_map = node_map or {}
        self.flag = flag
        self.events = []

    def run(self, mem: FlatMem):
        m = self.mutation
        obj = mem.addrs["obj"][0]
        bkt = mem.addrs["buckets"][0]

        # 0x60eb76..0x60eb80: zero the live-record word, then drain the sub-object at +4
        if m != "zero_store_skipped":
            mem.wr32(obj + 0x10, 0)
        arg = obj if m == "e820_arg_off" else u32(obj + 4)
        self.events.append(("e820", arg))

        n = mem.rd32(obj + 0x18)
        if n == 0:                       # JBE epilogue: the stand-in's EAX rides out as 0
            return 0

        local, k, dispatches = 0, 0, 0
        while True:
            dispatches += 1
            if dispatches > n + 4:   # a walk only needs two passes per record; anything longer is stuck
                raise SystemExit("model made no progress")
            rec = u32(bkt + k)
            c = s32(mem.rd32(rec + 8))   # 0x60eb93: the record's second link slot
            if c <= 0:                   # 0x60eb9b..0x60ebf3: count the pass, advance a record
                local += 1
                k += 8 if m == "advance_by_8" else REC_SIZE
                if local < (n + 1 if m == "bound_le" else n):
                    continue
                break
            use_cb = (self.flag == 0) != (m == "flag_swapped")
            if use_cb:                   # 0x60ebd9..0x60ebe2: virtual slot with the record word
                node = u32(c)
                arg = s32(mem.rd32(rec + 4)) if m == "cb_stack_arg_r4" else c
                self.events.append(("cb", obj, arg))
                bucket = self.node_map.get(node)
                if bucket is not None:   # the deleting stand-in empties its own header
                    mem.wr32(bucket + 4, u32(bucket + 4))
                    mem.wr32(bucket + 8, u32(u32(bucket + 4) ^ M32))
            else:                        # 0x60eba3..0x60ebd7: splice the entry out in place
                p = u32(mem.rd32(rec))
                q = u32(p + c)
                s = mem.rd32(q)
                if s != 0:
                    w1 = mem.rd32(u32(q + 4))
                    if s32(w1) < 0:
                        t = u32(w1 ^ M32)          # ~next: the complemented terminator form
                    else:
                        t = u32(u32(w1 + u32(q - mem.rd32(u32(s + 4)))))
                    if m != "terminator_write_skipped":
                        mem.wr32(t, s)             # the resolved next slot takes the entry's word
                    w0 = mem.rd32(q)
                    mem.wr32(u32(w0 + 4), mem.rd32(u32(q + 4)))   # closes the walk on record +8
                    if m != "node_links_not_cleared":
                        mem.wr32(q, 0)
                        mem.wr32(u32(q + 4), 0)

        return local


def make_case(rng, mem: FlatMem, shape=None):
    """Fill the mirrors with one well-formed case; returns (flag, node_map)."""
    bkt_a = mem.addrs["buckets"][0]
    vtbl_a = mem.addrs["vtbl"][0]
    node_a = mem.addrs["nodes"][0]

    if shape in ("all_empty", "split_f0", "three_mixed", "poponly_f1"):
        n_buckets = {"all_empty": 3, "split_f0": 2, "three_mixed": 3, "poponly_f1": 2}[shape]
    else:
        n_buckets = rng.randint(0, 3)

    node_map = {}
    for i in range(n_buckets):
        rec = u32(bkt_a + i * REC_SIZE)
        if shape == "all_empty" or shape == "split_f0" or shape == "poponly_f1":
            populated = shape in ("split_f0", "poponly_f1")
        elif shape == "three_mixed":
            populated = i % 2 == 0
        else:
            populated = rng.random() < 0.5
        mem.wr32(rec, 0)                   # P at +0 stays zero in the verified shape
        if populated:
            node = u32(node_a + (i % 8) * NODE_SIZE)
            mem.wr32(rec + 4, node)
            mem.wr32(rec + 8, node)
            mem.wr32(node, u32(rec + 4))             # the node points back at its header slot
            mem.wr32(u32(node + 4), u32(u32(rec + 4) ^ M32))
            if shape == "split_f0":
                mem.wr32(rec + 4, u32(rec ^ 0x11))   # only the callback's argument source differs
            node_map[node] = rec
        else:
            mem.wr32(rec + 4, u32(rec + 4))
            mem.wr32(rec + 8, u32(u32(rec + 4) ^ M32))

    struct.pack_into("<I", mem.obj, 0x00, vtbl_a)       # the vtable pointer mode 0 reads
    struct.pack_into("<I", mem.obj, 0x10, rng.getrandbits(32) or 0x5A5A)
    struct.pack_into("<I", mem.obj, 0x18, n_buckets)
    struct.pack_into("<I", mem.obj, 0x1C, bkt_a)

    flag = {"poponly_f1": 1, "split_f0": 0}.get(shape, rng.choice([0, 1]))
    return flag, node_map


MUTATIONS = [
    "zero_store_skipped",      # the +0x10 word keeps its incoming value
    "e820_arg_off",            # the sub-object drain gets obj instead of obj+4
    "flag_swapped",            # mode 0 unlinks and any other mode calls the vtable
    "advance_by_8",            # the record pointer moves by 8 bytes per pass
    "bound_le",                # the walk runs one extra counted pass past the count
    "terminator_write_skipped",  # the splice leaves the resolved slot untouched
    "node_links_not_cleared",  # an unlinked entry keeps its own two link words
    "cb_stack_arg_r4",         # the callback's stack argument comes from the record's +4 slot
]

# Shapes a mutation sweep can force on the first case of every run: each shape puts one
# function path in front of the mutant that would otherwise need luck to reach, so the
# single-case check stays meaningful. Random cases keep covering everything else.
SHAPE_FOR_MUTATION = {
    "zero_store_skipped": "poponly_f1",
    "e820_arg_off": "all_empty",
    "flag_swapped": "poponly_f1",
    "advance_by_8": "three_mixed",
    "bound_le": "all_empty",
    "terminator_write_skipped": "poponly_f1",
    "node_links_not_cleared": "poponly_f1",
    "cb_stack_arg_r4": "split_f0",
}


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.node_map = {}
        self.sp_base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.obj_addr = self.machine.alloc(OBJ_SIZE + 0x20)
        self.bkt_addr = self.machine.alloc(BKT_SIZE)
        self.node_addr = self.machine.alloc(NODE_POOL)
        self.vtbl_addr = self.machine.alloc(8)
        self.sent_addr = self.machine.alloc(16)
        self.machine.mu.mem_write(self.sent_addr, b"\x90" * 16)

        def unlink_all(current):
            """Record the sub-object drain boundary; h_lists.py verifies that function."""
            self.log.append(("e820", current.mu.reg_read(UC_X86_REG_ECX)))
            return 0
        self.machine.hook(UNLINK_ALL, unlink_all, 0)

        def sentinel(current):
            """Record the virtual call and empty the caller's own bucket header."""
            node = current.arg(0)
            self.log.append(("cb", current.mu.reg_read(UC_X86_REG_ECX), node))
            bucket = self.node_map.get(node)
            if bucket is not None:
                self.machine.w32(bucket + 4, u32(bucket + 4))
                self.machine.w32(bucket + 8, u32(u32(bucket + 4) ^ M32))
            return 0
        self.machine.hook(self.sent_addr, sentinel, 1)

    def load(self, mem: FlatMem):
        machine = self.machine
        machine.mu.mem_write(self.obj_addr, bytes(mem.obj))
        machine.mu.mem_write(self.bkt_addr, bytes(mem.buckets))
        machine.mu.mem_write(self.node_addr, bytes(mem.nodes))
        machine.w32(self.vtbl_addr, self.sent_addr)
        mem.vtbl[0:4] = struct.pack("<I", self.sent_addr)

    def execute(self, flag):
        eax = self.machine.call(FUNC, flag, ecx=self.obj_addr, limit=200_000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("FUN_0060eb70 did not return within the budget")
        esp = self.machine.mu.reg_read(UC_X86_REG_ESP)
        # Emu.call lays the stack word below RET_MAGIC at a fixed sp, so a clean RET 4
        # leaves ESP back exactly there; anything else broke the frame or the cleanup.
        if esp != self.sp_base:
            raise SystemExit(f"stack ended at {esp:#x}, expected {self.sp_base:#x}")
        return eax

    def snapshot_game(self):
        machine = self.machine
        return (bytes(machine.read(self.obj_addr, OBJ_SIZE)),
                bytes(machine.read(self.bkt_addr, BKT_SIZE)),
                bytes(machine.read(self.node_addr, NODE_POOL)),
                bytes(machine.read(self.vtbl_addr, 8)))


def snapshot(mem: FlatMem):
    return (bytes(mem.obj), bytes(mem.buckets), bytes(mem.nodes), bytes(mem.vtbl))


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and the model; returns the first difference or None."""
    rng = random.Random(seed)
    addrs = {"obj": (rig.obj_addr, OBJ_SIZE), "buckets": (rig.bkt_addr, BKT_SIZE),
             "nodes": (rig.node_addr, NODE_POOL), "vtbl": (rig.vtbl_addr, 8)}
    for number in range(count):
        a = FlatMem(addrs)
        shape = SHAPE_FOR_MUTATION.get(mutation) if number == 0 else None
        flag, node_map = make_case(rng, a, shape=shape)
        struct.pack_into("<I", a.vtbl, 0, rig.sent_addr)   # both sides see the same sentinel
        b = a.clone()
        model = Model(mutation, node_map=node_map, flag=flag)
        rig.log.clear()
        rig.node_map = dict(node_map)
        try:
            eax_m = model.run(a)
            want_events = list(model.events)
        except (Exception, SystemExit) as err:  # noqa: BLE001 - the stuck-loop guard counts too
            print(f"  (case {number}: model errored: {type(err).__name__})")
            return f"case {number}: model {type(err).__name__}"
        rig.load(b)
        try:
            eax = rig.execute(flag)
        except Exception as err:  # noqa: BLE001 - game-side faults count as a difference too
            print(f"  (case {number}: game errored: {type(err).__name__})")
            return f"case {number}: game {type(err).__name__}"
        want = snapshot(a) + (want_events, [eax_m])
        got = rig.snapshot_game() + (list(rig.log), [eax])
        if got != want:
            detail = ""
            for i, name in enumerate(("obj", "buckets", "nodes", "vtbl", "events", "eax")):
                if got[i] != want[i]:
                    detail = name
                    break
            return f"case {number}: mismatch in {detail}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--count", type=int, default=48)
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
            caught = compare(rig, args.seed, args.count, mutation=mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()