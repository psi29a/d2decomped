# SPDX-License-Identifier: GPL-3.0-or-later
r"""item_index_giving_skill against game.exe (FUN_00568dc0).

    cd tools/emu && .venv/bin/python item_index_giving_skill.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00568dc0

FUN_00568dc0 (`0x568dc0..0x568e50`, one stack word the function pops with
`RET 4`) answers which inventory item gives a skill, for the .d2s header
writer: d2s-header.md:19 records the hotkey/hand slots as "u16 skill ... and
u16 item index (`FUN_00568dc0`: which item gives the skill; 0 none)". A key
of -1 answers 0 without touching memory; a null inventory at unit+0x60 reads
that word and answers 0 as well. Otherwise the function walks the stored
items with the trio collision.md documents around [unit+0x60] —
`FUN_0063b2c0` the first node, `FUN_0063dfd0` a node's carried item,
`FUN_0063dfa0` the next node — and compares each carried item's +0xc word
against the key (a null item compares -1). The first match answers its 1-based
position in the returned word (`MOV AX,BX`); EAX's other bits are whatever the
last hooked walker call left there. A match found at a position from 0x7fff
goes through an assert block instead (line 0x185, the empty string at
0x6cc837, then the fatal exit that never returns). No match answers 0. Five
call sites, all in the save writer FUN_00568f20: the
16-hotkey loop at 0x569129 and the left/right skill and swap-pair slots at
0x56916c/0x5691a2/0x5691db/0x569214.

## Oracle

The three walkers, the assert-address getter and the two error-path calls are
hooks; each logs its arguments and answers a value planted per case (the
walkers answer node/item pointers from a planted chain). The unit is planted
in scratch memory with its +0x60 word set to an inventory sentinel or to 0,
and every carried item gets its +0xc comparison word plus a distinct junk at
+0x8. Fixed cases cover the -1 key over a would-be matcher, a null inventory,
a match at the first position, a null-item node under a key of 0 that must
not match it, a match at exactly 0x7fff with the chain continuing after it,
and an exhausted walk; random cases re-roll the chain length, the key, the
null items and the membership. The model replays the search from the planted
inputs only. Eight planted defects — `sentinel_key_ignored`,
`null_inventory_walked`, `position_zero_based`,
`assert_threshold_off_by_one`, `null_item_key_zeroed`, `match_requires_next`,
`item_key_offset_wrong` and `fatal_result_zeroed` — diverge on a fixed case,
so each is caught at the default count and at `--count 1`. The observables
are the event stream, EAX, EBX/ESI/EDI (the fatal path leaves the counter and
the match facts in them instead of the sentinels) and ESP at the end.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x568DC0             # item_index_giving_skill: one stack word, RET 4
UNIT_INV_OFF = 0x60         # the unit's inventory head (collision.md, SUnit.cpp)
FIRST = 0x63B2C0            # first stored-item node of the inventory; nstack 1 (ret 4)
TO_ITEM = 0x63DFD0          # the item a node carries; nstack 1
NEXT_NODE = 0x63DFA0        # the next node; nstack 1
CALLER_ADDR = 0x408090      # d2d_assert_caller_address: plain RET, returns its own return address
LOGGER = 0x408A60           # the error logger; nstack 0, the caller does ADD ESP,0xc
FATAL = 0x681E09            # the no-return tail; the hook ends execution at RET_MAGIC instead
STRING = 0x6CC837           # the empty string the assert block pushes (runtime-support.md)
ASSERT_LINE = 0x185         # the line word the assert block pushes
POS_LIMIT = 0x7FFF          # a match at a position from this on is fatal
CALL_LIMIT = 4_000_000      # the 0x7fff fixed case walks that many nodes
D_EBX = 0xB3E8C0DE
D_ESI = 0xC1E51DE5
D_EDI = 0xD1DA24D0


class Rig:
    """Runs FUN_00568dc0 on game.exe with the six callees hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.first_node = 0
        self.item_of = {}
        self.next_of = {}
        self.caller_answer = 0
        self.fatal_answer = 0

    def install(self):
        m = self.machine

        def first_hook(e):
            self.events.append(("first", e.arg(0) & 0xFFFFFFFF))
            return self.first_node

        def to_item_hook(e):
            self.events.append(("item", e.arg(0) & 0xFFFFFFFF))
            return self.item_of.get(e.arg(0) & 0xFFFFFFFF, 0)

        def next_hook(e):
            self.events.append(("next", e.arg(0) & 0xFFFFFFFF))
            return self.next_of.get(e.arg(0) & 0xFFFFFFFF, 0)

        def caller_addr_hook(e):
            self.events.append(("caller_addr", e.arg(0)))
            return self.caller_answer

        def log_hook(e):
            self.events.append(("log", e.arg(0), e.arg(1)))
            return 0

        def fatal_hook(e):
            self.events.append(("fatal", e.arg(0) & 0xFFFFFFFF))
            e.mu.mem_write(e.mu.reg_read(emu.UC_X86_REG_ESP), emu.RET_MAGIC.to_bytes(4, "little"))
            return self.fatal_answer

        m.hook(FIRST, first_hook, 1)
        m.hook(TO_ITEM, to_item_hook, 1)
        m.hook(NEXT_NODE, next_hook, 1)
        m.hook(CALLER_ADDR, caller_addr_hook, 0)
        m.hook(LOGGER, log_hook, 0)
        m.hook(FATAL, fatal_hook, 1)

    def plan(self, case):
        """Plant the unit, its +0x60 word and a stored-item chain behind it."""
        m = self.machine
        rng = random.Random(case["_rng"])
        chain = case["chain"]
        key = case["key"] & 0xFFFFFFFF
        unit = m.alloc(0x80)
        inv = 0 if case.get("inv_null") else (rng.randrange(0x1000, 0xF0000000) | 0x40)
        m.w32(unit + UNIT_INV_OFF, inv)
        node_base = rng.randrange(0x1000, 0xC0000000) // 8 * 8
        nodes = [node_base + 8 * i for i in range(len(chain))]
        item_area = m.alloc(0x20 * max(sum(1 for entry in chain if not entry.get("null_item")), 1))
        junk = rng.randrange(0x1000, 0xF0000000) | 1
        while junk == key:                 # the +0x8 reader must never answer the key by accident
            junk = rng.randrange(0x1000, 0xF0000000) | 1
        slot = 0
        items = []
        cmp_values = []
        for entry in chain:
            if entry.get("null_item"):
                items.append(0)
                cmp_values.append(None)
                continue
            item = item_area + slot * 0x20
            slot += 1
            value = key if entry["match"] else (key + rng.randrange(1, 0x80000)) & 0xFFFFFFFF
            m.w32(item + 0xC, value)
            m.w32(item + 0x8, junk)
            items.append(item)
            cmp_values.append(value)
        self.first_node = nodes[0] if chain else 0
        self.item_of = dict(zip(nodes, items))
        self.next_of = {nodes[i]: (nodes[i + 1] if i + 1 < len(nodes) else 0) for i in range(len(nodes))}
        self.caller_answer = rng.randrange(0x20000000, 0x7F000000)
        self.fatal_answer = rng.randrange(0x20000000, 0x7F000000)
        case["_unit"] = unit
        case["_inv"] = inv
        case["_nodes"] = nodes
        case["_cmp"] = cmp_values
        case["_junk"] = junk
        case["_eax_in"] = rng.randrange(0x10000) << 16
        case["_va"] = self.caller_answer
        case["_vf"] = self.fatal_answer


