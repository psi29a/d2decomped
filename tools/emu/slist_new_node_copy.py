# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045bdd0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python slist_new_node_copy.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045bdd0

0x45bdd0..0x45be25 (85 bytes, 34 instructions), disassembled 2026-12-05:

    PUSH EBP; MOV EBP,ESP; MOV EAX,[EBP+0x10]; PUSH ESI; PUSH EDI; OR EAX,0x8
    PUSH EAX; MOV EDI,ECX; MOV ECX,[EBP+0xc]; PUSH -0x2; PUSH 0x711480
    ADD ECX,0x130; PUSH ECX; CALL 0x413020; TEST EAX,EAX; JZ null
    MOV [EAX],0x0; MOV [EAX+0x4],0x0; MOV ESI,EAX; JMP linked
    null: XOR ESI,ESI
    linked: MOV EAX,[EBP+0x8]; TEST EAX,EAX; JZ done
    PUSH 0x0; PUSH EAX; PUSH ESI; MOV ECX,EDI; CALL 0x45bbe0
    done: POP EDI; MOV EAX,ESI; POP ESI; POP EBP; RET 0xc

`ECX` is the list and three stack words follow it, cleaned by the function
(`ret 0xc`): a mode at `[ebp+0x8]`, a size at `[ebp+0xc]` and flags at
`[ebp+0x10]`. `FUN_00413020` (`storm_mem_alloc`, arguments on the stack, cleaned
by the callee) runs with those three words as `(size + 0x130, 0x711480, -2,
flags | 8)`, in that order, so the size wraps at 32 bits. A non-zero answer gets
a 0, 0 link and becomes the node; a 0 answer leaves the node at 0. The splice
`0x45bbe0` then runs with `ECX` = the list and the three stack words (the node,
the mode, 0) whenever the mode is not 0, whether or not the allocation answered;
its answer in EAX is discarded by `POP EDI`. The node is the return value.
The frame is `PUSH EBP`, `PUSH ESI`, `PUSH EDI` and `ret 0xc`, so the three
registers come back and the three argument words go.

These 34 instructions are the body of `slist_new_node` (`FUN_00420820`,
source-list.md) with the size offset 0x130 instead of 0xc and the tag 0x711480
(".?AUTALLOCREC@@", read from the image) instead of 0x708850, which is the 3
bytes of the size difference; its splice callee `0x45bbe0` has the same 73
instructions as `slist_link` (`FUN_00420540`).

Watched memory is the 256-byte arena of the list and the 1024-byte arena the
block sits in at the case's offset, plus the 0x40 bytes above the entry ESP. The
two hooks answer and record: `0x413020` gets the four words it is called with and
answers the block the case names (or 0), and `0x45bbe0` gets `ECX` and its three
stack words and answers a fresh word the function discards. ESI, EDI and EBP are
the observables of the frame. `--mutation-check` plants one defect at a time in
the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45BDD0
NAME = "slist_new_node_3"
ALLOC = 0x413020          # storm_mem_alloc, pops its 4 words
SPLICE = 0x45BBE0         # a copy of slist_link, pops its 3 words
TAG = 0x711480            # ".?AUTALLOCREC@@"
SIZE_ADD = 0x130
M32 = 0xFFFFFFFF
LIST_ARENA = 256
OFF_LIST = 32             # ECX: the list the splice would run on
BLOCK_ARENA = 1024
BLOCK = 64                # the block the allocation answers, dwords watched around it
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 16  # emu.call pushes RET_MAGIC and the three arguments
ESP_AFTER_RET = ENTRY_ESP + 4 + 0xc               # the frame and ret 0xc
SENTINEL = 0x5A5A5A5A
SAVED = dict(esi=0x22222222, edi=0x33333333, ebp=0x44444444)
SPLICE_ANSWER = 0x55555555                   # the word the splice answers, discarded
LIST_WORDS = LIST_ARENA // 4
BLOCK_WORDS = BLOCK_ARENA // 4
LIST_HEAD = (0x11223344, 0x55667788)      # the two dwords the list arena starts with
LIST_BLANK = struct.pack("<%dI" % LIST_WORDS, *([SENTINEL] * LIST_WORDS))
BLOCK_BLANK = struct.pack("<%dI" % BLOCK_WORDS, *([SENTINEL] * BLOCK_WORDS))
OFF_BLOCK_CHOICES = (0, 16, BLOCK_ARENA - BLOCK - 4)


