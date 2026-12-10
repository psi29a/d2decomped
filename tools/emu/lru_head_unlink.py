# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x609120 LRU head unlink of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python lru_head_unlink.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00609120

`FUN_00609120` (46 bytes, 0x609120..0x60914e) takes the cache in `EDX`, reads
no stack word and returns on a bare `RET`. It is the head path of the unlink
`FUN_00609180` does for one entry: that caller loads `[EDX+0x18]` into `ECX`,
reports the internal error of line 0x172 when its entry is null, and tail-jumps
here when the entry is the head (`CMP EAX,ECX` / `JNZ 0x6091b3` / `JMP
0x609120`), so the entry it was handed is the head and this function reads it
again itself.

    00609120  MOV EAX,dword ptr [EDX + 0x18] ; the head of the used list
    00609123  PUSH ESI
    00609124  XOR ESI,ESI                    ; ESI is the zero the stores use
    00609126  CMP EAX,ESI
    00609128  JNZ 0x0060912e
    0060912a  XOR EAX,EAX                    ; an empty list answers 0
    0060912c  POP ESI
    0060912d  RET
    0060912e  MOV ECX,dword ptr [EAX + 0xc]  ; the node's next
    00609131  CMP ECX,ESI
    00609133  MOV dword ptr [EDX + 0x18],ECX ; the new head, written on both paths
    00609136  JZ 0x00609143                  ; the node was the last one
    00609138  MOV dword ptr [ECX + 0x10],ESI ; the new head has no previous
    0060913b  MOV dword ptr [EAX + 0xc],ESI
    0060913e  MOV dword ptr [EAX + 0x10],ESI
    00609141  POP ESI
    00609142  RET
    00609143  MOV dword ptr [EDX + 0x1c],ESI ; the tail goes with the last node
    00609146  MOV dword ptr [EAX + 0xc],ESI
    00609149  MOV dword ptr [EAX + 0x10],ESI
    0060914c  POP ESI
    0060914d  RET

So `+0x18` is the head of the used list and `+0x1c` its tail (the fields
frontier-ring.md reads for `lru_init` and `lru_evict`), a node holds its next
at `+0xc` and its previous at `+0x10`, and the unlinked node comes back in
`EAX` with its two links cleared. `ECX` ends holding the new head on the paths
that unlink one, and keeps its entry value on the empty one. There is no
callee, so the rig runs the real bytes over blocks it writes itself.

`XrefsTo 0x609120` on 2026-12-10 lists the one tail jump at `0x6091ae` inside
`FUN_00609180`. The fixed cases walk four list shapes, empty, one node, two
nodes and three; the random cases draw a shape at random. `--mutation-check`
plants one defect at a time in the model and requires each of them to be
caught. Checks game.exe only.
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
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x609120
NAME = "lru_head_unlink"
HEAD = 0x18                               # the cache word holding the head
TAIL = 0x1C                               # the cache word holding the tail
NEXT = 0x0C                               # a node's next
PREV = 0x10                               # a node's previous
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("8b4218"            # MOV EAX,[EDX+0x18]
                      "56"                # PUSH ESI
                      "33f6"              # XOR ESI,ESI
                      "3bc6"              # CMP EAX,ESI
                      "7504"              # JNZ 0x60912e
                      "33c0"              # XOR EAX,EAX
                      "5ec3"              # POP ESI, RET
                      "8b480c"            # MOV ECX,[EAX+0xc]
                      "3bce"              # CMP ECX,ESI
                      "894a18"            # MOV [EDX+0x18],ECX
                      "740b"              # JZ 0x609143
                      "897110"            # MOV [ECX+0x10],ESI
                      "89700c"            # MOV [EAX+0xc],ESI
                      "897010"            # MOV [EAX+0x10],ESI
                      "5ec3"              # POP ESI, RET
                      "89721c"            # MOV [EDX+0x1c],ESI
                      "89700c"            # MOV [EAX+0xc],ESI
                      "897010"            # MOV [EAX+0x10],ESI
                      "5ec3")             # POP ESI, RET
MASK = 0xFFFFFFFF
CACHE = emu.HEAP + 0x10000                # the cache block EDX names
NODES = tuple(emu.HEAP + 0x11000 + 0x100 * index for index in range(3))
CACHE_WINDOW = 0x40
NODE_WINDOW = 0x20
SHAPES = ("empty", "one", "two", "three")
COUNT_OF = {"empty": 0, "one": 1, "two": 2, "three": 3}
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                   # no stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 4             # the return word, then a bare RET
SAVED_ESI = 28                            # the PUSH ESI word inside the below window
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees: the cache in EDX, the rest one value each."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": CACHE,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """The four list shapes: empty, one node, two nodes and three."""
    return [(shape, number + 1) for number, shape in enumerate(SHAPES)]


def random_case(rng):
    """A shape at random and a seed for the block patterns."""
    return (rng.choice(SHAPES), rng.getrandbits(24))


