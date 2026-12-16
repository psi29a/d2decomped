# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x43a460 char select line add of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python char_select_line_add.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043a460

`FUN_0043a460` (366 bytes, 0x43a460..0x43a5cb) takes four stack words and
gives 1 back (`RET 0x10`):

    0043a468  PUSH EBX                        ; 0, the flag
    0043a469  PUSH 0xbaf                      ; the line
    0043a46e  MOV EDX,0x6d4dbc                ; ".\\Src\\CharSel.cpp"
    0043a473  MOV ECX,0x350                   ; the size
    0043a478  CALL 0x0040b380                 ; the debug allocator
    0043a47d  MOV EDX,dword ptr [EBP + 0x8]   ; the wide name
    0043a482  PUSH 0x100                      ; the byte capacity
    0043a487  MOV ECX,ESI
    0043a489  CALL 0x005263e0                 ; the UTF-8 write
    0043a48e  MOV EDX,dword ptr [EBP + 0xc]   ; the wide line
    0043a491  LEA ECX,[ESI + 0x100]
    0043a497  CALL 0x005267e0                 ; wide_copy
    0043a49c..0043a4d0  eight dwords of 0 at +0x300..+0x31c
    0043a4d6  MOV DL,byte ptr [EBP + 0x14]    ; the portrait type
    0043a4df  MOV byte ptr [ESI + 0x320],DL
    0043a4e5..0043a507  four words and three bytes of 0 at +0x322..+0x330
    0043a513  MOV dword ptr [ESI + 0x338],EBX ; the composite slot, 0
    0043a519  MOV dword ptr [ESI + 0x34c],EBX ; the link, 0
    0043a526  MOV byte ptr [EDX + -0x10],BL   ; EDX walks +0x310..+0x31f
    0043a529  MOV byte ptr [EDX],0xff         ; 16 rounds, EDI from 0x10
    0043a534  PUSH EAX                        ; the tint bytes, +0x310
    0043a535  MOVZX EAX,byte ptr [ESI + 0x320]
    0043a53c  PUSH ECX                        ; the face bytes, +0x300
    0043a53d  PUSH 0x5                        ; the mode
    0043a53f  PUSH EAX                        ; the portrait type
    0043a540  MOV byte ptr [ESI + 0x301],0x1
    0043a547  CALL 0x005066c0                 ; the portrait composite
    0043a54c  MOV ECX,dword ptr [EBP + 0x10]  ; the kind
    0043a551  MOV dword ptr [ESI + 0x338],EAX
    0043a557  MOV dword ptr [ESI + 0x334],ECX
    0043a55d  CALL 0x005051a0                 ; (composite, 0)
    0043a56a  CALL 0x00505260                 ; composite_set_frame (composite, 0)
    0043a578  CALL 0x005042f0                 ; composite_set_mode (composite, 5)
    0043a57d  MOV ECX,dword ptr [0x00779dbc]  ; the list head
    0043a587  MOV dword ptr [0x00779dbc],ESI  ; an empty list takes it
    0043a5a0  MOV ECX,dword ptr [EAX]         ; else walk +0x34c to the last node
    0043a5b0  MOV dword ptr [ECX + 0x34c],ESI
    0043a5b6  ADD dword ptr [0x00779dc4],0x1  ; the count
    0043a5bd  CALL 0x00438560                 ; the char-select drawer
    0043a5c4  MOV EAX,0x1
    0043a5cb  RET 0x10

`collision.md` documents X and `tbl-strings.md` documents `FUN_005263e0` as the
UTF-8 write with a byte capacity on the stack; names.tsv gives
`FUN_005267e0` as `wide_copy` (ECX dst, EDX src), `FUN_00505260` as
`composite_set_frame` and `FUN_005042f0` as `composite_set_mode` (fastcall).
char-select.md gives `FUN_005066c0(class, mode, appearance, tints)` as the
per-character portrait composite and `FUN_00438560` as the drawer. So the
line allocates a 0x350-byte block, narrows the first wide string into it at
+0 with a 0x100 capacity, copies the second wide string at +0x100, clears
the face bytes at +0x300 with the second one at +0x301, fills the tint bytes
at +0x310 with 0xff, builds the portrait from the type byte at +0x320, mode
5, the face bytes and the tint bytes, stores that composite at +0x338 with
the kind word at +0x334, sets layer 0 and frame 0, sets mode 5, appends the
block to the list threaded through +0x34c behind `DAT_00779dbc`, bumps
`DAT_00779dc4` and draws.

## The oracle

The allocator answers a block the case pre-fills with a pattern that has no
zero byte, so a field the model leaves out shows as the pattern. The four
helpers are hooked with their own stack word counts, the composite builder
answers a second block, and the drawer records the call. The observables are
the ordered calls with their words, the 0x350 bytes of the block, the list
head, the count and the +0x34c word of each chain node. `--mutation-check`
plants one defect at a time in the model and requires each of them to be
caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

