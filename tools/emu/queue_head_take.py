# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6c2090 queue head take of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python queue_head_take.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c2090

`FUN_006c2090` (125 bytes, 0x6c2090..0x6c210d, `RET 0x4`) takes the head
entry off the D2QSQueue chain the object in `ECX` keeps, under the critical
section at the object's `+0x4`:

    006c2090  PUSH EBP
    006c2091  MOV EBP,ESP
    006c2093  PUSH ECX
    006c2094  PUSH EBX
    006c2095  PUSH ESI
    006c2096  MOV ESI,ECX
    006c2098  LEA EAX,[ESI + 0x4]
    006c209b  PUSH EDI
    006c209c  PUSH EAX
    006c209d  MOV EBX,EDX
    006c209f  MOV dword ptr [EBP - 0x4],EAX
    006c20a2  CALL dword ptr [0x006cc218]    ; EnterCriticalSection(&obj->cs)
    006c20a8  MOV EDI,dword ptr [ESI + 0x1c] ; the head node
    006c20ab  TEST EDI,EDI
    006c20ad  JZ 0x006c20f6                  ; an empty chain returns 0
    006c20af  MOVZX EAX,word ptr [EDI]       ; the entry size
    006c20b2  CMP AX,word ptr [EBP + 0x8]    ; against the stack word
    006c20b6  JBE 0x006c20c2
    006c20b8  MOV dword ptr [ESI],0x1        ; too big: the flag, and 0 back
    006c20be  XOR EBX,EBX
    006c20c0  JMP 0x006c20d6
    006c20c2  MOVZX EAX,AX
    006c20c5  PUSH EAX                       ; the size
    006c20c6  LEA ECX,[EDI + 0x8]
    006c20c9  PUSH ECX                       ; the entry data
    006c20ca  PUSH EBX                       ; the EDX buffer
    006c20cb  CALL 0x006829c0                ; memcpy: dst EDX, src node+8
    006c20d0  MOVZX EBX,word ptr [EDI]       ; the size, re-read
    006c20d3  ADD ESP,0xc
    006c20d6  MOV ECX,dword ptr [ESI + 0x1c]
    006c20d9  MOV EDI,dword ptr [EDI + 0x4]  ; the next link
    006c20dc  PUSH 0x0
    006c20de  PUSH 0x78                      ; line 120 of D2QSQueue.cpp
    006c20e0  MOV EDX,0x6fc88c               ; the tag
    006c20e5  CALL 0x0040b3c0                ; the node free, RET 0x8
    006c20ea  TEST EDI,EDI
    006c20ec  MOV dword ptr [ESI + 0x1c],EDI ; the new head
    006c20ef  JNZ 0x006c20f8
    006c20f1  MOV dword ptr [ESI + 0x20],EDI ; the tail, when the chain ends
    006c20f4  JMP 0x006c20f8
    006c20f6  XOR EBX,EBX
    006c20f8  MOV EDX,dword ptr [EBP - 0x4]
    006c20fb  PUSH EDX
    006c20fc  CALL dword ptr [0x006cc214]    ; LeaveCriticalSection(&obj->cs)
    006c2102  POP EDI
    006c2103  POP ESI
    006c2104  MOV EAX,EBX
    006c2106  POP EBX
    006c2107  MOV ESP,EBP
    006c2109  POP EBP
    006c210a  RET 0x4

