# SPDX-License-Identifier: GPL-3.0-or-later
"""Tear down a hash-table sub-object on local game.exe 1.14d, against a model.

Run: uv run python stpl_table_teardown.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: FUN_0060fd90

One case builds an object (ECX) whose link header at +4 is in the state FUN_0060e820
leaves behind, then calls FUN_0060fd90 once on game.exe and on the model and compares
the object bytes, the recorded dependency events and the return value.
`--mutation-check` plants defects in the model and requires each to be caught. Checks
game.exe only: the sole caller is FUN_00610aa0, the destructor names.tsv maps into
stpl_hash_delete's chain, which has no d2d counterpart yet.

The body runs natively apart from three recording stand-ins: FUN_0060eb70 with flag 1
(the stpl_bucket_drain walker, claimed by stpl_bucket_drain.py), FUN_0060f610(obj+0x14)
(bucket-array free, claimed by h_hasharrays.py) and FUN_0060e820(obj+4) (unlink-all,
claimed by h_lists.py). What executes in game code is the descriptor store of 0x6e62b4
into [obj], the SEH registration and its unwinding around those calls, and the final
splice: it reads the link word at obj+8, resolves it through the complement-aware
arithmetic at 0x60fde9..0x60fdf9 when that word is non-null, repairs the neighbour slot
and then zeroes both header words. The return value is the address of the header's
first link word (obj+8): EAX is loaded there at 0x60fde4, before the null test, so the
null-link shape returns it too and only skips the splice and the clears.

The positive-word branch of the splice needs a multi-link header that only real drain
code produces; the harness plants the two end states it can build by hand — an empty
terminator and an already-cleared header — so both branches plus the return quirk are
covered without inventing layout the game never shows here.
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
FUNC = 0x60FD90
DRAIN = 0x60EB70            # stpl_bucket_drain; claimed by its own oracle
BUCKETS_FREE = 0x60F610     # bucket-array free; claimed by h_hasharrays.py
UNLINK_ALL = 0x60E820       # unlink-all; claimed by h_lists.py
DESCRIPTOR = 0x6E62B4       # the constant written into [obj]
STANDIN_EAX = 0             # what the unlink-all stand-in leaves in EAX


def u32(x):
    return x & M32


def s32(x):
    return struct.unpack("<i", struct.pack("<I", x))[0]


class Model:
    """FUN_0060fd90 on one object mirror; each block matches the disassembly."""

    def __init__(self, mutation=None):
        self.mutation = mutation
        self.events = []

    def run(self, mem: bytearray, obj: int):
        """mem is a 0x60-byte mirror mapped at obj; reads/writes go through it."""
        m = self.mutation

        def rd(addr):
            return struct.unpack_from("<I", mem, addr - obj)[0]

        def wr(addr, val):
            struct.pack_into("<I", mem, addr - obj, u32(val))

        # 0x60fdb9..0x60fdc8: descriptor store, then the flag-1 bucket drain
        if m != "descriptor_store_skipped":
            wr(obj, DESCRIPTOR)
        self.events.append(("drain", u32(obj), 0 if m == "drain_flag_wrong" else 1))

        # 0x60fdcd..0x60fdda: free the bucket array, then drain the sub-object list
        bfree = obj if m == "buckets_free_arg_off" else u32(obj + 0x14)
        self.events.append(("buckets_free", bfree))
        ulink = obj if m == "unlink_all_arg_off" else u32(obj + 4)
        self.events.append(("unlink_all", ulink))

        # 0x60fddf..0x60fe0b: one splice over the header's first link word, then both cleared
        slot = u32(obj + 8)
        link = rd(slot)
        if link == 0 and m != "null_link_spliced":   # JZ at 0x60fde7: a null link skips it all
            return slot                  # 0x60fde4 loads EAX with the header address first

        prev = rd(u32(slot + 4))
        if s32(prev) < 0:                       # 0x60fde9..0x60fdf0: ~prev resolves the slot
            target = u32(~u32(prev))
        else:                                   # positive links travel through a stored offset
            shift = rd(u32(u32(link + 4)))      # only real multi-link drains reach here
            target = u32(u32(prev + u32(slot - shift)))
        wr(target, link)                                # 0x60fdfb: the resolved slot takes it
        w0 = rd(slot)                                   # 0x60fefd..0x60fe02: neighbour repair
        w1 = rd(u32(slot + 4))
        wr(u32(u32(w0 + 4)), w1)
        if m != "splice_no_clears":                    # 0x60fe05..0x60fe0b: both words cleared
            wr(slot, 0)
            wr(u32(slot + 4), 0)
        return slot                       # EAX still holds the header's first link word


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.sp_base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.obj_addr = self.machine.alloc(0x60)

        def drain(current):
            """Record the flag-1 bucket drain; stpl_bucket_drain.py claims that walker."""
            self.log.append(("drain", current.mu.reg_read(UC_X86_REG_ECX), current.arg(0)))
            return 0
        self.machine.hook(DRAIN, drain, 1)

        def buckets_free(current):
            """Record the bucket-array free; h_hasharrays.py claims FUN_0060f610."""
            self.log.append(("buckets_free", current.mu.reg_read(UC_X86_REG_ECX)))
            return 0
        self.machine.hook(BUCKETS_FREE, buckets_free, 0)

        def unlink_all(current):
            """Record the sub-object drain; h_lists.py claims FUN_0060e820."""
            self.log.append(("unlink_all", current.mu.reg_read(UC_X86_REG_ECX)))
            return STANDIN_EAX
        self.machine.hook(UNLINK_ALL, unlink_all, 0)

    def load(self, mem: bytearray):
        self.machine.mu.mem_write(self.obj_addr, bytes(mem))

    def execute(self):
        eax = self.machine.call(FUNC, ecx=self.obj_addr, limit=100_000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("FUN_0060fd90 did not return within the budget")
        esp = self.machine.mu.reg_read(UC_X86_REG_ESP)
        # Emu.call lays RET_MAGIC at a fixed sp, so a plain RET leaves ESP back there;
        # any drift means the frame or an argument cleanup did not balance.
        if esp != self.sp_base:
            raise SystemExit(f"stack ended at {esp:#x}, expected {self.sp_base:#x}")
        return eax


MUTATIONS = [
    "descriptor_store_skipped",      # [obj] keeps its incoming word
    "drain_flag_wrong",              # the bucket drain is recorded with flag 0
    "buckets_free_arg_off",          # the free gets obj instead of obj+0x14
    "unlink_all_arg_off",            # unlink-all gets obj instead of obj+4
    "splice_no_clears",              # the splice runs but leaves both header words
    "null_link_spliced",             # a null link word still enters the splice algebra
]

# The two well-formed header states the game shows here (see the module docstring).
SHAPES = ("linked_empty", "cleared")

# Shapes the sweep forces on case 0: each puts one path in front of its mutant. Random
# cases keep covering the rest. Only two well-formed header states exist here, so every
# shape starts from one of them.
SHAPE_FOR_MUTATION = {
    "descriptor_store_skipped": "linked_empty",
    "drain_flag_wrong": "linked_empty",
    "buckets_free_arg_off": "linked_empty",
    "unlink_all_arg_off": "linked_empty",
    "splice_no_clears": "linked_empty",
    "null_link_spliced": "cleared",
}


def make_case(rng, mem: bytearray, shape=None):
    """Preset noise and one descriptor-looking word; the header words need the object's
    address, so compare() writes them right after this call."""
    if shape is None:
        shape = rng.choice(SHAPES)
    for i in range(len(mem)):
        mem[i] = rng.getrandbits(8)                # noise so a missed store shows up
    struct.pack_into("<I", mem, 0x14, 0x1234)      # a bucket-array descriptor-looking word
    return shape


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and the model; returns the first difference or None."""
    rng = random.Random(seed)
    obj = rig.obj_addr
    for number in range(count):
        mem = bytearray(0x60)
        shape = SHAPE_FOR_MUTATION.get(mutation) if number == 0 else None
        if shape is None and number < len(SHAPES):
            shape = SHAPES[number]             # the opening cases walk every documented shape
        shape = make_case(rng, mem, shape=shape)
        if shape == "cleared":                 # a header FUN_0060e820's tail left empty
            struct.pack_into("<I", mem, 8, 0)
            struct.pack_into("<I", mem, 0xC, 0)
        else:                                  # self-referencing empty terminator
            struct.pack_into("<I", mem, 8, u32(obj + 8))
            struct.pack_into("<I", mem, 0xC, u32(u32(obj + 8) ^ M32))
        model = Model(mutation)
        raw = bytearray(mem)                   # the image the emulator must start from
        model_mem = bytearray(mem)             # the model mutates its own mirror only
        rig.log.clear()
        try:
            eax_m = model.run(model_mem, obj)
            want_events = list(model.events)
        except Exception as err:  # noqa: BLE001 - a crash under the mutant is caught too
            print(f"  (case {number}: model errored: {type(err).__name__})")
            return f"case {number}: model {type(err).__name__}"
        rig.load(raw)
        try:
            eax = rig.execute()
        except Exception as err:  # noqa: BLE001 - game-side faults count as a difference too
            print(f"  (case {number}: game errored: {type(err).__name__})")
            return f"case {number}: game {type(err).__name__}"
        want = (bytes(model_mem), want_events, [eax_m])
        got = (bytes(rig.machine.read(obj, 0x60)), list(rig.log), [eax])
        if got != want:
            detail = ""
            for i, name in enumerate(("obj", "events", "eax")):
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