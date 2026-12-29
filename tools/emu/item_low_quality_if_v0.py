# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's version branch FUN_005C2FB0 (item_low_quality_if_v0),
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python item_low_quality_if_v0.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005C2FB0

    005c2fb0  PUSH ESI / PUSH EDI
    005c2fb2  MOV ESI,ECX                   ; the item
    005c2fb4  PUSH ESI                      ; its one stack word for the getter
    005c2fb5  MOV EDI,EDX
    005c2fb7  CALL 0x0062a670               ; item data +0x30 (the version), a word in AX
    005c2fbc  CMP AX,0x1
    005c2fc0  MOV EDX,EDI                   ; EDX passes through on both paths
    005c2fc2  POP EDI / POP ESI
    005c2fc6  JC 0x005c2fcd -> JMP 0x005c2af0     ; the version is 0
    005c2fc8  JMP   0x005c2d40                     ; any other version

(`Disasm 005C2FB0..005C2FE0`, 33 bytes.) `CMP AX,1` takes the carry when the
version is unsigned below 1, so only a zero version reaches
`FUN_005c2af0` (drops.md:856's "Low (case 1)"), and every other answer reaches
`FUN_005c2d40`; both are tail jumps, each entered with ECX the item and EDX the
value this function was given, and each ends in a plain `RET`
(`Disasm 005C2AF0..005C2D40` and `005C2D40..005C2FB0`: one bare `RET` per body),
so this function returns the target's answer. Only a zero version, and no other
value, reaches the first: names.tsv and unnamed-frontier.md say "FUN_005c2af0,
then FUN_005c2d40", which one run of these two jumps does not do.

Its one call site is `FUN_00557450` at 0x557597 (`XrefsTo 005c2fb0`,
2026-12-21), which passes `[EDI]` as the item and EBX as EDX and then tests this
call's answer for zero (`Disasm 00557580..005575B0`).

A case picks an item block, a version answer for `FUN_0062a670` and an answer for
whichever target runs. The observables are the ordered events every hook saw —
the getter's stack word, then the target's address with ECX and EDX — EAX at the
final `RET`, ECX, EDX, ESI, EDI, EBX and EBP there, ESP and EIP == emu.RET_MAGIC.

`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.  d2d names it `item_low_quality_if_v0` (drops.md:856).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5C2FB0
DATA30 = 0x62A670                   # item data word +0x30, one stack word, returns a word in AX
LOW_TARGET = 0x5C2AF0               # drops.md:856's low-quality rules
OTHER_TARGET = 0x5C2D40             # the version-100-and-up rules
ITEMS = 6                                      # item blocks the harness hands out
CALL_LIMIT = 10_000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000    # where emu.Emu.call starts


class Rig:
    """One emulator; three entry hooks over the getter and the two targets."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.items = [self.machine.alloc(0x60) for _ in range(ITEMS)]
        self.events = []
        self.version = 0
        self.answers = {LOW_TARGET: 0, OTHER_TARGET: 0}
        for address in (DATA30, LOW_TARGET, OTHER_TARGET):
            self.machine.mu.hook_add(UC_HOOK_CODE, self.stub, begin=address, end=address)

    def stub(self, machine, address, _size, _user):
        """Answer one hooked callee where it was called: the return address is at
        [ESP], EAX carries the answer and ESP takes the frame its own RET pops."""
        read = machine.reg_read
        stack = read(UC_X86_REG_ESP)
        returned_to = self.machine.r32(stack)
        if address == DATA30:
            self.events.append(("data30", self.machine.r32(stack + 4)))    # the pushed item
            value, cleanup = self.version & 0xFFFF, 4                      # its own RET 4
        else:
            self.events.append(("target", address, read(UC_X86_REG_ECX), read(UC_X86_REG_EDX)))
            value, cleanup = self.answers[address], 0                      # a plain RET
        machine.reg_write(UC_X86_REG_EAX, value & 0xFFFFFFFF)
        machine.reg_write(UC_X86_REG_ESP, stack + 4 + cleanup)
        machine.reg_write(UC_X86_REG_EIP, returned_to)

    def run(self, item_index, version, answers):
        """Call FUN_005C2FB0 with the chosen item and EDX value and report what ran
        and what came back."""
        self.version = version
        self.answers = {LOW_TARGET: answers[0], OTHER_TARGET: answers[1]}
        self.events.clear()
        item = self.items[item_index]
        returned = self.machine.call(FUNC, ecx=item, regs={"edx": answers[2]}, limit=CALL_LIMIT)
        read = self.machine.mu.reg_read
        return {
            "events": tuple(self.events),
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebx": read(UC_X86_REG_EBX),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """A zero version, the one that does not carry (1) and two above it, so a
    misread compare shows; each with an item block and an EDX value of its own."""
    return [
        (0, 0, 0, 7, 0x1111),
        (1, 1, 3, 9, 0x2222),            # the version that does not carry
        (2, 2, 5, 4, 0x3333),
        (3, 3, 8, 6, 0xDEADBEEF),
        (4, 1, 0, 0, 0),                 # a zero EDX against a version of 1
        (5, 2, 2, 9, 0x10000),           # a nonzero version whose low word is 0
    ]


def random_case(rng):
    return (rng.randrange(ITEMS), rng.getrandbits(16), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32))


def model(items, case, mutation=None):
    """What FUN_005C2FB0 should do, from the disassembly only."""
    item_index, version, low_answer, other_answer, edx_value = case
    item = items[item_index]
    calls = [("data30", item)]
    zero_version = (version & 0xFFFF) == 0 if mutation != "carry_below_two" else (version & 0xFFFF) < 2

    target = LOW_TARGET if zero_version else OTHER_TARGET
    if mutation == "branch_swapped":
        target = OTHER_TARGET if target == LOW_TARGET else LOW_TARGET
    elif mutation == "branch_on_edx":                  # EDX deciding instead of the version
        target = LOW_TARGET if (edx_value & 0xFFFF) < 1 else OTHER_TARGET
    events = calls + [("target", target, item if mutation != "item_not_forwarded" else 0, edx_value)]
    if mutation == "runs_both_targets":               # what names.tsv's row reads like
        other = OTHER_TARGET if target == LOW_TARGET else LOW_TARGET
        events += [("target", other, item, edx_value)]

    answer = 1 if mutation == "answer_hardcoded" else (low_answer if target == LOW_TARGET else other_answer)
    return {
        "events": tuple(events),
        "eax": answer,
        "ecx": 0 if mutation == "ecx_cleared_at_return" else item,
        "edx": 0 if mutation == "edx_cleared_at_return" else edx_value,
        # the pops put back what this function was given: ESI and EDI enter cleared here
        "esi": item if mutation == "esi_kept_the_item" else 0,
        "edi": edx_value if mutation == "edi_kept_the_value" else 0,
        "ebx": 0,
        "ebp": 0,
        "esp": SP_TOP - (4 if mutation == "esp_off_by_four" else 0),
    }


MUTATIONS = (
    "branch_swapped", "carry_below_two", "branch_on_edx", "runs_both_targets",
    "item_not_forwarded", "answer_hardcoded", "edx_cleared_at_return",
    "esi_kept_the_item", "edi_kept_the_value", "esp_off_by_four",
)

KEYS = ("events", "eax", "ecx", "edx", "esi", "edi", "ebx", "ebp", "esp")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case[0], case[1], case[2:])
        want = model(rig.items, case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()