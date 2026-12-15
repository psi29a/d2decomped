# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's merc hire relay, FUN_00577fe0.

Run: cd tools/emu; .venv/bin/python -u merc_hire_relay.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00577fe0

The relay collision.md reads as the merc hire with an interaction check:
`__fastcall(game, player)` with the NPC guid at [EBP + 8] and the merc name
word at [EBP + 0xc], `RET 8`. It asks FUN_00554d00 for the interacted NPC and
FUN_00552f60 for the unit with type 1 and that guid. When the lookup returns
something and it is the interacted NPC, the relay forwards to
FUN_005770e0 with the game, the player and both words. Otherwise it reads the
player's gold through `unit_stat_value` (FUN_00625480, stat 0xe), gets a client
from FUN_005531c0 with file 0x6e15f0, line 0x9ad and code 9, and sends opcode
0x2a through FUN_0053d740.

Every callee is hooked here and each records the registers and stack words it
was handed, so the two paths, the check that picks them and the four words of
the refusal packet are all part of what the cases pin. Fixed cases cover a
match, a mismatch, a null lookup with a null and with a real NPC, a null NPC,
and refusals with gold zero and nonzero; 20 more are random.
`--mutation-check` plants defects in the model and requires each to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x577FE0
NPC_QUERY = 0x554D00                           # the interacted NPC, no arguments
UNIT_LOOKUP = 0x552F60                         # unit by type and id, one word
HIRE = 0x5770E0                                # the hire itself, two words
STAT = 0x625480                                # unit_stat_value, five words
CLIENT = 0x5531C0                              # the player's client, three words
SEND = 0x53D740                                # the packet send, no words
TYPE = 1                                       # the unit type the lookup asks for
TYPE_OFF = 2                                   # a planted wrong type
STAT_ID = 0xE                                  # the gold stat
STAT_ID_OFF = 0xD                              # a planted wrong stat
FILE = 0x6E15F0                                # the source file of the refusal
LINE = 0x9AD                                   # its line
LINE_OFF = 0x9AE                               # a planted wrong line
CODE = 9                                       # the refusal code
CODE_OFF = 8                                   # a planted wrong code
OPCODE = 0x2A                                  # the packet the refusal sends
OPCODE_OFF = 0x2B                              # a planted wrong packet
KEPT = ((UC_X86_REG_EBX, 0x5150), (UC_X86_REG_ESI, 0x61626364),
        (UC_X86_REG_EDI, 0x71727374), (UC_X86_REG_EBP, 0x41424344))
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


class Case:
    """One relay call: the game, the player, the guid, the name and the answers."""

    def __init__(self, machine, npc, unit, gold=0x1000, client=0x3C3C3C3C,
                 guid=0x77, name=0x11, player=None, game=None):
        self.npc = npc
        self.unit = unit
        self.gold = gold & 0xFFFFFFFF
        self.client = client & 0xFFFFFFFF
        self.guid = guid & 0xFFFFFFFF
        self.name = name & 0xFFFFFFFF
        self.player = machine.alloc(0x20) if player is None else player
        self.game = machine.alloc(0x20) if game is None else game


