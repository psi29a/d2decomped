# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00450580 (sgamedata_chunk_drain), the chunk-list drain.

    cd tools/emu && .venv/bin/python sgamedata_chunk_drain.py --exe <game.exe> --mutation-check

# gaps-runs: 00450580

ECX a TSHashTableReuse<SGAMEDATA> chunk-list head (net-join.md "The chunk list
and its drain"). While the word at +8 is positive it is a chunk: the chunk's
own link pair at +0x10 unlinks (a negative second word targeting ~it, else a
position relative to the pair), which pops the next chunk into +8; each of its
+4 records (0x1df4 bytes each, array at +8) has its +0xc and +4 link pairs
unlinked the same way; the record array then the chunk go to SMemFree under
tags 0x70f56c and 0x70f5f4. The last unlink restores +8 to the empty sentinel
(~the anchor at +4). Built through the real constructor FUN_00451100 and the
real chunk maker FUN_00450fa0 with SMemAlloc/SMemFree hooked, then drained;
records are planted by the case. The callers are FUN_00450690, FUN_00450760
and FUN_004510b0. Checked against game.exe only; d2d has no such table.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UcError
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "chunk_free_order_reversed",
    "record_free_skipped",
    "record_free_tag_wrong",
    "chunk_free_tag_wrong",
    "head_not_restored",
    "link_target_not_complemented",
    "record_first_pair_skipped",
    "chunk_link_fields_kept",
    "record_links_not_cleared",
    "header_overwrite_missed",
    "record_stride_wrong",
    "array_free_pointer_wrong",
)

FUNC = 0x450580                 # thiscall, ECX the list head; plain RET
NAME = "sgamedata_chunk_drain"
CTOR = 0x451100                 # TSHashTableReuse constructor for a zeroed buffer
MAKE_CHUNK = 0x450FA0           # (mode, extra, flags): one chunk into the head list
ALLOC = 0x413020                # storm_mem_alloc(size, file, line, flags)
FREE = 0x412650                 # SMemFree(ptr, file, line, flags); RET 0x10
TAG_RECORDS = 0x70F56C          # ".?AUSGAMEDATA@@"'s address: the record array's tag
TAG_CHUNK = 0x70F5F4            # the TSHashObjectChunk tag's address
RECORD_SIZE = 0x1DF4            # one SGAMEDATA record's bytes
HEAD_LINK_OFF = 0x38            # the chunk list lives at table + this
MAX_ITERS = 64                  # a drain past this has lost termination


def base():
    """The stack top machine.call starts at; the plain RET restores it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class SeedMiss(Exception):
    """The model touched a word it was never shown: an unfaithful bend."""


def m32(value):
    """A value as the 32-bit unsigned word game.exe would hold."""
    return value & 0xFFFFFFFF


class Case:
    """One run: how many chunks and which of their records carry links."""

    def __init__(self, n_chunks=1, record_counts=(0,), plant_links=True,
                 stride_bait=False):
        self.n_chunks = n_chunks
        self.record_counts = (list(record_counts) + [0] * n_chunks)[:n_chunks]
        self.plant_links = plant_links
        self.stride_bait = stride_bait
        self.link_targets = []
        self.bait_records = []

    def build(self, machine, rig):
        """The real constructor and chunk maker, then the planted record arrays."""
        self.table = machine.alloc(0x80)
        machine.mu.mem_write(self.table, b"\0" * 0x80)
        machine.call(CTOR, ecx=self.table, limit=400000)
        self.head = self.table + HEAD_LINK_OFF
        self.chunks = []
        for _ in range(self.n_chunks):
            chunk = machine.call(MAKE_CHUNK, 1, 0x100, 0, ecx=self.head, limit=400000)
            self.chunks.append(chunk)
        self.records = []
        for index, count in enumerate(self.record_counts):
            chunk = self.chunks[index]
            if count == 0:
                machine.w32(chunk + 4, 0)
                machine.w32(chunk + 8, 0)
                continue
            array = machine.alloc(count * RECORD_SIZE)
            machine.mu.mem_write(array, b"\0" * (count * RECORD_SIZE))
            machine.w32(chunk + 4, count)
            machine.w32(chunk + 8, array)
            records = [array + i * RECORD_SIZE for i in range(count)]
            self.records.append(records)
            if self.plant_links and count > 1:
                record = records[1]                  # the second record carries links
                for pair_off, cell_off in ((4, 8), (0xC, 0x10)):
                    scratch = machine.alloc(8)       # the pair's pointer: a block header
                    target_cell = machine.alloc(8)   # where ~s sends the pointer
                    machine.mu.mem_write(scratch, b"\0" * 8)
                    machine.mu.mem_write(target_cell, b"\0" * 8)
                    machine.w32(record + pair_off, scratch)
                    machine.w32(record + cell_off, m32(~target_cell))
                    machine.w32(scratch + 4, m32(target_cell ^ 0x5A5A5A5A))
                    self.link_targets.append(m32(target_cell))
        if self.stride_bait:
            record = self.records[0][1]
            scratch = machine.alloc(8)
            machine.mu.mem_write(scratch, b"\0" * 8)
            machine.w32(scratch + 4, 4)
            machine.w32(record + 4, 0)
            machine.w32(record + 8, scratch)
            machine.w32(record + 0xC, 0)
            machine.w32(record + 0x10, 0)
            self.bait_records.append(scratch)


class Rig:
    """The allocator serves blocks; every SMemFree call is recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.recording = False
        machine.hook(ALLOC, self.on_alloc, 4)
        machine.hook(FREE, self.on_free, 4)

    def on_alloc(self, machine):
        block = machine.alloc(machine.arg(0) + 0x40)
        machine.mu.mem_write(block, b"\0" * (machine.arg(0) + 0x40))
        return block

    def on_free(self, machine):
        if self.recording:
            self.events.append(("free", machine.arg(0), machine.arg(1)))
        return 1


