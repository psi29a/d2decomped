# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a9b80 (skill_count_search_4) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_count_search_4.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004a9b80

FUN_004a9b80 is the fourth byte-identical scroll/tome count search
(skills.md "Skill list accessors and the hotkey sweep", bugs.md 24): fastcall
with the unit in ECX and the skill id in EDX, it walks the unit's skill list
and stops at the first node whose record (FUN_00644140) is non-null, whose
count (FUN_006450F0) is signed above zero and whose record's first short
sign-extended equals the id; every path then falls into XOR EAX,EAX, so the
answer is always 0. The registered probe skill_count_search.py only prints
that constant. This harness executes the body with the four accessors hooked
to faithful memory-reading models and a log: ("first", unit), then per node
("record", node) / ("count", node) / ("next", node) in the order the real
accessors run (0x4a9b87..0x4a9bbd). It checks the walk stops at the right
node and no earlier, the null-unit case makes no calls at all, EAX is 0 on
every path including a hit, EBX/ESI are restored and the stack is back.

Mutants, each on the model side only: the null unit expected to call the
first accessor anyway; the count expected as unsigned so a negative one is
eligible; the record's full dword expected against the id instead of its
sign-extended first short; the scan expected to walk past a match; the found
node expected as the return value; the count expected even on a null record;
EBX expected left at the id. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4A9B80
FIRST_G = 0x620150                   # unit_skill_first(unit), ret 4; asserts on null
RECORD_G = 0x644140                  # skill_record(node in ECX), plain RET
COUNT_G = 0x6450F0                   # skill_node_count(node), ret 4; asserts on null
NEXT_G = 0x6438F0                    # skill_node_next(node), ret 4

M32 = 0xFFFFFFFF


