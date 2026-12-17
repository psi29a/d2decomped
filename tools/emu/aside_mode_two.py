# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's aside mode test FUN_0059aec0 (fastcall, no stack arguments).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u aside_mode_two.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0059aec0

FUN_0059aec0 (`aside_mode_two`) answers one question about a town NPC: has it stood
aside already? It asks FUN_00543640 for the record of kind 0xb out of the client
object it inherits in ECX, reads the data pointer at `record + 0x18` and compares the
word at `data + 0x40` with 2. Any missing step answers 0; the mode alone gives 1.

Measured 2026-12-14: the function is 33 bytes with no frame, `MOV EDX,0xb` then the
record lookup, so EDX never leaves the caller's hands. XrefsTo finds a single call
site, `0x5e76b6` inside the palace guard's think FUN_005e7590; jarjar.py hooks the
function as the guard's "stood aside" flag and town-npcs.md:325 reads the same word
as the second aside threshold.

FUN_00543640 walks a chain: the client's `+0x10f4` points at a head whose `+0` is
the first node, each node carries its kind at `+0`, its data pointer at `+0x18` and
its successor at `+0xf4`, and a node whose kind matches is returned. The oracle builds
that chain in memory, runs FUN_0059aec0 on it natively with no hook, and checks the
returned dword. Each node also carries a second data block at `+0x1c` whose mode word
is 7, so a bend of the data offset shows up as a different answer.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x59AEC0
KIND = 0xB
MODE_OFF = 0x40
DATA_OFF = 0x18
ALT_OFF = 0x1C
NEXT_OFF = 0xF4
CLIENT_LIST = 0x10F4
ALT_MODE = 7


class CaseFailure(Exception):
    pass


class Case:
    """A chain of records: (kind, mode) pairs, with the head either set or null."""

    def __init__(self, chain, head="node"):
        self.chain = list(chain)
        self.head = head


class Scene:
    """What prepare built: the ECX to call with and the memory behind the chain."""

    def __init__(self, client, nodes, datas, alts):
        self.client = client
        self.nodes = nodes      # one record pointer per chain entry
        self.datas = datas      # their +0x18 data blocks
        self.alts = alts        # their +0x1c blocks


def put_word(machine, addr, value):
    machine.mu.mem_write(addr, (value & 0xFFFF).to_bytes(2, "little"))


def put_dword(machine, addr, value):
    machine.mu.mem_write(addr, (value & 0xFFFFFFFF).to_bytes(4, "little"))


def prepare(machine, case):
    """The client object and its record chain; returns the Scene."""
    client = machine.alloc(CLIENT_LIST + 0x20)
    head = machine.alloc(8)
    put_dword(machine, client + CLIENT_LIST, head)
    if case.head == "null" or not case.chain:
        put_dword(machine, head, 0)
        return Scene(client, [], [], [])
    nodes, datas, alts = [], [], []
    prev = None
    for kind, mode in case.chain:
        node = machine.alloc(NEXT_OFF + 8)
        data = machine.alloc(0x80)
        alt = machine.alloc(0x80)
        put_dword(machine, node, kind)
        put_dword(machine, node + DATA_OFF, data)
        put_dword(machine, node + ALT_OFF, alt)
        put_word(machine, data + MODE_OFF, mode)
        put_word(machine, data + MODE_OFF + 2, 3)          # the word above the mode
        put_word(machine, alt + MODE_OFF, ALT_MODE)
        put_dword(machine, head if prev is None else prev + NEXT_OFF, node)
        nodes.append(node)
        datas.append(data)
        alts.append(alt)
        prev = node
    put_dword(machine, prev + NEXT_OFF, 0)
    return Scene(client, nodes, datas, alts)


def found(case):
    """The index of the first record of kind 0xb, or None."""
    for i, (kind, _mode) in enumerate(case.chain):
        if kind == KIND:
            return i
    return None


def model(machine, case, scene):
    """1 when a record of kind 0xb exists and its mode word is 2, else 0."""
    i = found(case)
    if i is None:
        return 0
    return 1 if machine.r16(scene.datas[i] + MODE_OFF) == 2 else 0