def blocks_of(shape, seed):
    """What the cache and the three nodes hold going in: a pattern with no zero
    byte, then the list fields this shape sets."""
    incoming = incoming_of(seed)
    count = COUNT_OF[shape]
    cache = bytearray(pattern(CACHE_WINDOW, seed))
    cache[HEAD:HEAD + 4] = dword(NODES[0] if count else 0)
    cache[TAIL:TAIL + 4] = dword(NODES[count - 1] if count else 0)
    nodes = []
    for index in range(3):
        block = bytearray(pattern(NODE_WINDOW, seed + 0x100 + index))
        if index < count:
            block[NEXT:NEXT + 4] = dword(NODES[index + 1] if index + 1 < count else 0)
            block[PREV:PREV + 4] = dword(NODES[index - 1] if index else 0)
        nodes.append(bytes(block))
    return (bytes(cache), tuple(nodes), incoming)


def model(case, mutation=None):
    """What the entry should leave: the seven registers, the ESP, the two stack
    windows and the bytes of the cache and of the three nodes."""
    (shape, seed) = case
    (cache, nodes, incoming) = blocks_of(shape, seed)
    count = COUNT_OF[shape]
    registers = dict(incoming)
    cache_block = bytearray(cache)
    node_blocks = [bytearray(block) for block in nodes]
    zero = 1 if mutation == "cleared_with_one" else 0
    if count == 0:
        registers["eax"] = 0
        if mutation == "empty_returns_one":
            registers["eax"] = 1
        elif mutation == "ecx_is_new_head":
            registers["ecx"] = NODES[0]
    else:
        new_head = 0 if mutation == "next_read_is_prev" else (
            NODES[1] if count > 1 else 0)
        registers["eax"] = NODES[0]
        registers["ecx"] = new_head
        if mutation == "eax_is_zero":
            registers["eax"] = 0
        elif mutation == "eax_is_new_head":
            registers["eax"] = new_head
        if mutation != "head_not_written":
            cache_block[HEAD:HEAD + 4] = dword(new_head)
        if mutation == "head_is_tail":
            cache_block[HEAD:HEAD + 4] = dword(NODES[count - 1])
        if count == 1:
            if mutation != "tail_not_cleared":
                cache_block[TAIL:TAIL + 4] = dword(0)
        elif mutation == "tail_cleared_when_two":
            cache_block[TAIL:TAIL + 4] = dword(0)
        if count > 1 and mutation != "new_head_prev_not_cleared":
            node_blocks[1][PREV:PREV + 4] = dword(zero)
        entry_next = NODES[1] if count > 1 else 0
        entry_prev = NODES[count - 2] if count > 1 else 0
        node_blocks[0][NEXT:NEXT + 4] = dword(
            entry_next if mutation == "node_next_not_cleared" else zero)
        node_blocks[0][PREV:PREV + 4] = dword(
            entry_prev if mutation == "node_prev_not_cleared" else zero)
        if mutation == "node_canary_written":
            node_blocks[0][4:8] = dword(0)
    if mutation == "cache_canary_written":
        cache_block[0x20:0x24] = dword(0)
    if mutation == "ecx_is_incoming":
        registers["ecx"] = incoming["ecx"]
    if mutation == "edx_clobbered":
        registers["edx"] = 0
    if mutation == "esi_not_restored":
        registers["esi"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebp_clobbered":
        registers["ebp"] = 0
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation == "saved_esi_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = pattern(STACK_WINDOW, seed)[SAVED_ESI:
                                                                     SAVED_ESI + 4]
    if mutation == "below_written":
        below[0:4] = dword(0)
    above = dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET
    bundle = {"cache": bytes(cache_block),
              "nodes": tuple(bytes(block) for block in node_blocks),
              "esp": esp, "below": bytes(below), "above": bytes(above)}
    bundle.update(registers)
    return bundle


MUTATIONS = ("empty_returns_one", "ecx_is_new_head", "eax_is_zero",
             "eax_is_new_head", "ecx_is_incoming", "head_not_written",
             "head_is_tail", "tail_not_cleared", "tail_cleared_when_two",
             "next_read_is_prev", "new_head_prev_not_cleared",
             "node_next_not_cleared", "node_prev_not_cleared",
             "cleared_with_one", "cache_canary_written",
             "node_canary_written", "edx_clobbered", "esi_not_restored",
             "ebx_clobbered", "edi_clobbered", "ebp_clobbered",
             "saved_esi_missing", "below_written", "above_written",
             "esp_off_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("cache", "nodes", "below", "above"):
        left = got if isinstance(got, bytes) else b"".join(got)
        right = want if isinstance(want, bytes) else b"".join(want)
        for index in range(min(len(left), len(right))):
            if left[index] != right[index]:
                return (f"first difference at +0x{index:x}: got=0x{left[index]:02x} "
                        f"want=0x{right[index]:02x} (length {len(left)}/{len(right)})")
        return f"length got={len(left)} want={len(right)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the real bytes; each case refills the blocks."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")

    def run(self, case):
        """(the shape, the seed): write the blocks, run the entry, read back."""
        machine = self.machine
        mu = machine.mu
        (cache, nodes, incoming) = blocks_of(case[0], case[1])
        mu.mem_write(CACHE, cache)
        for index, block in enumerate(nodes):
            mu.mem_write(NODES[index], block)
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[1]))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, case[1]))
        machine.call(FUNC, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"cache": bytes(mu.mem_read(CACHE, CACHE_WINDOW)),
                  "nodes": tuple(bytes(mu.mem_read(NODES[index], NODE_WINDOW))
                                 for index in range(3)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                      "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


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
        for key in ("cache", "nodes", "esp", "below", "above") + REGISTERS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} shape={case[0]} "
                        f"seed=0x{case[1]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{got['eip']:08x}")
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