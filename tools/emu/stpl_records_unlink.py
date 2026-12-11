# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60f950 record-array unlinker of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_records_unlink.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060f950

`FUN_0060f950` (128 bytes, 0x60f950..0x60f9d0, the target of the
`stpl_records_free_thunk` jump at `0x610080`) takes the object in `ECX`:
the entry count at `+4` and the array base at `+8`. Each entry (stride
0xC) first goes through `FUN_0060ecb0` (bare `RET`, the node unlinker),
then the node held at entry `+4` is unlinked through the signed entry
`+8` offset, and the two entry words are zeroed. The base is freed with
`FUN_00412650` (SMemFree, `RET 0x10`) when it is not null:

    0060f950  PUSH EBP
    0060f951  MOV EBP,ESP
    0060f953  PUSH ECX
    0060f954  PUSH EBX
    0060f955  PUSH EDI
    0060f956  XOR EBX,EBX
    0060f958  MOV EDI,ECX
    0060f95a  CMP dword ptr [EDI + 0x4],EBX      ; the entry count
    0060f95d  MOV dword ptr [EBP - 0x4],EBX      ; the counter, over the ECX slot
    0060f960  JBE 0x0060f9b4
    0060f962  PUSH ESI
    0060f963  MOV ESI,dword ptr [EDI + 0x8]      ; the array base
    0060f966  ADD ESI,EBX
    0060f968  MOV ECX,ESI
    0060f96a  CALL 0x0060ecb0                    ; the node unlinker, bare RET
    0060f96f  MOV EDX,dword ptr [ESI + 0x4]      ; P
    0060f972  TEST EDX,EDX
    0060f974  LEA EAX,[ESI + 0x4]
    0060f977  JZ 0x0060f9a2
    0060f979  MOV ESI,dword ptr [EAX + 0x4]      ; Q, signed
    0060f97c  TEST ESI,ESI
    0060f97e  JGE 0x0060f984
    0060f980  NOT ESI                            ; Q < 0: target = ~Q
    0060f982  JMP 0x0060f98b
    0060f984  MOV ECX,EAX
    0060f986  SUB ECX,dword ptr [EDX + 0x4]      ; Q >= 0: target = Q + (E+4) - [P+4]
    0060f989  ADD ESI,ECX
    0060f98b  MOV dword ptr [ESI],EDX            ; *target = P
    0060f98d  MOV ECX,dword ptr [EAX]
    0060f98f  MOV EDX,dword ptr [EAX + 0x4]
    0060f992  MOV dword ptr [ECX + 0x4],EDX      ; [P+4] = Q
    0060f995  MOV dword ptr [EAX],0x0            ; the two entry words
    0060f99b  MOV dword ptr [EAX + 0x4],0x0
    0060f9a2  MOV EAX,dword ptr [EBP - 0x4]
    0060f9a5  ADD EAX,0x1
    0060f9a8  ADD EBX,0xc
    0060f9ab  CMP EAX,dword ptr [EDI + 0x4]
    0060f9ae  MOV dword ptr [EBP - 0x4],EAX
    0060f9b1  JC 0x0060f963
    0060f9b3  POP ESI
    0060f9b4  MOV EDI,dword ptr [EDI + 0x8]      ; the base
    0060f9b7  TEST EDI,EDI
    0060f9b9  JZ 0x0060f9ca
    0060f9bb  PUSH 0x0
    0060f9bd  PUSH -0x2
    0060f9bf  PUSH 0x7436ac                      ; the typeinfo name string
    0060f9c4  PUSH EDI
    0060f9c5  CALL 0x00412650                    ; SMemFree, RET 0x10
    0060f9ca  POP EDI
    0060f9cb  POP EBX
    0060f9cc  MOV ESP,EBP
    0060f9ce  POP EBP
    0060f9cf  RET

The string at `0x7436ac` reads
`.?AV?$TSExplicitList@UMappingEntryNode@@$0?CCCCCCCD@@@`, the typeinfo
name of the list this array belongs to (the sibling `node_alloc_and_link`
passes the string at `0x74364c` the same way). `XrefsTo 0x60f950` on
2026-12-11 lists five references: the `JMP` at `00610080`
(`stpl_records_free_thunk`) and the calls at `0x610590`
(`stpl_list_dtor`), `0x610786` (`stpl_records_delete_flagged`),
`0x6107b3` (`stpl_records_head_clear`) and `0x6107e8`
(`stpl_object_clear_b`).

