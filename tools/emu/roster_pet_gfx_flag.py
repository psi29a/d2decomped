# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00479230 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python roster_pet_gfx_flag.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00479230

`roster_pet_gfx_flag` (the gap map's 131 bytes at 0x479230, last instruction
the bare RET at 0x4792b2; ECX an id):

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,8 ; PUSH EBX
    EBX := [0x7bb5bc]                    ; the roster-pet list head (pet-ai.md:936)
    [EBP-4] := ECX                       ; the id filter
    JZ done
 loop: CMP [EBX+0xc],filter ; JNZ next  ; only nodes whose owner (+0xc) matches
    EAX := [EBX] - 0x16b ; CMP EAX,1 ; JA next
                                        ; only classes 363 and 364 pass
    ECX := [EBX+8] ; EDX := 1 ; CALL 0x463990
                                        ; client_unit_find(pet id, type 1)
    EDI := EAX ; JZ next                ; no unit, no further steps
    CALL 0x463eb0 (ECX=EDI) ; [EBP-8]   ; unit_gfx_get_38
    CALL 0x4791b0 (ECX=EDI) ; NEG/SBB   ; flag = (utrans_pet_colour(unit) == 0)
    CALL 0x463e50 (ECX=EDI)             ; unit_gfx_get_34; compared with get_38
    CMP [EBP-8],EAX ; JNZ skip          ; unequal: set_38 is skipped
    EDX := flag ; ECX := EDI ; CALL 0x463e80   ; unit_gfx_set_38(unit, flag)
 skip: EDX := flag ; ECX := EDI ; CALL 0x463e20 ; unit_gfx_set_34(unit, flag)
 next: EBX := [EBX+0x30] ; JNZ loop     ; the list's next link
 done: POP EBX/ESI/EDI ; MOV ESP,EBP ; POP EBP ; RET

Its one caller per XrefsTo on 2026-12-24 is FUN_0047a370 at 0x47a... (party.md:455
calls `FUN_00479230(id)` when the roster id equals the local id; that row lists
the four other callees there as untraced, these five are traced here). The node
layout (+0 class, +8 id, +0xc owner, next +0x30) is net-packets.md:222 and the
pet-ai.md roster functions.

`utrans_pet_colour` (FUN_004791b0) runs as game.exe code inside the oracle: it
takes the id behind [unit+0xc] (-1 for a null unit), scans the same list for
the first node with that id and takes that node's owner word (or -1 when none
matches), then requires client_player() to answer non-null with [+0xc] != -1
(the fatal pair at line 0x225 otherwise), answering 1 when no node matched or
otherwise fast-calling FUN_004dc440 with ECX=owner, EDX=the player owner
word at [player+0xc] and stack word 8 (hostile_player_search.py runs that
helper elsewhere). The four gfx accessors are the null-checked tail jumps
units.md:251 lists among the plumbing d2d replaces, so they are hooked here
with their answers scripted, as are client_unit_find, client_player and
FUN_004dc440; every hook logs its arguments. Each case re-plants the list head
global with allocated nodes, one unit allocation per mapped pet id (its [+0xc]
word scripted), and a player whose owner word is not -1; the observable is the
full event log, since the function itself writes no memory outside the hooked
calls. Fixed cases cover the class gate (363 and 364 pass, another class does
not), the owner filter, an unmapped id, unequal get answers skipping set_38, a
flag from a zero hostile answer and two matching nodes; random cases draw lists,
units and answers. Every mutant is caught by a fixed case, so `--count 1`
proves the same as the full run. The mutants: class_gate_wide, owner_filter_skipped,
find_type_wrong, flag_inverted, set38_condition_inverted, get_order_swapped,
utrans_target_plus_8, hostile_skipped_when_found, not_found_returns_zero,
first_node_only, hostile_edx_wrong.

Re-check: Ghidra headless `Disasm 0x479230 0x4792b4`, `XrefsTo 0x479230`,
`Disasm 0x4791b0 0x479230`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP,
                               UC_X86_REG_ECX)

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x479230                  # roster_pet_gfx_flag
FIND = 0x463990                  # client_unit_find(id, type), hooked here
GET38 = 0x463EB0                 # unit_gfx_get_38, hooked (plumbing d2d replaces)
GET34 = 0x463E50                 # unit_gfx_get_34, hooked
SET38 = 0x463E80                 # unit_gfx_set_38, hooked
SET34 = 0x463E20                 # unit_gfx_set_34, hooked
UTRANS = 0x4791B0                # utrans_pet_colour: runs as game.exe code
PLAYER = 0x463DD0                # client_player(), hooked here
HOSTILE = 0x4DC440               # FUN_004dc440(id, 8), hooked here
LIST_HEAD = 0x7BB5BC             # the roster-pet list head global
CLASS_LOW = 0x16B                # classes 363 and 364 pass the gate
CALL_LIMIT = 40000

MUTATIONS = ("class_gate_wide", "owner_filter_skipped", "find_type_wrong",
             "flag_inverted", "set38_condition_inverted", "get_order_swapped",
             "utrans_target_plus_8", "hostile_skipped_when_found",
             "not_found_returns_zero", "first_node_only", "hostile_edx_wrong")

