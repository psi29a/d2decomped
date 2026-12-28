# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064c1b0 (path_free_part) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python path_free_part.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064c1b0

`FUN_0064C1B0` (`0x64c1b0..0x64c25f`, one stack word and `RET 0x4`; unnamed-frontier.md's
`path_free_part` row) takes a part out of the sibling chain of the block that owns it.
Read from `Disasm.java 0x64c1b0..0x64c260`, `DecompileAt 0x64c1b0 0x620bb0 0x619f90` and
probes on game.exe on 2026-12-23:

    0064c1b7  a null argument goes to the assert trio at line 0x12d, which never returns
    0064c1db  FUN_00620bb0 on it (measured on it): kinds 2, 4 and 5 answer with its +0x2c
              itself; any other kind answers 0 when that word is 0 and else with
              FUN_00648a80 of it
    0064c1e4  an owner-less part whose +0xe0 is set reports line 0x138 and never returns;
              one whose +0xe0 is clear answers quietly, through the `CMP [ESI+0xe0],EAX`
              at 0x64c1e4
    0064c1f7  FUN_00619f90 on the owner (measured: it asserts its argument and then adds
              0x1c), so the chain's head word lives at [owner+0x1c]
    0064c204  the walk goes down +0xe0 for the part, keeping the node before it; a null
              link answers without touching anything
    0064c221  found as the head: [owner+0x1c] takes the part's own +0xe0, which is cleared
    0064c238  found further in: the node before it takes the part's +0xe0, then that is
              cleared

One caller, `FUN_0064c370` (XrefsTo on 2026-12-23). A null argument is not among the
cases below: after its report game.exe reads through that null pointer.

## The oracle

The owner lookup runs for real; only `FUN_00648a80`, which the other kinds reach, is
hooked, so a case picks what it answers with and the word it was handed is on record.
Both blocks a part could name are built and filled from the case's fill word, so a run
that reads the other one shows. Afterwards the part, both candidate owner blocks and
each chain node are read back and diffed against a model, together with the line any
report carried, since two readings show there and nowhere else. Twelve model defects are
planted and each has to be caught: `the_head_pointer_is_another_field`,
`the_orphan_test_reads_another_field`, `the_previous_node_keeps_its_own_link`,
`the_head_is_left_alone_when_the_part_is_first`, `the_found_node_keeps_its_own_link`,
`the_walk_skips_the_first_node`, `the_walk_ends_one_node_early`,
`the_kind_gate_takes_every_type_directly`, `the_kind_gate_takes_only_two`,
`the_report_line_is_another_number`, `the_empty_chain_clears_the_part_link` and
`the_missing_owner_says_nothing`.

Ten fixed cases cover the part as head, in the middle and last of its chain, a part that
is not in that chain, an empty chain with a part whose link is set, no owner with a part
whose link is clear, kind 4 taking its +0x2c directly and kinds 9 and 0xFF going through
`FUN_00648a80`, and kind 5 with the part as its chain's head. Random cases draw those shapes: 1000 by default and `--seed 7 --count 4000`.

d2d has no counterpart for this row yet; run it with `cd tools/emu &&
./.venv/bin/python path_free_part.py --exe /path/to/game.exe`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x64C1B0            # path_free_part: one stack word, RET 4
ASSERT_CALL = 0x408090     # hands back its [ESP]; the line it is given goes on record
REPORT = 0x408A60          # the diagnostic pair (file name and call site)
FATAL_EXIT = 0x681E09      # FUN_00681e09; the stand-in diverts to RET_MAGIC
INDIRECT_OWNER = 0x648A80  # what an owner of another kind is resolved through (hooked)
CHAIN_HEAD = 0x1C          # [owner+0x1c] holds the chain's head word (FUN_00619f90)
PART_LINK = 0xE0           # a part's own +0xe0, the sibling link
PART_KIND = 0x0            # and its first word, which decides how its owner is found
PART_OWNER = 0x2C          # its +0x2c: the owner block, or what to ask about it
KIND_DIRECT = (2, 4, 5)    # kinds whose +0x2c is the owner without asking
ORPHAN_REPORT = 0x138      # the line for an owner-less part that still has a link
ASKED_SENTINEL = 0xB10B    # the word handed to FUN_00648a80 when it is asked at all
BLOCK = 0xF0               # a part or a chain node: its fields end at +0xe4
OWNER_BLOCK = 0x40         # and an owner block reaches only to +0x1c here
CALL_LIMIT = 20_000


class CaseFailure(RuntimeError):
    """A run could not produce its answer."""


def read_word(block, at):
    return int.from_bytes(bytes(block[at:at + 4]), "little")