class Rig:
    """One emulator with the two arenas, the caller's frame and the two hooks."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.list_base = self.machine.alloc(LIST_ARENA)
        self.block_base = self.machine.alloc(BLOCK_ARENA)
        self.allocs = ()
        self.splices = ()
        self.answer = 0
        self.answers = random.Random(0)
        self.machine.hook(ALLOC, self.on_alloc, 4)
        self.machine.hook(SPLICE, self.on_splice, 3)

    def on_alloc(self, e):
        """0x413020: records the four words it is called with and answers the block
        the case names, or 0 for the case that asks for a failed allocation."""
        self.allocs += (tuple(e.arg(i) for i in range(4)),)
        return self.answer

    def on_splice(self, e):
        """0x45bbe0: records ECX and its three stack words, and answers a fresh
        word that FUN_0045bdd0 discards."""
        self.splices += ((e.mu.reg_read(UC_X86_REG_ECX),
                          e.arg(0), e.arg(1), e.arg(2)),)
        return self.answers.getrandbits(32)

    def run(self, case, seed):
        """Call the traced function; return what it did and left behind."""
        machine = self.machine
        mode, size, flags, block_off = case
        machine.mu.mem_write(self.list_base, list_image())
        machine.mu.mem_write(self.block_base, BLOCK_BLANK)
        for offset in range(0, 0x40, 4):           # the words above the entry ESP
            machine.w32(SP_INIT + offset, SENTINEL)
        self.allocs = ()
        self.splices = ()
        self.answers = random.Random(seed)
        self.answer = 0 if block_off is None else self.block_base + block_off
        machine.call(FUNC, mode, size, flags, ecx=self.list_base + OFF_LIST,
                     limit=CALL_LIMIT, regs=dict(SAVED))
        return {
            "list": bytes(machine.read(self.list_base, LIST_ARENA)),
            "block": bytes(machine.read(self.block_base, BLOCK_ARENA)),
            "allocs": self.allocs,
            "splices": self.splices,
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "saved": tuple(machine.mu.reg_read(reg) for reg in (UC_X86_REG_ESI,
                                                                UC_X86_REG_EDI,
                                                                UC_X86_REG_EBP)),
            "above": tuple(machine.r32(SP_INIT + offset) for offset in range(0, 0x40, 4)),
        }



def fixed_cases():
    """(mode, size, flags, the block's offset or None). The tests are walked from
    both sides: a mode of 0 against 1, 0x80000000 and 0xffffffff; a size of 0 and
    1, 0xfffffffd (whose `+0x130` wraps to 0x12d), 0x7fffffff, 0x80000000 and
    0xffffffff (whose `+0x130` wraps to 0x12f); flags whose `| 8` changes the word
    (0, 0xfffffff8) and one where it does not (0xffffffff); and an allocation that
    answers the block at three offsets against one that answers 0."""
    cases = []
    for mode in (0, 1, 0x80000000):
        for size in (0, 1, 0xFFFFFFFD, 0x80000000, 0xFFFFFFFF):
            for flags in (0, 0xFFFFFFF8):
                for block in (None,) + OFF_BLOCK_CHOICES:
                    cases.append((mode, size, flags, block))
    for mode in (0xFFFFFFFF,):
        for size in (0, 0x7FFFFFFF):
            for flags in (8, M32):
                for block in (None, BLOCK_ARENA - BLOCK - 4):
                    cases.append((mode, size, flags, block))
    return cases


def random_case(rng):
    """The success path four cases out of five: a mode that is not 0 and an
    allocation that answers a block, with a size and flags from anywhere."""
    mode = 0 if rng.getrandbits(5) == 0 else rng.getrandbits(32)
    size = rng.choice((0, 1, M32, 0xFFFFFFFD, rng.getrandbits(32)))
    flags = rng.choice((0, 8, M32, rng.getrandbits(32)))
    block = None if rng.getrandbits(5) == 0 else rng.randrange(
        0, BLOCK_ARENA - BLOCK, 4)
    return (mode, size, flags, block)


def model(case, mutation=None):
    """What the traced function should do, from the disassembly only."""
    mode, size, flags, block_off = case
    words = ((size + SIZE_ADD) & M32, TAG, (-2) & M32, (flags | 8) & M32)
    if mutation == "size_sibling_offset":
        words = ((size + 0xC) & M32, TAG, words[2], words[3])   # bug: slist_new_node's offset
    elif mutation == "size_no_offset":
        words = (size, TAG, words[2], words[3])                 # bug: the ADD dropped
    elif mutation == "size_signed":
        words = (size + SIZE_ADD, TAG, words[2], words[3])      # bug: no 32-bit wrap
    elif mutation == "tag_sibling":
        words = (words[0], 0x708850, words[2], words[3])        # bug: ".?AUWNDREC@@"
    elif mutation == "line_word_zero":
        words = (words[0], words[1], 0, words[3])               # bug: -2 becomes 0
    elif mutation == "flags_or_dropped":
        words = (words[0], words[1], words[2], flags)           # bug: the OR 0x8 dropped
    elif mutation == "flags_from_size":
        words = (words[0], words[1], words[2], (words[0] | 8))  # bug: the wrong word
    allocs = (words,)
    if mutation == "alloc_called_twice":
        allocs = (words, words)                                 # bug: one call too many
    node = 0 if block_off is None else BLOCK_BASE[0] + block_off
    if mutation == "null_alloc_ignored":
        node = BLOCK_BASE[0] + (block_off or 0)                 # bug: the null answer ignored
    image = bytearray(BLOCK_BLANK)
    worked = bool(node)
    offset = node - BLOCK_BASE[0]
    if worked:
        if mutation == "link_not_cleared":
            pass                                                 # bug: the two stores skipped
        elif mutation == "link_half_cleared":
            write(image, offset, 0)                              # bug: only MOV [EAX],0
        elif mutation == "link_one_word_high":
            write(image, offset + 4, 0)
            write(image, offset + 8, 0)                          # bug: one dword past the link
        else:
            write(image, offset, 0)                              # MOV [EAX],0
            write(image, offset + 4, 0)                          # MOV [EAX+4],0
    splices = () if not mode else ((LIST_BASE[0] + OFF_LIST, node, mode, 0),)
    if mutation == "splice_never":
        splices = ()                                             # bug: the CALL dropped
    elif mutation == "splice_when_mode_zero":
        splices = ((LIST_BASE[0] + OFF_LIST, node, mode, 0),)    # bug: the TEST / JZ dropped
    elif mutation == "splice_arg_order":
        splices = ((LIST_BASE[0] + OFF_LIST, mode, node, 0),)    # bug: the words swapped
    elif mutation == "splice_third_word":
        splices = ((LIST_BASE[0] + OFF_LIST, node, mode, mode),)  # bug: 0 becomes the mode
    elif mutation == "splice_ecx_is_node":
        splices = ((node, node, mode, 0),)                       # bug: ECX from the node
    returned = node
    if mutation == "returned_zero":
        returned = 0                                             # bug: EAX cleared
    elif mutation == "returned_list":
        returned = LIST_BASE[0] + OFF_LIST                       # bug: ECX instead of the node
    esp = ESP_AFTER_RET
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP + 4 + 0xc - 12                           # bug: the three POPs dropped
    elif mutation == "ret_no_cleanup":
        esp = ENTRY_ESP + 4                                      # bug: the ret 0xc ignored
    elif mutation == "ret_extra_cleanup":
        esp = ESP_AFTER_RET + 4                                  # bug: one word too many
    saved = tuple(SAVED[key] for key in ("esi", "edi", "ebp"))
    if mutation == "esi_not_restored":
        saved = (0, saved[1], saved[2])                          # bug: POP ESI dropped
    elif mutation == "edi_not_restored":
        saved = (saved[0], 0, saved[2])                          # bug: POP EDI dropped
    elif mutation == "ebp_not_restored":
        saved = (saved[0], saved[1], 0)                          # bug: POP EBP dropped
    above = (SENTINEL,) * 16
    if mutation == "above_frame_written":
        above = (SENTINEL,) * 15 + (node,)                       # bug: a word above the frame
    return {
        "list": list_image(),
        "block": bytes(image),
        "allocs": allocs,
        "splices": splices,
        "returned": returned,
        "esp": esp,
        "saved": saved,
        "above": above,
    }


LIST_BASE = [0]
BLOCK_BASE = [0]          # the rig's arenas, set before the model runs


def list_image():
    """The list arena the case sets up: a blank arena and the two dwords at the
    list the splice would run on, which nothing here writes."""
    image = bytearray(LIST_BLANK)
    for index, value in enumerate(LIST_HEAD):
        struct.pack_into("<I", image, OFF_LIST + 4 * index, value)
    return bytes(image)


def write(image, offset, value):
    """One dword of the block image; offsets outside it are ignored."""
    if 0 <= offset <= BLOCK_ARENA - 4:
        image[offset:offset + 4] = struct.pack("<I", value & M32)


MUTATIONS = (
    "size_sibling_offset", "size_no_offset", "size_signed", "tag_sibling",
    "line_word_zero", "flags_or_dropped", "flags_from_size", "alloc_called_twice",
    "null_alloc_ignored", "link_not_cleared", "link_half_cleared",
    "link_one_word_high", "splice_never", "splice_when_mode_zero",
    "splice_arg_order", "splice_third_word", "splice_ecx_is_node",
    "returned_zero", "returned_list", "frame_not_popped", "ret_no_cleanup",
    "ret_extra_cleanup", "esi_not_restored", "edi_not_restored",
    "ebp_not_restored", "above_frame_written",
)

KEYS = ("list", "block", "allocs", "splices", "returned", "esp", "saved", "above")


def check(seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = RIG.run(case, seed + number)
        want = model(case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {NAME} inputs={case!r} {key}: "
                        f"got={short(got[key])!r} want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} {NAME} did not return: eip={got['eip']:08x}"
    return None


def short(value):
    """A byte image is too long to print: show the dwords that differ."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
    return value


RIG = None


def main():
    global RIG, LIST_BASE, BLOCK_BASE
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
    RIG = Rig(str(exe))
    LIST_BASE = [RIG.list_base]
    BLOCK_BASE = [RIG.block_base]
    difference = check(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()