def describe(case):
    return f"chain {[(hex(k), hex(m)) for k, m in case.chain]} head {case.head}"


def verify(machine, scene, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    ret = machine.call(ADDR, ecx=scene.client)
    want = model(machine, case, scene)
    i = found(case)

    if claim == "mode_one_counts":                     # a mode of 1 would answer 1 too
        want = 0 if i is None else int(case.chain[i][1] in (1, 2))
    elif claim == "mode_any_counts":                   # any mode at all would answer 1
        want = 0 if i is None else 1
    elif claim == "no_record_is_one":                  # a missing record would answer 1
        want = 1 if i is None else 0
    elif claim == "mode_offset_up":                    # the word at +0x42 would be read
        want = 0 if i is None else int(machine.r16(scene.datas[i] + MODE_OFF + 2) == 2)
    elif claim == "mode_as_dword":                     # the dword at +0x40 would be compared
        want = 0 if i is None else int(machine.r32(scene.datas[i] + MODE_OFF) == 2)
    elif claim == "data_offset_up":                    # record + 0x1c would be the data pointer
        want = 0 if i is None else int(machine.r16(scene.alts[i] + MODE_OFF) == 2)
    elif claim == "returns_mode":                      # the mode word itself would come back
        want = 0 if i is None else case.chain[i][1]
    elif claim == "returns_record":                    # the record pointer would come back
        want = 0 if i is None else scene.nodes[i]
    elif claim == "kind_neighbour":                    # kind 0xa would match instead
        want = 0
        for k, m in case.chain:
            if k == 0xA:
                want = int(m == 2)
                break
    elif claim is not None:
        raise ValueError(claim)

    if ret != want:
        raise CaseFailure(f"{describe(case)}: real {ret}, model wants {want}")
    return ret


FIXED = (
    Case([], head="null"),                                   # the client holds no list
    Case([(0x8, 2)], head="null"),                           # a null head wins over the chain
    Case([(0x8, 2)]),                                        # a record of another kind
    Case([(0x8, 2), (0xb, 0)]),                              # kind 0xb with mode 0
    Case([(0x8, 2), (0xb, 1)]),
    Case([(0xb, 2)]),                                        # the answer is 1
    Case([(0xb, 3)]),
    Case([(0xb, 0xffff)]),
    Case([(0x8, 2), (0xc, 2), (0xb, 2)]),                    # found at the end of the chain
    Case([(0xb, 2), (0xb, 0)]),                              # the first of the kind wins
    Case([(0xb, 0x0202)]),                                   # the word above the mode is set
    Case([(0xb, 0x0102)]),
    Case([(0xb, 0), (0xb, 2)]),
    Case([(0xa, 2), (0xb, 0)]),                              # kind 0xa, then the right kind
)

CLAIMS = (
    "mode_one_counts",
    "mode_any_counts",
    "no_record_is_one",
    "mode_offset_up",
    "mode_as_dword",
    "data_offset_up",
    "returns_mode",
    "returns_record",
    "kind_neighbour",
)


def build(machine, seed, rng):
    """A random chain: a length, kinds near 0xb and modes around 2."""
    chain = []
    for _ in range(rng.randrange(0, 5)):
        kind = rng.choice((0xa, 0xb, 0xb, 0xc, 0x23))
        mode = rng.choice((0, 1, 2, 2, 3, 0xFF, 0x102, 0x202, 7))
        chain.append((kind, mode))
    return Case(chain, "null" if rng.randrange(6) == 0 else "node")


def main():
    parser = argparse.ArgumentParser(description="the town NPC aside mode test")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))

    made = 0
    for case in FIXED:
        scene = prepare(machine, case)
        try:
            verify(machine, scene, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        case = build(machine, args.seed + made, rng)
        scene = prepare(machine, case)
        try:
            verify(machine, scene, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0059aec0 aside_mode_two")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            note = ""
            for probe in range(40):
                case = FIXED[probe % len(FIXED)]
                scene = prepare(machine, case)
                try:
                    verify(machine, scene, case, claim)
                except CaseFailure as err:
                    caught = True
                    note = str(err)
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0059aec0.{claim} — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()