The object is the one `critical_section_object_init` (FUN_006c1f60) sets up:
`+0x1c` the chain head, `+0x20` the tail, `+0x4` the critical section, and
`+0` the flag this function raises when the head entry is bigger than the
stack word. `memcpy` is `FUN_006829c0` (game-functions.tsv), a cdecl copy: at callee
entry `[ESP+4]` is the destination, `[ESP+8]` the source and `[ESP+0xc]` the
length (the destination is `ECX`'s first stack word — here the `EDX` buffer),
so `ADD ESP,0xc` here takes the words back. `FUN_0040b3c0(line, 0)`
frees the block in `ECX` with the `EDX` tag (`critical_section_object_clear`
frees with the same tag, frontier-ring.md:34). Only caller
`member_170_call_guarded` (FUN_006bc120, unnamed-frontier.md:514) at
`006bc13b`, which passes the object at `[EAX+0x170]`.

The emu stub writes `EAX` only, so at the return `EAX` is the size copied or
0, `EBX` the incoming value (`POP EBX` restores it), `ECX` the head it took
(the object itself on the empty chain), `EDX` `obj+4` (the `MOV EDX,[EBP-0x4]`
before the leave), and `ESI`, `EDI`, `EBP` are what they came in with. The observables are the ordered calls, the seven
registers, the three object words, `ESP` and the 0x14 bytes below the entry
`ESP` (the five saved registers, with the saved `ECX` slot reused for
`obj+4`). `--mutation-check` plants one defect at a time in the model and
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

FUNC = 0x6C2090
NAME = "queue_head_take"
ENTER_SLOT = 0x6CC218                      # the EnterCriticalSection slot
LEAVE_SLOT = 0x6CC214                      # the LeaveCriticalSection slot
MEMCPY = 0x6829C0                          # memcpy, cdecl: the caller pops
FREE_NODE = 0x40B3C0                       # the block free, RET 0x8
TAG = 0x6FC88C                             # the free tag (D2QSQueue.cpp)
LINE = 0x78                                # the free line, 120
OBJ = emu.HEAP + 0x10000                   # the fake queue object
OBJ_FLAG = OBJ                             # the too-big flag
OBJ_CS = OBJ + 0x04                        # the critical section pointer
OBJ_HEAD = OBJ + 0x1C                      # the chain head
OBJ_TAIL = OBJ + 0x20                      # the chain tail
NODES = emu.HEAP + 0x30000                 # the fake nodes
NODE_STRIDE = 0x400
NODE_DATA = 0x08                           # the data inside a node
BUF = emu.HEAP + 0x50000                   # the fake EDX buffer
STACK_WINDOW = 0x14                        # the five saved registers
W_EDI = 0x00                               # ENTRY_ESP - 0x14
W_ESI = 0x04                               # ENTRY_ESP - 0x10
W_EBX = 0x08                               # ENTRY_ESP - 0xC
W_ECX_SLOT = 0x0C                          # ENTRY_ESP - 0x8, reused for obj+4
W_EBP = 0x10                               # ENTRY_ESP - 0x4
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                    # the return word and one stack word
ESP_AFTER_RET = ENTRY_ESP + 8              # RET 0x4 ends on SP_INIT
CALL_LIMIT = 40000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                  # PUSH EBP
                      "8bec"                # MOV EBP,ESP
                      "51"                  # PUSH ECX
                      "53"                  # PUSH EBX
                      "56"                  # PUSH ESI
                      "8bf1"                # MOV ESI,ECX
                      "8d4604"              # LEA EAX,[ESI + 0x4]
                      "57"                  # PUSH EDI
                      "50"                  # PUSH EAX
                      "8bda"                # MOV EBX,EDX
                      "8945fc"              # MOV [EBP - 0x4],EAX
                      "ff1518c26c00"        # CALL dword ptr [0x6cc218]
                      "8b7e1c"              # MOV EDI,[ESI + 0x1c]
                      "85ff"                # TEST EDI,EDI
                      "7447"                # JZ 0x6c20f6
                      "0fb707"              # MOVZX EAX,word ptr [EDI]
                      "663b4508"            # CMP AX,word ptr [EBP + 0x8]
                      "760a"                # JBE 0x6c20c2
                      "c70601000000"        # MOV dword ptr [ESI],0x1
                      "33db"                # XOR EBX,EBX
                      "eb14"                # JMP 0x6c20d6
                      "0fb7c0"              # MOVZX EAX,AX
                      "50"                  # PUSH EAX
                      "8d4f08"              # LEA ECX,[EDI + 0x8]
                      "51"                  # PUSH ECX
                      "53"                  # PUSH EBX
                      "e8f008fcff"          # CALL 0x6829c0
                      "0fb71f"              # MOVZX EBX,word ptr [EDI]
                      "83c40c"              # ADD ESP,0xc
                      "8b4e1c"              # MOV ECX,[ESI + 0x1c]
                      "8b7f04"              # MOV EDI,[EDI + 0x4]
                      "6a00"                # PUSH 0x0
                      "6a78"                # PUSH 0x78
                      "ba8cc86f00"          # MOV EDX,0x6fc88c
                      "e8d692d4ff"          # CALL 0x40b3c0
                      "85ff"                # TEST EDI,EDI
                      "897e1c"              # MOV [ESI + 0x1c],EDI
                      "7507"                # JNZ 0x6c20f8
                      "897e20"              # MOV [ESI + 0x20],EDI
                      "eb02"                # JMP 0x6c20f8
                      "33db"                # XOR EBX,EBX
                      "8b55fc"              # MOV EDX,[EBP - 0x4]
                      "52"                  # PUSH EDX
                      "ff1514c26c00"        # CALL dword ptr [0x6cc214]
                      "5f"                  # POP EDI
                      "5e"                  # POP ESI
                      "8bc3"                # MOV EAX,EBX
                      "5b"                  # POP EBX
                      "8be5"                # MOV ESP,EBP
                      "5d"                  # POP EBP
                      "c20400")             # RET 0x4