def model_call(case, mutation=None):
    """Replays the search from the planted inputs only; returns the expected observables."""
    key = case["key"] & 0xFFFFFFFF
    nodes = case["_nodes"]
    cmp_values = case["_cmp"]
    inv = case["_inv"]
    s0 = emu.STACK + emu.STACK_SIZE - 0x1000
    events = []

    def refuse(eax):
        return {"events": events, "eax": eax & 0xFFFFFFFF, "ebx": D_EBX, "esi": D_ESI,
                "edi": D_EDI, "esp": s0}

    # The -1 key refuses before any register is touched, so EAX keeps its entry value;
    # the null inventory loads 0 into EAX itself (MOV EAX,[EDX+0x60]) before refusing.
    if key == 0xFFFFFFFF and mutation != "sentinel_key_ignored":
        return refuse(case["_eax_in"])
    if inv == 0 and mutation != "null_inventory_walked":
        return refuse(0)

    events.append(("first", inv))
    position = 0 if mutation == "position_zero_based" else 1
    matched_at = None
    for index, node in enumerate(nodes):
        events.append(("item", node))
        nxt = nodes[index + 1] if index + 1 < len(nodes) else 0
        events.append(("next", node))
        value = -1 if cmp_values[index] is None else cmp_values[index]
        if mutation == "null_item_key_zeroed" and cmp_values[index] is None:
            value = 0
        if mutation == "item_key_offset_wrong" and cmp_values[index] is not None:
            value = case["_junk"]           # the model reads +0x8 where the function reads +0xc
        if value == key:
            last = nxt == 0
            if not (mutation == "match_requires_next" and last):
                matched_at = index          # 1-based position is index+1 in the real count
                break
        position += 1

    if matched_at is None:
        # exhausted walk: the final walker call answered 0 (the chain's end), so EAX is 0
        return {"events": events, "eax": 0, "ebx": D_EBX, "esi": D_ESI, "edi": D_EDI, "esp": s0}

    matched_pos = matched_at + 1            # the true count; a mutant's own count is off by one
    real_count = position if mutation == "position_zero_based" else matched_pos
    fatal_fires = (real_count >= POS_LIMIT) if mutation != "assert_threshold_off_by_one" else (real_count > POS_LIMIT)
    if not fatal_fires:
        # `MOV AX,BX` writes the position into the low word; the upper half is whatever the
        # matched node's NEXT call answered (the last hook to run before the epilogue).
        y = nodes[matched_at + 1] if matched_at + 1 < len(nodes) else 0
        return {"events": events, "eax": (y & 0xFFFF0000) | (real_count & 0xFFFF),
                "ebx": D_EBX, "esi": D_ESI, "edi": D_EDI, "esp": s0}

    events.append(("caller_addr", ASSERT_LINE))
    events.append(("log", STRING, case["_va"]))
    events.append(("fatal", 0xFFFFFFFF))
    match_next = nodes[matched_at + 1] if matched_at + 1 < len(nodes) else 0
    return {"events": events,
            "eax": 0 if mutation == "fatal_result_zeroed" else case["_vf"],
            "ebx": real_count & 0xFFFFFFFF,
            "esi": match_next,
            "edi": key,
            "esp": s0 - 24}                 # the four frame words stay pushed below ESP


