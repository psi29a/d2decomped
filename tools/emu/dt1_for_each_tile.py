# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6008d0 DT1 tile walk of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python dt1_for_each_tile.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006008d0

`FUN_006008d0` (129 bytes, 0x6008d0..0x600951) takes two stack words — the
callback and a word — and ends on `RET 0x8`.

    006008d0  PUSH EBP
    006008d6  CMP dword ptr [EBP + 0x8],0x0    ; the callback
    006008da  MOV EAX,[0x008adbb4]             ; the DT1 cache head
    006008df  MOV [EBP - 0x4],EAX              ; the walking node
    006008e2  MOV dword ptr [EBP - 0x8],0x0    ; the call count
    006008e9  JNZ 0x006008f3
    006008eb  XOR EAX,EAX                      ; no callback: 0
    006008f0  RET 0x8
    006008f3  TEST EAX,EAX
    006008f5  JZ 0x00600948                    ; no cache: the count 0
    006008f7  PUSH EBX / ESI / EDI             ; (three single-byte pushes)
    006008fa  LEA EBX,[EBX+0x0]                ; 6 padding bytes
    00600900  MOV EAX,[EBP - 0x4]
    00600903  MOV ESI,[EAX + 0x104]            ; the node's DT1
    00600909  XOR EDI,EDI
    0060090b  CMP dword ptr [ESI + 0x10c],EDI  ; its tile count, signed
    00600911  JLE 0x00600935
    00600913  XOR EBX,EBX
    00600915  MOV ECX,[ESI + 0x110]            ; the tiles
    0060091b  MOV EDX,[EBP + 0xc]              ; the word
    0060091e  ADD ECX,EBX                      ; 0x60 per tile
    00600920  CALL dword ptr [EBP + 0x8]       ; callback(&tile, word)
    00600923  ADD dword ptr [EBP - 0x8],0x1    ; the count
    0060092a  ADD EBX,0x60
    0060092d  CMP EDI,[ESI + 0x10c]
    00600933  JL 0x00600915
    00600935  MOV ECX,[EBP - 0x4]
    00600938  MOV EAX,[ECX + 0x10c]            ; the next node
    00600940  MOV [EBP - 0x4],EAX
    00600943  JNZ 0x00600900
    00600945  POP EDI / ESI / EBX
    00600948  MOV EAX,[EBP - 0x8]              ; the count is the answer
    0060094e  RET 0x8

The cache is the one `dt1_cache_find` (0x600710) and `dt1_owner_of_tile`
(0x600960) walk: nodes head at `DAT_008adbb4` and follow `+0x10c`, each
node's DT1 sits at `+0x104`, its tile count at `+0x10c` (signed, so a count
of 0 or less skips the array) and its tiles at `+0x110` with a `0x60` step.
For each tile the callback runs with `ECX` at the tile and `EDX` at the
stack word; the count of those calls is the answer. A null callback answers
0 at once, a null head leaves the count at 0. `EBX`, `ESI` and `EDI` are
saved and restored; `ECX` ends at the last node (the incoming value on the
two short paths) and `EDX` at the word once a tile ran.

`XrefsTo 0x6008d0` on 2026-12-11 lists no reference.

