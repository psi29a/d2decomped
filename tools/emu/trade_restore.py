#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's trade restore, FUN_005678f0.

    cd tools/emu
    .venv/bin/python trade_restore.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005678f0

player-frontier.md:150 lists this as `trade_restore`, and trade-undo-both.md calls it twice
per undo. What follows is the disassembly at 0x5678f0..0x5679d6 (`RET 4`) with each
callee's stack cleanup measured, so a case can say which calls run, in which order and
with which registers.

Entry: ECX the game object (carried to three calls), EDX a unit, one stack word. The body
saves ECX, ESI and EDI and spills the game on its own stack at `[ebp-4]`, because ESI is
reused as a loop variable below. `FUN_006221a0` takes EDX on the stack and answers that
unit's player data.

```asm
005678fe  call 0x6221a0                            ; player_data(unit), RET 4
00567903  cmp dword ptr [eax + 0x5c], 0 / je end   ; no backup: stop, and EAX is the data
0056790d  test edi, edi / jne -> eax = [edi + 0xc] ; else -1 for a null unit
00567919  push ebx                                 ; saved until the end
          push <id> / push 0 / push 0x84f
00567929  call 0x5531c0                            ; (ECX unit, EDX ".\\PLAYER\\PlrTrade.cpp", line) RET 4
0056792e  mov dl, 0x92                             ; EDX keeps the file string's high bytes
00567932  call 0x53b3d0                            ; (ECX that record, DL, stack id and 0) RET 8
0056793f  call 0x5538d0                            ; (ECX game, EDX 0x566c80, stack unit) RET 4
00567948  call 0x63b2c0                            ; the list object at [unit + 0x60]'s head, RET 4
          while the head is not null:
00567954  call 0x63dfd0 and 0x63dfa0               ; two answers off the same node, RET 4 each
             a null first answer, or one whose +0 is not 4, ends the visit; one whose
             +0x10 is zero also runs FUN_0055f9c0(unit, it)
             then FUN_0063cc70(list, it) (RET 8) and FUN_00628170(it, 1, 1) (RET 0xc)
          the game is read back from [ebp-4] once the loop ends
0056799a  call 0x63c1e0                            ; the list's tail, RET 4: a +0 of 4 gets
                                                   ; FUN_0063cc70 and FUN_00628170 as above
005679c2  call 0x55fcc0                            ; (ECX game, EDX unit) plain RET
005679cb  call 0x566cc0                            ; the same two registers; its answer is EAX
```

Two of those are worth stating because the frontier row leaves them open: the early exit
answers with the player data pointer rather than zero, and `FUN_0053b3d0` is given the id
in the word pushed for it while EDX still holds `0x6e11d8`, so its mode byte arrives as
`0x6e1192`.

Every callee is hooked as a recorder, so a case compares the calls with the registers each
one is given, EAX, ESP after `RET 4`, and EDI, EBX and EBP kept.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5678F0

PLAYER_DATA = 0x6221A0                 # (stack: unit) -> that unit's player data, RET 4
CLIENT_GET = 0x5531C0                  # fastcall (ECX unit, EDX file) + a line, RET 4
SEND = 0x53B3D0                        # fastcall (ECX record, DL mode) + two words, RET 8
BACKUP_SET = 0x5538D0                  # fastcall (ECX game, EDX callback) + a word, RET 4
LIST_HEAD = 0x63B2C0                   # (stack: list object) -> its head, RET 4
VISIT_ONE = 0x63DFD0                   # (stack: node) -> the first answer, RET 4
VISIT_TWO = 0x63DFA0                   # (stack: node) -> the next node, RET 4
ITEM_ZERO = 0x55F9C0                   # fastcall (ECX unit, EDX item), plain RET
CHANGED_ADD = 0x63CC70                 # fastcall (ECX list object) + two words, RET 8
ITEM_FLAG = 0x628170                   # (stack: item, word, word), RET 0xc
LIST_TAIL = 0x63C1E0                   # (stack: list object) -> its tail, RET 4
STRIP = 0x55FCC0                       # fastcall (ECX game, EDX unit), plain RET
REREAD = 0x566CC0                      # the same two registers; its answer is EAX

