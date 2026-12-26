# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004FBB90 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python textbox_row_cell_get.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004FBB90

`textbox_row_cell_get` (the gap map's 135 bytes at 0x4fbb90, last
instruction RET 0x4 at 0x4fbc14; ECX the D2Win control, EDX the row count and
one stack word the cell index):

    TEST ECX,ECX ; JNZ cont
    PUSH 0x2c2 ; CALL 0x408090 ; PUSH EAX ; PUSH 0x6cc837
    CALL 0x408a60 ; ADD ESP,0xc ; PUSH -1 ; CALL 0x681e09   ; the fatal block
    cont:
    [ECX] == 4 -> continue else the same block at line 0x2c3
    s32(EDX) <= [ECX+0x54] -> continue else line 0x2c4
    EDI := [EBP+8] (the stack word); s32(EDI) < 5 -> continue else line 0x2c5
    EAX := [ECX+0x48]                    ; the control's node chain head
    ECX := 0
    s32(EDX) > 0 -> walk:
        ESI := [EAX+0x1c]                ; the next link (node +0x1c)
        ESI == 0 -> stop, POP
        ECX += 1 ; EAX := ESI ; loop while s32(ECX) < s32(EDX)
    EAX == 0 -> line 0x2cf
    ECX == EDX -> continue else line 0x2d0
    EAX := [EAX + EDI*4]                 ; the cell word of that row node
    POP EDI ; POP EBP ; RET 0x4

The control layout is the text box's, documented in
textbox-line-list-clear.md (`[ecx+0x48]` heads a chain of line nodes whose
next link is at `+0x1c`, five member pointers per node at `+0..+0x10` - the
index bound 5 matches) and the type tag 4 in frontier-ring.md's
`textbox_list_key` row. chatdlg.md:340 gives the one caller, FUN_004402a0,
which reads each row's first cell this way (`push 0`, EDX the row counter,
ECX the list control `DAT_0077bd00`); d2win-messages.md lists it among the
per-control field accessors of Src/D2WinTextBox.cpp. The error block is the
one account_list_entry_add.py documents: FUN_00408090 hands back the address
its CALL left (0x4fbba1 on every path here), FUN_00408a60 takes the file-name
string 0x6cc837, that address and the line word (the pushed order), and
FUN_00681e09 exits(-1), which the real code does not pass.

Hook rationale: all three helpers are hooked - the site helper answers with
its call-site word and logs (line, site), the diagnostic logs its three words
and answers 0, and the exit raises through the emulation so a case that hits
an error path is observable as ended-by-exit with the line it carried. The
function itself writes no heap words, so the observables are the event log,
whether it returned or exited, and the cell word EAX brings back. Fixed cases
cover success over a two-step walk, every assert line (bad tag, count over
the capacity, index 5, null chain head, a short chain that walks into its
final mismatch, a negative count) plus negative-index and zero-count
successes; random cases vary the shapes within those bounds. Every mutant is
caught by a fixed case, so `--count 1` proves the same as the full run. The
mutants: tag_check_skipped, count_bound_unsigned, index_bound_skipped,
walk_link_offset_off4, walk_steps_one_extra, count_zero_walks_anyway,
null_root_check_skipped, final_count_check_removed, payload_index_doubled,
diag_line_word_off_by_one.

Re-check: Ghidra headless `Disasm 0x4FBB90 0x4FBC18`, `XrefsTo 0x4FBB90`.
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
FUNC = 0x4FBB90                  # textbox_row_cell_get
SITE_HELPER = 0x408090           # hands back the address its CALL left
DIAGNOSTIC = 0x408A60            # (site, file name string, line word)
FATAL_EXIT = 0x681E09            # exit(-1), which the real code does not pass
SITE_RETURN = 0x4FBBA1           # the address the helper hands back here
TEXT_WORD = 0x6CC837             # the file-name string every path pushes
LINE_NULL = 0x2C2                # the null-control line and its four siblings
LINE_TAG = 0x2C3
LINE_COUNT = 0x2C4
LINE_INDEX = 0x2C5
LINE_NO_NODE = 0x2CF
LINE_MISMATCH = 0x2D0
NODE_STRIDE = 0x20               # the node blocks sit this far apart
ARENA_SIZE = 0x400
CALL_LIMIT = 20000

