# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x600960 DT1 tile owner search of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python dt1_owner_of_tile.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00600960

`FUN_00600960` (89 bytes, 0x600960..0x6009b8) takes one stack argument, a tile
address, and removes it with `ret 4`. It walks the process-wide DT1 cache
headed by `DAT_008adbb4` and answers the loaded DT1 whose tile array holds that
address, or 0 when the cache runs out. The body is 78 bytes
(`game-functions.tsv` line 9161); the oracle checks 89, the body plus the 11
bytes of stack-alignment padding.

    00600960  PUSH EBP
    00600961  MOV EBP,ESP
    00600963  PUSH EBX
    00600964  PUSH ESI
    00600965  PUSH EDI
    00600966  MOV EDI,dword ptr [0x008adbb4] ; the cache head
    0060096c  TEST EDI,EDI
    0060096e  JZ 0x006009b0
    00600970  MOV EBX,dword ptr [EBP + 0x8]  ; the tile
    00600973  JMP 0x00600980
    00600980  MOV EAX,dword ptr [EDI + 0x104] ; the node's DT1
    00600986  MOV EDX,dword ptr [EAX + 0x10c] ; the tile count
    0060098c  XOR ECX,ECX
    0060098e  TEST EDX,EDX
    00600990  JLE 0x006009a6
    00600992  MOV ESI,dword ptr [EAX + 0x110] ; the tile array
    00600998  CMP EBX,ESI
    0060099a  JZ 0x006009b2
    0060099c  ADD ECX,0x1
    0060099f  ADD ESI,0x60
    006009a2  CMP ECX,EDX
    006009a4  JL 0x00600998
    006009a6  MOV EDI,dword ptr [EDI + 0x10c] ; the next node
    006009ac  TEST EDI,EDI
    006009ae  JNZ 0x00600980
    006009b0  XOR EAX,EAX
    006009b2  POP EDI
    006009b3  POP ESI
    006009b4  POP EBX
    006009b5  POP EBP
    006009b6  RET 0x4

The node layout is the one dt1.md gives for `DAT_008adbb4`: the DT1 at `+0x104`
and the next node at `+0x10c`. A DT1 keeps its tile count at `+0x10c` and its
tiles at `+0x110`, a tile 0x60 bytes. The count is tested signed, so a negative
or zero count skips the array and leaves `ECX` at 0. `EBX`, `ESI`, `EDI` and
`EBP` are popped. Beyond the answer, and only once the walker has visited a
cache node, `ECX` holds the index it reached and `EDX` the last count word it
read; an empty cache answers before either is written, so both keep their
incoming values. The other observables are the four buffers and the two stack
windows. The 11 bytes at `0x600975` are stack-alignment padding the `JMP`
skips. `XrefsTo 0x600960` on 2026-12-10 lists no reference. `--mutation-check`
plants one defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x600960
NAME = "dt1_owner_of_tile"
CACHE = 0x8ADBB4                           # DAT_008adbb4, the DT1 cache head
NODES = emu.HEAP + 0x100000                # the cache node area
NODE_SIZE = 0x120
NODE_COUNT = 5
NODE_DT1 = 0x104                           # the loaded DT1 inside a node
NODE_NEXT = 0x10c                          # the next node inside a node
DT1S = emu.HEAP + 0x200000                 # the DT1 area
DT1_SIZE = 0x120
DT1_COUNT = 0x10c                          # the tile count inside a DT1
DT1_TILES = 0x110                          # the tile array inside a DT1
TILES = emu.HEAP + 0x300000                # the tile arrays
TILE_SIZE = 0x60
TILE_MAX = 5
TILE_STRIDE = 0x200                        # TILE_MAX tiles plus slack
GUARD = emu.HEAP + 0x40000                 # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "535657"            # PUSH EBX, PUSH ESI, PUSH EDI
                      "8b3db4db8a00"      # MOV EDI,[0x8adbb4]
                      "85ff"              # TEST EDI,EDI
                      "7440"              # JZ 0x6009b0
                      "8b5d08"            # MOV EBX,[EBP+0x8]
                      "eb0b"              # JMP 0x600980
                      "8da42400000000"    # LEA ESP,[ESP+0], alignment padding
                      "8d642400"          # LEA ESP,[ESP+0], alignment padding
                      "8b8704010000"      # MOV EAX,[EDI+0x104]
                      "8b900c010000"      # MOV EDX,[EAX+0x10c]
                      "33c9"              # XOR ECX,ECX
                      "85d2"              # TEST EDX,EDX
                      "7e14"              # JLE 0x6009a6
                      "8bb010010000"      # MOV ESI,[EAX+0x110]
                      "3bde"              # CMP EBX,ESI
                      "7416"              # JZ 0x6009b2
                      "83c101"            # ADD ECX,0x1
                      "83c660"            # ADD ESI,0x60
                      "3bca"              # CMP ECX,EDX
                      "7cf2"              # JL 0x600998
                      "8bbf0c010000"      # MOV EDI,[EDI+0x10c]
                      "85ff"              # TEST EDI,EDI
                      "75d0"              # JNZ 0x600980
                      "33c0"              # XOR EAX,EAX
                      "5f5e5b5d"          # POP EDI, POP ESI, POP EBX, POP EBP
                      "c20400")           # RET 0x4
