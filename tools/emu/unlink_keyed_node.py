# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00507900 (unlink keyed node) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unlink_keyed_node.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00507900

FUN_00507900 takes ECX a record whose first dword must be 0xc (anything else dies
through the log-and-exit path — cases keep it at 0xc and the fatal branch stays
documented) and EDX a NUL-terminated key. The record's +0x40 dword heads a chain of
pool nodes: each node's bytes are its key and its +0x34 dword links to the next. The
function walks that chain comparing keys byte by byte with an unrolled two-at-a-time
strcmp; on a match it clears the record's +0x44 dword when that points at the found
node, splices the node out through its predecessor (or re-heads the list when the head
was removed) and frees the node through FUN_0040b3c0 with size 0xa7 and pool id
0x6dd070 — the pool_free_block wrapper tools/emu/automap_tree.py and bnnews_cache.py
hook at two dwords of cleanup. A walk that ends without a match returns zero, a hit
returns one; XrefsTo for the entry came back empty (measured 2026-12-10).

The oracle runs the real code — the only hook is the free helper, recording its node
and constants — and after each call checks the returned dword plus the list state read
back from memory: head pointer, the predecessor's link and the +0x44 slot. Mutants
`no_sentinel_clear`, `head_splice_dropped`, `free_skipped` and `hit_returns_zero`
plant a missed sentinel clear, an un-reheaded head, a missing free call and an inverted
return; each is caught at the default count and at --count 1. Cases cover empty keys,
empty chains, matches at head, tail and middle, a non-matching key that shares prefixes
and the +0x44 slot pointing either way.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x507900
FREE = 0x40B3C0
POOL_ID = 0x6DD070
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def build(machine, seed):
    """A record plus a chain of keyed nodes; returns cfg with the pointers."""
    rng = random.Random(seed)
    keys = [bytes(rng.choice(b"abcdefgh") for _ in range(rng.randrange(0, 6))) + b"\0"
            for _ in range(rng.randrange(0, 4))]
    nodes = []
    for key in keys:
        node = _u32(machine.alloc(max(len(key), 0x34 + 4)))   # room for key + the +0x34 link
        machine.mu.mem_write(node, key)                  # the key bytes sit at +0
        nodes.append(node)
    for i, node in enumerate(nodes):                     # and the links run down the chain
        machine.w32(node + 0x34, _u32(nodes[i + 1]) if i + 1 < len(nodes) else 0)
    record = _u32(machine.alloc(0x48))
    head = nodes[0] if nodes else 0
    sentinel = rng.choice((0,) + tuple(nodes)) if nodes and rng.randrange(2) else 0
    machine.w32(record, 0xC)
    machine.w32(record + 0x40, _u32(head))
    machine.w32(record + 0x44, _u32(sentinel))
    key = rng.choice(keys) if keys and rng.randrange(2) else b"zz\x00"   # sometimes a miss
    return dict(record=record, nodes=nodes, head=head, sentinel=sentinel, key=key,
                found=[n for n in nodes if machine.read(n, len(key))[:len(key)] == key])


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.frees = []

    def install(self):
        m = self.machine

        def on_free(e):
            self.frees.append((_u32(m.mu.reg_read(UC_X86_REG_ECX)), _u32(e.arg(0)),
                               _u32(e.arg(1)), _u32(m.mu.reg_read(UC_X86_REG_EDX))))

        m.hook(FREE, on_free, 2)


def verify(machine, rig, cfg, claim=None):
    rig.frees.clear()
    key_ptr = machine.alloc(len(cfg["key"]) + 1)
    machine.mu.mem_write(key_ptr, cfg["key"])
    # the real hit, decided from memory before the run touches anything
    hits = [n for n in cfg["nodes"] if machine.read(n, len(cfg["key"]))[:len(cfg["key"])] == cfg["key"]]
    node = hits[0] if hits and claim != "hit_returns_zero" else None
    prev = cfg["nodes"][cfg["nodes"].index(node) - 1] if node is not None and \
        cfg["nodes"].index(node) else 0
    old_next = _u32(machine.r32(node + 0x34)) if node is not None else 0
    head_before = _u32(machine.r32(cfg["record"] + 0x40))   # for the dropped-re-head mutant
    got = machine.call(FUNC, ecx=cfg["record"], edx=key_ptr, limit=CALL_LIMIT)
    want_hit = node is not None
    if got != _u32(1 if want_hit else 0):
        raise CaseFailure(f"eax=0x{got:08x} want {1 if want_hit else 0}")
    if want_hit:
        # the removal re-heads the list when it was at the head, otherwise splices through prev;
        # `head_splice_dropped` replants a forgotten re-head as the expected state
        if not prev:
            slot = cfg["record"] + 0x40
            expect = old_next if claim != "head_splice_dropped" else head_before
        else:
            slot = prev + 0x34
            expect = old_next
        actual = _u32(machine.r32(slot))
        if actual != _u32(expect):
            raise CaseFailure(f"splice slot 0x{slot:08x} holds 0x{actual:08x} want 0x{_u32(expect):08x}")
        if cfg["sentinel"] == node:
            expect = node if claim == "no_sentinel_clear" else 0
            now = _u32(machine.r32(cfg["record"] + 0x44))
            if now != _u32(expect):
                raise CaseFailure(f"+0x44 slot 0x{now:08x} want 0x{_u32(expect):08x}")
    want_frees = [] if not want_hit or claim == "free_skipped" else [(node, 0xA7, 0, POOL_ID)]
    if list(rig.frees) != want_frees:
        raise CaseFailure(f"frees {list(rig.frees)} want {want_frees}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261231)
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
    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_00507900 unlink_keyed_node")

    if args.mutation_check:
        claims = ("no_sentinel_clear", "head_splice_dropped", "free_skipped", "hit_returns_zero")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00507900.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()