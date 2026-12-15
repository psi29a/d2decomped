# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00542e10 of game.exe 1.14d, what a room that stops being active keeps of each unit
inside it, against a model written from its disassembly and Ghidra's decompilation.

Run: cd tools/emu && .venv/bin/python inactive_unit_save.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00542e10
# gaps-runs: FUN_00542e30

`FUN_00542e10` (0x542e10..0x542e2f, 32 bytes, **EAX** unit, stack `game`, `RET 4`) is the
entry this oracle models; it falls into `FUN_00542e30` (0x542e30..0x54307a, 587 bytes), the
`JNE` target at 0x542e1c: the body below, minus the type-1
dispatch that collision.md batch 28 already traces in outline. What it adds are the field
offsets that section leaves open.

    PUSH EBP; MOV EBP,ESP; SUB ESP,0x24; PUSH EDI; MOV EDI,EAX      ; EDI = unit
        CMP DWORD [EDI],1; JNE 0x542e30                            ; a type-1 unit parks
            MOV EAX,[EBP+8]; PUSH EAX; MOV EAX,EDI; CALL 0x5421a0  ; and returns

The body asks the unit's room (`FUN_00620bb0`), that room's level id (`FUN_0061a1b0`) and
the act of that level (`FUN_006427f0`, 0..4), then `FUN_00619730` for the two words kept at
`[ebp-0x24]` and `[ebp-0x20]`. Those are the sort key of the list at `game+0xd8 + act*4`:

    one step of the walk, at 0x542e70:
        MOV ECX,[node]; CMP x,ECX; JNE below                       ; node[0] is the key word
            CMP y,[node+4]; JE stop-here                           ; an exact pair reuses it
        CMP x,ECX; JG stop-here                                   ; x above the key: insert before
        MOV ESI,node; MOV EBX,[node+0x14]; TEST/loop               ; else descend, ESI = parent

An exact (x, y) pair reuses the node found there. Any other outcome allocates through
`d2d_alloc_checked` with line 0x22e and stores x at +0, y at +4 and the node it replaces at
+0x14, linked through ESI or into the list head when there was no parent. A type-4 unit then
hands that node to `FUN_00541b10` and stops. The other types build a 0x34-byte record (line
0x244), zeroed, with:

        +0   x          +4   y           +8   the unit type       +c   the class id (unit+4)
        +10  mode       +14  game+0xa8    +18  unit+0xc4          +1c  unit+0xc8
        +20 and +24 by type: a type-0 unit stores its GUID at +0x20. A type-2 object first
             goes through d2d_objects_row(unit+4), whose row bytes +0x109 zero with +0x141
             nonzero move the unit's mode word to 2 before it is stored; then FUN_00621b00
             splits the record — a zero answer takes the GUID at +0x20 for class ids 0x3b,
             0x3c and 0x64 or the spark byte unit+0x78 at +0x24, while a nonzero answer
             splits two FUN_005415a0 answers into +0x20 (high half) and +0x24 (low word).
             Other types store only the mode word.
        +28  the byte at unit+0x14 + 4, +2c unit+0xb8, +30 the node's old record head

The tail stores the flags words, pushes the record onto `node+0x10` and returns. EAX is a
a leftover of the type dispatch here, so the oracle compares memory state. The record's
own x and y come from the unit's path (`unit+0x2c`): types 2, 4 and 5 read the static words
at +0xc and +0x10, other types use `path_get_x`/`path_get_y`, which run as game.exe's own
code here, or zero when there is no path.

Each case builds a unit, a game, a path and an objects row, plants nodes for one act's list
and runs the real bytes with those helpers stubbed (each answer from the case, each call
logged). It compares the allocations' bytes and lines, the five list words at `game+0xd8`,
the planted nodes' bytes after the link step, the unit buffer, ESP and the call log against
a model. The alloc stub bump-allocates like emu.alloc and records its file pointer, line and
size; the model reads back the addresses the run handed out, so contents are compared with
concrete pointers on both sides. `--mutation-check` plants one defect at a time in the
model: key_words_swapped, parent_link_dropped, node_chain_dropped, mode_word_dropped,
flags_order_swapped, frame_word_dropped, spark_from_mode and item_handoff_gets_unit.

`d2d` has no port of this file (collision.md batch 28 traces it; not compared here).
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EAX, UC_X86_REG_ESP)

import emu

FUNC = 0x542E10
BLOCK = 0x542E30          # the JNE target at 0x542e1c: the body minus the type-1 dispatch
NAME = "inactive_unit_save"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M = 0xFFFFFFFF

