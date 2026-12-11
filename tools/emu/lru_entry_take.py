# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x609250 LRU entry take of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python lru_entry_take.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00609250

`FUN_00609250` (127 bytes, 0x609250..0x6092cf) is the fastcall that takes a
cache entry off the free list and moves it to the used list's tail — the
LRUCache.cpp object frontier-ring.md describes (`lru_init` FUN_00609020,
`lru_evict` FUN_006092d0). `ECX` the cache, `EDI` the entry size:

    00609250  MOV EAX,dword ptr [ECX + 0xc]  ; the count
    00609253  CMP EAX,dword ptr [ECX + 0x14] ; against the entry cap
    00609256  JNZ 0x0060925b
    00609258  XOR EAX,EAX                    ; full: 0
    0060925a  RET
    0060925b  MOV EDX,dword ptr [ECX + 0x8]  ; the used bytes
    0060925e  ADD EDX,EDI
    00609260  CMP EDX,dword ptr [ECX + 0x4]  ; against the byte limit
    00609263  JA 0x00609258                  ; over: 0
    00609265  MOV EAX,dword ptr [ECX + 0x20] ; the free list head
    00609268  PUSH ESI
    00609269  XOR ESI,ESI
    0060926b  CMP EAX,ESI
    0060926d  JNZ 0x00609273
    0060926f  XOR EAX,EAX                    ; no free node
    00609271  JMP 0x0060928b
    00609273  MOV EDX,dword ptr [EAX + 0xc]  ; its next
    00609276  CMP EDX,ESI
    00609278  MOV dword ptr [ECX + 0x20],EDX ; the new free list head
    0060927b  JZ 0x00609282
    0060927d  MOV dword ptr [EDX + 0x10],ESI ; the next's prev
    00609280  JMP 0x00609285
    00609282  MOV dword ptr [ECX + 0x24],ESI ; the free list tail, when it ends
    00609285  MOV dword ptr [EAX + 0xc],ESI  ; unlink the node
    00609288  MOV dword ptr [EAX + 0x10],ESI
    0060928b  MOV EDX,dword ptr [ECX + 0x1c] ; the used list tail
    0060928e  CMP EDX,ESI
    00609290  JNZ 0x00609297
    00609292  MOV dword ptr [ECX + 0x18],EAX ; the used list head, when empty
    00609295  JMP 0x006092a0
    00609297  MOV dword ptr [EDX + 0xc],EAX  ; the tail's next
    0060929a  MOV EDX,dword ptr [ECX + 0x1c]
    0060929d  MOV dword ptr [EAX + 0x10],EDX ; the node's prev
    006092a0  CMP EAX,ESI
    006092a2  MOV dword ptr [ECX + 0x1c],EAX ; the new used list tail
    006092a5  POP ESI
    006092a6  JNZ 0x006092c7
    006092a8  PUSH 0x9f                      ; line 159, LRUCache.cpp
    006092ad  CALL 0x00408090                ; assert_caller_address
    006092b2  PUSH EAX
    006092b3  PUSH 0x6cc837                  ; the module word
    006092b8  CALL 0x00408a60                ; the diagnostic
    006092bd  ADD ESP,0xc
    006092c0  PUSH -0x1
    006092c2  CALL 0x00681e09                ; the fatal exit, no return
    006092c7  ADD dword ptr [ECX + 0xc],0x1  ; the count
    006092cb  ADD dword ptr [ECX + 0x8],EDI  ; the used bytes
    006092ce  RET

A node links with next `+0xc` and prev `+0x10` (`lru_init` chains them the
same way); the free list hangs at `+0x20`/`+0x24` and the used list at
`+0x18`/`+0x1c`. The empty free list runs the internal-error path
runtime-support.md describes (line `0x9f`, word `0x6cc837`, `exit(-1)`),
which the real code does not pass when the cache has entries. The two CALL
sites in `FUN_00609420` (`00609456`, `0060946c`, XrefsTo 2026-12-11) are the
only callers; that function checks the size against the byte limit first.

