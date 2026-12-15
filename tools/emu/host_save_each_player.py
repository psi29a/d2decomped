# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the client-walk of FUN_0052ca10 in stock game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python host_save_each_player.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0052ca10

FUN_0052ca10 (0x52ca10..0x52cae4, 78 instructions, thiscall ECX = the host game
object, plain `ret`, no return value). net-join.md frames it as the first step of
the host's leave: "in an open game, every player is saved." It walks a linked list
of client records and serializes each one that has a live player unit.

    ECX = param_1 (the host object)
      [param_1 + 0x88]          the head of the client list
      [node + 0x4a8]           the next link, so the walk ends on a null

The body, seen in the disassembly of 0x52ca10..0x52cae4 (DumpBytes and a Ghidra
decompile on 2026-12-14):

    0052ca17  MOV ESI,[ECX+0x88]                  ; head; null ends the walk at once
    loop:
    0052ca30  MOV EBX,[ESI+0x4a8]                 ; the next link, saved in the frame
    0052ca36  PUSH 0; PUSH ESI; CALL client_player_unit   ; stack args (node, force=0), RET 8 -> a unit or null
    0052ca45  JZ advance                          ; no unit -> the next node
              PUSH 0; MOV ECX,ESI; CALL client_name       ; thiscall(node) -> +0xd, bare RET
    0052ca54  ... serialize(game=[param_1], unit in EDX, name on the stack, 0); it cleans its two stack words
              (the callee takes game in ECX and the unit in EDX; `ret 8`)
    0052ca5f  MOV EAX,[DAT_00883d50]; JZ advance        ; with no GS interface, the save is done for this node
              ... (a broadcast branch that needs DAT_00883d50; not reached here)
    advance:
    0052cad0  MOV ESI,[EBP-0x10]; TEST; JNZ loop

The oracle builds a list of synthetic client records at [param_1+0x88], chains them
through +0x4a8, leaves DAT_00883d50 at 0 so the broadcast branch stays out, and runs
game.exe's own code. It hooks the three callees on the serialize path: client_player_unit
(0x537860) records each node it is asked about and hands back a unit for the nodes that
have one; client_name (0x538830) and serialize (0x532400) are hooked as recorders. Two
observables come out: every node the walk visits, in order, and the subset that reach
serialize, in order. A mutant plants one wrong rule in the model; each is caught when the
run disagrees on a case.

The broadcast branch (DAT_00883d50 set, the indirect call through +0x28) passes values up
the stack between bare-RET getters and is left for a later pass with that interface traced;
this oracle exercises the serialize-per-player walk net-join.md describes. Checks game.exe
only; d2d has no counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

FUNC = 0x52CA10
NAME = "host_save_each_player"
CLIENT_PLAYER_UNIT = 0x537860    # stack args (node, force): client +0x4a8... the live unit or null; RET 8 (callee pops 8 bytes)
CLIENT_NAME = 0x538830           # thiscall(node) -> node +0xd; bare RET
SERIALIZE = 0x532400             # serialize(game=ECX, unit=EDX, name, 0); RET 8 (two stack words)
IFACE = 0x883D50                 # the game-server interface; 0 keeps the broadcast branch out
HEAD_OFF = 0x88                  # [param_1 + 0x88] the list head
NEXT_OFF = 0x4A8                 # [node + 0x4a8] the next link
NODE_SIZE = 0x500                # room for the +0x4a8 link
HOST_SIZE = 0x200                # room for the +0x88 head
UNIT_BASE = 0x400000             # a unit value unique per node: UNIT_BASE + index
CALL_LIMIT = 200_000


def fixed_cases():
    """List shapes; each also drives at least one mutant to disagree with the run."""
    return [
        # head, next (None ends), has_unit. Serialize sees nodes 0 and 2.
        {"head": 0, "next": [1, 2, None], "has_unit": [True, False, True]},
        # a null head: nothing is walked.
        {"head": None, "next": [], "has_unit": []},
        # one unit node only.
        {"head": 0, "next": [None], "has_unit": [True]},
        # four nodes; units at 1 and 3 (the middle null makes stop_on_null_unit diverge).
        {"head": 0, "next": [1, 2, 3, None], "has_unit": [False, True, False, True]},
    ]


