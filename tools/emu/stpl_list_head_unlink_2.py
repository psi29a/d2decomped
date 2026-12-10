# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0060f190 list head unlink of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_list_head_unlink_2.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060f190

`FUN_0060f190` (60 bytes, 0x60f190..0x60f1cb) is thiscall with one register
argument and no stack word, and it leaves with a bare `RET`. It runs one
callee, `FUN_0060ecb0`, the second unlink-all instantiation
chat-ignorelist.md line 293 describes,
and then repeats that callee's last unlink step on the header's own pair at
`+0x4`: the head is the pair's first word, the pair's second word picks the
address the head is written to, and the head node's `+0x4` takes that second
word before the pair is cleared. The 60 bytes are `FUN_0060ec40`
(`stpl_list_head_unlink`) with that one `CALL` targeting `0x60ecb0`.

    0060f190  PUSH ESI
    0060f191  MOV ESI,ECX                  ; the header
    0060f193  CALL 0x0060ecb0              ; the second unlink-all
    0060f198  LEA EAX,[ESI + 0x4]          ; the header's pair
    0060f19b  MOV ESI,[EAX]                ; the head
    0060f19d  TEST ESI,ESI
    0060f19f  JZ 0x0060f1ca                ; an empty pair
    0060f1a1  MOV EDX,[EAX + 0x4]          ; the pair's second word
    0060f1a4  TEST EDX,EDX
    0060f1a6  JGE 0x0060f1ac               ; signed-positive: an offset
    0060f1a8  NOT EDX                      ; negative: the complement
    0060f1aa  JMP 0x0060f1b3
    0060f1ac  MOV ECX,EAX
    0060f1ae  SUB ECX,[ESI + 0x4]          ; the pair less the head's link
    0060f1b1  ADD EDX,ECX
    0060f1b3  MOV dword ptr [EDX],ESI      ; the head at that address
    0060f1b5  MOV ECX,[EAX]                ; the head again
    0060f1b7  MOV EDX,[EAX + 0x4]
    0060f1ba  MOV dword ptr [ECX + 0x4],EDX
    0060f1bd  MOV dword ptr [EAX],0x0
    0060f1c3  MOV dword ptr [EAX + 0x4],0x0
    0060f1ca  POP ESI
    0060f1cb  RET

