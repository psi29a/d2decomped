# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60af00 CelDataHash bucket sweep of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python celdatahash_bucket_sweep.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060af00

`FUN_0060af00` is the CelDataHash.cpp sweep that walks the 512 bucket slots
of the table in `EDX` and frees the object in `ECX` once per node. The
table is the 0x1000-byte object `celdatahash_clear` (FUN_0060aee0) zeroes:
512 flag dwords at `+0` and 512 bucket slots at `+0x800`; a node links with
its bucket index at `+0` and its next at `+0x2c` (`celdatahash_node_release`
FUN_0060aeb0 and `celdatahash_node_unlink_release` FUN_0060b0b0 read the same
words):

    0060af00  PUSH EBP
    0060af01  MOV EBP,ESP
    0060af03  PUSH ECX
    0060af04  PUSH EBX
    0060af05  PUSH ESI
    0060af06  PUSH EDI
    0060af07  MOV EDI,EDX                    ; the table
    0060af09  MOV dword ptr [EBP + -0x4],ECX ; the object the free takes
    0060af0c  XOR EBX,EBX
    0060af10  MOV EDX,dword ptr [EDI + EBX*0x4 + 0x800] ; the bucket head
    0060af17  TEST EDX,EDX
    0060af19  JZ 0x0060af4e                  ; an empty bucket skips the walk
    0060af20  MOV EAX,dword ptr [EDX]        ; the node's bucket index
    0060af22  CMP dword ptr [EDI + EAX*0x4 + 0x800],EDX
    0060af29  MOV ESI,dword ptr [EDX + 0x2c] ; the node's next
    0060af2c  LEA EAX,[EDI + EAX*0x4 + 0x800]
    0060af33  JNZ 0x0060af37                 ; the slot holds something else
    0060af35  MOV dword ptr [EAX],ESI        ; the slot takes the next
    0060af37  MOV ECX,dword ptr [EBP + -0x4]
    0060af3a  PUSH 0x0
    0060af3c  PUSH 0x3a
    0060af3e  PUSH 0x6e5f58                  ; ".\\SRC\\CelDataHash.cpp"
    0060af43  CALL 0x0040b480                ; the pool free, pops three words
    0060af48  TEST ESI,ESI
    0060af4a  MOV EDX,ESI
    0060af4c  JNZ 0x0060af20                 ; the next node
    0060af4e  CMP dword ptr [EDI + EBX*0x4],0x0 ; the flag must be zero
    0060af52  JNZ 0x0060af66
    0060af54  ADD EBX,0x1
    0060af57  CMP EBX,0x200
    0060af5d  JC 0x0060af10
    0060af5f  POP EDI
    0060af60  POP ESI
    0060af61  POP EBX
    0060af62  MOV ESP,EBP
    0060af64  POP EBP
    0060af65  RET
    0060af66  PUSH 0x5b                      ; line 91, CelDataHash.cpp
    0060af68  CALL 0x00408090                ; assert_caller_address
    0060af6d  PUSH EAX
    0060af6e  PUSH 0x6cc837                  ; the module word
    0060af73  CALL 0x00408a60                ; the diagnostic
    0060af78  ADD ESP,0xc
    0060af7b  PUSH -0x1
    0060af7d  CALL 0x00681e09                ; the fatal exit, no return

The body runs to 0x60af82 (the last CALL fills 0x60af7d..0x60af81, CC
padding follows); the function table records 127 bytes. `XrefsTo 0x60af00`
on 2026-12-11 lists no reference, call or data. The stubs write `EAX`, `ESP`
and `EIP` only, so at a clean return `EAX` is the hooked free's answer when
the sweep freed a node and the incoming `EAX` otherwise, `EDX` is 0 (the
last bucket load or the chain end), `ECX` the incoming object, and
`EBX`/`ESI`/`EDI`/`EBP` the incoming values the epilogue pops. The free's
three pushed words sit in the window below the entry `ESP` until the end
(the stub pops the pointer but not the memory), so a sweep that freed a
node leaves the file word, the line and the 0 there. A non-zero flag ends
the run on the fatal exit, with `EBX` the flag index, `EDI` still the table,
`ESI` 0 when the sweep walked a chain before it and the incoming `ESI`
otherwise, `EBP` the frame and the three error words on top of the window. `--mutation-check` plants
one defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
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

