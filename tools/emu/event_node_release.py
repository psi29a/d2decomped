# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00540cd0 (event_node_release) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python event_node_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00540cd0

FUN_00540cd0 releases one event node: ESI the node, EDI game, no stack word,
and it ends in a plain `ret` after saving EBX. game-frontier.md documents the
manager at [game+0xb8]: a 0xa20-byte block holding this frame's bucket at +0,
per-class timed-list heads from +4 on (64 buckets each, class through the dword
table 0x6e0b9c), untimed heads at +0xa04 + class * 4, the walk's next node at
+0xa18 and the node blocks at +0xa1c. A node is 0x30 bytes: flags word at +2
(1 running, 2 free, 4 untimed, 8 removed while running), frame at +4 (-1 untimed
else a bucket encoding with a sign flag in bit 31), owner unit at +8, class
index at +0x10, next/previous at +0x1c/+0x20 and the owner-list next/previous
at +0x24/+0x28.

The body:

* A flags word with bit 0 set takes bit 3 added (state | 8) and returns at once
  — EAX ends on that value; nothing else runs.
* Otherwise, when the walk pointer at mgr+0xa18 is this node it advances to
  node->next, then the +0x1c/+0x20 list is unwoven: with a previous node the
  predecessor's next takes this node's next; without one the head slot this
  node owned (the untimed slot for frame -1, else the timed bucket head at
  mgr+(table[class]*64+bucket)*4+4, bucket decoded from the signed low bits of
  +4 exactly like unit_class_bucket_addr) takes next. When a next node exists
  its previous takes this node's previous; when it does not and frame is not -1
  the slot at mgr+0x504+(table[class]*64+bucket)*4 — the shape of
  unit_class_bucket_addr with base 0x504 — holds this node only when the slot
  equals it, and then it takes previous.
* An owner unit (node +8) unwinds the owner list: next->previous = previous,
  previous->next = next, and with no previous the null-safe setter FUN_00553970
  stores next into [owner+0xdc] — including when next is zero.
* The node returns to its block's free chain ([block+0x7080]): next = old head,
  previous = 0, the head becomes the node, and the flags word takes exactly 2.
  EAX ends on the block pointer read from mgr+0xa1c.

