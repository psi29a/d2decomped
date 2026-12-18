# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0057f690 (player_corpses_prune) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python corpse_prune.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0057f690

FUN_0057f690 (`0x57f690..0x57f6ff`, 112 bytes) prunes a player's corpse list
(player-frontier.md "Too many corpses"). EAX is the player unit, one stack word
w1 = [EBP+8] the game pointer and `RET 4` pops w1 alone; ECX/EDX arrive unused.
Its only caller is the death wrapper FUN_0057f700 at 0x57f71c, which prunes and
then counts with inv_corpse_count before comparing against 15.

    PUSH EBP/MOV; PUSH ECX/PUSH EBX   ; [EBP-4] becomes the kept counter
    EBX = [EAX+0x60]                  ; the corpse inventory of the player
    if !EBX: return 0                 ; path A, no other side effect
    PUSH ESI (sent) ; PUSH EBX (inv) ; CALL inv_corpse_head   ; list head or 0
    MOV ESI,EAX ; if !head: to the tail with the counter at 0   ; path B zero
    PUSH EDI (sent)
    do:
      next = node +0xc                ; inv_corpse_node_next, runs for real
      id   = node +4                  ; inv_corpse_node_id, runs for real
      ECX = w1 ; EDX = 0 ; PUSH id ; CALL find_unit(id)
      if found: kept += 1
      else: PUSH 1; PUSH id; PUSH inv; CALL inv_corpse_remove
      node = next ; while node
    POP EDI (sent) ; EAX = kept       ; the tail pops the sent ESI/EBX back

The inventory magic 0x1020304 at +0 gates the head read (inv_corpse_head), and
the reader answers [inv+0x34] only through it, so an inventory with a wrong
magic prunes nothing even when +0x34 holds a node.

The prologue pushes the caller's ECX and EBX, path B adds the caller's ESI on
top and its `RET 4` head reader consumes the retaddr plus the inventory slot it
was handed, so both tails pop the saved slots back: ESI and EBX return as sent
on each path. Final registers: path A returns 0 with ECX/EBX/ESI/EDI as sent;
the zero-iteration path B (empty list or bad magic) returns 0 the same way;
once one iteration ran ECX ends as w1 instead (the loop reloads it before each
find).

## The oracle

Each case plants the player, the game pointer, an inventory and a chain of
corpse nodes with real memory; the three list readers run for real (they are
one-instruction accessors). Two callees are hooked: find_unit answers planted
unit pointers per node id and inv_corpse_remove is logged side-effect free.
Six fixed cases cover the null inventory, the empty list, a bad-magic inventory
with a node planted behind it, a three-node chain none missed, a four-node chain
missing its second and fourth nodes and a two-node chain missing both; random
padding brings the total to 60. The comparison is the ordered log (find's ECX/EDX
arguments included), EAX, ESP after `RET 4`, the final registers on each path
and six planted defects: a node kept though missed, a remove logged with flag 0,
a remove logged with its neighbour's id, the first node dropped from the
prediction, ECX expected as the last find answer instead of w1 and a bad-magic
inventory predicted to walk its planted node. Each diverges on a fixed case.
No counterpart in d2d: the corpse prune is not ported.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, \
    UC_X86_REG_EDI, UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x57F690
INVENTORY_MAGIC = 0x1020304
FIND_UNIT = 0x552F60              # (game in ECX, type in EDX, id on the stack), ret 4
REMOVE_NODE = 0x63D4E0            # inv_corpse_remove (inventory, id, flag), ret 0xc
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ECX_IN = 0x5A5AA5C3               # the four registers to send and get back
EBX_IN = 0x5A5AA5B1
ESI_IN = 0x5A5AA597
EDI_IN = 0x5A5AA582

PATH_NULL = "null"                # the player has no corpse inventory: path A
PATH_EMPTY = "empty"              # a valid magic and no node at +0x34
PATH_BAD_MAGIC = "bad_magic"      # a wrong magic with a node planted behind it
PATH_LOOP = "loop"                # one iteration per node, at least one

MUTATIONS = ("removed_node_kept", "remove_flag_wrong", "remove_id_neighbour",
             "first_node_dropped", "ecx_last_answer", "bad_magic_head_followed")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_specs():
    """The six shapes: null inventory, empty list, bad magic, a chain none
    missed, a mixed chain and a chain missing both of its nodes."""
    return [
        {"path": PATH_NULL, "kept": []},
        {"path": PATH_EMPTY, "kept": []},
        # a wrong magic with a node at +0x34: the real reader rejects it
        {"path": PATH_BAD_MAGIC, "kept": [True]},
        {"path": PATH_LOOP, "kept": [True, True, True]},
        {"path": PATH_LOOP, "kept": [True, False, True, False]},
        {"path": PATH_LOOP, "kept": [False, False]},
    ]


def random_spec(rnd):
    """Random paths; the loop and bad-magic cases walk 1..6 nodes."""
    path = rnd.choice([PATH_NULL, PATH_EMPTY, PATH_BAD_MAGIC,
                       PATH_LOOP, PATH_LOOP, PATH_LOOP])
    if path == PATH_NULL or path == PATH_EMPTY:
        return {"path": path, "kept": []}
    kept = [rnd.random() < 0.5 for _ in range(rnd.randrange(1, 7))]
    return {"path": path, "kept": kept}


def unique_ids(rnd, count):
    ids = set()
    while len(ids) < count:
        ids.add(rnd.getrandbits(31) | 1)
    return list(ids)


def wrong_magic(rnd):
    value = rnd.getrandbits(32)
    while value == INVENTORY_MAGIC:
        value = rnd.getrandbits(32)
    return value