FUNC = 0x60AF00
NAME = "celdatahash_bucket_sweep"
FREE = 0x40B480                           # FUN_0040b480, the pool free
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
FREE_ANSWER = 0x0000CAFE                  # what the hooked free answers
ERROR_LINE = 0x5B                         # line 91, CelDataHash.cpp
ERROR_WORD = 0x6CC837                     # the module word
FILE_WORD = 0x6E5F58                      # ".\\SRC\\CelDataHash.cpp"
LINE_WORD = 0x3A
SITE = 0x60AF6D                           # the address the CALL at 0x60af68 leaves
FATAL_RET = 0x60AF82                      # the address the CALL at 0x60af7d leaves
TABLE = emu.HEAP + 0x10000                # the fake table
FLAG_COUNT = 0x200
SLOT_BASE = 0x800
TABLE_SIZE = 0x1000
NODES = emu.HEAP + 0x30000                # the fake nodes
NODE_STRIDE = 0x40
N_IDX = 0x00
N_PREV = 0x28
N_NEXT = 0x2C
PREV_SEED = 0x77770000                    # the sentinel the nodes' +0x28 carries
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                   # no stack word
ESP_AFTER_RET = ENTRY_ESP + 4             # the bare RET ends on SP_INIT
EXIT_ESP = ENTRY_ESP - 0x1C               # the error path's deepest word
CALL_LIMIT = 200000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                # PUSH EBP
                      "8bec"              # MOV EBP,ESP
                      "51"                # PUSH ECX
                      "53"                # PUSH EBX
                      "56"                # PUSH ESI
                      "57"                # PUSH EDI
                      "8bfa"              # MOV EDI,EDX
                      "894dfc"            # MOV [EBP - 0x4],ECX
                      "33db"              # XOR EBX,EBX
                      "8bff"              # MOV EDI,EDI (the NOP the disasm shows)
                      "8b949f00080000"    # MOV EDX,[EDI + EBX*4 + 0x800]
                      "85d2"              # TEST EDX,EDX
                      "7433"              # JZ 0x60af4e
                      "eb038d4900"        # JMP 0x60af20, then the three-byte NOP
                      "8b02"              # MOV EAX,[EDX]
                      "39948700080000"    # CMP [EDI + EAX*4 + 0x800],EDX
                      "8b722c"            # MOV ESI,[EDX + 0x2c]
                      "8d848700080000"    # LEA EAX,[EDI + EAX*4 + 0x800]
                      "7502"              # JNZ 0x60af37
                      "8930"              # MOV [EAX],ESI
                      "8b4dfc"            # MOV ECX,[EBP - 0x4]
                      "6a00"              # PUSH 0x0
                      "6a3a"              # PUSH 0x3a
                      "68585f6e00"        # PUSH 0x6e5f58
                      "e83805e0ff"        # CALL 0x40b480
                      "85f6"              # TEST ESI,ESI
                      "8bd6"              # MOV EDX,ESI
                      "75d2"              # JNZ 0x60af20
                      "833c9f00"          # CMP [EDI + EBX*4],0x0
                      "7512"              # JNZ 0x60af66
                      "83c301"            # ADD EBX,0x1
                      "81fb00020000"      # CMP EBX,0x200
                      "72b1"              # JC 0x60af10
                      "5f"                # POP EDI
                      "5e"                # POP ESI
                      "5b"                # POP EBX
                      "8be5"              # MOV ESP,EBP
                      "5d"                # POP EBP
                      "c3")               # RET
STOCK_ERR = bytes.fromhex("6a5b"          # PUSH 0x5b
                          "e823d1dfff"    # CALL 0x408090
                          "50"            # PUSH EAX
                          "6837c86c00"    # PUSH 0x6cc837
                          "e8e8dadfff"    # CALL 0x408a60
                          "83c40c"        # ADD ESP,0xc
                          "6aff"          # PUSH -0x1
                          "e8876e0700")   # CALL 0x681e09
STOCK = STOCK + STOCK_ERR
assert len(STOCK) == 0x60AF82 - FUNC, f"STOCK is {len(STOCK)} bytes"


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


def shape_of(case):
    return case[1]


def bucket_of(case):
    """Shape 1's bucket and shape 2's first bucket."""
    (seed, _shape) = case
    return seed & 0x1FF


def match_of(case):
    """Shape 1's seed bit: the slot holds the node (its index is the bucket)
    or something the slot check passes over."""
    (seed, shape) = case
    if shape == 1:
        return (seed >> 9) & 1 == 1
    return True


def index_of(case):
    """Shape 1's node index: the bucket on a match, the next one past it."""
    (seed, shape) = case
    return (bucket_of(case) if match_of(case)
            else (bucket_of(case) + 1) & 0x1FF)


