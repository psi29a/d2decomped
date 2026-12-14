# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's roster lookup by id or name, FUN_00479360.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u roster_find_by_id_or_name.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00479360

party.md:345 describes `DAT_007bb5c0` as the roster list, +0x80 the next link and
+0x10 the unit id, and party.md:465 says +0 holds the player name. The function
takes the id in EDI and the name in ESI and answers the first record whose +0x10
equals the id — that test short-circuits, before any string is read — or whose
+0 string equals the name, walking +0x80 until the link is null and answering 0
then, as it does for a null head. The caller `FUN_0047a6f0` (party.md:483, the
S->C 0x5b player join) uses the answer to tell a record it already has from one
it has to make.

The body calls nothing, so the oracle builds the roster in the heap, points
`DAT_007bb5c0` at its head and runs the real walk. It checks the answer, the
stack the plain `RET` takes and the preserved EBX.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x479360
LIST_HEAD = 0x7BB5C0                      # DAT_007bb5c0, the roster the walk reads
LIST_HEAD_OTHER = 0x7BB5C4                # the list party.md:483 keeps aside
NAME_OFF = 0x0                            # the player name
ID_OFF = 0x10                             # the unit id
NEXT_OFF = 0x80                           # the next record
NODE_SIZE = 0x84
KEY_SIZE = 0x40
DECOY_OFF = 0x7C                        # a dword the walk never reads, used by one claim
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x8182, 0x9192, 0x41424344
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Node:
    """One roster record: the name at +0 and the id at +0x10."""

    def __init__(self, name, record_id):
        self.name = name
        self.record_id = record_id
        self.addr = 0
        self.decoy = 0                   # what a link read one dword lower would answer


class Case:
    """One lookup: the id in EDI, the name in ESI and the roster to walk."""

    def __init__(self, record_id, key, nodes):
        self.record_id = record_id
        self.key = key
        self.nodes = nodes
        self.head = 0
        self.key_addr = 0


class World:
    """The rig: the roster in the heap and the two list heads."""

    def __init__(self, machine):
        self.machine = machine

    def build(self, case):
        """Write the records and the key, point the head at the first record."""
        case.head = 0
        for node in case.nodes:
            node.addr = self.machine.alloc(NODE_SIZE)
        for index, node in enumerate(case.nodes):
            self.machine.mu.mem_write(node.addr, node.name + b"\0")
            self.machine.w32(node.addr + ID_OFF, node.record_id)
            self.machine.w32(node.addr + NEXT_OFF, case.nodes[index + 1].addr
                             if index + 1 < len(case.nodes) else 0)
            node.decoy = (case.nodes[index + 2].addr if index + 2 < len(case.nodes) else 0)
            self.machine.w32(node.addr + DECOY_OFF, node.decoy)
        if case.nodes:
            case.head = case.nodes[0].addr
        case.key_addr = self.machine.alloc(KEY_SIZE)
        self.machine.mu.mem_write(case.key_addr, case.key + b"\0")
        self.machine.w32(LIST_HEAD, case.head)
        self.machine.w32(LIST_HEAD_OTHER, 0)
        return case.head


