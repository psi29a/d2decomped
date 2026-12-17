# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's party member lookup, FUN_005402d0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u party_sub_has_unit_guid.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 005402d0

EAX a `D2UnitPartyControlSub` (party.md:11), ECX a unit GUID. The member list
sits at the sub's +4 and each node keeps its `nUnitGUID` at +0 with its `pNext`
at +4. The body walks that list looking for the GUID and answers 1 for a member,
0 when the list runs out; a null sub takes the internal-error path of
runtime-support.md: `assert_caller_address` (FUN_00408090) with the source line
0xe5 pushed, `FUN_00408a60` with the text at DAT_006cc837 and that address, then
`FUN_00681e09` with -1.

The oracle hooks the three runtime helpers as recorders — the exit one raising —
scripts the sub and a chain of member nodes, and checks the event list, the
answer or the exit value, the sub and node blocks byte for byte, the preserved
EBX/ESI/EDI/EBP/ECX, `ESP` after the plain `RET` and the stop at RET_MAGIC.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5402D0
CALLER_ADDRESS = 0x408090               # assert_caller_address: its caller's return address
REPORT = 0x408A60                       # the internal-error report, inert here
EXIT = 0x681E09                         # the exit, raises in the oracle
LINE = 0xE5                             # the source line pushed for the reader of the asm
REPORT_TEXT = 0x6CC837                  # DAT_006cc837, its text an open question
CALLER_RETURN = 0x5402DE                # what the real callee hands back
SUB_LIST_OFF = 0x4                      # the sub's member list head
NODE_GUID_OFF, NODE_NEXT_OFF = 0x0, 0x4
NODE_SIZE = 8                           # a member node: nUnitGUID, pNext
SUB_SIZE = 8                            # the sub words the oracle scripts
FILL = 0x5A                             # the sentinel byte the blocks start as
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x8182, 0x9192, 0x41424344
CALL_LIMIT = 400


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """FUN_00681e09 ended the run: the value it was called with."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Case:
    """One call: whether the sub is there, the GUID asked for and the member GUIDs."""

    def __init__(self, has_sub, guid, members):
        self.has_sub = has_sub
        self.guid = guid
        self.members = members
        self.sub = 0
        self.nodes = []
        self.nexts = []
        self.sub_image = b""
        self.node_images = []


class World:
    """The rig: the three runtime helpers as recorders, the exit raising."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(CALLER_ADDRESS, self._caller_address, 0)
        machine.hook(REPORT, self._report, 2)
        machine.hook(EXIT, self._exit, 1)

    def _caller_address(self, machine):
        self.events.append(("line", machine.arg(0) & 0xFFFFFFFF))
        return CALLER_RETURN

    def _report(self, machine):
        self.events.append(("report", machine.arg(0) & 0xFFFFFFFF, machine.arg(1) & 0xFFFFFFFF))
        return 0

    def _exit(self, machine):
        code = machine.arg(0) & 0xFFFFFFFF
        self.events.append(("exit", code))
        raise Fatal(code)


