# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00643810 (unit_skill_lookup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_skill_lookup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00643810

FUN_00643810 finds the best entry for a skill id in a unit's skill list
(skills.md "Skill accessors and the passive refresh (work package
00643690)"; EAX the unit, ESI the skill id, no stack arguments). [unit+0xa8]
is the list header: null answers 0 without reading further. Otherwise it
walks from [header+4]; each node keeps its record pointer at +0 (the record's
first short is the skill id, sign-extended by the movsx at 0x64382a before
the compare), its next node at +4, a level at +0x28 and an owner field at
+0x34 (0x64381b..0x643857). A candidate needs the id match and [node+0x3c] ==
0 (0x643831). Among candidates: a node whose +0x34 is -1 takes unconditionally
— even over an earlier base entry, so the last one wins; else a base best
blocks it (0x643840); else its level must be signed-greater than the best's
(the jle at 0x64384b). `or edx, 0xffffffff` at 0x643824 forces EDX to -1
whatever the caller passed, and that forced -1 is what both +0x34 compares
use. The function writes nothing, keeps EDI over a push/pop and answers the
node or 0. Four registered oracles hook it as a callee (skill_table_rows.py:61,
skill_damage.py:49, summon_stats.py:71, passive_stats_gate.py:262) and none
executes the body, so this harness plants the unit, header, nodes and records
and runs the function itself on planted lists.

Mutants, each on the model side only: the walk expected to start at [header]
instead of [header+4]; a node id expected zero-extended instead of
sign-extended; the +0x3c gate expected dropped; the owner field expected
ignored (highest level wins); a base entry expected to need a strictly higher
level like any other; an equal level expected to replace the best; the +0x34
compares expected against the incoming EDX instead of the forced -1; levels
expected compared unsigned. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x643810

M32 = 0xFFFFFFFF


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


def s16(value):
    return value - 0x10000 if value >= 0x8000 else value


def plant(machine, case):
    """Allocate and fill the unit, header, nodes and records; returns snapshots of them."""
    junk = case["junk"] & M32
    owned = []

    def fill(addr, size, seed):
        blob = bytes(((junk + seed * 0x9E + index * 0x2F) & 0xFF) for index in range(size))
        machine.mu.mem_write(addr, blob)

    def plant_node(spec, seed):
        record = machine.alloc(8)
        node_addr = machine.alloc(0x40)
        fill(record, 8, seed)
        id_word = spec["id_word"] & 0xFFFF
        machine.mu.mem_write(record, bytes([id_word & 0xFF, (id_word >> 8) & 0xFF]))
        fill(node_addr, 0x40, seed + 1)
        machine.w32(node_addr + 0x00, record)
        machine.w32(node_addr + 0x04, 0)                   # the chain links it below
        machine.w32(node_addr + 0x28, spec["level"] & M32)
        machine.w32(node_addr + 0x34, spec["owner"] & M32)
        machine.w32(node_addr + 0x3C, spec["flag3c"] & M32)
        owned.append((node_addr, 0x40))
        owned.append((record, 8))
        return node_addr

    unit = machine.alloc(0xB0)
    fill(unit, 0xB0, 1)
    owned.append((unit, 0xB0))
    entries = [plant_node(spec, index + 2) for index, spec in enumerate(case.get("nodes", []))]
    for index in range(len(entries)):
        machine.w32(entries[index] + 0x04, entries[index + 1] if index + 1 < len(entries) else 0)
    decoy = plant_node(case["decoy"], len(entries) + 2) if case.get("decoy") else 0
    header = 0
    if case["has_header"]:
        header = machine.alloc(16)
        fill(header, 16, 99)
        machine.w32(header + 0x00, decoy)                 # a decoy the head mutant could start at
        machine.w32(header + 0x04, entries[0] if entries else 0)
        owned.append((header, 16))
    machine.w32(unit + 0xA8, header)
    case["unit_addr"] = unit
    case["header_addr"] = header
    return [(addr, bytes(machine.read(addr, size))) for addr, size in owned]


def strictly_greater(got, want, claim):
    """A signed level compare of two planted dwords; the unsigned mutant reads them raw."""
    if claim == "level_unsigned_compare":
        return got > want
    return s32(got) > s32(want)


def expected_answer(machine, case, claim):
    """The answer a run with this claim's misreading would give on the planted bytes."""
    if not case["has_header"]:
        return 0
    header = case["header_addr"]
    start_offset = 0 if claim == "head_at_plus_zero" else 4
    base_value = (case["edx_in"] & M32) if claim == "edx_comparison_uses_input" else (-1) & M32
    node = machine.r32(header + start_offset)
    best = 0
    while node:
        record = machine.r32(node)
        word = machine.mu.mem_read(record, 2)
        node_word = word[0] | (word[1] << 8)
        if claim == "id_unsigned_compare":
            matched = node_word == (case["skill"] & M32)
        else:
            matched = (s16(node_word) & M32) == (case["skill"] & M32)
        flag_ok = claim == "flag_plus_3c_ignored" or machine.r32(node + 0x3C) == 0
        if matched and flag_ok:
            node_owner = machine.r32(node + 0x34)
            node_level = machine.r32(node + 0x28)
            if best == 0:
                best = node
            elif claim == "owner_field_ignored":
                if strictly_greater(node_level, machine.r32(best + 0x28), claim):
                    best = node
            elif node_owner == base_value:
                # a base entry takes unconditionally; that mutant makes it compare levels
                if claim != "owner_minus_one_needs_better_level" or \
                        strictly_greater(node_level, machine.r32(best + 0x28), claim):
                    best = node
            elif machine.r32(best + 0x34) != base_value:
                take = strictly_greater(node_level, machine.r32(best + 0x28), claim)
                if claim == "level_tie_replaces" and not take:
                    take = node_level == machine.r32(best + 0x28)
                if take:
                    best = node
        node = machine.r32(node + 4)
    return best