FUNC = 0x43A460
NAME = "char_select_line_add"
ALLOC = 0x40B380                              # the debug allocator, two words
NARROW = 0x5263E0                             # the UTF-8 write, one word
WIDE_COPY = 0x5267E0                          # wide_copy, no word
COMPOSITE_NEW = 0x5066C0                      # the portrait composite, four words
LAYER_SET = 0x5051A0                          # (composite, index), two words
FRAME_SET = 0x505260                          # composite_set_frame, two words
MODE_SET = 0x5042F0                           # composite_set_mode, fastcall
DRAW = 0x438560                               # the char-select drawer
ALLOC_SIZE = 0x350                            # the size asked for
ALLOC_LINE = 0xBAF                            # the line the allocator is told
ALLOC_FILE = 0x6D4DBC                         # ".\\Src\\CharSel.cpp"
NAME_CAPACITY = 0x100                         # the byte capacity of the UTF-8 write
MODE_VALUE = 5                                # the mode both composite calls take
ENTRY = emu.HEAP + 0x10000                    # the block the allocator answers
ENTRY_SIZE = 0x350
CHAIN = emu.HEAP + 0x30000                    # the nodes already on the list
CHAIN_NODE = 0x400
CHAIN_MAX = 4
NAME_SRC = emu.HEAP + 0x60000                 # the first wide string
TEXT_SRC = emu.HEAP + 0x70000                 # the second wide string
SOURCE_SIZE = 0x200
COMP_BLOCK = emu.HEAP + 0x80000               # the block the composite answers
COMP_SIZE = 0x40
HEAD_SLOT = 0x779DBC                          # DAT_00779dbc, the list head
COUNT_SLOT = 0x779DC4                         # DAT_00779dc4, the line count
OFF_NAME = 0x0                                # the UTF-8 name
OFF_TEXT = 0x100                              # the wide copy
OFF_FACE = 0x300                              # the face bytes, +0x301 the second
OFF_TINT = 0x310                              # the tint bytes
OFF_TYPE = 0x320                              # the portrait type byte
OFF_WORDS = 0x322                             # four words
OFF_BYTES = 0x32E                             # three bytes
OFF_KIND = 0x334                              # the kind word
OFF_COMP = 0x338                              # the composite slot
OFF_NEXT = 0x34C                              # the list link
WORD_COUNT = 4
BYTE_COUNT = 3
FILL_ROUNDS = 16
KIND_VALUES = (1, 2)                          # what the four call sites push
TYPE_VALUES = (0xC, 0x12)
CALL_LIMIT = 200000
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def _u32(value):
    return value & 0xFFFFFFFF


def _reg(e, name):
    constant = {"ECX": UC_X86_REG_ECX, "EDX": UC_X86_REG_EDX}[name]
    return _u32(e.mu.reg_read(constant))


