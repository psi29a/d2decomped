#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00567840 (trade_belt_swap_gate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python trade_belt_swap_gate.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00567840

FUN_00567840 takes the player object in EDX (88 bytes, 0x567840..0x567897).
items.md and network.md describe it as the slot-8 gate of the C2S 0x1c/0x1d
handlers: it refuses only while a trade with another player is open and the
belt holds an item. Measured body:

1. It calls FUN_00554100(player, &type, &id): a zero answer allows (returns
   1); a nonzero answer with a type cell other than 0 also allows.
2. A trade of type 0 reads [player + 0x60] and gives it to FUN_0063b2c0; no
   list there allows too.
3. Otherwise it walks the returned list: each node goes to FUN_0063e020, a
   state of 2 refuses (returns 0) at once; otherwise FUN_0063dfa0 gives the
   next node and the walk ends at 0 with an answer of 1.

## The oracle

Each case seeds the trade answer and type cell, the list head the lookup
answers, and a chain of planted nodes whose states are seeded; the four
callees are hooked to record their arguments and answer. The observations
are EAX and the recorded calls. Mutants `type_gate_inverted`,
`state_two_opposite`, `walk_stops_at_first`, `answer_inverted`,
`unit_offset_plus_four` and `null_belt_queries` plant model faults; each is
caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x567840
NAME = "trade_belt_swap_gate"
TRADE = 0x554100               # the trade check: answer, type cell, id cell
BELT_OF = 0x63B2C0             # [player + 0x60] to a list head
STATE_OF = 0x63E020            # a node's state; 2 is the refusing one
NEXT_OF = 0x63DFA0             # the next node, 0 at the end
PLAYER_OFF = 0x60              # the player object's field the lookup takes
CELL_AT_OFFSET = 0xC06010      # what [player + 0x60] holds in every case
CELL_NEXT_DOOR = 0xC06014      # and what [player + 0x64] holds, for one mutant
NODE_WORDS = 8                 # each planted node block
MAX_NODES = 4                  # the longest chain a case plants
LIMIT = 20000
STOCK = ("55" "8b ec" "83 ec 08" "56" "8d 45 f8" "50" "8d 4d fc" "8b f2"
         "51" "56" "e8 a9 c8 fe ff" "85 c0" "74 2c" "83 7d fc 00" "75 26"
         "8b 56 60" "52" "e8 56 3a 0d 00" "8b f0" "85 f6" "74 17" "56"
         "e8 aa 67 0d 00" "83 f8 02" "74 16" "56" "e8 1f 67 0d 00" "8b f0"
         "85 f6" "75 e9" "b8 01 00 00 00" "5e" "8b e5" "5d" "c3" "33 c0"
         "5e" "8b e5" "5d" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case seeds its callees and plants a chain of nodes."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.player = machine.alloc(0x80)
        machine.w32(self.player + PLAYER_OFF, CELL_AT_OFFSET)
        machine.w32(self.player + PLAYER_OFF + 4, CELL_NEXT_DOOR)
        self.nodes = [machine.alloc(NODE_WORDS) for _ in range(MAX_NODES)]
        self.calls = []
        self.trade_answer = 0
        self.trade_type = 0
        self.chain = ()
        self.states = ()
        self.state_used = 0

        def on_trade(e):
            self.calls.append(("trade", e.arg(0)))
            machine.w32(e.arg(1), self.trade_type & 0xFFFFFFFF)
            return self.trade_answer

        def on_belt(e):
            self.calls.append(("belt", e.arg(0)))
            return self.chain[0] if self.chain else 0

        def on_state(e):
            state = self.states[min(self.state_used, len(self.states) - 1)] if self.states else 0
            self.state_used += 1
            self.calls.append(("state", e.arg(0), state))
            return state

        def on_next(e):
            index = self.chain.index(e.arg(0))
            nxt = self.chain[index + 1] if index + 1 < len(self.chain) else 0
            self.calls.append(("next", e.arg(0)))
            return nxt

        machine.hook(TRADE, on_trade, 3)
        machine.hook(BELT_OF, on_belt, 1)
        machine.hook(STATE_OF, on_state, 1)
        machine.hook(NEXT_OF, on_next, 1)

    def run(self, case):
        (trade_answer, trade_type, head, states) = case
        self.calls = []
        self.trade_answer = trade_answer
        self.trade_type = trade_type
        # The list's first node is the seeded head itself; later ones are planted blocks.
        self.chain = ((head,) + tuple(self.nodes[:len(states) - 1])) if states else ()
        self.states = states
        self.state_used = 0
        result = self.machine.call(ADDR, regs={"EDX": self.player}, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": self.machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": self.machine.mu.reg_read(UC_X86_REG_ESP),
                "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_00567840 should answer: 1 allowed, 0 refused by the belt."""
    (trade_answer, trade_type, head, states) = case
    calls = (("trade", rig.player),)
    result = 1
    if trade_answer:
        walk = trade_type != 0 if mutation == "type_gate_inverted" else trade_type == 0
        if walk:
            offset = PLAYER_OFF + 4 if mutation == "unit_offset_plus_four" else PLAYER_OFF
            belt_argument = CELL_NEXT_DOOR if offset != PLAYER_OFF else CELL_AT_OFFSET
            calls += (("belt", belt_argument),)
            if head or mutation == "null_belt_queries":
                chain = ((head,) + tuple(rig.nodes[:len(states) - 1])) if states else ()
                for index, state in enumerate(states):
                    seen = (0 if state == 2 else 2) if mutation == "state_two_opposite" else state
                    calls += (("state", chain[index], seen),)
                    if seen == 2:
                        result = 0
                        break
                    if mutation != "walk_stops_at_first":
                        calls += (("next", chain[index]),)
    if mutation == "answer_inverted":
        result ^= 1
    return {"eax": result & 0xFFFFFFFF, "eip": emu.RET_MAGIC,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "calls": calls}


def fixed_cases():
    """(trade answer, type cell, the list head, the nodes' states)."""
    return [
        (0, 7, 0, ()),                                  # no trade: allows at once
        (1, 5, 0, ()),                                  # a trade of another kind allows
        (1, 0, 0, ()),                                  # a trade but nothing in the belt
        (1, 0, 0, (4,)),                                # a null head with a pending node
        (1, 0, 0x1234, (3,)),                           # one node, no refusing state
        (1, 0, 0x1234, (2,)),                           # the first node refuses
        (1, 0, 0x1234, (3, 4, 2)),                      # a refusal deep in the chain
    ]


def random_case(rng):
    return (rng.choice((0, 1)),
            rng.choice((0, 0, 1, 5, rng.getrandbits(8))),
            rng.choice((0, 0x1234, rng.getrandbits(32) | 1)),
            tuple(rng.choice((0, 1, 2, 3, rng.getrandbits(8)))
                  for _ in range(rng.choice((0, 1, 2, MAX_NODES)))))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("type_gate_inverted", "state_two_opposite", "walk_stops_at_first",
             "answer_inverted", "unit_offset_plus_four", "null_belt_queries")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()