# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's SUnitNPC entry check (FUN_00579360).

Run: cd tools/emu && .venv/bin/python npc_proxy_entry_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00579360

FUN_00579360 (fastcall ECX a kind, EDX a record pointer, three stack words;
ret 0xc; 200 bytes 0x579360..0x579425) answers whether a value belongs under
a keyed node of one record's list:

    00579373  CALL 0x535f10                 ; (ECX kind, EDX stack word 0,
              &stack word 0): a lookup; its answer 0 answers 1 at once
              (0057941c)
    00579385  CALL 0x536cb0                 ; (ECX kind, EDX the first
              answer, stack word 1 pushed): a second lookup whose result R is
              read; R == 0 or byte [R+4] == 0 takes the assert arm below
    then      K = stack word 1 null ? -1 : [stack word 1 + 0xc]
    assert arm: CALL 0x6280a0(stack word 1, 0x10, 0x100d, ".\\UNIT\\SUNITNPC.CPP"
              (0x6e15f0)); its answer decides (nonzero -> 1, zero -> 0)
    other arm: stack word 2 nonzero -> answer 1 at once
    else      CALL 0x535f10 again keyed by &stack word 2; [answer+8] is a chain
              of {value, key, next} nodes; the node whose +4 equals K gives its
              +0 to CALL 0x63b2c0, and that list is walked with
              CALL 0x63dfd0 / 0x63dfa0 looking for stack word 1's value: found
              -> 1, exhausted or missing -> 0.

Callers are FUN_005973f0's flag dispatch at 0x59743f and 0x59747b (the pair
`push flag; push unit; push third`; store.md:644 groups it with the vendor
proxy helpers).  inventory_mode.py registers this address but only hooks it as
a callee (its HOOKS line 34), so its body never runs there.  Every callee is
hooked; no MPQs are read.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_EIP