BACKUP_OFF = 0x5C                      # player data +0x5c: the trade backup record
UNIT_ID_OFF = 0xC                      # the unit word this function sends to the client
UNIT_LIST_OFF = 0x60                   # the unit's list object
OWNER_OFF = 0x10                       # the node word that keeps an item off FUN_0055f9c0
FILE_STRING = 0x6E11D8                 # ".\\PLAYER\\PlrTrade.cpp"
ASSERT_LINE = 0x84F
MODE_BYTE = 0x92
CALLBACK = 0x566C80
NULL_INDEX = -1                        # an answer that is not a node

UNIT_SIZE, DATA_SIZE, NODE_SIZE = 0x200, 0xC0, 0x20
FLOOR_WORD = 0x5A5A_0000         # what a null unit's +0x60 reads: the page mapped at address 0

ANSWER_CLIENT = 0x5100_0000
ANSWER_SEND = 0x5200_0000
ANSWER_BACKUP_SET = 0x5300_0000
ANSWER_ITEM_ZERO = 0x5400_0000
ANSWER_CHANGED_ADD = 0x5500_0000
ANSWER_ITEM_FLAG = 0x5600_0000
ANSWER_STRIP = 0x5700_0000
ANSWER_REREAD = 0x5800_0000

GAME_IN, EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x900, 0x61626364, 0x71727374, 0x81828384, 0x41424344
STACK_ARGS = 1
CALL_LIMIT = 8000

CLAIMS = (
    "backup_check_dropped",            # the [data + 0x5c] test at 0x567903 ignored
    "null_unit_answer_is_zero",        # a null unit's id sent as zero instead of -1
    "id_word_read_elsewhere",          # the list object's word sent as the id
    "assert_line_off_by_one",          # 0x850 instead of 0x84f
    "file_string_ignored",             # EDX left at the value it arrives with
    "send_mode_not_written",           # the mov dl, 0x92 dropped
    "send_id_word_zeroed",             # the pushed id replaced by zero
    "backup_set_dropped",              # FUN_005538d0 not called
    "list_head_null_walks",            # a null head still visited once
    "item_type_test_dropped",          # [it] not compared with 4
    "item_owner_test_dropped",         # [it + 0x10] not compared with zero
    "item_zero_call_dropped",          # FUN_0055f9c0 not called
    "changed_add_words_swapped",       # its two stack words exchanged
    "item_flag_words_two",             # 2 and 2 instead of 1 and 1
    "loop_follows_the_first_answer",   # the next node taken from the first answer
    "game_not_restored_after_loop",    # ESI left as the last visit's first answer
    "tail_handling_dropped",           # FUN_0063c1e0's answer never used
    "tail_type_test_dropped",          # [tail] not compared with 4
    "strip_call_dropped",              # FUN_0055fcc0 not called
    "reread_order_swapped",            # FUN_00566cc0 runs before FUN_0055fcc0
)


class CaseFailure(Exception):
    pass


def address_at(case, index):
    """The block one node index stands for; anything else answers as null."""
    return case["addresses"][index] if 0 <= index < len(case["nodes"]) else 0


def field_address(case, index, field):
    """The block one node's first or next answer points at."""
    target = case["nodes"][index][field] if 0 <= index < len(case["nodes"]) else NULL_INDEX
    return address_at(case, target) if target >= 0 else 0


def field_of(case, address, field):
    """The block one visited node's first or next answer points at."""
    index = index_of(case, address)
    return field_address(case, index, field) if index >= 0 else 0


def index_of(case, address):
    """The node index a block address stands for, or NULL_INDEX."""
    return case["by_address"].get(address, NULL_INDEX)