def verify(machine, case, claim=None):
    """Run the real function on the planted bytes and diff it against the model."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    snapshots = plant(machine, case)
    machine.call(FUNC, limit=50_000, edx=case["edx_in"] & M32,
                 regs={"EAX": case["unit_addr"], "ESI": case["skill"] & M32})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    want = expected_answer(machine, case, claim)
    got = machine.mu.reg_read(emu.UC_X86_REG_EAX) & M32
    if got != (want & M32):
        problems.append(f"EAX {got:#x}, want {want:#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    for addr, before in snapshots:
        after = bytes(machine.read(addr, len(before)))
        for index in range(len(before)):
            if after[index] != before[index]:
                problems.append(f"byte {addr:#x}+{index:#x} is {after[index]:#02x}, "
                                f"want {before[index]:#02x}")
                break
    return problems


def node(id_word, level, owner, flag3c=0):
    """One planted skill-list node."""
    return {"id_word": id_word & 0xFFFF, "level": level & M32,
            "owner": owner & M32, "flag3c": flag3c & M32}


def fixed_cases():
    def case(**overrides):
        merged = {"edx_in": 0, "junk": 0xA5A5_0000}
        merged.update(overrides)
        return merged

    return [
        case(has_header=False, nodes=[], skill=5),                           # no list header: 0
        case(has_header=True, nodes=[], skill=5,                             # empty list; a matching decoy sits at header+0
             decoy=node(5, 7, -1)),
        case(has_header=True, nodes=[node(5, 4, 3)], skill=5,                # a non-matching decoy hides the real head
             decoy=node(0x1234, 9, -1)),
        case(has_header=True, nodes=[node(0xFFFF, 4, 3)], skill=(-1) & M32),  # id word 0xffff matches -1 sign-extended
        case(has_header=True, nodes=[node(5, 9, -1, flag3c=0x1234)],         # +0x3c set blocks the only match
             skill=5),
        case(has_header=True, skill=7, edx_in=0x1234_0000,                   # a base entry outranks a higher level
             nodes=[node(7, 3, -1), node(7, 9, 7)]),
        case(has_header=True, skill=8,                                       # the last base entry wins outright
             nodes=[node(8, 5, -1), node(8, 2, -1)]),
        case(has_header=True, skill=9,                                       # an equal level keeps the first node
             nodes=[node(9, 4, 3), node(9, 4, 8)]),
        case(has_header=True, skill=10,                                      # levels compare signed: 0 beats -1
             nodes=[node(10, (-1) & M32, 3), node(10, 0, 4)]),
        case(has_header=True, skill=6,                                       # other ids are skipped whole
             nodes=[node(3, 1, -1), node(6, 2, 8), node(3, 99, 5)]),
        case(has_header=True, skill=11,                                      # a lone match is returned as-is
             nodes=[node(4, 1, -1), node(11, 0, (-2) & M32), node(12, 3, 7)]),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        has_header = rng.random() >= 0.15
        nodes = []
        if has_header:
            for _ in range(rng.choice((0, 1, 1, 2, 2, 3, 4, 6))):
                nodes.append({
                    "id_word": rng.choice((0, 1, 5, 0x7FFF, 0x8000, 0xFFFF,
                                           rng.randrange(0x10000))) & 0xFFFF,
                    "level": rng.choice((-5, -1, 0, 1, 2, 4, 0x7FFFFFFF,
                                         (-0x8000_0000) & M32, rng.randrange(M32 + 1))) & M32,
                    "owner": rng.choice(((-1) & M32, 3, 7, 8, 0x1234_0000,
                                         (-2) & M32, rng.randrange(M32 + 1))) & M32,
                    "flag3c": rng.choice((0, 0, 0, 0, rng.randrange(1, M32 + 1))) & M32,
                })
        if nodes and rng.random() < 0.7:
            skill = s16(rng.choice(nodes)["id_word"]) & M32
        else:
            skill = rng.choice(((-1) & M32, rng.randrange(M32 + 1)))
        decoy = None
        if has_header and rng.random() >= 0.5:
            source = nodes[rng.randrange(len(nodes))] if nodes else None
            decoy = node(source["id_word"] if source else rng.randrange(0x10000),
                         rng.randrange(M32 + 1),
                         rng.choice(((-1) & M32, 3, rng.randrange(M32 + 1))),
                         rng.choice((0, 0, rng.randrange(1, M32 + 1))))
        cases.append({"has_header": has_header, "nodes": nodes, "decoy": decoy,
                      "skill": skill,
                      "edx_in": rng.choice((0, 0, (-1) & M32, 0x1234_0000,
                                            rng.randrange(M32 + 1))),
                      "junk": rng.randrange(M32 + 1)})
    return cases


CLAIMS = ("head_at_plus_zero", "id_unsigned_compare", "flag_plus_3c_ignored",
          "owner_field_ignored", "owner_minus_one_needs_better_level",
          "level_tie_replaces", "edx_comparison_uses_input", "level_unsigned_compare")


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
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))
    for number, case in enumerate(cases):
        problems = verify(machine, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_skill_lookup")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, case in enumerate(cases):
                problems = verify(machine, case, claim)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()