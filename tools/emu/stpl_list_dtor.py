# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00610550 of game.exe 1.14d, the list destructor, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_list_dtor.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00610550

`FUN_00610550` (146 bytes, 0x610550..0x6105e2) takes an object pointer in `ECX`
and ends on a bare `RET`, so it cleans no stack word. It opens an SEH frame,
stores the vtable address `0x6e62c8` in `[this]`, hands the object to
`FUN_0060ee60` with the stack word 1, runs `FUN_0060f950` on the sub-object at
`+0x14` and `FUN_0060ecb0` on the object at `+4`, unlinks the list node held at
`+8` and closes the frame. `XrefsTo 0x6e62c8` on 2026-12-09 lists two data
references, this one and `d2d_stpl_list_ctor_b` at `0x610b39`, so the destructor
puts back the vtable its constructor stores.

    00610579  MOV dword ptr [ESI],0x6e62c8    ; the vtable d2d_stpl_list_ctor_b stores
    0061057f  PUSH 0x1                        ; the stack word FUN_0060ee60 cleans
    00610588  CALL 0x0060ee60
    00610590  CALL 0x0060f950                 ; on this + 0x14
    0061059a  CALL 0x0060ecb0                 ; on this + 4
    006105bb  MOV dword ptr [ESI],EDX         ; the unlink of the node at this + 8
    006105e1  RET                            ; cleans no stack word

The unlink is the idiom this cluster shares: a link holds a next and an encoded
previous, the previous resolves to `~stored` when it is signed-negative and to
`stored + link - next[4]` otherwise, the next is stored there, the encoded
previous is copied into `next[4]` and both link words are cleared.

The frame the entry builds holds the SEH state word (pushed as -1, set to 1),
the handler `0x6ca366`, the previous `FS:[0]`, the pushed `ECX` (rewritten with
the object), the saved `ESI`, and the security cookie at `0x749de0` XORed with
`EBP`. The three helpers are hooked, so what this claims is the destructor
itself: the vtable word, which helper each field goes to, the unlink, the frame,
the `FS:[0]` it restores and the registers it keeps.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x610550
NAME = "stpl_list_dtor"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec6aff6866a36c00"   # PUSH EBP, the SEH state and handler
                      "64a100000000")          # MOV EAX,FS:[0]
TAIL_AT = FUNC + 0x82
TAIL = bytes.fromhex("8b4df464890d00000000"   # close the frame
                     "595e8be55dc3")           # POP ECX, POP ESI, MOV ESP,EBP, POP EBP, RET
VTABLE = 0x6E62C8                              # the vtable d2d_stpl_list_ctor_b stores
HANDLER = 0x6CA366                             # the SEH handler word
COOKIE_AT = 0x749DE0                           # the security cookie the frame XORs
COOKIE = 0xBB40E64E                            # the dword there in this image
FIRST = 0x60EE60                               # the table helper, with the stack word 1
SECOND = 0x60F950                              # the record-array unlinker
THIRD = 0x60ECB0                               # the list unlinker
FIRST_RET = FUNC + 0x3D                        # 0x61058d, what the first CALL leaves
THIRD_RET = FUNC + 0x4F                        # 0x61059f, what the last CALL leaves
ARG = 1                                        # the stack word FUN_0060ee60 cleans
SUB = 0x14                                     # the sub-object FUN_0060f950 runs on
LIST = 4                                       # the object FUN_0060ecb0 runs on
LINK = 8                                       # the list node the unlink works on
OBJECT = 0x18                                  # the dwords the entry touches
MASK = 0xFFFFFFFF
EDGE = 0x10                                    # the bytes read on either side
WINDOW = 0x28                                  # the frame the entry builds
OBJ = 0x24000000                               # the object
NEXT = 0x24010000                              # the next of the link
NEXT_SIZE = 0x20
TARGET = 0x24020000                            # where the unlink writes
TARGET_SIZE = 0x20
PREV_WORD = 0x1000                             # an encoded previous that stays positive
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                        # the return word; the entry takes no stack word
ESP_AFTER_RET = ENTRY_ESP + 4                  # the RET pops the return word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
BLOCKS = ((OBJ, OBJECT + EDGE), (NEXT, NEXT_SIZE), (TARGET, TARGET_SIZE))
NAMES = ("object", "next", "target")
OBSERVABLES = NAMES + ("below", "above", "fs", "calls", "esp") + REGISTERS