`XrefsTo 0x60f190` on 2026-12-10 lists one reference, the `CALL` at `0x6ca356`
inside the synthetic `Unwind@006ca350` entry, which is not a caller. The helper
is replaced, so a run claims the header it was entered with. `EAX` on the way
out holds the header's pair, the `LEA` at 0x60f198 runs after the call. The
observables are that call, the seven registers, `ESP`, the 0x20 bytes below and
at the entry `ESP`, the header, both head nodes, the two addresses the body can
write to and a guard buffer. `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x60F190
NAME = "stpl_list_head_unlink_2"
HELPER = 0x0060ECB0                      # the second unlink-all
CALL_RETURN = 0x0060F198                  # the word the CALL pushes
OBJECT = emu.HEAP + 0x50000               # the header ECX names
OBJECT_TWO = emu.HEAP + 0x51000           # the second header
NODE = emu.HEAP + 0x60000                 # the head the fixed cases use
NODE_TWO = emu.HEAP + 0x61000             # the second head
NODE_LINK = NODE + 0x10                   # the dword the head's +0x4 holds
TARGET_ONE = emu.HEAP + 0x70000           # where the positive branch can land
TARGET_TWO = emu.HEAP + 0x71000           # where the negative branch can land
BLOCK = 0x40
GUARD = emu.HEAP + 0x80000                # a buffer the entry must not touch
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("56"                # PUSH ESI
                      "8bf1"              # MOV ESI,ECX
                      "e818fbffff"        # CALL FUN_0060ecb0
                      "8d4604"            # LEA EAX,[ESI+0x4]
                      "8b30"              # MOV ESI,[EAX]
                      "85f6"              # TEST ESI,ESI
                      "7429"              # JZ 0x0060f1ca
                      "8b5004"            # MOV EDX,[EAX+0x4]
                      "85d2"              # TEST EDX,EDX
                      "7d04"              # JGE 0x0060f1ac
                      "f7d2"              # NOT EDX
                      "eb07"              # JMP 0x0060f1b3
                      "8bc8"              # MOV ECX,EAX
                      "2b4e04"            # SUB ECX,[ESI+0x4]
                      "03d1"              # ADD EDX,ECX
                      "8932"              # MOV dword ptr [EDX],ESI
                      "8b08"              # MOV ECX,[EAX]
                      "8b5004"            # MOV EDX,[EAX+0x4]
                      "895104"            # MOV dword ptr [ECX+0x4],EDX
                      "c70000000000"      # MOV dword ptr [EAX],0x0
                      "c7400400000000"    # MOV dword ptr [EAX+0x4],0x0
                      "5e"                # POP ESI
                      "c3")               # RET
MASK = 0xFFFFFFFF
HIGH = 0x80000000
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                   # no stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 4             # the bare RET pops it
SAVED_ESI = 28                            # ENTRY_ESP - 0x4
CALL_WORD = 24                            # ENTRY_ESP - 0x8
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees; ECX is overwritten by entry_registers."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def entry_registers(object_at):
    """The one argument: ECX the header."""
    return {"ecx": object_at}


def offset_pair1(object_at, target):
    """The pair word that sends the signed-positive branch at target."""
    return (target - (object_at + 4) + NODE_LINK) & MASK


def complement_pair1(target):
    """The pair word whose complement is target."""
    return (~target) & MASK


COMPLEMENT_PAIR1 = tuple(complement_pair1(target)
                         for target in (TARGET_ONE, TARGET_TWO))


def fixed_cases():
    """Six shapes: an offset unlink, an empty pair, a complement unlink, a
    second target, a second head and a second header."""
    return [(1, OBJECT, NODE, offset_pair1(OBJECT, TARGET_ONE), 1),
            (2, OBJECT, 0, complement_pair1(TARGET_ONE), 2),
            (3, OBJECT, NODE, complement_pair1(TARGET_TWO), 3),
            (4, OBJECT, NODE, offset_pair1(OBJECT, TARGET_TWO), 4),
            (5, OBJECT, NODE_TWO, offset_pair1(OBJECT, TARGET_ONE), 5),
            (6, OBJECT_TWO, NODE, complement_pair1(TARGET_ONE), 6)]


def random_case(rng):
    """A header, a head (often none) and a pair word that lands somewhere
    mapped."""
    object_at = rng.choice((OBJECT, OBJECT, OBJECT_TWO))
    pair0 = rng.choice((NODE, NODE, NODE_TWO, 0))
    pair1 = rng.choice(tuple(offset_pair1(object_at, target)
                             for target in (TARGET_ONE, TARGET_TWO))
                       + COMPLEMENT_PAIR1)
    return (rng.getrandbits(24), object_at, pair0, pair1,
            rng.choice((0, 1, rng.getrandbits(32))))


def target_of(object_at, pair1, negative):
    """The address the body writes the head to."""
    if negative:
        return (~pair1) & MASK
    return (pair1 + (object_at + 4) - NODE_LINK) & MASK


def model(case, mutation=None):
    """What the entry should leave: the call, the registers, ESP, the two stack
    windows, the header, both heads, the two targets and the guard."""
    (seed, object_at, pair0, pair1, helper_answer) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers.update(entry_registers(object_at))

    empty = pair0 == 0
    negative = bool(pair1 & HIGH)
    if mutation == "empty_test_inverted":
        empty = not empty
    if mutation == "sign_test_inverted":
        negative = not negative
    if mutation == "sign_test_is_unsigned":
        negative = False

    ran_helper = mutation != "helper_call_skipped"
    calls = (("helper", (object_at,)),) if ran_helper else ()

    target = target_of(object_at, pair1, negative)
    if mutation == "complement_is_not_taken":
        target = (pair1 + (object_at + 4) - NODE_LINK) & MASK
    elif mutation == "offset_skips_the_link":
        target = (pair1 + (object_at + 4)) & MASK
    elif mutation == "offset_subtracts_the_pair":
        target = (pair1 - NODE_LINK) & MASK
    if mutation == "target_is_the_other_buffer":
        target = TARGET_TWO if target == TARGET_ONE else TARGET_ONE

    head = 0 if empty else pair0
    registers["eax"] = (object_at + 4) & MASK
    registers["esi"] = incoming["esi"]
    if not empty:
        if mutation == "ecx_keeps_the_link_difference":
            registers["ecx"] = ((object_at + 4) - NODE_LINK) & MASK
        else:
            registers["ecx"] = head
        registers["edx"] = pair1
    if mutation == "edx_keeps_the_target":
        registers["edx"] = target
    for name in ("ebx", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "ecx_clobbered":
        registers["ecx"] = 0
    if mutation == "edx_clobbered":
        registers["edx"] = 0

    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_esi_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "call_word_missing":
        below[CALL_WORD:CALL_WORD + 4] = dword(CALL_RETURN + 5
                                               if mutation == "call_word_is_five_off"
                                               else CALL_RETURN)
    if mutation == "below_written":
        below[0:4] = dword(0)

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_written":
        above[0:4] = dword(0)

    block = bytearray(dword(NODE) + dword(pair0) + dword(pair1)
                      + pattern(BLOCK - 12, seed))
    if not empty:
        if mutation != "pair_not_cleared":
            block[4:8] = dword(0)
            block[8:12] = dword(0)
        if mutation == "pair_one_not_cleared":
            block[4:8] = dword(pair1)

    nodes = {}
    for at in (NODE, NODE_TWO):
        buf = bytearray(pattern(BLOCK, seed))
        if not empty and at == pair0:
            if mutation == "head_link_is_the_pair":
                buf[4:8] = dword(pair0)
            elif mutation != "head_link_not_written":
                buf[4:8] = dword(pair1)
        nodes[at] = bytes(buf)

    targets = {}
    for at in (TARGET_ONE, TARGET_TWO):
        buf = bytearray(pattern(BLOCK, seed))
        if not empty and at == target:
            buf[0:4] = dword(head if mutation != "target_gets_nothing" else 0)
            if mutation == "target_gets_the_pair":
                buf[0:4] = dword(pair1)
        targets[at] = bytes(buf)

    guard = pattern(BLOCK, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]

    esp = ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET
    return {"calls": calls,
            "registers": dict((n, registers[n]) for n in REGISTERS),
            "esp": esp, "below": bytes(below), "above": bytes(above),
            "header": bytes(block), "node": nodes[NODE], "node_two": nodes[NODE_TWO],
            "target_one": targets[TARGET_ONE], "target_two": targets[TARGET_TWO],
            "guard": guard}


MUTATIONS = ("empty_test_inverted", "sign_test_inverted",
             "sign_test_is_unsigned", "helper_call_skipped",
             "complement_is_not_taken", "offset_skips_the_link",
             "offset_subtracts_the_pair", "target_is_the_other_buffer",
             "ecx_keeps_the_link_difference", "edx_keeps_the_target",
             "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "pair_not_cleared",
             "pair_one_not_cleared", "head_link_not_written",
             "head_link_is_the_pair",
             "target_gets_nothing", "target_gets_the_pair", "saved_esi_missing",
             "call_word_missing", "call_word_is_five_off", "esp_off_by_four",
             "below_written", "above_written", "guard_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if key == "calls":
        return f"got={got!r} want={want!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator with the unlink helper replaced."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.helper_answer = 0
        machine.hook(HELPER, self.on_helper, 0)

    def on_helper(self, current):
        """stpl_list_unlink_all: the header it was entered with."""
        self.calls.append(("helper", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return self.helper_answer

    def run(self, case):
        """(the seed, the header, the head, the pair word, the helper answer)."""
        machine = self.machine
        mu = machine.mu
        (seed, object_at, pair0, pair1, helper_answer) = case
        registers = dict(incoming_of(seed))
        registers.update(entry_registers(object_at))
        for at in (OBJECT, OBJECT_TWO, NODE, NODE_TWO, TARGET_ONE, TARGET_TWO,
                   GUARD):
            mu.mem_write(at, pattern(BLOCK, seed))
        mu.mem_write(object_at, dword(NODE) + dword(pair0) + dword(pair1)
                      + pattern(BLOCK - 12, seed))
        if pair0:
            mu.mem_write(pair0 + 4, dword(NODE_LINK))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        self.calls = []
        self.helper_answer = helper_answer
        machine.call(FUNC, limit=CALL_LIMIT, regs=registers)
        return {"calls": tuple(self.calls),
                "registers": dict(
                    (name, mu.reg_read(getattr(x86_const,
                                               "UC_X86_REG_" + name.upper())))
                    for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "header": bytes(mu.mem_read(object_at, BLOCK)),
                "node": bytes(mu.mem_read(NODE, BLOCK)),
                "node_two": bytes(mu.mem_read(NODE_TWO, BLOCK)),
                "target_one": bytes(mu.mem_read(TARGET_ONE, BLOCK)),
                "target_two": bytes(mu.mem_read(TARGET_TWO, BLOCK)),
                "guard": bytes(mu.mem_read(GUARD, BLOCK))}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} "
                        f"header=0x{case[1]:08x} head=0x{case[2]:08x} "
                        f"pair=0x{case[3]:08x} helper=0x{case[4]:08x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {options.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if not message:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {message}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()