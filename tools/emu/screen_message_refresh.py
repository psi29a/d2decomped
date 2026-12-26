# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049e340 (the queued screen-message refresh) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python screen_message_refresh.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049e340

FUN_0049e340 redraws every queued screen message (ui-text-frontier.md's
`screen_message_add` chain at DAT_007bf1f0). ESI is saved, the head comes from
DAT_007bf1f0 and a null head does nothing. For each node it loads the client
object at DAT_007bf1b4, takes its vtable slot +0x30 (entry 12) and calls it
with that object in ECX and ten stack words: the node's dwords at +0 through
+0x14, a literal 0, the dword at the node's +0x1a (the message kind), another
literal 0 and the literal 0xd; then it advances by the node's +0x22 next link
(0x49e350..0x49e383) until a null link. The virtual callee is not in this
function's code, but the caller never adjusts ESP after `call eax` and still
pops ESI and returns, so the real method must pop its own ten words; the hook
here does, with nstack 10. Existing oracles only hook this address
(ui_client_helpers.py "refresh"); ui_text_frontier.py nulls DAT_007bf1b4 so
the refresh path never runs there. This harness executes the body: it plants
a fake client object and vtable whose slot 12 hooks to a logging handler,
chains of message nodes with distinct fields and decoys at the wrong offsets,
then checks the ordered calls with their exact arguments (this pointer
included), ESI restored to its sentinel and the stack back where it started.

Mutants, each on the model side only: the chain expected to end after its
first node; the kind expected as its zero-extended low word; the literal 0 in
slot 7 expected as the node's line count at +0x18; the object expected from
DAT_007bf1b8; the six node fields expected shifted one word up (+4 through
+0x18); the two literal zeros around the kind expected swapped; ESI expected
left at its loop-end value instead of restored. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x49E340
LIST_G = 0x7BF1F0                   # the queued-message chain head
OBJECT_G = 0x7BF1B4                 # the client object; its vtable slot +0x30 draws
OBJECT_ALT_G = 0x7BF1B8             # decoy global for the this-object mutant
PAD = 0x49E387                      # int3 padding after the RET; hosts the hook target

OBJ_SIZE = 0x40
VT_SIZE = 0x40
NODE_SIZE = 0x26

M32 = 0xFFFFFFFF