def pattern(size, seed):
    """A block with no zero byte in it, so a field left out shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def wide(text, seed):
    """A wide string: the units of `text` and a terminator, then filler."""
    body = bytearray()
    for char in text.encode("utf-16-le"):
        body += bytes((char, 0))
    body += b"\0\0"
    body += pattern(SOURCE_SIZE - len(body), seed)
    return bytes(body[:SOURCE_SIZE])


class Rig:
    """One emulator for many runs; the helpers are the oracle's and the body
    runs as game.exe wrote it."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.answers = {}

    def install(self):
        m = self.machine
        m.hook(ALLOC, self.alloc, 2)
        m.hook(NARROW, self.narrow, 1)
        m.hook(WIDE_COPY, self.wide, 0)
        m.hook(COMPOSITE_NEW, self.composite, 4)
        m.hook(LAYER_SET, self.layer, 2)
        m.hook(FRAME_SET, self.frame, 2)
        m.hook(MODE_SET, self.mode, 0)
        m.hook(DRAW, self.draw, 0)

    def alloc(self, e):
        self.trace.append(("alloc", _reg(e, "ECX"), _reg(e, "EDX"),
                           _u32(e.arg(0)), _u32(e.arg(1))))
        return self.answers["alloc"]

    def narrow(self, e):
        self.trace.append(("narrow", _reg(e, "ECX"), _reg(e, "EDX"), _u32(e.arg(0))))
        return 0

    def wide(self, e):
        self.trace.append(("wide", _reg(e, "ECX"), _reg(e, "EDX")))
        return 0

    def composite(self, e):
        self.trace.append(("composite", _u32(e.arg(0)), _u32(e.arg(1)),
                           _u32(e.arg(2)), _u32(e.arg(3))))
        return self.answers["composite"]

    def layer(self, e):
        self.trace.append(("layer", _u32(e.arg(0)), _u32(e.arg(1))))
        return 0

    def frame(self, e):
        self.trace.append(("frame", _u32(e.arg(0)), _u32(e.arg(1))))
        return 0

    def mode(self, e):
        self.trace.append(("mode", _reg(e, "ECX"), _reg(e, "EDX")))
        return 0

    def draw(self, e):
        self.trace.append(("draw",))
        return 0

    def setup(self, cfg):
        """The patterned block, the chain already on the list, the globals."""
        m = self.machine
        m.mu.mem_write(ENTRY, pattern(ENTRY_SIZE, cfg["seed"]))
        for index in range(CHAIN_MAX):
            m.mu.mem_write(CHAIN + index * CHAIN_NODE,
                           pattern(CHAIN_NODE, cfg["seed"] + 0x1000 + index))
        for index in range(CHAIN_MAX):
            m.w32(CHAIN + index * CHAIN_NODE + OFF_NEXT, 0)
        for index in range(cfg["chain"]):
            link = CHAIN + (index + 1) * CHAIN_NODE if index + 1 < cfg["chain"] else 0
            m.w32(CHAIN + index * CHAIN_NODE + OFF_NEXT, link)
        m.mu.mem_write(NAME_SRC, wide("Hero", cfg["seed"] + 0x2000))
        m.mu.mem_write(TEXT_SRC, wide("Lv 12", cfg["seed"] + 0x3000))
        m.mu.mem_write(COMP_BLOCK, pattern(COMP_SIZE, cfg["seed"] + 0x4000))
        m.w32(HEAD_SLOT, CHAIN if cfg["chain"] else 0)
        m.w32(COUNT_SLOT, cfg["count"])

    def run(self, cfg):
        """The events, the answer and the memory the run leaves."""
        machine = self.machine
        self.trace = []
        self.answers = {"alloc": ENTRY, "composite": COMP_BLOCK}
        self.setup(cfg)
        answer = machine.call(FUNC, cfg["name_src"], cfg["text_src"], cfg["kind"],
                              cfg["type"], limit=CALL_LIMIT)
        state = {"entry": machine.read(ENTRY, ENTRY_SIZE),
                 "head": machine.r32(HEAD_SLOT), "count": machine.r32(COUNT_SLOT)}
        state["chain"] = tuple(machine.r32(CHAIN + i * CHAIN_NODE + OFF_NEXT)
                               for i in range(CHAIN_MAX))
        return {"events": tuple(self.trace), "answer": answer, "state": state}


class CaseFailure(Exception):
    """One case that does not match the model."""


def build(machine, seed, **overrides):
    """A case: the two strings, the kind, the type, the chain and the count."""
    rng = random.Random(seed)
    cfg = {"seed": seed, "name_src": NAME_SRC, "text_src": TEXT_SRC,
           "entry": ENTRY, "composite": COMP_BLOCK}
    cfg.update(overrides)
    cfg.setdefault("kind", rng.choice(KIND_VALUES))
    cfg.setdefault("type", rng.choice(TYPE_VALUES))
    cfg.setdefault("chain", rng.randrange(CHAIN_MAX))
    cfg.setdefault("count", rng.getrandbits(32))
    return cfg