FUNC = 0x579360
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FIND, CHECK, ASSERT_CALL = 0x535F10, 0x536CB0, 0x6280A0
HEAD, GET, NEXT = 0x63B2C0, 0x63DFD0, 0x63DFA0
ASSERT_LINE, ASSERT_FILE = 0x100D, 0x6E15F0   # ".\\UNIT\\SUNITNPC.CPP"
CALL_LIMIT = 100_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def fixed_cases():
    """Hand-picked inputs.  Each mutant below diverges on at least one of
    these: the first lookup's zero answering 1, the record byte +4 gate, the
    stack word 2 gate (both directions), K read from [p2+0xc] rather than +4,
    nodes matched on their value word rather than key, the entry walk running
    to exhaustion without a match, and a zero assert answer."""
    return [
        # The first lookup answers 0: one event and the answer is 1.
        {"p2_block": None, "s1": 0x1234, "s2": 0xBEEF, "s3": 1,
         "finds": {0x1234: 0}, "record_byte": 1, "assert_ans": 1,
         "nodes": [], "walk": []},
        # Record missing (second lookup answers 0): the assert arm runs and
        # its nonzero answer makes it 1.
        {"p2_block": {"key": 0x77, "decoy": 0x88}, "s1": 0x1234, "s2": 0xBEEF, "s3": 1,
         "finds": {0x1234: 0x5678}, "r2": 0, "record_byte": 0, "assert_ans": 1,
         "nodes": [], "walk": []},
        # Same arm with a zero assert answer: it answers 0.
        {"p2_block": {"key": 0x77, "decoy": 0x88}, "s1": 0x1234, "s2": 0xBEEF, "s3": 1,
         "finds": {0x1234: 0x5678}, "r2": 0, "record_byte": 0, "assert_ans": 0,
         "nodes": [], "walk": []},
        # A record whose byte +4 is clear takes the assert arm even though
        # stack word 2 is nonzero.
        {"p2_block": {"key": 0x77, "decoy": 0x88}, "s1": 0x1234, "s2": 0xBEEF, "s3": 1,
         "finds": {0x1234: 0x5678, 1: 0x9ABC}, "r2": 0x4000, "record_byte": 0,
         "assert_ans": 1, "nodes": [{"v": 0xAAAA, "k": 0x77}], "walk": [0xBEEF]},
        # A record with the byte set and stack word 2 nonzero: it answers 1
        # after the two lookups.
        {"p2_block": {"key": 0x77, "decoy": 0x88}, "s1": 0x1234, "s2": 0xBEEF, "s3": 1,
         "finds": {0x1234: 0x5678, 1: 0x9ABC}, "r2": 0x4000, "record_byte": 1,
         "assert_ans": 1, "nodes": [{"v": 0xAAAA, "k": 0x77}], "walk": [0xBEEF]},
        # The full walk: the first node's key equals the decoy at [p2+4], the
        # second matches [p2+0xc]; its value word heads the list and stack
        # word 1's value is found on the second entry.
        {"p2_block": {"key": 0x77, "decoy": 0x99}, "s1": 0x1234, "s2": 0xBEEF, "s3": 0,
         "finds": {0x1234: 0x5678, 0: 0x9ABC}, "r2": 0x4000, "record_byte": 1,
         "assert_ans": 1,
         "nodes": [{"v": 0xAAAA, "k": 0x99}, {"v": 0xBBBB, "k": 0x77}],
         "walk": [0x7777, 0xBEEF]},
        # No node carries the key: it answers 0 after the chain is read.
        {"p2_block": {"key": 0x77, "decoy": 0x99}, "s1": 0x1234, "s2": 0xBEEF, "s3": 0,
         "finds": {0x1234: 0x5678, 0: 0x9ABC}, "r2": 0x4000, "record_byte": 1,
         "assert_ans": 1,
         "nodes": [{"v": 0xAAAA, "k": 0x98}, {"v": 0xBBBB, "k": 0x9A}], "walk": [0xBEEF]},
        # A node matches but its value word has no entry: the head call
        # answers 0 and it answers 0.
        {"p2_block": {"key": 0x77, "decoy": 0x99}, "s1": 0x1234, "s2": 0xBEEF, "s3": 0,
         "finds": {0x1234: 0x5678, 0: 0x9ABC}, "r2": 0x4000, "record_byte": 1,
         "assert_ans": 1, "nodes": [{"v": 0xBBBB, "k": 0x77}], "walk": []},
        # The entry list is walked to exhaustion: every value differs from
        # stack word 1 and it answers 0.
        {"p2_block": {"key": 0x77, "decoy": 0x99}, "s1": 0x1234, "s2": 0xBEEF, "s3": 0,
         "finds": {0x1234: 0x5678, 0: 0x9ABC}, "r2": 0x4000, "record_byte": 1,
         "assert_ans": 1, "nodes": [{"v": 0xBBBB, "k": 0x77}],
         "walk": [0x7777, 0x8888]},
    ]


def random_case(rng):
    """Random kind and record words, stack words kept distinct so the two
    lookups stay keyed apart, a record with either byte +4 value, nodes whose
    keys may or may not carry K and a walk that may or may not hold stack word
    1's value."""
    s1 = rng.getrandbits(32) | 1
    s3 = rng.choice((0, 0, 1, 1)) or rng.getrandbits(32) | 1
    while s3 == s1:
        s3 = rng.getrandbits(32) | 1
    p2_block = None if rng.random() < 0.25 else {"key": rng.randrange(1, 0x100),
                                                 "decoy": rng.randrange(0x8000, 0x9000)}
    finds = {s1: rng.choice((0, 0, rng.getrandbits(32))), s3: rng.choice((0, rng.getrandbits(32)))}
    nodes = []
    for _ in range(rng.randrange(0, 4)):
        if p2_block is not None and rng.random() < 0.6:
            key = p2_block["key"] if rng.random() < 0.7 else p2_block["decoy"]
        else:
            key = rng.randrange(1, 0x100)
        nodes.append({"v": rng.getrandbits(32) | 1, "k": key})
    walk = [rng.randrange(1 << 32) for _ in range(rng.randrange(0, 4))]
    if rng.random() < 0.5:
        s2_value = rng.choice(walk) if walk else 0xBEEF
    else:
        s2_value = rng.getrandbits(32)
    return {"p2_block": p2_block, "s1": s1, "s2": s2_value,
            "s3": s3, "finds": finds,
            "r2": rng.choice((0, 0, rng.getrandbits(32))),
            "record_byte": rng.choice((0, 1, 1)), "assert_ans": rng.choice((0, 1, 1)),
            "nodes": nodes, "walk": walk}


