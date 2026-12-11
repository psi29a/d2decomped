# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006106d0 of game.exe 1.14d, a node constructor that relinks in line,
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python um_entry_node_link.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006106d0

`FUN_006106d0` (`0x6106d0..0x61077d`, 173 bytes, `Disasm 0x6106d0 0x610780`,
2026-12-09): three stack words `w0` at `[EBP+8]`, `w1` at `[EBP+0xc]` and `w2`
at `[EBP+0x10]`, and `RET 0xc`, so the callee cleans them. `XrefsTo 0x6106d0` on
2026-12-09 lists one data reference at `0x6e62cc` and no call site.

    006106eb  CALL 0x00413020                   ; storm_mem_alloc
    006106f9  MOV dword ptr [EAX + 0x4],EDX     ; six dwords at +0x4..+0x18
    0061070b  MOV ECX,dword ptr [EBX]           ; the link the surgery works on
    0061070d  ADD ECX,EAX
    00610716  LEA ECX,[EBX + 0x4]               ; a null answer works on this+4
    00610742  LEA EDX,[EBX + 0x4]               ; the header link
    0061075c  MOV dword ptr [EDX + 0x4],EAX

The body. `FUN_00413020` (`storm_mem_alloc`, names.tsv:59) takes `ECX` and its
first stack word both set to `w1 + 0x1c`, then the string at `0x74362c` which
`DumpBytes` reads `.?AUmMappingEntryPointNode`, then `-2`, then `w2 | 8`. On a
non-null answer the six dwords at `+0x4`..`+0x18` are zeroed and the link is
`[this] + answer`; on null the link is `this + 4` and `EAX` comes back 0.

A link holds two words, a next and an encoded previous. Unlinking resolves the
previous to `~stored` when it is signed-negative and to `stored + link -
next[4]` otherwise, stores the next there, copies the encoded previous into
`next[4]` and clears the link. The head relink then stores the header address in
`link[0]` and the header's encoded previous in `link[4]`, resolves that previous
to `~stored` when it is signed-negative, to `stored + header - header[0][4]`
when `[this]` is signed-negative and to `stored + [this]` otherwise, writes the
link there and finally stores the answer in `header[4]`. The header is
`this + 4`, so on a null answer the link and the header are the same two words.

The rig writes eight fake blocks and hooks the one callee, so the run shows the
alloc event with its `ECX` and its four stack words, the 0x28 bytes of frame
under the entry ESP, the four words at and above it, the eight blocks, `EAX`,
`EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP` and the ESP the `RET 0xc` leaves, with
`EIP == emu.RET_MAGIC`.

`--mutation-check` plants one defect at a time in the model: the alloc
(`alloc_not_called`, `alloc_size_off_by_eight`, `alloc_flag_bit_lost`,
`alloc_arg_order_swapped`), the node (`node_null_despite_alloc`,
`node_words_not_zeroed`, `node_last_word_kept`), the link (`unlink_skipped`,
`prev_sign_test_flipped`, `prev_not_complemented`, `next_back_not_written`,
`header_word_not_written`, `head_back_link_is_this`, `header_offset_lost`), the
answer and registers (`eax_is_zero`, `ecx_is_the_header`, `edx_is_not_the_header`,
`ebx_not_kept`, `ebp_not_restored`, `esp_off_by_four`) and the stack
(`return_word_missing`, `saved_ebp_word_missing`).

`d2d` has no counterpart of this constructor (not compared).
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x6106D0
NAME = "um_entry_node_link"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = ((FUNC, "558bec8b45108b4d0c53", "head"),
         (FUNC + 0xA8, "5b5dc20c00", "tail"))