The stubs write `EAX`, `ESP` and `EIP` only. At the clean return
`ESI`, `EDI`, `EBX` and `EBP` are the incoming values the epilogue pops,
`ECX` and `EDX` hold the last entry's values (`ECX` the node when it had
one, else the entry address; `EDX` the signed offset `Q` when the node
was unlinked, else 0), and `EAX` is 0 when the free ran (the hook
answer) or the incoming `EAX` when the count and the base were both 0.
The counter local sits over the saved `ECX` slot at `EBP-4` and ends at
the count; the frame below the entry `ESP` holds the saved `EBP`, the
counter, the saved `EBX` and `EDI`, the saved `ESI` (a positive count),
and on the free path its four words plus the return word `0x60f9ca`. The
unlink return word `0x60f96f` stays at `ESP-8` of the loop only when a
positive count meets a null base, a combination the first entry would
fault on, so the runs cover the count 0 with either base and a positive
count with the free running. `--mutation-check` plants one defect at a
time in the model and requires each of them to be caught. Checks
game.exe only.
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

FUNC = 0x60F950
NAME = "stpl_records_unlink"
UNLINK = 0x60ECB0                            # FUN_0060ecb0, the node unlinker, bare RET
SMEM_FREE = 0x412650                        # FUN_00412650, SMemFree(ptr, file, line, flags), RET 0x10
TYPEINFO = 0x7436AC                         # the typeinfo name string, the free's file word
FREE_LINE = 0xFFFFFFFE                      # the -2 line word
UNLINK_RET = 0x60F96F                       # the address the CALL at 0x60f96a leaves
FREE_RET = 0x60F9CA                         # the address the CALL at 0x60f9c5 leaves
E_STRIDE = 0xC                              # the entry stride
NODE_STRIDE = 0x40                          # the fake node spacing
TGT_STRIDE = 0x40                           # the fake target spacing
OBJ = emu.HEAP + 0x30000                    # the fake object
ARRAY = emu.HEAP + 0x31000                  # the fake entry array
NODES = emu.HEAP + 0x32000                  # the fake nodes, node i at NODES + 0x40*i
TGT = emu.HEAP + 0x33000                    # the fake link targets, target i at TGT + 0x40*i
STACK_WINDOW = 0x28
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                     # no stack word
ESP_AFTER_RET = ENTRY_ESP + 4               # the bare RET ends on SP_INIT
CALL_LIMIT = 200000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                  # PUSH EBP
                      "8bec"                # MOV EBP,ESP
                      "51"                  # PUSH ECX
                      "53"                  # PUSH EBX
                      "57"                  # PUSH EDI
                      "33db"                # XOR EBX,EBX
                      "8bf9"                # MOV EDI,ECX
                      "395f04"              # CMP [EDI + 0x4],EBX
                      "895dfc"              # MOV [EBP - 0x4],EBX
                      "7652"                # JBE 0x60f9b4
                      "56"                  # PUSH ESI
                      "8b7708"              # MOV ESI,[EDI + 0x8]
                      "03f3"                # ADD ESI,EBX
                      "8bce"                # MOV ECX,ESI
                      "e841f3ffff"          # CALL 0x60ecb0
                      "8b5604"              # MOV EDX,[ESI + 0x4]
                      "85d2"                # TEST EDX,EDX
                      "8d4604"              # LEA EAX,[ESI + 0x4]
                      "7429"                # JZ 0x60f9a2
                      "8b7004"              # MOV ESI,[EAX + 0x4]
                      "85f6"                # TEST ESI,ESI
                      "7d04"                # JGE 0x60f984
                      "f7d6"                # NOT ESI
                      "eb07"                # JMP 0x60f98b
                      "8bc8"                # MOV ECX,EAX
                      "2b4a04"              # SUB ECX,[EDX + 0x4]
                      "03f1"                # ADD ESI,ECX
                      "8916"                # MOV [ESI],EDX
                      "8b08"                # MOV ECX,[EAX]
                      "8b5004"              # MOV EDX,[EAX + 0x4]
                      "895104"              # MOV [ECX + 0x4],EDX
                      "c70000000000"        # MOV [EAX],0x0
                      "c7400400000000"      # MOV [EAX + 0x4],0x0
                      "8b45fc"              # MOV EAX,[EBP - 0x4]
                      "83c001"              # ADD EAX,0x1
                      "83c30c"              # ADD EBX,0xc
                      "3b4704"              # CMP EAX,[EDI + 0x4]
                      "8945fc"              # MOV [EBP - 0x4],EAX
                      "72b0"                # JC 0x60f963
                      "5e"                  # POP ESI
                      "8b7f08"              # MOV EDI,[EDI + 0x8]
                      "85ff"                # TEST EDI,EDI
                      "740f"                # JZ 0x60f9ca
                      "6a00"                # PUSH 0x0
                      "6afe"                # PUSH -0x2
                      "68ac367400"          # PUSH 0x7436ac
                      "57"                  # PUSH EDI
                      "e8862ce0ff"          # CALL 0x412650
                      "5f"                  # POP EDI
                      "5b"                  # POP EBX
                      "8be5"                # MOV ESP,EBP
                      "5d"                  # POP EBP
                      "c3")                 # RET