class Rig:
    """One emulator; each case builds the record blocks and calls
    FUN_00579360 with ECX/EDX and three stack words.  The six callees log and
    answer from the case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = []
        self.finds = {}
        self.head_answers = {}
        self.r2_answer = 0
        self.assert_answer = 1
        self.zero_record = machine.alloc(0xC)     # stands in for a zero third-lookup answer
        self.s3_key = None

        def lookup(current):
            """FUN_00535f10: fastcall with one stack word, its pointer's
            value is the key (ret 4)."""
            key = current.r32(current.arg(0))
            self.events.append(("find", current.mu.reg_read(UC_X86_REG_EDX), key))
            answer = self.finds.get(key, 0)
            if answer == 0 and key == self.s3_key:
                return self.zero_record          # the body dereferences [answer+8] at once
            return answer

        def second_lookup(current):
            """FUN_00536cb0: the pushed word is stack word 1 (ret 4)."""
            block = current.arg(0)
            key = current.r32(block + 0xC) if block else -1
            self.events.append(("check", current.mu.reg_read(UC_X86_REG_EDX), key))
            return self.r2_answer

        def assert_call(current):
            """FUN_006280a0: four stack words (ret 0x10)."""
            self.events.append(("assert", *(current.arg(i) for i in range(4))))
            return self.assert_answer

        def list_head(current):
            """FUN_0063b2c0: the matched node's value word (ret 4)."""
            value = current.arg(0)
            self.events.append(("head", value))
            return self.head_answers.get(value, 0)

        def entry_value(current):
            """FUN_0063dfd0: an entry block's value word (ret 4)."""
            block = current.arg(0)
            self.events.append(("get", current.r32(block)))
            return current.r32(block)

        def entry_next(current):
            """FUN_0063dfa0: an entry block's next link (ret 4); the log
            carries the pointed-to value, -1 for the null end."""
            block = current.arg(0)
            following = current.r32(block + 4)
            self.events.append(("next", current.r32(following) if following else -1))
            return following

        machine.hook(FIND, lookup, 1)
        machine.hook(CHECK, second_lookup, 1)
        machine.hook(ASSERT_CALL, assert_call, 4)
        machine.hook(HEAD, list_head, 1)
        machine.hook(GET, entry_value, 1)
        machine.hook(NEXT, entry_next, 1)

    def run(self, case):
        machine = self.machine
        del self.events[:]
        self.finds = dict(case["finds"])
        self.head_answers = {}
        self.s3_key = case["s3"]
        p2 = 0
        if case.get("p2_block") is not None:
            block = case["p2_block"]
            p2 = machine.alloc(0x10)
            machine.w32(p2 + 4, block["decoy"])
            machine.w32(p2 + 0xC, block["key"])
        self.r2_answer = 0
        if case.get("r2"):
            record = machine.alloc(8)
            machine.mu.mem_write(record + 4, bytes([case["record_byte"]]))
            self.r2_answer = record
        self.assert_answer = case["assert_ans"]
        if self.finds.get(case["s3"], 0):
            record = machine.alloc(0xC)
            first, previous = 0, 0
            for node in case["nodes"]:
                slot = machine.alloc(0xC)
                machine.w32(slot, node["v"])
                machine.w32(slot + 4, node["k"])
                if previous:
                    machine.w32(previous + 8, slot)
                else:
                    first = slot
                previous = slot
            machine.w32(record + 8, first)
            self.finds[case["s3"]] = record      # a readable stand-in; the model only needs its truth
        for node_value in {node["v"] for node in case["nodes"]}:
            blocks = [machine.alloc(8) for _ in case["walk"]]
            for index, (block, value) in enumerate(zip(blocks, case["walk"])):
                machine.w32(block, value)
                if index + 1 < len(blocks):
                    machine.w32(block + 4, blocks[index + 1])
            self.head_answers[node_value] = blocks[0] if blocks else 0
        ret = machine.call(FUNC, case["s1"], case["s2"], case["s3"],
                           ecx=case.get("p1", 0x3141), edx=p2, limit=CALL_LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        return {"events": list(self.events), "eip": eip, "ret": ret & 0xFFFFFFFF}


def model(case, mutation=None):
    """The events and the answer game.exe should produce.  Mutants bend one
    detail each."""
    s1, s2, s3 = case["s1"], case["s2"], case["s3"]
    finds = case["finds"]
    events = []
    r1 = finds.get(s1, 0)
    events.append(("find", s1, s1))
    if r1 == 0:
        if mutation != "first_find_zero_returns_zero":
            return {"events": events, "ret": 1}
        # the mutant carries on as if the lookup had answered a record
    p2_block = case.get("p2_block")
    k = (p2_block["key"] if mutation != "k_from_wrong_field" else p2_block["decoy"]) \
        if p2_block is not None else -1
    events.append(("check", r1, k if p2_block is not None else -1))
    valid = bool(case.get("r2")) and (case["record_byte"] == 1 or mutation == "record_byte_gate_dropped")
    if not valid:
        events.append(("assert", s2, 0x10, ASSERT_LINE, ASSERT_FILE))
        answer = 1 if mutation == "assert_zero_returns_one" else case["assert_ans"]
        return {"events": events, "ret": 1 if answer != 0 else 0}
    if (s3 != 0) != (mutation == "s3_gate_inverted"):
        return {"events": events, "ret": 1}
    events.append(("find", s1, s3))
    matched = None
    for node in case["nodes"]:
        key_field = node["v"] if mutation == "match_on_value_field" else node["k"]
        if key_field == k:
            matched = node
            break
    if not finds.get(s3, 0) or matched is None:
        return {"events": events, "ret": 0}
    events.append(("head", matched["v"]))
    walk = case["walk"]
    for index, value in enumerate(walk):
        events.append(("get", value))
        if value == s2:
            return {"events": events, "ret": 1}
        following = walk[index + 1] if index + 1 < len(walk) else -1
        events.append(("next", following))
    return {"events": events, "ret": 0 if mutation != "walk_exhaust_returns_one" else 1}


MUTATIONS = ("first_find_zero_returns_zero", "record_byte_gate_dropped",
             "s3_gate_inverted", "k_from_wrong_field", "match_on_value_field",
             "walk_exhaust_returns_one", "assert_zero_returns_one")


def describe(got, want):
    """A short line naming the first difference."""
    for index in range(max(len(got), len(want))):
        left = got[index] if index < len(got) else None
        right = want[index] if index < len(want) else None
        if left != right:
            return f"first difference at event {index}: got={left!r} want={right!r}"
    return ""


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        message = describe(got["events"], want["events"])
        if message:
            return f"case {number} FUN_{FUNC:08x}: {message}"
        if got["ret"] != want["ret"]:
            return (f"case {number} FUN_{FUNC:08x}: ret got=0x{got['ret']:x} "
                    f"want=0x{want['ret']:x}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} npc_proxy_entry_check ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()