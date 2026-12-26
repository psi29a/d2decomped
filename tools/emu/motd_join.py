# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify motd_join (FUN_0043f730) against game.exe.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u motd_join.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0043f730

FUN_0043f730 joins the message-of-the-day parts and writes them into the
chat's text box (chatdlg.md:112). The disassembly is 0x43f730..0x43f7f3, a
plain RET with no stack arguments. It zeroes a 0x400-byte wide buffer on its
own frame either way, then:

- A null text box (DAT_0077bc4c) returns 0 at once (0x43f750).
- With the list head DAT_0077bdb4 null it skips to the write; otherwise it
  walks the node chain ([node+0] text, +0x200 part, +0x204 next -
  chatdlg.md:343) and `strncat(acc, node, 0x200 - len)` appends each part's
  text while the accumulator stays under 0x200 (the JGE at 0x43f76c). The
  length after each append is recomputed as strlen of the accumulator.
- Then `control_set_hidden(DAT_0077bd08, acc empty)` - flag 1 when the
  joined text has no first byte (names.tsv:1931; the real helper ORs/ANDs
  bit mask words at 0x6ce270/0x6ce2f0 into +8).
- The narrow buffer converts through FUN_00526e40 - fastcall, ECX the wide
  output, EDX the text, capacity on the stack, RET 4; tbl-strings.md:270 -
  and the result goes to the text box: ECX DAT_0077bc4c, EDX the wide
  buffer, three stack words (1, 0, 0) through FUN_004fc9b0, whose answer is
  EAX.

