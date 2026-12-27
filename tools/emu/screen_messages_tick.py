# SPDX-License-Identifier: GPL-3.0-or-later
r"""The screen messages' draw-and-retire pass on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python screen_messages_tick.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0049dee0

FUN_0049dee0 (`0x49dee0..0x49e06d`, 398 bytes, no arguments, plain `RET`; its only caller the
text controller `FUN_004a0e70` at `0x4a10c4`, UI/text.cpp) runs the queued screen messages: it
draws each one's lines and retires the ones whose time has come. `[0x7bf1ea]` is the oldest node
and the word at `[0x7bf1ee]` how many are queued; a node holds six line pointers at +0, a kind at
+0x1a, its expiry tick at +0x1e and its next node at +0x22 (ui-text-frontier.md "screen_message_add",
which allocates 0x26 bytes for one and stores the expiry as `GetTickCount()+10000`). In order, with
`[0x711470]` a screen size word both draws add to:

- A zero queue count returns at once: nothing is called and neither global moves (`0x49dee9`).
- Otherwise `FUN_00502ef0(13)` runs, its answer kept for the end (`0x49defb`, `0x49df09`); it notes
  timeGetTime() >> 10 for an index in a table striding 25 bytes at `0x841db8`.
- `FUN_004538d0(6)`, then `FUN_004538d0(0x11)` when that is zero, pick the draw's brightness word:
  either answer non-zero gives 0x64, otherwise 0xf (`0x49df16..0x49df2b`). `FUN_004538d0` reads the
  dword at index * 4 + 0x7a27c0.
- Each node draws its six lines from `0x49df40`. A null line pointer is skipped. For a live one, in
  this order:
  - `FUN_00526800(line)`: the string's length (`0x49df5a`). Three words are pushed for the draw
    below and stay on the stack: 0x10, 0, 1 (`0x49df4e..0x49df56`).
  - `FUN_00501730(line, that length)`: the text's width (`0x49df63`).
  - `FUN_0046efd0(brightness - 5, row - line*25/2 + [0x711470] - 0x81; RET 0x10: width + 10,
    0x10, 0, 1)` (`0x49df68..0x49df84`), the four stack words the three pushes plus width + 10.
  - `FUN_00502320(line, brightness; RET 0xc: col - line*25/2 + [0x711470] - 0x73, node kind at
    +0x1a, 0)` (`0x49df89..0x49dfa7`).
  `row` and `col` both start at 0 and lose 0x19 per node after its six lines (`0x49dfc5`,
  `0x49dfc8`); the line term is (line * 25) / 2 with the sign corrected first (`0x49df4b..0x49df58`).
- The retire pass from `0x49dfd6` walks the same list with a previous-node pointer and timeGetTime
  through the import at `[0x6cc260]`, read once at `0x49dfe3`. A node whose expiry is not below that
  tick stays and becomes the next step's predecessor. An expired one: the queue count word loses one
  (`ADD word [0x7bf1ee], 0xffff`, so it wraps at 16 bits), the head moves on when it was the head,
  then `FUN_0040b3c0(line, 0x6da13c; RET 8: 0x6b3, 0)` runs for each of its live lines
  (`0x49e014..0x49e032`) and `FUN_0040b3c0(node, 0x6da13c; RET 8: 0x6b6, 0)` for the node itself
  (`0x49e042`). With a predecessor, that node's +0x22 is rewritten to skip it (`0x49e047..0x49e04e`).
- `FUN_00502ef0(first answer)` runs again at `0x49e062`, putting back what the first call left.

## The oracle

Every callee is hooked at its entry and recorded as (address, the registers that call sets on
purpose, the stack words), in call order. Each answer the model needs — the index note's return
value, the two UI state dwords — comes from the case; the string lengths follow a rule of the call
ordinal and the width is ten times the length, so the coordinates a case draws at are worked out by
both sides from the same node layout. Nodes are real 0x24-byte blocks in emulated memory with the
case's line pointers, kinds and expiries, linked as it says; timeGetTime reads a dword the case
sets through a two-instruction stub written into the import slot.

Checked after each run: the call log, the queue count word, the head word, and the chain of +0x22
links left from the head against the nodes the model says survive — which is what shows a freed node
left linked.

Fixed cases cover each path: one message drawn, two nodes so the per-node row step shows, a null
head under a non-zero count, an expiry exactly at the tick, and a second node expiring behind a
surviving first one (the predecessor's relink). Random cases re-roll all of it. `--mutation-check`
plants defects in the model: `queue_gate_dropped`, `alpha_never_bright`, `row_step_dropped`,
`half_width_dropped`, `expiry_ge_expires`, `head_unlink_dropped`, `line_free_skipped` and
`freed_node_left_linked`.

No MPQs are read. d2d draws its own owned strings; this stock manager has no ported counterpart
(ui-text-frontier.md "Port assessment").
"""
import argparse
import random
import struct
from pathlib import Path

