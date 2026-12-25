#!/usr/bin/env python3
"""Floor-cache header init `FUN_0050f320` under Unicorn, against game.exe.

The function turns a card-memory range into a free-slot list: the header takes
the slot size, the count and the free-list ends, one 0x14-byte node per slot
carries its index, address and next/previous links through the whole run, then
with DAT_0087efb8 zero the "2 MB rule" runs — the first slot whose
[address, address+size) window crosses 0x200000 is unlinked and counted used,
and a last slot that also crosses is dropped from the range. video-drivers.md's
cache-family table records the same behaviour for the texture and subtile
siblings; this oracle pins the floor one alone.

Run:
    .venv/bin/python floor_cache_header_init.py --exe /path/to/game.exe
    .venv/bin/python floor_cache_header_init.py --exe ... --mutation-check
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x50F320
NAME = "floor_cache_header_init"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
ALLOC = 0x40B380                  # the debug allocator: ECX size, EDX file
MEMSET = 0x681EF0                 # memset(dst, value, size), caller cleans
ASSERT = 0x408090                 # assert_caller_address, line word on the stack
REPORT = 0x408A60                 # the internal-error report
EXIT = 0x681E09                   # the CRT exit thunk, one stack word
GATE = 0x87EFB8                   # DAT_0087efb8: zero enables the 2 MB rule
FILE_STR = 0x6DD5D0               # ".\\Src\\glFloorCache.cpp"
LINE = 0x29                       # the allocation's own line word
ASSERT_LINE = 0x2A                # the line the failure assert pushes
WINDOW = 0x200000                 # the card-address boundary of the rule
NODE = 0x14                       # one slot node: index, address, links
WORDS = 8                         # the header dwords compared after the run
PAD = 0x40                        # zeroed words in front of the node buffer
RETADDR = 0x0051_40FC             # what our assert hook hands back
LIMIT = 2_000_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


class Terminated(Exception):
    """FUN_00681e09 does not return."""


def u32(value):
    return value & M32


class Rig:
    """The emulated game with the allocator, memset and report hooks."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.buf = 0
        self.alloc_records = []
        self.asserts = []
        self.reports = []
        self.exits = []
        self.answers = []
        machine = self.machine

        def alloc(current):
            size = current.mu.reg_read(UC_X86_REG_ECX)
            file_ptr = current.mu.reg_read(UC_X86_REG_EDX)
            record = (size, file_ptr, current.arg(0), current.arg(1))
            self.alloc_records.append(record)
            if self.answers:
                return self.answers.pop(0)
            machine.alloc(PAD, zero=True)               # the words before buf
            block = machine.alloc(size + 0x20, zero=True)
            self.buf = block
            return block

        def memset(current):
            """cdecl memset(dst, value, size); the caller cleans the words."""
            current.mu.mem_write(current.arg(0),
                                 bytes([current.arg(1) & 0xFF]) * current.arg(2))
            return current.arg(0)

        machine.hook(ALLOC, alloc, 2)
        machine.hook(MEMSET, memset, 0)
        machine.hook(ASSERT, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 1)

    def on_assert(self, machine):
        self.asserts.append(machine.arg(0))
        return RETADDR

    def on_report(self, machine):
        self.reports.append((machine.arg(0), machine.arg(1)))
        return 0x2C

    def on_exit(self, machine):
        self.exits.append(machine.arg(0))
        raise Terminated()

    def run(self, case):
        """Call the init and read back the header words, the node buffer region
        and what the callees recorded."""
        machine = self.machine
        self.buf = 0
        self.alloc_records.clear()
        self.asserts.clear()
        self.reports.clear()
        self.exits.clear()
        self.answers = case.get("answers", [])
        gate, start, end = case["gate"], case["start"], case["end"]
        size = u32(case.get("size", 0x1000))
        machine.w32(GATE, u32(gate))
        obj = machine.alloc(WORDS * 4 + 8, zero=True)
        result = None
        try:
            result = machine.call(FUNC, end, size, ecx=obj, edx=start, limit=LIMIT)
        except Terminated:
            pass
        got = {"result": result,
               "words": [machine.r32(obj + 4 * word) for word in range(WORDS)]}
        if self.asserts:
            got["events"] = ([("alloc", record) for record in self.alloc_records]
                             + [("assert", line) for line in self.asserts]
                             + [("report", pair) for pair in self.reports]
                             + [("exit", word) for word in self.exits])
            got["nodes"] = None
        else:
            count = u32(end - start) // size
            got["events"] = [("alloc", record) for record in self.alloc_records]
            got["buf"] = self.buf
            got["nodes"] = bytes(machine.read(self.buf - PAD,
                                              2 * PAD + count * NODE))
        return got