MUTATIONS = ("vtable_not_written", "first_call_not_made", "first_call_arg_is_0",
             "second_call_not_made", "second_call_arg_is_object",
             "third_call_not_made", "third_call_arg_is_object",
             "third_before_second", "unlink_skipped", "prev_sign_test_flipped",
             "prev_not_complemented", "next_back_not_written", "link_not_cleared",
             "link_offset_is_4", "state_word_kept", "handler_word_lost",
             "cookie_word_lost", "fs_not_restored", "eax_kept", "ecx_kept",
             "edx_kept",
             "ebx_not_kept", "esi_not_kept", "edi_not_kept", "ebp_not_kept",
             "esp_off_by_four", "below_caller_written", "above_caller_written",
             "object_written_past")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def signed(value):
    return value - 0x100000000 if value & 0x80000000 else value


class Mem:
    """The fake blocks as plain dwords, so the model and the rig agree."""

    def __init__(self, words):
        self.words = dict(words)

    def r32(self, address):
        return self.words.get(address, 0)

    def w32(self, address, value):
        self.words[address] = value & MASK

    def block(self, base, size):
        return b"".join(dword(self.r32(base + offset))
                        for offset in range(0, size, 4))


def incoming_of(seed):
    """The registers the entry sees: the object in ECX."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": 0x20000000 + seed, "edx": 0x30000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def image(case):
    """The dwords a case puts in the fake blocks."""
    words = {}
    for base, size in BLOCKS:
        block = pattern(size, (case["seed"] + base // 0x10000) & 0x7F)
        for offset in range(0, size, 4):
            words[base + offset] = struct.unpack("<I", block[offset:offset + 4])[0]
    words[OBJ + LINK] = case["next_on"]
    words[OBJ + LINK + 4] = case["link_prev"]
    words[NEXT + 4] = case["next_prev"]
    return Mem(words)


def build(seed, next_on, prev_form):
    """One case whose dereferences stay inside the fake blocks: the link either
    has a next to splice out or not, and the encoded previous is either the
    complement of the target or a positive word plus the next's back link."""
    link = OBJ + LINK
    link_prev = PREV_WORD if prev_form else (~TARGET) & MASK
    incoming = incoming_of(seed + 1)
    incoming["ecx"] = OBJ
    case = {"seed": seed, "next_on": NEXT if next_on else 0,
            "link_prev": link_prev,
            "next_prev": (link_prev + link - TARGET) & MASK,
            "fs": 0x1BAD0000 + seed, "incoming": incoming}
    case["mem"] = image(case)
    return case


SHAPES = ((1, 0), (1, 1), (0, 0), (0, 1))


def fixed_cases():
    """The shapes enumerated before the random ones."""
    return tuple(build(index, *shape) for index, shape in enumerate(SHAPES))


def make_case(rng, seed):
    """A shape drawn at random from the same safe family."""
    return build(seed, rng.randrange(2), rng.randrange(2))


