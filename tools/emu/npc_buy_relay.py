# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00577f30 (npc_buy_relay) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python npc_buy_relay.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00577f30

FUN_00577f30 is the buy relay with an interaction check (collision.md batch
30): ECX game, EDX player, six stack args at [EBP+8]..[EBP+0x1c], RET 0x18. A
null game halts it: assert_caller_address(FUN_00408090) with line 0x944, then
FUN_00408a60 with the string at 0x6cc837, then FUN_00681e09(-1). Otherwise it
reads the player's interacted NPC (FUN_00554d00), looks up the unit named by
the first stack arg (FUN_00552f60(game, category 1, w0)), and forwards game,
player plus five words to FUN_00577830 only when that lookup result is nonzero
and equals the interacted NPC; the forwarded return value passes through. When
the check fails it reads stat 0xe from the player (FUN_00625480), takes a
client handle from FUN_005531c0, sends packet opcode 0x2a with result code 9,
that gold and unit id -1 through FUN_0053d740, and returns 1.

Every callee is hooked as a black box: the three diagnostic functions with the
call-site balance (the fatal triple cleans up itself except exit's one word),
the relay to FUN_00577830 with nstack 6 (its call site has no ADD ESP, so the
callee must pop the six words it was handed), stat value and scmd lookup on
their own RET sizes. The model computes the return value and the full event
record from (game, player, interacted NPC, lookup result) alone; fixed cases
cover forward with propagation, both failure sub-branches, a zero lookup and
the fatal path. `--mutation-check` plants one defect at a time and every
mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESP,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x577F30

EMPTY_STRING = 0x6CC837    # the report string, same as in sibling relays
ASSERT_LINE = 0x944        # line pushed for the null-game assert
SCMD_STRING = 0x6E15F0     # EDX of the FUN_005531c0 call
SCMD_LINE = 0x94C          # stack arg pushed for the FUN_005531c0 call
TRADE_CODE = 9             # result code on the failed-buy packet
GOLD_STAT = 0xE            # stat read from the player for the gold field
OPCODE_DL = 0x2A           # packet opcode passed in DL to FUN_0053d740
M32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


class Rig:
    """Hooks every callee; records each call's arguments and register inputs."""

    def __init__(self):
        self.case = {}
        self.calls = []

    def hook_up(self, machine):
        machine.hook(0x408090, self.assert_address, 0)
        machine.hook(0x408A60, self.report, 0)
        machine.hook(0x681E09, self.fatal_exit, 1)
        machine.hook(0x554D00, self.interacted_npc, 0)
        machine.hook(0x552F60, self.unit_lookup, 1)
        machine.hook(0x577830, self.trade_relay, 6)
        machine.hook(0x625480, self.stat_value, 3)
        machine.hook(0x5531C0, self.scmd_lookup, 1)
        machine.hook(0x53D740, self.send_trade_packet, 4)

    # ---- fatal path ---------------------------------------------------
    def assert_address(self, machine):
        self.calls.append(("assert", machine.arg(0)))
        return 0xCAFEBABE

    def report(self, machine):
        self.calls.append(("report", machine.arg(0), machine.arg(1)))
        return 0

    def fatal_exit(self, machine):
        self.calls.append(("exit", machine.arg(0)))
        raise Fatal(machine.arg(0))

    # ---- normal path --------------------------------------------------
    def interacted_npc(self, machine):
        self.calls.append(("interact", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.case["npc"]

    def unit_lookup(self, machine):
        self.calls.append(("lookup", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return self.case["lookup"]

    def trade_relay(self, machine):
        args = [machine.arg(i) for i in range(6)]
        self.calls.append(("relay", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX), *args))
        return self.case["relay_result"]

    def stat_value(self, machine):
        unit = machine.arg(0)
        result = self.case["gold"]
        self.calls.append(("stat", unit, machine.arg(1), machine.arg(2), result))
        return result

    def scmd_lookup(self, machine):
        result = 0x13579BDF
        self.calls.append(("scmd", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX), result,
                           machine.arg(0)))
        return result

    def send_trade_packet(self, machine):
        dl = machine.mu.reg_read(UC_X86_REG_EDX) & 0xFF
        self.calls.append(("trade", machine.arg(0), machine.arg(1),
                           machine.arg(2), machine.arg(3),
                           machine.mu.reg_read(UC_X86_REG_ECX), dl))
        return 0


def simulate(case, mutation=None):
    """Expected (eax or None when the exit hook stopped it, call records)."""
    game = case["game"]
    player = case["player"]
    npc = case["npc"]
    lookup = case["lookup"]
    gold = case["gold"]
    relay_result = case["relay_result"]

    # ---- fatal path ---------------------------------------------------
    if game == 0:
        assert_ret = 0xCAFEBABE
        if mutation == "fatal_events_skipped":
            return None, []
        events = [
            ("assert", ASSERT_LINE),
            ("report", EMPTY_STRING, assert_ret),
            ("exit", (-1) & M32),
        ]
        if mutation == "report_args_swapped":
            events[1] = ("report", assert_ret, EMPTY_STRING)
        return None, events

    # ---- failure gate -------------------------------------------------
    forward = lookup != 0 and lookup == npc
    if mutation == "null_gate_only":
        forward = lookup != 0
    elif mutation == "equality_inverted":
        forward = not (lookup != 0 and lookup == npc)
    elif mutation == "null_and_equality_dropped":
        forward = True

    # ---- normal path --------------------------------------------------
    events = [
        ("interact", game, player),
        ("lookup", game, 1, case["w"][0]),
    ]

    if forward:
        if mutation == "relay_args_reversed":
            args = (npc,) + tuple(reversed(case["w"][1:]))
        else:
            args = (npc, *case["w"][1:])
        events.append(("relay", game, player, *args))
        return relay_result, events

    # failure branch: stat -> scmd -> trade packet
    if mutation == "stat_arg_wrong":
        stat_id = 0xD
    else:
        stat_id = GOLD_STAT
    events.append(("stat", player, stat_id, 0, gold))

    if mutation == "scmd_ecx_swap":
        scmd_ctx = gold
    else:
        scmd_ctx = player
    scmd_result = 0x13579BDF
    events.append(("scmd", scmd_ctx, SCMD_STRING, scmd_result, SCMD_LINE))

    if mutation == "trade_args_swapped":
        trade_args = (gold, TRADE_CODE, (-1) & M32, 0)
    else:
        trade_args = (TRADE_CODE, gold, (-1) & M32, 0)
    events.append(("trade", *trade_args, scmd_result, OPCODE_DL))

    return 1, events


def run_case(machine, rig, case, mutation=None):
    rig.case = case
    want_eax, want_events = simulate(case, mutation)

    rig.calls.clear()
    try:
        eax = machine.call(ADDR, *case["w"], ecx=case["game"], edx=case["player"],
                           limit=10_000)
    except Fatal:
        if rig.calls != want_events:
            raise CaseFailure(f"calls {rig.calls}, want {want_events}") from None
        return  # the exit hook stopped emulation; no return value to check

    if rig.calls != want_events:
        raise CaseFailure(f"calls {rig.calls}, want {want_events}")

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if esp != want_esp:
        raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")

    if eax != want_eax:
        raise CaseFailure(f"EAX = {eax:#x}, want {want_eax:#x}")
    if rig.calls != want_events:
        raise CaseFailure(f"calls {rig.calls}, want {want_events}")


MUTATIONS = [
    "null_gate_only",              # drop the equality check from the gate
    "equality_inverted",           # forward only when the values differ
    "null_and_equality_dropped",   # gate always true
    "relay_args_reversed",         # five forwarded words reversed
    "stat_arg_wrong",              # gold stat 0xd instead of 0xe
    "scmd_ecx_swap",               # scmd gets the gold instead of the player
    "trade_args_swapped",          # packet args reordered
    "fatal_events_skipped",        # null game: no diagnostic block at all
    "report_args_swapped",         # null game: report args recorded in reverse
]

FIXED_CASES = [
    # forward path, relay result differs from 1 so propagation is checked
    {"game": 0x2000_0000, "player": 0x3000_0000, "npc": 0x4000_0000,
     "lookup": 0x4000_0000, "gold": 0xABCD, "relay_result": 0x1234,
     "w": [0x11, 0x22, 0x33, 0x44, 0x55, 0x66]},
    # lookup nonzero but different from the interacted NPC -> failure branch
    {"game": 0x2000_0000, "player": 0x3000_0000, "npc": 0x4000_0000,
     "lookup": 0x4100_0000, "gold": 0x7FEE, "relay_result": 0x1234,
     "w": [0x11, 0x22, 0x33, 0x44, 0x55, 0x66]},
    # lookup zero -> failure branch via the null gate
    {"game": 0x2000_0000, "player": 0x3000_0000, "npc": 0x4000_0000,
     "lookup": 0, "gold": 0xBEEF, "relay_result": 0x1234,
     "w": [0x11, 0x22, 0x33, 0x44, 0x55, 0x66]},
    # forward path with the relay returning 1 like the failure branch does
    {"game": 0x2000_0000, "player": 0x3000_0000, "npc": 0x4000_0000,
     "lookup": 0x4000_0000, "gold": 1, "relay_result": 1,
     "w": [0x99, 0x88, 0x77, 0x66, 0x55, 0x44]},
    # null game: the fatal block runs and the exit hook's value comes back
    {"game": 0, "player": 0x3000_0000, "npc": 0, "lookup": 0,
     "gold": 0, "relay_result": 0, "w": [0, 0, 0, 0, 0, 0]},
]


def random_case(rng):
    game = rng.choice([0x2000_0000 + rng.randrange(1 << 24), 0])
    if game == 0:
        return {"game": 0, "player": rng.randrange(1 << 28) | 1, "npc": 0,
                "lookup": 0, "gold": 0, "relay_result": 0,
                "w": [rng.randrange(M32) for _ in range(6)]}
    return {"game": game, "player": rng.randrange(1 << 28) | 1,
            "npc": rng.choice([0, rng.randrange(1 << 28)]),
            "lookup": rng.choice([0, rng.randrange(1 << 28)]),
            "gold": rng.randrange(M32), "relay_result": rng.randrange(M32),
            "w": [rng.randrange(M32) for _ in range(6)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    rig = Rig()          # hooks are patched once into game.exe's pages
    rig.hook_up(machine)
    rng = random.Random(args.seed)
    n_random = max(0, args.count - len(FIXED_CASES))
    cases = list(FIXED_CASES) + [random_case(rng) for _ in range(n_random)]

    failures = 0
    for index, case in enumerate(cases):
        try:
            run_case(machine, rig, case)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index}: FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(cases)} cases failed")
    print(f"{len(cases)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, case in enumerate(cases):
                try:
                    run_case(machine, rig, case, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(FIXED_CASES):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()