The stub writes `EAX` only, so at the return `EAX` is the node taken (or 0
when the cache is full or over the byte limit), `EDX` the old used list tail,
`ECX` the cache and the rest are the incoming values. The observables are
the calls, the seven registers, the object and node words, `ESP` and the
0x10 bytes below the entry `ESP`. The empty-free-list case ends on the fatal
exit, so the run stops inside the stub and the observables are the ones at
that point. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x609250
NAME = "lru_entry_take"
ADDRESS_CALL = 0x408090                    # FUN_00408090, hands back its call site
REPORT = 0x408A60                          # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                      # FUN_00681e09, exit(-1)
ERROR_LINE = 0x9F                          # line 159, LRUCache.cpp
ERROR_WORD = 0x6CC837                      # the module word
SITE = 0x6092B2                            # the address the CALL at 0x6092ad leaves
CACHE = emu.HEAP + 0x10000                 # the fake cache
C_LIMIT = CACHE + 0x04                     # the byte limit
C_USED = CACHE + 0x08                      # the used bytes
C_COUNT = CACHE + 0x0C                     # the entry count
C_CAP = CACHE + 0x14                       # the entry cap
C_HEAD = CACHE + 0x18                      # the used list head
C_TAIL = CACHE + 0x1C                      # the used list tail
C_FREE = CACHE + 0x20                      # the free list head
C_FTAIL = CACHE + 0x24                     # the free list tail
NODES = emu.HEAP + 0x30000                 # the fake nodes
NODE_STRIDE = 0x40
N_NEXT = 0x0C
N_PREV = 0x10
FREE0 = NODES                              # the first free node
FREE1 = NODES + NODE_STRIDE                # its next, on the two-node cases
USED0 = NODES + 2 * NODE_STRIDE            # the used list's one node
F1_PREV_SEED = 0x66660000                  # the sentinel the free list's
                                           # second node's prev carries
STACK_WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # no stack word
ESP_AFTER_RET = ENTRY_ESP + 4              # the bare RET ends on SP_INIT
EXIT_ESP = ENTRY_ESP - 8                   # the PUSH -1 and the CALL's return word
CALL_LIMIT = 40000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("8b410c"             # MOV EAX,[ECX + 0xc]
                      "3b4114"             # CMP EAX,[ECX + 0x14]
                      "7503"               # JNZ 0x60925b
                      "33c0"               # XOR EAX,EAX
                      "c3"                 # RET
                      "8b5108"             # MOV EDX,[ECX + 0x8]
                      "03d7"               # ADD EDX,EDI
                      "3b5104"             # CMP EDX,[ECX + 0x4]
                      "77f3"               # JA 0x609258
                      "8b4120"             # MOV EAX,[ECX + 0x20]
                      "56"                 # PUSH ESI
                      "33f6"               # XOR ESI,ESI
                      "3bc6"               # CMP EAX,ESI
                      "7504"               # JNZ 0x609273
                      "33c0"               # XOR EAX,EAX
                      "eb18"               # JMP 0x60928b
                      "8b500c"             # MOV EDX,[EAX + 0xc]
                      "3bd6"               # CMP EDX,ESI
                      "895120"             # MOV [ECX + 0x20],EDX
                      "7405"               # JZ 0x609282
                      "897210"             # MOV [EDX + 0x10],ESI
                      "eb03"               # JMP 0x609285
                      "897124"             # MOV [ECX + 0x24],ESI
                      "89700c"             # MOV [EAX + 0xc],ESI
                      "897010"             # MOV [EAX + 0x10],ESI
                      "8b511c"             # MOV EDX,[ECX + 0x1c]
                      "3bd6"               # CMP EDX,ESI
                      "7505"               # JNZ 0x609297
                      "894118"             # MOV [ECX + 0x18],EAX
                      "eb09"               # JMP 0x6092a0
                      "89420c"             # MOV [EDX + 0xc],EAX
                      "8b511c"             # MOV EDX,[ECX + 0x1c]
                      "895010"             # MOV [EAX + 0x10],EDX
                      "3bc6"               # CMP EAX,ESI
                      "89411c"             # MOV [ECX + 0x1c],EAX
                      "5e"                 # POP ESI
                      "751f"               # JNZ 0x6092c7
                      "689f000000"         # PUSH 0x9f
                      "e8deeddfff"         # CALL 0x408090
                      "50"                 # PUSH EAX
                      "6837c86c00"         # PUSH 0x6cc837
                      "e8a3f7dfff"         # CALL 0x408a60
                      "83c40c"             # ADD ESP,0xc
                      "6aff"               # PUSH -0x1
                      "e8428b0700"         # CALL 0x681e09
                      "83410c01"           # ADD dword ptr [ECX + 0xc],0x1
                      "017908"             # ADD dword ptr [ECX + 0x8],EDI
                      "c3")                # RET
assert len(STOCK) == 0x6092CF - FUNC, f"STOCK is {len(STOCK)} bytes"


