# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's inventory release FUN_00557ee0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python item_free_inventory.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00557ee0

    00557ee0  PUSH ESI
    00557ee1  PUSH EDI
    00557ee2  MOV ESI,EDX                    ; the item
    00557ee4  PUSH ESI                       ; as an argument
    00557ee5  MOV EDI,ECX                    ; the game
    00557ee7  CALL 0x00629900                ; does this item have an inventory?
    00557eec  TEST EAX,EAX
    00557eee  JZ 0x00557f02                  ; none: skip to the tail call
    00557ef0  MOV EDX,ESI
    00557ef2  MOV ECX,EDI
    00557ef4  CALL 0x00555ae0                ; free the inventory (game in ECX, item in EDX)
    00557ef9  MOV EAX,dword ptr [ESI + 0x60]
    00557efc  PUSH EAX
    00557efd  CALL 0x0063ac40                ; release whatever that word points at
    00557f02  MOV ECX,EDI
    00557f04  POP EDI
    00557f05  MOV EDX,ESI                    ; read before the pop below restores ESI
    00557f07  POP ESI
    00557f08  JMP 0x00540ee0                 ; a tail call: (ECX game, EDX item)

(`Disasm 00557EE0..00557F80`, 160 bytes, read on 2026-12-21; the function ends at the `JMP`
of 0x557f08 and 0x557f10 starts the next one.) Fastcall ECX a game and EDX an item. What it
does depends on what `FUN_00629900` answers for that item, then ends in a tail call to
`FUN_00540ee0` with the same two registers it was given — `EDX` is reloaded from ESI before
the pop that restores ESI, so the item still goes out in EDX.

Stack conventions read off each callee's own epilogue: `FUN_00629900` takes one stack word
and ends `POP EBP; RET 0x4` (`Disasm 00629900..00629950`, reading `[EBP + 0x8]`, the item,
and never ECX); `FUN_00555ae0` ends `MOV ESP,EBP; POP EBP; RET` at 0x555c6f to 0x555c72, so
it takes registers only; `FUN_0063ac40` reads `[EBP + 0x8]` and ends `RET 0x4` at 0x63ad3f;
`FUN_00540ee0` builds its own frame and ends a bare `RET` at 0x540f27. This function pops
the two registers it saved and lets the tail call land on its caller's return word, so
nothing is left on the stack.

names.tsv:2488 and unnamed-frontier.md:306 name this `item_free_inventory`, with
`FUN_00555ae0` as `d2d_inv_free`; `XrefsTo 00557ee0` puts its one caller at 0x55571a in
`FUN_00555600`, which the disassembly at 0x557f30 also calls over a list of items.

A case lays out a game block and an item block, both pattern-filled, plants the word at
the item's +0x60 that this function hands on, and calls with ECX and EDX. The four callees
are hooked and each records the registers it was entered in and the words behind the return
address. The observables are that ordered log, EAX at the end (whatever the tail callee
answers), ESP there, ECX/EDX, ESI/EDI back at what came in, EBP, EBX, EIP == emu.RET_MAGIC
and every byte of both blocks. `--mutation-check` plants one defect at a time in the model:
`inventory_check_skipped`, `answer_inverted`, `delete_not_called`, `wrong_field_for_delete`,
`tail_arguments_swapped`, `tail_call_skipped`, `saved_registers_left` and
`ret_leaves_a_word`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x557EE0
HAS_INVENTORY = 0x629900           # (ECX the game, one stack word the item); RET 0x4
INV_FREE = 0x555AE0                # (ECX the game, EDX the item); a bare RET
RELEASE = 0x63AC40                 # one stack word; RET 0x4
TAIL_CALL = 0x540EE0               # (ECX the game, EDX the item); a bare RET
ONWARD_WORD_OFF = 0x60             # the item's word handed to FUN_0063ac40
NEIGHBOUR_WORDS = (0x5C, 0x64)     # its neighbours, never read here
BLOCK_SIZE = 0x80

MASK32 = 0xFFFFFFFF
HAS_INVENTORY_ANSWER = 0x10101     # what the first callee answers for one case
INV_FREE_ANSWER = 0xF00DBEEF       # what the second answers
RELEASE_ANSWER = 0xC0FFEE00        # what the third answers
TAIL_ANSWER = 0x5A5A5A5A           # whatever the tail callee answers is EAX at the end
# Registers a caller leaves behind, which this function must give back untouched: it saves
# ESI and EDI itself and never touches EBX or EBP.
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x5157EE0            # not the item's address, so a missing pop shows
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0xBEEFBAAD


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """One game and item, the answer of the inventory test and the word at the item's +0x60.
    """

    def __init__(self, has_inventory=1, onward=0):
        self.has_inventory = has_inventory & MASK32
        self.onward = onward & MASK32

    def __repr__(self):
        return f"inventory={self.has_inventory:#x}, [item+0x60]={self.onward:#x}"


