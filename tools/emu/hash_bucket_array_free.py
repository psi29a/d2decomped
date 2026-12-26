# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0044ff60 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python hash_bucket_array_free.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044ff60

`hash_bucket_array_free` (the gap map's 128 bytes at 0x44ff60, last instruction
the bare RET at 0x44ffdf; ECX a bucket-array object {+4 count, +8 data}):

    PUSH EBP ; MOV EBP,ESP ; PUSH ECX/EBX/EDI ; XOR EBX,EBX ; EDI := ECX
    [EBP-4] := 0                            ; the loop index
    CMP [EDI+4],EBX ; JBE done              ; count <= 0 skips the whole loop
 loop: ESI := [EDI+8] + EBX                 ; the bucket cell, 12 bytes each
    MOV ECX,ESI ; CALL 0x44f8e0             ; unlink every node of the cell's list
    EDX := ESI[+4] ; EAX := ESI+4
    TEST EDX,EDX ; JZ next                  ; a zero first word skips the tail
    ESI := ESI[+8]                          ; its second word X
    signed X >= 0: dest = X + (EAX - [EDX+4]) ; otherwise dest = ~X
    [dest] := EDX                           ; store the first word back
    ECX := [EAX] ; EDX := [EAX+4] ; [ECX+4] := EDX   ; through the stored word
    [EAX] := 0 ; [EAX+4] := 0               ; both header words cleared
 next: index += 1 ; EBX += 12 ; JC loop     ; while below count (unsigned)
 done: EDI := [EDI+8] ; TEST ; JZ end       ; no data, no free
    PUSH 0 ; PUSH -2 ; PUSH 0x70f584 ; PUSH EDI ; CALL 0x412650
                                          ; Storm free of the array with the tag
    POP EDI/EBX ; MOV ESP,EBP ; POP EBP ; RET