UNIT_ROOM = 0x620BB0      # unit_room(unit): the room pointer, a null unit asserts line 0x896
ROOM_LEVEL_ID = 0x61A1B0  # room_level_id(room)
LEVEL_ACT_INDEX = 0x6427F0  # level_act_index(level id), 0..4
ROOM_COORDS = 0x619730    # writes the two key words at its out pointer
ALLOC_CHECKED = 0x40B430  # d2d_alloc_checked(file, line, zero); the size arrives in EDX
ITEM_HANDOFF = 0x541B10   # what a type-4 unit's node goes to
MONSTER_PARK = 0x5421A0   # what a type-1 unit goes to, with the game word
OBJECTS_ROW = 0x640E90    # d2d_objects_row(class id)
TXT_FLAG = 0x621B00       # the object flag that splits the shrine halves
SHRINE_HALF = 0x5415A0    # the timer packing, called twice for a flagged object

UNIT_SIZE = 0xD0
GAME_SIZE = 0xE0
ROW_SIZE = 0x180
PATH_SIZE = 0x20
OBJ_SIZE = 8              # the unit+0x14 target whose +4 byte is read
ROOM_SIZE = 16
LIST_WORDS = 5            # one head word per act at game+0xd8
ACT_FIELD = 0xD8
FRAME_WORD = 0xA8
NODE_LINE = 0x22E
RECORD_LINE = 0x244
NODE_SIZE = 0x18          # the node, from line 0x22e
RECORD_SIZE = 0x34        # the record, from line 0x244
CLASS_IDS = (0x3B, 0x3C, 0x64)   # classes that take a GUID instead of a spark byte
ROW_A_OFF = 0x109         # the objects-row byte whose zero opens the mode move
ROW_B_OFF = 0x141         # and the one whose nonzero closes it
FILE_STR_VA = 0x6E0BC8    # ".\UNIT\SUnitInactive.cpp", the file both assert lines name

CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
# machine.call leaves RET_MAGIC under the one stack word this function takes
ENTRY = SP_INIT - 8
# both returns are `ret 4`, so the arg word leaves with the return address
ESP_AFTER_RET = ENTRY + 8


def unit_bytes(case, mode):
    """The unit buffer as the call should leave it: its own fields plus a moved mode word."""
    buf = bytearray(UNIT_SIZE)
    struct.pack_into("<I", buf, 0x00, case["kind"])
    struct.pack_into("<I", buf, 0x04, case["cls"])
    struct.pack_into("<I", buf, 0x0C, case["guid"])
    struct.pack_into("<I", buf, 0x10, mode)
    struct.pack_into("<I", buf, 0x14, case["obj_ptr"])
    struct.pack_into("<I", buf, 0x2C, case["path_ptr"] or 0)
    buf[0x78] = case["spark"] & 0xFF
    struct.pack_into("<I", buf, 0xB8, case["obj_lvl"] & M)
    struct.pack_into("<I", buf, 0xC4, case["flags"][0] & M)
    struct.pack_into("<I", buf, 0xC8, case["flags"][1] & M)
    return bytes(buf)


def fixed_cases():
    """Hand-picked cases: each type with a list that makes the walk take one of its shapes."""
    base = dict(room_word=0x777, level_id=5, halves=(0x12345678, 0x9ABCDEF0), row=(0, 1), txt=0,
                frame=0xBEEF, obj_byte=0x5C)
    cases = []

    def add(**over):
        cases.append({**base, **over})

    add(kind=0, cls=7, mode=3, guid=0x1234ABCD, spark=0x2A, obj_lvl=0x11, flags=(0x100, 0x200),
        act=2, key=(40, 96), static=False, nodes=((5, 5), (9, 9)), path=True)             # a player
    add(kind=4, cls=0x3B, mode=1, guid=0, spark=0, obj_lvl=0, flags=(0, 0), act=0,
        key=(5, 5), static=True, nodes=((5, 5),), path=False)                              # an item
    add(kind=2, cls=0x64, mode=1, guid=0, spark=9, obj_lvl=3, flags=(7, 8), act=1,
        key=(9, 9), static=True, nodes=((5, 5), (9, 9)), path=True, txt=1)                 # an object
    add(kind=6, cls=0x3C, mode=2, guid=0, spark=0, obj_lvl=0, flags=(0, 0), act=4,
        key=(-3, 7), static=False, nodes=((0, 0), (1, 1), (9, 9)), path=False)              # to the tail
    add(kind=3, cls=0x20, mode=0, guid=1, spark=4, obj_lvl=0, flags=(9, 9), act=3,
        key=(9, 9), static=False, nodes=((9, 9), (0, 0)), path=True)                        # exact match
    add(kind=1, cls=2, mode=0, guid=0, spark=0, obj_lvl=0, flags=(0, 0), act=3, key=(0, 0),
        static=False, nodes=(), path=False)                                                # parks
    add(kind=2, cls=0x10, mode=0, guid=0, spark=0xAB, obj_lvl=0, flags=(0, 0), act=2,
        key=(9, 9), static=True, nodes=((5, 5), (9, 9)), path=True, txt=0)                 # spark byte
    return cases


