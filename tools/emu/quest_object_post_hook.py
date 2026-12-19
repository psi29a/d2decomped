# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00545c90 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python quest_object_post_hook.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00545c90

`FUN_00545c90` (`0x545c90..0x545cc7`, 56 bytes) is the object post-hook the
preset spawner `FUN_00555910` reaches from its type-2 arm, recorded in
preset-specials.md section 1.3:

    PUSH EBP
    MOV EBP,ESP
    TEST EDX,EDX                  ; the preset word pointer
    JZ   exit
    MOV EAX,[EDX]                 ; the preset's type word
    CMP EAX,0x2                   ; type 2 is an object
    JNZ  exit
    MOV EAX,[EDX + 0x4]           ; the object id
    SUB EAX,0x1cb
    JZ   hook_1cb
    SUB EAX,0x2
    JZ   hook_1cd
    SUB EAX,0x52
    JNZ  exit
    hook_21f: POP EBP; JMP FUN_00587950
    hook_1cd: POP EBP; JMP FUN_0058ae10
    hook_1cb: POP EBP; JMP FUN_0058ad80
    exit:   POP EBP; RET 0x4

The three `POP EBP` then `JMP` tails are tail calls: the helper runs on the
spawner's frame and its own `RET 4` pops the argument the spawner pushed, so the
post-hook passes that argument on untouched. `FUN_0058ad80` and `FUN_0058ae10`
both ask `FUN_00543640` for the record of kind 0x21 and `FUN_00587950` asks for
kind 0x1f, which is the act 5 quest table's split (quests-act5.md).

The oracle hooks the three helpers, so the selected target is observed rather
than run. Observables of a case: the helper each case reaches, the EAX the entry
leaves, ESP across the call, and the preset block and the stack window around
it. The exit path's EAX is the type word when the type gate fails and the SUB
chain's last remainder when the id matches nothing. The stock body is checked
byte for byte first. `--mutation-check` plants one defect at a time in the
model.

`d2d` has no counterpart of this function (not compared): d2d spawns preset
objects through its own object table.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x545C90
NAME = "quest_object_post_hook"
HOOK_1CB = 0x58AD80               # object id 0x1cb: the record of kind 0x21
HOOK_1CD = 0x58AE10               # object id 0x1cd: the record of kind 0x21
HOOK_21F = 0x587950               # object id 0x21f: the record of kind 0x1f
TYPE_OBJECT = 0x2                 # the preset type word that marks an object
ID_BASE = 0x1CB                   # the first id the post-hook knows
STEP_1CD = 0x2                    # 0x1cb + 2 = 0x1cd
STEP_21F = 0x52                   # 0x1cd + 0x52 = 0x21f
HOOK_ANSWER = 0x77                # what a hooked helper returns
BLOCK = 0x10                      # the preset block's size
CALL_LIMIT = 200
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
RET_AT = SP_INIT - 4              # emu.call writes RET_MAGIC at ESP
AFTER_RET = RET_AT + 8            # the helper's RET 1 pops the argument the
                                  # spawner pushed, and the entry's own RET 4
                                  # pops the return address
BELOW = 0x8                       # bytes of stack watched below RET_AT
FRAME = BELOW + 0x14              # the window: the argument word and the words
                                  # the spawner's frame holds above it
STOCK = ((FUNC, "558bec85d2742d8b0283f80275268b42042d"
                 "cb010000741683e802740b83e85275125de9"
                 "981c04005de9525104005de9bc5004005dc2"
                 "0400", "body"),)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    for address, text, _ in STOCK:
        want = bytes.fromhex(text)
        if len(want) != 56:
            raise SystemExit(f"STOCK for FUN_{address:08x} is {len(want)} bytes")
        got = bytes(machine.read(address, len(want)))
        if got != want:
            raise SystemExit(f"FUN_{address:08x} does not carry the {len(want)} body "
                             f"the oracle rebuilds: {got.hex()}")


def leftover(object_id):
    """What the entry's SUB chain leaves in EAX when no id matches."""
    value = (object_id - ID_BASE) & 0xFFFFFFFF
    if value == STEP_1CD:
        return (value - STEP_1CD) & 0xFFFFFFFF
    if value - STEP_1CD == STEP_21F:
        return 0
    return (value - STEP_1CD - STEP_21F) & 0xFFFFFFFF


SWAPS = {"hook_1cb_is_1cd": (HOOK_1CB, HOOK_1CD),
         "hook_1cd_is_21f": (HOOK_1CD, HOOK_21F),
         "hook_21f_is_1cb": (HOOK_21F, HOOK_1CB)}


def target_for(object_id, mutation=None):
    """The helper a preset word's object id reaches, or None for the exit."""
    if mutation == "id_gate_is_type":
        object_id = TYPE_OBJECT
    target = None
    if object_id == ID_BASE:
        target = HOOK_1CB
    elif object_id == ID_BASE + STEP_1CD:
        target = HOOK_1CD
    elif object_id == ID_BASE + STEP_1CD + STEP_21F:
        target = HOOK_21F
    if mutation in SWAPS and target is not None:
        first, second = SWAPS[mutation]
        if target == first:
            target = second
    if mutation == "no_helper_ever":
        target = None
    return target