class Rig:
    """The machine and the log of ordered virtual draw calls."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        machine.hook(PAD, self.draw, 10)

    def draw(self, machine):
        entry = ("draw", machine.mu.reg_read(emu.UC_X86_REG_ECX) & M32)
        for index in range(10):
            entry += (machine.arg(index) & M32,)
        self.log.append(entry)
        return 0


def plant(machine, case):
    """The globals, the fake client object and vtable, and every node."""
    machine.w32(LIST_G, case["nodes"][0]["address"] if case["nodes"] else 0)
    machine.w32(OBJECT_G, case["obj"])
    machine.w32(OBJECT_ALT_G, case["obj_alt"])
    machine.w32(case["obj"], case["vt"])
    obj_blob = bytearray()
    for index in range(OBJ_SIZE // 4):
        value = (case["junk"] ^ (index * 0x9E3779B1)) & M32 if index else case["vt"] & M32
        obj_blob += value.to_bytes(4, "little")
    machine.mu.mem_write(case["obj"], bytes(obj_blob))
    machine.mu.mem_write(case["vt"], bytes(VT_SIZE))
    machine.w32(case["vt"] + 0x30, PAD)
    before = []
    for node in case["nodes"]:
        blob = bytearray()
        for index in range(NODE_SIZE // 4):
            value = (node["junk"] ^ (index * 0x5D93B7C1)) & M32
            blob += value.to_bytes(4, "little")
        machine.mu.mem_write(node["address"], bytes(blob))
        for slot in range(6):
            machine.w32(node["address"] + 4 * slot, node["fields"][slot])
        machine.mu.mem_write(node["address"] + 0x18, node["lines"].to_bytes(2, "little"))
        machine.w32(node["address"] + 0x1A, node["kind"])
        machine.w32(node["address"] + 0x22, node.get("next", 0))
        before.append(bytes(machine.read(node["address"], NODE_SIZE)))
    return before, bytes(obj_blob)


def expected_log(case, claim):
    entries = []
    for index, node in enumerate(case["nodes"]):
        if claim == "chain_ends_after_first" and index > 0:
            break                                   # the loop misread as one pass
        fields = [node["fields"][slot] & M32 for slot in range(6)]
        if claim == "fields_shifted_up":
            fields = [(node["fields"][slot + 1] if slot < 5 else node["lines"]) & M32
                      for slot in range(6)]
        kind = node["kind"] & M32
        if claim == "kind_zero_extended_word":
            kind &= 0xFFFF
        arg6 = node["lines"] & 0xFFFF if claim == "line_count_as_arg6" else 0
        this = case["obj_alt"] & M32 if claim == "this_from_7bf1b8" else case["obj"] & M32
        if claim == "flanking_literals_swapped":
            entries.append(("draw", this, *fields, arg6, 0, kind, 0xD))
        else:
            entries.append(("draw", this, *fields, arg6, kind, 0, 0xD))
    return entries


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    before_nodes, obj_before = plant(machine, case)
    machine.call(FUNC, limit=50_000, regs={"ESI": case["esi_sentinel"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    # without the saved-ESI dance the loop leaves DAT_007bf1f0's value (null head, 0)
    want_esi = 0 if claim == "esi_left_at_zero" else case["esi_sentinel"]
    got_esi = machine.mu.reg_read(emu.UC_X86_REG_ESI) & M32
    if got_esi != (want_esi & M32):
        problems.append(f"ESI {got_esi:#x}, want {want_esi:#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    want_log = expected_log(case, claim)
    if rig.log != want_log:
        for index, (got_entry, expect) in enumerate(zip(rig.log, want_log)):
            if got_entry != expect:
                rendered = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in got_entry)
                wanted = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in expect)
                problems.append(f"call {index}: {rendered}, want {wanted}")
                break
        else:
            problems.append(f"{len(rig.log)} calls, want {len(want_log)}")
    for node_index, node in enumerate(case["nodes"]):
        after = bytes(machine.read(node["address"], NODE_SIZE))
        for index in range(NODE_SIZE):
            if after[index] != before_nodes[node_index][index]:
                problems.append(f"node {node_index} byte {index:#x} is "
                                f"{after[index]:#02x}, want {before_nodes[node_index][index]:#02x}")
                break
    after_obj = bytes(machine.read(case["obj"], OBJ_SIZE))
    for index in range(OBJ_SIZE):
        if after_obj[index] != obj_before[index]:
            problems.append(f"object byte {index:#x} is {after_obj[index]:#02x}, "
                            f"want {obj_before[index]:#02x}")
            break
    return problems


def fixed_cases():
    def node(fields, lines=0, kind=0x4A_0000):
        return {"fields": tuple(value & M32 for value in fields), "lines": lines & 0xFFFF,
                "kind": kind & M32, "junk": 0x3B_9D_0000}

    def chain(length):
        nodes = []
        for index in range(length):
            base = 0x100 * (index + 1)
            nodes.append(node((base, base + 1, base + 2, base + 3, base + 4, base + 5),
                              lines=index + 1, kind=0x4A_0000 | index))
        return nodes

    def case(nodes):
        return {"nodes": nodes, "obj_alt": 0xCACA_0000, "esi_sentinel": 0xDEAD_0001,
                "junk": 0xA5A5_0000}

    empty = case([])
    single = case(chain(1))
    pair = case(chain(2))
    triple = case(chain(3))
    zeroed = case([{"fields": (0, 0, 0, 0, 0, 0), "lines": 0, "kind": 0, "junk": 0}])
    return [empty, single, pair, triple, zeroed]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        length = rng.randrange(4)
        nodes = []
        for index in range(length):
            fields = tuple(rng.choice((0, 1, rng.randrange(M32 + 1),
                                       0x100 * (index + 1) + slot)) for slot in range(6))
            nodes.append({"fields": [value & M32 for value in fields],
                          "lines": rng.choice((0, 1, rng.randrange(0x1_0000))),
                          "kind": rng.choice((0, 0x4A_0000, rng.randrange(M32 + 1) | 0xB7_0000)),
                          "junk": rng.randrange(M32 + 1)})
        cases.append({"nodes": nodes, "obj_alt": rng.randrange(1, M32 + 1),
                      "esi_sentinel": (rng.randrange(M32 + 1) | 1),
                      "junk": rng.randrange(M32 + 1)})
    return cases


def link_nodes(machine, case):
    """Fill each node's next with the following node's allocated address."""
    for index in range(len(case["nodes"]) - 1):
        case["nodes"][index]["next"] = case["nodes"][index + 1]["address"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))
    for number, case in enumerate(cases):
        case["obj"] = machine.alloc(OBJ_SIZE + 16)
        case["vt"] = machine.alloc(VT_SIZE + 16)
        for node in case["nodes"]:
            node["address"] = machine.alloc(NODE_SIZE + 16)
        link_nodes(machine, case)
        problems = verify(rig, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} screen_message_refresh")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, case in enumerate(cases):
                problems = verify(rig, case, claim)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


CLAIMS = ("chain_ends_after_first", "kind_zero_extended_word", "line_count_as_arg6",
          "this_from_7bf1b8", "fields_shifted_up", "flanking_literals_swapped",
          "esi_left_at_zero")


if __name__ == "__main__":
    main()