def make_case(rng):
    kind = rng.randrange(0, 7)
    nodes = [(rng.randrange(-8, 24), rng.randrange(0, 128)) for _ in range(rng.randrange(0, 4))]
    key = (rng.choice((-3, -1, 0, 5, 9, 23)), rng.choice((0, 7, 64, 96, 127))) \
        if rng.getrandbits(2) else (rng.randrange(-8, 24), rng.randrange(0, 128))
    return dict(kind=kind, cls=rng.choice(CLASS_IDS + (rng.randrange(0, 0x100),)),
                mode=rng.randrange(0, 3), guid=rng.getrandbits(32), spark=rng.randrange(0, 256),
                obj_lvl=rng.getrandbits(24), flags=(rng.getrandbits(16), rng.getrandbits(16)),
                act=rng.randrange(0, LIST_WORDS), key=key, static=kind in (2, 4, 5), nodes=nodes,
                path=kind in (2, 4, 5) or bool(rng.getrandbits(1)), room_word=rng.getrandbits(24) | 1,
                level_id=rng.getrandbits(8), halves=(rng.getrandbits(32), rng.getrandbits(16)),
                row=(rng.randrange(0, 2), rng.randrange(0, 2)), txt=rng.randrange(0, 2),
                frame=rng.getrandbits(32), obj_byte=rng.randrange(0, 256))


def spot_of(case, mutation=None):
    """Where the walk lands: reuse on an exact pair, else insert before a node or at the tail.

    The walk runs from the act's head down the +0x14 links, so it visits case["nodes"] reversed.
    It stops on the first node whose key equals ours (reuse) or is below ours (insert in front),
    and falls off the end with the last visited node as the one to link behind the new node.
    """
    x, y = case["key"]
    if mutation == "key_words_swapped":
        x, y = y, x
    chain = list(reversed(case["nodes"]))
    for index, (node_x, node_y) in enumerate(chain):
        if x == node_x and y == node_y:
            return {"reuse": index, "before": None, "prev": index - 1}
        if node_x < x:
            return {"reuse": None, "before": index, "prev": index - 1}
    return {"reuse": None, "before": None, "prev": len(chain) - 1}


def mode_of(case):
    """The mode word the record stores: a type-2 object moves to 2 on two row bytes."""
    if case["kind"] == 2 and case["mode"] == 1 and case["row"][0] == 0 and case["row"][1] != 0:
        return 2
    return case["mode"]


def path_coords(case):
    """The x and y the record stores, from the unit's path or nothing."""
    if not case["path"]:
        return 0, 0
    if case["kind"] in (2, 4, 5):
        return case["static_x"], case["static_y"]
    return case["dyn_x"], case["dyn_y"]