def random_case(rng):
    """A linear chain of zero to six nodes with a random per-node unit flag."""
    n = rng.randrange(0, 7)
    head = None if n == 0 else 0
    nxt = [(i + 1 if i + 1 < n else None) for i in range(n)]
    has_unit = [rng.random() < 0.5 for _ in range(n)]
    return {"head": head, "next": nxt, "has_unit": has_unit}


def want(case, mutation=None):
    """What the walk should leave behind, from the disassembly and the case inputs
    only: the nodes it visits in order and the subset that reach serialize."""
    head = case["head"]
    nxt = case["next"]
    has_unit = case["has_unit"]
    visited = []
    serialized = []
    cur = head
    while cur is not None:
        visited.append(cur)
        unit_here = has_unit[cur]
        serialize = unit_here
        if mutation == "always_serialize":
            serialize = True
        elif mutation == "unit_check_inverted":
            serialize = not unit_here
        if mutation == "serialize_gated_on_iface":
            serialize = False                      # the model would wait for DAT_00883d50
        if serialize:
            serialized.append(cur)
        if mutation == "stop_on_null_unit" and not unit_here:
            break                                   # the walk quits at a node with no unit
        cur = nxt[cur]
    return {"visited": visited, "serialized": serialized}


OBSERVABLES = ("visited", "serialized")

MUTATIONS = ("always_serialize", "unit_check_inverted", "serialize_gated_on_iface",
             "stop_on_null_unit")


def describe(key, got, want_value):
    return f"got={got!r} want={want_value!r}"


class Rig:
    """One emulator; each case builds a fresh host and client list and runs the real
    function with the three serialize-path callees hooked as recorders."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.w32(IFACE, 0)                 # no GS interface: the broadcast branch stays out
        self.index_of_addr = {}
        self.has_unit = []
        self.visited = None
        self.serialized = None
        self.machine.hook(CLIENT_PLAYER_UNIT, self._player_unit, 2)   # two stack words, the callee pops them
        self.machine.hook(CLIENT_NAME, lambda e: UNIT_BASE, 0)        # bare RET; its value is unused here
        self.machine.hook(SERIALIZE, self._serialize, 2)              # game in ECX, unit in EDX, two stack words

    def _player_unit(self, e):
        node = e.arg(0)                             # the node is the first stack word (the callee pops both)
        idx = self.index_of_addr[node]
        self.visited.append(idx)
        if self.has_unit[idx]:
            return UNIT_BASE + idx                  # a unit that names this node back
        return 0

    def _serialize(self, e):
        unit = e.mu.reg_read(UC_X86_REG_EDX)   # the caller passes the unit in EDX
        self.serialized.append(unit - UNIT_BASE)
        return 0

    def run(self, case):
        m = self.machine
        self.index_of_addr = {}
        self.has_unit = list(case["has_unit"])
        self.visited = []
        self.serialized = []
        host = m.alloc(HOST_SIZE)
        addrs = [m.alloc(NODE_SIZE) for _ in range(len(case["next"]))]
        for i, nxt in enumerate(case["next"]):
            if nxt is not None:
                m.w32(addrs[i] + NEXT_OFF, addrs[nxt])
        head = None if case["head"] is None else addrs[case["head"]]
        m.w32(host + HEAD_OFF, head or 0)
        for i, a in enumerate(addrs):
            self.index_of_addr[a] = i
        m.call(FUNC, ecx=host, limit=CALL_LIMIT)
        return {"visited": list(self.visited), "serialized": list(self.serialized)}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference
    between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        expected = want(case, mutation)
        for key in OBSERVABLES:
            if got[key] != expected[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], expected[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != \
            "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf":
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")


if __name__ == "__main__":
    main()