# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60f300 list head unlink with a free of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_list_head_unlink_free_2.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060f300

`FUN_0060f300` (96 bytes, 0x60f300..0x60f35d) is thiscall with the header in
`ECX` and one stack word, a flag whose bit 0 asks for a free, and it leaves on
`RET 0x4` with the header in `EAX`.

    0060f300  PUSH EBP
    0060f301  MOV EBP,ESP
    0060f303  PUSH ESI
    0060f304  PUSH EDI
    0060f305  MOV EDI,ECX                  ; the header
    0060f307  CALL 0x0060ecb0              ; stpl_list_unlink_all
    0060f30c  MOV ESI,dword ptr [EDI + 0x4] ; the head
    0060f30f  TEST ESI,ESI
    0060f311  LEA EAX,[EDI + 0x4]          ; the header's pair
    0060f314  JZ 0x0060f33f
    0060f316  MOV EDX,dword ptr [EAX + 0x4] ; the pair's second word
    0060f319  TEST EDX,EDX
    0060f31b  JGE 0x0060f321
    0060f31d  NOT EDX                      ; negative: the complement
    0060f31f  JMP 0x0060f328
    0060f321  MOV ECX,EAX
    0060f323  SUB ECX,dword ptr [ESI + 0x4]
    0060f326  ADD EDX,ECX
    0060f328  MOV dword ptr [EDX],ESI      ; the head at that address
    0060f32a  MOV ECX,dword ptr [EAX]
    0060f32c  MOV EDX,dword ptr [EAX + 0x4]
    0060f32f  MOV dword ptr [ECX + 0x4],EDX
    0060f332  MOV dword ptr [EAX],0x0
    0060f338  MOV dword ptr [EAX + 0x4],0x0
    0060f33f  TEST byte ptr [EBP + 0x8],0x1 ; the flag's bit 0
    0060f343  JZ 0x0060f358
    0060f345  TEST EDI,EDI
    0060f347  JZ 0x0060f358
    0060f349  PUSH 0x0
    0060f34b  PUSH -0x1
    0060f34d  PUSH 0x6cc824                ; "delete"
    0060f352  PUSH EDI                     ; the header
    0060f353  CALL 0x00412650              ; SMemFree
    0060f358  MOV EAX,EDI
    0060f35a  POP EDI
    0060f35b  POP ESI
    0060f35c  POP EBP
    0060f35d  RET 0x4

The first half is the body of `FUN_0060ec40` (`stpl_list_head_unlink`,
stpl-head-unlink.md line 16) with its drain aimed at `0x0060ecb0`, the second
`stpl_list_unlink_all` instantiation that chat-ignorelist.md line 293
describes beside `FUN_0060ef30`; `FUN_0060efc0`
(`stpl_list_head_unlink_free`) carries the same 96 bytes with that drain
targeting `0x60e820` instead. `FUN_00412650` is
`SMemFree(ptr, file, line, flags)` (chat-ignorelist.md line 172) and
`0x6cc824` is the string "delete" (`ignorelist.py` checks it at runtime);
`sbig_delete_flagged.py` pushes the same four words for the same helper.
`XrefsTo 0x60f300` on 2026-12-10 lists no reference, call or data.

The `TEST EDI,EDI` of 0x60f347 cannot fire in a run, because
`MOV ESI,[EDI + 0x4]` of 0x60f30c already reads through the header, so a null
header faults before the flag test. The free's four words sit at
`ESP - 0x10`..`ESP - 0x1c` and its return address at `ESP - 0x20`, which is the
deepest word the entry writes; the helper's return address at `ESP - 0x10`
survives only on the arm that skips the free.

