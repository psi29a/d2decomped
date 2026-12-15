# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00574570 (pet_list_flush) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pet_list_flush.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00574570

1. FUN_00574570 (0x574570..0x5746c0, 331 bytes, `RET 0x10`) takes `EAX` the
   owner (its callers pass the player) plus four stack words: a word its callers
   forward from their EDX, a list struct, a spawn flag and a send flag. It walks
   the chain the list struct's head points at, one node per step, and answers
   with the list struct pointer.
2. A node holds its flags at +0, an id at +4, a word at +0xc and its next node
   at +0x14. The list struct holds the head at +0 and two counts at +4 and +8.
3. The spawn flag clear sends the node to `FUN_00574450` and on to the tail.
   Set, the body creates a unit from the id with `FUN_00552f60` (EDX 1), fills
   a seven-dword block whose first word is that id and hands it to
   `FUN_005538d0` with the descriptor `0x574410`, then runs `FUN_00620bb0` on
   the unit and `FUN_0061a270` on the unit with 1 and that answer.
4. The send flag clear runs `FUN_00555600` on the unit and goes to the tail.
   Set, a node whose flags already carry bit 0 goes straight there too;
   otherwise the bit is set, the list struct's head word takes the node, and
   `FUN_00620bb0` on the unit decides whether `FUN_005a7e60`, `FUN_00552fd0`
   and `FUN_005a7c20` run over a frame local. The body then counts the unit
   with `FUN_006637b0`, takes a `0xdb`-byte packet through `FUN_005531c0` under
   the tag `0x6e15d8` and sends it through `FUN_0053e0e0` with the node's word
   and the count's answer.
5. The tail drops both counts by one and frees the node through `FUN_0040b480`
   with the tag `0x6e15d8`, the size `0xe8` and the game's allocator at +0x1c.
   Once the chain is done, a count of 0 at +4 clears the head word.

## The oracle

The thirteen helpers are the oracle's: each records the registers and the stack
words the body passed and answers a scripted value, the two `FUN_00620bb0`
sites drawing from one list so the model knows which answer each saw. A case
builds the owner block, the list struct and the chain of nodes, runs the body
over them and compares the ordered events, the answer and the memory the body
may touch: the three words of the list struct and the flags of each node.
Eighteen planted bugs are checked: the walk stopping after one node, the
destroy call, the `FUN_0061a270` call and the unit done call dropped, a null
unit no longer skipping, the node's bit 0 ignored, the head write dropped, the
`FUN_005a7e60` block kept on a zero answer, its two companions dropped, the
node's word and the packet size dropped, the counts kept or one of them left
alone, the free dropped and its tag wrong, and the head cleared whatever the
count says.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x574570
NAME = "pet_list_flush"

CREATE = 0x552F60            # FUN_00552f60(game, 1, id), ret 4
BLOCK = 0x5538D0             # FUN_005538d0(game, descriptor, block), ret 4
ROOM = 0x620BB0              # FUN_00620bb0(unit), ret 4
AFTER = 0x61A270             # FUN_0061a270(unit, 1, answer), ret 0xc
UNIT_DONE = 0x555600         # FUN_00555600(game, unit)
EXTRA = 0x5A7E60             # FUN_005a7e60(unit, 0, local), ret 0xc
EXTRA2 = 0x552FD0            # FUN_00552fd0(game, unit)
EXTRA3 = 0x5A7C20            # FUN_005a7c20(game, local, 1), ret 0xc
COUNT = 0x6637B0             # FUN_006637b0(unit), ret 4
PACKET = 0x5531C0            # FUN_005531c0(session, tag, size), ret 4
SEND = 0x53E0E0              # FUN_0053e0e0(packet, word, count answer), ret 4
FREE = 0x40B480              # FUN_0040b480(allocator, node, tag, size, 0)
DESTROY = 0x574450           # FUN_00574450(id)