assert len(STOCK) == 0x6C210D - FUNC, f"STOCK is {len(STOCK)} bytes"


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & 0xFFFFFFFF).to_bytes(4, "little")


def low_of(case):
    (seed, _shape) = case
    return seed & 0xFFFF


def size_of(case):
    """The head entry's size word."""
    (seed, _shape) = case
    return 0x20 + (seed & 0x1F)


def limit_of(case):
    """The stack word: shape 1 one above the size, shape 2 equal, shape 3
    below, shape 0 (empty chain) equal."""
    (_seed, shape) = case
    size = size_of(case)
    return size + (0, 1, 0, -1)[shape]


def head_of(case):
    """0 on the empty chain (shape 0), the first fake node otherwise."""
    (_seed, shape) = case
    return 0 if shape == 0 else NODES


def next_of(case):
    """The link after the head: a second node on shapes 1 and 3, 0 on 0, 2."""
    (_seed, shape) = case
    return NODES + NODE_STRIDE if shape in (1, 3) else 0


def buf_of(case):
    return BUF + (low_of(case) & 0xFF)


def flag_junk_of(case):
    return 0x77770000 + low_of(case)


def tail_junk_of(case):
    return 0x33330000 + low_of(case)


def incoming_of(case):
    low = low_of(case)
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": OBJ,
            "edx": buf_of(case), "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x2A2A0000 + low}


def copies_of(case, mutation):
    """True when the head fits the stack word and the copy runs."""
    (_seed, shape) = case
    if shape == 0:
        return False
    if mutation == "cmp_le_not_lt":
        return size_of(case) < limit_of(case)
    if mutation == "limit_not_stack_word":
        return True                        # the incoming EDX buffer, huge
    return size_of(case) <= limit_of(case)


def calls_of(case, mutation):
    """The ordered callee calls the entry should make."""
    head = head_of(case)
    calls = []
    if mutation != "enter_call_missing":
        calls.append(("enter", (OBJ_CS,)))
    if head:
        if copies_of(case, mutation):
            dst = buf_of(case)
            src = head + NODE_DATA
            length = size_of(case)
            if mutation == "memcpy_dst_not_edx":
                dst = OBJ
            if mutation == "memcpy_src_not_node":
                src = buf_of(case)
            if mutation == "memcpy_len_not_word":
                length = limit_of(case)
            if mutation == "size_read_from_buffer":
                length = 0xABCD
            if mutation != "memcpy_call_missing":
                calls.append(("memcpy", (dst, src, length)))
        tag = 0 if mutation == "free_tag_not_zero" else TAG
        line = 0 if mutation == "free_line_not_0x78" else LINE
        if mutation != "free_call_missing":
            calls.append(("free", (head, tag, line, 0)))
    if mutation != "leave_call_missing":
        calls.append(("leave", (OBJ_CS,)))
    return tuple(calls)