def parse(case, mutation):
    """The model: the events, the header words and the node buffer bytes."""
    gate = case["gate"]
    start = u32(case["start"])
    end = u32(case["end"])
    size = u32(case.get("size", 0x1000))
    count = u32(end - start) // size
    events = [("alloc", (u32(count * NODE), FILE_STR, LINE, 0))]
    buf = case.get("buf", 0x1_0000)          # the model works address-free
    words = [u32(size), count, 0, 0, 0, buf, u32(buf + count * NODE - NODE), buf]
    nodes = bytearray(2 * PAD + count * NODE)          # zero-filled beforehand

    def value_of(index):
        step = size if mutation != "value_off_one_slot" else size
        shift = index if mutation != "value_off_one_slot" else index + 1
        return u32(start + shift * step)

    def put(off, value):
        nodes[PAD + off:PAD + off + 4] = u32(value).to_bytes(4, "little")

    if not case.get("fails"):
        for index in range(count):
            first = index if mutation != "index_off_by_one" else index + 1
            put(index * NODE, first)
            put(index * NODE + 4, value_of(index))
            if index < count - 1 or mutation == "next_link_to_beyond":
                put(index * NODE + 0xC, buf + (index + 1) * NODE)
            if index > 0:
                target = buf + (index - 1) * NODE if mutation != "prev_swapped" \
                    else buf + (index + 1) * NODE
                put(index * NODE + 0x10, target)
    else:
        # the header keeps only what the prologue and the pre-alloc store wrote
        words = [u32(size), count, 0, 0, 0, 0, 0, 0]
        events += [("assert", ASSERT_LINE), ("report", (0x6CC837, RETADDR)),
                   ("exit", M32)]
        return {"result": None, "words": words, "nodes": bytes(nodes),
                "events": events}

    if gate == 0 or mutation == "gate_ignored":
        first = 0 if mutation == "scan_from_zero" else 1
        for index in range(first, max(count - 1, 0)):
            value = value_of(index)
            below = value <= WINDOW if mutation == "first_ge_window" \
                else value < WINDOW
            over = u32(size + value) >= WINDOW if mutation == "last_ge_window" \
                else u32(size + value) > WINDOW
            if not (below and over):
                continue
            put(index * NODE - NODE + 0xC, buf + (index + 1) * NODE)
            put(index * NODE + NODE + 0x10, buf + (index - 1) * NODE)
            put(index * NODE + 0xC, 0)
            put(index * NODE + 0x10, 0)
            words[2] = 0 if mutation == "used_count_off" else words[2] + 1
            break
        if mutation != "tail_skipped":
            tail = 0 if mutation == "tail_reads_first" else count - 1
            # the real read goes to buf + 20*count - 16: a pad word for an empty
            # range, the last node's address otherwise
            value = value_of(tail) if 0 <= tail < count else 0
            below = value <= WINDOW if mutation == "first_ge_window" \
                else value < WINDOW
            over = u32(size + value) >= WINDOW if mutation == "last_ge_window" \
                else u32(size + value) > WINDOW
            if below and over:
                put(count * NODE - 4, 0)          # the dropped node's prev link
                put(count * NODE - 0x1C, 0)       # the word below it: the
                                                  # previous node's next, or pad
                words[6] = buf if mutation == "word6_keeps_tail" else \
                    u32(buf + ((count * 5 - 10) & M32) * 4)
                removed = 0 if mutation == "tail_drop_keeps_count" else 1
                words[1] = u32(count - removed)
    final = count if mutation == "return_uses_old_count" else words[1]
    result = u32(start + final * size)
    return {"result": result, "words": words, "nodes": bytes(nodes),
            "events": events}