def entry_stack():
    """The ESP machine.call starts FUN_00577fe0 at: a return word plus two args."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 12


def model(case, claim=None):
    """The events game.exe should record, from the case alone."""
    events = []
    if claim != "npc_query_dropped":
        events.append(("npc", case.npc))
    if claim != "lookup_dropped":
        kind = TYPE_OFF if claim == "lookup_type_wrong" else TYPE
        word = case.npc if claim == "lookup_arg_wrong" else case.guid
        events.append(("lookup", case.game, kind, word))
    unit = case.unit
    if claim == "null_check_dropped":
        matched = unit == case.npc
    else:
        matched = unit != 0 and unit == case.npc
    if claim == "match_dropped":
        matched = True
    elif claim == "match_inverted":
        matched = not matched
    if matched:
        npc = case.guid if claim == "hire_npc_wrong" else case.npc
        name = case.npc if claim == "hire_name_wrong" else case.name
        game = case.player if claim == "hire_game_wrong" else case.game
        player = case.game if claim == "hire_player_wrong" else case.player
        events.append(("hire", game, player, npc, name))
    else:
        if claim != "stat_dropped":
            stat = STAT_ID_OFF if claim == "stat_id_wrong" else STAT_ID
            events.append(("stat", case.player, stat, 0, 0xFFFFFFFF, 0))
        if claim != "client_dropped":
            file = FILE + 4 if claim == "client_file_wrong" else FILE
            line = LINE_OFF if claim == "client_line_wrong" else LINE
            code = CODE_OFF if claim == "client_code_wrong" else CODE
            gold = 0 if claim == "client_gold_wrong" else case.gold
            events.append(("client", case.player, file, line, code, gold))
        if claim != "send_dropped":
            opcode = OPCODE_OFF if claim == "send_opcode_wrong" else OPCODE
            target = case.player if claim == "send_target_wrong" else case.client
            events.append(("send", target, opcode))
    return events


CLAIMS = (
    "npc_query_dropped",
    "lookup_dropped",
    "lookup_type_wrong",
    "lookup_arg_wrong",
    "null_check_dropped",
    "match_dropped",
    "match_inverted",
    "hire_game_wrong",
    "hire_player_wrong",
    "hire_npc_wrong",
    "hire_name_wrong",
    "stat_dropped",
    "stat_id_wrong",
    "client_dropped",
    "client_file_wrong",
    "client_line_wrong",
    "client_code_wrong",
    "client_gold_wrong",
    "send_dropped",
    "send_opcode_wrong",
    "send_target_wrong",
)


def fixed_cases(machine):
    """Cases: a match, a mismatch, the null combinations and both refusals."""
    npc = machine.alloc(0x20)
    unit = machine.alloc(0x20)
    return [
        Case(machine, npc, npc, guid=0x77, name=0x11),
        Case(machine, npc, machine.alloc(0x20), gold=0x2500),
        Case(machine, 0, 0, gold=0),
        Case(machine, npc, 0, gold=0x10),
        Case(machine, 0, machine.alloc(0x20), gold=0x20),
        Case(machine, npc, npc, gold=0xFFFFFFFF, name=0),
        Case(machine, npc, npc, guid=0, name=0xFFFFFFFF),
        Case(machine, npc, machine.alloc(0x20), gold=1),
        Case(machine, 0, 0, gold=0xdeadbeef),
        Case(machine, npc, npc, guid=0x1234, name=0x5678,
             player=machine.alloc(0x20), game=machine.alloc(0x20)),
    ]


def random_cases(rng, machine, count):
    cases = []
    pool = [machine.alloc(0x20) for _ in range(4)]
    for _ in range(count):
        npc = rng.choice(pool + [0])
        unit = rng.choice(pool + [0, 0])
        cases.append(Case(machine, npc, unit,
                          gold=rng.choice((0, 1, rng.getrandbits(32), rng.getrandbits(16))),
                          client=rng.choice((0, rng.getrandbits(32))),
                          guid=rng.getrandbits(32), name=rng.getrandbits(32),
                          player=machine.alloc(0x20), game=machine.alloc(0x20)))
    return cases


def describe(case):
    return (f"game={case.game:#x} player={case.player:#x} npc={case.npc:#x} "
            f"unit={case.unit:#x} guid={case.guid:#x} name={case.name:#x} "
            f"gold={case.gold:#x} client={case.client:#x}")


class World:
    """The rig: six hooked callees, each recording what it was handed."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(NPC_QUERY, self.on_npc, 0)
        machine.hook(UNIT_LOOKUP, self.on_lookup, 1)
        machine.hook(HIRE, self.on_hire, 2)
        machine.hook(STAT, self.on_stat, 5)
        machine.hook(CLIENT, self.on_client, 3)
        machine.hook(SEND, self.on_send, 0)

    def reset(self, case):
        self.events = []
        self.case = case

    def on_npc(self, machine):
        self.events.append(("npc", self.case.npc))
        return self.case.npc

    def on_lookup(self, machine):
        self.events.append(("lookup", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return self.case.unit

    def on_hire(self, machine):
        self.events.append(("hire", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1)))
        return 0

    def on_stat(self, machine):
        self.events.append(("stat", machine.arg(0), machine.arg(1), machine.arg(2),
                            machine.arg(3), machine.arg(4)))
        return self.case.gold

    def on_client(self, machine):
        self.events.append(("client", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0),
                            machine.arg(1), machine.arg(2)))
        return self.case.client

    def on_send(self, machine):
        self.events.append(("send", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX) & 0xFF))
        return 0


def verify(machine, world, case, claim=None):
    """One real relay call against the model, or against a bent model when claimed."""
    world.reset(case)
    sp = entry_stack()
    events = model(case, claim)
    machine.call(ADDR, case.guid, case.name, ecx=case.game, edx=case.player,
                 limit=CALL_LIMIT,
                 regs={"ebx": KEPT[0][1], "esi": KEPT[1][1],
                       "edi": KEPT[2][1], "ebp": KEPT[3][1]})
    diffs = []
    if world.events != events:
        diffs.append(f"the events were {world.events}, the model wants {events}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 12:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 12:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in KEPT:
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register {register:#x} moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=32)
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
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}")
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_00577fe0 merc_hire_relay")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_00577fe0.{claim}")
            print(f"caught FUN_00577fe0.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()