The observables are the ordered calls with their words, the seven registers,
`ESP`, the 0x20 bytes below and at the entry `ESP`, the header, both head
nodes, the two addresses the body can write to and a guard buffer.
`--mutation-check` plants one df32ct at a time in the model and requires each
of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as unicorn_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x60F300
NAME = "stpl_list_head_unlink_free_2"
HELPER = 0x0060ECB0                       # stpl_list_unlink_all
FREE = 0x00412650                         # SMemFree(ptr, file, line, flags)
DELETE_TAG = 0x6CC824                     # the string "delete"
HELPER_RETURN = 0x0060F30C                # the word the helper CALL pushes
FREE_RETURN = 0x0060F358                  # the word the free CALL pushes
OBJECT = emu.HEAP + 0x50000               # the header ECX names
OBJECT_TWO = emu.HEAP + 0x51000           # the second header
NODE = emu.HEAP + 0x60000                 # the head the fixed cases use
NODE_TWO = emu.HEAP + 0x61000             # the second head
NODE_LINK = NODE + 0x10                   # the dword the head's +0x4 holds
TARGET_ONE = emu.HEAP + 0x70000           # where the positive branch can land
TARGET_TWO = emu.HEAP + 0x71000           # where the negative branch can land
BLOCK = 0x40
GUARD = emu.HEAP + 0x80000                # a buffer the entry must not touch
MASK = 0xFFFFFFFF
HIGH = 0x80000000
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                   # the return word and the flag word
ESP_AFTER_RET = ENTRY_ESP + 8             # the RET 0x4 over both words
BELOW_BASE = ENTRY_ESP - 0x20             # the deepest word the free CALL wrote
STACK_WINDOW = 0x20
W_FREE_RETURN = 0x00                      # ENTRY_ESP - 0x20, in the window
W_FREE_POINTER = 0x04                     # ENTRY_ESP - 0x1c
W_FREE_FILE = 0x08                        # ENTRY_ESP - 0x18
W_FREE_LINE = 0x0C                        # ENTRY_ESP - 0x14
W_HELPER_RETURN = 0x10                    # ENTRY_ESP - 0x10, over the free flags
W_SAVED_EDI = 0x14                        # ENTRY_ESP - 0x0c
W_SAVED_ESI = 0x18                        # ENTRY_ESP - 0x08
W_SAVED_EBP = 0x1C                        # ENTRY_ESP - 0x04
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                # PUSH EBP
                      "8bec"              # MOV EBP,ESP
                      "56"                # PUSH ESI
                      "57"                # PUSH EDI
                      "8bf9"              # MOV EDI,ECX
                      "e8a4f9ffff"        # CALL 0x60ecb0
                      "8b7704"            # MOV ESI,[EDI+0x4]
                      "85f6"              # TEST ESI,ESI
                      "8d4704"            # LEA EAX,[EDI+0x4]
                      "7429"              # JZ 0x60f33f
                      "8b5004"            # MOV EDX,[EAX+0x4]
                      "85d2"              # TEST EDX,EDX
                      "7d04"              # JGE 0x60f321
                      "f7d2"              # NOT EDX
                      "eb07"              # JMP 0x60f328
                      "8bc8"              # MOV ECX,EAX
                      "2b4e04"            # SUB ECX,[ESI+0x4]
                      "03d1"              # ADD EDX,ECX
                      "8932"              # MOV dword ptr [EDX],ESI
                      "8b08"              # MOV ECX,[EAX]
                      "8b5004"            # MOV EDX,[EAX+0x4]
                      "895104"            # MOV dword ptr [ECX+0x4],EDX
                      "c70000000000"      # MOV dword ptr [EAX],0x0
                      "c7400400000000"    # MOV dword ptr [EAX+0x4],0x0
                      "f6450801"          # TEST byte ptr [EBP+0x8],0x1
                      "7413"              # JZ 0x60f358
                      "85ff"              # TEST EDI,EDI
                      "740f"              # JZ 0x60f358
                      "6a00"              # PUSH 0x0
                      "6aff"              # PUSH -0x1
                      "6824c86c00"        # PUSH 0x6cc824
                      "57"                # PUSH EDI
                      "e8f832e0ff"        # CALL 0x412650
                      "8bc7"              # MOV EAX,EDI
                      "5f"                # POP EDI
                      "5e"                # POP ESI
                      "5d"                # POP EBP
                      "c20400")           # RET 0x4
