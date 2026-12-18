# SPDX-License-Identifier: GPL-3.0-or-later
r"""pending_interact_unit_target against game.exe (FUN_00481400).

    cd tools/emu && .venv/bin/python pending_interact_unit_target.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00481400

FUN_00481400 (`0x481400..0x48149e`, three stack words the function pops with
`RET 0xc`) is the type-0 branch of the client-side pending-interact frame code:
collision.md:575-632 documents it as "player target, type 0" reached from
FUN_00481600 at 0x4816f5 with (action, type word 0, id) on the stack, the
resolved target already in EAX and the acting player left in ESI by the caller.
The machine asks FUN_00464820 (d2d_search_enemy_near_dead per its port note:
bit 0x10000 of +0xc4, else first word against +0x10) about the target and then
splits on that answer:

- zero: a null target abandons; otherwise bit 1 of +0xc4 must be set (the
  selectable bit, collision.md:604) or it abandons; the range-and-line gate
  FUN_00480c80(action in EAX, player in EBX, target in EDI, no stack args)
  then out of position calls FUN_004812e0 (player in EAX, the action and the
  type word pushed), walks the unit toward the target and queues the action
  again, and answers 0; in position it answers 1, which makes FUN_00481600
  call FUN_00481030 to send the action.
- nonzero: ECX becomes [player+0xc] when ESI is set, else -1, and
  FUN_0047a4f0(ECX, EDX = id) gates a direct send: set, it calls
  FUN_00481030 (ECX action, EDX the player, stack type/id/0) and answers 0;
  clear it runs the abandon call FUN_00467a70 with ECX zeroed. Every path but
  the in-position answer is zeroed to 0.

## Oracle

Six hooks — FUN_00464820, FUN_0047a4f0, FUN_00481030, FUN_00467a70,
FUN_00480c80 and FUN_004812e0 — answer from the case's script and log what each
saw: the target pointer of the first test, the gate word against the id for the
send gate, the three stacked words plus ECX/EDX of the direct send, the zeroed
ECX of the abandon call, the action/player/target triple of the range gate and
the two stacked words plus EAX/EBX of the walk command. The model replays both
branches from the scripted answers, plants +0xc4's select bit and the player's
+0xc gate word per case, and predicts the log, the answer, the restored
EDI sentinel and ESP. Nine fixed cases cover a null target, a clear select bit,
the in-position answer, the out-of-position walk, a null player on the nonzero
branch (the -1 gate), both send-gate answers with a set player word and one of
them with the id at 0; random cases re-roll the scripted answers and words. Nine
planted defects — `zero_check_inverted`, `select_bit_wrong_mask`,
`retry_answer_zeroed`, `walk_args_dropped`, `walk_args_swapped`,
`send_gate_ignored`, `gate_always_minus_one`, `abandon_skipped` and
`send_stack_id_first` — diverge on a fixed case, so each is caught at the
default count and at `--count 1`. The observables are the call log with its
arguments and registers, the answer, the EDI sentinel and ESP.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from emu import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                 UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x481400           # pending_interact_unit_target: (action, type, id); RET 0xc
FIRST_CALL = 0x464820     # d2d_search_enemy_near_dead(target in ECX); no stack args
GATE_CALL = 0x47A4F0      # send gate (gate word in ECX, id in EDX)
SEND_CALL = 0x481030      # direct send: ECX action, EDX player, stack type/id/0
ABANDON_CALL = 0x467A70   # abandon (zeroed ECX); no stack args
RANGE_CALL = 0x480C80     # range-and-line gate: EAX action, EBX player, EDI target
WALK_CALL = 0x4812E0      # walk command back toward the target
CALL_LIMIT = 1_000_000
D_EDI = 0xD1DA24D0
MASK32 = 0xFFFFFFFF


def wrap32(value):
    value &= MASK32
    return value - 0x100000000 if value & 0x80000000 else value


class Rig:
    """Runs FUN_00481400 on game.exe with its six callees hooked; logs what each saw."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.case = None
        self.log = []
        m = self.machine
        for addr, fn, nstack in ((FIRST_CALL, self.h_first, 0), (GATE_CALL, self.h_gate, 0),
                                 (SEND_CALL, self.h_send, 3), (ABANDON_CALL, self.h_abandon, 0),
                                 (RANGE_CALL, self.h_range, 0), (WALK_CALL, self.h_walk, 2)):
            m.hook(addr, fn, nstack)

    def only(self, cond, what):
        if not cond:
            raise SystemExit(f"FUN_{FUNC:08x} case {self.case['label']}: {what}")

    def plan(self, case, number):
        """Plant the target's select bit and the player's gate word; share the dict."""
        self.case = case
        case["label"] = number
        self.log = []
        m = self.machine
        if case.get("target"):
            t = m.alloc(0x200)
            m.w32(t + 0xC4, (1 << 16) | ((case.get("select_bit", 1) & 1) << 1))
            case["_target"] = t
        else:
            case["_target"] = 0
        if case.get("player"):
            p = m.alloc(0x200)
            m.w32(p + 0xC, case.get("gate_word", 0))
            case["_player"] = p
            case["esi"] = p
        else:
            case["_player"] = 0
            case["esi"] = 0

    def h_first(self, e):
        c = e.mu.reg_read(UC_X86_REG_ECX)
        self.only(c == self.case.get("_target", 0), "first test's target")
        self.log.append(("first", c))
        return case_value(self, "first_answer") & MASK32

    def h_gate(self, e):
        self.log.append(("gate", wrap32(e.mu.reg_read(UC_X86_REG_ECX)),
                         wrap32(e.mu.reg_read(UC_X86_REG_EDX))))
        return case_value(self, "gate_answer") & 1

    def h_send(self, e):
        self.log.append(("send", wrap32(e.mu.reg_read(UC_X86_REG_ECX)),
                         wrap32(e.mu.reg_read(UC_X86_REG_EDX)), wrap32(e.arg(0)),
                         wrap32(e.arg(1)), wrap32(e.arg(2))))
        return 0

    def h_abandon(self, e):
        self.log.append(("abandon", wrap32(e.mu.reg_read(UC_X86_REG_ECX))))
        return 0

    def h_range(self, e):
        def r(reg):
            return wrap32(e.mu.reg_read(reg))
        self.log.append(("range", r(UC_X86_REG_EAX), r(UC_X86_REG_EBX), r(UC_X86_REG_EDI)))
        return case_value(self, "range_answer") & 1

    def h_walk(self, e):
        self.log.append(("walk", wrap32(e.mu.reg_read(UC_X86_REG_EAX)),
                         wrap32(e.mu.reg_read(UC_X86_REG_EBX)), wrap32(e.arg(0)),
                         wrap32(e.arg(1))))
        return 0


