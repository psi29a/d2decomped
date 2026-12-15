# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's window-message queue player (FUN_004519c0), the loop
net-join.md describes as the only caller of message_record_dispatch (FUN_00451880).

Run: cd tools/emu && .venv/bin/python message_record_play.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004519c0

FUN_004519c0 (void, no arguments): with DAT_007a2788 set and PTR_DAT_0070f7a0
pointing at a chunk, it reads the frame clock from FUN_0044da90; once that clock
reaches DAT_007a2774 (signed) it clears DAT_007a2788 and stops. Otherwise it
walks the chunk's records in order, dispatching each one whose stamp is due
(`message_record_dispatch` on &entries[idx]) while the stamp stays <= the clock,
advancing the chunk's index at +0x1f44 each time and stopping at the first record
that is not due. A chunk holds 500 records of 0x10 bytes (the stamp at +0); its
index sits at +0x1f44, its end index at +0x1f40 and the next chunk at +0x1f48.
When the index reaches 500 with a next chunk present it points PTR_DAT_0070f7a0 at
that chunk and carries on from there. The clock and the dispatch are hooked, so
the renderer's window handlers stay unrun and no MPQs are read.

    004519e2  CMP EDI,[0x7a2774] ; JL continue      ; stop when clock >= limit
    00451a3c  ADD ECX,EAX        ; &entries[idx] (idx * 16)
    00451a3e  CMP [ECX],EDI      ; stamp vs clock, JG stops the loop
    00451a4c  ADD [Q+0x1f44],1   ; advance the chunk index
    00451a75  MOV [0x70f7a0],EAX ; Q = next when idx reaches 500
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

FUNC = 0x4519C0
NAME = "message_record_play"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CLOCK_FN = 0x44DA90
DISPATCH = 0x451880
GATE = 0x7A2788
LIMIT = 0x7A2774
QUEUE = 0x70F7A0
IDX_OFF, NEXT_OFF, END_OFF = 0x1F44, 0x1F48, 0x1F40
STAMP_STRIDE = 0x10
MAX_INDEX = 500          # the chunk-full boundary that switches Q (index >= 500)
SLOTS = MAX_INDEX        # record slots live at base + i*16 for i in range(SLOTS)
CHUNK_SIZE = NEXT_OFF + 8
CALL_LIMIT = 200_000
FAR = 0x7FFFFFF0         # a stamp far ahead, so an unset record is never due


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def make_chunk(start, end, next_id, stamps):
    """A chunk: records begin at absolute index `start`; `stamps` fill the slots
    [start : start+len(stamps)] and every other slot is FAR. `next_id` links the
    following chunk (None for the last)."""
    filled = [FAR] * (MAX_INDEX + 4)
    for offset, value in enumerate(stamps):
        filled[start + offset] = value
    return {"index": start, "end": end, "next": next_id, "stamps": filled}


NAMED_CHUNKS = {
    "base": [make_chunk(0, 3, None, [10, 20, 30])],
    "over_limit": [make_chunk(0, 3, None, [10, 20, 30])],
    "tail": [make_chunk(0, 10, None, [5, 6, 7])],
    # a first chunk that reaches index 500 and switches to a fresh second one
    "switch": [make_chunk(498, 500, 1, [0x100, 0x200]),
               make_chunk(0, 2, None, [0x300, FAR])],
}

FIXED_CASES = [
    {"name": "base", "gate": 1, "limit": 0x40000000, "clock": 20},
    {"name": "over_limit", "gate": 1, "limit": 100, "clock": 500},
    {"name": "tail", "gate": 1, "limit": 0x40000000, "clock": 5},
    {"name": "switch", "gate": 1, "limit": 0x7FFFFFFF, "clock": FAR - 1},
]


def random_case(rng):
    """A single chunk walked from index 0; the clock picks how many records play."""
    count = rng.randrange(0, 6)
    stamps = [rng.randrange(-1000, 1000) for _ in range(count)]
    return {"name": None, "chunks": [make_chunk(0, count + rng.randrange(0, 4), None, stamps)],
            "gate": 1, "limit": 0x7FFFFFFF, "clock": rng.randrange(-1000, 1000)}