class Fatal(Exception):
    """The fatal exit, which the real code does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & 0xFFFFFFFF).to_bytes(4, "little")


def low_of(case):
    (seed, _shape) = case
    return seed & 0xFFFF


def size_of(case):
    """The EDI entry size."""
    (seed, _shape) = case
    return 0x10 + (seed & 0x0F)


def shape_of(case):
    return case[1]


def count_of(case):
    """The entry count: at the cap on shape 0, below it otherwise."""
    (_seed, shape) = case
    return 0x20 if shape == 0 else 0x10


def cap_of(case):
    return 0x20


def used_of(case):
    """The used bytes: shape 1 lands one over the limit, shape 2's boundary
    bit lands exactly on it, the rest leave room."""
    (seed, shape) = case
    size = size_of(case)
    limit = 0x1000
    if shape == 1:
        return limit - size + 1
    if shape == 2 and (seed >> 2) & 1:
        return limit - size
    return limit - size - 0x100


def limit_of(case):
    return 0x1000


def used_list_empty(case):
    """Shape 2's low seed bit: the used list starts empty or with one node."""
    (seed, shape) = case
    return shape == 2 and (seed & 1) == 0


def single_free(case):
    """Shape 2's second seed bit: the free list has one node (its next is 0,
    so the free list tail clears) or two."""
    (seed, shape) = case
    return shape == 2 and (seed >> 1) & 1 == 1


def free_next_of(case):
    return 0 if single_free(case) else FREE1


def incoming_of(case):
    low = low_of(case)
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": CACHE,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": size_of(case), "ebp": 0x2A2A0000 + low}


def takes_of(case, mutation):
    """True when the entry is taken off the free list (not full, not over
    the limit, and a free node exists)."""
    (_seed, shape) = case
    fits = used_of(case) + size_of(case) <= limit_of(case)
    room = count_of(case) != cap_of(case)
    if mutation == "count_check_missing":
        return shape != 3 and fits
    if mutation == "limit_check_missing":
        return shape != 3 and room
    if mutation == "limit_check_not_above":
        return shape != 3 and room and \
            used_of(case) + size_of(case) <= limit_of(case) + 1
    return shape not in (0, 3) and room and fits


def calls_of(case, mutation):
    (seed, shape) = case
    calls = []
    if shape == 3:
        site = 0 if mutation == "error_site_wrong" else SITE
        line = 0 if mutation == "error_line_not_0x9f" else ERROR_LINE
        word = 0 if mutation == "error_word_not_module" else ERROR_WORD
        verdict = 0 if mutation == "error_exit_not_minus_one" else 0xFFFFFFFF
        calls.append(("address", (site,)))
        calls.append(("report", (word, site, line)))
        calls.append(("exit", (verdict,)))
    return tuple(calls)


def registers_of(case, mutation):
    incoming = incoming_of(case)
    registers = dict(incoming)
    if shape_of(case) in (0, 1):
        registers["eax"] = 0
    if shape_of(case) == 1:
        registers["edx"] = used_of(case) + size_of(case)
    if shape_of(case) == 3:
        registers["eax"] = 0
        registers["edx"] = 0
    if shape_of(case) == 2:
        registers["eax"] = FREE0
        registers["edx"] = 0 if used_list_empty(case) else USED0
    if mutation == "eax_not_node":
        registers["eax"] = 0
    if mutation == "edx_not_old_tail":
        registers["edx"] = 0
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_not_size":
        registers["edi"] = 0
    return registers