def case_value(rig, key):
    return rig.case.get(key, 0)


def model_call(case, mutation=None):
    """Replays both branches from the scripted answers; returns expected observables."""
    events = []
    action, type_word, ident = (wrap32(v) for v in (case["action"], case["type"], case["id"]))
    target = case.get("_target", 0)
    player = case.get("esi", 0)
    first_answer = case.get("first_answer", 0) & MASK32
    events.append(("first", target))
    send_branch = bool(first_answer)
    if mutation == "zero_check_inverted":
        send_branch = not send_branch
    if send_branch:                                   # the direct-send branch
        gate_word = -1 if (mutation == "gate_always_minus_one" or not player) \
            else wrap32(case.get("gate_word", 0))
        events.append(("gate", gate_word, ident))
        gate_ok = (case.get("gate_answer", 0) & 1) == 1
        if mutation == "send_gate_ignored":
            gate_ok = True
        if gate_ok:
            order = ("id", "type") if mutation == "send_stack_id_first" else ("type", "id")
            first, second = {"type": type_word, "id": ident}[order[0]], {"type": type_word, "id": ident}[order[1]]
            events.append(("send", action, player, first, second, 0))
        elif mutation != "abandon_skipped":
            events.append(("abandon", 0))
        return {"events": events, "eax": 0}
    if not target:                                    # null target abandons at once
        if mutation != "abandon_skipped":
            events.append(("abandon", 0))
        return {"events": events, "eax": 0}
    select = (case.get("select_bit", 1) & 1) if mutation != "select_bit_wrong_mask" else \
        ((case.get("select_bit", 1) >> 2) & 1)
    if not select:
        if mutation != "abandon_skipped":
            events.append(("abandon", 0))
        return {"events": events, "eax": 0}
    range_ok = (case.get("range_answer", 0) & 1) == 1
    events.append(("range", action, player, target))
    if range_ok:                                      # out of position: the walk command runs
        if mutation == "walk_args_dropped":
            events.append(("walk", player, ident, 0, 0))
        elif mutation == "walk_args_swapped":
            events.append(("walk", player, ident, type_word, action))
        else:
            events.append(("walk", player, ident, action, type_word))
        return {"events": events, "eax": 0}
    return {"events": events, "eax": 1 if mutation != "retry_answer_zeroed" else 0}