def chain_of(case):
    """Shape 2's (a, b): the two buckets, b one to three past a."""
    (seed, shape) = case
    if shape != 2:
        return None
    a = bucket_of(case)
    b = (a + 1 + (seed >> 9) % 3) & 0x1FF
    return (a, b)


def decoy_of(case):
    """Shape 2's second seed bit: the chain's second node's slot holds a
    decoy node instead of the chain node."""
    (seed, shape) = case
    return shape == 2 and (seed >> 11) & 1 == 0


def flag_of(case):
    """Shape 3's bad flag index, or None."""
    (seed, shape) = case
    if shape != 3:
        return None
    return seed & 0x1FF


def error_node_at(case):
    """Shape 3's node bucket: the flag's own bucket on the first seed bit,
    two below it on the second, and none when both bits are 0."""
    (seed, shape) = case
    if shape != 3:
        return None
    f = flag_of(case)
    if (seed >> 9) & 1:
        return f
    if (seed >> 8) & 1 and f >= 2:
        return f - 2
    return None


def incoming_of(case):
    low = low_of(case)
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x33000000 + low, "edx": TABLE,
            "esi": 0x5E000000 + low, "edi": 0x4C000000 + low,
            "ebp": 0x2A2A0000 + low}


def state_of(case):
    """The seeded slots, flags and node fields the sweep reads."""
    (seed, shape) = case
    slots = {}
    flags = {}
    nodes = {}
    if shape == 1:
        b = bucket_of(case)
        node = NODES
        slots[b] = node
        nodes[node] = {"idx": index_of(case), "next": 0}
    elif shape == 2:
        (a, b) = chain_of(case)
        first = NODES
        second = NODES + NODE_STRIDE
        slots[a] = first
        slots[b] = 0 if decoy_of(case) else second
        nodes[first] = {"idx": a, "next": second}
        nodes[second] = {"idx": b, "next": 0}
        if decoy_of(case):
            decoy = NODES + 2 * NODE_STRIDE
            slots[b] = decoy
            nodes[decoy] = {"idx": b, "next": 0}
    elif shape == 3:
        f = flag_of(case)
        flags[f] = 0x66660000 + low_of(case)
        at = error_node_at(case)
        if at is not None:
            node = NODES
            slots[at] = node
            nodes[node] = {"idx": at, "next": 0}
    return slots, flags, nodes


def sweep(case, mutation):
    """Run the sweep the model predicts: the calls, the final slots and
    flags, the node words, and where it ended."""
    (seed, _shape) = case
    slots, flags, nodes = state_of(case)
    slots = dict(slots)
    calls = []
    error_at = None
    walked = 0
    limit = 0x200 if mutation != "loop_bound_0x1ff" else 0x1FF
    start = 0 if mutation != "loop_starts_at_1" else 1
    for i in range(start, limit):
        if mutation == "flag_check_before_walk" and flags.get(i, 0) != 0:
            error_at = i
            break
        head = flags.get(i, 0) if mutation == "bucket_offset_wrong" \
            else slots.get(i, 0)
        if head != 0:
            node = head
            while True:
                idx = nodes[node]["idx"]
                nxt = nodes[node]["next"]
                if mutation == "slot_index_off_by_one":
                    idx = idx + 1
                holds = slots.get(idx, 0) == node
                if mutation == "slot_compare_inverse":
                    holds = not holds
                if mutation == "slot_unlink_always":
                    holds = True
                if mutation == "slot_unlink_missing":
                    holds = False
                if holds:
                    slots[idx] = nxt
                if mutation != "free_missing":
                    ecx = node if mutation == "free_ecx_is_node" \
                        else 0x33000000 + low_of(case)
                    file_word = 0 if mutation == "free_file_not_string" \
                        else FILE_WORD
                    line = 0x3B if mutation == "free_line_not_0x3a" \
                        else LINE_WORD
                    if mutation == "free_words_swapped":
                        calls.append(("free", (ecx, line, file_word, 0)))
                    else:
                        calls.append(("free", (ecx, file_word, line, 0)))
                walked += 1
                if mutation == "chain_next_offset_wrong":
                    break
                if mutation == "chain_walk_single":
                    break
                if nxt == 0:
                    break
                node = nxt
        if mutation == "empty_bucket_skips_flag_check" and head == 0:
            continue
        flag_word = slots.get(i, 0) if mutation == "flag_offset_wrong" \
            else flags.get(i, 0)
        if mutation == "flag_check_missing":
            flag_word = 0
        if flag_word != 0:
            error_at = i
            break
    return slots, flags, nodes, calls, error_at, walked


