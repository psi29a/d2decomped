# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00549960 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python dual_wield_skill_swap.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00549960

`dual_wield_skill_swap` adjusts a skill node for a dual-wield unit before
the cast (0x549960..0x549a53, EBX the unit, stack the node, `ret 4`;
net-packets.md "Cast", callers d2d_cast_skill_on_location and
FUN_00549ba0):

    PUSH EBP ; MOV EBP,ESP ; PUSH ECX        ; the slot is reused for the node
    EAX = [EBP+8] the node; [EBP-4] = node
    CALL 0x643ce0 (node, 0x6e1050, 0x70c)    ; skill_node_id
    id non-zero: return the node
    ESI = [EBX+0x60] the inventory; EDI = 0x63bde0 (inv, 4), the right
      hand; null: keep 0; else 0x62a4e0 (item) 0: keep 0; else
      0x62b400 (item) == 0x26 (tpot): keep 0
    ESI = 0x63bde0 (inv, 5), the left hand, the same filter
    right or left hand kept 0: return the node
    0x629bb0 (right, 0x2d) 0, then 0x629bb0 (left, 0x2d) 0: return the
      node (0x2d is ItemTypes weap)
    0x644530 (node) the +0x24 field: non-zero: 0x644620 (node, 0) clears
      it, return the node
    zero: 0x6439b0 (ECX unit, EDX 5, stack -1) finds the unit's node for
      skill id 5 (Left Hand Swing); [EBP-4] = the answer; none: the
      internal error (0x408090 (0x725), 0x408a60, 0x681e09 (-1)) and the
      process exits; else 0x644620 (node, 5) sets +0x24 = 5 and the
      answer is returned

The eleven callees are hooked: skill_node_id (3 stack words) answers the
case's id; the hand lookup (2 words) answers the case's right / left hand
item by the slot; the item tests (1 and 2 words) answer per item what the
case says (usable, ItemTypes row, weap); the +0x24 getter and setter (1
and 2 words) record; the node finder (1 word) records ECX unit, EDX and
the stack word and answers the case's node; the error pair is hooked with
no stack words (0x408090 hands back its return address, 0x725 stays on
the stack for 0x408a60, which the code cleans with ADD ESP,0xc) and
0x681e09 raises, which the real code does not pass.

The fixtures seed the unit's +0x60 with the inventory pointer; the node,
the hand items and the found node are addresses the hooks answer for
(the function reads no field of them). The observables are the ordered
call log, how the run ended and the return value (none on the exit).

The fixed cases take the id non-zero, the hands null, one hand rejected
as broken, as tpot, the node returned when a hand is not a weapon, the
+0x24 field set and clear, the node found, the node missing (the exit)
and a null node. `--mutation-check` plants one defect per run; a mutant
must be caught by a fixed case.