import checked_emu
import emu
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ECX

FUNC = 0x49DEE0                # the queued screen messages' draw-and-retire pass
INDEX_NOTE = 0x502EF0          # ECX an index: notes timeGetTime() >> 10 for it (plain RET)
UI_STATE_AT = 0x4538D0         # ECX an index: the dword at index * 4 + 0x7a27c0
STRING_LENGTH = 0x526800       # ECX a wide string: its length (plain RET)
TEXT_WIDTH = 0x501730          # fastcall (text, its length): the text's width (plain RET)
DRAW_BOX = 0x46EFD0            # fastcall (_, _), ret 0x10: four stack words under the draw
DRAW_LINE = 0x502320           # fastcall (line, brightness), ret 0xc: x, kind, zero
FREE_STRING = 0x40B3C0         # fastcall (_, tag), ret 8: a reason word and zero

QUEUE_COUNT = 0x7BF1EE         # the word saying how many screen messages are queued
QUEUE_HEAD = 0x7BF1EA          # the oldest message's node
SIZE_WORD = 0x711470           # the screen size word both draws add to
TICK_IMPORT = 0x6CC260         # the timeGetTime import slot
FREE_TAG = 0x6DA13C            # the tag FUN_0040b3c0 is told about
NODE_SIZE = 0x24               # six line pointers, a kind at 0x1a, an expiry at 0x1e, next at 0x22
LINES = 6
ROW_STEP = 0x19
BRIGHT_DIM = 0xF
BRIGHT_LIT = 0x64
LINE_FREE_ID = 0x6B3           # the reason word for a line's string
NODE_FREE_ID = 0x6B6           # and the one for the node itself
M32 = 0xFFFFFFFF
M16 = 0xFFFF


def _u32(value):
    return value & M32


def _s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


def _half(value):
    """(line * 25) / 2 the way `0x49df4b..0x49df58` computes it: the sign corrected, then a shift."""
    signed = _s32(value)
    return _u32((signed + (1 if signed < 0 else 0)) >> 1)


def length_at(ordinal):
    """The answer FUN_00526800 gives the ordinal-th call: a rule both sides can compute."""
    return 2 + (ordinal % LINES) * 3


# What each hooked callee's record keeps: the registers that call sets on purpose.
KEEP = {INDEX_NOTE: ("ecx",), UI_STATE_AT: ("ecx",), STRING_LENGTH: ("ecx",),
        TEXT_WIDTH: ("ecx", "edx"), DRAW_BOX: ("ecx", "edx"), DRAW_LINE: ("ecx", "edx"),
        FREE_STRING: ("ecx", "edx")}
STACK_WORDS = {INDEX_NOTE: 0, UI_STATE_AT: 0, STRING_LENGTH: 0, TEXT_WIDTH: 0,
               DRAW_BOX: 4, DRAW_LINE: 3, FREE_STRING: 2}