assert len(STOCK) == 0x60F360 - FUNC, f"STOCK is {len(STOCK)} bytes"


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def incoming_of(case):
    """The registers the entry sees; ECX is overwritten by entry_registers."""
    seed = case[0]
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def entry_registers(case):
    """The one register argument: ECX the header."""
    return {"ecx": case[1]}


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
    second target, a second head and the free arm."""
    return [(1, OBJECT, NODE, offset_pair1(OBJECT, TARGET_ONE), 1, 0),
            (2, OBJECT, 0, complement_pair1(TARGET_ONE), 2, 0),
            (3, OBJECT, NODE, complement_pair1(TARGET_TWO), 3, 1),
            (4, OBJECT, NODE, offset_pair1(OBJECT, TARGET_TWO), 4, 2),
            (5, OBJECT, NODE_TWO, offset_pair1(OBJECT, TARGET_ONE), 5, 3),
            (6, OBJECT_TWO, NODE, complement_pair1(TARGET_ONE), 6, 0x100)]


def random_case(rng):
    """A header, a head (often none), a pair word that lands somewhere mapped,
    the helper answer and a flag word."""
    object_at = rng.choice((OBJECT, OBJECT, OBJECT_TWO))
    pair0 = rng.choice((NODE, NODE, NODE_TWO, 0))
    pair1 = rng.choice(tuple(offset_pair1(object_at, target)
                             for target in (TARGET_ONE, TARGET_TWO))
                       + COMPLEMENT_PAIR1)
    return (rng.getrandbits(24), object_at, pair0, pair1,
            rng.choice((0, 1, rng.getrandbits(32))),
            rng.choice((0, 1, 2, 0x100, rng.getrandbits(32))))


def target_of(object_at, pair1, negative):
    """The address the body writes the head to."""
    if negative:
        return (~pair1) & MASK
    return (pair1 + (object_at + 4) - NODE_LINK) & MASK


def frees_of(case, mutation):
    """Whether the free runs: the flag's bit 0."""
    (_, _, _, _, _, flags) = case
    if mutation == "flag_test_inverted":
        return not bool(flags & 1)
    if mutation == "flag_test_ignores_the_mask":
        return flags != 0
    if mutation == "flag_test_is_bit_two":
        return bool(flags & 4)
    return bool(flags & 1)


def free_words_of(case, mutation):
    """The four words the free takes."""
    object_at = case[1]
    pointer = NODE if mutation == "free_pointer_is_not_the_header" else object_at
    tag = 0x6E6218 if mutation == "file_name_is_not_the_delete_tag" else DELETE_TAG
    line = 0 if mutation == "line_is_not_minus_one" else MASK
    trailing = 1 if mutation == "trailing_word_is_not_zero" else 0
    return (pointer, tag, line, trailing)


def model(case, mutation=None):
    """What the entry should leave: the calls, the registers, ESP, the two
    stack windows, the header, both heads, the two targets and the guard."""
    (seed, object_at, pair0, pair1, helper_answer, flags) = case
    incoming = incoming_of(case)
    registers = dict(incoming)
    registers.update(entry_registers(case))

    empty = pair0 == 0
    negative = bool(pair1 & HIGH)
    if mutation == "empty_test_inverted":
        empty = not empty
    if mutation == "sign_test_inverted":
        negative = not negative
    if mutation == "sign_test_is_unsigned":
        negative = False

    calls = []
    if mutation != "helper_call_skipped":
        calls.append(("helper", (object_at,)))
    ran_free = frees_of(case, mutation) and mutation != "free_call_skipped"
    if ran_free:
        calls.append(("free", free_words_of(case, mutation)))

    target = target_of(object_at, pair1, negative)
    if mutation == "complement_is_not_taken":
        target = (pair1 + (object_at + 4) - NODE_LINK) & MASK
    elif mutation == "offset_skips_the_link":
        target = (pair1 + (object_at + 4)) & MASK
    elif mutation == "offset_subtracts_the_pair":
        target = (pair1 - NODE_LINK) & MASK
    if mutation == "target_is_the_other_buffer":
        target = TARGET_TWO if target == TARGET_ONE else TARGET_ONE

    registers["eax"] = object_at                  # MOV EAX,EDI at 0x60f358
    if not empty:
        if mutation == "ecx_keeps_the_link_difference":
            registers["ecx"] = ((object_at + 4) - NODE_LINK) & MASK
        else:
            registers["ecx"] = pair0
        registers["edx"] = pair1
    if mutation == "edx_keeps_the_target":
        registers["edx"] = target
    if mutation == "eax_is_the_helper_answer":
        registers["eax"] = helper_answer
    for name in ("ebx", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    for name in ("esi", "ecx", "edx", "ebp"):
        if mutation == name + "_clobbered":
            registers[name] = 0

    below = bytearray(pattern(STACK_WINDOW, seed))

    def put(offset, value):
        below[offset:offset + 4] = dword(value)

    if ran_free:
        pointer, tag, line, trailing = free_words_of(case, mutation)
        if mutation != "free_return_missing":
            put(W_FREE_RETURN, FREE_RETURN)
        if mutation != "free_pointer_word_missing":
            put(W_FREE_POINTER, pointer)
        if mutation != "free_file_word_missing":
            put(W_FREE_FILE, tag)
        if mutation != "free_line_word_missing":
            put(W_FREE_LINE, line)
        if mutation != "free_flags_word_missing":
            put(W_HELPER_RETURN, trailing)
    else:
        if mutation != "helper_return_missing":
            put(W_HELPER_RETURN, HELPER_RETURN + (5 if mutation == "helper_return_is_five_off" else 0))
    if mutation != "saved_edi_missing":
        put(W_SAVED_EDI, incoming["edi"])
    if mutation != "saved_esi_missing":
        put(W_SAVED_ESI, incoming["esi"])
    if mutation != "saved_ebp_missing":
        put(W_SAVED_EBP, incoming["ebp"])
    if mutation == "below_written":
        below[0:4] = dword(0)

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)      # the return word at the entry ESP
    above[4:8] = dword(flags)              # the caller's flag word above it
    if mutation == "above_written":
        above[4:8] = dword(0)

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
            buf[0:4] = dword(pair0 if mutation != "target_gets_nothing" else 0)
            if mutation == "target_gets_the_pair":
                buf[0:4] = dword(pair1)
        targets[at] = bytes(buf)

    guard = pattern(BLOCK, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]

    if mutation == "esp_is_not_after_ret":
        esp = ENTRY_ESP
    elif mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 4
    else:
        esp = ESP_AFTER_RET
    return {"calls": tuple(calls),
            "registers": dict((n, registers[n]) for n in REGISTERS),
            "esp": esp, "below": bytes(below), "above": bytes(above),
            "header": bytes(block), "node": nodes[NODE], "node_two": nodes[NODE_TWO],
            "target_one": targets[TARGET_ONE], "target_two": targets[TARGET_TWO],
            "guard": guard}


