# SPDX-License-Identifier: GPL-3.0-or-later
r"""skill_sync_readback against game.exe (FUN_004c1200).

    cd tools/emu && .venv/bin/python skill_sync_readback.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c1200

FUN_004c1200 (137 bytes, `0x4c1200..0x4c1289`, fastcall ESI a unit and EDI a
record, bare RET, the saved EBX restored on both exits) is the skill-sync
read-back equipment-check.md:53 names: it re-applies the remembered hand skills.
Two symmetric blocks read id/key pairs from record +0x10/+0x18 (compared against
left_skill, 0x620190, restored through 0x643bc0) and +0xc/+0x14 (right_skill,
0x6201d0, through 0x643c50): a lookup of (id, key) in the unit's node list
(0x6439b0, ret 4), an early exit when the current hand already holds that node,
and `FUN_004d9fc0`'s status skipping statuses 2 and 7 — where the two SUBs also
leave EAX at 0 on those exits. The sole caller is equipment_check (0x4c1350) at
0x4c167d, matching skills.md:925 ("puts a remembered hand skill back unless its
status is 2 or 7").

## Oracle

The six callees are hooks with the ret n each disassembly confirms (4, 4, 4,
bare, 0xc, 0xc): the lookup and the status return planted answers, the hand
accessors answer either the looked-up node or a different pointer, the setters
answer random values that pass through as EAX. The model simulates both blocks'
event order, arguments (unit, id, key forwarded to each callee) and the final
EAX — the last executed hook's answer, 0 when a status of 2 or 7 exits, or the
incoming value when neither block runs. Fixed cases cover: no ids, each block
alone, node not found, current equals remembered, status 2 and status 7 exits,
and both blocks restoring; random ones re-roll those choices. Ten planted
defects (`slots_swapped`, `id_source_swapped`, `extra_key_dropped`,
`current_equal_ignored`, `status_two_not_skipped`, `status_seven_not_skipped`,
`eax_skip_arithmetic_lost`, `zero_id_still_looks_up`, `second_block_needs_first`
and `node_zero_still_gates`) diverge on a fixed case, so each is caught at the
default count and at `--count 1`. The harness checks EBX returns as a sentinel,
ESI and EDI return carrying the unit and record pointers they took in (this
function saves only EBX), and ESP ends balanced.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C1200           # skill_sync_readback: fastcall ESI unit, EDI record, bare RET
LOOKUP = 0x6439B0         # node search in the unit's +0xa8 list by (id, key), ret 4
LEFT = 0x620190           # left_skill: the current left-hand skill, ret 4 (names.tsv)
RIGHT = 0x6201D0          # right_skill: the current right-hand skill, ret 4 (names.tsv)
STATUS = 0x4D9FC0         # the skill status check skills.md:925 names; statuses 2 and 7 skip
SET_L = 0x643BC0          # left-slot setter (d2d ported), three stack words, ret 0xc
SET_R = 0x643C50          # right-slot setter (d2d ported), three stack words, ret 0xc
ID_L, KEY_L = 0x10, 0x18  # the left block's record fields
ID_R, KEY_R = 0xC, 0x14   # the right block's record fields
D_EBX = 0xB3E8C0DE        # what the caller's registers hold; only EAX changes through the calls
D_ESI = 0xC1E51DE5
D_EDI = 0xD1DA24D0
D_EAX_IN = 0xA5B7C9D3     # kept when neither block calls anything
CALL_LIMIT = 200


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_004c1200 on game.exe with the six callees hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.current = None          # the case plan() planted; the hooks read its answers from it

    def install(self):
        m = self.machine

        def lookup_hook(e):
            id_ = e.mu.reg_read(UC_X86_REG_EDX)
            self.events.append(("lookup", e.mu.reg_read(UC_X86_REG_ECX), id_, e.arg(0)))
            return self.current["_nodes_by_id"].get(id_, 0x7FFF_FFF1)

        def status_hook(e):
            node = e.mu.reg_read(UC_X86_REG_EDX)
            side = "l" if node == self.current["_ans"]["node_l"] else "r"
            self.events.append(("status", e.mu.reg_read(UC_X86_REG_ECX), node))
            return self.current["_ans"][f"st_{side}"]

        def hand_hook(tag):
            def hook(e):
                self.events.append((tag, e.arg(0)))
                return self.current["_ans"][tag]
            return hook

        def setter_hook(tag):
            def hook(e):
                self.events.append((tag, e.arg(0), e.arg(1), e.arg(2)))
                return self.current["_ans"][tag]
            return hook

        m.hook(LOOKUP, lookup_hook, 1)          # ret 4 at 0x6439c0/0x6439e7: one stack word popped
        m.hook(LEFT, hand_hook("left"), 1)      # left_skill, ret 4 at 0x6201c5
        m.hook(RIGHT, hand_hook("right"), 1)    # right_skill, same shape
        m.hook(STATUS, status_hook, 0)          # bare RETs at 0x4d9fed/0x4d9ff1
        m.hook(SET_L, setter_hook("set_l"), 3)  # ret 0xc at 0x643c4b
        m.hook(SET_R, setter_hook("set_r"), 3)  # ret 0xc at 0x643cdb

    def plan(self, case, rng):
        """Plant the record's four words and this case's hook answers."""
        m = self.machine
        unit = m.alloc(0x20)
        record = m.alloc(0x40)
        id_l = 0 if not case["id_l"] else 0x1000 + rng.randrange(0x1000)
        id_r = 0 if not case["id_r"] else (id_l + 0x21 if id_l else 0x2000 + rng.randrange(0x1000))
        key_l, key_r = rng.randrange(1, 0x7FFFFFFF), rng.randrange(1, 0x7FFFFFFF)
        m.w32(record + ID_R, id_r)             # the right block's id lives at record+0xc …
        m.w32(record + ID_L, id_l)             # … and the left block's at +0x10; same for the keys
        m.w32(record + KEY_R, key_r)
        m.w32(record + KEY_L, key_l)
        node_l = rng.randrange(0x20000000, 0x7F000000) | 1
        node_r = rng.randrange(0x20000000, 0x7F000000) | 1
        while node_r == node_l:                # the status hook tells the blocks apart by this value
            node_r = rng.randrange(0x20000000, 0x7F000000) | 1
        ans = {
            "node_l": 0 if case.get("node_found_l", True) is False else node_l,
            "node_r": 0 if case.get("node_found_r", True) is False else node_r,
            "left": rng.randrange(0x10000, 0x7FFFFFFF) | 1,
            "right": rng.randrange(0x10000, 0x7FFFFFFF) | 1,
            "st_l": case.get("st_l", rng.choice((rng.randrange(0, 0x100), 2, 7))),
            "st_r": case.get("st_r", rng.choice((rng.randrange(0, 0x100), 2, 7))),
            "set_l": rng.randrange(0x1000, 0x7FFFFFFF),
            "set_r": rng.randrange(0x1000, 0x7FFFFFFF),
        }
        if case.get("left_equals_node"):
            ans["left"] = ans["node_l"]
        if case.get("right_equals_node"):
            ans["right"] = ans["node_r"]
        case.update({"_unit": unit, "_record": record, "_id_l": id_l, "_id_r": id_r,
                     "_key_l": key_l, "_key_r": key_r, "_ans": ans,
                     "_nodes_by_id": {i: a for i, a in ((id_l, ans["node_l"]), (id_r, ans["node_r"]))
                                      if i}})
        self.current = case


def model(case, mutation=None):
    """What the real function must do on this case's planted inputs (or on a mutant's wrong logic)."""
    events = []
    box = {"eax": D_EAX_IN, "l_set": False}
    ans = case["_ans"]

    def block(side):
        other = "r" if side == "l" else "l"
        id_ = case[f"_id_{side}"]
        key = case[f"_key_{side}"]
        node = ans[f"node_{side}"]
        hand_tag = "left" if side == "l" else "right"
        set_tag = f"set_{side}"
        if mutation == "id_source_swapped":
            id_ = case[f"_id_{other}"]
        if mutation == "extra_key_dropped":
            key = 0
        if not id_ and mutation != "zero_id_still_looks_up":
            return
        events.append(("lookup", case["_unit"], id_, key))
        box["eax"] = _u32(node)
        if not node and mutation != "node_zero_still_gates":
            return
        hand = ans[hand_tag]
        events.append((hand_tag, case["_unit"]))
        box["eax"] = _u32(hand)
        if node == hand and mutation != "current_equal_ignored":
            return
        st = ans[f"st_{side}"]
        events.append(("status", case["_unit"], node))
        skip = (st == 2 and mutation != "status_two_not_skipped") \
            or (st == 7 and mutation != "status_seven_not_skipped")
        if skip:
            box["eax"] = _u32(st) if mutation == "eax_skip_arithmetic_lost" else 0
            return
        called = set_tag
        if mutation == "slots_swapped":
            called = f"set_{other}"
        events.append((called, case["_unit"], id_, key))
        box["eax"] = _u32(ans[called])
        if side == "l":
            box["l_set"] = True

    block("l")
    if not (mutation == "second_block_needs_first" and not box["l_set"]):
        block("r")
    return {"events": events, "eax": _u32(box["eax"])}


def fixed_cases():
    cases = [
        dict(name="no_ids", id_l=False, id_r=False),
        dict(name="right_only_restores", id_l=False, id_r=True, st_r=5),
        dict(name="left_only_restores", id_l=True, id_r=False, st_l=5),
        dict(name="node_not_found", id_l=True, id_r=False, node_found_l=False, st_l=9),
        dict(name="hand_already_holds_it", id_l=True, id_r=False, left_equals_node=True, st_l=9),
        dict(name="status_two_skips", id_l=True, id_r=False, st_l=2),
        dict(name="status_seven_skips", id_l=True, id_r=False, st_l=7),
        dict(name="both_hands_restore", id_l=True, id_r=True, st_l=5, st_r=6),
    ]
    for case in cases:
        case["id"] = "fixed"
    return cases


def random_case(rng):
    return {
        "id": "random",
        "id_l": rng.random() < 0.75,
        "id_r": rng.random() < 0.75,
        "node_found_l": rng.random() > 0.15,
        "node_found_r": rng.random() > 0.15,
    }


MUTATIONS = [
    "slots_swapped",              # the setters exchange which block restores through them
    "id_source_swapped",          # each block reads the other block's id word
    "extra_key_dropped",          # the record's key word goes as 0 to lookup and setter
    "current_equal_ignored",      # a hand that already holds the node still restores
    "status_two_not_skipped",     # status 2 restores instead of skipping
    "status_seven_not_skipped",   # status 7 restores instead of skipping
    "eax_skip_arithmetic_lost",   # the skip exits keep the status answer in EAX instead of 0
    "zero_id_still_looks_up",     # a zero id still runs the lookup
    "second_block_needs_first",   # the right block waits for a left restore to have run
    "node_zero_still_gates",      # an unfound node still compares, checks status and restores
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
        # EBX is the only callee-saved register here; ESI/EDI carry the unit and record in
        # and are returned unmodified, so they get an input-value check instead.
        if result["ebx"] != D_EBX:
            return f"case {number}: EBX came back {result['ebx']:#x}, expected {D_EBX:#x}"
        if result["esi"] != case["_unit"] or result["edi"] != case["_record"]:
            return (f"case {number}: ESI/EDI came back {result['esi']:#x}/{result['edi']:#x}, "
                    f"expected the inputs {case['_unit']:#x}/{case['_record']:#x}")
        if result["eax"] != want["eax"]:
            return f"case {number}: EAX {result['eax']:#x}, expected {want['eax']:#x}"
        if result["esp"] != frame:
            return f"case {number}: ESP {result['esp']:#x}, expected {frame:#x}"
    return None


FIXED = fixed_cases()


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    rig.events.clear()
    m.call(FUNC, limit=CALL_LIMIT,
           regs={"esi": case["_unit"], "edi": case["_record"], "eax": D_EAX_IN,
                 "ebx": D_EBX})
    if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {
        "events": list(rig.events),
        "eax": _u32(m.mu.reg_read(UC_X86_REG_EAX)),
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