OBSERVABLES = ("events",)


class Rig:
    """One emulator; each case re-plants the list head, one unit allocation per
    mapped pet id and the player. utrans_pet_colour runs as game.exe code."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.units = {}                       # pet id -> {"addr", spec}
        self.by_addr = {}                     # unit address -> pet id
        self.player = 0
        self.hostile_ret = 0
        self.machine.hook(FIND, self.on_find, 0)
        self.machine.hook(GET38, self.on_get38, 0)
        self.machine.hook(GET34, self.on_get34, 0)
        self.machine.hook(SET38, self.on_set38, 0)
        self.machine.hook(SET34, self.on_set34, 0)
        self.machine.hook(PLAYER, self.on_player, 0)
        self.machine.hook(HOSTILE, self.on_hostile, 1)

    def on_find(self, c):
        """client_unit_find(pet id, type): logs both words and answers the
        mapped unit or 0."""
        pet_id = c.mu.reg_read(UC_X86_REG_ECX) & MASK
        kind = c.mu.reg_read(UC_X86_REG_EDX) & MASK
        self.events.append(("find", pet_id, kind))
        entry = self.units.get(pet_id)
        return entry["addr"] if entry else 0

    def on_get38(self, c):
        unit = c.mu.reg_read(UC_X86_REG_ECX) & MASK
        spec = self.by_addr[unit]
        self.events.append(("gfx_get38", spec["id"], spec["get38"]))
        return spec["get38"]

    def on_get34(self, c):
        unit = c.mu.reg_read(UC_X86_REG_ECX) & MASK
        spec = self.by_addr[unit]
        self.events.append(("gfx_get34", spec["id"], spec["get34"]))
        return spec["get34"]

    def on_set38(self, c):
        unit = c.mu.reg_read(UC_X86_REG_ECX) & MASK
        flag = c.mu.reg_read(UC_X86_REG_EDX) & MASK
        self.events.append(("set38", self.by_addr[unit]["id"], flag))
        return 0

    def on_set34(self, c):
        unit = c.mu.reg_read(UC_X86_REG_ECX) & MASK
        flag = c.mu.reg_read(UC_X86_REG_EDX) & MASK
        self.events.append(("set34", self.by_addr[unit]["id"], flag))
        return 0

    def on_player(self, c):
        """client_player: logs the call and answers the scripted player."""
        self.events.append(("player",))
        return self.player

    def on_hostile(self, c):
        """FUN_004dc440(id, word): logs both words and answers the script."""
        pet_id = c.mu.reg_read(UC_X86_REG_ECX) & MASK
        edx_id = c.mu.reg_read(UC_X86_REG_EDX) & MASK
        word = c.arg(0) & MASK
        self.events.append(("hostile", pet_id, edx_id, word))
        return self.hostile_ret

    def setup(self, case):
        self.events = []
        machine = self.machine
        nodes = []
        for node in case["nodes"]:
            address = machine.alloc(0x34)
            machine.mu.mem_write(address, b"\x00" * 0x34)
            machine.w32(address + 0x0, node["class"] & MASK)
            machine.w32(address + 0x8, node["id"] & MASK)
            machine.w32(address + 0xC, node["owner"] & MASK)
            nodes.append(address)
        for index, address in enumerate(nodes):
            following = nodes[index + 1] if index + 1 < len(nodes) else 0
            machine.w32(address + 0x30, following)
        machine.w32(LIST_HEAD, nodes[0] if nodes else 0)

        self.units = {}
        self.by_addr = {}
        for pet_id, spec in case.get("units", {}).items():
            addr = machine.alloc(0x20)
            machine.mu.mem_write(addr, b"\x00" * 0x20)
            machine.w32(addr + 0xC, spec["owner"] & MASK)
            entry = {"addr": addr, "id": pet_id}
            entry.update(spec)
            self.units[pet_id] = entry
            self.by_addr[addr] = entry

        self.player = machine.alloc(0x20)
        machine.mu.mem_write(self.player, b"\x00" * 0x20)
        machine.w32(self.player + 0xC, case.get("player_owner", 0x11) & MASK)
        self.hostile_ret = case.get("hostile_ret", 0) & MASK

    def run(self, filter_id):
        """Call FUN_00479230 with the id in ECX and check it returns cleanly.
        The function pops no arguments, so ESP must be back at its base."""
        machine = self.machine
        machine.call(FUNC, ecx=filter_id & MASK, limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    nodes = case["nodes"]
    filter_id = case["filter"]

    candidates = list(range(len(nodes)))
    if mutation == "first_node_only":
        candidates = candidates[:1] if nodes else []
    for index in candidates:
        node = nodes[index]
        cls = node["class"] & MASK
        passes_class = ((cls - CLASS_LOW) & MASK) <= (2 if mutation == "class_gate_wide" else 1)
        if not passes_class:
            continue
        if mutation != "owner_filter_skipped" and (node["owner"] & MASK) != (filter_id & MASK):
            continue

        pet_id = node["id"] & MASK
        kind = 0 if mutation == "find_type_wrong" else 1
        events.append(("find", pet_id, kind))
        spec = case.get("units", {}).get(pet_id)
        if spec is None:
            continue

        get38_step = ("gfx_get38", pet_id, spec["get38"] & MASK)
        get34_step = ("gfx_get34", pet_id, spec["get34"] & MASK)
        player_step = ("player",)

        # unit_gfx_get_38 first, then utrans_pet_colour (which calls
        # client_player, and the hostile search when its node matched), then
        # get_34; the swap mutant moves get_34 ahead of the colour query.
        events.append(get38_step)
        if mutation == "get_order_swapped":
            events.append(get34_step)
        else:
            events.append(player_step)
        target = ((pet_id + 8) if mutation == "utrans_target_plus_8"
                  else spec["owner"]) & MASK
        found = next((other for other in nodes if (other["id"] & MASK) == target), None)
        owner_word = -1 if found is None else (found["owner"] & MASK)
        if owner_word != -1 and mutation != "hostile_skipped_when_found":
            player_owner = case.get("player_owner", 0x11) & MASK
            hostile_edx = ((player_owner + 1) & MASK
                           if mutation == "hostile_edx_wrong" else player_owner)
            events.append(("hostile", owner_word, hostile_edx, 8))
        if mutation != "get_order_swapped":
            events.append(get34_step)

        # utrans answers 1 when no node matched (or its owner word was -1),
        # otherwise the scripted hostile answer; flag = (answer == 0).
        result = (0 if mutation == "not_found_returns_zero" and owner_word == -1
                  else (1 if owner_word == -1 else case.get("hostile_ret", 0) & MASK))
        flag = 1 if result == 0 else 0       # utrans answered zero -> flag 1
        if mutation == "flag_inverted":
            flag = 1 - flag
        if spec["get38"] == spec["get34"]:
            equal = True
        else:
            equal = False
        if mutation == "set38_condition_inverted":
            equal = not equal
        if equal:
            events.append(("set38", pet_id, flag))
        events.append(("set34", pet_id, flag))

    return {"events": events}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    pet = {"class": 0x16B, "id": 11, "owner": 7}
    other_class = {"class": 999, "id": 12, "owner": 7}          # gate rejects it
    second_owner = {"class": 0x16C, "id": 13, "owner": 8}       # filter rejects it
    target_node = {"class": 0x16B, "id": 5, "owner": 42}        # utrans's match
    return [
        {"nodes": [pet, other_class, second_owner], "filter": 7,      # the gate and
         "units": {11: {"owner": 5, "get38": 1, "get34": 2}},          # filter both
         "hostile_ret": 0},                                            # fire; a!=b
        {"nodes": [target_node, pet], "filter": 7,                     # an unmapped
         "units": {11: {"owner": 5, "get38": 3, "get34": 3}},           # id skips the
         "hostile_ret": 0},                                            # rest of it
        {"nodes": [pet], "filter": 7,                                  # utrans finds
         "units": {11: {"owner": 5, "get38": 1, "get34": 1}},           # no node for
         "hostile_ret": 0},                                            # the owner word
        {"nodes": [target_node, pet], "filter": 7,                     # a zero hostile
         "units": {11: {"owner": 5, "get38": 9, "get34": 9}},           # answer lifts
         "hostile_ret": 0},                                            # the flag; both
        {"nodes": [pet, {"class": 0x16B, "id": 14, "owner": 7},        # sets fire
                   {"class": 0x16D, "id": 15, "owner": 7}],              # two matches,
         "filter": 7,                                                    # and a class
         "units": {11: {"owner": 99, "get38": 1, "get34": 1},           # the gate
                   14: {"owner": 99, "get38": 2, "get34": 2}},          # rejects
         "hostile_ret": 5},                                            # at the edge
        {"nodes": [target_node, pet], "filter": 7,                     # a nonzero
         "units": {11: {"owner": 5, "get38": 4, "get34": 4}},           # hostile answer
         "hostile_ret": 5},                                            # leaves it low
    ]


def random_case(rng):
    """A random list, unit mapping and answers."""
    nodes = []
    for _ in range(rng.randrange(0, 5)):
        nodes.append({"class": rng.choice((0x16B, 0x16C, rng.getrandbits(32))),
                      "id": rng.randrange(0, 40),
                      "owner": rng.choice((rng.randrange(0, 20), rng.getrandbits(32)))})
    units = {}
    for node in nodes:
        if rng.random() < 0.7:
            units[node["id"]] = {"owner": rng.randrange(0, 40),
                                 "get38": rng.randrange(0, 16),
                                 "get34": rng.randrange(0, 16)}
    return {"nodes": nodes,
            "filter": rng.choice((rng.randrange(0, 20), rng.getrandbits(32))),
            "units": units,
            "hostile_ret": rng.getrandbits(8)}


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
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            rig.run(case["filter"])                 # the answer is not observed
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} {brief(case)}: {err}"
        got = {"events": list(rig.events)}
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} roster_pet_gfx_flag")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()