ALLOC = 0x413020                       # storm_mem_alloc, RET 0x10 at 0x4130ef
ALLOC_STACK = 4
ALLOC_RET = FUNC + 0x20                # 0x6106f0, the word after the CALL
TAG = 0x74362C                         # ".?AUmMappingEntryPointNode"
LINE = 0xFFFFFFFE                      # the PUSH -0x2
FLAG_BIT = 0x8                         # the OR EAX,0x8
SIZE_EXTRA = 0x1C                      # the ADD ECX,0x1c
HEADER_EXTRA = 0x4                     # the LEA EDX,[EBX + 0x4]
ZEROED = (4, 8, 0xC, 0x10, 0x14, 0x18)
ARGC = 3
M32 = 0xFFFFFFFF
CALL_LIMIT = 400000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)
ESP_AFTER_RET = SP_INIT
BELOW = 0x28                           # the frame the entry and the alloc leave
OBJ = 0x24000000                       # the object w0; its header is at OBJ + 4
OBJ_SIZE = 0x40
NEXT = 0x24010000                      # a neighbour node the unlink splices out
NEXT_SIZE = 0x20
TARGET = 0x24020000                    # where the unlink writes its back link
TARGET_SIZE = 0x20
HEAD_TARGET = 0x24030000               # where the head relink writes its link
HEAD_SIZE = 0x20
NODE = 0x24040000                      # the address storm_mem_alloc answers with
NODE_SIZE = 0x40
LINK_OFFSET = 0x10000                  # a [w0] that puts the link past the node
LOW_OFFSET = 0x1000                    # a [w0] that puts the link below the node
LINK = NODE + LINK_OFFSET              # a link site of its own, past the node
LINK_SIZE = 0x20
HEAD_BASE = 0x24060000                 # the node a negative [w0] reads +4 from
HEAD_BASE_SIZE = 0x20
LOW = (NODE - LOW_OFFSET) & M32        # a link site below the node
LOW_SIZE = 0x20
LOW_FIRST = (LOW - NODE) & M32         # a [w0] that puts the link at LOW
BLOCKS = ((OBJ, OBJ_SIZE), (NEXT, NEXT_SIZE), (TARGET, TARGET_SIZE),
          (HEAD_TARGET, HEAD_SIZE), (NODE, NODE_SIZE), (LINK, LINK_SIZE),
          (HEAD_BASE, HEAD_BASE_SIZE), (LOW, LOW_SIZE))
NAMES = ("object", "next", "target", "head", "node", "link", "headbase", "low")
PREV_WORD = 0x1000                     # a [link+4] that stays positive
HEAD_WORD = 0x12340000                 # a [header+4] that stays positive
COMPLEMENT = 0                         # the word stands for ~target
PLAIN = 1                              # the word is added to ~target as it is
OFFSET = 2                             # [header+0] supplies the offset instead
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
OBSERVABLES = ("events", "frame", "above") + NAMES + REGISTERS + ("esp",)

MUTATIONS = ("alloc_not_called", "alloc_size_off_by_eight", "alloc_flag_bit_lost",
             "alloc_arg_order_swapped", "node_null_despite_alloc",
             "node_words_not_zeroed", "node_last_word_kept", "unlink_skipped",
             "prev_sign_test_flipped", "prev_not_complemented",
             "next_back_not_written",
             "header_word_not_written", "head_back_link_is_this",
             "header_offset_lost", "eax_is_zero", "ecx_is_the_header",
             "edx_is_not_the_header", "ebx_not_kept", "ebp_not_restored",
             "esp_off_by_four", "return_word_missing", "saved_ebp_word_missing")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def signed(value):
    return value - 0x100000000 if value & 0x80000000 else value


class Mem:
    """The fake blocks as plain dwords, so the model and the rig agree."""

    def __init__(self, words):
        self.words = dict(words)

    def r32(self, address):
        return self.words.get(address, 0)

    def w32(self, address, value):
        self.words[address] = value & M32

    def block(self, base, size):
        return b"".join(dword(self.r32(base + offset))
                        for offset in range(0, size, 4))