def random_case(rng):
    """Re-roll the scripted answers and the words carried on the stack."""
    case = {}
    case["target"] = rng.random() < 0.9
    case["select_bit"] = rng.choice([0, 1, 1])
    case["player"] = rng.random() < 0.85
    case["gate_word"] = rng.choice([rng.randrange(-2, 3), rng.randrange(-MASK32, MASK32)])
    case["action"] = rng.choice([0x13, rng.randrange(0, 0x20)])
    case["type"] = rng.choice([0, 0, 0, rng.randrange(0, 6)])
    case["id"] = rng.choice([rng.randrange(0, 0x40), rng.randrange(0, MASK32)])
    case["first_answer"] = rng.choice([0, rng.randrange(1, 0x10000)])
    case["gate_answer"] = rng.choice([0, 1])
    case["range_answer"] = rng.choice([0, 1])
    return case


def fixed_cases():
    """One case per branch; the mutants diverge on these."""
    return [
        # a null target abandons at once (abandon_skipped)
        {"action": 0x13, "type": 0, "id": 9, "target": False, "player": True,
         "gate_word": 7, "first_answer": 0},
        # the select bit is clear: abandon before any range test (select_bit_wrong_mask)
        {"action": 6, "type": 0, "id": 4, "target": True, "select_bit": 0, "player": True,
         "first_answer": 0},
        # in position: the range gate zero answers 1 for the caller's send (retry_answer_zeroed)
        {"action": 0x13, "type": 0, "id": 2, "target": True, "select_bit": 1, "player": True,
         "first_answer": 0, "range_answer": 0},
        # out of position: the walk command runs and the answer is 0 (walk_args_dropped/swapped)
        {"action": 0x13, "type": 0, "id": 2, "target": True, "select_bit": 1, "player": True,
         "first_answer": 0, "range_answer": 1},
        # the nonzero branch with a null player: the gate word is -1 (gate_always_minus_one)
        {"action": 5, "type": 3, "id": 0x1234, "target": True, "player": False,
         "first_answer": 1, "gate_answer": 0},
        # the send gate set with a player word and an id: direct send (send_stack_id_first)
        {"action": 0x13, "type": 2, "id": 77, "target": True, "player": True,
         "gate_word": -4, "first_answer": 1, "gate_answer": 1},
        # the send gate clear: abandon with the id nonzero (send_gate_ignored)
        {"action": 0x13, "type": 0, "id": 8, "target": True, "player": True,
         "gate_word": 2, "first_answer": 0x12345, "gate_answer": 0},
        # a nonzero first answer with the select bit also set: only the branch matters (zero_check_inverted)
        {"action": 1, "type": 0, "id": 1, "target": True, "select_bit": 1, "player": True,
         "first_answer": 2, "gate_answer": 1, "gate_word": 9},
        # the direct send with an id of 0 and a huge action word (baseline for wrapping)
        {"action": 0x80000001, "type": 5, "id": 0, "target": True, "player": True,
         "gate_word": -1, "first_answer": 7, "gate_answer": 1},
    ]


MUTATIONS = [
    "zero_check_inverted",           # the first answer's zero branch is inverted
    "select_bit_wrong_mask",         # bit 2 of +0xc4 read instead of bit 1
    "retry_answer_zeroed",           # the in-position answer is zeroed to 0 like the rest
    "walk_args_dropped",             # the walk command gets zeros on its stack
    "walk_args_swapped",             # type and action swap places on the walk stack
    "send_gate_ignored",             # FUN_0047a4f0's answer does not gate the send
    "gate_always_minus_one",         # a set player still yields the -1 gate word
    "abandon_skipped",               # an abandon path runs nothing at all
    "send_stack_id_first",           # the direct send stacks id before type
]


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    m.call(FUNC, case["action"], case["type"], case["id"],
           regs={"eax": case.get("_target", 0), "esi": case.get("esi", 0), "edi": D_EDI})
    if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {
        "events": list(rig.log),
        "eax": wrap32(m.mu.reg_read(UC_X86_REG_EAX)),
        "edi": wrap32(m.mu.reg_read(UC_X86_REG_EDI)),
        "esp": wrap32(m.mu.reg_read(UC_X86_REG_ESP)),
    }


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    for number in range(max(count, len(FIXED))):
        case = FIXED[number] if number < len(FIXED) else random_case(rng)
        rig.plan(case, number)                  # plant first: model and hooks share the dict
        want = model_call(case, mutation)
        result = run(rig, case)
        if result["events"] != want["events"]:
            return f"case {number}: log {result['events']!r}, expected {want['events']!r}"
        if result["eax"] != want["eax"]:
            return f"case {number}: EAX {result['eax']:#x}, expected {want['eax']:#x}"
        if result["edi"] != wrap32(D_EDI):
            return f"case {number}: EDI came back {result['edi']:#x}, expected {D_EDI:#x}"
        if result["esp"] != emu.STACK + emu.STACK_SIZE - 0x1000:
            return f"case {number}: ESP {result['esp']:#x}"
    return None


FIXED = fixed_cases()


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