def model(case, claim=None):
    """The recorded calls and the answer this case must give."""
    log = []

    def note(name, args, answer):
        """One call with its arguments as words; the answer is what the callee left in EAX."""
        value = answer & 0xFFFFFFFF
        log.append((name,) + tuple(word & 0xFFFFFFFF for word in args) + (value,))
        return value

    def add_item(listed, item):
        """The two calls an item gets: onto the changed list, then flagged. The register
        holds the list object once a visit has set it, and the game before any did."""
        words = (ecx_before_add, listed, item) if claim != "changed_add_words_swapped" \
            else (ecx_before_add, item, listed)
        note("changed_add", words, ANSWER_CHANGED_ADD)
        flags = (2, 2) if claim == "item_flag_words_two" else (1, 1)
        note("item_flag", (item,) + flags, ANSWER_ITEM_FLAG)

    unit = case["unit_block"]
    data = note("player_data", (unit,), case["data_block"])       # read back at +0x5c below
    if not case["backup"] or claim == "backup_check_dropped":
        return log, data                                    # no backup: the game answers with it

    identifier = (case["id_word"] & 0xFFFFFFFF) if unit else 0xFFFF_FFFF
    if claim == "null_unit_answer_is_zero" and not unit:
        identifier = 0
    if claim == "id_word_read_elsewhere":
        identifier = case["list"] & 0xFFFFFFFF

    file_string = GAME_IN if claim == "file_string_ignored" else FILE_STRING
    client = note("client_get", (unit, file_string, ASSERT_LINE + (claim == "assert_line_off_by_one")),
                  ANSWER_CLIENT)
    mode = 0xD8 if claim == "send_mode_not_written" else MODE_BYTE
    identifier_word = 0 if claim == "send_id_word_zeroed" else identifier
    note("send", (client, (file_string & 0xFFFFFF00) | mode, 0, identifier_word), ANSWER_SEND)

    if claim != "backup_set_dropped":
        note("backup_set", (case["game"], CALLBACK, unit), ANSWER_BACKUP_SET)

    listed = (case["list"] if unit else FLOOR_WORD) & 0xFFFFFFFF
    ecx_before_add = case["game"]
    head = note("list_head", (listed,), address_at(case, case["list_head"]))
    walked, last_first, address = False, None, head
    while True:
        if not address and not (claim == "list_head_null_walks" and not walked):
            break
        walked = True
        first = note("visit_one", (address,), field_of(case, address, "first"))
        following = note("visit_two", (address,), field_of(case, address, "next"))
        last_first = first
        item = index_of(case, first)
        if item >= 0 and (claim == "item_type_test_dropped" or case["nodes"][item]["word"] & 0xFF == 4):
            owner = case["nodes"][item]["owner"] & 0xFFFFFFFF
            clear = claim == "item_owner_test_dropped" or owner == 0
            if clear and claim != "item_zero_call_dropped":
                note("item_zero", (unit, first), ANSWER_ITEM_ZERO)
            ecx_before_add = listed                    # 0x56797b sets it before the call
            add_item(listed, first)
        address = first if claim == "loop_follows_the_first_answer" else following

    game = (last_first or case["game"]) if claim == "game_not_restored_after_loop" else case["game"]
    if claim != "tail_handling_dropped":
        tail = address_at(case, case["tail"])
        note("list_tail", (listed,), tail)
        if tail:
            word = case["nodes"][index_of(case, tail)]["word"] & 0xFFFFFFFF
            if claim == "tail_type_test_dropped" or word == 4:
                words = (ecx_before_add, listed, tail) if claim != "changed_add_words_swapped" \
                    else (ecx_before_add, tail, listed)
                note("changed_add", words, ANSWER_CHANGED_ADD)
                flags = (2, 2) if claim == "item_flag_words_two" else (1, 1)
                note("item_flag", (tail,) + flags, ANSWER_ITEM_FLAG)

    if claim == "reread_order_swapped":
        note("reread", (game, unit), ANSWER_REREAD)
        return log, note("strip", (game, unit), ANSWER_STRIP)
    if claim != "strip_call_dropped":
        note("strip", (game, unit), ANSWER_STRIP)
    return log, note("reread", (game, unit), ANSWER_REREAD)