assert len(STOCK) == 0x6009B9 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                   # the return word plus one word
ESP_AFTER_RET = ENTRY_ESP + 4 + 4         # RET 0x4 pops the return and the word
ARG_VALUE = 4                             # ENTRY_ESP + 0x4, the stack word
SAVED_EBP = 0x1C                          # ENTRY_ESP - 0x4
SAVED_EBX = 0x18                          # ENTRY_ESP - 0x8
SAVED_ESI = 0x14                          # ENTRY_ESP - 0xc
SAVED_EDI = 0x10                          # ENTRY_ESP - 0x10
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The seven registers the entry sees."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0C0C0000 + low, "edx": 0x99990000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def node_at(index):
    return NODES + index * NODE_SIZE


def dt1_at(index):
    return DT1S + index * DT1_SIZE


def tile_base(index):
    return TILES + index * TILE_STRIDE


def tile_at(index, slot):
    return tile_base(index) + slot * TILE_SIZE


def flat_tiles(counts):
    """The tile addresses a case puts in the arrays, in walk order."""
    out = []
    for entry, count in enumerate(counts):
        for slot in range(max(0, count)):
            out.append(tile_at(entry, slot))
    return out


def fixed_cases():
    """Six shapes: an empty cache, a hit in the only node, a miss, a hit in the
    last node, a node whose count is negative before a hit, and a lone node
    whose count is negative, which the entry must skip without stepping ECX."""
    return [((), None, 111),
            ((3,), 1, 112),
            ((2, 4), None, 113),
            ((1, 2, 3), 5, 114),
            ((0, -2, 4), 3, 115),
            ((-2,), None, 117)]


def random_case(rng):
    """The per-node tile counts, which tile the entry looks for and the seed."""
    length = rng.randrange(6)
    counts = tuple(rng.choice((-2, -1, 0, 1, 2, 3, 4, 5)) for _ in range(length))
    return (counts, rng.choice((None, None, 0, 1, 2, 3, 4, 5, 9)),
            rng.getrandbits(24))