class Rig:
    """One emulator with the four callees hooked; each records its registers and words."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = ()
        self.answer = HAS_INVENTORY_ANSWER
        # None of the four leaves a word for its caller to clean: RET 0x4 and bare RET each
        # consume their own argument.
        self.machine.hook(HAS_INVENTORY, lambda current: self.on_call(current, "inventory", 1), 1)
        self.machine.hook(INV_FREE, lambda current: self.on_call(current, "inv_free", 0), 0)
        self.machine.hook(RELEASE, lambda current: self.on_call(current, "release", 1), 1)
        self.machine.hook(TAIL_CALL, lambda current: self.on_call(current, "tail", 0), 0)

    def on_call(self, machine, name, words):
        """Record which callee ran, the registers it was entered in and its stack words."""
        read = machine.mu.reg_read
        taken = tuple(machine.r32(read(UC_X86_REG_ESP) + 4 + 4 * index) for index in range(words))
        self.calls += ((name, read(UC_X86_REG_ECX), read(UC_X86_REG_EDX), taken),)
        return {1: HAS_INVENTORY_ANSWER, "inv_free": INV_FREE_ANSWER,
                "release": RELEASE_ANSWER}.get(name, self.answer if name == "inventory"
                                               else TAIL_ANSWER)

    def run(self, case):
        """Lay out the two blocks and call FUN_00557ee0 with them."""
        machine = self.machine
        game = machine.alloc(BLOCK_SIZE + 16)
        item = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(game, bytes(fill(BLOCK_SIZE, 0x2A)))
        filled = bytearray(fill(BLOCK_SIZE, 0x5B))
        filled[ONWARD_WORD_OFF:ONWARD_WORD_OFF + 4] = case.onward.to_bytes(4, "little")
        for neighbour in NEIGHBOUR_WORDS:
            filled[neighbour:neighbour + 4] = \
                ((case.onward + neighbour) & MASK32).to_bytes(4, "little")
        machine.mu.mem_write(item, bytes(filled))
        game_before = bytes(machine.read(game, BLOCK_SIZE))      # the planted images, before the call
        item_before = bytes(machine.read(item, BLOCK_SIZE))

        self.calls = ()
        self.answer = case.has_inventory
        returned = machine.call(FUNC, ecx=game, edx=item, limit=1000,
                                regs={"ebx": INCOMING_EBX, "esi": INCOMING_ESI,
                                      "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "game": game,
            "item": item,
            "calls": self.calls,
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "game_after": bytes(machine.read(game, BLOCK_SIZE)),
            "item_after": bytes(machine.read(item, BLOCK_SIZE)),
            "game_before": game_before,
            "item_before": item_before,
        }


def model(case, got, mutation=None):
    """What it does: ask about the item's inventory, free that inventory and release the
    word at +0x60 when there is one, then tail-call onward with the game and the item. ESI
    and EDI come back as they went in and nothing is written."""
    tested = 0 if mutation == "answer_inverted" else case.has_inventory
    # inventory_check_skipped makes a port act as though every item had an inventory.
    with_inventory = bool(tested) or mutation == "inventory_check_skipped"

    calls = (("inventory", got["game"], got["item"], (got["item"],)),)
    if with_inventory:
        calls += (("inv_free", got["game"], got["item"], ()),)
        if mutation != "delete_not_called":                  # the word at +0x60 released
            onward = case.onward
            if mutation == "wrong_field_for_delete":         # a neighbour of it
                onward = (onward + NEIGHBOUR_WORDS[0]) & MASK32
            calls += (("release", got["game"], got["item"], (onward,)),)
    if mutation != "tail_call_skipped":                      # a port that just returns
        tail = (got["item"], got["game"], ()) \
            if mutation == "tail_arguments_swapped" else (got["game"], got["item"], ())
        calls += (("tail",) + tail,)

    left = mutation == "saved_registers_left"                # ESI and EDI not put back
    return {
        "calls": tuple(calls),
        "eax": 0 if mutation == "tail_call_skipped" else TAIL_ANSWER,
        "ecx": got["game"],
        "edx": got["item"],
        "ebx": INCOMING_EBX,
        "esi": (got["item"] if left else INCOMING_ESI),
        "edi": (got["game"] if left else INCOMING_EDI),
        "ebp": INCOMING_EBP,
        "esp": SP_TOP + (4 if mutation == "ret_leaves_a_word" else 0),
        "eip": emu.RET_MAGIC,
        "game_after": got["game_before"],
        "item_after": got["item_before"],
    }


SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts

MUTATIONS = (
    "inventory_check_skipped", "answer_inverted", "delete_not_called", "wrong_field_for_delete",
    "tail_arguments_swapped", "tail_call_skipped", "saved_registers_left", "ret_leaves_a_word",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip",
        "game_after", "item_after")


def fixed_cases():
    """An item with an inventory and one without, the word handed on being different from
    its neighbours either way."""
    return (
        Case(1, 0x1234),
        Case(0, 0x1234),
        Case(HAS_INVENTORY_ANSWER, 0),                       # an answer that is not one
        Case(1, MASK32),                                     # a word read as negative
        Case(2, 0x80000000),
    )


def random_case(rng):
    onward = rng.getrandbits(32) | 0x100
    return Case(rng.choice((0, 1, 2, MASK32, rng.getrandbits(32))), onward)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} item_free_inventory")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()