class World:
    """One case's blocks and every callee recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.mark = emu.HEAP + 0x10_0000
        self.calls = []
        self.case = None
        machine.mu.mem_map(0, 0x1000)              # a null unit still reads its +0x60
        machine.w32(UNIT_LIST_OFF, FLOOR_WORD)
        machine.hook(PLAYER_DATA, self.on_player_data, 1)
        machine.hook(CLIENT_GET, self.on_client_get, 1)
        machine.hook(SEND, self.on_send, 2)
        machine.hook(BACKUP_SET, self.on_backup_set, 1)
        machine.hook(LIST_HEAD, self.on_list_head, 1)
        machine.hook(VISIT_ONE, self.on_visit_one, 1)
        machine.hook(VISIT_TWO, self.on_visit_two, 1)
        machine.hook(ITEM_ZERO, self.on_item_zero, 0)
        machine.hook(CHANGED_ADD, self.on_changed_add, 2)
        machine.hook(ITEM_FLAG, self.on_item_flag, 3)
        machine.hook(LIST_TAIL, self.on_list_tail, 1)
        machine.hook(STRIP, self.on_strip, 0)
        machine.hook(REREAD, self.on_reread, 0)

    def build(self, case):
        """Lay the case's blocks out where the model can predict them."""
        self.case = case
        machine = self.machine
        machine.brk = self.mark
        data = machine.alloc(DATA_SIZE)
        machine.w32(data + BACKUP_OFF, case["backup"])
        unit = machine.alloc(UNIT_SIZE) if case["unit"] else 0
        if unit:
            machine.w32(unit + UNIT_ID_OFF, case["id_word"])
            machine.w32(unit + UNIT_LIST_OFF, case["list"])
        addresses, by_address = [], {}
        for index, item in enumerate(case["nodes"]):
            block = machine.alloc(NODE_SIZE)
            addresses.append(block)
            by_address[block] = index
            machine.w32(block, item["word"])
            machine.w32(block + OWNER_OFF, item["owner"])
        case["unit_block"], case["data_block"] = unit, data
        case["addresses"], case["by_address"] = addresses, by_address

    def note(self, name, args, answer):
        """Record one call with its arguments and answer as words; the answer is EAX."""
        value = answer & 0xFFFFFFFF
        self.calls.append((name,) + tuple(word & 0xFFFFFFFF for word in args) + (value,))
        return value

    def on_player_data(self, callee):
        """The unit's player data, asked for on the stack: the case's own block, so its
        +0x5c is what this case says it holds."""
        return self.note("player_data", (callee.arg(0),), self.case["data_block"])

    def on_client_get(self, callee):
        """The client record: ECX the unit, EDX the file string and the line below them."""
        return self.note("client_get", (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX),
                                        callee.arg(0)), ANSWER_CLIENT)

    def on_send(self, callee):
        """The send takes the record in ECX, the mode in EDX's low byte and two words."""
        return self.note("send", (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX),
                                  callee.arg(0), callee.arg(1)), ANSWER_SEND)

    def on_backup_set(self, callee):
        """The game and a callback address in registers, the unit below them."""
        return self.note("backup_set", (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX),
                                        callee.arg(0)), ANSWER_BACKUP_SET)

    def on_list_head(self, callee):
        """The list object's head."""
        return self.note("list_head", (callee.arg(0),), address_at(self.case, self.case["list_head"]))

    def on_visit_one(self, callee):
        """The first answer a visited node gives."""
        return self.visit(callee.arg(0), "first")

    def on_visit_two(self, callee):
        """The next node a visited node gives."""
        return self.visit(callee.arg(0), "next")

    def visit(self, address, field):
        """One of the loop's two answers for the node it was handed."""
        index = index_of(self.case, address)
        answer = field_address(self.case, index, field) if index >= 0 else 0
        name = "visit_one" if field == "first" else "visit_two"
        return self.note(name, (address,), answer)

    def on_item_zero(self, callee):
        """A unit and an item, both in registers."""
        return self.note("item_zero", (callee.mu.reg_read(UC_X86_REG_ECX),
                                       callee.mu.reg_read(UC_X86_REG_EDX)), ANSWER_ITEM_ZERO)

    def on_changed_add(self, callee):
        """The list object in ECX and two words below it."""
        return self.note("changed_add", (callee.mu.reg_read(UC_X86_REG_ECX), callee.arg(0), callee.arg(1)),
                         ANSWER_CHANGED_ADD)

    def on_item_flag(self, callee):
        """An item and two words."""
        return self.note("item_flag", (callee.arg(0), callee.arg(1), callee.arg(2)), ANSWER_ITEM_FLAG)

    def on_list_tail(self, callee):
        """The list object's tail."""
        return self.note("list_tail", (callee.arg(0),), address_at(self.case, self.case["tail"]))

    def on_strip(self, callee):
        """The game and the unit."""
        return self.note("strip", (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX)),
                         ANSWER_STRIP)

    def on_reread(self, callee):
        """The same two registers; its answer is the function's."""
        return self.note("reread", (callee.mu.reg_read(UC_X86_REG_ECX), callee.mu.reg_read(UC_X86_REG_EDX)),
                         ANSWER_REREAD)


def describe(case):
    """A line saying which case failed."""
    return (f"backup {case['backup']:#x}, unit {bool(case['unit'])}, head {case['list_head']}, "
            f"{len(case['nodes'])} nodes, tail {case['tail']}")