def build(machine, rnd, spec):
    """Plant the player, the inventory and the node chain per case."""
    player = machine.alloc(0x80)
    game = machine.alloc(0x20)                  # w1, the stack word
    inv = machine.alloc(0x40)
    ids = unique_ids(rnd, len(spec["kept"]))
    nodes = []
    for index in range(len(ids)):
        node = machine.alloc(16)
        machine.w32(node, rnd.getrandbits(32))  # the flag word and +8 unread here
        machine.w32(node + 4, ids[index])       # the unit id the readers answer
        machine.w32(node + 8, rnd.getrandbits(32))
        nodes.append({"addr": node, "id": ids[index],
                      "kept": spec["kept"][index]})
    for index, node in enumerate(nodes[:-1]):
        machine.w32(node["addr"] + 0xc, nodes[index + 1]["addr"])
    machine.w32(inv, wrong_magic(rnd) if spec["path"] == PATH_BAD_MAGIC else INVENTORY_MAGIC)
    machine.w32(inv + 0x34, nodes[0]["addr"] if nodes else 0)
    machine.w32(player + 0x60, 0 if spec["path"] == PATH_NULL else inv)
    return {"player": player, "game": game, "inv": inv, "nodes": nodes}


class Rig:
    """One emulator with find_unit and inv_corpse_remove hooked; the cases re-script."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.answers = {}
        machine.hook(FIND_UNIT, self.find_unit, 1)
        machine.hook(REMOVE_NODE, self.remove_node, 3)

    def find_unit(self, machine):
        mu = machine.mu
        unit_id = machine.arg(0)
        self.log.append(("find", mu.reg_read(UC_X86_REG_ECX),
                         mu.reg_read(UC_X86_REG_EDX), unit_id))
        return self.answers.get(unit_id, 0)

    def remove_node(self, machine):
        self.log.append(("remove", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0


def expected_entries(case, spec):
    """The ordered find/remove log and the kept count the model predicts."""
    log = []
    kept = 0
    for index, node in enumerate(case["nodes"]):
        if mutation == "first_node_dropped" and index == 0:
            continue
        found = node["kept"]
        if mutation == "removed_node_kept":
            found = True
        log.append(("find", case["game"], 0, node["id"]))
        if found:
            kept += 1
        else:
            neighbour = index + 1 if index + 1 < len(case["nodes"]) else index - 1
            rid = case["nodes"][neighbour]["id"] if mutation == "remove_id_neighbour" else node["id"]
            flag = 0 if mutation == "remove_flag_wrong" else 1
            log.append(("remove", case["inv"], rid, flag))
    return log, kept


def check_one(machine, state, spec):
    """Run one case and compare the log, EAX, ESP and the final registers."""
    rig = state["rig"]
    rnd = state["rnd"]
    case = build(machine, rnd, spec)
    path = spec["path"]
    if mutation == "bad_magic_head_followed" and path == PATH_BAD_MAGIC:
        path = PATH_LOOP                    # the planted node is predicted to walk
    mu = machine.mu
    if mutation == "removed_node_kept" or path != PATH_LOOP:
        log, kept = [], 0
    else:
        log, kept = expected_entries(case, spec)
    rig.log = []
    rig.answers = {}
    for node in case["nodes"]:
        if node["kept"] or mutation == "removed_node_kept":
            rig.answers[node["id"]] = machine.alloc(8)             # a found unit
    machine.call(FUNC, case["game"], limit=CALL_LIMIT, ecx=ECX_IN,
                 regs={"EAX": case["player"], "EBX": EBX_IN, "ESI": ESI_IN, "EDI": EDI_IN})
    if tuple(rig.log) != tuple(log):
        raise CaseFailure(f"case {spec!r}: log {rig.log}, expected {log}")
    eax = mu.reg_read(UC_X86_REG_EAX)
    if eax != kept:
        raise CaseFailure(f"case {spec!r}: EAX {eax:#x}, expected {kept:#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != SP_INIT:
        raise CaseFailure(f"case {spec!r}: post-call ESP {esp:#x}")
    ecx = ECX_IN if path != PATH_LOOP else case["game"]
    if mutation == "ecx_last_answer" and path == PATH_LOOP:
        last = next((node for node in reversed(case["nodes"]) if node["kept"]), None)
        ecx = rig.answers[last["id"]] if last else 0
    got = mu.reg_read(UC_X86_REG_EBX)
    if got != EBX_IN:
        raise CaseFailure(f"case {spec!r}: EBX came back as {got:#x}, expected {EBX_IN:#x}")
    got = mu.reg_read(UC_X86_REG_ESI)
    if got != ESI_IN:
        raise CaseFailure(f"case {spec!r}: ESI came back as {got:#x}")
    got = mu.reg_read(UC_X86_REG_EDI)
    if got != EDI_IN:
        raise CaseFailure(f"case {spec!r}: EDI came back as {got:#x}")
    got = mu.reg_read(UC_X86_REG_ECX)
    if got != ecx:
        raise CaseFailure(f"case {spec!r}: ECX came back as {got:#x}, expected {ecx:#x}")


def check(machine, count):
    """Run the fixed specs and random padding up to count on one rig."""
    state = {"rig": Rig(machine), "rnd": random.Random(20261217)}
    specs = fixed_specs()
    while len(specs) < count:
        specs.append(random_spec(state["rnd"]))
    for spec in specs:
        check_one(machine, state, spec)
    return len(specs)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_specs()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_0057f690 player_corpses_prune")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()