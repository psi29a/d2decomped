# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0043e570 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python chat_queue_clear_node.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043e570

`chat_queue_clear_node` queues the chat text queue's box-clearing node
(0x43e570..0x43e5e1, no arguments read - ECX and EDX are overwritten before
any use, plain RET; chatdlg.md: "queues a node that empties the box"):

    PUSH ESI ; PUSH 0 ; PUSH 0xc1d          ; the debug allocator's words
    MOV EDX,0x6d5460 ; MOV ECX,0x10         ; ".\\Src\\ChatDlg.cpp", 16 bytes
    CALL FUN_0040b380                       ; the debug allocator (ret 8; the
                                            ; same size/line/tag as the node
                                            ; allocation in FUN_0043e250)
    MOV ESI,EAX ; XOR EAX,EAX ; TEST ESI,ESI
    MOV [ESI],EAX ; MOV [ESI+4],EAX         ; text and colour zeroed - even on
    MOV [ESI+8],EAX ; MOV [ESI+0xc],EAX     ; the null path (a zero answer
    JZ 0x43e5db                             ; faults at [0] first, unmapped)
      PUSH 0x77ae28                        ; the queue's section word
      MOV [ESI],EAX ; MOV [ESI+4],EAX      ; text and colour zeroed again
      MOV dword ptr [ESI+8],0x1            ; the clear flag set
      CALL dword ptr [0x6cc218]            ; EnterCriticalSection (pefile)
      CMP dword ptr [0x77bdac],0           ; DAT_0077bdac, the queue head
      JZ empty: MOV dword ptr [0x77bdac],ESI
      else: EAX=[0x77bdb0]; MOV [EAX+0xc],ESI   ; the old tail's next
      PUSH 0x77ae28 ; MOV dword ptr [0x77bdb0],ESI  ; DAT_0077bdb0, the tail
      CALL dword ptr [0x6cc214]            ; LeaveCriticalSection
    MOV EAX,0x1 ; POP ESI ; RET            ; it answers 1

The tag string is read from the exe: 0x6d5460 `.\\Src\\ChatDlg.cpp`, the same
file and line (0xc1d) FUN_0043e250's node allocation is attributed to
(chat_queue_node_new.py). The two locks are the EnterCriticalSection /
LeaveCriticalSection import slots 0x6cc218 / 0x6cc214, each taking the
section word (chat_queue_drain.py overrides the same pair). Two users of the
function: it is registered as EDX beside FUN_0043e4c0 at 0x441f95 in
FUN_00441b70 (the Battle.net interface's +0xa8 slot pair, chatdlg.md:49 and
311) and called directly from FUN_004412a0 at 0x4412e3, right after the
interface slot +0xa8's answer.

The oracle hooks the allocator (recording size, line and the tag string, and
answering a per-case block pre-dirtied with 0xF7 so every word store shows)
and overrides the two import slots, recording the section each call takes.
Each case starts the queue empty or with an existing one-node or two-node
chain whose buffers hold 0x5A; the observables are the ordered call log, the
head and tail globals afterwards, the whole 16-byte node block and the
existing chain buffers' bytes.

The fixed cases cover an empty queue, a one-node queue and a two-node queue,
each twice; every mutant is caught by a fixed case, so `--count 1` proves the
same as the full run. The mutants: alloc_size_not_0x10, line_constant_wrong,
tag_string_wrong, clear_flag_not_set, text_word_left_dirty,
colour_word_left_dirty, next_word_not_zeroed, head_not_updated,
tail_not_updated, link_via_head_global, enter_skipped, leave_skipped,
section_word_wrong, returns_zero.

`d2d` has no port of this yet (0 porté).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, \
    UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43E570                  # chat_queue_clear_node
ALLOC = 0x40B380                 # the debug allocator: ECX size, EDX tag, two words
IMP_ENTER = 0x6CC218             # EnterCriticalSection's slot word
IMP_LEAVE = 0x6CC214             # LeaveCriticalSection's slot word
CS_WORD = 0x77AE28               # the queue's critical section
HEAD = 0x77BDAC                  # DAT_0077bdac, the queue head
TAIL = 0x77BDB0                  # DAT_0077bdb0, the queue tail
NODE_SIZE = 0x10                 # a queue node
LINE_NODE = 0xC1D                # the allocation's line, as in FUN_0043e250
TAG_STR = ".\\Src\\ChatDlg.cpp"   # 0x6d5460, read from the exe
TAG_ALT = ".\\Src\\MainMenus.cpp"  # what a wrong-tag port would carry
LINE_ALT = 0xC28                 # the text-copy allocation's line
DIRTY = 0xF7F7F7F7               # the node block's pre-fill word
CHAIN_FILL = b"\x5A" * NODE_SIZE  # an existing chain buffer's contents
CALL_LIMIT = 20000

MUTATIONS = ("alloc_size_not_0x10", "line_constant_wrong",
             "tag_string_wrong", "clear_flag_not_set",
             "text_word_left_dirty", "colour_word_left_dirty",
             "next_word_not_zeroed", "head_not_updated",
             "tail_not_updated", "link_via_head_global", "enter_skipped",
             "leave_skipped", "section_word_wrong", "returns_zero")

OBSERVABLES = ("calls", "head", "tail", "node", "chain", "state")


def chain_prediction(buf, case, linked_target, node_ptr):
    """An existing buffer's bytes afterwards: its 0x5A fill, except the next
    word at +0xc. The old tail takes the new node; a two-node queue's head
    keeps the preset link to the tail, which the function never rewrites."""
    out = bytearray(CHAIN_FILL)
    if case["existing"] == 2 and buf == case["chain_h"]:
        out[0xC:NODE_SIZE] = (case["chain_e"] & 0xFFFFFFFF).to_bytes(4, "little")
    if buf == linked_target:
        out[0xC:NODE_SIZE] = node_ptr.to_bytes(4, "little")
    return bytes(out)