def put_word(block, at, value):
    start = max(0, min(len(block) - 4, at))
    block[start:start + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")


def fill_block(machine, size, pattern):
    """A fresh block whose words step with their offset, so an odd field shows."""
    address = machine.alloc(size)
    stepped = bytearray()
    for offset in range(0, size - 3, 4):
        stepped += ((pattern + offset) & 0xFFFFFFFF).to_bytes(4, "little")
    machine.mu.mem_write(address, bytes(stepped))
    return address


def read_back(machine, address, size):
    return bytearray(bytes(machine.read(address, size)))


class Rig:
    """Runs FUN_0064c1b0 with the assert pair and the indirect owner hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.reports = []       # the line each report carries
        self.asked = None       # the word FUN_00648a80 was handed
        self.answer = 0         # and the block it answers with

    def install(self):
        machine = self.machine

        def assert_call(e):
            self.reports.append(machine.arg(0))
            return e.r32(e.mu.reg_read(emu.UC_X86_REG_ESP))

        def fatal(e):
            e.w32(e.mu.reg_read(emu.UC_X86_REG_ESP), emu.RET_MAGIC)
            return 0

        def indirect(e):
            self.asked = machine.arg(0)
            return self.answer

        machine.hook(ASSERT_CALL, assert_call, 0)
        machine.hook(REPORT, lambda e: 0, 2)
        machine.hook(FATAL_EXIT, fatal, 1)
        machine.hook(INDIRECT_OWNER, indirect, 1)


def seed(machine, case):
    """Builds the part and every block it could name, then links its chain.

    A kind that takes its +0x2c directly reaches the owner through one more word, so the
    fixture builds that word's block too; the other kinds get `ASKED_SENTINEL` there and
    their owner comes from the hooked helper.
    """
    owner = fill_block(machine, OWNER_BLOCK, case["fill"] + 0x40) if case["has_owner"] else 0
    answer = fill_block(machine, OWNER_BLOCK, case["fill"] + 0x90)
    named_by = fill_block(machine, OWNER_BLOCK, case["fill"] + 0x1b0) if case["has_owner"] else 0
    if owner:
        machine.w32(named_by, owner)

    part = fill_block(machine, BLOCK, case["fill"])
    machine.w32(part + PART_KIND, case["kind"])
    machine.w32(part + PART_OWNER, named_by if case["kind"] in KIND_DIRECT
                else (ASKED_SENTINEL if case["has_owner"] else 0))

    nodes = [part if slot == "part" else fill_block(machine, BLOCK, case["fill"] + 0x140)
             for slot in case["chain"]]
    for index, address in enumerate(nodes):
        machine.w32(address + PART_LINK, nodes[index + 1] if index + 1 < len(nodes) else 0)
    head = nodes[0] if nodes else 0
    for block in (owner, answer):
        if block:
            machine.w32(block + CHAIN_HEAD, head)

    stray = case["stray_link"]
    if stray is not None and part not in nodes:
        machine.w32(part + PART_LINK, stray)
    return {"part": part, "owner": owner, "answer": answer, "nodes": nodes}


def block_names(built):
    """The blocks of a case by name; a chain slot that holds the part names it once."""
    names = {"part": built["part"]}
    for name in ("owner", "answer"):
        if built[name]:
            names[name] = built[name]
    for index, node in enumerate(built["nodes"]):
        if node != built["part"]:
            names[f"node{index}"] = node
    return names


def start_blocks(machine, built):
    """The bytes of every block as it went in, which is where the model starts."""
    sizes = {"owner": OWNER_BLOCK, "answer": OWNER_BLOCK}
    blocks = {}
    for name, address in block_names(built).items():
        blocks[name] = read_back(machine, address, sizes.get(name, BLOCK))
    return blocks


def container_name(case, built, claim):
    """The block this case's owner lives in, under the model's reading of the kind gate."""
    if not case["has_owner"]:
        return None
    direct = case["kind"] in KIND_DIRECT
    if claim == "the_kind_gate_takes_every_type_directly":
        direct = True
    elif claim == "the_kind_gate_takes_only_two":
        direct = case["kind"] == 2
    if direct and built["owner"]:
        return "owner"
    return "answer"


def walk(case, built, blocks, reports, claim=None):
    """The bytes of every block afterwards and the lines a report carries.

    `claim` names one planted defect; none asks for the faithful transcription.
    """
    expected = {name: bytearray(block) for name, block in blocks.items()}
    holder = container_name(case, built, claim)
    head_at = CHAIN_HEAD + (4 if claim == "the_head_pointer_is_another_field" else 0)
    link_at = PART_LINK - 4 if claim == "the_orphan_test_reads_another_field" else PART_LINK

    if holder is None:
        if read_word(expected["part"], link_at) != 0 or claim == "the_missing_owner_says_nothing":
            reports.append(ORPHAN_REPORT + (4 if claim == "the_report_line_is_another_number" else 0))
        return expected

    head = read_word(expected[holder], head_at)
    if head == 0 and claim == "the_empty_chain_clears_the_part_link":
        put_word(expected["part"], PART_LINK, 0)
        return expected

    part = built["part"]
    addresses = built["nodes"]
    links = {node: (addresses[index + 1] if index + 1 < len(addresses) else 0)
             for index, node in enumerate(addresses)}
    limit_nodes = len(addresses) - (1 if claim == "the_walk_ends_one_node_early" else 0)
    node = links.get(head, 0) if claim == "the_walk_skips_the_first_node" else head

    previous = 0
    found_at = None
    examined = 0
    while node != 0 and examined < limit_nodes:
        if node == part:
            found_at = examined
            break
        previous = node
        node = links.get(node, 0)
        examined += 1
    if found_at is None:
        return expected

    following = links[part]
    if previous == 0:
        if claim != "the_head_is_left_alone_when_the_part_is_first":
            put_word(expected[holder], head_at, following)
    elif claim != "the_previous_node_keeps_its_own_link":
        put_word(expected[f"node{addresses.index(previous)}"], PART_LINK, following)

    if claim != "the_found_node_keeps_its_own_link":
        put_word(expected["part"], PART_LINK, 0)
    return expected


def check(machine, rig, case, built, claim):
    """Runs one case and diffs every block it wrote against the model."""
    before = start_blocks(machine, built)
    rig.reports.clear()
    rig.answer = built["answer"]        # the block the hooked helper answers with
    machine.call(FUNC, built["part"], limit=CALL_LIMIT, require_return=True)

    reports = []
    want = walk(case, built, before, reports, claim)

    sizes = {"owner": OWNER_BLOCK, "answer": OWNER_BLOCK}
    got = {name: bytes(machine.read(address, sizes.get(name, BLOCK)))
           for name, address in block_names(built).items()}

    for name, expected in want.items():
        actual = got[name]
        position = next((index for index in range(len(expected))
                         if actual[index] != expected[index]), None)
        if position is not None:
            return (f"kind={case['kind']} chain={''.join(case['chain'])}: {name} byte "
                    f"{position:#x} is {actual[position]:#04x} where the model says "
                    f"{expected[position]:#04x}")

    if reports != rig.reports:
        return (f"kind={case['kind']} chain={''.join(case['chain'])}: reports are "
                f"{[hex(value) for value in rig.reports]} where the model says "
                f"{[hex(value) for value in reports]}")
    return None


MUTATIONS = ("the_head_pointer_is_another_field", "the_orphan_test_reads_another_field",
             "the_previous_node_keeps_its_own_link",
             "the_head_is_left_alone_when_the_part_is_first",
             "the_found_node_keeps_its_own_link", "the_walk_skips_the_first_node",
             "the_walk_ends_one_node_early", "the_kind_gate_takes_every_type_directly",
             "the_kind_gate_takes_only_two", "the_report_line_is_another_number",
             "the_empty_chain_clears_the_part_link", "the_missing_owner_says_nothing")


def make_case(rng):
    length = rng.choice((0, 1, 2, 3, 4))
    chain = ["node"] * length
    if length and rng.random() < 0.6:
        chain[rng.randrange(length)] = "part"
    kind = rng.choice(KIND_DIRECT + (0, 1, 3, 6, 9, 0xFF))
    # A direct kind reads through the word at +0x2c, so it needs one: game.exe faults on 0.
    return {"has_owner": True if kind in KIND_DIRECT else rng.random() < 0.75,
            "kind": kind, "chain": chain,
            "stray_link": rng.choice((None, None, 0, rng.randrange(1, 8))),
            "fill": rng.randrange(0x40)}


def fixed_cases():
    """Cases whose kind, chain or blocks make one model defect show."""
    return [
        {"kind": 2, "has_owner": True, "chain": ["part", "node", "node"], "stray_link": None},
        {"kind": 5, "has_owner": True, "chain": ["node", "part", "node"], "stray_link": None},
        {"kind": 4, "has_owner": True, "chain": ["node", "node", "part"], "stray_link": None},
        {"kind": 9, "has_owner": True, "chain": ["node", "part"], "stray_link": None},
        {"kind": 2, "has_owner": True, "chain": ["node", "node", "node"], "stray_link": 5},
        {"kind": 2, "has_owner": True, "chain": [], "stray_link": 7},
        {"kind": 9, "has_owner": False, "chain": ["node"], "stray_link": 3},   # no owner, a link
        {"kind": 9, "has_owner": False, "chain": ["node"], "stray_link": 0},   # no owner, quiet
        {"kind": 5, "has_owner": True, "chain": ["part", "node"], "stray_link": None},
        {"kind": 0xFF, "has_owner": True, "chain": ["part"], "stray_link": None},
    ]


def filled_case(case):
    """A case with the fields `seed` reads: its fill word and whether it names a part."""
    base = {"fill": 0, "has_owner": True, "stray_link": None}
    return dict(base, **case)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    def build(case):
        """Seeds one case; `check` points the hooked helper at its answer block."""
        return dict(case), seed(machine, case)

    fixed = [filled_case(case) for case in fixed_cases()]
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    def run(claim):
        for index, case in enumerate(cases):
            built = build(case)[1]        # fresh blocks for this pass: one run leaves them changed
            try:
                difference = check(machine, rig, case, built, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (path_free_part, "
          f"{len(fixed)} of them fixed)")

    if not args.mutation_check:
        return
    for mutation in MUTATIONS:
        caught = run(mutation)
        if not caught:
            raise SystemExit(f"FAIL mutation {mutation} was not caught")
        print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:150]}")
    print(f"ok: {len(MUTATIONS)} mutations for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()