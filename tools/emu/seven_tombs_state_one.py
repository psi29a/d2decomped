# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's Seven Tombs state test FUN_0059d7e0 (fastcall, no stack arguments).

    cd tools/emu
    .venv/bin/python seven_tombs_state_one.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0059d7e0

FUN_0059d7e0 (`0x59d7e0..0x59d800`, 32 bytes, no frame) asks one question about
the Seven Tombs quest record: is it at state 1? It looks the record up with
`FUN_00543640` (kind 0xd, EDX), then reads three bytes of the record it finds:
the intro byte at +9 has to be set, and the state byte at +0xc has to read
exactly 1. Any other answer is 0; the state alone gives 1.

Measured 2026-12-18: `MOV EDX,0xd` then the record lookup, three compares and
the two exits. XrefsTo finds a single call site, `0059f614` inside
`jerhyn_npc_ai_logic` (FUN_0059f580), which sets its data block's +0x12 byte on
a nonzero answer and then requires +0x12 to read 1 (jerhyn-npc-ai-logic.md,
the "latch" row); quests-act2.md:543 names this predicate
`Q14_IsSevenTombsAtState1` and its sibling `Q14_IsSevenTombsNotStarted`
(FUN_0059d7c0) reads the same record's state byte unsigned against 2.

The sibling's shape is the control for the polarity: `CMP byte ptr [EAX+0xc],2`
with `JNC` answers 1 below 2, so the record's +0xc is a byte and the compare is
an 8-bit one. This function's `CMP ...,0x1` / `JNZ` reads the same byte, and a
record whose +0xc holds 0x100 or 0xFF answers 0 here while the sibling calls it
"not started".

`FUN_00543640` walks a chain: the client's `+0x10f4` points at a head whose `+0`
is the first node, each node carries its kind at `+0` and its successor at
`+0xf4`, and the first node whose kind matches is returned. The oracle builds
that chain in memory and runs FUN_0059d7e0 on it natively with no hook. The
lookup's own assert arm (a negative kind, line 0x77 through FUN_00408090 /
FUN_00408a60 and then FUN_00681e09(-1)) is unreachable from here because EDX is
the constant 0xd; the oracle hooks those three anyway and fails a case that
reaches them. Each node also carries a second block at `+0x18` whose +9 byte is
set and whose +0xc byte is 1, so reading the data instead of the record shows up
as a different answer.

Both exits write AL only (`MOV AL,1` and `XOR AL,AL`), so the lookup's record
pointer stays in the upper bits of EAX; the oracle compares the low byte.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x59D7E0
KIND = 0xD
INTRO_OFF = 0x9
STATE_OFF = 0xC
NEXT_OFF = 0xF4
DATA_OFF = 0x18
CLIENT_LIST = 0x10F4
LOOKUP = 0x543640
ASSERT_CALLER = 0x408090
REPORT = 0x408A60
FATAL_EXIT = 0x681E09
ASSERT_LINE = 0x77
FATAL_RETURN = 0xF00DBEEF       # what the FUN_00681e09 hook hands back
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


