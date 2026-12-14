# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0043e250 (chat_queue_node_new) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chat_queue_node_new.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043e250

FUN_0043e250 (`0x43e250..0x43e2d5`, EDI the text pointer or 0, one stack word
for the colour and one for a clear flag, `RET 0x8`) builds the chat message
queue node that FUN_0043e310 appends to the DAT_0077bdac/DAT_0077bdb0 list.
It debug-allocates 0x10 bytes attributed to .\SRC\ChatDlg.cpp line 0xc1d and
zeroes all four words; with no text it keeps word +0 at 0, otherwise it
appends the string: strlen(EDI) through FUN_00413750, a second allocation of
len+1 bytes attributed to line 0xc28 whose pointer lands at +0, and that copy
through FUN_004135d0 with the unbounded budget 0x7fffffff. Colours and flags
fill +4 and +8 on both paths; word +12 stays 0.

## The oracle

The allocator is hooked (recording size and line, asserting the tag string);
strlen and the bounded copy run as game.exe's own code, so the copied bytes are
read back off the node and compared with text plus its NUL. Each case pre-dirties
the scratch it returns so a claim that skips the zeroing of word +12 fails.

`--mutation-check` flips one formula per defect: `alloc_lines_swapped` on any
case, `text_len_off_by_one` on a text case, `colour_args_swapped` on fixed case
0, `null_path_allocates_text_node` on fixed case 1 and `zero_word_omitted` on
fixed case 2.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43E250            # the queue node builder itself
ALLOC = 0x40B380           # debug allocator: ECX size, EDX tag, two pushed words
TAG = b".\\Src\\ChatDlg.cpp"   # what EDX points at on both allocations
LINE_NODE = 0xC1D          # the node allocation's line (word +12 of the pushes)
LINE_TEXT = 0xC28          # the text copy's line
COPY_BUDGET = 0x7FFFFFFF    # the bound FUN_004135d0 gets on the copy
CALL_LIMIT = 4000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_0043e250 on game.exe with only the allocator scripted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []           # one record per case

    def install(self):
        m = self.machine

        def alloc(e):
            size = e.mu.reg_read(UC_X86_REG_ECX)
            tag = bytes(e.mu.mem_read(e.mu.reg_read(UC_X86_REG_EDX), len(TAG)))
            if tag != TAG:
                raise SystemExit(f"alloc tag {tag!r} is not {TAG!r}")
            line = _u32(e.r32(e.mu.reg_read(UC_X86_REG_ESP) + 4))
            self.events.append(("alloc", size, line))
            block = m.alloc(size, zero=False)      # dirty it so a missing zeroing shows up
            for off in range(0, size, 4):
                m.w32(block + off, 0xDEADBEEF)
            return block

        m.hook(ALLOC, alloc, 2)

    def run_case(self, case):
        """Write the inputs, call the function and hand back (node+4..+12, events, text bytes)."""
        m = self.machine
        self.events.clear()
        text = None if case["text"] is None else case["text"].encode("ascii")
        edi = 0
        if text is not None:
            buf = m.alloc(max(len(text) + 8, 16))
            m.mu.mem_write(buf, text + b"\x00")
            edi = buf
        ret = m.call(FUNC, case["colour"], case["flag"], regs={"edi": edi}, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        if ret == 0:
            return None, list(self.events), None
        words = tuple(_u32(m.r32(ret + off)) for off in (4, 8, 12))
        top = _u32(m.r32(ret))                     # the copy's own buffer on the text path
        copied = bytes(m.mu.mem_read(top, len(text) + 1)) if text is not None and top else None
        return words, list(self.events), (top, copied)


def model(case, mutation=None):
    """The expected (node_words, events, text-pointer-expected) triple."""
    colour, flag = case["colour"], case["flag"]
    text = case["text"]
    events = [("alloc", 0x10, LINE_NODE)]
    if text is not None:
        size = len(text) + 1 - (1 if mutation == "text_len_off_by_one" else 0)
        events.append(("alloc", size, LINE_TEXT))
    if mutation == "alloc_lines_swapped":
        swap = {LINE_NODE: LINE_TEXT, LINE_TEXT: LINE_NODE}
        events = [(kind, size, swap[line]) for kind, size, line in events]
    words = [_u32(colour), _u32(flag), 0]         # +4 colour, +8 flag, +12 zeroed
    if mutation == "colour_args_swapped":
        words[0], words[1] = words[1], words[0]
    if mutation == "zero_word_omitted":
        words[2] = _u32(colour)                   # a claim that +12 was never zeroed
    if text is None and mutation == "null_path_allocates_text_node":
        events.append(("alloc", 0x1, LINE_TEXT))  # the copy allocation the real code skips
    return words, events, (text is not None)


FIXED_CASES = [
    {"text": "hello world", "colour": 5, "flag": 7},    # typical message
    {"text": None, "colour": 9, "flag": 10},            # no text; distinct args catch swaps
    {"text": "", "colour": 1, "flag": 2},               # empty text: the copy is one NUL byte
]


def case_from(fixed, rng):
    if fixed is not None:
        return dict(fixed)
    text = None if rng.random() < 0.15 else "".join(
        chr(rng.randrange(32, 127)) for _ in range(rng.randrange(0, 49)))
    return {"text": text, "colour": rng.randrange(-8, 1024), "flag": rng.randrange(-2, 6)}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES))
    for number in range(total):
        case = case_from(FIXED_CASES[number] if number < len(FIXED_CASES) else None, rng)
        want_words, want_events, wants_text = model(case, mutation)
        words, events, result = rig.run_case(case)
        problems = []
        if words is None:
            problems.append("the node came back null")
        elif words != tuple(want_words):
            problems.append(f"node +4..+12 {[hex(w) for w in words]} != expected {[hex(w) for w in want_words]}")
        if events != want_events:
            problems.append(f"allocs {events} != expected {want_events}")
        if wants_text:
            top, copied = result
            if not top or copied is None:
                problems.append("word +0 has no copy buffer on the text path")
            elif copied != case["text"].encode("ascii") + b"\x00":
                problems.append(f"copied {copied!r} != text plus its NUL")
        else:
            top, _ = result
            if top != 0:
                problems.append(f"word +0 is {top:#x}, not zero, on the null path")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


MUTATIONS = [
    "alloc_lines_swapped",          # the two allocation lines trade places
    "text_len_off_by_one",          # the copy allocation forgets its NUL byte
    "colour_args_swapped",          # the stack words land in the opposite slots
    "null_path_allocates_text_node",  # a phantom copy allocation on the null path
    "zero_word_omitted",            # word +12 claimed left over instead of zeroed
]


if __name__ == "__main__":
    main()