NODE_FLAGS, NODE_ID, NODE_WORD, NODE_NEXT = 0x0, 0x4, 0xC, 0x14
NODE_SIZE = 0x20
LIST_HEAD, LIST_A, LIST_B = 0x0, 0x4, 0x8
LIST_SIZE = 0x10
UNIT_SIZE, UNIT_FIELD = 0x40, 0xC
GAME_SIZE = 0x40
DESCRIPTOR = 0x574410
TAG = 0x6E15D8
PACKET_SIZE = 0xDB
FREE_SIZE = 0xE8
BLOCK_WORDS = 7
SENT_BIT = 1
# the body's own frame: the call lays the return address and the four words,
# then the prologue pushes EBP and the registers
FRAME_EBP = emu.STACK + emu.STACK_SIZE - 0x1000 - 24
LOCAL_BLOCK = FRAME_EBP - 0x20
LOCAL_OUT = FRAME_EBP - 0x40
CALL_LIMIT = 400000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """One emulator for many runs; the thirteen helpers are the oracle's and
    the body runs as game.exe wrote it."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.answers = {}
        self.seen = {}

    def install(self):
        m = self.machine
        m.hook(CREATE, self.create, 1)
        m.hook(BLOCK, self.block, 1)
        m.hook(ROOM, self.room, 1)
        m.hook(AFTER, self.after, 3)
        m.hook(UNIT_DONE, self.unit_done, 0)
        m.hook(EXTRA, self.extra, 3)
        m.hook(EXTRA2, self.extra2, 0)
        m.hook(EXTRA3, self.extra3, 3)
        m.hook(COUNT, self.count, 1)
        m.hook(PACKET, self.packet, 1)
        m.hook(SEND, self.send, 1)
        m.hook(FREE, self.free, 3)
        m.hook(DESTROY, self.destroy, 0)

    def take(self, kind):
        """The scripted answer for one kind of call, in the order they come."""
        index = self.seen.get(kind, 0)
        self.seen[kind] = index + 1
        answers = self.answers.get(kind, ())
        return answers[index] if index < len(answers) else 0

    def create(self, e):
        self.trace.append(("create", _u32(e.arg(0)), _reg(e, "EDX"), _reg(e, "ECX")))
        return self.take("create")

    def block(self, e):
        start = _u32(e.arg(0))
        words = tuple(self.machine.r32(start + 4 * i) for i in range(BLOCK_WORDS))
        self.trace.append(("block", _reg(e, "EDX"), _reg(e, "ECX"), words))
        return 0

    def room(self, e):
        self.trace.append(("room", _reg(e, "EBX"), _u32(e.arg(0))))
        return self.take("room")

    def after(self, e):
        self.trace.append(("after", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
        return 0

    def unit_done(self, e):
        self.trace.append(("unit_done", _reg(e, "ECX"), _reg(e, "EDX")))
        return 0

    def extra(self, e):
        self.trace.append(("extra", _reg(e, "EBX"), _u32(e.arg(0)), _u32(e.arg(1)),
                           _u32(e.arg(2))))
        return 0

    def extra2(self, e):
        self.trace.append(("extra2", _reg(e, "ECX"), _reg(e, "EDX")))
        return 0

    def extra3(self, e):
        self.trace.append(("extra3", _reg(e, "ECX"), _u32(e.arg(0)), _u32(e.arg(1)),
                           _u32(e.arg(2))))
        return 0

    def count(self, e):
        self.trace.append(("count", _reg(e, "EBX")))
        return self.take("count")

    def packet(self, e):
        self.trace.append(("packet", _reg(e, "ECX"), _reg(e, "EDX"), _u32(e.arg(0))))
        return self.take("packet")

    def send(self, e):
        word = _u32(e.mu.reg_read(UC_X86_REG_EDX)) & 0xFFFF
        self.trace.append(("send", _reg(e, "ECX"), word, _u32(e.arg(0))))
        return 0

    def free(self, e):
        self.trace.append(("free", _reg(e, "ECX"), _reg(e, "EDX"), _u32(e.arg(0)),
                           _u32(e.arg(1)), _u32(e.arg(2))))
        return 0

    def destroy(self, e):
        self.trace.append(("destroy", _reg(e, "EBX")))
        return 0

    def run(self, cfg):
        m = self.machine
        del self.trace[:]
        self.seen = {}
        self.answers = {kind: cfg[kind] for kind in ("create", "room", "count", "packet")}
        ret = m.call(FUNC, cfg["session"], cfg["listing"], cfg["spawn"], cfg["send_flag"],
                     regs={"EAX": cfg["game"]}, limit=CALL_LIMIT)
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        # the body's RET 0x10 pops its four stack words, so the stack ends where
        # the call started it
        want = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != want:
            raise SystemExit(f"FUN_{FUNC:08x} left the stack dirty: {esp:08x} "
                             f"(want {want:08x})")
        return ret, list(self.trace)


def _reg(e, name):
    constant = {"EBX": UC_X86_REG_EBX, "ECX": UC_X86_REG_ECX, "EDX": UC_X86_REG_EDX}[name]
    return _u32(e.mu.reg_read(constant))


def self_check(machine):
    """The thirteen helper entries the oracle replaces hold code."""
    for name, addr in (("create", CREATE), ("block", BLOCK), ("room", ROOM),
                       ("after", AFTER), ("unit done", UNIT_DONE), ("extra", EXTRA),
                       ("extra2", EXTRA2), ("extra3", EXTRA3), ("count", COUNT),
                       ("packet", PACKET), ("send", SEND), ("free", FREE),
                       ("destroy", DESTROY)):
        if machine.read(addr, 1) == b"\x00":
            raise SystemExit(f"{name} at {addr:#x} holds no code")


def build(machine, seed, **overrides):
    """A game block, a session, a list struct and a chain of nodes."""
    rng = random.Random(seed)
    cfg = dict(spawn=rng.choice((0, 1, 1)), send_flag=rng.choice((0, 1, 1)),
               session=rng.randint(0, 0xFFFFFFFF),
               count_a=rng.randint(0, 6), count_b=rng.randint(0, 6),
               n_nodes=rng.choice((0, 1, 1, 2, 3)))
    cfg.update(overrides)
    cfg["game"] = machine.alloc(GAME_SIZE)
    cfg["listing"] = machine.alloc(LIST_SIZE)
    cfg["allocator"] = rng.randint(0, 0xFFFFFFFF)
    machine.view("game", cfg["game"]).pool = cfg["allocator"]
    machine.w32(cfg["listing"] + LIST_A, cfg["count_a"])
    machine.w32(cfg["listing"] + LIST_B, cfg["count_b"])

    nodes = []
    for index in range(cfg["n_nodes"]):
        node = machine.alloc(NODE_SIZE)
        if "node_flags" in cfg:
            flags = cfg["node_flags"][index]
        else:
            flags = rng.choice((0, 0, 1, rng.randint(0, 0xFFFFFFFF)))
        ident, word = rng.randint(0, 0xFFFFFFFF), rng.randint(0, 0xFFFF)
        machine.w32(node + NODE_FLAGS, flags)
        machine.w32(node + NODE_ID, ident)
        machine.w32(node + NODE_WORD, word)
        nodes.append((node, flags, ident, word))
    for (earlier, *_), (later, *_) in zip(nodes, nodes[1:], strict=False):
        machine.w32(earlier + NODE_NEXT, later)
    machine.w32(cfg["listing"] + LIST_HEAD, nodes[0][0] if nodes else 0)
    cfg["nodes"] = nodes

    if "create" not in overrides:
        cfg["create"] = [machine.alloc(UNIT_SIZE) for _ in nodes]
    else:
        cfg["create"] = list(cfg["create"])
    cfg["unit_fields"] = {}
    for unit in cfg["create"]:
        if not unit:
            continue
        field = rng.randint(0, 0xFFFFFFFF)
        machine.w32(unit + UNIT_FIELD, field)
        cfg["unit_fields"][unit] = field
    if "room" not in overrides:
        cfg["room"] = [rng.choice((0, 1)) for _ in range(2 * cfg["n_nodes"] + 1)]
    else:
        cfg["room"] = list(cfg["room"])
    cfg["count"] = [rng.randint(0, 4) for _ in nodes]
    cfg["packet"] = [machine.alloc(0x100) for _ in nodes]
    return cfg


def _answer(cfg, kind, index):
    answers = cfg[kind]
    return answers[index] if index < len(answers) else 0


def model(cfg, claim=None):
    """The events, the answer and the memory the run should leave; a claim
    plants one wrong rule the real code has to break."""
    events = []
    nodes = cfg["nodes"] if claim != "walk_stops_early" else cfg["nodes"][:1]
    listing = [cfg["nodes"][0][0] if cfg["nodes"] else 0, cfg["count_a"], cfg["count_b"]]
    flags_of = {node: flags for node, flags, _, _ in cfg["nodes"]}
    room_seen = 0
    count_seen = 0
    packet_seen = 0
    for index, (node, flags, ident, word) in enumerate(nodes):
        tail = not (cfg["spawn"] and cfg["send_flag"])
        unit = 0
        if not cfg["spawn"]:
            if claim != "destroy_dropped":
                events.append(("destroy", ident))
        else:
            events.append(("create", ident, 1, cfg["game"]))
            unit = _answer(cfg, "create", index)
            if not unit and claim == "null_unit_kept":
                events.append(("block", DESCRIPTOR, cfg["game"], (ident, 0, 0, 0, 0, 0, 0)))
                events.append(("room", 0, 0))
                continue
            if unit:
                events.append(("block", DESCRIPTOR, cfg["game"],
                               (ident,) * BLOCK_WORDS if claim == "block_zeroes_dropped"
                               else (ident, 0, 0, 0, 0, 0, 0)))
                events.append(("room", unit, unit))
                answer = _answer(cfg, "room", room_seen)
                room_seen += 1
                if claim != "after_dropped":
                    events.append(("after", answer, 1, cfg["unit_fields"][unit]))
                if cfg["send_flag"]:
                    if (flags & SENT_BIT) and claim != "node_bit_ignored":
                        pass                       # this node was already sent
                    else:
                        flags_of[node] = flags | SENT_BIT
                        if claim != "head_write_dropped":
                            listing[0] = node
                        events.append(("room", unit, unit))
                        second = _answer(cfg, "room", room_seen)
                        room_seen += 1
                        if second or claim == "extra_block_kept":
                            events.append(("extra", unit, unit, 0, LOCAL_OUT))
                            if claim != "extra2_dropped":
                                events.append(("extra2", cfg["game"], unit))
                            if claim != "extra3_dropped":
                                events.append(("extra3", cfg["game"], cfg["game"],
                                               LOCAL_OUT, 1))
                        events.append(("count", unit))
                        count = _answer(cfg, "count", count_seen)
                        count_seen += 1
                        events.append(("packet", cfg["session"], TAG,
                                       0 if claim == "packet_size_dropped" else PACKET_SIZE))
                        packet = _answer(cfg, "packet", packet_seen)
                        packet_seen += 1
                        events.append(("send", packet,
                                       0 if claim == "word_dropped" else word, count))
                elif claim != "unit_done_dropped":
                    events.append(("unit_done", cfg["game"], unit))
        if not tail:
            continue
        if claim != "counts_kept":
            listing[1] = _u32(listing[1] - 1)
            if claim != "count_a_dropped":
                listing[2] = _u32(listing[2] - 1)
        if claim != "free_dropped":
            events.append(("free", cfg["allocator"], node,
                           0 if claim == "free_tag_dropped" else TAG, FREE_SIZE, 0))
    if listing[1] == 0:
        listing[0] = 0 if claim != "head_kept" else listing[0]
    return events, cfg["listing"], listing, flags_of


def verify(rig, cfg, machine, claim=None):
    want_events, listing_addr, want_listing, want_flags = model(cfg, claim)
    code, got = rig.run(cfg)
    if got != want_events:
        raise CaseFailure(f"events {got!r} want {want_events!r}")
    if code != listing_addr:
        raise CaseFailure(f"the answer {code:#x} want the list struct {listing_addr:#x}")
    for name, offset, want in (("head", LIST_HEAD, want_listing[0]),
                               ("count a", LIST_A, want_listing[1]),
                               ("count b", LIST_B, want_listing[2])):
        got_word = machine.r32(listing_addr + offset)
        if got_word != want:
            raise CaseFailure(f"the list struct's {name}: {got_word:#x} want {want:#x}")
    for node, flags, _, _ in cfg["nodes"]:
        got_flags = machine.r32(node + NODE_FLAGS)
        if got_flags != flags_of(want_flags, node, flags):
            raise CaseFailure(f"the node at {node:#x}: {got_flags:#x} "
                              f"want {flags_of(want_flags, node, flags):#x}")


def flags_of(want_flags, node, flags):
    return want_flags.get(node, flags)


FIXED = (
    ("empty", dict(n_nodes=0)),
    ("fit", dict(spawn=1, send_flag=1, n_nodes=2)),
    ("spawn_off", dict(spawn=0, send_flag=0, n_nodes=2)),
    ("spawn_off_sending", dict(spawn=0, send_flag=1, n_nodes=1)),
    ("send_off", dict(spawn=1, send_flag=0, n_nodes=2)),
    ("one_node", dict(spawn=1, send_flag=1, n_nodes=1)),
    ("three_nodes", dict(spawn=1, send_flag=1, n_nodes=3)),
    ("null_unit", dict(spawn=1, send_flag=1, n_nodes=2, create=(0, 0))),
    ("room_zero", dict(spawn=1, send_flag=1, n_nodes=2, node_flags=(0, 0),
                       room=(1, 0, 0, 0, 0))),
    ("room_one", dict(spawn=1, send_flag=1, n_nodes=2, node_flags=(0, 0),
                      room=(1, 1, 1, 1, 1))),
    ("counts_run_out", dict(spawn=1, send_flag=1, n_nodes=1, count_a=1, count_b=0)),
    ("counts_left", dict(spawn=1, send_flag=1, n_nodes=1, count_a=5, count_b=3)),
    ("no_send_flag", dict(spawn=1, send_flag=0, n_nodes=1, count_a=0)),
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
    self_check(machine)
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
        claims = ("walk_stops_early", "destroy_dropped", "after_dropped",
                  "unit_done_dropped", "null_unit_kept", "block_zeroes_dropped",
                  "node_bit_ignored", "head_write_dropped", "extra_block_kept",
                  "extra2_dropped", "extra3_dropped", "word_dropped",
                  "packet_size_dropped", "counts_kept", "count_a_dropped",
                  "free_dropped", "free_tag_dropped", "head_kept")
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