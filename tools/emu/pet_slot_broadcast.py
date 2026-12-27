# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00574F80 (pet_slot_broadcast), the per-row pet list sync.

    cd tools/emu && .venv/bin/python pet_slot_broadcast.py --exe <game.exe> --mutation-check

# gaps-runs: 00574f80

Fastcall ECX a client context, EDX the owner unit (pet-ai.md:674 callers,
net-packets.md's S->C list row): player_data (0x6221a0) and unit_game
(0x554010) gate it; the owner's own id ([unit+0xc], -1 for no unit) is the
packet's owner field. The loop walks the rows below [[table]+0xbf0] of the
[player data +0x44] struct — one node chain per row, a node flagged with
byte 0 skipped and the rest looked up through FUN_00552f60 (game, type 1,
the node's id) — and queues scmd_pet_list_7a for rows other than 7 and
scmd_assign_merc_81 for row 7, each with the found unit's class ([unit+4])
and, on the merc side, two more words of the node. Checked against
game.exe only; d2d replicates views instead (components/game/replication).
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "owner_id_from_wrong_slot",
    "no_unit_owner_zero",
    "row_count_off_by_one",
    "slot_stride_wrong",
    "flagged_node_sent",
    "lookup_flag_wrong",
    "lookup_ecx_is_unit",
    "pet_list_field_order",
    "merc_special_case_missing",
    "merc_extra_words_dropped",
    "chain_stops_after_first",
    "loop_bound_global_wrong",
)

FUNC = 0x574F80
NAME = "pet_slot_broadcast"
PLAYER_DATA = 0x6221A0          # ECX unit: the player data at unit +0x14 (asserts on null)
UNIT_GAME = 0x554010            # ECX unit: the game struct or 0
UNIT_LOOKUP = 0x552F60          # (game, type in EDX, id on the stack), RET 4
PET_LIST_7A = 0x53CB30          # (client, add flag in EDX, four stack words), RET 0x10
MERC_81 = 0x53CB80              # (client, add flag in EDX, six stack words), RET 0x18
TABLE_POINTER = 0x744304        # the game's data-table pointer word
ROW_COUNT_AT = 0xBF0            # [[table]+0xbf0]: the row count of the struct walk
DECOY_ROW_WORD = 0xB6C          # another table word, planted apart from the real bound
OWNER_ID_AT = 0xC               # [unit+0xc]: the owner's own id
FOUND_CLASS_AT = 4              # [found unit +4]: the MonStats class of a found pet
NODE_NEXT_AT = 0x14             # the next node of a row's chain
MERCS_ROW = 7                   # row 7 queues the merc packet instead
NO_UNIT_OWNER = 0xFFFFFFFF      # local_8 for a null owner unit


def base():
    """The stack top machine.call starts at; this function takes no stack arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class Node:
    """One node of a row's chain: flags, the looked-up id and two carried words."""

    def __init__(self, pet_id, flags=0, word8=0, word_c=0):
        self.pet_id = pet_id & 0xFFFFFFFF
        self.flags = flags & 0xFF
        self.word8 = word8 & 0xFFFFFFFF
        self.word_c = word_c & 0xFFFFFFFF
        self.next = None                     # the chain follows +0x14 in memory
        self.address = 0                     # planted by arm()


class Case:
    """One run: an owner, its row chains and what a lookup answers for each id."""

    def __init__(self, owner_id=0x77, unit_present=True, game_present=True,
                 struct_present=True, row_count=1, slots=None, found=None):
        self.owner_id = owner_id & 0xFFFFFFFF
        self.unit_present = unit_present
        self.game_present = game_present
        self.struct_present = struct_present
        self.row_count = row_count
        self.slots = list(slots or [])       # one chain head (Node) per row index, else None
        self.found = dict(found or {})       # pet id -> class of the found unit

    def plant(self, machine):
        """Everything in memory: the unit, the struct's array and the chains.

        ``slots`` is the struct's word array itself: a Node at word 3*i is
        row i's chain head (the assembly reads every third dword), and the
        words between them stay zero.
        """
        self.context_ptr = machine.alloc(8)
        if self.unit_present:
            self.unit_ptr = machine.alloc(0x20)
            machine.w32(self.unit_ptr + OWNER_ID_AT, self.owner_id)
        else:
            self.unit_ptr = 0
        self.game_val = machine.alloc(0x10) if self.game_present else 0
        self.found_ptrs = {}
        for pet_id, class_value in self.found.items():
            found = machine.alloc(0x10)
            machine.w32(found + FOUND_CLASS_AT, class_value)
            self.found_ptrs[pet_id] = found
        for node in self.iter_nodes():
            if not node.address:
                node.address = machine.alloc(0x18)
        for node in self.iter_nodes():          # a second pass: links need every address
            machine.mu.mem_write(node.address, bytes([node.flags]))
            machine.w32(node.address + 4, node.pet_id)
            machine.w32(node.address + 8, node.word8)
            machine.w32(node.address + 0xC, node.word_c)
            machine.w32(node.address + NODE_NEXT_AT,
                        node.next.address if node.next is not None else 0)
        if self.struct_present:
            # the array spans every row the loop can reach, zeros beyond the chains
            word_count = max(len(self.slots), 3 * (self.row_count + 1))
            array_base = machine.alloc(4 * word_count)
            for index in range(word_count):
                machine.w32(array_base + 4 * index, 0)
            for index, node in enumerate(self.slots):
                if node is not None:
                    machine.w32(array_base + 4 * index, node.address)
            # [pdata+0x44] reaches the array through one more word at struct +0
            self.struct_ptr = machine.alloc(8)
            machine.w32(self.struct_ptr, array_base)
            self.pdata_ptr = machine.alloc(0x60)
            machine.w32(self.pdata_ptr + 0x44, self.struct_ptr)
        else:
            self.struct_ptr = 0
            self.pdata_ptr = 0
        self.table = machine.alloc(0xD00)
        machine.w32(self.table + ROW_COUNT_AT, self.row_count)
        machine.w32(self.table + DECOY_ROW_WORD, self.row_count + 1)
        machine.w32(TABLE_POINTER, self.table)

    def iter_nodes(self):
        """Every node reachable from any chain head, in planting order."""
        for head in self.slots:
            node = head
            while node is not None:
                yield node
                node = node.next


def plan(machine, case, mutation=None):
    """The calls game.exe's own code produces; one expectation bends per claim."""
    events = []
    unit_value = case.unit_ptr if case.unit_present else 0
    events.append(("player_data", unit_value))
    events.append(("unit_game", unit_value))
    owner_id = NO_UNIT_OWNER if not case.unit_present else case.owner_id
    if mutation == "no_unit_owner_zero" and not case.unit_present:
        owner_id = 0                                   # a port that loses the -1 marker
    game_val = case.game_val
    if case.pdata_ptr == 0 or game_val == 0 or not case.struct_present:
        return events
    bound = case.row_count
    if mutation == "loop_bound_global_wrong":
        bound += 1                                       # the decoy table word instead
    stride = 1 if mutation == "slot_stride_wrong" else 3   # rows vs words
    for index in range(bound + (1 if mutation == "row_count_off_by_one" else 0)):
        head = case.slots[stride * index] \
            if stride * index < len(case.slots) else None
        if head is None:
            continue
        first_only = mutation == "chain_stops_after_first"
        node = head
        while node is not None and not (first_only and node is not head):
            flagged = (node.flags & 1) != 0
            if flagged and mutation != "flagged_node_sent":
                node = node.next
                continue
            lookup_game = unit_value if mutation == "lookup_ecx_is_unit" else game_val
            lookup_flag = 0 if mutation == "lookup_flag_wrong" else 1
            events.append(("lookup", lookup_game, lookup_flag, node.pet_id))
            class_value = case.found.get(node.pet_id)
            if class_value is not None:
                owner_field = 0 if mutation == "owner_id_from_wrong_slot" else owner_id
                if index == MERCS_ROW and mutation != "merc_special_case_missing":
                    merc = ("merc", case.context_ptr, lookup_flag, MERCS_ROW, node.pet_id,
                            owner_field, class_value, node.word8, node.word_c)
                    events.append(merc[:6] if mutation == "merc_extra_words_dropped" else merc)
                else:
                    fields = (owner_field, class_value)
                    if mutation == "pet_list_field_order":
                        fields = (class_value, owner_field)   # swapped tail arguments
                    pet = ("pet_list", case.context_ptr, lookup_flag, index, node.pet_id) + fields
                    events.append(pet)
            node = None if first_only else node.next
    return events


def show(events):
    def word(value):
        if isinstance(value, str):
            return value
        return f"{value & 0xFFFFFFFF:#x}"
    return "[" + ", ".join("(" + ", ".join([event[0]] + [word(v) for v in event[1:]]) + ")"
                           for event in events) + "]"


class Rig:
    """Every callee recorded and answered from the armed case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = Case()
        machine.hook(PLAYER_DATA, self.on_player_data, 1)   # the unit rides on the stack, RET 4
        machine.hook(UNIT_GAME, self.on_unit_game, 0)
        machine.hook(UNIT_LOOKUP, self.on_lookup, 1)
        machine.hook(PET_LIST_7A, self.on_pet_list, 4)
        machine.hook(MERC_81, self.on_merc, 6)

    def arm(self, case):
        self.case = case

    def on_player_data(self, machine):
        self.events.append(("player_data", machine.arg(0)))
        return self.case.pdata_ptr

    def on_unit_game(self, machine):
        self.events.append(("unit_game", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.case.game_val

    def on_lookup(self, machine):
        pet_id = machine.arg(0)
        self.events.append(("lookup", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX), pet_id))
        return self.case.found_ptrs.get(pet_id, 0)

    def on_pet_list(self, machine):
        self.events.append(("pet_list", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX))
                           + tuple(machine.arg(i) for i in range(4)))
        return 0

    def on_merc(self, machine):
        self.events.append(("merc", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX))
                           + tuple(machine.arg(i) for i in range(6)))
        return 0


class CaseFailure(Exception):
    pass


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    rig.arm(case)
    case.plant(machine)
    want_events = plan(machine, case, claim)
    machine.call(FUNC, ecx=case.context_ptr, edx=case.unit_ptr, limit=400000)
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")
    mu = machine.mu
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != base():
        diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    chain_a = Node(5, flags=0)
    flagged = Node(9, flags=1)
    chain_b = Node(7, flags=0)
    chain_a.next = flagged
    flagged.next = chain_b
    return [
        Case(slots=[chain_a], found={5: 0x16C, 7: 0x16D}),     # two live nodes, one skipped
        Case(row_count=8, slots=[None] * 21 + [Node(21, word8=0x31, word_c=0x32)],
             found={21: 0x17E}),                               # row 7 takes the merc packet
        Case(unit_present=False, slots=[Node(3)], found={3: 0x16C}),   # owner id -1
        Case(slots=[Node(4)], found={}),                        # a lookup that misses
        Case(row_count=0, slots=[Node(5)], found={5: 0x16C}),   # no rows at all
        Case(slots=[Node(1, flags=3), None, None, Node(2, flags=1)],
             found={1: 0x16A, 2: 0x16B}),                       # every node flagged
        Case(row_count=3, slots=[Node(5), Node(6), None, None, None, None, Node(7),
                                 None, None, Node(8)],
             found={5: 0x1A, 6: 0x1B, 7: 0x1C, 8: 0x1D}),       # chains at and past the bound
        Case(row_count=2, slots=[Node(9), None, None, None, None, None, Node(10)],
             found={9: 0x1E, 10: 0x1F}),                        # a row one past the bound
    ]


def random_cases(rng, count):
    """Owners, chains and misses of their own."""
    cases = []
    for _ in range(count):
        rows = rng.randrange(0, 10)
        slots = []
        found = {}
        for _row in range(rows):
            if rng.random() < 0.6:
                head = Node(rng.randrange(0, 40), flags=rng.choice([0, 0, 1]))
                node = head
                for _extra in range(rng.randrange(0, 2)):
                    extra = Node(rng.randrange(0, 40), flags=rng.choice([0, 1]))
                    node.next = extra
                    node = extra
                node_word = head
                while node_word is not None:
                    if rng.random() < 0.8:
                        found[node_word.pet_id] = rng.getrandbits(16) | 0x100
                    node_word = node_word.next
                slots.append(head)
            else:
                slots.append(None)
        flat = [None] * (3 * len(slots))          # a chain head lives at word 3*i
        for row, head in enumerate(slots):
            if head is not None:
                flat[3 * row] = head
        cases.append(Case(owner_id=rng.getrandbits(32), unit_present=rng.random() < 0.8,
                          game_present=rng.random() < 0.9, struct_present=rng.random() < 0.9,
                          row_count=rng.randrange(0, rows + 3), slots=flat, found=found))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    owners = "no unit" if not case.unit_present else f"owner {case.owner_id:#x}"
    return f"{owners}, {len(case.slots)} rows, count {case.row_count}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()