class Rig:
    """One emulator; each case materializes its node block and presets the
    queue globals, and the three hooks record what they were handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.spec = None
        m = self.machine
        m.hook(ALLOC, self.on_alloc, 2)
        slot_e = m.r32(IMP_ENTER)               # the stub address the slot carries
        m.slots[slot_e] = ("EnterCriticalSection", self.on_enter)
        slot_l = m.r32(IMP_LEAVE)
        m.slots[slot_l] = ("LeaveCriticalSection", self.on_leave)

    def on_alloc(self, c):
        size = c.mu.reg_read(UC_X86_REG_ECX)
        tag_ptr = c.mu.reg_read(UC_X86_REG_EDX)
        self.calls.append(("alloc", size, c.arg(0), c.cstr(tag_ptr)))
        return self.spec["node_ptr"]

    def on_enter(self, c):
        self.calls.append(("enter_cs", c.arg(0)))
        return (1, 1)                           # the section it takes; its answer is unused

    def on_leave(self, c):
        self.calls.append(("leave_cs", c.arg(0)))
        return (0, 1)

    def setup(self, spec):
        """Materialize the case: a pre-dirtied node block and the queue's
        starting state (empty, one node or two)."""
        m = self.machine
        self.calls = []
        node_ptr = m.alloc(NODE_SIZE)
        for off in range(0, NODE_SIZE, 4):
            m.w32(node_ptr + off, DIRTY)
        head0 = tail0 = chain_h = chain_e = 0
        if spec["existing"]:
            chain_e = m.alloc(NODE_SIZE)
            for off in range(0, NODE_SIZE, 4):
                m.w32(chain_e + off, int.from_bytes(CHAIN_FILL[off:off + 4], "little"))
            head0 = tail0 = chain_e
            if spec["existing"] == 2:
                chain_h = m.alloc(NODE_SIZE)
                for off in range(0, NODE_SIZE, 4):
                    m.w32(chain_h + off, int.from_bytes(CHAIN_FILL[off:off + 4], "little"))
                m.w32(chain_h + 0xC, chain_e)   # the head's next is the tail node
                head0 = chain_h
        m.w32(HEAD, head0)
        m.w32(TAIL, tail0)
        self.spec = dict(spec, node_ptr=node_ptr, chain_h=chain_h,
                         chain_e=chain_e, head0=head0, tail0=tail0)
        return self.spec

    def run(self):
        m = self.machine
        answer = m.call(FUNC, limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        self.answer = answer

    def observe(self):
        spec = self.spec
        chain = tuple(
            self.machine.read(buf, NODE_SIZE)
            for buf in (spec["chain_h"], spec["chain_e"]) if buf)
        return {"calls": list(self.calls),
                "head": self.machine.r32(HEAD),
                "tail": self.machine.r32(TAIL),
                "node": self.machine.read(spec["node_ptr"], NODE_SIZE),
                "chain": chain,
                "state": (self.answer & 0xFFFFFFFF,)}


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    calls = []
    size = 0xC if mutation == "alloc_size_not_0x10" else NODE_SIZE
    line = LINE_ALT if mutation == "line_constant_wrong" else LINE_NODE
    tag = TAG_ALT if mutation == "tag_string_wrong" else TAG_STR
    calls.append(("alloc", size, line, tag))

    cs_word = 0x77AE2C if mutation == "section_word_wrong" else CS_WORD
    if mutation != "enter_skipped":
        calls.append(("enter_cs", cs_word))

    node_ptr = case["node_ptr"] & 0xFFFFFFFF
    head = case["head0"]
    tail = case["tail0"]
    linked_target = 0
    if head:
        linked_target = (case["chain_h"] if mutation == "link_via_head_global"
                         else case["chain_e"])
    chain = tuple(
        chain_prediction(buf, case, linked_target, node_ptr & 0xFFFFFFFF)
        for buf in (case["chain_h"], case["chain_e"]) if buf)

    if head == 0 and mutation != "head_not_updated":
        head = node_ptr                          # the empty queue takes the new head
    if mutation != "tail_not_updated":
        tail = node_ptr                          # and always becomes the tail

    if mutation != "leave_skipped":
        calls.append(("leave_cs", cs_word))

    node = bytearray(NODE_SIZE)                  # text, colour and next stay zeroed
    if mutation == "text_word_left_dirty":
        node[0:4] = DIRTY.to_bytes(4, "little")
    if mutation == "colour_word_left_dirty":
        node[4:8] = DIRTY.to_bytes(4, "little")
    if mutation != "clear_flag_not_set":
        node[8:12] = (1).to_bytes(4, "little")   # the clear flag set
    if mutation == "next_word_not_zeroed":
        node[12:16] = DIRTY.to_bytes(4, "little")

    return {"calls": calls, "head": head & 0xFFFFFFFF, "tail": tail & 0xFFFFFFFF,
            "node": bytes(node), "chain": chain,
            "state": (0 if mutation == "returns_zero" else 1,)}


def fixed_cases():
    """An empty queue, a one-node queue and a two-node queue, each twice."""
    return [{"existing": state} for state in (0, 1, 2, 0, 1, 2)]


def random_case(rng):
    """The queue starts empty or on an existing chain of one or two nodes;
    the node block is always fresh and pre-dirtied."""
    return {"existing": rng.choice((0, 1, 1, 2))}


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
    for number, spec in enumerate(cases):
        try:
            filled = rig.setup(spec)
            rig.run()
            got = rig.observe()
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(filled, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} chat_queue_clear_node")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()