def s16(value):
    value &= 0xFFFF
    return value - 0x10000 if value >= 0x8000 else value


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """The machine and the log of ordered accessor calls."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        machine.hook(FIRST_G, self.first, 1)
        machine.hook(RECORD_G, self.record, 0)
        machine.hook(COUNT_G, self.count, 1)
        machine.hook(NEXT_G, self.next, 1)

    def first(self, machine):
        unit = machine.arg(0) & M32
        self.log.append(("first", unit))
        header = machine.r32(unit + 0xA8) if unit else 0
        return machine.r32(header + 4) if header else 0

    def record(self, machine):
        node = machine.mu.reg_read(emu.UC_X86_REG_ECX) & M32
        self.log.append(("record", node))
        return machine.r32(node) if node else 0

    def count(self, machine):
        node = machine.arg(0) & M32
        self.log.append(("count", node))
        # the real one asserts on a null node and exits; this never happens here
        return machine.r32(node + 0x30) if node else 0

    def next(self, machine):
        node = machine.arg(0) & M32
        self.log.append(("next", node))
        return machine.r32(node + 4) if node else 0


def plant(machine, case):
    """The unit's +0xa8 header chain and every node's record and count."""
    if case["unit"]:
        machine.w32(case["unit"] + 0xA8, case["header"])
        machine.w32(case["header"] + 4,
                    case["nodes"][0]["address"] if case["nodes"] else 0)
    for node in case["nodes"]:
        machine.mu.mem_write(node["address"], bytes(0x40))
        machine.w32(node["address"] + 4, node.get("next", 0))
        machine.w32(node["address"] + 0x30, node["count"] & M32)
        if node["record_word"] is not None:
            machine.mu.mem_write(node["record"], bytes(8))
            machine.w32(node["record"], node["record_word"])
            machine.w32(node["address"], node["record"])    # skill_record reads [node]


def first_match_node(case):
    """The first node the true scan stops at, or None (count signed above zero)."""
    for node in case["nodes"]:
        if (node["record_word"] is not None and s32(node["count"] & M32) > 0
                and s16(node["record_word"]) == s32(case["skill_id"] & M32)):
            return node
    return None


def expected_log(machine, case, claim):
    unit = case["unit"] & M32
    if unit == 0:
        return [("first", 0)] if claim == "null_unit_walks_anyway" else []
    entries = [("first", unit)]
    skill_id = case["skill_id"] & M32
    nodes = case["nodes"]
    index = 0
    while index < len(nodes):
        node = nodes[index]
        entries.append(("record", node["address"]))
        stopped = False
        if node["record_word"] is not None:
            entries.append(("count", node["address"]))
            count = node["count"] & M32
            eligible = (count != 0) if claim == "count_unsigned" else s32(count) > 0
            if eligible and claim != "count_never_on_null_record":
                word = node["record_word"] & M32
                if claim == "match_uses_full_dword":
                    matches = word == skill_id
                else:
                    matches = s16(word) == s32(skill_id)
                stopped = matches
            if not stopped or (claim == "walks_past_match" and index + 1 < len(nodes)):
                entries.append(("next", node["address"]))
        else:
            if claim == "count_never_on_null_record":
                entries.append(("count", node["address"]))   # the count before the record check
            entries.append(("next", node["address"]))
        if stopped and claim != "walks_past_match":
            break
        index += 1
    return entries


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    plant(machine, case)
    machine.call(FUNC, ecx=case["unit"], edx=case["skill_id"], limit=50_000,
                 regs={"EBX": case["ebx_sentinel"], "ESI": case["esi_sentinel"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    want_eax = 0
    if claim == "returns_node_pointer":
        found = first_match_node(case)
        if found:
            want_eax = found["address"]
    got_eax = machine.mu.reg_read(emu.UC_X86_REG_EAX) & M32
    if got_eax != (want_eax & M32):
        problems.append(f"EAX {got_eax:#x}, want {want_eax:#x}")
    want_ebx = case["skill_id"] & M32 if claim == "ebx_left_at_id" else case["ebx_sentinel"]
    got_ebx = machine.mu.reg_read(emu.UC_X86_REG_EBX) & M32
    if got_ebx != (want_ebx & M32):
        problems.append(f"EBX {got_ebx:#x}, want {want_ebx:#x}")
    got_esi = machine.mu.reg_read(emu.UC_X86_REG_ESI) & M32
    if got_esi != (case["esi_sentinel"] & M32):
        problems.append(f"ESI {got_esi:#x}, want {case['esi_sentinel'] & M32:#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    want_log = expected_log(machine, case, claim)
    if rig.log != want_log:
        for index, (got_entry, expect) in enumerate(zip(rig.log, want_log)):
            if got_entry != expect:
                rendered = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in got_entry)
                wanted = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in expect)
                problems.append(f"call {index}: {rendered}, want {wanted}")
                break
        else:
            problems.append(f"{len(rig.log)} calls, want {len(want_log)}")
    return problems


def fixed_cases():
    def node(record_word, count, record_words_beyond=None):
        return {"record_word": record_word, "count": count & M32}

    def case(skill_id=7, nodes=(), unit_set=True):
        return {"skill_id": skill_id & M32, "nodes": list(nodes), "unit_set": unit_set,
                "ebx_sentinel": 0xDEAD_0001, "esi_sentinel": 0xBEEF_0002}

    return [
        case(7, ()),                                                   # empty chain: first only
        case(7, (node(7, 5),)),                                        # one match: record, count, stop
        case(7, (node(7, 5), node(9, 2))),                             # a match then another node
        case(7, (node(None, 5), node(7, 3))),                          # null record then a match
        case(7, (node(7, M32 - 1),)),                                  # a negative count is not eligible
        case(-1, (node(0x00B7_FFFF, 4),)),                             # the id is the word, not the dword
        case(0x1_0000, (node(-1, 4),)),                                # an id beyond the short range
        case(7, (node(7, 4),), unit_set=False),                        # null unit: no calls at all
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        length = rng.randrange(4)
        nodes = []
        for _index in range(length):
            record_word = rng.choice((None, 7, -1 & M32, rng.randrange(M32 + 1),
                                      rng.choice((0, 1)) | (rng.randrange(M32 + 1) & 0xFFFF_0000)))
            count_value = rng.choice((0, 1, 5, M32 - 1, rng.randrange(M32 + 1)))
            nodes.append({"record_word": record_word, "count": count_value})
        cases.append({"skill_id": rng.choice((7, -1 & M32, 0x1_0000, rng.randrange(M32 + 1))),
                      "nodes": nodes,
                      "unit_set": rng.random() >= 0.2,
                      "ebx_sentinel": (rng.randrange(M32 + 1) | 1),
                      "esi_sentinel": (rng.randrange(M32 + 1) | 3)})
    return cases


CLAIMS = ("null_unit_walks_anyway", "count_unsigned", "match_uses_full_dword",
          "walks_past_match", "returns_node_pointer", "count_never_on_null_record",
          "ebx_left_at_id")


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
        case["unit"] = machine.alloc(0x100) if case["unit_set"] else 0
        case["header"] = machine.alloc(0x20)
        for node in case["nodes"]:
            node["address"] = machine.alloc(0x40)
            node["record"] = machine.alloc(0x10) if node["record_word"] is not None else 0
        link = None
        for node in reversed(case["nodes"]):
            node["next"] = link or 0
            link = node["address"]
        problems = verify(rig, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} skill_count_search_4")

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


if __name__ == "__main__":
    main()