def registers_of(case, mutation):
    incoming = incoming_of(case)
    head = head_of(case)
    copy = copies_of(case, mutation)
    size = size_of(case)
    registers = dict(incoming)
    registers["eax"] = size if copy else 0
    if mutation == "eax_not_size":
        registers["eax"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    registers["ecx"] = OBJ if head == 0 else head
    if mutation == "ecx_not_head":
        registers["ecx"] = OBJ
    registers["edx"] = OBJ_CS          # the MOV EDX,[EBP - 0x4] before the leave
    if mutation == "edx_not_cs":
        registers["edx"] = incoming["edx"]
    if mutation == "esi_not_restored":
        registers["esi"] = 0
    if mutation == "edi_not_restored":
        registers["edi"] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0
    return registers


def memory_of(case, mutation):
    """The three object words after the run."""
    (_seed, shape) = case
    head = head_of(case)
    nxt = next_of(case)
    overflow = bool(head) and not copies_of(case, mutation)
    flag = 1 if overflow else flag_junk_of(case)
    if mutation == "overflow_flag_not_set":
        flag = flag_junk_of(case)
    if mutation == "overflow_flag_not_one":
        flag = 2
    out_head = nxt
    if head and mutation == "head_not_unlinked":
        out_head = head
    out_tail = tail_junk_of(case)
    if head and nxt == 0:
        out_tail = 0
    if mutation == "tail_not_cleared":
        out_tail = tail_junk_of(case)
    if mutation == "tail_cleared_when_not_empty":
        out_tail = 0
    return {"flag": flag, "head": out_head, "tail": out_tail}


def esp_of(mutation):
    return ENTRY_ESP if mutation == "esp_not_after_ret" else ESP_AFTER_RET


def below_of(case, mutation):
    """The 0x14 bytes below the entry ESP: the five saved registers, with the
    saved ECX slot holding obj+4 (the code reuses it)."""
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, case[0]))
    if mutation != "window_ebp_missing":
        below[W_EBP:W_EBP + 4] = dword(incoming["ebp"])
    if mutation != "window_ecx_slot_not_obj4":
        below[W_ECX_SLOT:W_ECX_SLOT + 4] = dword(OBJ_CS)
    if mutation != "window_ebx_not_saved":
        below[W_EBX:W_EBX + 4] = dword(incoming["ebx"])
    if mutation != "window_esi_missing":
        below[W_ESI:W_ESI + 4] = dword(incoming["esi"])
    if mutation != "window_edi_missing":
        below[W_EDI:W_EDI + 4] = dword(incoming["edi"])
    return bytes(below)


def model(case, mutation=None):
    """What the entry should leave."""
    return {"calls": calls_of(case, mutation),
            "registers": registers_of(case, mutation),
            "memory": memory_of(case, mutation),
            "esp": esp_of(mutation),
            "below": below_of(case, mutation)}


def describe(key, got, want):
    return f"{key}: got={got!r} want={want!r}"


MUTATIONS = (
    "enter_call_missing", "leave_call_missing", "memcpy_call_missing",
    "free_call_missing", "memcpy_dst_not_edx", "memcpy_src_not_node",
    "memcpy_len_not_word", "free_tag_not_zero", "free_line_not_0x78",
    "overflow_flag_not_set", "overflow_flag_not_one", "head_not_unlinked",
    "tail_not_cleared", "tail_cleared_when_not_empty", "eax_not_size",
    "ebx_clobbered", "ecx_not_head", "edx_not_cs",
    "esi_not_restored", "edi_not_restored", "ebp_not_restored",
    "window_ebp_missing", "window_ecx_slot_not_obj4", "window_ebx_not_saved",
    "window_esi_missing", "window_edi_missing", "cmp_le_not_lt",
    "limit_not_stack_word", "size_read_from_buffer", "esp_not_after_ret",
)