def entry_stack():
    """The ESP machine.call starts FUN_00479360 at: one return word."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def same(left, right):
    """Two NUL-terminated strings equal, the way the inlined compare reads them."""
    return left == right


def model(case, claim=None):
    """The record the walk answers, from the case alone."""
    if claim == "list_head_read_from_the_wrong_address":
        return 0
    nodes = list(case.nodes)
    if claim == "walk_stops_at_the_first_node":
        nodes = nodes[:1]
    if claim == "next_offset_wrong":
        by_addr = {node.addr: node for node in case.nodes}
        nodes, node = [], by_addr.get(case.head)
        while node is not None:
            nodes.append(node)
            node = by_addr.get(node.decoy)
    found = []
    for node in nodes:
        if claim == "id_test_dropped":
            by_id = False
        elif claim == "id_test_inverted":
            by_id = node.record_id != case.record_id
        else:
            by_id = node.record_id == case.record_id
        base = node.name
        if claim == "name_field_offset_wrong":
            base = b""
        if claim == "name_test_dropped":
            by_name = True
        elif claim == "name_compare_prefix_only":
            by_name = base.startswith(case.key)
        elif claim == "name_compare_case_folded":
            by_name = base.lower() == case.key.lower()
        else:
            by_name = same(base, case.key)
        if by_id or by_name:
            found.append(node)
    if claim == "walk_returns_the_last_match":
        if not found:
            return 0
        answer = found[-1].addr
    elif found:
        answer = found[0].addr
    else:
        answer = 1 if claim == "empty_list_returns_one" else 0
    if claim == "answer_returns_the_id" and answer:
        answer = case.record_id
    return answer


CLAIMS = (
    "id_test_dropped",
    "id_test_inverted",
    "name_test_dropped",
    "name_compare_prefix_only",
    "name_compare_case_folded",
    "name_field_offset_wrong",
    "next_offset_wrong",
    "walk_stops_at_the_first_node",
    "walk_returns_the_last_match",
    "empty_list_returns_one",
    "list_head_read_from_the_wrong_address",
    "answer_returns_the_id",
)


def fixed_cases():
    """(name, Case): the two tests, then the legs one by one."""
    return [
        ("by_id_first_node", Case(7, b"kara", [Node(b"kara", 7), Node(b"trys", 9)])),
        ("by_name_second_node", Case(3, "lyn".encode(), [Node(b"kara", 7), Node(b"lyn", 3)])),
        ("id_matches_with_another_name", Case(9, b"mhebd", [Node(b"kara", 7), Node(b"lyn", 9)])),
        ("name_matches_with_another_id", Case(1, b"lyn", [Node(b"kara", 7), Node(b"lyn", 3)])),
        ("empty_roster", Case(4, b"kara", [])),
        ("no_match", Case(4, b"zed", [Node(b"kara", 7), Node(b"lyn", 3)])),
        ("empty_name_and_id", Case(0, b"", [Node(b"", 0), Node(b"kara", 7)])),
        ("case_differs", Case(1, b"LYN", [Node(b"kara", 7), Node(b"lyn", 3)])),
        ("name_longer_than_the_key", Case(1, b"ly", [Node(b"kara", 7), Node(b"lyn", 3)])),
        ("two_records_share_the_id", Case(3, b"kara", [Node(b"kara", 3), Node(b"lyn", 3),
                                                       Node(b"lyn", 3)])),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        names = [bytes(rng.choice(b"abzAZ09") for _ in range(rng.randrange(0, 5)))
                 for _ in range(rng.randrange(0, 5))]
        nodes = [Node(name, rng.getrandbits(8)) for name in names]
        key = rng.choice(names) if names and rng.randrange(2) else bytes(
            rng.choice(b"abzAZ09") for _ in range(rng.randrange(0, 4)))
        cases.append(("random", Case(rng.getrandbits(8), key, nodes)))
    return cases


def describe(case):
    return (f"id={case.record_id:#x} key={case.key!r} roster=" +
            " ".join(f"[{n.name!r},{n.record_id:#x}]" for n in case.nodes))


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.build(case)
    sp = entry_stack()
    want = model(case, claim)
    answer = machine.call(ADDR, limit=CALL_LIMIT,
                          regs={"edi": case.record_id, "esi": case.key_addr,
                                "ebx": EBX_IN, "ebp": EBP_IN})
    diffs = []
    if answer != (want & 0xFFFFFFFF):
        diffs.append(f"the lookup answered {answer:#x}, the model wants {want & 0xFFFFFFFF:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the roster lookup of game.exe")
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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_00479360 roster_find_by_id_or_name")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_00479360.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()