def unlink(mem, mutation=None):
    """The unlink of the node at OBJ + LINK, 0x61059f..0x6105cb, and the word
    EDX keeps when it is done."""
    following = mem.r32(OBJ + LINK)
    if not following or mutation == "unlink_skipped":
        return 0
    link = OBJ + (4 if mutation == "link_offset_is_4" else LINK)
    previous = mem.r32(link + 4)
    negative = signed(previous) < 0
    if mutation == "prev_sign_test_flipped":
        negative = not negative
    if negative:
        target = previous if mutation == "prev_not_complemented" \
            else (~previous) & MASK
    else:
        target = (previous + link - mem.r32(following + 4)) & MASK
    mem.w32(target, following)
    following = mem.r32(link)                   # 0x6105bd reads it again
    previous = mem.r32(link + 4)                # 0x6105bf, what EDX keeps
    if mutation != "next_back_not_written":
        mem.w32(following + 4, previous)        # 0x6105c2
    if mutation != "link_not_cleared":
        mem.w32(link, 0)                        # 0x6105c5
        mem.w32(link + 4, 0)                    # 0x6105cb
    return previous


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case only."""
    incoming = case["incoming"]
    mem = image(case)
    calls = []
    if mutation != "first_call_not_made":
        calls.append(("first", OBJ,
                      0 if mutation == "first_call_arg_is_0" else ARG))
    second = OBJ if mutation == "second_call_arg_is_object" else (OBJ + SUB) & MASK
    third = OBJ if mutation == "third_call_arg_is_object" else (OBJ + LIST) & MASK
    pair = (("second", second, None), ("third", third, None))
    if mutation == "third_before_second":
        pair = pair[::-1]
    for event in pair:
        if event[0] + "_call_not_made" != mutation:
            calls.append(event)
    if mutation != "vtable_not_written":
        mem.w32(OBJ, VTABLE)
    edx = unlink(mem, mutation)

    frame = bytearray(pattern(WINDOW, case["seed"]))
    frame[0x24:0x28] = dword(incoming["ebp"])           # the PUSH EBP
    frame[0x20:0x24] = dword(MASK - 1) if mutation == "state_word_kept" else dword(1)
    frame[0x1C:0x20] = dword(0 if mutation == "handler_word_lost" else HANDLER)
    frame[0x18:0x1C] = dword(case["fs"])                # the previous FS:[0]
    frame[0x14:0x18] = dword(OBJ)                       # the PUSH ECX, rewritten
    frame[0x10:0x14] = dword(incoming["esi"])           # the PUSH ESI
    frame[0x0C:0x10] = dword((COOKIE ^ (ENTRY_ESP - 4)) & MASK)
    if mutation == "cookie_word_lost":
        frame[0x0C:0x10] = dword(0)
    if mutation == "below_caller_written":
        frame[0x00:0x04] = dword(MASK)
    frame[0x08:0x0C] = dword(THIRD_RET)                 # the last CALL's return word
    frame[0x04:0x08] = dword(FIRST_RET)                 # the first CALL's return word

    above = bytearray(pattern(WINDOW, (case["seed"] + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_caller_written":
        above[8:12] = dword(0)

    kept = dict(incoming)
    kept["eax"] = incoming["eax"] if mutation == "eax_kept" else (OBJ + LINK) & MASK
    kept["ecx"] = incoming["ecx"] if mutation == "ecx_kept" \
        else (COOKIE ^ (ENTRY_ESP - 4)) & MASK
    kept["edx"] = incoming["edx"] if mutation == "edx_kept" else edx
    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == name + "_not_kept":
            kept[name] = 0

    whole = {"object": mem.block(OBJ, OBJECT + EDGE),
             "next": mem.block(NEXT, NEXT_SIZE), "target": mem.block(TARGET, TARGET_SIZE),
             "below": bytes(frame), "above": bytes(above),
             "fs": (ENTRY_ESP - 0xC) if mutation == "fs_not_restored" else case["fs"],
             "calls": calls,
             "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET}
    if mutation == "object_written_past":
        block = whole["object"]
        whole["object"] = (block[:OBJECT] + dword(MASK)
                           + block[OBJECT + 4:])        # the first dword past the object, inside the edge
    whole.update(kept)
    return whole


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (bytes, tuple)) and isinstance(want, (bytes, tuple)):
        if len(got) == len(want):
            for index in range(len(got)):
                if isinstance(got[index], (bytes, tuple)):
                    if got[index] != want[index]:
                        return describe(f"{key}[{index}]", got[index], want[index])
                elif got[index] != want[index]:
                    return (f"{key}[{index}]: got={got[index]!r} want={want[index]!r}"
                            if key == "calls" else
                            f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                            f"want=0x{want[index]:02x}")
        return f"{key}: length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"{key}: got=0x{got:08x} want=0x{want:08x}"
    return f"{key}: got={got!r} want={want!r}"


class Rig:
    """One emulator with the three helpers hooked; each case refills the fake
    blocks and the frame sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((STOCK_AT, STOCK, "head"), (TAIL_AT, TAIL, "tail")):
            if bytes(machine.read(at, len(stock))) != stock:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(stock)} "
                                 f"{what} bytes the oracle rebuilds")
        if bytes(machine.read(COOKIE_AT, 4)) != dword(COOKIE):
            raise SystemExit(f"0x{COOKIE_AT:08x} does not hold the cookie the oracle rebuilds")
        self.seen = ()
        machine.hook(FIRST, self.first_call, 1)
        machine.hook(SECOND, self.second_call, 0)
        machine.hook(THIRD, self.third_call, 0)

    def first_call(self, machine):
        """Take the object and the stack word the entry hands over."""
        self.seen += (("first", machine.mu.reg_read(UC_X86_REG_ECX),
                       machine.arg(0)),)
        return 0x5A5A5A5A

    def second_call(self, machine):
        """Take the sub-object the entry hands over."""
        self.seen += (("second", machine.mu.reg_read(UC_X86_REG_ECX), None),)
        return 0xA5A5A5A5

    def third_call(self, machine):
        """Take the object the entry hands over."""
        self.seen += (("third", machine.mu.reg_read(UC_X86_REG_ECX), None),)
        return 0xC3C3C3C3

    def run(self, case):
        """A case dict: call the entry and read back what it left."""
        machine = self.machine
        mu = machine.mu
        self.seen = ()
        mu.mem_write(emu.TEB, dword(case["fs"]))
        for base, size in BLOCKS:
            mu.mem_write(base, case["mem"].block(base, size))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, case["seed"]))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (case["seed"] + 1) & 0x7F))
        machine.call(FUNC, limit=CALL_LIMIT, regs=dict(case["incoming"]))
        result = {"calls": list(self.seen),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "fs": struct.unpack("<I", bytes(mu.mem_read(emu.TEB, 4)))[0],
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        for name, (base, size) in zip(NAMES, BLOCKS, strict=False):
            result[name] = bytes(mu.mem_read(base, size))
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                          "UC_X86_REG_" + name.upper()))) for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the cases and return the first difference, or None."""
    rig = Rig(exe)
    fixed = fixed_cases()
    rng = random.Random(seed)
    for number in range(1, count + 1):
        case = fixed[number - 1] if number <= len(fixed) else make_case(rng, number)
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case['seed']:02x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        parser.error("--exe is required")
    if args.count < 1:
        parser.error("--count must be at least 1")
    exe = Path(args.exe)
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not the game.exe 1.14d this oracle reads")
    if args.mutation_check:
        difference = check(exe, args.seed, max(args.count, 12))
        if difference is not None:
            raise SystemExit(f"FAIL the stock model differs: {difference}")
        for mutation in MUTATIONS:
            found = check(exe, args.seed, max(args.count, 12), mutation)
            if found is None:
                print(f"FAIL mutation {mutation} not caught")
                return 1
            print(f"caught {mutation}: {found}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} {NAME}")
        return 0
    found = check(exe, args.seed, args.count)
    if found is not None:
        print(found)
        return 1
    fixed = len(fixed_cases())
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({min(fixed, args.count)} of them fixed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