def model(chunks, case, mutation=None):
    """The expected play from the disassembly and the inputs only: the dispatched
    stamps in order, the chunk Q ends on (its id, or -1 for null), the gate
    afterwards and each chunk's index. Comparisons stay signed as in game.exe."""
    work = [{"index": c["index"], "end": c["end"], "next": c["next"],
             "stamps": list(c["stamps"])} for c in chunks]
    gate = case["gate"]
    clock = case["clock"]
    dispatched = []
    cur = 0 if work else -1

    if gate != 0 and work:
        cleared = clock >= case["limit"]
        if cleared and mutation != "gate_never_clears":
            gate = 0
        elif not cleared or mutation == "gate_never_clears":
            start = work[cur]["index"]
            proceed = (work[cur]["next"] is not None) or (work[cur]["end"] != start)
            due = work[cur]["stamps"][start] <= clock
            if mutation == "due_inverted":
                due = work[cur]["stamps"][start] > clock
            if mutation == "entry_requires_next" and work[cur]["next"] is None:
                proceed = False
            while proceed and due:
                index = work[cur]["index"]
                dispatched.append(work[cur]["stamps"][index])
                if mutation == "stop_after_first":
                    break
                step = 2 if mutation == "index_step_two" else 1
                work[cur]["index"] += step
                nxt = work[cur]["next"]
                if work[cur]["end"] == work[cur]["index"] and nxt is None:
                    break
                threshold = MAX_INDEX + (1 if mutation == "switch_off_by_one" else 0)
                if work[cur]["index"] > threshold - 1:
                    cur = nxt
                if cur is None:
                    break
                if clock < work[cur]["stamps"][work[cur]["index"]]:
                    break

    return {"dispatched": dispatched, "queue_id": cur, "gate": gate,
            "indices": [c["index"] for c in work]}


MUTATIONS = ("gate_never_clears", "due_inverted", "stop_after_first",
             "entry_requires_next", "switch_off_by_one", "index_step_two")

OBSERVABLES = ("dispatched", "queue_id", "gate", "indices")


def describe(key, got, want):
    """A short line naming the first difference."""
    if isinstance(got, list) and isinstance(want, list):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return f"first difference at element {index}: got={got[index]!r} want={want[index]!r}"
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case lays its chunks out in memory, points QUEUE at the
    first, sets the clock hook, calls the function and reads back the state."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.clock = 0
        self.played = []

        def clock_hook(current):
            return self.clock

        def dispatch_hook(current):
            record = current.mu.reg_read(UC_X86_REG_ECX)
            self.played.append(self.machine.s32(record))
            return 0

        self.machine.hook(CLOCK_FN, clock_hook, 0)
        self.machine.hook(DISPATCH, dispatch_hook, 0)

    def run(self, case):
        machine = self.machine
        chunks = NAMED_CHUNKS.get(case["name"]) if case.get("name") else case["chunks"]
        bases = [machine.alloc(CHUNK_SIZE) for _ in chunks]
        for base, chunk in zip(bases, chunks, strict=True):
            stamps = chunk["stamps"][:SLOTS]
            for slot in range(SLOTS):
                machine.w32(base + slot * STAMP_STRIDE, stamps[slot] & 0xFFFFFFFF)
            machine.w32(base + IDX_OFF, chunk["index"])
            machine.w32(base + END_OFF, chunk["end"])
        for base, chunk in zip(bases, chunks, strict=True):
            link = chunk["next"]
            machine.w32(base + NEXT_OFF, bases[link] if link is not None else 0)

        self.clock = case["clock"]
        self.played.clear()
        machine.w32(GATE, case["gate"])
        machine.w32(LIMIT, case["limit"] & 0xFFFFFFFF)
        machine.w32(QUEUE, bases[0] if bases else 0)
        machine.call(FUNC, limit=CALL_LIMIT)

        final_queue = machine.r32(QUEUE)
        queue_id = bases.index(final_queue) if final_queue in bases else -1
        indices = [machine.r32(base + IDX_OFF) for base in bases]
        return {"dispatched": list(self.played), "queue_id": queue_id,
                "gate": machine.r32(GATE), "indices": indices,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(FIXED_CASES)
    for _ in range(max(0, count - len(cases))):
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        chunks = NAMED_CHUNKS.get(case["name"]) if case.get("name") else case["chunks"]
        want = model(chunks, case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    fixed = len(FIXED_CASES)
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()