The oracle hooks all four callees, pre-fills both buffers with 0xcc so the
frame's own initialisation shows, and reads both back. Observables: the
event trace, the final EAX, the joined narrow bytes and the wide units
(the rest of the wide buffer must be the frame's zero fill). Ten mutants -
`first_node_skipped`, `cap_off_by_one`, `loop_limit_never`,
`strncat_src_mismatch`, `hidden_inverted`, `convert_cap_wrong`,
`set_text_words_wrong`, `return_value_zeroed`, `w_zero_fill_skipped` and
`null_textbox_returns_one` - each diverge on a fixed case (the self-check
proves it) and are caught at the default count and at `--count 1`. Checks
game.exe only.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_EDX, UC_X86_REG_ECX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43F730                 # motd_join: no arguments, plain RET

STRNCAT = 0x687490              # CRT strncat; its caller adds the words itself
CONVERT = 0x526E40              # utf-8 to units, fastcall + one stack word
SET_HIDDEN = 0x4F9740           # control_set_hidden(control, flag) (fastcall)
SET_TEXT = 0x4FC9B0             # the text box's setter, RET 0xc

TEXTBOX_GLOBAL = 0x77BC4C       # DAT_0077bc4c, the chat's text box
LIST_HEAD = 0x77BDB4            # DAT_0077bdb4, the MOTD part list head
HIDDEN_CTRL = 0x77BD08          # DAT_0077bd08, hidden when the text is empty

CAP = 0x200                     # the accumulator's cap in bytes
NODE_SIZE = 0x210               # a part node: text, part number, next
WIDE_FILL = b"\xcc"             # what the buffers hold before the call

# No stack arguments: machine.call leaves the return word at BASE - 4, and a
# plain RET ends four bytes above it. PUSH EBP puts the frame at ENTRY_SP-4;
# the wide buffer sits at frame -0x600, the narrow accumulator at -0x200.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4
EXIT_ESP = ENTRY_SP + 4
FRAME_EBP = ENTRY_SP - 4
WIDE_ADDR = FRAME_EBP - 0x600
ACC_ADDR = FRAME_EBP - 0x200
ACC_WINDOW = CAP + 0x10         # the accumulator scan never goes past this

ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
EBX_KEEP = 0xEB3EB3EB

# The function rescans the accumulator's length after every append, so a
# many-part case runs hundreds of thousands of instructions; truncation is
# silent, keep this generous.
CALL_LIMIT = 600000


class CaseFailure(Exception):
    pass


def model(case, defect=None):
    """The events, EAX and the two buffer contents; a claim bends one."""
    events = []
    nodes = case["node_addrs"]
    texts = list(case["texts"])

    if not case["textbox"]:
        want_eax = 1 if defect == "null_textbox_returns_one" else 0
        return [], want_eax, b"", []

    joined = bytearray()
    for index, text in enumerate(texts):
        if len(joined) >= CAP and defect != "loop_limit_never":
            break
        room = CAP - len(joined)
        shown_cap = room - 1 if defect == "cap_off_by_one" else room
        if defect != "first_node_skipped" or index > 0:
            joined += text[:min(shown_cap, len(text))]
        node = nodes[index % len(nodes)]
        if defect == "strncat_src_mismatch":
            node = nodes[(index + 1) % len(nodes)]
        events.append(("strncat", ACC_ADDR, node, shown_cap))

    want_hidden = 1 if not joined else 0
    if defect == "hidden_inverted":
        want_hidden = 1 - want_hidden
    events.append(("set_hidden", case["ctrl"], want_hidden))

    units = list(case["wide_units"])
    convert_cap = 0x1FF if defect == "convert_cap_wrong" else CAP
    events.append(("convert", WIDE_ADDR, ACC_ADDR, convert_cap))
    text_words = (2, 0, 0) if defect == "set_text_words_wrong" else (1, 0, 0)
    events.append(("set_text", case["textbox"], WIDE_ADDR, *text_words))

    want_eax = 0 if defect == "return_value_zeroed" else case["set_ret"]
    return events, want_eax, bytes(joined), units


def prepare(machine, case):
    """The node chain on the heap; both frame buffers pre-filled with junk."""
    machine.mu.mem_write(WIDE_ADDR, WIDE_FILL * 0x400)
    machine.mu.mem_write(ACC_ADDR, WIDE_FILL * ACC_WINDOW)
    machine.w32(TEXTBOX_GLOBAL, case["textbox"] or 0)
    machine.w32(HIDDEN_CTRL, case["ctrl"])

    nodes = []
    for index, text in enumerate(case["texts"]):
        node = machine.alloc(NODE_SIZE)
        machine.mu.mem_write(node, text + b"\x00")
        machine.w32(node + 0x200, 0xB10B00 + index)   # the part number
        nodes.append(node)
    for node, nxt in zip(nodes, nodes[1:]):
        machine.w32(node + 0x204, nxt)
    case["node_addrs"] = nodes
    machine.w32(LIST_HEAD, nodes[0] if nodes else 0)


def describe(case):
    joined_len = sum(len(t) for t in case["texts"])
    return (f"nodes={len(case['texts'])} bytes~{joined_len} "
            f"textbox={bool(case['textbox'])}")


class Rig:
    """Feeds the hooked callees and records every call."""

    def __init__(self, machine):
        self.m = machine
        self.events = []
        self.node_text = {}
        self.wide_units = []

        machine.hook(STRNCAT, self.strncat, 0)
        machine.hook(CONVERT, self.convert, 1)
        machine.hook(SET_HIDDEN, self.set_hidden, 0)
        machine.hook(SET_TEXT, self.set_text, 3)

    def reset(self, case):
        self.events = []
        self.node_text = {node: text
                          for node, text in zip(case["node_addrs"],
                                                case["texts"])}
        self.wide_units = list(case["wide_units"])
        self.set_ret = case["set_ret"]

    def strncat(self, m):
        dest, src, cap = (m.arg(0), m.arg(1), m.arg(2))
        self.events.append(("strncat", dest, src, cap))
        whole = self.node_text.get(src, b"")
        appended = whole[:min(cap, len(whole))] + b"\x00"
        zero = m.read(dest, ACC_WINDOW).find(b"\x00")
        if zero < 0:
            zero = ACC_WINDOW - 1
        m.mu.mem_write(dest + zero, appended)
        return 0

    def convert(self, m):
        wide = m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        narrow = m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        self.events.append(("convert", wide, narrow, m.arg(0) & 0xFFFFFFFF))
        packed = b"".join(unit.to_bytes(2, "little") for unit in self.wide_units)
        if packed:
            m.mu.mem_write(wide, packed)
        return len(self.wide_units)

    def set_hidden(self, m):
        self.events.append(("set_hidden",
                            m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF))
        return 0

    def set_text(self, m):
        self.events.append(("set_text",
                            m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
                            m.arg(0) & 0xFFFFFFFF, m.arg(1) & 0xFFFFFFFF,
                            m.arg(2) & 0xFFFFFFFF))
        return self.set_ret


def fixed_cases():
    """The branch runs; the rest varies per case."""
    base = {"textbox": True, "texts": [b"ab", b"cd", b"ef"],
            "wide_units": [0x0141, 0x0142], "set_ret": 0x5A5A5A5A}

    def make(**over):
        case = dict(base)
        for key, value in over.items():
            case[key] = value
        return case

    return [
        make(),                                            # the plain join
        make(texts=[b"X" * 0x150, b"Y" * 0xE0, b"W"]),     # truncates at CAP
        make(texts=[]),                                   # an empty list hides it
        make(textbox=False, texts=[b"q", b"w"]),          # no text box at all
        make(texts=[b""]),                                # one part, no text
        make(texts=[b"A" * 0x200, b"Z" * 4]),             # CAP filled exactly
        make(texts=[b"xy"] * 0x100),                      # many parts, exact fill
        make(texts=[b"", b"ok", b""]),                    # empty first and last
    ]


def random_case(rng):
    texts = []
    for _ in range(rng.randrange(0, 6)):
        size = rng.choice((0, rng.randrange(1, 8), rng.randrange(0x230)))
        alphabet = bytes(range(0x41, 0x7F))
        texts.append(bytes(rng.choice(alphabet) for _ in range(size)))
    return {"textbox": True if rng.randrange(8) else False,
            "texts": texts,
            "wide_units": [rng.getrandbits(16) | 1
                           for _ in range(rng.randrange(0, 6))],
            "set_ret": rng.getrandbits(31) | 1}


def build(machine, rig, case):
    """Resolve the knob flags into pointers; stable across mutation reruns."""
    if case["textbox"] is True:
        if "textbox_block" not in case:
            case["textbox_block"] = machine.alloc(0x40)
        case["textbox"] = case["textbox_block"]
    case.setdefault("ctrl", rig.ctrl_block)
    prepare(machine, case)


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    build(machine, rig, case)
    rig.reset(case)
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax, want_acc, want_units = model(case, mutation)

    eax = machine.call(FUNC, limit=CALL_LIMIT,
                       regs={"ecx": case["textbox"] or 0, "esi": ESI_KEEP,
                             "edi": EDI_KEEP, "ebx": EBX_KEEP})

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")

    wide_got = machine.read(WIDE_ADDR, 0x400)
    if not case["textbox"]:
        # The early return leaves the junk fill and only the zeroing shows.
        if wide_got != b"\x00" * 0x400:
            raise CaseFailure(f"{label}: wide buffer untouched by the fill")
        if machine.read(ACC_ADDR, CAP) != WIDE_FILL * CAP:
            raise CaseFailure(f"{label}: accumulator written with no text box")
    else:
        want_blob = want_acc + b"\x00"
        got = machine.read(ACC_ADDR, len(want_blob))
        if got != want_blob:
            raise CaseFailure(f"{label}: accumulator {got!r}, "
                              f"model says {want_blob!r}")
        tail_len = max(0, CAP - len(want_blob))
        tail = machine.read(ACC_ADDR + len(want_blob), tail_len)
        if tail != WIDE_FILL * tail_len:
            raise CaseFailure(f"{label}: accumulator past its NUL was written")
        want_wide = b"".join(unit.to_bytes(2, "little") for unit in want_units)
        if len(want_wide) % 2:
            want_wide += b"\x00"
        fill = (WIDE_FILL * 0x400 if mutation == "w_zero_fill_skipped"
                else b"\x00" * 0x400)
        want_wide += fill[: 0x400 - len(want_wide)]
        if wide_got != want_wide:
            raise CaseFailure(f"{label}: wide buffer {wide_got[:16]!r}..., "
                              f"model says {want_wide[:16]!r}...")

    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP),
                      (UC_X86_REG_EBX, EBX_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != EXIT_ESP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, plain RET wants {EXIT_ESP:#x}")


CLAIMS = (
    "first_node_skipped",
    "cap_off_by_one",
    "loop_limit_never",
    "strncat_src_mismatch",
    "hidden_inverted",
    "convert_cap_wrong",
    "set_text_words_wrong",
    "return_value_zeroed",
    "w_zero_fill_skipped",
    "null_textbox_returns_one",
)


def main():
    parser = argparse.ArgumentParser(description="the joined MOTD text")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.ctrl_block = machine.alloc(0x40)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(
                f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} motd_join")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()