def model(cfg, claim=None):
    """The events, the answer and the memory the run should leave; a claim
    plants one wrong rule the real code has to break."""
    events = []
    block = bytearray(pattern(ENTRY_SIZE, cfg["seed"]))
    kind, kind_type = cfg["kind"], cfg["type"]

    def put(offset, value, width):
        block[offset:offset + width] = value.to_bytes(width, "little")

    size = ALLOC_SIZE
    if claim == "alloc_size_wrong":
        size -= 0x10
    line = ALLOC_LINE
    if claim == "alloc_line_wrong":
        line -= 1
    events.append(("alloc", size, ALLOC_FILE, line, 0))

    if claim != "narrow_dropped":
        dest = ENTRY + OFF_NAME
        if claim == "narrow_dst_off":
            dest += 4
        capacity = NAME_CAPACITY
        if claim == "narrow_capacity_wrong":
            capacity //= 2
        events.append(("narrow", dest, cfg["name_src"], capacity))

    if claim != "wide_dropped":
        dest = ENTRY + OFF_TEXT
        if claim == "wide_dst_off":
            dest -= 4
        events.append(("wide", dest, cfg["text_src"]))

    if claim != "zero_block_dropped":
        for offset in range(OFF_FACE, OFF_FACE + 0x20, 4):
            put(offset, 0, 4)

    if claim != "type_byte_dropped":
        put(OFF_TYPE, kind_type, 1)

    if claim != "words_dropped":
        for index in range(WORD_COUNT):
            put(OFF_WORDS + index * 2, 0, 2)

    if claim != "bytes_dropped":
        for index in range(BYTE_COUNT):
            put(OFF_BYTES + index, 0, 1)

    put(OFF_COMP, 0, 4)
    put(OFF_NEXT, 0, 4)

    rounds = FILL_ROUNDS
    if claim == "tint_fill_short":
        rounds -= 1
    for index in range(rounds):
        if claim != "zero_block_dropped":
            put(OFF_FACE + index, 0, 1)
        if claim != "tint_fill_dropped":
            put(OFF_TINT + index, 0xFF, 1)

    if claim != "face_flag_dropped":
        put(OFF_FACE + 1, 1, 1)

    portrait = kind_type
    if claim == "composite_class_wrong":
        portrait = kind
    mode = MODE_VALUE
    if claim == "composite_mode_wrong":
        mode -= 1
    events.append(("composite", portrait, mode, ENTRY + OFF_FACE, ENTRY + OFF_TINT))

    composite = cfg["composite"]
    put(OFF_COMP, composite, 4)
    kind_at = OFF_KIND
    if claim == "kind_slot_off":
        kind_at -= 4
    put(kind_at, kind, 4)

    if claim != "layer_dropped":
        index = 1 if claim == "layer_index_wrong" else 0
        events.append(("layer", composite, index))
    events.append(("frame", composite, 0))
    mode_value = MODE_VALUE
    if claim == "mode_value_wrong":
        mode_value += 1
    events.append(("mode", composite, mode_value))

    head = CHAIN if cfg["chain"] else 0
    chain = [0] * CHAIN_MAX
    for index in range(cfg["chain"]):
        chain[index] = CHAIN + (index + 1) * CHAIN_NODE if index + 1 < cfg["chain"] else 0
    if head == 0:
        if claim != "head_write_dropped":
            head = ENTRY
    elif claim == "link_at_head":
        head = ENTRY
    else:
        node = head
        while chain[(node - CHAIN) // CHAIN_NODE]:
            node = chain[(node - CHAIN) // CHAIN_NODE]
        chain[(node - CHAIN) // CHAIN_NODE] = ENTRY

    count = cfg["count"]
    slot = COUNT_SLOT + 4 if claim == "count_slot_wrong" else COUNT_SLOT
    if claim != "count_bump_dropped":
        if slot == COUNT_SLOT:
            count = _u32(count + 1)

    if claim != "draw_dropped":
        events.append(("draw",))
    answer = 0 if claim == "answer_wrong" else 1
    state = {"entry": bytes(block), "head": head, "count": count,
             "chain": tuple(chain)}
    return events, answer, state


def verify(rig, cfg, machine, claim=None):
    events, answer, want = model(cfg, claim)
    got = rig.run(cfg)
    if got["events"] != tuple(events):
        raise CaseFailure(f"events {list(got['events'])} want {list(events)}")
    if got["answer"] != answer:
        raise CaseFailure(f"answer got=0x{got['answer']:08x} want=0x{answer:08x}")
    for name in ("head", "count"):
        if got["state"][name] != want[name]:
            raise CaseFailure(f"{name} got=0x{got['state'][name]:08x} "
                              f"want=0x{want[name]:08x}")
    for index, (seen, expected) in enumerate(zip(got["state"]["chain"], want["chain"], strict=True)):
        if seen != expected:
            raise CaseFailure(f"chain {index} got=0x{seen:08x} want=0x{expected:08x}")
    if got["state"]["entry"] != want["entry"]:
        at = next(i for i, (a, b) in enumerate(zip(got["state"]["entry"], want["entry"], strict=True))
                  if a != b)
        raise CaseFailure(f"entry byte 0x{at:03x} got=0x{got['state']['entry'][at]:02x} "
                          f"want=0x{want['entry'][at]:02x}")


FIXED = (
    ("empty_list", dict(chain=0)),
    ("one_link", dict(chain=1)),
    ("two_links", dict(chain=2, kind=2, type=0x12)),
    ("three_links", dict(chain=3, kind=1, type=0xC)),
    ("count_zero", dict(chain=1, count=0)),
    ("count_high", dict(chain=2, count=0x7FFFFFFF)),
    ("type_high", dict(chain=0, type=0xFF, kind=0)),
    ("kind_two", dict(chain=1, kind=2, type=0x12)),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("alloc_size_wrong", "alloc_line_wrong", "narrow_capacity_wrong",
                  "narrow_dropped", "wide_dst_off", "zero_block_dropped",
                  "type_byte_dropped", "words_dropped", "tint_fill_short",
                  "face_flag_dropped", "kind_slot_off", "composite_class_wrong",
                  "composite_mode_wrong", "layer_dropped", "mode_value_wrong",
                  "head_write_dropped", "link_at_head", "count_bump_dropped",
                  "draw_dropped", "answer_wrong")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()