def plan(case, ctx, mutation=None):
    """Everything the call should leave behind, given the addresses the run handed out."""
    unit_ptr, game_ptr = ctx["unit"], ctx["game"]
    calls = []
    kind = case["kind"]

    if kind == 1:
        return {"allocs": (), "blocks": (), "planted": ctx["planted_in"], "lists": ctx["lists_in"],
                "unit": unit_bytes(case, case["mode"]), "calls": (("park", unit_ptr, game_ptr),),
                "esp": ESP_AFTER_RET}

    calls += [("room", unit_ptr), ("level_id", ctx["room"]), ("act_index", case["level_id"]),
              ("coords", ctx["room"])]
    x, y = case["key"]
    spot = spot_of(case, mutation)
    allocs, blocks = [], []

    makes_record = kind != 4                             # an item hands its node over before any record
    rec_ptr = ctx["rec_addr"] if makes_record else 0
    chain_addrs = list(reversed(ctx["planted"]))     # head first, the way the walk runs
    target = None                                   # the node that ends up holding this record
    if spot["reuse"] is not None:
        target = chain_addrs[spot["reuse"]]
    else:
        body = bytearray(NODE_SIZE)
        struct.pack_into("<I", body, 0x00, x & M)
        struct.pack_into("<I", body, 0x04, y & M)
        struct.pack_into("<I", body, 0x10, rec_ptr & M)           # the node's newest record
        following = chain_addrs[spot["before"]] if spot["before"] is not None else 0
        if mutation != "node_chain_dropped":
            struct.pack_into("<I", body, 0x14, following & M)
        allocs.append((ctx["file"], NODE_LINE, NODE_SIZE))
        calls.append(("alloc", ctx["file"], NODE_LINE, NODE_SIZE))
        blocks.append(bytes(body))
        target = ctx["new_addr"]

    lists = list(ctx["lists_in"])                          # the walk hands the node to a link...
    planted_out = [bytes(node) for node in ctx["planted_in"]]
    if makes_record and spot["reuse"] is not None:          # a reused node points at its new record
        index = len(planted_out) - 1 - spot["reuse"]
        node = bytearray(planted_out[index])
        struct.pack_into("<I", node, 0x10, rec_ptr & M)
        planted_out[index] = bytes(node)
    if spot["reuse"] is None and mutation != "parent_link_dropped":
        prev = spot["prev"]                                 # -1: the new node lands at the head
        if prev >= 0:                                        # so the node behind it points here now
            index = len(planted_out) - 1 - prev
            node = bytearray(planted_out[index])
            struct.pack_into("<I", node, 0x14, target & M)
            planted_out[index] = bytes(node)
        else:                                                # nothing links in front: the head moves
            lists[case["act"]] = target & M

    if kind == 4:                                          # an item hands its node over and stops
        handed = unit_ptr if mutation == "item_handoff_gets_unit" else target
        calls.append(("handoff", handed))
        return {"allocs": tuple(allocs), "blocks": tuple(blocks), "planted": tuple(planted_out),
                "lists": tuple(lists), "unit": unit_bytes(case, case["mode"]),
                "calls": tuple(calls), "esp": ESP_AFTER_RET}

    allocs.append((ctx["file"], RECORD_LINE, RECORD_SIZE))      # the record comes out first...
    calls.append(("alloc", ctx["file"], RECORD_LINE, RECORD_SIZE))
    mode = mode_of(case)
    rec = bytearray(RECORD_SIZE)
    path_x, path_y = path_coords(case)
    struct.pack_into("<I", rec, 0x00, path_x & M)
    struct.pack_into("<I", rec, 0x04, path_y & M)
    struct.pack_into("<I", rec, 0x08, kind & M)
    struct.pack_into("<I", rec, 0x0C, case["cls"] & M)
    if kind == 2:
        calls.append(("objects_row", ctx["row"], case["cls"]))
        struct.pack_into("<I", rec, 0x28, case["obj_byte"])
        struct.pack_into("<I", rec, 0x2C, case["obj_lvl"] & M)
        calls.append(("txt_flag", unit_ptr))
        if case["txt"]:
            first, second = case["halves"]
            struct.pack_into("<I", rec, 0x20, (first >> 16) & M)
            struct.pack_into("<I", rec, 0x24, second & 0xFFFF)
            calls += [("shrine", game_ptr, unit_ptr), ("shrine", game_ptr, unit_ptr)]
        elif case["cls"] in CLASS_IDS:
            struct.pack_into("<I", rec, 0x20, case["guid"] & M)
        else:
            byte = mode if mutation == "spark_from_mode" else case["spark"]
            rec[0x24] = byte & 0xFF
    elif kind == 0:
        struct.pack_into("<I", rec, 0x20, case["guid"] & M)

    if mode is not None and mutation != "mode_word_dropped":
        struct.pack_into("<I", rec, 0x10, mode & M)
    flags = case["flags"][::-1] if mutation == "flags_order_swapped" else case["flags"]
    struct.pack_into("<I", rec, 0x18, flags[0] & M)
    struct.pack_into("<I", rec, 0x1C, flags[1] & M)
    frame = 0 if mutation == "frame_word_dropped" else case["frame"]
    struct.pack_into("<I", rec, 0x14, frame & M)
    old_record = 0                                          # a fresh node has no earlier record yet
    if spot["reuse"] is not None:
        index = len(ctx["planted_in"]) - 1 - spot["reuse"]
        old_record = int.from_bytes(ctx["planted_in"][index][0x10:0x14], "little")
    struct.pack_into("<I", rec, 0x30, old_record & M)
    blocks.append(bytes(rec))

    unit = unit_bytes(case, mode if mutation != "mode_word_dropped" else case["mode"])
    return {"allocs": tuple(allocs), "blocks": tuple(blocks), "planted": tuple(planted_out),
            "lists": tuple(lists), "unit": unit, "calls": tuple(calls), "esp": ESP_AFTER_RET}