def seed_words(machine, case):
    """Every word the model may read or write, read back from the real build."""
    seeds = {}
    for address in (case.head + 4, case.head + 8):
        seeds[address] = machine.r32(address)
    for chunk in case.chunks:
        for offset in (4, 8, 0x10, 0x14):
            seeds[chunk + offset] = machine.r32(chunk + offset)
        link = machine.r32(chunk + 0x10)
        if link:
            seeds[link] = machine.r32(link)
            seeds[link + 4] = machine.r32(link + 4)
    for records in case.records:
        for record in records:
            for offset in (4, 8, 0xC, 0x10):
                seeds[record + offset] = machine.r32(record + offset)
            for base_off in (4, 0xC):
                scratch = machine.r32(record + base_off)
                if scratch:
                    seeds[scratch] = machine.r32(scratch)
                    seeds[scratch + 4] = machine.r32(scratch + 4)
    for target in case.link_targets:
        seeds[target] = machine.r32(target)
    for record in case.bait_records:
        seeds[record] = machine.r32(record)
        for offset in (4, 8, 0xC, 0x10):
            seeds[record + offset] = machine.r32(record + offset)
    return seeds


class Model:
    """The unlink algebra over the seeded words; one expectation bends per claim."""

    def __init__(self, seeds, mutation=None):
        self.mem = dict(seeds)
        self.writes = {}
        self.events = []
        self.mutation = mutation

    def read(self, address):
        if address not in self.mem:
            raise SeedMiss(f"the model read {address:#x} it was never shown")
        return self.mem[address]

    def store(self, address, value):
        self.mem[address] = m32(value)
        self.writes.setdefault(address, []).append(m32(value))

    def unlink(self, pair_at):
        pointer = self.read(pair_at)
        if pointer == 0:
            return
        size_word = self.read(pair_at + 4)
        if m32(size_word) >> 31:
            target = size_word if self.mutation == "link_target_not_complemented" \
                else m32(~size_word)
        else:
            target = m32(pair_at + (size_word - self.read(pointer + 4)))
        self.store(target, pointer)
        if self.mutation != "header_overwrite_missed":
            self.store(pointer + 4, size_word)
        keep = False
        if self.mutation == "chunk_link_fields_kept" and pair_at not in self.record_pairs:
            keep = True
        if self.mutation == "record_links_not_cleared" and pair_at in self.record_pairs:
            keep = True
        if not keep:
            self.store(pair_at, 0)
            self.store(pair_at + 4, 0)

    def drain(self):
        chunks = []
        for _ in range(MAX_ITERS):
            head_value = m32(self.read(self.head_address))
            signed = head_value - 0x100000000 if head_value >> 31 else head_value
            if signed <= 0:                        # the jle at 0x45059a: signed stop
                break
            chunk = head_value
            chunks.append(chunk)
            self.record_pairs = set()
            self.unlink(chunk + 0x10)
            count = self.read(chunk + 4)
            array = self.read(chunk + 8)
            if count == 0:                         # the jbe at 0x4505cb: no records
                index, done = 0, True
            else:
                index, done = 0, False
            while not done:
                stride = 0x1DF8 if self.mutation == "record_stride_wrong" else RECORD_SIZE
                record = m32(array + index * stride)
                if self.mutation != "record_first_pair_skipped":
                    self.record_pairs.add(record + 4)
                    self.unlink(record + 4)
                self.record_pairs.add(record + 0xC)
                self.unlink(record + 0xC)
                index += 1
                if not index < count:
                    done = True
            free_array = array != 0 and self.mutation != "record_free_skipped"
            if free_array:
                tag = TAG_CHUNK if self.mutation == "record_free_tag_wrong" else TAG_RECORDS
                pointer = chunk if self.mutation == "array_free_pointer_wrong" else array
                self.events.append(("free", m32(pointer), m32(tag)))
            tag = TAG_RECORDS if self.mutation == "chunk_free_tag_wrong" else TAG_CHUNK
            self.events.append(("free", chunk, m32(tag)))
        if self.mutation == "head_not_restored" and chunks:
            self.store(self.head_address, chunks[-1])   # the bent model keeps the chunk
        if self.mutation == "chunk_free_order_reversed":
            chunk_events = [e for e in self.events if e[2] == m32(TAG_CHUNK)]
            positions = [i for i, e in enumerate(self.events) if e[2] == m32(TAG_CHUNK)]
            for position, event in zip(positions, reversed(chunk_events)):
                self.events[position] = event
        return self

    head_address = None