The rig writes a fake cache (0 to 4 nodes, counts from -3 to 5) into the
heap and answers the callback through a stub slot, so the oracle records
every (tile, word) pair and the registers around it. The 64-byte window
below the entry ESP holds the saved `EBP`, the two locals and the three
saved registers. `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x6008D0
NAME = "dt1_for_each_tile"
END = 0x600951
GLOBAL = 0x8ADBB4                            # the DT1 cache head
CB_RETURN = 0x600923                         # what the callback CALL pushed
NODE_SIZE = 0x200                            # the fake node / DT1 stride
STRIDE = 0x60                                # one tile
TILE_AREA = 0x1000                           # the tile area per node
NODES = emu.HEAP + 0x50000
DTS = emu.HEAP + 0x55000
TILES = emu.HEAP + 0x60000
STACK_WINDOW = 0x80
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                     # machine.call reserves the return word + 2 args
ESP_AFTER_RET = SP_INIT                      # the RET 0x8 pops it and the two words
CALL_LIMIT = 100000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"               # PUSH EBP
                      "8bec"             # MOV EBP,ESP
                      "83ec08"           # SUB ESP,0x8
                      "837d0800"         # CMP dword [EBP+0x8],0x0
                      "a1b4db8a00"       # MOV EAX,[0x8adbb4]
                      "8945fc"           # MOV [EBP-0x4],EAX
                      "c745f800000000"   # MOV dword [EBP-0x8],0x0
                      "7508"             # JNZ 0x6008f3
                      "33c0"             # XOR EAX,EAX
                      "8be5"             # MOV ESP,EBP
                      "5d"               # POP EBP
                      "c20800"           # RET 0x8
                      "85c0"             # TEST EAX,EAX
                      "7451"             # JZ 0x600948
                      "53"               # PUSH EBX
                      "56"               # PUSH ESI
                      "57"               # PUSH EDI
                      "8d9b00000000"     # LEA EBX,[EBX+0x0] (padding)
                      "8b45fc"           # MOV EAX,[EBP-0x4]
                      "8bb004010000"     # MOV ESI,[EAX+0x104]
                      "33ff"             # XOR EDI,EDI
                      "39be0c010000"     # CMP [ESI+0x10c],EDI
                      "7e22"             # JLE 0x600935
                      "33db"             # XOR EBX,EBX
                      "8b8e10010000"     # MOV ECX,[ESI+0x110]
                      "8b550c"           # MOV EDX,[EBP+0xc]
                      "03cb"             # ADD ECX,EBX
                      "ff5508"           # CALL dword [EBP+0x8]
                      "8345f801"         # ADD dword [EBP-0x8],0x1
                      "83c701"           # ADD EDI,0x1
                      "83c360"           # ADD EBX,0x60
                      "3bbe0c010000"     # CMP EDI,[ESI+0x10c]
                      "7ce0"             # JL 0x600915
                      "8b4dfc"           # MOV ECX,[EBP-0x4]
                      "8b810c010000"     # MOV EAX,[ECX+0x10c]
                      "85c0"             # TEST EAX,EAX
                      "8945fc"           # MOV [EBP-0x4],EAX
                      "75bb"             # JNZ 0x600900
                      "5f"               # POP EDI
                      "5e"               # POP ESI
                      "5b"               # POP EBX
                      "8b45f8"           # MOV EAX,[EBP-0x8]
                      "8be5"             # MOV ESP,EBP
                      "5d"               # POP EBP
                      "c20800")          # RET 0x8
assert len(STOCK) == END - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    """A little-endian dword."""
    return (value & MASK).to_bytes(4, "little")


def put(block, offset, value):
    """A dword at a negative window offset below the block's end."""
    out = bytearray(block)
    index = len(block) + offset
    out[index:index + 4] = dword(value)
    return bytes(out)


def to_signed(value):
    """The 32-bit signed reading of a word."""
    return value - 0x100000000 if value >= 0x80000000 else value


def values_of(case):
    """The case values: the fake cache (node count, the tile counts), whether
    the callback is null, the word and the answer the callback gives."""
    (seed, shape) = case
    low = seed & 0xFFFF
    (n, counts, cb_null) = {0: (1, (2,), True),
                            1: (0, (), False),
                            2: (1, (0,), False),
                            3: (1, (3,), False),
                            4: (1, (MASK - 2,), False),
                            5: (3, (0, 2, MASK - 1), False)}[shape]
    return {"n": n, "counts": counts, "cb_null": cb_null,
            "word": 0x7A0000 + low + shape * 0x10000,
            "answer": 0xCB0000 + low}


def incoming_of(case):
    """The registers the entry sees; the function reads only the globals
    and its two stack words."""
    (seed, _) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x4C000000 + low,
            "ebp": 0x2A2A0000 + low}


def tiles_of(values, mutation):
    """The (node, tile) pairs whose tiles the callback should see: the
    signed counts, each tile at its 0x60 step."""
    pairs = []
    for index, raw in enumerate(values["counts"]):
        if mutation == "chain_stops_first" and index > 0:
            continue
        count = to_signed(raw)
        runs = count
        if mutation == "negative_runs" and count < 0:
            runs = -count
        if mutation == "zero_runs_once" and count == 0:
            runs = 1
        pairs.extend((index, tile) for tile in range(max(runs, 0)))
    return pairs


def window_of(case, mutation, walk, head, total):
    """The 0x80 bytes below the entry ESP: the saved `EBP`, the two locals
    (the walking node, the count), then on the walk path the three saved
    registers and the callback's return address."""
    (seed, _) = case
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "window_ebp_missing":
        below = put(below, -0x04, incoming["ebp"])
    if walk:
        cur = head if mutation == "window_cur_wrong" else 0
    elif mutation == "cur_local_not_updated":
        cur = 0
    else:
        cur = head
    if mutation != "window_count_missing":
        below = put(below, -0x0C, total & MASK)
    below = put(below, -0x08, cur & MASK)
    if walk:
        if mutation != "window_saves_missing":
            below = put(below, -0x10, incoming["ebx"])
            below = put(below, -0x14, incoming["esi"])
            below = put(below, -0x18, incoming["edi"])
        if total > 0 and mutation != "window_retaddr_missing":
            below = put(below, -0x1C, CB_RETURN)
    return bytes(below)


def model(case, mutation=None):
    """What the entry should leave: the callback calls, the registers and
    `ESP`, and the stack window."""
    (seed, shape) = case
    values = values_of(case)
    incoming = incoming_of(case)
    registers = dict(incoming)
    head = NODES if values["n"] else 0
    walk = (not values["cb_null"]) and values["n"] > 0
    calls = ()
    total = 0
    if walk:
        stride = 0x58 if mutation == "stride_wrong" else STRIDE
        calls = tuple(("tile", (TILES + index * TILE_AREA +
                                (0 if mutation == "offset_missing" else tile * stride),
                                0 if mutation == "word_not_passed" else values["word"]))
                      for index, tile in tiles_of(values, mutation))
        total = len(calls)
        if mutation == "count_per_node":
            total = sum(1 for raw in values["counts"] if to_signed(raw) > 0)
        if mutation == "count_off_by_one":
            total += 1
    if values["cb_null"]:
        eax = 1 if mutation == "cb_null_eax_not_zero" else 0
    elif not walk:
        eax = 1 if mutation == "head_null_eax_not_zero" else 0
    elif mutation == "eax_is_cb_answer":
        eax = values["answer"]
    else:
        eax = total
    registers["eax"] = eax & MASK
    if walk:
        last = NODES + (values["n"] - 1) * NODE_SIZE
        registers["ecx"] = 0 if mutation == "ecx_final_not_last_node" else last
        registers["edx"] = 0 if mutation == "edx_final_not_word" else (
            values["word"] if calls else incoming["edx"])
        if mutation == "ebx_clobbered":
            registers["ebx"] = 0
        if mutation == "esi_clobbered":
            registers["esi"] = 0
        if mutation == "edi_clobbered":
            registers["edi"] = 0
    if mutation == "ebp_clobbered":
        registers["ebp"] = 0
    esp = ENTRY_ESP + 4 if mutation == "esp_not_after_ret" else ESP_AFTER_RET
    return {"calls": calls, "ended": "return", "registers": registers,
            "esp": esp,
            "below": window_of(case, mutation, walk, head, total)}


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
    """One emulator with a fake DT1 cache in the heap and the callback
    answered through a stub slot that records every (tile, word) pair."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.answer = 0
        callback = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[callback] = ("dt1_tile_cb", lambda current: self.on_tile())
        self.callback = callback
        machine.mu.mem_write(NODES, b"\0" * (NODE_SIZE * 5))
        machine.mu.mem_write(DTS, b"\0" * (NODE_SIZE * 5))
        machine.mu.mem_write(TILES, b"\0" * (TILE_AREA * 5))

    def on_tile(self):
        """Record the tile (ECX) and the word (EDX); the answer is ignored."""
        mu = self.machine.mu
        self.calls.append(("tile", (mu.reg_read(UC_X86_REG_ECX),
                                    mu.reg_read(UC_X86_REG_EDX))))
        return (self.answer, 0)

    def run(self, case):
        """(the seed, the shape): the observables the entry leaves."""
        machine = self.machine
        mu = machine.mu
        (seed, _) = case
        values = values_of(case)
        for index in range(values["n"]):
            node = NODES + index * NODE_SIZE
            nxt = NODES + (index + 1) * NODE_SIZE if index + 1 < values["n"] else 0
            mu.mem_write(node + 0x104, dword(DTS + index * NODE_SIZE))
            mu.mem_write(node + 0x10C, dword(nxt))
            mu.mem_write(DTS + index * NODE_SIZE + 0x10C, dword(values["counts"][index]))
            mu.mem_write(DTS + index * NODE_SIZE + 0x110, dword(TILES + index * TILE_AREA))
        mu.mem_write(GLOBAL, dword(head_of(values)))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        self.calls = []
        self.answer = values["answer"]
        incoming = incoming_of(case)
        machine.call(FUNC, 0 if values["cb_null"] else self.callback, values["word"],
                     limit=CALL_LIMIT, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW))}


def head_of(values):
    """The cache head the rig writes: the first node or null."""
    return NODES if values["n"] else 0


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}

MUTATIONS = ("stride_wrong", "offset_missing", "word_not_passed",
             "count_per_node", "count_off_by_one", "negative_runs",
             "zero_runs_once", "chain_stops_first", "ecx_final_not_last_node",
             "edx_final_not_word", "ebx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_clobbered", "eax_is_cb_answer",
             "cb_null_eax_not_zero", "head_null_eax_not_zero",
             "window_cur_wrong", "window_ebp_missing", "window_count_missing",
             "window_saves_missing", "window_retaddr_missing",
             "esp_not_after_ret", "cur_local_not_updated")


def fixed_cases():
    """Six shapes: the null callback over a live cache, the null head, one
    node with a count of 0, of 3, of -3, and three nodes with the counts 0,
    2 and -2, each twice under different seeds."""
    return [(941, 0), (942, 1), (943, 2), (944, 3), (945, 4), (946, 5),
            (947, 1), (948, 2), (949, 3), (950, 4), (951, 5), (952, 0)]


def random_case(rng):
    """The seed and one of the six shapes."""
    return (rng.getrandbits(24), rng.randrange(6))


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
                return (f"case {number} FUN_{FUNC:08x} shape={case[1]} "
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
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()