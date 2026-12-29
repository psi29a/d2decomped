# SPDX-License-Identifier: GPL-3.0-or-later
r"""unit_hand_snapshot against game.exe (FUN_004c1160).

    cd tools/emu && .venv/bin/python unit_hand_snapshot.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c1160

FUN_004c1160 (159 bytes, `0x4c1160..0x4c11fd`, EAX a unit and ESI the record,
bare RET, the pushed EBX/EDI restored on both exits) fills equipment-check.md's
stats record: stats 6, 8 and 10 (life, mana, stamina) through `unit_stat_value`
(0x625480, stdcall three words) at +0/+4/+8, then the left hand (`left_skill`,
0x620190) and the right hand (`right_skill`, 0x6201d0). Each hand block stores
`FUN_00643ad0`'s owner word (node +0x34) at +0x18 / +0x14 and `FUN_00643ce0`'s
skill id at +0x10 / +0xc, with file `.\UNIT\Item.cpp` (0x6dab78, collision.md
:4224) and line 0x155 / 0x161; a hand with no node stores -1 and 0. XrefsTo
measured 2026-12-24 lists one caller, `equipment_check` (0x4c1350) at 0x4c1392,
and `FUN_004c1200` (skill_sync_readback) reads the two id/owner pairs back at
0x4c167d. items_traces2.py's `snapshot` models the same shape for
`FUN_0055d9d0` with different line numbers.

## Oracle

The five callees are hooks with the stdcall `RET n` each disassembly confirms
(`0x625480`: 0xc at 0x62548b/0x62549a; `0x620190`/`0x6201d0`: 4 at 0x6201c5;
`0x643ad0`: 4 at 0x643afd; `0x643ce0`: 0xc). The stat answers and the two hand
nodes are planted, and the owner/id answers are derived from the node each block
passed, so a block that reads the other hand's pointer shows up in the events.
Fixed cases cover: no hands, each hand alone, both hands, both hands holding the
same node, a null unit and a record whose incoming words are stale. Random ones
re-roll those choices. Ten planted defects (`stats_order_swapped`,
`owner_word_dropped`, `id_word_dropped`, `hands_swapped`, `absent_hand_owner_zero`,
`absent_hand_id_minus_one`, `line_numbers_swapped`, `file_pointer_swapped`,
`null_hand_still_reads` and `second_hand_needs_first`) diverge on a fixed case,
so each is caught at the default count and at `--count 1`. The harness checks
EBX comes back as the sentinel, ESI as the record pointer it came in with,
EDI carries the unit pointer it took in, the record's seven words match the
model, and ESP ends balanced.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C1160           # EAX unit, ESI record, bare RET
STAT_VALUE = 0x625480     # unit_stat_value(unit, stat id, layer), stdcall, ret 0xc
LEFT = 0x620190           # left_skill: the skill list's +8, stdcall, ret 4
RIGHT = 0x6201D0          # right_skill: the skill list's +0xc, stdcall, ret 4
NODE_OWNER = 0x643AD0     # node +0x34, the owning unit; -1 for a null node, ret 4
NODE_ID = 0x643CE0        # *(short *)node, stdcall (node, file, line), ret 0xc
ITEM_CPP = 0x6DAB78       # ".\UNIT\Item.cpp" (collision.md:4224)
LINE_L, LINE_R = 0x155, 0x161
STAT_IDS = (6, 8, 0xA)    # life, mana, stamina
OFF_LIFE, OFF_MANA, OFF_STAM = 0x0, 0x4, 0x8
OFF_ID_R, OFF_ID_L = 0xC, 0x10
OFF_OWN_R, OFF_OWN_L = 0x14, 0x18
RECORD_WORDS = 7
D_EBX = 0xB3E8C0DE        # the caller's register here; only EAX and ESI change through the calls
D_EDI_IN = 0              # what the caller's EDI holds: 0x4c11e7/0x4c11ed POP EDI restores it
SENTINEL = 0x5C           # what the record holds before the call, so a dropped word shows
CALL_LIMIT = 400


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_004c1160 on game.exe with the five callees hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.current = None          # the case plan() planted; the hooks read their answers from it

    def install(self):
        m = self.machine

        def stat_hook(e):
            self.events.append(("stat", e.arg(0), e.arg(1), e.arg(2)))
            return self.current["_stats"][e.arg(1)]

        def hand_hook(tag):
            def hook(e):
                self.events.append((tag, e.arg(0)))
                return self.current["_ans"][tag]
            return hook

        def owner_hook(e):
            node = e.arg(0)
            self.events.append(("owner", node))
            return self.current["_owners"].get(node, 0)

        def id_hook(e):
            node = e.arg(0)
            self.events.append(("id", node, e.arg(1), e.arg(2)))
            return self.current["_ids"].get(node, 0)

        m.hook(STAT_VALUE, stat_hook, 3)      # ret 0xc at 0x62548b/0x62549a
        m.hook(LEFT, hand_hook("left"), 1)    # left_skill, ret 4 at 0x6201c5
        m.hook(RIGHT, hand_hook("right"), 1)  # right_skill, same shape
        m.hook(NODE_OWNER, owner_hook, 1)     # ret 4 at 0x643afd
        m.hook(NODE_ID, id_hook, 3)           # ret 0xc

    def plan(self, case, rng):
        """Plant the unit's stat answers, the two hand nodes and each node's owner/id."""
        m = self.machine
        unit = 0 if case.get("null_unit") else m.alloc(0x20)
        record = m.alloc(RECORD_WORDS * 4, zero=False)
        m.mu.mem_write(record, bytes([SENTINEL]) * (RECORD_WORDS * 4))   # stale words to overwrite
        stats = {stat: rng.randrange(0, 0x1_0000_0000) for stat in STAT_IDS}
        node_l = rng.randrange(0x20000000, 0x7F000000) | 1
        node_r = rng.randrange(0x20000000, 0x7F000000) | 1
        while node_r == node_l:                # the owner/id hooks tell the hands apart by this value
            node_r = rng.randrange(0x20000000, 0x7F000000) | 1
        if case.get("same_node"):
            node_r = node_l
        ans = {
            "left": 0 if case.get("left_missing") else node_l,
            "right": 0 if case.get("right_missing") else node_r,
        }
        owners = {node_l: rng.randrange(0x20000000, 0x7F000000) | 1,
                  node_r: rng.randrange(0x20000000, 0x7F000000) | 1}
        ids = {node_l: rng.randrange(0, 0x8000), node_r: rng.randrange(0, 0x8000)}
        if case.get("same_owner"):
            owners[node_r] = owners[node_l]
        if case.get("same_id"):
            ids[node_r] = ids[node_l]
        case.update({"_unit": unit, "_record": record, "_stats": stats,
                     "_ans": ans, "_owners": owners, "_ids": ids,
                     "_node_l": node_l, "_node_r": node_r})
        self.current = case


def model(case, mutation=None):
    """What the real function must do on this case's planted inputs (or on a mutant's wrong logic)."""
    events = []
    words = {}
    box = {"edi": case["_unit"], "left_owner": None}
    ans = case["_ans"]
    stats = case["_stats"]

    ids = list(STAT_IDS)
    if mutation == "stats_order_swapped":
        ids = [ids[0], ids[2], ids[1]]
    for slot, stat in zip((OFF_LIFE, OFF_MANA, OFF_STAM), ids, strict=True):
        events.append(("stat", case["_unit"], stat, 0))
        words[slot] = _u32(stats[stat])

    def block(side, other, getter, owner_off, id_off, line):
        node = ans[getter]
        if mutation == "hands_swapped":
            node = ans[other]
        events.append((getter, case["_unit"]))
        if not node and mutation != "null_hand_still_reads":
            words[owner_off] = 0 if mutation == "absent_hand_owner_zero" else _u32(-1)
            words[id_off] = _u32(-1) if mutation == "absent_hand_id_minus_one" else 0
            return
        file_ = ITEM_CPP
        if mutation == "file_pointer_swapped":
            file_ = 0x6CC837
        if mutation == "line_numbers_swapped":
            line = LINE_R if line == LINE_L else LINE_L
        events.append(("owner", node))
        if mutation != "owner_word_dropped":
            words[owner_off] = _u32(case["_owners"].get(node, 0))
        if getter == "left":
            box["left_owner"] = words.get(OFF_OWN_L)
        events.append(("id", node, file_, line))
        if mutation != "id_word_dropped":
            words[id_off] = _u32(case["_ids"].get(node, 0))

    block("left", "right", "left", OFF_OWN_L, OFF_ID_L, LINE_L)
    if not (mutation == "second_hand_needs_first" and box["left_owner"] is None):
        block("right", "left", "right", OFF_OWN_R, OFF_ID_R, LINE_R)
    # 0x4c11c8 MOV EDI,EAX puts the right-hand node in EDI; both exits then POP EDI from the
    # slot 0x4c1161 pushed, which is the caller's incoming EDI (0 here).
    box["edi"] = D_EDI_IN
    return {"events": events, "words": words, "edi": box["edi"]}


def fixed_cases():
    cases = [
        dict(name="both_hands", left_missing=False, right_missing=False),
        dict(name="left_only", left_missing=False, right_missing=True),
        dict(name="right_only", left_missing=True, right_missing=False),
        dict(name="no_hands", left_missing=True, right_missing=True),
        dict(name="both_hands_same_node", same_node=True),
        dict(name="both_hands_same_owner", same_owner=True),
        dict(name="both_hands_same_id", same_id=True),
        dict(name="null_unit", null_unit=True),
    ]
    for case in cases:
        case["id"] = "fixed"
    return cases


def random_case(rng):
    return {
        "id": "random",
        "left_missing": rng.random() < 0.25,
        "right_missing": rng.random() < 0.25,
        "same_node": rng.random() < 0.1,
        "same_owner": rng.random() < 0.1,
        "same_id": rng.random() < 0.1,
    }


MUTATIONS = [
    "stats_order_swapped",         # the stamina answer lands at +4 and the mana answer at +8
    "owner_word_dropped",          # a hand's node owner word is left out of the record
    "id_word_dropped",             # a hand's skill id is left out of the record
    "hands_swapped",               # each block reads the owner/id of the other hand's node
    "absent_hand_owner_zero",      # a hand with no node stores 0 at +0x18 / +0x14 instead of -1
    "absent_hand_id_minus_one",    # a hand with no node stores -1 at +0x10 / +0xc instead of 0
    "line_numbers_swapped",        # the left block reports line 0x161 and the right 0x155
    "file_pointer_swapped",        # the file argument becomes 0x6cc837, the assert string
    "null_hand_still_reads",       # a hand with no node still reads its owner and id
    "second_hand_needs_first",     # the right block waits for the left block to have stored an owner
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    frame = emu.STACK + emu.STACK_SIZE - 0x1000
    for number in range(max(count, len(FIXED))):
        case = FIXED[number] if number < len(FIXED) else random_case(rng)
        rig.plan(case, rng)                  # plant first: the model reads only planted inputs and constants
        want = model(case, mutation)
        result = run(rig, case)
        events = result["events"]
        if len(events) != len(want["events"]):
            return (f"case {number}: {len(events)} events, expected {len(want['events'])}: "
                    f"{events!r} vs {want['events']!r}")
        for index, (got, expected) in enumerate(zip(events, want["events"], strict=True)):
            if got != expected:
                return f"case {number}: event {index}: got {got!r}, expected {expected!r}"
        for slot in range(0, 4 * RECORD_WORDS, 4):
            got, expected = result["words"].get(slot), want["words"].get(slot)
            if got != expected:
                return f"case {number}: record +{slot:#x} is {got!r}, expected {expected!r}"
        # EBX is callee-saved here. EDI holds the unit until 0x4c11c8 overwrites it with the
        # right-hand node, and 0x4c11e7's POP EDI reads the slot 0x4c1161 pushed, which holds 0
        # in this harness (the caller's own EDI), so the register comes back as 0.
        if result["ebx"] != D_EBX:
            return f"case {number}: EBX came back {result['ebx']:#x}, expected {D_EBX:#x}"
        if result["esi"] != case["_record"]:
            return (f"case {number}: ESI came back {result['esi']:#x}, "
                    f"expected the record at {case['_record']:#x}")
        if result["edi"] != want["edi"]:
            return (f"case {number}: EDI came back {result['edi']:#x}, "
                    f"expected {want['edi']:#x}")
        if result["esp"] != frame:
            return f"case {number}: ESP {result['esp']:#x}, expected {frame:#x}"
    return None


FIXED = fixed_cases()


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    rig.events.clear()
    record = case["_record"]
    m.call(FUNC, limit=CALL_LIMIT,
           regs={"eax": case["_unit"], "esi": record, "ebx": D_EBX})
    if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {
        "events": list(rig.events),
        "words": {slot: _u32(m.r32(record + slot)) for slot in range(0, 4 * RECORD_WORDS, 4)},
        "ebx": _u32(m.mu.reg_read(UC_X86_REG_EBX)),
        "esi": _u32(m.mu.reg_read(UC_X86_REG_ESI)),
        "edi": _u32(m.mu.reg_read(UC_X86_REG_EDI)),
        "esp": _u32(m.mu.reg_read(UC_X86_REG_ESP)),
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