def walk_of(case, mutation):
    """The answer, `ECX` and `EDX` the entry leaves. An empty `counts` leaves
    `ECX` and `EDX` at the values the entry was handed."""
    (counts, target_pick, seed) = case
    incoming = incoming_of(seed)
    tiles = flat_tiles(counts)
    target = (tiles[target_pick] if target_pick is not None
              and target_pick < len(tiles) else GUARD)
    order = list(range(len(counts)))
    if mutation == "first_entry_skipped":
        order = order[1:]
    elif mutation == "list_is_reversed":
        order = order[::-1]
    if mutation == "last_entry_not_reached" and len(order) > 1:
        order = order[:1]
    words = list(counts)
    if mutation == "head_null_runs_on" and not order:
        order = [0]
        words = [0]
    eax = 0
    ecx = incoming["ecx"]
    edx = incoming["edx"]
    hit_entry = None
    hit_slot = None
    for entry in order:
        word = words[entry]
        eax = dt1_at(entry)
        edx = word & MASK                    # the count word as the entry reads it
        ecx = 0
        bound = word
        if mutation == "count_is_taken_as_absolute":
            bound = abs(word)
        if mutation == "bound_is_count_plus_one":
            bound = word + 1
        if mutation == "bound_is_count_minus_one" and word > 1:
            bound = word - 1
        if bound <= 0:
            continue
        for slot in range(bound):
            if mutation != "target_is_not_compared" and target == tile_at(entry, slot):
                hit_entry, hit_slot = entry, slot
                break
            ecx = slot + 1
        if hit_entry is not None:
            break
    if hit_entry is None:
        eax = dt1_at(order[-1]) if (mutation == "miss_returns_the_last_dt1"
                                    and order) else 0
    elif mutation == "match_returns_the_node":
        eax = node_at(hit_entry)
    elif mutation == "match_returns_the_tile":
        eax = tile_at(hit_entry, hit_slot)
    elif mutation == "match_returns_the_first_dt1":
        eax = dt1_at(order[0]) if order else 0
    if mutation == "ecx_keeps_the_incoming":
        ecx = incoming["ecx"]
    if mutation == "edx_keeps_the_incoming":
        edx = incoming["edx"]
    return eax, ecx, edx


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the four buffers,
    the cache slot and the two stack windows."""
    (counts, target_pick, seed) = case
    incoming = incoming_of(seed)
    eax, ecx, edx = walk_of(case, mutation)
    registers = dict(incoming)
    registers.update({"eax": eax, "ecx": ecx, "edx": edx})
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    below = bytearray(pattern(STACK_WINDOW, seed))
    for name, index, value in (("ebp", SAVED_EBP, incoming["ebp"]),
                               ("ebx", SAVED_EBX, incoming["ebx"]),
                               ("esi", SAVED_ESI, incoming["esi"]),
                               ("edi", SAVED_EDI, incoming["edi"])):
        if mutation != f"saved_{name}_missing":
            below[index:index + 4] = dword(value)
    esp = ENTRY_ESP + 12 if mutation == "ret_is_not_4" else ESP_AFTER_RET
    nodes = bytearray(pattern(NODE_SIZE * NODE_COUNT, seed))
    dt1s = bytearray(pattern(DT1_SIZE * NODE_COUNT, seed))
    tiles = bytearray(pattern(TILE_STRIDE * NODE_COUNT, seed))
    for entry, word in enumerate(counts):
        nodes[node_off(entry) + NODE_DT1:node_off(entry) + NODE_DT1 + 4] = \
            dword(dt1_at(entry))
        nxt = node_off(entry + 1) if entry + 1 < len(counts) else -1
        nodes[node_off(entry) + NODE_NEXT:node_off(entry) + NODE_NEXT + 4] = \
            dword(NODES + nxt if nxt >= 0 else 0)
        if mutation != "tile_count_word_written":
            dt1s[dt1_off(entry) + DT1_COUNT:dt1_off(entry) + DT1_COUNT + 4] = \
                dword(word)
        if mutation != "tile_array_word_written":
            dt1s[dt1_off(entry) + DT1_TILES:dt1_off(entry) + DT1_TILES + 4] = \
                dword(tile_base(entry))
    if mutation == "dt1s_written":
        dt1s = bytearray(b"\x00" * 4 + bytes(dt1s)[4:])
    if mutation == "tiles_written":
        tiles = bytearray(b"\x00" * 4 + bytes(tiles)[4:])
    if mutation == "nodes_written":
        nodes = bytearray(b"\x00" * 4 + bytes(nodes)[4:])
    cache = 0 if (not counts or mutation == "cache_slot_written") else NODES
    return {"registers": registers, "esp": esp, "nodes": bytes(nodes),
            "dt1s": bytes(dt1s), "tiles": bytes(tiles), "cache": cache,
            "guard": guard_of(case, mutation), "above": above_of(case, mutation),
            "below": bytes(below)}


def node_off(index):
    return index * NODE_SIZE


def dt1_off(index):
    return index * DT1_SIZE


def above_of(case, mutation):
    """The 0x20 bytes at the entry ESP: the return word and the tile word."""
    (counts, target_pick, seed) = case
    tiles = flat_tiles(counts)
    value = (tiles[target_pick] if target_pick is not None
             and target_pick < len(tiles) else GUARD)
    above = bytearray(pattern(STACK_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    above[ARG_VALUE:ARG_VALUE + 4] = dword(value)
    if mutation == "above_word_written":
        above[8:12] = dword(0)
    return bytes(above)


def guard_of(case, mutation):
    """The guard buffer, which the entry must leave alone."""
    guard = pattern(GUARD_SIZE, case[2])
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    return bytes(guard)


MUTATIONS = ("head_null_runs_on", "first_entry_skipped", "list_is_reversed",
             "last_entry_not_reached", "bound_is_count_plus_one",
             "bound_is_count_minus_one", "count_is_taken_as_absolute",
             "target_is_not_compared", "match_returns_the_node",
             "match_returns_the_tile", "match_returns_the_first_dt1",
             "miss_returns_the_last_dt1", "ecx_keeps_the_incoming",
             "edx_keeps_the_incoming", "eax_clobbered", "ebx_clobbered",
             "ecx_clobbered", "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "saved_ebp_missing", "saved_ebx_missing",
             "saved_esi_missing", "saved_edi_missing", "ret_is_not_4",
             "above_word_written", "return_word_written", "nodes_written",
             "dt1s_written", "tiles_written", "guard_written",
             "cache_slot_written", "tile_count_word_written",
             "tile_array_word_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the entry with the cache, the nodes, the DT1s, the
    tile arrays and the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")

    def run(self, case):
        """(the per-node tile counts, which tile the entry looks for, the
        seed)."""
        machine = self.machine
        mu = machine.mu
        (counts, target_pick, seed) = case
        incoming = incoming_of(seed)
        tiles = flat_tiles(counts)
        target = (tiles[target_pick] if target_pick is not None
                  and target_pick < len(tiles) else GUARD)
        mu.mem_write(NODES, pattern(NODE_SIZE * NODE_COUNT, seed))
        mu.mem_write(DT1S, pattern(DT1_SIZE * NODE_COUNT, seed))
        mu.mem_write(TILES, pattern(TILE_STRIDE * NODE_COUNT, seed))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        for entry, word in enumerate(counts):
            machine.w32(node_at(entry) + NODE_DT1, dt1_at(entry))
            nxt = node_at(entry + 1) if entry + 1 < len(counts) else 0
            machine.w32(node_at(entry) + NODE_NEXT, nxt)
            machine.w32(dt1_at(entry) + DT1_COUNT, word)
            machine.w32(dt1_at(entry) + DT1_TILES, tile_base(entry))
        machine.w32(CACHE, 0 if not counts else NODES)
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, target, limit=CALL_LIMIT, ecx=incoming["ecx"],
                     edx=incoming["edx"],
                     regs=dict((name, incoming[name])
                               for name in ENTRY_REGISTERS))
        return {"registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "nodes": bytes(mu.mem_read(NODES, NODE_SIZE * NODE_COUNT)),
                "dt1s": bytes(mu.mem_read(DT1S, DT1_SIZE * NODE_COUNT)),
                "tiles": bytes(mu.mem_read(TILES, TILE_STRIDE * NODE_COUNT)),
                "cache": machine.r32(CACHE),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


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
                return (f"case {number} FUN_{FUNC:08x} counts={case[0]} "
                        f"pick={case[1]} "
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
    fixed = len(fixed_cases())
    print(f"ok: {max(options.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()