def image(case):
    """The dwords a case puts in the fake blocks."""
    words = {}
    for base, size in BLOCKS:
        block = pattern(size, (case["seed"] + base // 0x10000) & 0x7F)
        for offset in range(0, size, 4):
            words[base + offset] = struct.unpack("<I", block[offset:offset + 4])[0]
    words[OBJ] = case["first"]
    words[OBJ + 4] = case["head_next"]
    words[OBJ + 8] = case["head_prev"]
    words[NEXT + 4] = case["next_prev"]
    words[HEAD_BASE + 4] = case["head_back"]
    words[case["link"]] = case["link_next"]
    words[case["link"] + 4] = case["link_prev"]
    return Mem(words)


def incoming_of(seed):
    """The registers a call brings in that the body does not set itself."""
    return {"eax": (seed * 0x01010101 + 0x11) & M32,
            "ebx": (seed * 0x02020202 + 0x22) & M32,
            "esi": (seed * 0x04040404 + 0x44) & M32,
            "edi": (seed * 0x08080808 + 0x88) & M32,
            "ebp": (seed * 0x10101010 + 0x1F000000) & M32}


def unlink(mem, link, mutation=None):
    """The unlink half of the surgery at 0x610719..0x61073f."""
    following = mem.r32(link)
    if not following or mutation == "unlink_skipped":
        return
    previous = mem.r32(link + 4)
    negative = signed(previous) < 0
    if mutation == "prev_sign_test_flipped":
        negative = not negative
    if negative:
        target = previous if mutation == "prev_not_complemented" \
            else (~previous) & M32
    else:
        target = (previous + link - mem.r32(following + 4)) & M32
    mem.w32(target, following)
    following = mem.r32(link)                    # 0x610735 reads it again
    previous = mem.r32(link + 4)                 # 0x610737, the store may have
    if mutation != "next_back_not_written":      # landed on the link itself
        mem.w32(following + 4, previous)         # 0x61073a
    mem.w32(link, 0)                             # 0x61073d, the head relink
    mem.w32(link + 4, 0)                         # rewrites both words next


def relink_head(mem, link, this, answer, mutation=None):
    """The head half at 0x610742..0x61077a, and the header it returns."""
    header = this if mutation == "header_offset_lost" else this + HEADER_EXTRA
    mem.w32(link, header)                        # 0x610745 stores the address
    previous = mem.r32(header + 4)               # 0x610747
    mem.w32(link + 4, previous)                  # 0x61074a
    previous = mem.r32(header + 4)               # 0x61074d reads it again
    if signed(previous) < 0:                     # 0x610754 not taken
        target = (~previous) & M32               # 0x610756
    elif signed(mem.r32(this)) < 0:              # 0x610766, the offset form
        target = (previous + header
                  - mem.r32(mem.r32(header) + 4)) & M32
    else:
        target = (previous + mem.r32(this)) & M32    # 0x61076f
    mem.w32(target, link if mutation != "head_back_link_is_this" else this)
    if mutation != "header_word_not_written":
        mem.w32(header + 4, answer)
    return header


def simulate(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    this, w1, w2 = case["this"], case["w1"], case["w2"]
    size = (w1 + SIZE_EXTRA) & M32
    flags = (w2 | FLAG_BIT) & M32
    if mutation == "alloc_size_off_by_eight":
        size = (size - 8) & M32
    if mutation == "alloc_flag_bit_lost":
        flags = w2 & M32
    words = (size, TAG, LINE, flags)
    if mutation == "alloc_arg_order_swapped":
        words = (TAG, size, LINE, flags)
    events = () if mutation == "alloc_not_called" else (("alloc", size) + words,)
    mem = image(case)
    answer = 0
    if case["alloc"] and mutation != "node_null_despite_alloc":
        answer = NODE
        kept = (0x18,) if mutation == "node_last_word_kept" else ()
        if mutation != "node_words_not_zeroed":
            for offset in ZEROED:
                if offset not in kept:
                    mem.w32(NODE + offset, 0)
    link = (case["first"] + answer) & M32 if answer else this + HEADER_EXTRA
    unlink(mem, link, mutation)
    header = relink_head(mem, link, this, answer, mutation)
    return {"events": events, "mem": mem, "link": link, "header": header,
            "answer": answer}


def show(value):
    return f"0x{value:08x}" if isinstance(value, int) else repr(value)


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (bytes, tuple)) and isinstance(want, (bytes, tuple)):
        if len(got) == len(want):
            for i in range(len(got)):
                if isinstance(got[i], (bytes, tuple)):
                    if got[i] != want[i]:
                        return describe(f"{key}[{i}]", got[i], want[i])
                elif got[i] != want[i]:
                    return (f"{key}[{i}]: got={show(got[i])} want={show(want[i])}"
                            if key == "events" else
                            f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                            f"want=0x{want[i]:02x}")
        return f"{key}: length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"{key}: got={show(got)} want={show(want)}"
    return f"{key}: got={show(got)} want={show(want)}"


class Rig:
    """One emulator; each case refills the fake blocks and hooks the callee."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = ()
        self.alloc_answer = 0
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        machine.hook(ALLOC, self.on_alloc, ALLOC_STACK)

    def on_alloc(self, machine):
        mu = machine.mu
        self.events += (("alloc", mu.reg_read(UC_X86_REG_ECX), machine.arg(0),
                         machine.arg(1), machine.arg(2), machine.arg(3)),)
        return self.alloc_answer

    def run(self, case):
        """A case dict: call the function and read back what it left."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.alloc_answer = NODE if case["alloc"] else 0
        for base, size in BLOCKS:
            mu.mem_write(base, case["mem"].block(base, size))
        mu.mem_write(ENTRY_ESP - BELOW, pattern(BELOW, case["seed"]))
        incoming = incoming_of(case["seed"])
        machine.call(FUNC, case["this"], case["w1"], case["w2"],
                     regs=incoming, limit=CALL_LIMIT)
        result = {"events": self.events,
                  "frame": bytes(mu.mem_read(ENTRY_ESP - BELOW, BELOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, 4 * (1 + ARGC)))}
        for name, (base, size) in zip(NAMES, BLOCKS, strict=False):
            result[name] = bytes(mu.mem_read(base, size))
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                          "UC_X86_REG_" + name.upper()))) for name in REGISTERS))
        result["esp"] = mu.reg_read(UC_X86_REG_ESP)
        result["eip"] = mu.reg_read(UC_X86_REG_EIP)
        return result