MUTATIONS = ("tag_check_skipped", "count_bound_unsigned", "index_bound_skipped",
             "walk_link_offset_off4", "walk_steps_one_extra",
             "count_zero_walks_anyway", "null_root_check_skipped",
             "final_count_check_removed", "payload_index_doubled",
             "diag_line_word_off_by_one")

OBSERVABLES = ("events", "ended", "ret")


def s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    words = dict(case["words"])

    def read(address):
        return words.get(address & MASK, 0) & MASK

    def fail(line):
        word = (line + 1) & MASK if mutation == "diag_line_word_off_by_one" else line
        events.append(("address", (word, SITE_RETURN)))
        # the pushed order puts the file-name string nearest the return word
        events.append(("report", (TEXT_WORD, SITE_RETURN, word)))
        events.append(("exit", (MASK,)))                    # PUSH -1
        return {"events": tuple(events), "ended": "exit", "ret": None}

    ctrl = case["ctrl"] & MASK
    count = s32(case["count"])
    index_word = case["index"] & MASK
    if ctrl == 0:
        return fail(LINE_NULL)

    tag = read(ctrl)
    if tag != 4 and mutation != "tag_check_skipped":
        return fail(LINE_TAG)

    capacity = s32(read(ctrl + 0x54))
    fits = count <= capacity
    if mutation == "count_bound_unsigned":
        fits = (case["count"] & MASK) <= (read(ctrl + 0x54) & MASK)
    if not fits:
        return fail(LINE_COUNT)

    if s32(index_word) >= 5 and mutation != "index_bound_skipped":
        return fail(LINE_INDEX)

    node = read(ctrl + 0x48)
    walked = 0
    link_offset = 0x18 if mutation == "walk_link_offset_off4" else 0x1C
    while count > 0 or mutation == "count_zero_walks_anyway":
        nxt = read(node + link_offset)
        if nxt == 0:
            break
        walked += 1
        node = nxt
        beyond = walked <= count if mutation == "walk_steps_one_extra" else walked < count
        if not beyond:
            break

    if node == 0 and mutation != "null_root_check_skipped":
        return fail(LINE_NO_NODE)
    if walked != count and mutation != "final_count_check_removed":
        return fail(LINE_MISMATCH)

    step = 8 if mutation == "payload_index_doubled" else 4
    return {"events": tuple(events), "ended": "return",
            "ret": read(node + index_word * step) & MASK}


def node_at(base, k):
    return (base + 0x140 + NODE_STRIDE * k) & MASK


def plan(base, tag, capacity, count, index, chain, cells=None, decoys=None,
         below=None):
    """Plant one shape. The control sits at base+0x40; node k at base+0x140 plus
    NODE_STRIDE*k. `chain` lists the next link of every node in the walk (None
    for the last); `cells` the five member words per node; `decoys` the word at
    each node's +0x18, which only a mutant would read; `below` the word just
    before the first node, for a negative index."""
    ctrl = (base + 0x40) & MASK
    words = {ctrl: tag, (ctrl + 0x54) & MASK: capacity & MASK}
    nodes = [node_at(base, k) for k in range(len(chain))]
    words[(ctrl + 0x48) & MASK] = nodes[0] if nodes else 0
    for k, nxt in enumerate(chain):
        node = nodes[k]
        target = 0 if nxt is None else nodes[nxt]
        words[(node + 0x1C) & MASK] = target & MASK
        words[(node + 0x18) & MASK] = ((decoys or {}).get(k, 0xE1E1_0000 | k)) & MASK
        for slot in range(5):
            word = (cells or {}).get((k, slot), 0xC0DE_0000 | (k << 8) | slot)
            words[(node + 4 * slot) & MASK] = word & MASK
    if below is not None and nodes:
        words[(nodes[0] - 4) & MASK] = below & MASK
    return {"ctrl": ctrl, "count": count, "index": index & MASK, "words": words}