class Rig:
    """Runs FUN_0049dee0 on game.exe with every callee hooked and recorded."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.log = []
        self.case = None
        self.ordinals = 0
        self.machine.w32(TICK_IMPORT, self.tick_cell())

    def tick_cell(self):
        """A `mov eax,[cell]; ret` stub the timeGetTime import slot points at."""
        cell = self.machine.alloc(8)
        stub = self.machine.alloc(8)
        self.machine.mu.mem_write(stub, b"\xa1" + struct.pack("<I", cell) + b"\xc3")
        self.cell = cell
        return stub

    def set_tick(self, tick):
        self.machine.w32(self.cell, _u32(tick))

    def recorder(self, address):
        """A hook that logs the call's chosen registers and stack words and answers from the case."""
        def record(current):
            entry = [address]
            for name in KEEP[address]:
                value = current.mu.reg_read({"ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX}[name])
                entry.append(_u32(value))
            entry += tuple(_u32(current.arg(at)) for at in range(STACK_WORDS[address]))
            self.log.append(tuple(entry))
            return self.answer(address, current)
        return record

    def answer(self, address, current):
        """What game.exe's own body would have returned for this call."""
        case = self.case
        if address == INDEX_NOTE:
            return _u32(case["cookie"])
        if address == UI_STATE_AT:
            return _u32(case["ui_states"].get(_s32(self.register(current, "ecx")), 0))
        if address == STRING_LENGTH:
            self.ordinals += 1
            return length_at(self.ordinals - 1)
        if address == TEXT_WIDTH:
            return _u32(_u32(self.register(current, "edx")) * 10)
        return 0

    @staticmethod
    def register(current, name):
        return current.mu.reg_read({"ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX}[name])


def build(machine, case):
    """Writes the case's nodes into memory and returns them linked; the model reads the same layout."""
    head = 0
    previous = None
    for index, node in enumerate(case["nodes"]):
        address = machine.alloc(NODE_SIZE)
        node["address"] = address
        for line, slot in enumerate(node["slots"]):
            machine.w32(address + line * 4, _u32(slot))
        machine.w32(address + 0x1A, _u32(node["kind"]))
        machine.w32(address + 0x1E, _u32(node["expiry"]))
        machine.w32(address + 0x22, 0)
        if previous is not None:
            machine.w32(previous + 0x22, address)
            case["nodes"][index - 1]["next"] = address
        else:
            head = address
        previous = address
    machine.w32(QUEUE_HEAD, head)
    machine.mu.mem_write(QUEUE_COUNT, struct.pack("<H", case["count"] & M16))
    return head


def model(case, mutation=None):
    """The expected (call log, queue count word, head word, chain left from the head) for one case."""
    height = _u32(case["height"])
    count = _u32(case["count"])
    if not count and mutation != "queue_gate_dropped":                   # 0x49dee9: nothing queued
        return [], count, _u32(case["head"]), [node["address"] for node in case["nodes"]]

    log = [(INDEX_NOTE, 13), (UI_STATE_AT, 6)]                           # 0x49defb: the value kept
    if not case["ui_states"].get(6):                                     # 0x49df1f: a second index
        log.append((UI_STATE_AT, 0x11))
    lit = bool(case["ui_states"].get(6) or case["ui_states"].get(0x11))   # 0x49df16..0x49df2b
    if mutation == "alpha_never_bright":
        lit = False
    bright = BRIGHT_LIT if lit else BRIGHT_DIM

    ordinal = 0
    row = col = 0
    for node in case["nodes"]:                                           # 0x49df40: every node
        for line in range(LINES):
            slot = _u32(node["slots"][line])
            if not slot:
                continue
            half = 0 if mutation == "half_width_dropped" else _half(line * ROW_STEP)
            length = length_at(ordinal)
            ordinal += 1
            log.append((STRING_LENGTH, slot))
            log.append((TEXT_WIDTH, slot, _u32(length)))
            log.append((DRAW_BOX, _u32(bright - 5), _u32(row - half + height - 0x81),
                        _u32(length * 10 + 10), 0x10, 0, 1))
            log.append((DRAW_LINE, slot, _u32(bright), _u32(col - half + height - 0x73),
                        _u32(node["kind"]), 0))
        if mutation != "row_step_dropped":                               # 0x49dfc5, 0x49dfc8
            row = _u32(row - ROW_STEP)
            col = _u32(col - ROW_STEP)

    head = _u32(case["head"])
    alive = []
    for node in case["nodes"]:                                           # 0x49dfd6: the retire pass
        expired = node["expiry"] <= case["tick"] if mutation == "expiry_ge_expires" \
            else node["expiry"] < case["tick"]
        if not expired:
            alive.append(node)
            continue
        count = _u32(count - 1) & M16                                    # 0x49dff8, a word
        if head == node["address"] and mutation != "head_unlink_dropped":
            head = _u32(node["next"])
        for slot in node["slots"]:                                       # 0x49e014..0x49e032
            if _u32(slot) and mutation != "line_free_skipped":
                log.append((FREE_STRING, _u32(slot), FREE_TAG, LINE_FREE_ID, 0))
        log.append((FREE_STRING, node["address"], FREE_TAG, NODE_FREE_ID, 0))   # 0x49e042

    if mutation == "freed_node_left_linked":                             # 0x49e047: the relink
        alive = list(case["nodes"])
    log.append((INDEX_NOTE, _u32(case["cookie"])))                       # 0x49e062: put back
    return log, count, _u32(head), [node["address"] for node in alive]


def chain(machine, head):
    """Follows the +0x22 links from head and returns the addresses they reach."""
    seen = []
    while head and len(seen) < 32:
        seen.append(head)
        head = _u32(machine.r32(head + 0x22))
    return seen


def fixed_cases():
    """One case per path through the function."""
    def node(**fields):
        base = {"slots": (0xAAAA0000, 0xBBBB0000, 0, 0xDDDD0000, 0, 0xEEEE0000), "kind": 4,
                "expiry": 5000, "next": 0}
        base.update(fields)
        return base

    return [
        {"count": 1, "head": None, "cookie": 0x77000000, "tick": 4000, "height": 480,
         "ui_states": {}, "nodes": [node()]},                                            # one drawn
        {"count": 2, "head": None, "cookie": 0x77000001, "tick": 4000, "height": 600,
         "ui_states": {6: 1},
         "nodes": [node(slots=(0xAAAA0000, 0, 0, 0, 0, 0)), node(kind=9, slots=(0xCCCC0000, 0) * 3)]},
        {"count": 3, "head": None, "cookie": 0x77000002, "tick": 4000, "height": 480,
         "ui_states": {0x11: 2}, "nodes": []},                                            # a null head
        {"count": 1, "head": None, "cookie": 0x77000003, "tick": 5000, "height": 480,
         "ui_states": {}, "nodes": [node()]},                                             # at the tick
        {"count": 2, "head": None, "cookie": 0x77000004, "tick": 9000, "height": 800,
         "ui_states": {6: 0, 0x11: 0},
         "nodes": [node(expiry=9500), node(slots=(0x11110000,) * LINES, expiry=8000)]},   # the tail goes
        {"count": 4, "head": None, "cookie": 0x77000005, "tick": 100, "height": 320,
         "ui_states": {6: 3},
         "nodes": [node(slots=(0,) * LINES, expiry=50), node(expiry=60), node(expiry=70)]},
        {"count": 0, "head": None, "cookie": 0x77000006, "tick": 4000, "height": 480,
         "ui_states": {6: 1, 0x11: 2},                                     # a zero count with nodes
         "nodes": [node(), node(expiry=100)]},
    ]


def random_case(rng):
    def node():
        return {"slots": tuple(0 if rng.random() < 0.3 else rng.randrange(1, 0x10000000)
                               for _ in range(LINES)),
                "kind": rng.randrange(0, 12), "expiry": rng.choice((0, 100, 101, 9999)),
                "next": 0}

    return {"count": rng.choice((0, 0, rng.randrange(0, 8))), "head": None,
            "cookie": rng.randrange(1, 0x10000000), "tick": rng.choice((0, 99, 100, 5000)),
            "height": rng.choice((320, 480, 600, 1024)),
            "ui_states": {index: rng.randrange(0, 4) for index in (6, 0x11)},
            "nodes": [node() for _ in range(rng.randrange(0, 4))]}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        head = build(rig.machine, one)
        one["head"] = head
        rig.set_tick(one["tick"])
        rig.machine.w32(SIZE_WORD, _u32(one["height"]))
        want_log, want_count, want_head, want_chain = model(one, mutation)
        rig.case, rig.log, rig.ordinals = one, [], 0
        for address in KEEP:
            rig.machine.hook(address, rig.recorder(address), STACK_WORDS[address])
        rig.machine.call(FUNC)
        if list(rig.log) != [tuple(entry) for entry in want_log]:
            got, expected = list(rig.log), [tuple(entry) for entry in want_log]
            for at in range(max(len(got), len(expected))):
                have = got[at] if at < len(got) else None
                want = expected[at] if at < len(expected) else None
                if have != want:
                    return f"case {number}: call {at} is {have}, the model says {want}"
            return f"case {number}: {len(got)} calls against the expected {len(expected)}"
        got_count, got_head = rig.machine.r16(QUEUE_COUNT), _u32(rig.machine.r32(QUEUE_HEAD))
        if got_count != want_count:
            return f"case {number}: the queue count word is {got_count}, the model says {want_count}"
        if got_head != _u32(want_head):
            return f"case {number}: DAT_007bf1ea is {got_head:#x}, the model says {_u32(want_head):#x}"
        live = chain(rig.machine, want_head)
        expected_chain = list(want_chain)
        if live != expected_chain:
            return (f"case {number}: the links from the head reach {[hex(a) for a in live]}, "
                    f"the model says {[hex(a) for a in expected_chain]}")
    return None


MUTATIONS = [
    "queue_gate_dropped",         # a zero queue count still runs the pass
    "alpha_never_bright",         # both UI state dwords ignored: the lines draw dim
    "row_step_dropped",           # the second node draws at the first node's row and column
    "half_width_dropped",         # each line draws without its (line * 25) / 2 term
    "expiry_ge_expires",          # a message expiring exactly at the tick stays queued
    "head_unlink_dropped",        # an expired head leaves DAT_007bf1ea pointing at it
    "line_free_skipped",          # the lines' strings are not freed when their node goes
    "freed_node_left_linked",     # a retired node is left linked behind its predecessor
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} screen message draw and retire cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()