MUTATIONS = ("helper_call_skipped", "free_call_skipped",
             "flag_test_inverted", "flag_test_ignores_the_mask",
             "flag_test_is_bit_two", "free_pointer_is_not_the_header",
             "file_name_is_not_the_delete_tag", "line_is_not_minus_one",
             "trailing_word_is_not_zero", "empty_test_inverted",
             "sign_test_inverted", "sign_test_is_unsigned",
             "complement_is_not_taken", "offset_skips_the_link",
             "offset_subtracts_the_pair", "target_is_the_other_buffer",
             "ecx_keeps_the_link_difference", "edx_keeps_the_target",
             "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_clobbered",
             "pair_not_cleared", "pair_one_not_cleared",
             "head_link_not_written", "head_link_is_the_pair",
             "target_gets_nothing", "target_gets_the_pair",
             "free_return_missing", "free_pointer_word_missing",
             "free_file_word_missing", "free_line_word_missing",
             "free_flags_word_missing", "helper_return_missing",
             "helper_return_is_five_off", "saved_edi_missing",
             "saved_esi_missing", "saved_ebp_missing", "eax_is_the_helper_answer",
             "esp_is_not_after_ret", "esp_off_by_four",
             "below_written", "above_written", "guard_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, tuple) and isinstance(want, tuple):
        return f"got={got!r} want={want!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator with the unlink helper and the free replaced."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.helper_answer = 0
        machine.hook(HELPER, self.on_helper, 0)
        machine.hook(FREE, self.on_free, 4)

    def on_helper(self, current):
        """stpl_list_unlink_all: the header it was entered with."""
        self.calls.append(("helper", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return self.helper_answer

    def on_free(self, current):
        """SMemFree: the pointer, the file, the line and the trailing word."""
        self.calls.append(("free", tuple(current.arg(index)
                                         for index in range(4))))
        return 0

    def run(self, case):
        """(the seed, the header, the head, the pair word, the helper answer,
        the flag word)."""
        machine = self.machine
        mu = machine.mu
        (seed, object_at, pair0, pair1, helper_answer, _) = case
        registers = dict(incoming_of(case))
        registers.update(entry_registers(case))
        for at in (OBJECT, OBJECT_TWO, NODE, NODE_TWO, TARGET_ONE, TARGET_TWO,
                   GUARD):
            mu.mem_write(at, pattern(BLOCK, seed))
        mu.mem_write(object_at, dword(NODE) + dword(pair0) + dword(pair1)
                      + pattern(BLOCK - 12, seed))
        if pair0:
            mu.mem_write(pair0 + 4, dword(NODE_LINK))
        mu.mem_write(BELOW_BASE, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        self.calls = []
        self.helper_answer = helper_answer
        machine.call(FUNC, case[5], limit=CALL_LIMIT, regs=registers)
        return {"calls": tuple(self.calls),
                "registers": dict(
                    (name, mu.reg_read(getattr(unicorn_const,
                                               "UC_X86_REG_" + name.upper())))
                    for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(BELOW_BASE, STACK_WINDOW)),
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
                        f"flags=0x{case[5]:08x} "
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