def fixed_cases():
    size = 0x1000
    w = WINDOW                            # node values near the boundary fire it
    first_at_2 = u32(w - 0x2800)          # v2 in (w-size, w): the interior hit
    tail_only = u32(w - 0x1800)           # v1 in (w-size, w): only the tail hits
    last_of_2 = u32(w - 0x800)            # v0 hits but sits below the scan range
    return [
        {"gate": 1, "start": first_at_2, "end": first_at_2 + 5 * size},
        {"gate": 0, "start": 0x300_0000, "end": 0x300_0000 + 4 * size},
        {"gate": 0, "start": first_at_2, "end": first_at_2 + 5 * size},
        {"gate": 0, "start": tail_only, "end": tail_only + 2 * size},
        {"gate": 0, "start": u32(w - size), "end": w},
        {"gate": 0, "start": 0x400_0000, "end": 0x400_0000},
        {"gate": 0, "start": last_of_2, "end": last_of_2 + 2 * size},
        # a truncated range whose last slot (index 5) crosses the boundary
        {"gate": 0, "start": u32(w - 5 * size - 0xC00),
         "end": u32(w - 5 * size - 0xC00) + 7 * size - 0x123},
        {"gate": 1, "start": u32(0xFFFF_FE00), "end": u32(0xFFFF_FE00) + 8 * 0x400},
        # two adjacent boundary values: one sits at w-size (its window ends on
        # w), the other at w itself — neither is a real hit
        {"gate": 0, "start": u32(WINDOW - 0xC00),
         "end": u32(WINDOW - 0xC00) + 6 * 0x400, "size": 0x400},
        {"gate": 0, "start": 0x2000, "end": 0x1FF8, "size": 0x400,
         "fails": True, "answers": [0]},
    ]


MUTATIONS = (
    "gate_ignored", "scan_from_zero", "tail_skipped", "tail_reads_first",
    "tail_drop_keeps_count", "word6_keeps_tail", "used_count_off",
    "first_ge_window", "last_ge_window", "value_off_one_slot",
    "next_link_to_beyond", "prev_swapped", "index_off_by_one",
    "return_uses_old_count",
)


def random_case(rng):
    size = rng.choice([0x400, 0x800, 0x1000, 0xB7])
    if rng.random() < 0.6:
        start = u32(WINDOW - rng.randrange(0, 0x2_0000))
    else:
        start = rng.randrange(0, M32)
    count = rng.randrange(1, 14)
    end = u32(start + count * size + rng.randrange(0, size))
    return {"gate": rng.choice([0, 1]), "start": start, "end": end, "size": size}


def compare(got, want_model):
    if (got["result"] is None) != (want_model["result"] is None):
        return f"exit path: got={got['result']} model={want_model['result']}"
    if want_model["result"] is not None \
            and u32(got["result"]) != u32(want_model["result"]):
        return (f"result: got=0x{u32(got['result']):08x} "
                f"want=0x{u32(want_model['result']):08x}")
    for index, (a, b) in enumerate(zip(got["words"], want_model["words"])):
        if a != u32(b):
            return f"word {index}: got=0x{a:08x} want=0x{b & M32:08x}"
    if got["events"] != list(want_model["events"]):
        return f"events: got={got['events']} want={list(want_model['events'])}"
    if got["nodes"] is not None:
        for offset, (a, b) in enumerate(zip(got["nodes"], want_model["nodes"])):
            if a != b:
                return f"nodes byte {offset}: got=0x{a:02x} want=0x{b:02x}"
    return None


def check(rig, seed, count, mutation=None):
    """The fixed cases and then the random ones; returns the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(count)]
    for index, case in enumerate(cases):
        got = rig.run(case)
        buf = got.get("buf") or 0x1_0000          # keep the addresses aligned
        want_model = parse(dict(case, buf=buf), mutation)
        difference = compare(got, want_model)
        if difference:
            return (f"case {index} inputs=({case['gate']}, 0x{case['start']:x}, "
                    f"0x{case['end']:x}, 0x{case.get('size', 0x1000):x}) "
                    f"{difference}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True)
    parser.add_argument("--seed", type=int, default=20261221)
    parser.add_argument("--count", type=int, default=80)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()

    exe = Path(options.exe).resolve()
    require(exe.name.lower() == "game.exe", "--exe must name game.exe")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    require(digest == SHA256, f"sha256 {digest} != {SHA256}")

    rig = Rig(exe)
    note = check(rig, options.seed, options.count)
    require(note is None, f"FAIL {note}")
    print(f"ok: {len(fixed_cases()) + options.count} cases for FUN_0050f320 ({NAME})")

    if options.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            note = check(rig, options.seed, options.count, mutation)
            require(note is not None, f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_0050f320.{mutation}: {note}")
            caught += 1
        print(f"ok: {caught} mutations caught for FUN_0050f320")


if __name__ == "__main__":
    main()