def fixed_cases(base):
    """The covering configurations; see the module docstring. Every case shares
    the arena: setup() zeroes it and replants, so nothing leaks between cases."""
    two_step = plan(base, 4, 5, 2, 1, [1, 2, None],
                    cells={(2, 1): 0xABCD_0100}, decoys={0: 0, 1: 0, 2: 0})
    return [
        two_step,                                            # success over a walk
        plan(base, 5, 5, 1, 0, [None]),                      # the tag is wrong
        plan(base, 4, 5, 9, 0, [0, 1, None]),                # count over capacity
        plan(base, 4, 5, 1, 5, [None]),                      # the index bound
        plan(base, 4, 5, 0, 0, []),                          # null chain head
        plan(base, 4, 5, 3, 0, [1, None]),                   # a short chain
        plan(base, 4, 5, -1, 0, [None]),                     # a negative count
        plan(base, 4, 5, 1, 0xFFFFFFFF, [0], below=0x5A5A_0007),   # negative index
        plan(base, 4, 5, 0, 2, [0, 1, None]),                # zero count succeeds
        plan(base, 4, 5, 2, 0, [1, 2, 0]),                   # a link past the count
    ]


def random_case(rng, base):
    """A random shape within the bounds the fixed cases cover."""
    length = rng.randrange(0, 4)
    chain = [k + 1 if k + 1 < length else None for k in range(length)]
    if chain and rng.random() < 0.3:          # sometimes stop the chain early
        cut = rng.randrange(len(chain))
        chain[cut] = None
    # with an empty chain the real code would read the unmapped page at 0, so a
    # null head only pairs with a count that skips the walk
    count = (rng.choice((length, max(0, length - 1), 0, -1, length + 2))
             if chain else rng.choice((0, -1)))
    # small signed indices keep the payload word [node + index*4] on the arena
    index = rng.choice((rng.randrange(0, 5), -rng.randrange(1, 9)))
    cells = {(k, slot): rng.getrandbits(32) for k in range(length)
             for slot in range(5) if rng.random() < 0.5}
    decoys = {k: rng.getrandbits(32) for k in range(length)}
    return plan(base, rng.choice((4, 4, 4, 5)), rng.choice((0, 3, 5, 9)),
                count, index, chain, cells=cells, decoys=decoys,
                below=rng.getrandbits(32))


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class Rig:
    """One emulator; each case zeroes the arena and plants its words. The three
    helpers are hooked: the site helper answers with its call-site word, the
    diagnostic logs and answers 0, and the exit raises Fatal."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        machine = self.machine
        machine.hook(SITE_HELPER, self.on_address, 0)
        machine.hook(DIAGNOSTIC, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        self.base = machine.alloc(ARENA_SIZE) & MASK

    def on_address(self, c):
        """FUN_00408090: log the line word it receives and answer with the
        address its CALL left."""
        site = c.r32(c.mu.reg_read(UC_X86_REG_ESP)) & MASK
        self.events.append(("address", (c.arg(0) & MASK, site)))
        return site

    def on_report(self, c):
        """FUN_00408a60: log the site, the file-name string and the line;
        answer 0."""
        self.events.append(("report", tuple(c.arg(i) & MASK for i in range(3))))
        return 0

    def on_exit(self, c):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.events.append(("exit", (c.arg(0) & MASK,)))
        raise Fatal(c.arg(0) & MASK)

    def setup(self, case):
        machine = self.machine
        self.events = []
        for offset in range(0, ARENA_SIZE, 4):
            machine.w32(self.base + offset, 0)
        for address, value in case["words"].items():
            machine.w32(address, value)

    def run(self, case):
        """Call FUN_004FBB90 with the control in ECX, the count in EDX and the
        index as the stack word; report how it ended and what it brought back."""
        machine = self.machine
        ended = "return"
        eax = None
        try:
            eax = machine.call(FUNC, case["index"], ecx=case["ctrl"],
                               edx=case["count"] & MASK, limit=CALL_LIMIT)
        except Fatal:
            ended = "exit"
        if ended == "return":
            if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
                raise RuntimeError("did not return")
            esp = machine.mu.reg_read(UC_X86_REG_ESP)
            expected = emu.STACK + emu.STACK_SIZE - 0x1000
            if esp != expected:
                raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return {"events": tuple(self.events), "ended": ended,
                "ret": (eax & MASK) if eax is not None else None}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.base)
    while len(cases) < count:
        cases.append(random_case(rng, rig.base))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} textbox_row_cell_get")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()