class Rig:
    """One emulator running the entry with the two critical-section slots
    taken over, the copy and the node free hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        want = STOCK
        if bytes(machine.read(FUNC, len(want))) != want:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} body "
                             f"bytes the oracle rebuilds")
        machine.slots[machine.r32(ENTER_SLOT)] = ("EnterCriticalSection",
                                                  self.on_enter)
        machine.slots[machine.r32(LEAVE_SLOT)] = ("LeaveCriticalSection",
                                                  self.on_leave)
        machine.hook(MEMCPY, self.on_memcpy, 0)
        machine.hook(FREE_NODE, self.on_free, 2)

    def on_enter(self, current):
        """EnterCriticalSection: the section it is given. The game treats it
        as void, so the stub keeps EAX."""
        self.calls.append(("enter", (current.arg(0),)))
        return (current.mu.reg_read(UC_X86_REG_EAX), 1)

    def on_leave(self, current):
        """LeaveCriticalSection: the section it is given. Void, so the stub
        keeps EAX."""
        self.calls.append(("leave", (current.arg(0),)))
        return (current.mu.reg_read(UC_X86_REG_EAX), 1)

    def on_memcpy(self, current):
        """The copy: the destination (the first stack word, which is also the
        incoming EDX), the source and the length. It pops nothing here; the
        entry's ADD ESP,0xc does."""
        self.calls.append(("memcpy", (current.arg(0), current.arg(1),
                                      current.arg(2))))
        return 0

    def on_free(self, current):
        """The node free: the block, the tag in EDX, the line and the zero."""
        self.calls.append(("free", (current.mu.reg_read(UC_X86_REG_ECX),
                                    current.mu.reg_read(UC_X86_REG_EDX),
                                    current.arg(0), current.arg(1))))
        return 0

    def run(self, case):
        self.case = case
        self.calls = []
        machine = self.machine
        (seed, shape) = case
        low = seed & 0xFFFF
        head = head_of(case)
        nxt = next_of(case)
        machine.w32(OBJ_FLAG, flag_junk_of(case))
        machine.w32(OBJ_CS, 0x44440000 + low)
        machine.w32(OBJ_HEAD, head)
        machine.w32(OBJ_TAIL, tail_junk_of(case))
        machine.mu.mem_write(NODES, pattern(2 * NODE_STRIDE, seed))
        if head:
            machine.w32(NODES, size_of(case))
            machine.w32(NODES + 4, nxt)
        machine.mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, limit_of(case), ecx=OBJ, edx=buf_of(case),
                     limit=CALL_LIMIT,
                     regs=dict(incoming_of(case)))
        regs = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX,
                "ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX,
                "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
                "ebp": UC_X86_REG_EBP}
        return {"calls": tuple(self.calls),
                "registers": {r: machine.mu.reg_read(regs[r]) for r in REGISTERS},
                "memory": {"flag": machine.r32(OBJ_FLAG),
                           "head": machine.r32(OBJ_HEAD),
                           "tail": machine.r32(OBJ_TAIL)},
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "below": machine.read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)}


def check(rig, case, want):
    got = rig.run(case)
    label = f"FUN_{FUNC:08x} seed={case[0]} shape={case[1]}"
    if got["eip"] != emu.RET_MAGIC:
        return f"{label} EIP: got={got['eip']:x}"
    if got["calls"] != want["calls"]:
        return f"{label} calls: got={got['calls']!r} want={want['calls']!r}"
    for name in REGISTERS:
        if got["registers"][name] != want["registers"][name]:
            return describe(f"{label} registers {name}",
                            got["registers"][name], want["registers"][name])
    for name in ("flag", "head", "tail"):
        if got["memory"][name] != want["memory"][name]:
            return describe(f"{label} memory {name}",
                            got["memory"][name], want["memory"][name])
    if got["esp"] != want["esp"]:
        return describe(f"{label} esp", got["esp"], want["esp"])
    if got["below"] != want["below"]:
        for i, (a, b) in enumerate(zip(got["below"], want["below"], strict=False)):
            if a != b:
                return (f"{label} below: first difference at +0x{i:x}: "
                        f"got=0x{a:02x} want=0x{b:02x} "
                        f"(length {len(got['below'])}/{len(want['below'])})")
        return f"{label} below: length {len(got['below'])} != {len(want['below'])}"
    return None


def fixed_cases():
    return [(301, 0), (302, 1), (303, 2), (304, 3)]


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