def build(seed, alloc, next_on, prev_form, head_form):
    """One case whose dereferences all stay inside the fake blocks.

    `next_on` says whether the link has a next to splice out, `prev_form` the
    two encodings of `[link+4]` and `head_form` the three of `[header+4]`. The
    unlink resolves to the target block and the head relink to the head block,
    whichever encoding the shape picks.
    """
    this, header = OBJ, OBJ + HEADER_EXTRA
    if alloc:
        if head_form == OFFSET:
            first = LOW_FIRST                      # the head adds an offset
        elif head_form == COMPLEMENT:
            first = LINK_OFFSET if seed % 2 else LOW_FIRST
        else:
            first = LINK_OFFSET
        link = (first + NODE) & M32
        link_prev = PREV_WORD if prev_form else (~TARGET) & M32
        if head_form == OFFSET:
            head_next, head_prev = HEAD_BASE, HEAD_WORD
            head_back = (head_prev + header - HEAD_TARGET) & M32
        elif head_form == PLAIN:
            head_next = head_back = 0
            head_prev = (HEAD_TARGET - first) & M32
        else:
            head_next = head_back = 0
            head_prev = (~HEAD_TARGET) & M32
    else:
        # the link is the header, so the unlink and the head read one word, and
        # a unlink that runs leaves the header word the head then reads at 0
        link = header
        first = HEAD_TARGET if next_on else LINK_OFFSET
        head_next = head_back = 0
        if head_form == PLAIN:
            head_prev = 0 if next_on else (HEAD_TARGET - first) & M32
        else:
            head_prev = (~HEAD_TARGET) & M32
        link_prev = head_prev
    case = {"this": this, "w1": 0x20 + seed, "w2": 0x30 + seed, "alloc": alloc,
            "first": first, "link": link, "link_next": NEXT if next_on else 0,
            "link_prev": link_prev, "next_prev": (link_prev + link - TARGET) & M32,
            "head_next": head_next, "head_prev": head_prev, "head_back": head_back,
            "seed": seed}
    case["mem"] = image(case)
    return case