`d2d` has its own weapon gate (weapon_gate.py, not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x549960                  # dual_wield_skill_swap
SKILL_NODE_ID = 0x643CE0         # (node, file, line): the node's skill id
HAND_ITEM = 0x63BDE0             # (inventory, body slot): the item there
ITEM_USABLE = 0x62A4E0           # (item): not broken, not flagged 0x4000
ITEM_TYPE = 0x62B400             # (item): the ItemTypes row
IS_WEAP = 0x629BB0               # (item, row): the item is of that row
GET_24 = 0x644530                # (skill): the +0x24 field
FIND_NODE = 0x6439B0             # (ECX unit, EDX id, stack): the unit's node
SET_24 = 0x644620                # (skill, value): sets the +0x24 field
RETADDR = 0x408090               # hands back its return address, pops none
REPORT = 0x408A60                # the internal error report, pops none
FATAL_EXIT = 0x681E09            # exit(-1)
FILE_ARG = 0x6E1050              # skill_node_id's file word
LINE_ARG = 0x70C                 # skill_node_id's line word
TPOS_ROW = 0x26                  # ItemTypes row tpot
WEAP_ROW = 0x2D                  # ItemTypes row weap
LEFT_HAND_SWING = 5              # the skill id the finder asks for
REPORT_TEXT = 0x6CC837           # the report's format string
REPORT_LINE = 0x725              # the internal error's line
REPORT_ADDR = 0x549A1B           # the return address 0x408090 hands back
INV_OFFSET = 0x60                # unit + 0x60: the inventory
NODE = 0x400010                  # the node fixture
HAND4 = 0x400100                 # the right-hand item fixture
HAND5 = 0x400200                 # the left-hand item fixture
NODE5 = 0x400300                 # the found-node fixture
CALL_LIMIT = 100000


class Fatal(Exception):
    """Raised inside the 0x681e09 hook, which the real code does not pass."""


def model(case, mutation=None):
    """What the function should do, from the case only."""
    calls = []

    def add(label, *args):
        calls.append((label,) + args)

    node, inv, unit = case["node"], case["inv"], case["unit"]
    add("node_id", node, FILE_ARG,
        LINE_ARG + 1 if mutation == "node_id_line_wrong" else LINE_ARG)
    skill_id = case["node_id"]
    path_a = skill_id != 0
    if mutation == "id_check_inverted":
        path_a = skill_id == 0
    if path_a:
        return {"calls": calls, "ended": "return",
                "eax": 0 if mutation == "early_return_zero" else node}

    def ans(item, k4, k5):
        """The hook answers by item identity, hand 4 first."""
        if item == case["hand4"]:
            return case[k4]
        if item == case["hand5"]:
            return case[k5]
        return 0

    kept = {}
    for slot, item in ((4, case["hand4"]), (5, case["hand5"])):
        asked = 4 if slot == 5 and mutation == "hand_slot_swap" else slot
        add("hand_item", inv, asked)
        kept[slot] = item
        if item == 0:
            continue
        add("item_usable", item)
        if ans(item, "h4_ok", "h5_ok") == 0:
            if mutation == "type_called_when_unusable":
                add("item_type", item)
            if mutation != "item_usable_zero_kept":
                kept[slot] = 0
            continue
        add("item_type", item)
        if ans(item, "h4_type", "h5_type") == TPOS_ROW \
                and mutation != "type_check_dropped":
            kept[slot] = 0

    h4, h5 = kept[4], kept[5]
    if h4 == 0 or h5 == 0:
        return {"calls": calls, "ended": "return", "eax": node}
    hands = ((h4, "h4_weap"), (h5, "h5_weap"))
    if mutation == "weap_order_swapped":
        hands = hands[::-1]
    for item, key in hands:
        if key == "h4_weap" and mutation == "weap_h4_dropped":
            continue
        if key == "h5_weap" and mutation == "weap_check_dropped":
            continue
        add("is_weap", item, WEAP_ROW)
        if ans(item, "h4_weap", "h5_weap") == 0:
            return {"calls": calls, "ended": "return", "eax": node}

    add("get_24", node)
    field = case["field24"]
    clears = field != 0
    if mutation == "field24_branch_inverted":
        clears = field == 0
    if clears:
        add("set_24", node, 0)
        return {"calls": calls, "ended": "return", "eax": node}
    found_id = 4 if mutation == "find5_id_four" else LEFT_HAND_SWING
    found_arg = 0 if mutation == "find5_stack_zero" else 0xFFFFFFFF
    add("find_node", unit, found_id, found_arg)
    found = case["node5"]
    if found == 0 and mutation != "fatal_skipped":
        add("retaddr", REPORT_LINE)
        add("report", REPORT_TEXT,
            REPORT_ADDR - 5 if mutation == "report_addr_wrong" else REPORT_ADDR,
            REPORT_LINE + 1 if mutation == "report_line_wrong" else REPORT_LINE)
        add("exit", 0 if mutation == "exit_code_zero" else 0xFFFFFFFF)
        return {"calls": calls, "ended": "exit", "eax": None}
    if found == 0:                      # fatal_skipped: the error is not fatal
        add("set_24", node, 5)
        return {"calls": calls, "ended": "return", "eax": 0}
    add("set_24", node, 0 if mutation == "set24_five_is_zero" else 5)
    return {"calls": calls, "ended": "return",
            "eax": node if mutation == "find5_result_dropped" else found}


MUTATIONS = ("id_check_inverted", "early_return_zero", "node_id_line_wrong",
             "hand_slot_swap", "item_usable_zero_kept", "type_check_dropped",
             "type_called_when_unusable", "weap_h4_dropped",
             "weap_check_dropped", "weap_order_swapped",
             "field24_branch_inverted", "set24_five_is_zero",
             "find5_id_four", "find5_stack_zero", "find5_result_dropped",
             "fatal_skipped", "report_line_wrong", "report_addr_wrong",
             "exit_code_zero")

OBSERVABLES = ("calls", "ended", "eax")


class Rig:
    """One emulator; each case seeds the unit's inventory pointer and the
    hook answers, and the hooks record what they were handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.ended = "return"
        self.answers = {}
        m = self.machine
        m.hook(SKILL_NODE_ID, self.on_node_id, 3)
        m.hook(HAND_ITEM, self.on_hand_item, 2)
        m.hook(ITEM_USABLE, self.on_item_usable, 1)
        m.hook(ITEM_TYPE, self.on_item_type, 1)
        m.hook(IS_WEAP, self.on_is_weap, 2)
        m.hook(GET_24, self.on_get_24, 1)
        m.hook(FIND_NODE, self.on_find_node, 1)
        m.hook(SET_24, self.on_set_24, 2)
        m.hook(RETADDR, self.on_retaddr, 0)
        m.hook(REPORT, self.on_report, 0)
        m.hook(FATAL_EXIT, self.on_exit, 1)

    def on_node_id(self, e):
        self.calls.append(("node_id", e.arg(0), e.arg(1), e.arg(2)))
        return self.answers["node_id"]

    def on_hand_item(self, e):
        slot = e.arg(1)
        self.calls.append(("hand_item", e.arg(0), slot))
        if slot == 4:
            return self.answers["hand4"]
        if slot == 5:
            return self.answers["hand5"]
        return 0

    def on_item_usable(self, e):
        self.calls.append(("item_usable", e.arg(0)))
        return self._answer(e.arg(0), "h4_ok", "h5_ok")

    def on_item_type(self, e):
        self.calls.append(("item_type", e.arg(0)))
        return self._answer(e.arg(0), "h4_type", "h5_type")

    def on_is_weap(self, e):
        self.calls.append(("is_weap", e.arg(0), e.arg(1)))
        return self._answer(e.arg(0), "h4_weap", "h5_weap")

    def _answer(self, item, h4_key, h5_key):
        if item == self.answers["hand4"]:
            return self.answers[h4_key]
        if item == self.answers["hand5"]:
            return self.answers[h5_key]
        return 0

    def on_get_24(self, e):
        self.calls.append(("get_24", e.arg(0)))
        return self.answers["field24"]

    def on_find_node(self, e):
        self.calls.append(("find_node", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return self.answers["node5"]

    def on_set_24(self, e):
        self.calls.append(("set_24", e.arg(0), e.arg(1)))
        return 0

    def on_retaddr(self, e):
        self.calls.append(("retaddr", e.arg(0)))
        return e.r32(e.mu.reg_read(UC_X86_REG_ESP))

    def on_report(self, e):
        self.calls.append(("report", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_exit(self, e):
        self.calls.append(("exit", e.arg(0)))
        raise Fatal(e.arg(0))

    def setup(self, spec):
        """A spec: the node and its id, the two hand items and their tests,
        the +0x24 field and the found node. The unit block seeds the
        inventory pointer at +0x60."""
        m = self.machine
        self.calls = []
        self.ended = "return"
        self.answers = dict(spec)
        unit = m.alloc(0x80)
        inv = m.alloc(0x40)
        m.w32(unit + INV_OFFSET, inv)
        return dict(spec, unit=unit, inv=inv)

    def run(self, case):
        """The call; the exit ends it with Fatal, which the real code does
        not pass."""
        m = self.machine
        try:
            m.call(FUNC, case["node"], regs={"ebx": case["unit"]},
                   limit=CALL_LIMIT)
        except Fatal:
            self.ended = "exit"
            return
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")

    def observe(self, case):
        eax = None
        if self.ended == "return":
            eax = self.machine.mu.reg_read(UC_X86_REG_EAX)
        return {"calls": list(self.calls), "ended": self.ended, "eax": eax}


def case(node=NODE, node_id=0, hand4=HAND4, hand5=HAND5, h4_ok=1, h5_ok=1,
         h4_type=0x11, h5_type=0x12, h4_weap=1, h5_weap=1, field24=0,
         node5=NODE5):
    return {"node": node, "node_id": node_id, "hand4": hand4, "hand5": hand5,
            "h4_ok": h4_ok, "h5_ok": h5_ok, "h4_type": h4_type,
            "h5_type": h5_type, "h4_weap": h4_weap, "h5_weap": h5_weap,
            "field24": field24, "node5": node5}


def fixed_cases():
    """The id non-zero; the hands null; one hand broken, one tpot; a hand
    not a weapon; the +0x24 field set and clear; the node found; the node
    missing (the exit); a null node."""
    return [
        case(node_id=0x1234),                                   # id kept
        case(hand4=0),                                          # right null
        case(hand4=0, hand5=0),                                 # both null
        case(h4_ok=0),                                          # broken right
        case(h4_type=TPOS_ROW),                                 # tpot right
        case(h4_weap=0),                                        # right not weap
        case(h5_weap=0),                                        # left not weap
        case(field24=7),                                        # field cleared
        case(),                                                 # node found
        case(node5=0),                                          # the exit
        case(hand5=0, h4_type=0x16),                            # left null
        case(node=0, node_id=0x99),                             # null node
    ]


def random_case(rng):
    """The id often 0 (the swap path); the hands null or present, usable
    or not, tpot or not, weapon or not; the +0x24 field and the found node
    over 0 and set."""
    def hand():
        return rng.choice([0, HAND4, HAND5, rng.getrandbits(24)])

    def row():
        return rng.choice([TPOS_ROW, rng.getrandbits(8)])

    return case(node=rng.choice([0, NODE, rng.getrandbits(24)]),
                node_id=rng.choice([0, 0, 1, rng.getrandbits(16)]),
                hand4=hand(), hand5=hand(), h4_ok=rng.choice([0, 1]),
                h5_ok=rng.choice([0, 1]), h4_type=row(), h5_type=row(),
                h4_weap=rng.choice([0, 1]), h5_weap=rng.choice([0, 1]),
                field24=rng.choice([0, 0, 1, rng.getrandbits(8)]),
                node5=rng.choice([0, 0, NODE5, rng.getrandbits(24)]))


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            rig.run(case)
            got = rig.observe(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} dual_wield_skill_swap")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()