def entry_stack():
    """The ESP machine.call starts FUN_005402d0 at: the return word, no stack arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def model(case, claim=None):
    """(events, the answer or the exit value, halted) from the case alone."""
    if not case.has_sub:
        if claim == "null_sub_returns_zero":
            return [], 0, False
        line = 0xE6 if claim == "line_constant_wrong" else LINE
        text = 0x6CC838 if claim == "report_text_wrong" else REPORT_TEXT
        returned = 0 if claim == "caller_return_ignored" else CALLER_RETURN
        code = 0 if claim == "exit_value_wrong" else 0xFFFFFFFF
        return [("line", line), ("report", text, returned), ("exit", code)], code, True
    values = case.members
    if claim == "search_from_the_second":
        values = values[1:]
    elif claim == "guid_offset_wrong":
        values = case.nexts
    for index, value in enumerate(values):
        if value == case.guid:
            if claim == "match_returns_the_node":
                return [], case.nodes[index], False
            return [], 1, False
        if claim in ("first_member_only", "next_offset_wrong"):
            break
    if claim == "empty_list_returns_one" and not case.members:
        return [], 1, False
    if claim == "no_match_returns_one":
        return [], 1, False
    return [], 0, False


CLAIMS = (
    "null_sub_returns_zero",
    "line_constant_wrong",
    "report_text_wrong",
    "caller_return_ignored",
    "exit_value_wrong",
    "first_member_only",
    "search_from_the_second",
    "guid_offset_wrong",
    "next_offset_wrong",
    "match_returns_the_node",
    "no_match_returns_one",
    "empty_list_returns_one",
)


def fixed_cases():
    """(name, Case): a hit at the head and deeper, a miss, an empty list, a null sub."""
    return [
        ("hit_at_the_head", Case(True, 0x1111, [0x1111, 0x2222, 0x3333])),
        ("hit_deeper", Case(True, 0x3333, [0x1111, 0x2222, 0x3333])),
        ("miss", Case(True, 0x4444, [0x1111, 0x2222])),
        ("empty_list", Case(True, 0x1111, [])),
        ("null_sub", Case(False, 0x1111, [])),
        ("single_member_miss", Case(True, 0x9999, [0x1111])),
        ("two_members_hit_last", Case(True, 0x2222, [0x1111, 0x2222])),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        members = [rng.randrange(1 << 32) for _ in range(rng.randrange(0, 7))]
        guid = rng.choice(members) if members and rng.randrange(2) else rng.randrange(1 << 32)
        cases.append(("random", Case(rng.randrange(6) != 0, guid, members)))
    return cases


def describe(case):
    return (f"sub={'yes' if case.has_sub else 'no'} guid={case.guid:#x} "
            f"members={[hex(v) for v in case.members]}")


def write_case(world, case):
    """Script the sub and its node chain, and keep both blocks' bytes."""
    machine = world.machine
    case.nodes = []
    case.nexts = []
    head = 0
    for guid in reversed(case.members):
        node = machine.alloc(NODE_SIZE, zero=False)
        machine.mu.mem_write(node, bytes([FILL]) * NODE_SIZE)
        machine.w32(node + NODE_GUID_OFF, guid)
        machine.w32(node + NODE_NEXT_OFF, head)
        case.nodes.append(node)
        head = node
    for node in case.nodes:
        case.nexts.append(machine.r32(node + NODE_NEXT_OFF))
    case.sub = machine.alloc(SUB_SIZE, zero=False) if case.has_sub else 0
    if case.sub:
        machine.mu.mem_write(case.sub, bytes([FILL]) * SUB_SIZE)
        machine.w32(case.sub + SUB_LIST_OFF, head)
    case.sub_image = machine.read(case.sub, SUB_SIZE) if case.sub else b""
    case.node_images = [machine.read(node, NODE_SIZE) for node in case.nodes]


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    write_case(world, case)
    world.events = []
    sp = entry_stack()
    want_events, want_answer, want_halt = model(case, claim)
    halted, answer = False, 0
    try:
        answer = machine.call(ADDR, ecx=case.guid, limit=CALL_LIMIT,
                              regs={"eax": case.sub, "ebx": EBX_IN, "esi": ESI_IN,
                                    "edi": EDI_IN, "ebp": EBP_IN})
    except Fatal as err:
        halted, answer = True, err.code
    got = list(world.events)
    if got != want_events:
        raise CaseFailure(f"{describe(case)}: the helpers saw {got}, the model wants {want_events}")
    if halted != want_halt:
        raise CaseFailure(f"{describe(case)}: {'halted' if halted else 'returned'} "
                          f"0x{answer:#x}, the model wants a "
                          f"{'halt' if want_halt else 'return'}")
    if want_halt and answer != want_answer:
        raise CaseFailure(f"{describe(case)}: the exit took {answer:#x}, the model wants "
                          f"{want_answer:#x}")
    if not want_halt and answer != want_answer:
        raise CaseFailure(f"{describe(case)}: the call returned {answer:#x}, the model wants "
                          f"{want_answer:#x}")
    if case.sub and machine.read(case.sub, SUB_SIZE) != case.sub_image:
        raise CaseFailure(f"{describe(case)}: the sub block moved")
    for node, image in zip(case.nodes, case.node_images, strict=True):
        if machine.read(node, NODE_SIZE) != image:
            raise CaseFailure(f"{describe(case)}: a member node moved")
    if not want_halt:
        left = machine.mu.reg_read(UC_X86_REG_ESP)
        if left != sp + 4:
            raise CaseFailure(f"{describe(case)}: ESP left at {left:#x}, the model wants {sp + 4:#x}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"{describe(case)}: the run stopped at "
                              f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN),
                           (UC_X86_REG_EDI, EDI_IN), (UC_X86_REG_EBP, EBP_IN),
                           (UC_X86_REG_ECX, case.guid)):
        if machine.mu.reg_read(register) != want:
            raise CaseFailure(f"{describe(case)}: register {register:#x} moved")
    return 0


def main():
    parser = argparse.ArgumentParser(description="the party member lookup of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_005402d0 party_sub_has_unit_guid")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_005402d0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()