def calls_of(case, mutation):
    (_slots, _flags, _nodes, calls, error_at, _walked) = sweep(case, mutation)
    out = list(calls)
    if error_at is not None:
        site = 0x60AF70 if mutation == "error_site_wrong" else SITE
        line = 0x5C if mutation == "error_line_not_0x5b" else ERROR_LINE
        word = 0x6CC840 if mutation == "error_word_not_module" else ERROR_WORD
        verdict = 0 if mutation == "error_exit_not_minus_one" else 0xFFFFFFFF
        out.append(("address", (site,)))
        out.append(("report", (word, site, line)))
        out.append(("exit", (verdict,)))
    return tuple(out)


def registers_of(case, mutation):
    incoming = incoming_of(case)
    registers = dict(incoming)
    (_slots, _flags, nodes, _calls, error_at, walked) = sweep(case, mutation)
    if error_at is not None:
        registers["eax"] = 0
        registers["ebx"] = error_at
        registers["edx"] = 0
        registers["esi"] = 0 if walked else incoming["esi"]
        registers["edi"] = TABLE
        registers["ebp"] = ENTRY_ESP - 4
        return registers
    registers["eax"] = FREE_ANSWER if walked else incoming["eax"]
    registers["edx"] = 0
    if mutation == "eax_not_free_return":
        registers["eax"] = incoming["eax"]
    if mutation == "edx_not_zero":
        registers["edx"] = TABLE
    if mutation == "ecx_clobbered":
        registers["ecx"] = 0
    if mutation == "ebx_not_restored":
        registers["ebx"] = limit_of_mutation(mutation)
    if mutation == "esi_not_restored":
        registers["esi"] = 0
    if mutation == "edi_kept_table":
        registers["edi"] = TABLE
    return registers


def limit_of_mutation(mutation):
    return 0x1FF if mutation == "loop_bound_0x1ff" else 0x200


def memory_of(case, mutation):
    (seed, _shape) = case
    slots, flags, nodes, _calls, error_at, _walked = sweep(case, mutation)
    out = {"slots": tuple(slots.get(i, 0) for i in range(FLAG_COUNT)),
           "flags": tuple(flags.get(i, 0) for i in range(FLAG_COUNT))}
    for name, node in (("a", NODES), ("b", NODES + NODE_STRIDE),
                       ("c", NODES + 2 * NODE_STRIDE)):
        if node in nodes:
            out[f"{name}_idx"] = nodes[node]["idx"]
            out[f"{name}_next"] = nodes[node]["next"]
            out[f"{name}_prev"] = PREV_SEED + low_of(case)
    if mutation == "node_next_cleared" and "a_next" in out:
        out["a_next"] = 0
    return out


def esp_of(case, mutation):
    if _ended_is_exit(case, mutation):
        return EXIT_ESP if mutation != "error_esp_wrong" else EXIT_ESP + 4
    return ENTRY_ESP if mutation == "esp_not_after_ret" else ESP_AFTER_RET


def _ended_is_exit(case, mutation):
    (_slots, _flags, _nodes, _calls, error_at, _walked) = sweep(case, mutation)
    return error_at is not None and mutation != "error_not_fatal"


def ended_of(case, mutation):
    return "return" if not _ended_is_exit(case, mutation) else "exit"


def below_of(case, mutation):
    """The 0x20 bytes below the entry ESP: the frame's five pushed words on
    top, under them the free's three pushed words when the sweep freed a
    node, or the error path's three words when it ended on the fatal exit."""
    (seed, shape) = case
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[0x0C:0x20] = (dword(incoming["edi"]) + dword(incoming["esi"])
                        + dword(incoming["ebx"]) + dword(incoming["ecx"])
                        + dword(incoming["ebp"]))
    if mutation == "window_register_words_missing":
        below = bytearray(pattern(STACK_WINDOW, seed))
    _slots, _flags, _nodes, _calls, error_at, walked = sweep(case, mutation)
    if error_at is not None:
        if mutation != "window_error_words_missing":
            below[0x00:0x04] = dword(ERROR_WORD)
            below[0x04:0x08] = dword(FATAL_RET)
            below[0x08:0x0C] = dword(0xFFFFFFFF)
    elif walked and mutation != "window_free_words_missing":
        below[0x00:0x04] = dword(FILE_WORD)
        below[0x04:0x08] = dword(LINE_WORD)
        below[0x08:0x0C] = dword(0)
    return bytes(below)


def model(case, mutation=None):
    """What the entry should leave."""
    return {"calls": calls_of(case, mutation),
            "registers": registers_of(case, mutation),
            "memory": memory_of(case, mutation),
            "esp": esp_of(case, mutation),
            "below": below_of(case, mutation),
            "ended": ended_of(case, mutation)}