def memory_of(case, mutation):
    """The object and node words after the run."""
    (_seed, shape) = case
    size = size_of(case)
    takes = takes_of(case, mutation)
    empty = shape != 2 or (case[0] & 1) == 0
    single = single_free(case)
    words = {"limit": limit_of(case), "used": used_of(case),
             "count": count_of(case),
             "head": 0 if empty else USED0, "tail": 0 if empty else USED0,
             "free": 0 if shape == 3 else FREE0,
             "ftail": 0 if (shape == 3 or single) else FREE1,
             "f0_next": free_next_of(case), "f0_prev": 0,
             "f1_prev": F1_PREV_SEED if (single or shape == 3) else FREE0,
             "u0_next": 0, "u0_prev": 0}
    if takes and shape != 3:
        nxt = free_next_of(case)
        words["free"] = nxt
        words["ftail"] = 0 if nxt == 0 else FREE1
        words["f1_prev"] = 0 if nxt else F1_PREV_SEED
        words["f0_next"] = 0
        words["f0_prev"] = 0 if empty else USED0
        if empty:
            words["head"] = FREE0
        words["u0_next"] = 0 if empty else FREE0
        words["tail"] = FREE0
        words["used"] = used_of(case) + size
        words["count"] = count_of(case) + 1
    if mutation == "count_not_incremented" and shape == 2:
        words["count"] = count_of(case)
    if mutation == "free_tail_write_on_two_nodes" and shape == 2 and not single:
        words["ftail"] = 0x77770000
    if mutation == "count_off_by_one" and shape == 2:
        words["count"] += 1
    if mutation == "usage_off_by_one" and shape == 2:
        words["used"] += 1
    if mutation == "usage_not_added" and shape == 2:
        words["used"] = used_of(case)
    if mutation == "freelist_head_not_updated" and shape == 2:
        words["free"] = FREE0
    if mutation == "freelist_tail_not_cleared" and shape == 2 and single:
        words["ftail"] = 0x77770000
    if mutation == "freelist_node_next_not_cleared" and shape == 2:
        words["f0_next"] = free_next_of(case)
    if mutation == "freelist_node_prev_not_cleared" and shape == 2:
        words["f0_prev"] = 0x66660000
    if mutation == "freelist_next_prev_not_cleared" and shape == 2 and not single:
        words["f1_prev"] = 0x55550000
    if mutation == "used_head_not_set" and shape == 2 and empty:
        words["head"] = 0x44440000
    if mutation == "used_tail_next_not_set" and shape == 2 and not empty:
        words["u0_next"] = 0x33330000
    if mutation == "used_tail_not_set" and shape == 2:
        words["tail"] = 0x22220000
    if mutation == "node_prev_not_set" and shape == 2 and not empty:
        words["f0_prev"] = 0x11110000
    if shape == 3:
        words["head"] = 0
        words["tail"] = 0
        if mutation == "error_writes_missing":
            words["head"] = 0x44440000
            words["tail"] = 0x22220000
    return words


def esp_of(case, mutation):
    if mutation == "esp_not_after_ret":
        return ENTRY_ESP
    return EXIT_ESP if shape_of(case) == 3 else ESP_AFTER_RET


def ended_of(mutation):
    return "return" if mutation == "error_not_fatal" else None


def below_of(case, mutation):
    """The 0x10 bytes below the entry ESP: the pushed ESI, or, on the empty
    free list, the error path's three words (the last PUSH -1 on top)."""
    (seed, shape) = case
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if shape in (2, 3):
        below[STACK_WINDOW - 4:STACK_WINDOW] = dword(incoming["esi"])
    if shape == 3 and mutation != "window_error_words_missing":
        below[0:4] = dword(0x6092BD)       # the return word the report CALL left
        below[4:8] = dword(ERROR_WORD)
        below[8:12] = dword(0x6092C7)      # the fatal CALL's return word, over SITE
        below[12:16] = dword(0xFFFFFFFF)
    if mutation == "window_esi_missing" and shape == 2:
        below[STACK_WINDOW - 4:STACK_WINDOW] = pattern(4, seed)
    return bytes(below)


def model(case, mutation=None):
    """What the entry should leave."""
    return {"calls": calls_of(case, mutation),
            "registers": registers_of(case, mutation),
            "memory": memory_of(case, mutation),
            "esp": esp_of(case, mutation),
            "below": below_of(case, mutation),
            "ended": ended_of(mutation) or ("exit" if shape_of(case) == 3
                                            else "return")}


def describe(key, got, want):
    return f"{key}: got={got!r} want={want!r}"


MUTATIONS = (
    "count_check_missing", "limit_check_missing", "limit_check_not_above",
    "count_off_by_one", "usage_off_by_one", "usage_not_added",
    "freelist_head_not_updated", "freelist_tail_not_cleared",
    "freelist_node_next_not_cleared", "freelist_node_prev_not_cleared",
    "freelist_next_prev_not_cleared", "used_head_not_set",
    "used_tail_next_not_set", "used_tail_not_set", "node_prev_not_set",
    "eax_not_node", "edx_not_old_tail", "esi_clobbered", "edi_not_size",
    "error_site_wrong", "error_line_not_0x9f", "error_word_not_module",
    "error_exit_not_minus_one", "error_not_fatal", "error_writes_missing",
    "window_esi_missing", "window_error_words_missing", "esp_not_after_ret",
    "count_not_incremented", "free_tail_write_on_two_nodes",
)