def plan(machine, case, mutation=None):
    """Run the model over the seeded words; returns (events, final word checks).

    Every seeded word and every word the model wrote is checked after the real
    run, so a skipped unlink or a kept field shows up as a stale expectation.
    """
    seeds = seed_words(machine, case)
    model = Model(seeds, mutation)
    model.head_address = case.head + 8
    model.drain()
    checks = sorted((address, value)
                    for address, value in ((a, model.mem[a])
                                           for a in set(seeds) | set(model.writes)))
    return model.events, checks


def show(events):
    def word(value):
        if isinstance(value, str):
            return value
        return f"{value & 0xFFFFFFFF:#x}"
    return "[" + ", ".join("(" + ", ".join([event[0]] + [word(v) for v in event[1:]]) + ")"
                           for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    rig.recording = False
    case.build(machine, rig)
    want_events, want_checks = plan(machine, case, claim)
    rig.events.clear()
    rig.recording = True
    machine.call(FUNC, ecx=case.head, limit=400000)
    mu = machine.mu
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the frees were {show(rig.events)}, the model wants {show(want_events)}")
    for address, value in want_checks:
        try:
            seen = machine.r32(address)
        except UcError:                   # a bent model can ask for unmapped ground
            seen = None
        if seen != value:
            diffs.append(f"[{address:#x}] holds "
                         f"{seen if seen is None else hex(seen)}, the model wants {value:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != base():
        diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(n_chunks=0),                                  # the empty list frees nothing
        Case(n_chunks=1, record_counts=(0,)),              # one bare chunk
        Case(n_chunks=2, record_counts=(2, 0)),            # records with links in between
        Case(n_chunks=3, record_counts=(0, 0, 0)),         # three chunks, LIFO order
        Case(n_chunks=1, record_counts=(2,), stride_bait=True),  # wrong-stride bait
    ]


def random_cases(rng, count):
    """Chunk counts and record layouts of their own."""
    cases = []
    for _ in range(count):
        n_chunks = rng.randint(0, 4)
        counts = [rng.choice([0, 1, 2, 3]) for _ in range(n_chunks)]
        cases.append(Case(n_chunks=n_chunks, record_counts=counts,
                          plant_links=rng.random() < 0.7))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return f"{case.n_chunks} chunks, records {case.record_counts}, links {case.plant_links}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError, SeedMiss) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            incomplete = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as exc:
                    caught = f"case {index}: {exc}"
                    break
                except (RuntimeError, SeedMiss) as exc:
                    if incomplete is None:
                        incomplete = f"case {index}: {exc}"
            if caught is None:
                if incomplete is not None:
                    raise SystemExit(f"INCOMPLETE FUN_{FUNC:08x}.{claim}: {incomplete}")
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()