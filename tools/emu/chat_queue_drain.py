#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043e3a0 (chat_queue_drain): the chat text queue drain bnet_poll runs
as its tail (names.tsv bnet_poll, bn-poll.md:98; chatdlg.md:45 and :308 read
it as the empty of the queue into the text box).

    cd tools/emu && .venv/bin/python chat_queue_drain.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x43e3a0 0x43e443`, 2026-12-17) is: no argument,
plain `RET` after PUSH EBX/ESI/EDI. One node per critical-section cycle:
`EnterCriticalSection` (import slot 0x6cc218, pefile) on the section word
0x77ae28, the queue head DAT_0077bdac unlinked under the lock (the node's
+0xc becomes the head), `LeaveCriticalSection` (slot 0x6cc214). With a node
in ESI: a set clear flag at +8 empties the box DAT_0077bd8c through
textbox_line_list_clear (FUN_004fb6a0, names.tsv); the text pointer at +0,
when set, goes line by line through FUN_0043e1a0 (ECX the box, EBX the colour
at +4, the stack words the box and 0 — the chatdlg.md line-splitter, whose
second word adds a blank line from the empty string at 0x6cc837), then the
text goes to SMemFree (FUN_0040b3c0, tag 0x6d5460 ".\\Src\\ChatDlg.cpp",
line 0xc38, flags 0); the node itself follows at line 0xc39; then
FUN_004fba30 (ECX the box, EDX 0 — the scroll-to-top of chatdlg.md:308) runs
and the loop re-enters the lock. ESI clear, the pops and the `RET` end it.
The callees leave ESP balanced (0x43e1a0 is `RET 8`, SMemFree pops both
words, the imports take their word), so ESP lands back on the entry value.
Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x43e3a0 0x43e443 /tmp/d.txt

# gaps-runs: 0043e3a0

The oracle hooks the four game-code callees as recorders — the clear, the
line splitter and the scroll log their ECX/EDX/EAX/EBX, SMemFree logs the
block, the tag and the two words — and replaces the two import slots with
recorders that take the section word, so the body runs as game.exe's own code
over scratch node and text blocks the oracle allocates. Each case checks the
ordered events, EAX (the Leave answer), ECX (the box on the run paths, the
incoming ECX on the empty one), EDX (0 on the run paths, the incoming EDX on
the empty one), the queue head drained, the box word untouched, EBX/ESI/EDI
(the entry values), EBP 0, ESP and EIP == RET_MAGIC. Fixed cases cover the
empty queue, one node without text and without the clear flag, one with text,
one with the clear flag only, one with both, a three-node mixed chain (the
re-entry), a two-node chain whose second has text, the empty queue with the
incoming registers set, and one node with the box clear. Thirty-six planted
bugs are checked: the Enter or Leave skipped, the head left set, the clear
gate dropped, read from the colour word or the pass skipped, the clear given
the node instead of the box, the line splitter dropped, fired for a clear
text, given another colour or the words swapped, flipped or zeroed, the text
free dropped, given another line or fired for a clear text, the node free
dropped, given the text or another line, the tag, flags and word order of
the frees bent, the scroll dropped, given EDX 1, the incoming ECX, run
before the frees, the drain stopped after the first node or locked once,
EAX/ECX/EDX at the `RET` taken from the wrong place and EBX/ESI/EDI/EBP left
clobbered with the `RET` off by a word.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43E3A0
SEC_WORD = 0x77AE28                    # the word Enter/Leave take
HEAD = 0x77BDAC                        # the queue head (chatdlg.md: the tail is 0x77bdb0)
BOX = 0x77BD8C                         # the chat text box object
IMP_ENTER = 0x6CC218                   # EnterCriticalSection (pefile)
IMP_LEAVE = 0x6CC214                   # LeaveCriticalSection (pefile)
TAG = 0x6D5460                         # ".\Src\ChatDlg.cpp"
LINE_TEXT = 0xC38
LINE_NODE = 0xC39
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xDEADC0DE
CALL_LIMIT = 1000
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000   # the pops and the RET land ESP on base

# the game-code callees: (address, stack words the callee pops, stack words
# above the return address the recorder logs)
CALS_CLEAR = 0x4FB6A0                  # textbox_line_list_clear (names.tsv)
CALS_ADDLINE = 0x43E1A0                # the line splitter (chatdlg.md:308), RET 8
CALS_SCROLL = 0x4FBA30                 # the scroll-to-top (chatdlg.md:308)
CALS_SMEMFREE = 0x40B3C0               # SMemFree: the callee pops both words
CALLED = ((CALS_CLEAR, 0, 0), (CALS_ADDLINE, 2, 2), (CALS_SCROLL, 0, 0),
          (CALS_SMEMFREE, 2, 2))

CLAIMS = (
    "enter_skipped",
    "leave_skipped",
    "head_left_unset",
    "clear_gate_dropped",
    "clear_flag_from_color",
    "clear_pass_dropped",
    "clear_ecx_node",
    "addline_dropped",
    "addline_for_null_text",
    "addline_color_wrong",
    "addline_words_swapped",
    "addline_second_word_one",
    "addline_ecx_zero",
    "text_free_dropped",
    "text_free_line_wrong",
    "text_free_for_null_text",
    "node_free_dropped",
    "node_free_ptr_text",
    "node_free_line_wrong",
    "smemfree_tag_wrong",
    "smemfree_flags_one",
    "smemfree_words_swapped",
    "scroll_dropped",
    "scroll_edx_one",
    "scroll_ecx_incoming",
    "scroll_order_early",
    "loop_first_node_only",
    "enter_leave_once",
    "eax_at_ret_incoming",
    "ecx_at_ret_incoming",
    "edx_at_ret_incoming",
    "ebx_clobbered",
    "esi_clobbered",
    "edi_clobbered",
    "ebp_clobbered",
    "esp_off_by_word",
)


def _u32(v):
    return v & 0xFFFFFFFF


class Case:
    """One run: the chain of (text set, colour, clear flag) nodes, the box
    word, the incoming registers and the five callee answers."""

    def __init__(self, nodes, box_val, eax_in, ecx_in, edx_in, enter_ans,
                 leave_ans, clear_ans, addline_ans, scroll_ans, smemfree_ans,
                 seed):
        self.nodes = tuple((bool(t), _u32(c), bool(f)) for t, c, f in nodes)
        self.box_val = _u32(box_val)
        self.eax_in = _u32(eax_in)
        self.ecx_in = _u32(ecx_in)
        self.edx_in = _u32(edx_in)
        self.enter_ans = _u32(enter_ans)
        self.leave_ans = _u32(leave_ans)
        self.clear_ans = _u32(clear_ans)
        self.addline_ans = _u32(addline_ans)
        self.scroll_ans = _u32(scroll_ans)
        self.smemfree_ans = _u32(smemfree_ans)
        self.seed = seed


class World:
    """The scratch blocks and the recorder events of one run."""

    def __init__(self, machine):
        self.machine = machine
        self.node_blocks = [machine.alloc(0x10) for _ in range(8)]
        self.text_blocks = [machine.alloc(4) for _ in range(8)]
        self.events = []
        self.enter_ans = 0
        self.leave_ans = 0
        self.clear_ans = 0
        self.addline_ans = 0
        self.scroll_ans = 0
        self.smemfree_ans = 0
        for addr, nstack, nwords in CALLED:
            machine.hook(addr, self._recorder(addr, nwords), nstack)
        slot_e = machine.r32(IMP_ENTER)   # the stub address the slot carries
        machine.slots[slot_e] = ("enter", lambda e: (self.on_enter(e), 1))
        slot_l = machine.r32(IMP_LEAVE)
        machine.slots[slot_l] = ("leave", lambda e: (self.on_leave(e), 1))

    def _recorder(self, addr, nwords):
        def fn(machine):
            ecx = machine.mu.reg_read(UC_X86_REG_ECX)
            edx = machine.mu.reg_read(UC_X86_REG_EDX)
            eax = machine.mu.reg_read(UC_X86_REG_EAX)
            ebx = machine.mu.reg_read(UC_X86_REG_EBX)
            words = tuple(machine.arg(i) for i in range(nwords))
            self.events.append((addr, ecx, edx, eax, ebx, words))
            if addr == CALS_SMEMFREE:
                return self.smemfree_ans
            if addr == CALS_CLEAR:
                return self.clear_ans
            if addr == CALS_ADDLINE:
                return self.addline_ans
            return self.scroll_ans
        return fn

    def on_enter(self, machine):
        self._import_event(IMP_ENTER, machine)
        return self.enter_ans

    def on_leave(self, machine):
        self._import_event(IMP_LEAVE, machine)
        return self.leave_ans

    def _import_event(self, addr, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        edx = machine.mu.reg_read(UC_X86_REG_EDX)
        eax = machine.mu.reg_read(UC_X86_REG_EAX)
        ebx = machine.mu.reg_read(UC_X86_REG_EBX)
        word = machine.arg(0)
        self.events.append((addr, ecx, edx, eax, ebx, (word,)))

    def reset(self, case):
        self.events = []
        self.enter_ans = case.enter_ans
        self.leave_ans = case.leave_ans
        self.clear_ans = case.clear_ans
        self.addline_ans = case.addline_ans
        self.scroll_ans = case.scroll_ans
        self.smemfree_ans = case.smemfree_ans
        m = self.machine
        for i, (text_set, color, clear) in enumerate(case.nodes):
            m.w32(self.node_blocks[i] + 0x00,
                  self.text_blocks[i] if text_set else 0)
            m.w32(self.node_blocks[i] + 0x04, color)
            m.w32(self.node_blocks[i] + 0x08, 1 if clear else 0)
            m.w32(self.node_blocks[i] + 0x0C,
                  self.node_blocks[i + 1] if i + 1 < len(case.nodes) else 0)
        m.w32(HEAD, self.node_blocks[0] if case.nodes else 0)
        m.w32(BOX, case.box_val)


def simulate(world, case, claim):
    """What must happen, bent by the claim; the events, the RET registers,
    the queue head and the box word."""
    nodes = [world.node_blocks[i] for i in range(len(case.nodes))]
    texts = [world.text_blocks[i] if case.nodes[i][0] else 0
             for i in range(len(case.nodes))]
    colors = [case.nodes[i][1] for i in range(len(case.nodes))]
    clears = [case.nodes[i][2] for i in range(len(case.nodes))]

    events = []
    eax = case.eax_in
    ecx = case.ecx_in
    edx = case.edx_in
    ebx = EBX_KEEP
    tag = TAG + 4 if claim == "smemfree_tag_wrong" else TAG

    def free_words(line):
        if claim == "smemfree_words_swapped":
            return (0, line)
        if claim == "smemfree_flags_one":
            return (line, 1)
        return (line, 0)

    head_after = 0
    ran = False
    idx = 0
    while True:
        single = claim == "enter_leave_once" and idx > 0
        if not single and claim != "enter_skipped":
            events.append((IMP_ENTER, ecx, edx, eax, ebx, (SEC_WORD,)))
        if not single:
            eax = world.enter_ans
        eax = nodes[idx] if idx < len(nodes) else 0   # MOV EAX,[HEAD]
        if idx < len(nodes):
            eax = nodes[idx + 1] if idx + 1 < len(nodes) else 0  # unlink
            ran = True
        if not single and claim != "leave_skipped":
            events.append((IMP_LEAVE, ecx, edx, eax, ebx, (SEC_WORD,)))
        if not single:
            eax = world.leave_ans
        if idx >= len(nodes):
            break
        node = nodes[idx]
        text = texts[idx]
        color = colors[idx]
        gate_color = claim == "clear_flag_from_color"
        if clears[idx] or gate_color or claim == "clear_gate_dropped":
            gate = colors[idx] if gate_color else clears[idx]
            if gate or claim == "clear_gate_dropped":
                if claim != "clear_pass_dropped":
                    ecx_c = node if claim == "clear_ecx_node" else case.box_val
                    ecx = ecx_c
                    events.append((CALS_CLEAR, ecx, edx, eax, ebx, ()))
                    eax = world.clear_ans
        eax = text                       # MOV EAX,[ESI] at 0x43e3ec
        if text or claim == "addline_for_null_text":
            ecx = case.box_val
            ebx = color
            if claim != "addline_dropped":
                ecx_a = 0 if claim == "addline_ecx_zero" else ecx
                ebx_a = 0 if claim == "addline_color_wrong" else ebx
                if claim == "addline_words_swapped":
                    words = (0, case.box_val)
                elif claim == "addline_second_word_one":
                    words = (case.box_val, 1)
                else:
                    words = (case.box_val, 0)
                events.append((CALS_ADDLINE, ecx_a, edx, text, ebx_a, words))
                eax = world.addline_ans
        if text or claim == "text_free_for_null_text":
            ecx = text
            if claim != "text_free_dropped":
                line = LINE_NODE if claim == "text_free_line_wrong" else LINE_TEXT
                events.append((CALS_SMEMFREE, ecx, tag, eax, ebx,
                               free_words(line)))
                eax = world.smemfree_ans
        frees = []
        ecx = node
        if claim != "node_free_dropped":
            ptr = text if claim == "node_free_ptr_text" else node
            line = LINE_TEXT if claim == "node_free_line_wrong" else LINE_NODE
            frees.append((CALS_SMEMFREE, ptr, tag, eax, ebx, free_words(line)))
            eax = world.smemfree_ans
        scroll = None
        if claim != "scroll_dropped":
            ecx_s = case.ecx_in if claim == "scroll_ecx_incoming" else case.box_val
            edx_s = 1 if claim == "scroll_edx_one" else 0
            scroll = (CALS_SCROLL, ecx_s, edx_s, eax, ebx, ())
        if claim == "scroll_order_early" and scroll is not None:
            events.extend([scroll] + frees)
        else:
            events.extend(frees)
            if scroll is not None:
                events.append(scroll)
        if scroll is not None:
            ecx = scroll[1]
            edx = scroll[2]
            eax = world.scroll_ans
        idx += 1
        if claim == "loop_first_node_only":
            break

    if claim == "head_left_unset":
        head_after = nodes[0] if nodes else 0

    eax_ret = case.eax_in if claim == "eax_at_ret_incoming" else world.leave_ans
    ecx_ret = case.ecx_in if claim == "ecx_at_ret_incoming" or not ran \
        else case.box_val
    edx_ret = case.edx_in if claim == "edx_at_ret_incoming" or not ran else 0

    regs = {
        "ebx": 0 if claim == "ebx_clobbered" else EBX_KEEP,
        "esi": 0 if claim == "esi_clobbered" else ESI_KEEP,
        "edi": 0 if claim == "edi_clobbered" else EDI_KEEP,
        "ebp": 0xDEADBEEF if claim == "ebp_clobbered" else 0,
        "esp": FINAL_ESP + 4 if claim == "esp_off_by_word" else FINAL_ESP,
    }
    return events, eax_ret, ecx_ret, edx_ret, head_after, case.box_val, regs


def verify(machine, world, case, claim):
    """Run the real function and compare against the (bent) model."""
    world.reset(case)
    machine.call(FUNC, ecx=case.ecx_in, edx=case.edx_in,
                 regs={"eax": case.eax_in, "ebx": EBX_KEEP, "esi": ESI_KEEP,
                       "edi": EDI_KEEP},
                 limit=CALL_LIMIT)
    mu = machine.mu
    (events, eax, ecx, edx, head_after, box_after,
     regs) = simulate(world, case, claim)
    diffs = []
    if world.events != events:
        diffs.append(f"the run gave {describe_events(world.events)}, "
                     f"the model says {describe_events(events)}")
    for name, reg, want in (("EAX", UC_X86_REG_EAX, eax),
                            ("ECX", UC_X86_REG_ECX, ecx),
                            ("EDX", UC_X86_REG_EDX, edx)):
        got = mu.reg_read(reg)
        if got != want:
            diffs.append(f"{name} came back {got:#010x}, want {want:#010x}")
    got_head = machine.r32(HEAD)
    if got_head != head_after:
        diffs.append(f"the queue head kept {got_head:#010x}, "
                     f"want {head_after:#010x}")
    got_box = machine.r32(BOX)
    if got_box != box_after:
        diffs.append(f"the box word kept {got_box:#010x}, "
                     f"want {box_after:#010x}")
    for name, reg in (("EBX", UC_X86_REG_EBX), ("ESI", UC_X86_REG_ESI),
                      ("EDI", UC_X86_REG_EDI), ("EBP", UC_X86_REG_EBP),
                      ("ESP", UC_X86_REG_ESP)):
        got = mu.reg_read(reg)
        if got != regs[name.lower()]:
            diffs.append(f"{name} came back {got:#010x}, "
                         f"want {regs[name.lower()]:#010x}")
    got_eip = mu.reg_read(UC_X86_REG_EIP)
    if got_eip != emu.RET_MAGIC:
        diffs.append(f"EIP came back {got_eip:#010x}, "
                     f"want {emu.RET_MAGIC:#010x}")
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def describe_events(events):
    parts = []
    for addr, ecx, edx, eax, ebx, words in events:
        w = " ".join(f"{v:#x}" for v in words)
        parts.append(f"{addr:08x}(ecx {ecx:#010x}, edx {edx:#010x}, "
                     f"eax {eax:#010x}, ebx {ebx:#010x}"
                     + (f", [{w}]" if w else "") + ")")
    return " -> ".join(parts) if parts else "no calls"


def fixed_cases():
    return [
        # C0: the empty queue — the imports run, the RET registers pass through
        Case((), 0x42424242, 0x11111111, 0x55555555, 0x66666666,
             0x7A7A7A7A, 0x8B8B8B8B, 0x9C9C9C9C, 0x0D0D0D0D, 0x0E0E0E0E,
             0x0F0F0F0F, 1),
        # C1: one node, no text, no clear flag — the node free and the scroll
        Case(((False, 0x0C01C0DE, False),), 0x42424242, 0x11111111,
             0x55555555, 0x66666666, 0x7A7A7A7A, 0x8B8B8B8B, 0x9C9C9C9C,
             0x0D0D0D0D, 0x0E0E0E0E, 0x0F0F0F0F, 2),
        # C2: one node with text — the line splitter and the text free
        Case(((True, 0x00C0FFEE, False),), 0x42424242, 0x11111111,
             0x55555555, 0x66666666, 0x7A7A7A7A, 0x8B8B8B8B, 0x9C9C9C9C,
             0x0D0D0D0D, 0x0E0E0E0E, 0x0F0F0F0F, 3),
        # C3: one node with the clear flag and no text
        Case(((False, 0, True),), 0x42424242, 0x11111111, 0x55555555,
             0x66666666, 0x7A7A7A7A, 0x8B8B8B8B, 0x9C9C9C9C, 0x0D0D0D0D,
             0x0E0E0E0E, 0x0F0F0F0F, 4),
        # C4: one node with both the text and the clear flag
        Case(((True, 7, True),), 0x42424242, 0x11111111, 0x55555555,
             0x66666666, 0x7A7A7A7A, 0x8B8B8B8B, 0x9C9C9C9C, 0x0D0D0D0D,
             0x0E0E0E0E, 0x0F0F0F0F, 5),
        # C5: the three-node mixed chain — the re-entry per node
        Case(((True, 1, True), (True, 2, False), (False, 3, True)),
             0x42424242, 0x11111111, 0x55555555, 0x66666666, 0x7A7A7A7A,
             0x8B8B8B8B, 0x9C9C9C9C, 0x0D0D0D0D, 0x0E0E0E0E, 0x0F0F0F0F, 6),
        # C6: two nodes, the second with text
        Case(((False, 0, False), (True, 4, False)), 0x42424242, 0x11111111,
             0x55555555, 0x66666666, 0x7A7A7A7A, 0x8B8B8B8B, 0x9C9C9C9C,
             0x0D0D0D0D, 0x0E0E0E0E, 0x0F0F0F0F, 7),
        # C7: the empty queue with the incoming registers set apart
        Case((), 0x42424242, 0x22222222, 0x33333333, 0x44444444,
             0x7A7A7A7A, 0x8B8B8B8B, 0x9C9C9C9C, 0x0D0D0D0D, 0x0E0E0E0E,
             0x0F0F0F0F, 8),
        # C8: one node with text and the box clear — the calls carry ECX 0
        Case(((True, 5, False),), 0, 0x11111111, 0x55555555, 0x66666666,
             0x7A7A7A7A, 0x8B8B8B8B, 0x9C9C9C9C, 0x0D0D0D0D, 0x0E0E0E0E,
             0x0F0F0F0F, 9),
    ]


def make_case(rng):
    n_nodes = rng.randrange(0, 6)
    nodes = tuple((rng.randrange(0, 2), rng.randrange(0, 1 << 32),
                   rng.randrange(0, 2)) for _ in range(n_nodes))
    return Case(nodes, rng.randrange(1, 1 << 32),
                rng.randrange(1, 1 << 32), rng.randrange(1, 1 << 32),
                rng.randrange(1, 1 << 32), rng.randrange(1, 1 << 32),
                rng.randrange(1, 1 << 32), rng.randrange(1, 1 << 32),
                rng.randrange(1, 1 << 32), rng.randrange(1, 1 << 32),
                rng.randrange(1, 1 << 32), rng.randrange(0, 1 << 32))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            verify(machine, world, case, None)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} chat_queue_drain")

    if not args.mutation_check:
        return

    uncaught = []
    for claim in CLAIMS:
        caught_at = None
        for index, case in enumerate(fixed_cases()):
            try:
                verify(machine, world, case, claim)
            except SystemExit as stop:
                caught_at = f"fixed case {index}: {stop}"
                break
        if caught_at is None:
            uncaught.append(claim)
            print(f"NOT caught {claim}")
        else:
            print(f"caught {claim}: {caught_at}")

    if uncaught:
        raise SystemExit("claims not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()