SHAPES = ((1, 1, 0, COMPLEMENT), (1, 1, 1, PLAIN), (1, 0, 0, OFFSET),
          (1, 1, 1, OFFSET), (1, 0, 1, COMPLEMENT), (1, 1, 0, PLAIN),
          (0, 0, 0, COMPLEMENT), (0, 1, 0, COMPLEMENT), (0, 0, 1, PLAIN),
          (0, 1, 1, PLAIN))


def fixed_cases():
    """The shapes enumerated before the random ones: the alloc answer on and off
    against a next that is there or not, both encodings of the link word and the
    three of the header word."""
    return tuple(build(index, *shape) for index, shape in enumerate(SHAPES))


def make_case(rng, seed):
    """A shape drawn at random from the same safe family. A null answer leaves
    the link on the header, so the header offset form, which needs a negative
    `[this]`, is only drawn with an answer."""
    alloc = rng.randrange(2)
    head_form = (rng.choice((COMPLEMENT, PLAIN, OFFSET)) if alloc
                 else rng.choice((COMPLEMENT, PLAIN)))
    return build(seed, alloc, rng.randrange(2), rng.randrange(2), head_form)


def frame_image(case, mutation):
    """The frame under the entry ESP: the four pushes of the entry, the four
    words of the alloc call and the return word that call left."""
    incoming = incoming_of(case["seed"])
    data = bytearray(pattern(BELOW, case["seed"]))
    if mutation != "saved_ebp_word_missing":
        data[0x24:0x28] = dword(incoming["ebp"])
    data[0x20:0x24] = dword(incoming["ebx"])
    data[0x1C:0x20] = dword(incoming["esi"])
    data[0x18:0x1C] = dword(incoming["edi"])
    size = (case["w1"] + SIZE_EXTRA) & M32
    flags = (case["w2"] | FLAG_BIT) & M32
    if mutation == "alloc_size_off_by_eight":
        size = (size - 8) & M32
    if mutation == "alloc_flag_bit_lost":
        flags = case["w2"] & M32
    data[0x14:0x18] = dword(flags)
    data[0x10:0x14] = dword(LINE)
    data[0x0C:0x10] = dword(TAG)
    data[0x08:0x0C] = dword(size)
    if mutation != "return_word_missing":
        data[0x04:0x08] = dword(ALLOC_RET)
    return bytes(data)


def above_image(case):
    """The words at and above the entry ESP: the return address and the three
    words the callee pops and leaves as they came."""
    return (dword(emu.RET_MAGIC) + dword(case["this"]) + dword(case["w1"]) +
            dword(case["w2"]))


def expected_of(case, want, mutation):
    """What the run should end with, from the model only."""
    incoming = incoming_of(case["seed"])
    answer = 0 if mutation == "eax_is_zero" else want["answer"]
    return {
        "events": want["events"],
        "frame": frame_image(case, mutation),
        "above": above_image(case),
        "object": want["mem"].block(OBJ, OBJ_SIZE),
        "next": want["mem"].block(NEXT, NEXT_SIZE),
        "target": want["mem"].block(TARGET, TARGET_SIZE),
        "head": want["mem"].block(HEAD_TARGET, HEAD_SIZE),
        "node": want["mem"].block(NODE, NODE_SIZE),
        "link": want["mem"].block(LINK, LINK_SIZE),
        "headbase": want["mem"].block(HEAD_BASE, HEAD_BASE_SIZE),
        "low": want["mem"].block(LOW, LOW_SIZE),
        "eax": answer,
        "ebx": 0 if mutation == "ebx_not_kept" else incoming["ebx"],
        "ecx": want["header"] if mutation == "ecx_is_the_header" else want["link"],
        "edx": 0 if mutation == "edx_is_not_the_header" else want["header"],
        "esi": incoming["esi"],
        "edi": incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


def check(exe, seed, count, mutation=None):
    """Run the cases and return the first difference, or None."""
    rig = Rig(exe)
    fixed = fixed_cases()
    rng = random.Random(seed)
    for number in range(1, count + 1):
        case = fixed[number - 1] if number <= len(fixed) else make_case(rng, number)
        got = rig.run(case)
        want = expected_of(case, simulate(case, mutation), mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case['seed']:02x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip={got['eip']:08x}")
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
    if args.count < 0:
        parser.error("--count must not be negative")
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