class Rig:
    """One emulator; each case builds a preset block and calls FUN_00545c90."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.block = self.machine.alloc(BLOCK)
        self.calls = []
        self.stub_of = {}
        for address in (HOOK_1CB, HOOK_1CD, HOOK_21F):
            before = dict(self.machine.slots)
            self.machine.hook(address, self.on_hook, 1)
            fresh = [a for a in self.machine.slots if a not in before]
            self.stub_of[fresh[0]] = address

    def on_hook(self, machine):
        """Record which helper was reached, then answer.

        The hook replaces the helper's body with a jump to a stub, so EIP is the
        stub's address; the rig maps it back to the helper it stands in for.
        """
        self.calls.append(self.stub_of[machine.mu.reg_read(UC_X86_REG_EIP)])
        return HOOK_ANSWER

    def run(self, case):
        """(seed, type_word, object_id): set the block up and call the entry."""
        (seed, type_word, object_id) = case
        machine = self.machine
        machine.w32(self.block, type_word)
        machine.w32(self.block + 4, object_id)
        machine.mu.mem_write(self.block + 8, pattern(BLOCK - 8, seed))
        self.calls.clear()
        machine.mu.mem_write(RET_AT - BELOW, pattern(FRAME, seed ^ 0x5A))
        machine.call(FUNC, ecx=self.block, edx=self.block, limit=CALL_LIMIT)
        return {
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "calls": list(self.calls),
            "block": bytes(machine.read(self.block, BLOCK)),
            "frame": bytes(machine.read(RET_AT - BELOW, FRAME)),
        }


def model(rig, case, mutation=None):
    """What FUN_00545c90 should leave behind, from the disassembly and the case."""
    (seed, type_word, object_id) = case
    if mutation == "type_gate_is_ignored":
        type_word = TYPE_OBJECT
    reached = target_for(object_id, mutation) if type_word == TYPE_OBJECT else None
    # A helper that answers leaves its answer in EAX; the exit path leaves the
    # object id the entry's last SUB chain produced, which is 0 whenever the id
    # matched nothing.
    if reached:
        eax = 0 if mutation == "answer_is_zero" else HOOK_ANSWER
    elif type_word != TYPE_OBJECT:
        eax = type_word & 0xFFFFFFFF       # the type gate fails before the id is read
    elif mutation == "exit_answers_id":
        eax = object_id & 0xFFFFFFFF       # the id the entry read, not the remainder
    else:
        eax = leftover(object_id)          # the SUB chain's last remainder
    return {
        "eax": eax,
        "ebx": 0,
        "ebp": 0,
        "esi": 0,
        "edi": 0,
        "esp": AFTER_RET,
        "eip": emu.RET_MAGIC,
        "calls": [] if reached is None else [reached],
        "block": dword(type_word) + dword(object_id) + pattern(BLOCK - 8, seed),
        "frame": frame(rig, seed, type_word, object_id),
    }


def frame(rig, seed, type_word, object_id):
    """The stack window the entry leaves behind.

    The window starts BELOW bytes below the slot that holds the CALL's return
    address.  The entry takes its argument from EDX, which the caller stages in
    ECX, and pushes nothing of its own on the paths that reach a helper: the
    three `POP EBP` tails leave the frame where the spawner built it.  The
    argument word sits at RET_AT and the entry leaves it where it found it.
    """
    block = bytearray(pattern(FRAME, seed ^ 0x5A))
    block[BELOW - 4:BELOW] = bytes(4)                            # PUSH EBP, then POP EBP
    block[BELOW:BELOW + 4] = dword(emu.RET_MAGIC)                # the return address
    return bytes(block)


def fixed_cases():
    """(seed, type word, object id): each helper arm and the two gates."""
    return [(0x11, TYPE_OBJECT, ID_BASE), (0x22, TYPE_OBJECT, ID_BASE + STEP_1CD),
            (0x33, TYPE_OBJECT, ID_BASE + STEP_1CD + STEP_21F),
            (0x44, TYPE_OBJECT, ID_BASE + 1), (0x55, TYPE_OBJECT, 0),
            (0x66, 1, ID_BASE), (0x77, 0, ID_BASE), (0x88, 3, ID_BASE + STEP_1CD)]


def random_case(rng):
    """A type word and an object id that move, including the ids near the arms."""
    return (rng.getrandbits(8),
            rng.choice([TYPE_OBJECT, 0, 1, 3, rng.getrandbits(32)]),
            rng.choice([ID_BASE, ID_BASE + STEP_1CD, ID_BASE + STEP_1CD + STEP_21F,
                        ID_BASE - 1, ID_BASE + 1, rng.getrandbits(32)]))


def describe(key, got, want):
    if key in ("block", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"calls[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        want = model(rig, case, mutation)
        got = rig.run(case)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


OBSERVABLES = ("eax", "ebx", "ebp", "esi", "edi", "esp", "calls",
               "block", "frame")

MUTATIONS = ("type_gate_is_ignored", "id_gate_is_type", "hook_1cb_is_1cd",
             "hook_1cd_is_21f", "hook_21f_is_1cb", "no_helper_ever",
             "answer_is_zero", "exit_answers_id")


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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()