def random_case(rng):
    """A chain of stored items, a key and an inventory state to walk (or not)."""
    total = rng.randrange(0, 8)
    inv_null = rng.random() < 0.15
    chain = [{"match": False, "null_item": rng.random() < 0.2} for _ in range(total)]
    candidates = [i for i, entry in enumerate(chain) if not entry["null_item"]]
    if candidates and rng.random() < 0.6:
        chain[rng.choice(candidates)]["match"] = True
    if rng.random() < 0.15:
        key = -1
    elif rng.random() < 0.2:
        key = 0
    else:
        key = rng.randrange(1, 0x8000)
    return {"key": key, "chain": chain, "inv_null": inv_null}


def fixed_cases():
    """One case per behaviour the function pins down; the mutants diverge on these."""
    long_chain = [{"match": False, "null_item": False} for _ in range(0x7FFF + 2)]
    long_chain[0x7FFE]["match"] = True       # the match sits at the 1-based position 0x7fff
    return [
        # a key of -1 answers 0 even though a later item would match it
        {"key": -1, "chain": [{"match": False}, {"match": True}], "inv_null": False},
        # a null inventory answers 0 before any walker call, matcher or not
        {"key": 0x2468, "chain": [{"match": True}], "inv_null": True},
        # the first stored item matches: position 1, and its next-node answer is 0
        {"key": 0x3141, "chain": [{"match": True}]},
        # a key of 0 must not match the null-item node (-1); the real match sits second
        {"key": 0, "chain": [{"null_item": True}, {"match": True}]},
        # the fatal threshold itself: a match at exactly 0x7fff with the chain continuing
        {"key": 0x4BEEF, "chain": long_chain, "inv_null": False},
        # an exhausted walk over six items answers 0; one of them carries no item
        {"key": 0x1F1F, "chain": [{"null_item": True}] + [{"match": False} for _ in range(5)], "inv_null": False},
    ]


MUTATIONS = [
    "sentinel_key_ignored",                # the -1 key runs the walk instead of answering 0
    "null_inventory_walked",               # a null inventory still calls the first walker
    "position_zero_based",                 # the counter starts at 0, so the answer is one low
    "assert_threshold_off_by_one",         # the assert fires above 0x7fff instead of from it
    "null_item_key_zeroed",                # a null-item node compares as key 0 instead of -1
    "match_requires_next",                 # a match on the last node is ignored
    "item_key_offset_wrong",               # the comparison reads item +0x8 instead of +0xc
    "fatal_result_zeroed",                 # the fatal path answers 0 instead of leaving EAX at the hook's value
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    for number in range(max(count, len(FIXED))):
        case = FIXED[number] if number < len(FIXED) else random_case(rng)
        case["_rng"] = rng.randrange(1 << 30)
        rig.plan(case)                    # plant first: the model reads only planted inputs and constants
        want = model_call(case, mutation)
        result = run(rig, case)
        for field in ("events", "eax", "ebx", "esi", "edi", "esp"):
            if result[field] != want[field]:
                return f"case {number}: {field} {result[field]!r}, expected {want[field]!r}"
    return None


FIXED = fixed_cases()


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    rig.events.clear()
    m.call(FUNC, case["key"], edx=case["_unit"], limit=CALL_LIMIT,
           regs={"eax": case["_eax_in"], "ebx": D_EBX, "esi": D_ESI, "edi": D_EDI})
    if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {
        "events": list(rig.events),
        "eax": m.mu.reg_read(emu.UC_X86_REG_EAX) & 0xFFFFFFFF,
        "ebx": m.mu.reg_read(emu.UC_X86_REG_EBX) & 0xFFFFFFFF,
        "esi": m.mu.reg_read(emu.UC_X86_REG_ESI) & 0xFFFFFFFF,
        "edi": m.mu.reg_read(emu.UC_X86_REG_EDI) & 0xFFFFFFFF,
        "esp": m.mu.reg_read(emu.UC_X86_REG_ESP) & 0xFFFFFFFF,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()