MUTATIONS = ("key_words_swapped", "parent_link_dropped", "node_chain_dropped",
             "mode_word_dropped", "flags_order_swapped", "frame_word_dropped",
             "spark_from_mode", "item_handoff_gets_unit")


class Rig:
    """One emulator with the buffers planted and this file's helpers stubbed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.case = {}
        self.calls = ()
        self.allocs = []
        self.shrine_left = ()
        for addr, fn, nstack in ((UNIT_ROOM, self.on_room, 1), (ROOM_LEVEL_ID, self.on_level, 1),
                                 (LEVEL_ACT_INDEX, self.on_act, 1), (ROOM_COORDS, self.on_coords, 2),
                                 (ALLOC_CHECKED, self.on_alloc, 3), (ITEM_HANDOFF, self.on_handoff, 1),
                                 (MONSTER_PARK, self.on_park, 1), (OBJECTS_ROW, self.on_row, 1),
                                 (TXT_FLAG, self.on_txt, 1), (SHRINE_HALF, self.on_shrine, 1)):
            self.machine.hook(addr, fn, nstack)

    def on_room(self, e):
        self.calls += (("room", e.arg(0)),)
        return self.case["room_ptr"]

    def on_level(self, e):
        self.calls += (("level_id", e.arg(0)),)
        return self.case["level_id"]

    def on_act(self, e):
        self.calls += (("act_index", e.arg(0)),)
        return self.case["act"]

    def on_coords(self, e):
        self.calls += (("coords", e.arg(0)),)
        x, y = self.case["key"]
        e.w32(e.arg(1), x)
        e.w32(e.arg(1) + 4, y)
        return 0

    def on_alloc(self, e):
        size = e.mu.reg_read(UC_X86_REG_EDX)
        addr = self.machine.alloc(size)
        self.calls += (("alloc", e.arg(0), e.arg(1), size),)
        self.allocs.append((e.arg(0), e.arg(1), size, addr))
        return addr

    def on_handoff(self, e):
        self.calls += (("handoff", e.arg(0)),)
        return 0

    def on_park(self, e):
        eax = self.machine.mu.reg_read(UC_X86_REG_EAX)
        self.calls += (("park", eax, e.arg(0)),)
        return 0

    def on_row(self, e):
        self.calls += (("objects_row", self.case["row_ptr"], e.arg(0)),)
        return self.case["row_ptr"]

    def on_txt(self, e):
        self.calls += (("txt_flag", e.arg(0)),)
        return self.case["txt"]

    def on_shrine(self, e):
        half = (e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX))
        self.calls += ((("shrine",) + half),)
        return self.shrine_left.pop()

    def run(self, case):
        machine = self.machine
        self.case = case
        self.calls = ()
        self.allocs = []
        key_x, key_y = case["key"]
        x, y = (key_y, key_x) if False else (key_x, key_y)
        unit = machine.alloc(UNIT_SIZE)
        game = machine.alloc(GAME_SIZE)
        room = machine.alloc(ROOM_SIZE)
        row = machine.alloc(ROW_SIZE)
        obj = machine.alloc(OBJ_SIZE)
        path = None if not case["path"] else machine.alloc(PATH_SIZE)
        self.case.update(room_ptr=room, row_ptr=row, obj_ptr=obj, path_ptr=path)
        unit_view = machine.view("unit", unit)
        unit_view.type = case["kind"]
        unit_view["class"] = case["cls"]
        unit_view.id = case["guid"]
        unit_view.mode = case["mode"]
        unit_view.data = obj
        unit_view.path = path or 0
        unit_view.flags = case["flags"][0]
        unit_view.flags_ex = case["flags"][1]
        machine.w32(unit + 0xB8, case["obj_lvl"])
        machine.w32(unit + 0x78, case["spark"])
        machine.w32(game + FRAME_WORD, case["frame"])
        machine.w32(row + ROW_A_OFF, case["row"][0])
        machine.w32(row + ROW_B_OFF, case["row"][1])
        machine.w32(obj + 4, case["obj_byte"])
        if path is not None:
            machine.w32(path + 0x0C, case["static_x"])
            machine.w32(path + 0x10, case["static_y"])
            machine.w32(path + 0x02, case["dyn_x"])
            machine.w32(path + 0x06, case["dyn_y"])

        planted = []                                        # the nodes of this act's list
        head = 0
        for index in range(LIST_WORDS):
            machine.w32(game + ACT_FIELD + 4 * index, 0xDEAD0000 + index)
        for node_x, node_y in case["nodes"]:
            addr = machine.alloc(NODE_SIZE)
            machine.w32(addr, node_x)
            machine.w32(addr + 4, node_y)
            machine.w32(addr + 0x14, head)                  # the walk links backwards here
            planted.append(addr)
            head = addr
        head_word = planted[-1] if case["nodes"] else 0      # an act with no node holds a null head
        machine.w32(game + ACT_FIELD + 4 * case["act"], head_word)
        lists_before = tuple(machine.r32(game + ACT_FIELD + 4 * index) for index in range(LIST_WORDS))
        planted_before = tuple(machine.read(addr, NODE_SIZE) for addr in planted)

        self.shrine_left = list(reversed(case["halves"]))
        machine.call(FUNC, game, ecx=0x99999999, edx=0x88888888, regs=dict(eax=unit),
                     limit=CALL_LIMIT)

        lists_after = tuple(machine.r32(game + ACT_FIELD + 4 * index) for index in range(LIST_WORDS))
        new_addr = self.allocs[0][3] if self.allocs else None
        node_addr = next((entry[3] for entry in self.allocs if entry[1] == NODE_LINE), None)
        rec_addr = next((entry[3] for entry in self.allocs if entry[1] == RECORD_LINE), None)
        ctx = {"unit": unit, "game": game, "room": room, "row": row, "obj": obj, "path": path,
               "planted": planted, "file": FILE_STR_VA, "new_addr": new_addr,
               "node_addr": node_addr, "rec_addr": rec_addr,
               "lists_in": lists_before, "planted_in": planted_before}
        got = {"allocs": tuple(entry[:3] for entry in self.allocs),
               "blocks": tuple(machine.read(entry[3], entry[2]) for entry in self.allocs),
               "planted": tuple(machine.read(addr, NODE_SIZE) for addr in planted),
               "lists": lists_after, "unit": machine.read(unit, UNIT_SIZE),
               "calls": self.calls, "esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        return got, ctx


def describe(key, got, want):
    if isinstance(got, (bytes, str)) or isinstance(want, (bytes, str)):
        if not isinstance(got, bytes) or not isinstance(want, bytes) or len(got) != len(want):
            return f"{key}: got={got!r} want={want!r}"
        for offset in range(len(want)):
            if got[offset] != want[offset]:
                return (f"{key}: first difference at +0x{offset:x}: "
                        f"got 0x{got[offset]:02x} want 0x{want[offset]:02x}")
    return f"{key}: got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    rig = Rig(exe)
    fixed = fixed_cases()
    rng = random.Random(seed)
    for number in range(1, count + 1):
        case = dict(fixed[number - 1]) if number <= len(fixed) else make_case(rng)
        case.setdefault("static_x", rng.getrandbits(16))
        case.setdefault("static_y", rng.getrandbits(16))
        case.setdefault("dyn_x", rng.getrandbits(16))
        case.setdefault("dyn_y", rng.getrandbits(16))
        got, ctx = rig.run(case)
        want = plan(case, ctx, mutation)
        for key in ("allocs", "blocks", "planted", "lists", "unit", "calls", "esp"):
            if got[key] != want[key]:
                return f"case {number} FUN_{FUNC:08x}: {describe(key, got[key], want[key])}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        parser.error("--exe is required")
    if args.count < 0:
        parser.error("--count must not be negative")
    exe = Path(args.exe)
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not the game.exe 1.14d this oracle reads")
    if args.mutation_check:
        effective = max(args.count, 12)
        baseline = check(exe, args.seed, effective)
        if baseline is not None:
            print(f"FAIL baseline: {baseline}")
            return 1
        for mutation in MUTATIONS:
            found = check(exe, args.seed, effective, mutation)
            if found is None:
                print(f"FAIL mutation {mutation} not caught")
                return 1
            print(f"caught {mutation}: {found}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} {NAME}")
        return 0
    found = check(exe, args.seed, args.count)
    if found is not None:
        print(found)
        return 1
    fixed = len(fixed_cases())
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({min(fixed, args.count)} of them fixed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())