assert len(STOCK) == 0x60F9D0 - FUNC, f"STOCK is {len(STOCK)} bytes"


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & 0xFFFFFFFF).to_bytes(4, "little")


def low_of(case):
    return case[0] & 0xFFFF


def layout_of(case):
    """The (count, base) the object carries: shape 0 the null pair, shape 1
    the count 0 with a base, shape 2 to 5 the positive counts."""
    (seed, shape) = case
    low = low_of(case)
    if shape == 0:
        return (0, 0)
    if shape == 1:
        return (0, ARRAY)
    if shape == 2:
        return (1 + (seed >> 3) % 4, ARRAY)
    if shape == 3:
        return (1 + (seed >> 4) % 4, ARRAY)
    if shape == 4:
        return (1, ARRAY)
    return (1 + (seed & 3), ARRAY)


def elements_of(case):
    """One (entry, P, Q, node, bias, target) tuple per entry. Kinds: 0 no
    node (shape 2), 1 the node with a Q >= 0 offset (shapes 3 and 4), 2
    the node with a Q < 0 offset (shapes 3 and 5); shape 3 cycles them."""
    (seed, shape) = case
    low = low_of(case)
    (count, base) = layout_of(case)
    out = []
    for i in range(count):
        entry = base + E_STRIDE * i
        node = NODES + NODE_STRIDE * i
        target = TGT + TGT_STRIDE * i
        kind = shape
        if shape == 2:
            kind = 0
        elif shape == 3:
            kind = (seed + i) % 3
        if kind == 0:
            p, q = 0, (0x11110000 + low * 7 + i * 13) & 0xFFFFFFFF
            bias = (0x22220000 + low) & 0xFFFFFFFF
        elif kind == 1:
            q = (low * 3 + i * 0x9E37) & 0xFFFF
            bias = (q + entry + 4 - target) & 0xFFFFFFFF
            p = node
        else:
            q = (-(target + 1)) & 0xFFFFFFFF
            bias = (0x22220000 + low) & 0xFFFFFFFF
            p = node
        out.append((entry, p, q, node, bias, target))
    return out


def incoming_of(case):
    low = low_of(case)
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": OBJ, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x4C000000 + low,
            "ebp": 0x2A2A0000 + low}


def initial_memory(case):
    """The dwords the run starts with: the window pattern, the object, the
    entries, the fake nodes and the target slots."""
    (seed, shape) = case
    mem = {}
    window = pattern(STACK_WINDOW, seed)
    for k in range(0, STACK_WINDOW, 4):
        mem[ENTRY_ESP - STACK_WINDOW + k] = int.from_bytes(window[k:k + 4], "little")
    low = low_of(case)
    (count, base) = layout_of(case)
    mem[OBJ] = 0x51510000 + low
    mem[OBJ + 4] = count
    mem[OBJ + 8] = base
    for (entry, p, q, node, bias, target) in elements_of(case):
        mem[entry] = 0x5A5A0000 + low
        mem[entry + 4] = p
        mem[entry + 8] = q
        mem[node] = 0x4E4F0000 + low
        mem[node + 4] = bias
        mem[target] = 0x77770000 + low
    return mem