The oracle plants a fake manager block over a zeroed guard (a flagged bucket
can decode to a negative slot index), fake neighbour nodes whose patterns make
patterns that mark any missed write as a mismatch, and runs the setter for
real; each run compares the node images, the watched manager words and the
final registers against an instruction-level transcription. Twelve planted model defects are each caught by
that run at the default count and at `--count 1`.
"""

import argparse
import hashlib
import os
import random
import struct
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI,
    UC_X86_REG_ESP, UC_X86_REG_EIP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x540CD0
SETTER = 0x553970                    # the null-safe head setter, runs for real
TABLE = 0x6E0B9C                     # unit type → event class (game-frontier.md)

# node fields (game-frontier.md lines 29-36)
N_STATE = 0x2                        # flags word: 1 running, 2 free, 4 untimed, 8 removed
N_KIND = 0x4                         # frame word: -1 untimed else the bucket encoding
N_OWNER = 0x8                        # the owner unit's pointer (its head slot lives at +0xdc)
N_CLASS = 0x10                       # class index into TABLE
N_NEXT = 0x1C
N_PREV = 0x20
N_ONEXT = 0x24                       # the owner list, previous at +0x28
N_OBACK = 0x28
NODE_N = 0x30

# manager block fields (game-frontier.md lines 26-33; unit_class_bucket_addr)
M_UNT = 0xA04                        # untimed head, one dword per class
M_HEAD = 0x4                         # timed head base: +4 + (class*64+bucket)*4
M_TAIL = 0x504                       # the second array, same shape as unit_class_bucket_addr
M_A18 = 0xA18                        # the walk's next node
M_A1C = 0xA1C                        # the node blocks
M_FREE = 0x7080                      # one block's free-chain head word
GAME_MGR = 0xB8
UNIT_BLOCK = 0xF0                    # covers +0xdc, the owner's head slot
UNIT_HEAD = 0xDC

GUARD_N = 0x400                      # zeroed space below mgr: a negative decode lands there
CALL_LIMIT = 100_000

STALE_WORD = 0xC3C3_C3C3             # what untouched watch words carry before the call
EBX_IN = 0x0BAD_BEEF
BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # the harness's return-address slot
ESP_OUT = BASE                        # what a plain ret leaves after this no-arg call

MUTATIONS = (
    "early_return_state_not_or_8",    # bit 0 does not pick up bit 3 on the early path
    "head_advance_skipped",           # the walk pointer keeps pointing at a released node
    "prev_link_missing",              # the predecessor's next is not rewritten
    "untimed_head_slot_missed",       # an untimed head slot keeps pointing at the node
    "timed_head_kind_undecoded",      # the signed bucket decode is skipped
    "tail_match_dropped",             # the 0x504 slot is rewritten without the equality test
    "next_backpatch_missing",         # the successor's previous is not rewritten
    "owner_next_patch_missing",       # an owner-list node is not patched on either side
    "owner_promotion_skipped",        # the setter does not run when previous is null
    "free_chain_prev_not_cleared",    # the node keeps its previous pointer in the free chain
    "free_chain_self_link",           # the node's next becomes the node instead of the old head
    "state_word_left",                # the flags word keeps its old value instead of 2
)

Kind = -1                            # the untimed frame word (0xFFFF_FFFF when unsigned)


Case = namedtuple("Case", ("index", "shape", "n", "p_node", "q_node", "owner", "x_onext",
                           "x_oprev", "guard", "mgr", "blk", "game", "a18_other", "cls_base",
                           "images", "watch", "nxt", "prv", "onext_val", "oprev_val",
                           "old_head_val"))


Shape = namedtuple("Shape", ("early", "state", "kind", "cls_idx", "has_prev", "has_next",
                             "a18_is_node", "tail_is_node", "owner_spec", "old_head"))


def pattern(seed, length):
    """A deterministic byte run so an untouched word or node shows up as a mismatch."""
    return bytes((seed * 37 + i * 11) & 0xFF for i in range(length))


def fake_node(machine, seed):
    a = machine.alloc(NODE_N)
    machine.mu.mem_write(a, pattern(seed, NODE_N))
    return a


def w32_img(img, offset, value):
    struct.pack_into("<I", img, offset, value & 0xFFFF_FFFF)


def decode_kind(kind, undecoded=False):
    """The signed low-bits decode of a frame word, or the raw masked word when undecoded."""
    v = kind & 0x8000_003F
    if undecoded or v < 0x8000_0000:
        return v & 0xFFFF_FFFF
    v = ((v - 1) & 0xFFFF_FFFF) | 0xFFFFFFC0
    return (v + 1) & 0xFFFF_FFFF


def build_case(machine, index, shape):
    """One case: the manager over its guard, the fake nodes and the watched words."""
    guard = machine.alloc(GUARD_N)                     # zeroed by alloc
    mgr = machine.alloc(0xA20)                         # the event list manager block
    blk = machine.alloc(0x7088)                        # one node block; free head at +0x7080
    game = machine.alloc(0xC0)                         # covers [game+0xb8]
    n = fake_node(machine, 0x11 + index * 3)
    p_node = fake_node(machine, 0x29 + index * 3) if shape.has_prev else 0
    q_node = fake_node(machine, 0x5D + index * 3) if shape.has_next else 0

    owner = x_onext = x_oprev = 0
    if shape.owner_spec:
        owner = machine.alloc(UNIT_BLOCK)
        machine.mu.mem_write(owner, pattern(0xB5 + index, UNIT_BLOCK))
    if shape.owner_spec == "mid":
        x_onext = fake_node(machine, 0x71 + index * 3)
        x_oprev = fake_node(machine, 0x93 + index * 3)
    elif shape.owner_spec == "promote":
        x_onext = fake_node(machine, 0xA5 + index * 3)

    cls_base = machine.r32(TABLE + 4 * shape.cls_idx) & 0xFFFF_FFFF
    nxt = q_node                                       # node->next before the call
    prv = p_node                                       # node->prev before the call
    old_head_val = fake_node(machine, 0xC7 + index * 3) if shape.old_head else 0
    onext_val = x_onext
    oprev_val = x_oprev

    machine.w32(game + GAME_MGR, mgr)
    machine.w32(mgr + M_A1C, blk)
    machine.w32(blk + M_FREE, old_head_val)
    a18_value = n if shape.a18_is_node else guard + 0x200
    machine.w32(mgr + M_A18, a18_value)

    images = {}
    for addr, size in ((n, NODE_N), (p_node, NODE_N), (q_node, NODE_N), (owner, UNIT_BLOCK),
                       (x_onext, NODE_N), (x_oprev, NODE_N)):
        if addr:
            images[addr] = bytearray(machine.read(addr, size))

    # the node's semantic fields sit on top of its pattern
    struct.pack_into("<H", images[n], N_STATE, shape.state & 0xFFFF)
    w32_img(images[n], N_KIND, shape.kind)
    w32_img(images[n], N_OWNER, owner)
    w32_img(images[n], N_CLASS, shape.cls_idx)
    w32_img(images[n], N_NEXT, nxt)
    w32_img(images[n], N_PREV, prv)
    if owner:
        w32_img(images[n], N_ONEXT, onext_val)
        w32_img(images[n], N_OBACK, oprev_val)

    # the slots this shape watches, with their initial values
    # the old head is watched too, so each run re-plants it and a mutant pass reads
    # the same stale input rather than the previous run's free-chain push
    watch = {mgr + M_A18: a18_value, mgr + M_A1C: blk, blk + M_FREE: old_head_val}
    if shape.kind != Kind:
        decoded = decode_kind(shape.kind)
        head_addr = (mgr + (cls_base * 0x40 + decoded) * 4 + M_HEAD) & 0xFFFF_FFFF
        tail_addr = (mgr + M_TAIL + (cls_base * 0x40 + decoded) * 4) & 0xFFFF_FFFF
        watch[head_addr] = STALE_WORD
        watch[tail_addr] = n if shape.tail_is_node else STALE_WORD
    else:
        watch[mgr + M_UNT + 4 * cls_base] = n          # the untimed slot holds this node
    return Case(index, shape, n, p_node, q_node, owner, x_onext, x_oprev, guard, mgr, blk,
                game, guard + 0x200, cls_base, images, watch, nxt, prv, onext_val, oprev_val,
                old_head_val)


def simulate(case, mutation=None):
    """A transcription of the instructions against a copy of the planted memory."""
    shape = case.shape
    w = dict(case.watch)
    img = {addr: bytearray(data) for addr, data in case.images.items()}
    n_img = img[case.n]
    kind = shape.kind

    if shape.state & 1:                                # the early path adds bit 3 and returns
        new_state = (shape.state | 8) & 0xFFFF
        if mutation != "early_return_state_not_or_8":
            struct.pack_into("<H", n_img, N_STATE, new_state)
        return {"watch": w, "img": img, "eax": new_state}

    nxt = case.nxt
    prv = case.prv
    mgr = case.mgr
    cls_base = case.cls_base
    undecoded = mutation == "timed_head_kind_undecoded"

    if w.get(mgr + M_A18, 0) == case.n and mutation != "head_advance_skipped":
        w[mgr + M_A18] = nxt                           # the walk pointer steps past this node

    if prv != 0:                                       # unwoven at the predecessor instead
        if case.p_node and mutation != "prev_link_missing":
            w32_img(img[case.p_node], N_NEXT, nxt)
    elif kind == Kind:                                 # an untimed head slot takes next outright
        if mutation != "untimed_head_slot_missed":
            w[mgr + M_UNT + 4 * cls_base] = nxt
    else:
        addr = (mgr + (cls_base * 0x40 + decode_kind(kind, undecoded)) * 4 + M_HEAD) & 0xFFFF_FFFF
        if mutation != "untimed_head_slot_missed":     # the head-slot store is this path's only one
            w[addr] = nxt

    if nxt != 0:                                       # a successor exists: back-patch it
        if case.q_node and mutation != "next_backpatch_missing":
            w32_img(img[case.q_node], N_PREV, prv)
    elif kind != Kind:
        tail_addr = (mgr + M_TAIL + (cls_base * 0x40 + decode_kind(kind, undecoded)) * 4) & 0xFFFF_FFFF
        holds = w.get(tail_addr, STALE_WORD) == case.n or mutation == "tail_match_dropped"
        if holds:
            w[tail_addr] = prv

    if case.owner:                                     # the owner list unwinds too
        onext, oprev = case.onext_val, case.oprev_val
        if onext and mutation != "owner_next_patch_missing":
            w32_img(img[case.x_onext], N_OBACK, oprev)
        if oprev == 0:
            if mutation != "owner_promotion_skipped":
                w[case.owner + UNIT_HEAD] = onext      # the setter runs even for a zero next
                struct.pack_into("<I", img[case.owner], UNIT_HEAD, onext)
        elif mutation != "owner_next_patch_missing":
            w32_img(img[case.x_oprev], N_ONEXT, onext)

    old_head = case.old_head_val                       # back to the block's free chain
    w32_img(n_img, N_NEXT, case.n if mutation == "free_chain_self_link" else old_head)
    if mutation != "free_chain_prev_not_cleared":
        w32_img(n_img, N_PREV, 0)
    w[case.blk + M_FREE] = case.n
    if mutation != "state_word_left":
        struct.pack_into("<H", n_img, N_STATE, 2)
    return {"watch": w, "img": img, "eax": case.blk}


def check(number, machine, rig, case, mutation):
    """Plant, run the real code and demand agreement."""
    machine.mu.mem_write(case.guard, bytes(GUARD_N))
    for addr, data in case.images.items():
        machine.mu.mem_write(addr, bytes(data))
    for addr, value in case.watch.items():
        machine.w32(addr, value)
    want = simulate(case, mutation)
    machine.call(ADDR, regs={"ebx": EBX_IN, "esi": case.n, "edi": case.game}, limit=CALL_LIMIT)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"case {number}: the call did not return to the magic")
    for addr, value in sorted(want["watch"].items()):
        got = machine.r32(addr)
        if got != value & 0xFFFF_FFFF:
            raise SystemExit(f"case {number}: word at {addr:#x} is {got:#x}, want {value & 0xFFFF_FFFF:#x}")
    for addr, data in sorted(want["img"].items()):
        got = machine.read(addr, len(data))
        if got != bytes(data):
            raise SystemExit(f"case {number}: the image at {addr:#x} differs "
                             f"(got {got.hex()}, want {bytes(data).hex()})")
    for name, register, expected in (("eax", UC_X86_REG_EAX, want["eax"]),
                                     ("esp", UC_X86_REG_ESP, ESP_OUT),
                                     ("ebp", UC_X86_REG_EBP, 0),
                                     ("ebx", UC_X86_REG_EBX, EBX_IN),
                                     ("esi", UC_X86_REG_ESI, case.n),
                                     ("edi", UC_X86_REG_EDI, case.game)):
        got = machine.mu.reg_read(register)
        if got != expected:
            raise SystemExit(f"case {number}: final {name.upper()} is {got:#x}, want {expected:#x}")


EARLY_STATES = (1, 3, 5, 9)
RELEASE_STATES = (0, 2, 4)
FLAGGED_KINDS = tuple(0x8000_0000 + v for v in (0, 1, 20, 42, 63))


def fixed_cases(machine):
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        build_case(machine, 0, Shape(True, 3, 5, 1, True, True, False, False, "mid", False)),
        build_case(machine, 1, Shape(False, 0, 5, 1, True, True, False, False, "mid", True)),
        build_case(machine, 2, Shape(False, 4, 9, 2, True, False, True, True, None, True)),
        build_case(machine, 3, Shape(False, 2, 7, 3, True, False, False, False, None, True)),
        build_case(machine, 4, Shape(False, 0, Kind, 0, False, True, True, False, None, True)),
        build_case(machine, 5, Shape(False, 4, 0x8000_002A, 3, False, True, False, False,
                                      "promote", False)),
        build_case(machine, 6, Shape(False, 2, 15, 4, False, False, False, True, "solo", True)),
    ]


def random_case(machine, rng, index):
    """A random draw from the same pools."""
    early = rng.randrange(7) == 0
    state = rng.choice(EARLY_STATES if early else RELEASE_STATES)
    kind = rng.choice((Kind, rng.randrange(64), rng.choice(FLAGGED_KINDS)))
    owner_spec = rng.choice((None, "mid", "promote", "solo"))
    return build_case(machine, index, Shape(
        early, state, kind, rng.randrange(5), rng.randrange(2) == 0, rng.randrange(2) == 0,
        rng.randrange(2) == 0, rng.randrange(2) == 0, owner_spec, rng.randrange(2) == 0))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases run regardless)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    cases = fixed_cases(machine)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(random_case(machine, rng, len(cases)))

    for number, case in enumerate(cases):
        check(number, machine, None, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (event_node_release)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, machine, None, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()