The object is a TSHashTable's bucket-array sub-object; its five callers per
XrefsTo on 2026-12-24 are FUN_00450090 (the `jmp` thunk the unwind handler
0x6ca01b reaches), FUN_00450210 (the table's destructor, net-join.md:562) and
the deleting destructors FUN_004504d0 / FUN_00450500 / FUN_00450520
(net-join.md:559-568). net-join.md:559 ties this code to celcmp.md:84's
FUN_00603060 ("each bucket list emptied and its head unlinked, the data freed");
that twin is still cited.

Each 12-byte cell is a Storm list header {+0 link offset, +4/+8 the terminator's
{prev, next} words}, nodes carrying their {prev, next} links at node+offset, as
h-lists.md documents and tools/emu/h_lists.py's encode_list encodes. The clear
call 0x44f8e0 (net-join.md:550, the twin of celcmp.md:78) was re-walked
instruction by instruction for this oracle: while the terminator's next word is
signed-positive it takes that node, resolves its successor's link address
through the stored words (complementing a negative one), stores the predecessor
word there, repairs the predecessor's own next slot and zeroes the removed
node's two link words - so on a well-formed list every node link ends zero and
the terminator keeps {T, ~T} (T = cell+4); a head whose first word is zero makes
the tail's JZ skip it untouched. The tail then rewrites the header through the
stored word and clears both words: on any list the clear just emptied that
leaves {offset, 0, 0}.

The oracle runs every helper as game.exe's own code - the clear walk included -
and hooks only the Storm free 0x412650 (nstack 4, its answer unused; the same
hook bnetgw.py and bnnews_array.py use), logging pointer, tag, source line and
the fourth word. Each case lays out one arena with guard bytes, encodes the
cells and nodes from a high-level node order (a zeroed header gets offset and
two zero words, since FILL garbage in the second word would point the tail's
complement outside any mapping), re-plants the object and calls once. The
observables are the event log (the free's four words) and the whole arena, so
stride, count bounds, the skip guard, every cleared link word and the free's
arguments are all checked. Every mutant is caught by a fixed case, so
`--count 1` proves the same as the full run. The mutants: loop_stride_wrong,
count_minus_one, zero_count_processes_first, clear_skipped, tail_zeros_missing,
array_base_off_by_four, free_skipped, free_tag_wrong, free_line_wrong,
free_data_ptr_plus_four.

Re-check: Ghidra headless `Disasm 0x44ff60 0x44ffe0`, `XrefsTo 0x44ff60`,
`Disasm 0x44f8e0 0x44f930`. The subsystem is the server's game table
(GAME/Game.cpp; stubs.md:97 lists this family); Battle.net plays no part.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44FF60                  # hash_bucket_array_free
CLEAR = 0x44F8E0                 # the per-cell unlink walk (runs as real code)
FREE = 0x412650                  # Storm free, hooked here (answer unused)
TAG = 0x70F584                   # the TSExplicitList tag word passed to it
ARENA = 0x300                    # one allocation holds cells and node slots
CELL_BASE = 0x10                 # cell i sits at base + CELL_BASE + i*12
NODE_BASE = 0x90                 # node slot j sits at base + NODE_BASE + j*24
NODE_SLOT = 24                   # room for offsets up to 12 plus both links
FILL = 0xC3                      # the guard byte of every untouched word
CALL_LIMIT = 40000

MUTATIONS = ("loop_stride_wrong", "count_minus_one", "zero_count_processes_first",
             "clear_skipped", "tail_zeros_missing", "array_base_off_by_four",
             "free_skipped", "free_tag_wrong", "free_line_wrong",
             "free_data_ptr_plus_four")

OBSERVABLES = ("events", "out")


def signed(value):
    """A 32-bit word read as the signed value the CPU compares."""
    return value - 0x100000000 if value & 0x80000000 else value


class Rig:
    """One emulator; each case encodes cells and nodes into a fresh arena, sets
    the object and calls once. Every helper runs as game.exe code."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.arena = 0
        self.obj = 0
        self.machine.hook(FREE, self.on_free, 4)

    def on_free(self, c):
        """Storm free: logs the pointer, the tag, the source line and the fourth
        word; the answer is unused."""
        self.events.append(("free", c.arg(0) & MASK, c.arg(1) & MASK,
                            c.arg(2) & MASK, c.arg(3) & MASK))
        return 1

    def setup(self, case):
        self.events = []
        machine = self.machine
        self.arena = machine.alloc(ARENA)
        base = self.arena
        self.obj = machine.alloc(0x18)
        for address in range(self.obj, self.obj + 0x18, 4):
            machine.w32(address, 0)
        machine.mu.mem_write(base, bytes([FILL]) * ARENA)

        node_cursor = NODE_BASE
        layout = []
        for bucket in case["buckets"]:
            slots = []
            for _ in bucket["nodes"]:
                slots.append(base + node_cursor)
                node_cursor += NODE_SLOT
            layout.append({"offset": bucket.get("offset", 4), "slots": slots})

        data_addr = base + CELL_BASE if not case.get("data_off") else 0
        for index, (bucket, cell) in enumerate(zip(case["buckets"], layout)):
            head = base + CELL_BASE + index * 12
            machine.w32(head, cell["offset"])
            slots = cell["slots"]
            if bucket.get("zeroed"):                 # an already-cleared header
                machine.w32(head + 4, 0)
                machine.w32(head + 8, 0)
                continue
            terminator = head + 4
            if slots:
                machine.w32(terminator, slots[-1] + cell["offset"])
                machine.w32(terminator + 4, slots[0])
                for position, slot in enumerate(slots):
                    previous = slots[position - 1] + cell["offset"] if position \
                        else terminator
                    following = slots[position + 1] if position + 1 < len(slots) \
                        else ~terminator & MASK
                    machine.w32(slot + cell["offset"], previous)
                    machine.w32(slot + cell["offset"] + 4, following)
            else:
                machine.w32(terminator, terminator)
                machine.w32(terminator + 4, ~terminator & MASK)

        count = case.get("count", len(case["buckets"]))
        machine.w32(self.obj + 4, count & MASK)
        machine.w32(self.obj + 8, data_addr)

    def run(self):
        machine = self.machine
        machine.call(FUNC, ecx=self.obj, limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        # no stack argument and a bare RET: the frame unwinds to m.call's base
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")


def model(case, base, mutation=None):
    """The observables from the case and the disassembly alone. `base` is the
    arena address the rig placed it at; words outside the arena are written but
    unobserved, exactly like the real memory past the window."""
    arena = bytearray([FILL]) * ARENA

    def word(address):
        index = address - base
        if index < 0 or index + 4 > ARENA:
            return 0                                  # unobserved, reads as none
        return int.from_bytes(arena[index:index + 4], "little")

    def put(address, value):
        index = address - base
        if index < 0 or index + 4 > ARENA:
            return                                    # a write past the window
        arena[index:index + 4] = (value & MASK).to_bytes(4, "little")

    # Lay out the same cells and node slots the rig writes.
    node_cursor = NODE_BASE
    layout = []
    for bucket in case["buckets"]:
        slots = []
        for _ in bucket["nodes"]:
            slots.append(base + node_cursor)
            node_cursor += NODE_SLOT
        layout.append({"offset": bucket.get("offset", 4), "slots": slots})

    for index, (bucket, cell) in enumerate(zip(case["buckets"], layout)):
        head = base + CELL_BASE + index * 12
        put(head, cell["offset"])
        if bucket.get("zeroed"):
            put(head + 4, 0)
            put(head + 8, 0)
            continue
        slots = cell["slots"]
        terminator = head + 4
        if slots:
            put(terminator, slots[-1] + cell["offset"])
            put(terminator + 4, slots[0])
            for position, slot in enumerate(slots):
                previous = slots[position - 1] + cell["offset"] if position \
                    else terminator
                following = slots[position + 1] if position + 1 < len(slots) \
                    else ~terminator & MASK
                put(slot + cell["offset"], previous)
                put(slot + cell["offset"] + 4, following)
        else:
            put(terminator, terminator)
            put(terminator + 4, ~terminator & MASK)

    # The loop, exactly as FUN_0044ff60 performs it.
    stride = 8 if mutation == "loop_stride_wrong" else 12
    cell_base = CELL_BASE + 4 if mutation == "array_base_off_by_four" else CELL_BASE
    count = case.get("count", len(case["buckets"]))
    effective = max(count - 1, 0) if mutation == "count_minus_one" else count
    if mutation == "zero_count_processes_first":
        effective = max(effective, 1)

    for index in range(min(effective, len(case["buckets"]) + 4)):
        head = base + cell_base + index * stride
        # The clear walk (FUN_0044f8e0): unlink the signed-positive head while
        # one is there; a well-formed list always ends with {T, ~T}.
        if mutation != "clear_skipped":
            for _ in range(64):                       # the bound stops a spin
                node = word(head + 8)
                if node == 0 or signed(node) <= 0:
                    break
                offset = word(head)
                stored = word(node + offset)
                successor = word(node + offset + 4)
                if signed(successor) >= 0:
                    link_addr = node + offset          # the CPU's EAX after ADD
                    resolved = successor + (link_addr - word(stored + 4))
                else:
                    resolved = ~successor & MASK
                put(resolved, stored)
                first = word(node + offset)
                second = word(node + offset + 4)
                put(first + 4, second)
                put(node + offset, 0)
                put(node + offset + 4, 0)
        # The tail: store the words through the stored one, then clear them.
        stored = word(head + 4)
        if stored != 0:
            second = word(head + 8)
            if signed(second) >= 0:
                resolved = second + ((head + 4) - word(stored + 4))
            else:
                resolved = ~second & MASK
            put(resolved, stored)
            through = word(head + 4)
            carry = word(head + 8)
            put(through + 4, carry)
            if mutation != "tail_zeros_missing":
                put(head + 4, 0)
                put(head + 8, 0)

    # The free of the data pointer, when there is one.
    events = []
    has_data = not case.get("data_off")
    if has_data and mutation != "free_skipped":
        pointer = base + CELL_BASE
        if mutation == "free_data_ptr_plus_four":
            pointer += 4
        tag = TAG + 4 if mutation == "free_tag_wrong" else TAG
        line = MASK if mutation == "free_line_wrong" else (MASK - 1)   # PUSH -2
        events.append(("free", pointer, tag, line, 0))
    return {"events": events, "out": bytes(arena)}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    two_nodes = {"offset": 4, "nodes": [0, 1]}
    three_deep = {"offset": 12, "nodes": [0, 0, 0]}
    return [
        {"buckets": [two_nodes, {"offset": 8, "nodes": [0]}, three_deep],
         "count": 3},                                    # the whole walk: every
                                                         # link cleared, free made
        {"buckets": [two_nodes, {"offset": 8, "nodes": [0]}],
         "count": 0},                                    # count 0 skips the loop,
                                                         # the free still happens
        {"buckets": [{"offset": 4, "nodes": [], "zeroed": True},
                     {"offset": 4, "nodes": []}],
         "count": 2},                                    # a zeroed header is left
                                                         # untouched by both parts
        {"buckets": [two_nodes, three_deep],
         "count": 1},                                    # one cell processed: the
                                                         # second keeps its links
        {"buckets": [{"offset": 4, "nodes": [0]}, {"offset": 4, "nodes": []}],
         "data_off": True, "count": 0},                  # no data pointer: no free
    ]


def random_case(rng):
    """Random cells with well-formed or zeroed headers and a count around them."""
    buckets = []
    for _ in range(rng.randrange(0, 5)):
        bucket = {"offset": rng.choice((4, 8, 12)),
                  "nodes": [0] * rng.randrange(0, 4)}
        if rng.random() < 0.2:
            bucket["zeroed"] = True
        buckets.append(bucket)
    case = {"buckets": buckets}
    if buckets and rng.random() < 0.3:
        case["count"] = rng.randrange(0, len(buckets))
    if rng.random() < 0.2:
        # a null data pointer only survives when the loop is skipped: with a
        # count above zero game.exe reads its cells through address 0
        case["data_off"] = True
        case["count"] = 0
    return case


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            rig.run()                               # the leftover EAX is not read
            got = {"events": list(rig.events),
                   "out": bytes(rig.machine.mu.mem_read(rig.arena, ARENA))}
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} {brief(case)}: {err}"
        want = model(case, rig.arena, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} hash_bucket_array_free")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()