def watched_of(case):
    (count, _base) = layout_of(case)
    addrs = [OBJ, OBJ + 4, OBJ + 8]
    for (entry, _p, _q, node, _bias, target) in elements_of(case):
        addrs += [entry, entry + 4, entry + 8, node, node + 4, target]
    return addrs


def model(case, mutation=None):
    """A transcription of the function over a dword dict, with one defect
    planted per mutation name."""
    mem = initial_memory(case)

    def rd(addr):
        return mem.get(addr, 0)

    def wr(addr, value):
        mem[addr] = value & 0xFFFFFFFF

    calls = []
    incoming = incoming_of(case)
    r = dict(incoming)
    esp = ENTRY_ESP
    if mutation != "ebp_not_saved":
        wr(esp - 4, r["ebp"])
    esp -= 4                                     # PUSH EBP
    ebp = esp
    wr(esp - 4, r["ecx"]); esp -= 4              # PUSH ECX
    wr(esp - 4, r["ebx"]); esp -= 4              # PUSH EBX
    wr(esp - 4, r["edi"]); esp -= 4              # PUSH EDI
    ebx = 0
    edi = r["ecx"]
    if mutation != "local_slot_not_written":
        wr(ebp - 4, 0)                           # the counter over the ECX slot
    count = rd(edi + 4)
    if count != 0:
        esp -= 4; wr(esp, r["esi"])              # PUSH ESI
        local = 0
        off = 0
        stride = 0x10 if mutation == "stride_0x10" else E_STRIDE
        bound = count + 1 if mutation == "loop_bound_off_by_one" else count
        while True:
            esi = (rd(edi + 8) + off) & 0xFFFFFFFF
            if mutation != "unlink_call_missing":
                calls.append(("unlink", (esi,)))
                r["eax"] = 0                     # the stub answer
            p = rd(esi + 4)
            edx = p
            eax = esi + 4
            if p != 0:
                q = rd(eax + 4)
                negative = q >= 0x80000000
                if mutation == "q_sign_test_inverted":
                    negative = not negative
                if negative:
                    target = q if mutation == "neg_target_not_complement" \
                        else (~q) & 0xFFFFFFFF
                elif mutation == "pos_target_bias_not_subtracted":
                    target = (q + eax) & 0xFFFFFFFF
                else:
                    target = (q + eax - rd(edx + 4)) & 0xFFFFFFFF
                wr(target, q if mutation == "target_write_uses_q" else edx)
                ecx = rd(eax)
                edx = rd(eax + 4)
                if mutation != "node_backlink_not_written":
                    wr(ecx + 4, edx)             # [P+4] = Q
                if mutation == "zero_element_fields_kept":
                    pass
                elif mutation == "element_zero_only_first_word":
                    wr(eax, 0)
                else:
                    wr(eax, 0)
                    wr(eax + 4, 0)
                r["ecx"] = ecx
            else:
                r["ecx"] = esi
            r["edx"] = edx
            local += 1
            off = (off + stride) & 0xFFFFFFFF
            if mutation != "local_slot_not_written":
                wr(ebp - 4, local)
            if local < bound:
                continue
            break
        r["esi"] = rd(esp)                       # POP ESI
        if mutation == "esi_last_element":
            r["esi"] = (rd(edi + 8) + off - stride) & 0xFFFFFFFF
        esp += 4
    edi = rd(edi + 8)                            # the base
    if edi != 0 or mutation == "free_called_when_base_null":
        a0 = OBJ if mutation == "free_arg_not_base" else edi
        a1 = 0x6CC824 if mutation == "free_string_word_wrong" else TYPEINFO
        line = 0xFFFFFFFD if mutation == "free_line_not_minus_two" else FREE_LINE
        if mutation == "free_args_swapped":
            a0, a1 = a1, a0
        for value in (0, line, a1, a0):          # the pushes run base-last, so the base sits lowest
            esp -= 4
            if mutation != "free_words_missing":
                wr(esp, value)
        esp -= 4
        if mutation != "free_words_missing":
            wr(esp, FREE_RET)
        esp += 4 + 4 * 4                         # the stub pops the return word and the four
        calls.append(("smemfree", (a0, a1, line, 0)))
        if mutation != "eax_in_kept_on_free_path":
            r["eax"] = 0
    edi = rd(esp); esp += 4                      # POP EDI
    ebx = rd(esp); esp += 4                      # POP EBX
    if mutation == "edi_not_incoming":
        edi = (rd(OBJ + 8)) & 0xFFFFFFFF
    if mutation == "ebx_not_incoming":
        ebx = 0
    esp = ebp
    ebp = rd(esp); esp += 4                      # POP EBP
    esp += 4                                     # RET
    if mutation == "ecx_not_from_last_element":
        r["ecx"] = 0
    if mutation == "edx_clobbered":
        r["edx"] = 0
    if mutation == "esp_not_after_ret":
        esp -= 4
    return {"calls": tuple(calls),
            "registers": {"eax": r["eax"], "ebx": ebx, "ecx": r["ecx"],
                          "edx": r["edx"], "esi": r["esi"], "edi": edi,
                          "ebp": ebp},
            "memory": {addr: mem.get(addr, 0) for addr in watched_of(case)},
            "esp": esp,
            "below": b"".join(mem[ENTRY_ESP - STACK_WINDOW + 4 * k].to_bytes(4, "little")
                              for k in range(STACK_WINDOW // 4)),
            "ended": "return"}


MUTATIONS = (
    "unlink_call_missing", "stride_0x10", "loop_bound_off_by_one",
    "zero_element_fields_kept", "element_zero_only_first_word",
    "q_sign_test_inverted", "neg_target_not_complement",
    "pos_target_bias_not_subtracted", "target_write_uses_q",
    "node_backlink_not_written", "free_line_not_minus_two",
    "free_string_word_wrong", "free_called_when_base_null",
    "free_args_swapped", "free_arg_not_base", "esi_last_element",
    "ecx_not_from_last_element", "edx_clobbered",
    "eax_in_kept_on_free_path", "ebp_not_saved", "local_slot_not_written",
    "free_words_missing", "esp_not_after_ret", "ebx_not_incoming",
    "edi_not_incoming",
)


class Rig:
    """One emulator running the unlinker with the node unlinker and
    SMemFree hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        machine.hook(UNLINK, self.on_unlink, 0)
        machine.hook(SMEM_FREE, self.on_free, 4)

    def on_unlink(self, current):
        """FUN_0060ecb0: the entry address in ECX, no stack word."""
        self.calls.append(("unlink", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return 0

    def on_free(self, current):
        """FUN_00412650: the base, the typeinfo string, -2 and 0."""
        self.calls.append(("smemfree", tuple(current.arg(index)
                                             for index in range(4))))
        return 0

    def run(self, case):
        self.calls = []
        machine = self.machine
        (seed, _shape) = case
        incoming = incoming_of(case)
        for addr, value in initial_memory(case).items():
            machine.w32(addr, value)
        machine.call(FUNC, ecx=OBJ, limit=CALL_LIMIT, regs=dict(incoming))
        regs = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX,
                "ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX,
                "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
                "ebp": UC_X86_REG_EBP}
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": {name: machine.mu.reg_read(regs[name])
                              for name in REGISTERS},
                "memory": {addr: machine.r32(addr)
                           for addr in watched_of(case)},
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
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
            return (f"{label} registers {name}: got={got['registers'][name]:#x} "
                    f"want={want['registers'][name]:#x}")
    for addr, value in want["memory"].items():
        if got["memory"][addr] != value:
            return (f"{label} memory 0x{addr:08x}: "
                    f"got={got['memory'][addr]:#x} want={value:#x}")
    if got["esp"] != want["esp"]:
        return f"{label} esp: got={got['esp']:#x} want={want['esp']:#x}"
    if got["below"] != want["below"]:
        for i, (a, b) in enumerate(zip(got["below"], want["below"])):
            if a != b:
                return (f"{label} below: first difference at +0x{i:x}: "
                        f"got=0x{a:02x} want=0x{b:02x} "
                        f"(length {len(got['below'])}/{len(want['below'])})")
    eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        return f"{label} did not return: eip=0x{eip:08x}"
    return None


def fixed_cases():
    return [(701, 0), (702, 1), (714, 1), (703, 2), (709, 2),
            (721, 3), (722, 3), (705, 4), (715, 4), (706, 5), (713, 5)]


def random_case(rng):
    return (rng.getrandbits(24), rng.randrange(6))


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