def describe(key, got, want):
    return f"{key}: got={got!r} want={want!r}"


MUTATIONS = (
    "slot_unlink_missing", "slot_unlink_always", "slot_compare_inverse",
    "slot_index_off_by_one", "bucket_offset_wrong", "flag_offset_wrong",
    "flag_check_missing", "flag_check_before_walk",
    "empty_bucket_skips_flag_check", "loop_bound_0x1ff", "loop_starts_at_1",
    "chain_next_offset_wrong", "chain_walk_single", "free_missing",
    "free_ecx_is_node", "free_words_swapped", "free_line_not_0x3a",
    "free_file_not_string", "eax_not_free_return", "edx_not_zero",
    "ecx_clobbered", "ebx_not_restored", "esi_not_restored",
    "edi_kept_table", "node_next_cleared", "error_site_wrong",
    "error_line_not_0x5b", "error_word_not_module", "error_exit_not_minus_one",
    "error_not_fatal", "error_esp_wrong", "window_error_words_missing",
    "window_register_words_missing", "window_free_words_missing",
    "esp_not_after_ret",
)


class Rig:
    """One emulator running the sweep with the pool free and the three
    error-path callees hooked; the fatal exit stops the run."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        body = STOCK + b"\xcc" * 8
        if bytes(machine.read(FUNC, len(body))) != body:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(body)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        machine.hook(FREE, self.on_free, 3)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_free(self, current):
        """FUN_0040B480: the object in ECX and the three stack words."""
        self.calls.append(("free", (current.mu.reg_read(UC_X86_REG_ECX),
                                    current.arg(0), current.arg(1),
                                    current.arg(2))))
        return FREE_ANSWER

    def on_address(self, current):
        """FUN_00408090: hands back the address its CALL left."""
        site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, current):
        """FUN_00408a60: the module word, the call site and the line word
        the PUSH 0x5b left, and 0."""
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
        slots, flags, nodes = state_of(case)
        machine.mu.mem_write(TABLE, bytes(TABLE_SIZE))
        for index, node in slots.items():
            machine.w32(TABLE + SLOT_BASE + index * 4, node)
        for index, value in flags.items():
            machine.w32(TABLE + index * 4, value)
        for node, fields in nodes.items():
            machine.mu.mem_write(node, pattern(NODE_STRIDE, seed))
            machine.w32(node + N_IDX, fields["idx"])
            machine.w32(node + N_PREV, PREV_SEED + low_of(case))
            machine.w32(node + N_NEXT, fields["next"])
        machine.mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, edx=TABLE, limit=CALL_LIMIT,
                         regs=dict(incoming_of(case)))
        except Fatal:
            ended = "exit"
        regs = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX,
                "ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX,
                "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
                "ebp": UC_X86_REG_EBP}
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": {r: machine.mu.reg_read(regs[r]) for r in REGISTERS},
                "memory": {"slots": tuple(machine.r32(TABLE + SLOT_BASE + i * 4)
                                          for i in range(FLAG_COUNT)),
                           "flags": tuple(machine.r32(TABLE + i * 4)
                                          for i in range(FLAG_COUNT)),
                           **{f"{name}_idx": machine.r32(node + N_IDX)
                              for name, node in (("a", NODES), ("b", NODES + NODE_STRIDE),
                                                 ("c", NODES + 2 * NODE_STRIDE))
                              if node in nodes},
                           **{f"{name}_next": machine.r32(node + N_NEXT)
                              for name, node in (("a", NODES), ("b", NODES + NODE_STRIDE),
                                                 ("c", NODES + 2 * NODE_STRIDE))
                              if node in nodes},
                           **{f"{name}_prev": machine.r32(node + N_PREV)
                              for name, node in (("a", NODES), ("b", NODES + NODE_STRIDE),
                                                 ("c", NODES + 2 * NODE_STRIDE))
                              if node in nodes}},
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
            if isinstance(value, tuple):
                diff = next((i for i, (a, b)
                             in enumerate(zip(got["memory"][name], value, strict=False))
                             if a != b), None)
                return (f"{label} memory {name}: first difference at [{diff}]: "
                        f"got={got['memory'][name][diff]} want={value[diff]} "
                        f"(length {len(got['memory'][name])}/{len(value)})")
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
    return [(501, 0), (768, 1), (257, 1), (1023, 1), (512, 1),
            (2304, 2), (256, 2), (4096, 3), (519, 3), (265, 3)]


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