def node(word, owner=0, first=NULL_INDEX, next_index=NULL_INDEX):
    """One node of the fake list."""
    return {"word": word, "owner": owner, "first": first, "next": next_index}


def make(**overrides):
    """One case over the shared shape."""
    case = {"game": GAME_IN, "unit": 1, "backup": 0x1_0000, "id_word": 0x21, "list": 0x14C0,
            "nodes": [], "list_head": NULL_INDEX, "tail": NULL_INDEX}
    case.update(overrides)
    return case


def fixed_cases():
    """A unit without a backup, each test's two answers and items that qualify."""
    chain = [node(4, 0, first=1, next_index=1), node(4, 0x21, next_index=2), node(3)]
    return [
        ("no trade backup", make(backup=0)),
        ("a null unit with a backup", make(unit=0)),
        ("an item to restore", make(nodes=[node(4, first=1), node(4)], list_head=0)),
        ("the item has an owner", make(nodes=[node(4, 0x21)], list_head=0)),
        ("the first answer is another type", make(nodes=[node(4, first=1), node(3)], list_head=0)),
        ("a chain of nodes", make(nodes=chain, list_head=0)),
        ("the head past the end of the list", make(nodes=chain, list_head=7)),
        ("a null unit and a list", make(unit=0, nodes=[node(4)], list_head=0)),
        ("the list's tail is an item", make(nodes=[node(4)], tail=0)),
        ("the tail is another type", make(nodes=[node(3)], tail=0)),
    ]


def random_cases(rng, count):
    """Random backups, lists and tails."""
    cases = []
    for number in range(count):
        nodes = [node(rng.choice([4, 4, 3, rng.randrange(0x10)]),
                      rng.choice([0, 0, rng.randrange(0x100)])) for _ in range(rng.randrange(0, 4))]
        if len(nodes) == 1 and nodes[0]["first"] == NULL_INDEX:
            nodes.append(node(rng.choice([3, 4]), first=1))     # a second answer to walk to
            nodes[0]["first"], nodes[0]["next"] = 1, 1          # the walk goes on to that second node
            nodes[1]["next"] = NULL_INDEX                       # and stops there, never back at zero
        case = make(backup=rng.choice([0x1_0000, 0, rng.randrange(0x20_0000)]),
                    unit=rng.choice([1, 1, 0]),
                    id_word=rng.choice([0x21, 0, rng.randrange(0x100)]),
                    list=rng.choice([0x14C0, rng.randrange(0x4000)]),
                    nodes=nodes,
                    list_head=rng.choice([NULL_INDEX, rng.randrange(-1, len(nodes) + 2)]),
                    tail=rng.choice([NULL_INDEX, rng.randrange(0, max(len(nodes), 1))]))
        cases.append((f"random {number}", case))
    return cases


def entry_stack():
    """The ESP the callee starts with: its magic return address and one stack word."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + STACK_ARGS)


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent one when a claim is given."""
    world.calls.clear()
    world.build(case)
    entry = entry_stack()
    calls, want_answer = model(case, claim)
    answer = machine.call(ADDR, 0x21, limit=CALL_LIMIT, ecx=case["game"], edx=case["unit_block"],
                          regs={"esi": ESI_IN, "edi": EDI_IN, "ebx": EBX_IN, "ebp": EBP_IN})
    diffs = []
    if world.calls != calls:
        for index, (got, want) in enumerate(zip(world.calls, calls)):
            if got != want:
                diffs.append(f"call {index} {got} wants {want}")
                break
        else:
            diffs.append(f"{len(world.calls)} calls recorded, the model wants {len(calls)}")
    if answer != (want_answer & 0xFFFFFFFF):
        diffs.append(f"the answer was {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != entry + 4 + 4 * STACK_ARGS:
        diffs.append(f"ESP left at {left:#x}, the model wants {entry + 4 + 4 * STACK_ARGS:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in ((UC_X86_REG_ESI, ESI_IN), (UC_X86_REG_EDI, EDI_IN),
                                 (UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register {register:#x} moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))


def main():
    parser = argparse.ArgumentParser(description="the trade restore of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    fixed = fixed_cases()
    cases = fixed + random_cases(random.Random(args.seed), max(0, args.count - len(fixed)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_005678f0 trade_restore")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = f"case {number} {name}: {err}"
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005678f0.{claim} — {found}")
        print("mutants ok")


if __name__ == "__main__":
    main()