class Rig:
    """One emulator running the entry with the three error-path callees
    hooked; the fatal exit stops the run."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_address(self, current):
        """FUN_00408090: hands back the address its CALL left."""
        site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, current):
        """FUN_00408a60: the module word, the call site and the line word
        the PUSH 0x9f left, and 0."""
        self.calls.append(("report", tuple(current.arg(index)
                                           for index in range(3))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def run(self, case):
        self.calls = []
        self.exit_esp = 0
        machine = self.machine
        (seed, shape) = case
        machine.mu.mem_write(NODES, pattern(3 * NODE_STRIDE, seed))
        machine.mu.mem_write(CACHE, pattern(0x40, seed))
        machine.w32(C_LIMIT, limit_of(case))
        machine.w32(C_USED, used_of(case))
        machine.w32(C_COUNT, count_of(case))
        machine.w32(C_CAP, cap_of(case))
        machine.w32(C_HEAD, 0)
        machine.w32(C_TAIL, 0)
        machine.w32(FREE0 + N_NEXT, free_next_of(case))
        machine.w32(FREE0 + N_PREV, 0)
        machine.w32(FREE1 + N_PREV, F1_PREV_SEED)
        machine.w32(USED0 + N_NEXT, 0)
        machine.w32(USED0 + N_PREV, 0)
        if shape == 3:
            machine.w32(C_FREE, 0)
            machine.w32(C_FTAIL, 0)
        else:
            machine.w32(C_FREE, FREE0)
            if not single_free(case):
                machine.w32(FREE1 + N_PREV, FREE0)
                machine.w32(C_FTAIL, FREE1)
            else:
                machine.w32(C_FTAIL, FREE0)
            if shape == 2 and not used_list_empty(case):
                machine.w32(C_HEAD, USED0)
                machine.w32(C_TAIL, USED0)
        machine.mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, ecx=CACHE, limit=CALL_LIMIT,
                         regs=dict(incoming_of(case)))
        except Fatal:
            ended = "exit"
        regs = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX,
                "ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX,
                "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
                "ebp": UC_X86_REG_EBP}
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": {r: machine.mu.reg_read(regs[r]) for r in REGISTERS},
                "memory": {"limit": machine.r32(C_LIMIT),
                           "used": machine.r32(C_USED),
                           "count": machine.r32(C_COUNT),
                           "head": machine.r32(C_HEAD),
                           "tail": machine.r32(C_TAIL),
                           "free": machine.r32(C_FREE),
                           "ftail": machine.r32(C_FTAIL),
                           "f0_next": machine.r32(FREE0 + N_NEXT),
                           "f0_prev": machine.r32(FREE0 + N_PREV),
                           "f1_prev": machine.r32(FREE1 + N_PREV),
                           "u0_next": machine.r32(USED0 + N_NEXT),
                           "u0_prev": machine.r32(USED0 + N_PREV)},
                "esp": (self.exit_esp if ended == "exit"
                        else machine.mu.reg_read(UC_X86_REG_ESP)),
                "below": machine.read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)}


def check(rig, case, want):
    got = rig.run(case)
    label = f"FUN_{FUNC:08x} seed={case[0]} shape={case[1]}"
    if got["ended"] != want["ended"]:
        return f"{label} ended: got={got['ended']} want={want['ended']}"
    if got["calls"] != want["calls"]:
        return f"{label} calls: got={got['calls']!r} want={want['calls']!r}"
    for name in REGISTERS:
        if got["registers"][name] != want["registers"][name]:
            return describe(f"{label} registers {name}",
                            got["registers"][name], want["registers"][name])
    for name, value in want["memory"].items():
        if got["memory"][name] != value:
            return describe(f"{label} memory {name}", got["memory"][name], value)
    if got["esp"] != want["esp"]:
        return describe(f"{label} esp", got["esp"], want["esp"])
    if got["below"] != want["below"]:
        for i, (a, b) in enumerate(zip(got["below"], want["below"], strict=False)):
            if a != b:
                return (f"{label} below: first difference at +0x{i:x}: "
                        f"got=0x{a:02x} want=0x{b:02x} "
                        f"(length {len(got['below'])}/{len(want['below'])})")
    if want["ended"] == "return":
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return f"{label} did not return: eip=0x{eip:08x}"
    return None


def fixed_cases():
    return [(401, 0), (402, 1), (403, 2), (404, 3), (405, 2), (406, 2)]


def random_case(rng):
    return (rng.getrandbits(24), rng.randrange(4))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--exe", default=os.environ.get("D2D_GAME_EXE"))
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if not args.exe:
        parser.error("pass --exe /path/to/game.exe")
    exe = Path(args.exe).resolve()
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not the expected game.exe (sha256 {digest})")
    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += [random_case(rng) for _ in range(max(0, args.count - len(cases)))]
    for case in cases:
        problem = check(rig, case, model(case))
        if problem:
            raise SystemExit(f"FAIL {problem}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = None
            for case in cases:
                problem = check(rig, case, model(case, mutation))
                if problem:
                    caught = problem
                    break
            if caught is None:
                raise SystemExit(f"MUTATION NOT CAUGHT: FUN_{FUNC:08x}.{mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()