class FatalExit(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


class Case:
    """A chain of records: (kind, intro, state) triples, with the head either
    set or null. ``state`` is the word at the record's +0xc."""

    def __init__(self, chain, head="node"):
        self.chain = list(chain)
        self.head = head


class Scene:
    """What prepare built: the ECX to call with and the memory behind the chain."""

    def __init__(self, client, nodes, datas):
        self.client = client
        self.nodes = nodes      # one record pointer per chain entry
        self.datas = datas      # their +0x18 blocks, set up to pass both gates


class Rig:
    """Hooks the diagnostic callees of the lookup's assert arm; records them."""

    def __init__(self, machine):
        self.calls = []
        machine.hook(ASSERT_CALLER, self.assert_address, 0)
        machine.hook(REPORT, self.report, 0)
        machine.hook(FATAL_EXIT, self.fatal, 1)

    def assert_address(self, machine):
        self.calls.append(("assert", machine.arg(0)))
        return 0xCAFEBABE

    def report(self, machine):
        self.calls.append(("report", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def fatal(self, machine):
        self.calls.append(("fatal", machine.arg(0)))
        raise FatalExit()


def put_dword(machine, addr, value):
    machine.w32(addr, value)


def prepare(machine, case):
    """The client object and its record chain; returns the Scene."""
    client = machine.alloc(CLIENT_LIST + 0x20)
    head = machine.alloc(8)
    put_dword(machine, client + CLIENT_LIST, head)
    if case.head == "null" or not case.chain:
        put_dword(machine, head, 0)
        return Scene(client, [], [])
    nodes, datas = [], []
    prev = None
    for kind, intro, state in case.chain:
        node = machine.alloc(NEXT_OFF + 8)
        data = machine.alloc(0x40)
        put_dword(machine, node, kind)
        put_dword(machine, node + DATA_OFF, data)
        machine.mu.mem_write(node + INTRO_OFF, bytes([intro & 0xFF]))
        put_dword(machine, node + STATE_OFF, state)   # the whole word, so a word read differs
        # the data block would pass both gates: reading it instead of the record answers 1
        machine.mu.mem_write(data + INTRO_OFF, b"\x01")
        machine.mu.mem_write(data + STATE_OFF, b"\x01")
        put_dword(machine, head if prev is None else prev + NEXT_OFF, node)
        nodes.append(node)
        datas.append(data)
        prev = node
    put_dword(machine, prev + NEXT_OFF, 0)
    return Scene(client, nodes, datas)


def found(case):
    """The index of the first record of kind 0xd, or None."""
    if case.head == "null":
        return None
    for i, (kind, _intro, _state) in enumerate(case.chain):
        if kind == KIND:
            return i
    return None


def model(machine, case, scene):
    """1 when a record of kind 0xd exists, its +9 byte is set and its +0xc byte
    reads 1, else 0."""
    i = found(case)
    if i is None:
        return 0
    node = scene.nodes[i]
    intro = machine.read(node + INTRO_OFF, 1)[0]
    state = machine.read(node + STATE_OFF, 1)[0]
    return 1 if (intro and state == 1) else 0


def describe(case):
    return f"chain {[(hex(k), i, hex(s)) for k, i, s in case.chain]} head {case.head}"


def verify(machine, rig, scene, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    rig.calls.clear()
    i = found(case)
    want = model(machine, case, scene)

    if claim == "intro_ignored":                       # a clear +9 would answer 1 too
        want = 0 if i is None else int(machine.read(scene.nodes[i] + STATE_OFF, 1)[0] == 1)
    elif claim == "state_one_or_two":                  # the sibling's bound would answer 1 too
        want = 0 if i is None else int(machine.read(scene.nodes[i] + STATE_OFF, 1)[0] in (1, 2))
    elif claim == "state_below_two":                   # the sibling's test itself
        want = 0 if i is None else int(machine.read(scene.nodes[i] + STATE_OFF, 1)[0] < 2)
    elif claim == "no_record_is_one":                  # a missing record would answer 1
        want = 1 if i is None else 0
    elif claim == "state_as_word":                     # the word at +0xc would be compared
        want = 0 if i is None else int(machine.r16(scene.nodes[i] + STATE_OFF) == 1)
    elif claim == "state_as_dword":                    # the dword at +0xc would be compared
        want = 0 if i is None else int(machine.r32(scene.nodes[i] + STATE_OFF) == 1)
    elif claim == "intro_offset_up":                   # the byte at +0xa would be read
        want = 0 if i is None else int(
            machine.read(scene.nodes[i] + INTRO_OFF + 1, 1)[0]
            and machine.read(scene.nodes[i] + STATE_OFF, 1)[0] == 1)
    elif claim == "state_offset_up":                   # the byte at +0xd would be read
        want = 0 if i is None else int(
            machine.read(scene.nodes[i] + INTRO_OFF, 1)[0]
            and machine.read(scene.nodes[i] + STATE_OFF + 1, 1)[0] == 1)
    elif claim == "reads_data":                        # record + 0x18 would be the record
        want = 0 if i is None else 1
    elif claim == "kind_neighbour":                    # kind 0xc would match instead
        want = 0
        for k, intro, state in case.chain:
            if k == 0xC:
                want = int(intro and state == 1)
                break
    elif claim == "returns_record":                    # the record pointer would come back
        want = 0 if i is None else scene.nodes[i] & 0xFF
    elif claim == "state_byte_or_word":                # either byte of the word would answer 1
        want = 0 if i is None else int(machine.r16(scene.nodes[i] + STATE_OFF) in (1, 0x100))
    elif claim is not None:
        raise ValueError(claim)

    try:
        eax = machine.call(ADDR, ecx=scene.client, limit=CALL_LIMIT)
    except FatalExit:
        raise CaseFailure(f"{describe(case)}: the lookup's assert arm ran") from None
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != want_esp:
        raise CaseFailure(f"stack dirty after return: {machine.mu.reg_read(UC_X86_REG_ESP):#x}")
    if rig.calls:
        raise CaseFailure(f"{describe(case)}: the lookup's assert arm logged {rig.calls}")

    # the answer is AL alone: both exits write AL and leave the lookup's pointer above it
    if (eax & 0xFF) != want:
        raise CaseFailure(f"{describe(case)}: real {eax:#x}, model wants {want}")
    return eax


FIXED = (
    Case([], head="null"),                                   # the client holds no list
    Case([(0x8, 1, 1)], head="null"),                         # a null head wins over the chain
    Case([(0x8, 1, 1)]),                                      # a record of another kind
    Case([(0xd, 0, 1)]),                                      # the clear intro byte
    Case([(0xd, 1, 0)]),                                      # state 0
    Case([(0xd, 1, 1)]),                                      # the answer is 1
    Case([(0xd, 1, 2)]),                                      # state 2, the sibling's bound
    Case([(0xd, 1, 0xFF)]),
    Case([(0xd, 1, 0x100)]),                                  # the byte reads 0
    Case([(0xd, 1, 0x101)]),                                  # the word reads 0x101, the byte 1
    Case([(0xd, 1, 0xFF01)]),                                 # the word reads 0xFF01, the byte 1
    Case([(0x8, 1, 1), (0xd, 1, 1)]),                         # found at the end of the chain
    Case([(0xd, 1, 1), (0xd, 0, 1)]),                         # the first of the kind wins
    Case([(0xd, 0, 1), (0xd, 1, 1)]),
    Case([(0xc, 1, 1), (0xd, 0, 1)]),                         # kind 0xc, then the right kind
    Case([(0xe, 1, 1), (0xd, 1, 2)]),
    Case([(0x23, 1, 1), (0xd, 1, 1), (0xd, 0, 0)]),           # found in the middle of the chain
)

CLAIMS = (
    "intro_ignored",
    "state_one_or_two",
    "state_below_two",
    "no_record_is_one",
    "state_as_word",
    "state_as_dword",
    "state_byte_or_word",
    "intro_offset_up",
    "state_offset_up",
    "reads_data",
    "kind_neighbour",
    "returns_record",
)


def build(rng):
    """A random chain: a length, kinds near 0xd and states around 1."""
    chain = []
    for _ in range(rng.randrange(0, 5)):
        kind = rng.choice((0xC, 0xD, 0xD, 0xE, 0x23))
        intro = rng.choice((0, 1, rng.randrange(256)))
        state = rng.choice((0, 1, 1, 2, 3, 0xFF, 0x100, 0x101, 0xFF01))
        chain.append((kind, intro, state))
    return Case(chain, "null" if rng.randrange(6) == 0 else "node")


def main():
    parser = argparse.ArgumentParser(description="the Seven Tombs state-1 test")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261218)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for case in FIXED:
        scene = prepare(machine, case)
        try:
            verify(machine, rig, scene, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        case = build(rng)
        scene = prepare(machine, case)
        try:
            verify(machine, rig, scene, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0059d7e0 seven_tombs_state_one")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            note = ""
            for probe in range(60):
                case = FIXED[probe % len(FIXED)]
                scene = prepare(machine, case)
                try:
                    verify(machine, rig, scene, case, claim)
                except CaseFailure as err:
                    caught = True
                    note = str(err)
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0059d7e0.{claim} — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()