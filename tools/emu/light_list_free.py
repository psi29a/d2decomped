# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's light-list free at FUN_004758d0 against a model of it.

Run: cd tools/emu && ./.venv/bin/python light_list_free.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004758d0

    004758d0  PUSH ESI                       ; one register saved whatever the list holds ...
    004758d1  MOV ESI,dword ptr [0x007b5668] ; ... and the head of that light list read here
    004758d7  TEST ESI,ESI
    004758d9  JZ 0x00475915                  ; an empty list frees nothing at all
    004758db  PUSH EDI                       ; a list that has nodes saves this one too
    004758dc  LEA ESP,[ESP]
    004758e0  MOV ECX,dword ptr [ESI + 0x30] ; each node carries a block of its own ...
    004758e3  TEST ECX,ECX
    004758e5  MOV EDI,dword ptr [ESI + 0x28] ; ... and the next node after it
    004758e8  JZ 0x004758fb                  ; with no block only the node goes
    004758ea  PUSH 0x0                       ; that free takes its line, then a word ...
    004758ec  PUSH 0x57d
    004758f1  MOV EDX,0x6d6f10               ; ... the file tag \\.\\DRAW\\LightMap.cpp and ECX it
    004758f6  CALL 0x0040b3c0
    004758fb  PUSH 0x0                       ; then the node itself, line 0x57f ...
    004758fd  PUSH 0x57f
    00475902  MOV EDX,0x6d6f10
    00475907  MOV ECX,ESI
    00475909  CALL 0x0040b3c0
    0047590e  TEST EDI,EDI
    00475910  MOV ESI,EDI                    ; ... and on to the next node until there is none
    00475912  JNZ 0x004758e0
    00475914  POP EDI                        ; both saved registers come back ...
    00475915  MOV dword ptr [0x007b5668],0x0 ; ... the head goes to zero either way ...
    0047591f  POP ESI
    00475920  RET                            ; ... and this bare RET leaves that one word

(`Disasm 004758D0..00475960`, `DumpBytes 006D6F10` (the tag reads `.\\DRAW\\LightMap.cpp`) and
`Disasm 0040B3C0..0040B420`, read on 2026-12-22. That free takes ECX the pointer, EDX the file
string and two words it pops with its own `RET 0x8`, answering 1; it is hooked here so no heap is
needed and its answer is known. The node comes from `FUN_00474160` (`Disasm 00474160..004742A0`, the
same day), which allocates 0x34 bytes, links itself at +0x28 under the old head, and fills +0x30
with a second block only for the node that finds the list empty; lighting.md:119 reads this list.
`XrefsTo 004758d0` lists one site, `0x44c8e8` in `FUN_0044c890`, which client-leave-game-teardown.md
covers as part of the leave-game order; names.tsv:886 and frontier-ring.md:92 are the rows this
rewrites.)

The claim is that this walks that list through +0x28 and frees each node's block at +0x30 first when
that word is set, then the node itself, both through that free with the same file tag and lines 0x57d
and 0x57f, and then zeroes the head — an empty list frees nothing but still zeroes it. Both saved
registers come back as they went; ECX and EDX keep what that free last took, EAX its answer, and on
the empty path all three keep theirs. `ESP` comes back +4 past this call's entry, and the words below
it hold the two saves a non-empty list makes against the one an empty list makes. Observables: every
recorded free with its pointer, tag and both words, the seven registers, `ESP`, the head word left at
zero, the planted nodes left as they were and that window. Fixed cases walk lists of 0 to 4 nodes
with their blocks set and unset. `--mutation-check` plants one defect at a time in the model:
`block_free_skipped`, `node_free_skipped`, `block_test_inverted`, `order_reversed`, `first_line_wrong`,
`second_line_wrong`, `tag_string_wrong`, `next_offset_0x2c`, `head_read_from_the_count_global`,
`head_not_cleared`, `chain_walked_from_the_tail`, `last_node_freed_twice`, `esi_left_at_zero`,
`edi_clobbered`, `answer_not_returned`, `empty_path_pushes_edi`, `entry_window_unmodelled` and
`esp_off_by_four`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x4758D0                            # no stack word and no register of its own to pass
HEAD_GLOBAL = 0x7B5668                     # the light list's head; nothing else is passed to it
COUNT_GLOBAL = 0x7B566C                    # the neighbour a wrong offset would read instead
NEXT_OFFSET = 0x28                         # where each node links to the one after it
BLOCK_OFFSET = 0x30                        # and the block that only the first node carries
ALT_OFFSET = 0x2C                          # the word a mutant would walk through instead
TAG_TEXT = 0x6D6F10                        # .\DRAW\LightMap.cpp, both frees' file tag
FREE = 0x40B3C0                            # ECX the pointer, EDX the tag, two words it pops
BLOCK_LINE = 0x57D                         # the line for that block ...
NODE_LINE = 0x57F                          # ... and for the node itself
STACK_WORD = 0x0                           # the word both pushes carry beside the line
RETURN_BLOCK_FREE = 0x4758FB               # what that call leaves for each of its two sites ...
RETURN_NODE_FREE = 0x47590E                # ... here and here
FREE_ANSWER = 0x1                          # what that free answers in EAX
NODE_BYTES = 0x34                          # a light node, as FUN_00474160 allocates it
NODE_STRIDE = 0x40                         # one node per stride of the planted chain
CHAIN_NODES = 5                            # the longest list a case plants
NULL_NODE = 0x0                            # an empty list's head
NULL_WORD = 0x0                             # what each node's +0x2c word holds
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # this call's own return word, no argument above it
ESP_AFTER_RET = ENTRY_ESP + 4              # its bare RET lifts that word and nothing else
STACK_DEPTH = 0x18                         # a window around the entry: two saves below at most
CALL_LIMIT = 2000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}


def pattern(size, seed):
    """Bytes with no zero in them, so a written word shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & 0xFFFFFFFF


def dword(value):
    return mask(value).to_bytes(4, "little")


def put(image, offset, value):
    """One word at that offset of a planted image."""
    image[offset:offset + 4] = value


def incoming_of(case):
    """The registers its caller leaves behind; this function reads none of them but the head."""
    seed = case["seed"]
    return {"eax": mask(0x0F00CA00 + seed), "ebx": mask(0x2B000000 + seed), "ecx": mask(0x3C000000 + seed),
            "edx": mask(0x55000000 + seed), "esi": mask(0x60000000 + seed), "edi": mask(0x12000000 + seed),
            "ebp": mask(0x7FFE0000 + seed)}


def nodes_of(case, mutation=None):
    """The node addresses that list holds, in the order game.exe walks them."""
    if mutation == "head_read_from_the_count_global":
        return []                                              # that neighbour links to no node
    walked = list(case["nodes"])
    if mutation == "next_offset_0x2c":
        walked = walked[:1]                                     # every node's +0x2c word is zero
    if mutation == "chain_walked_from_the_tail":
        walked.reverse()
    return walked


def record(pointer, line, mutation):
    """One free as its hook records it: the pointer and tag in ECX and EDX, then both words."""
    return ("free", mask(pointer), tag_of(mutation), line_of(line, mutation), STACK_WORD)


def frees_of(case, mutation=None):
    """Every record that list's walk leaves, in the order game.exe makes them."""
    records = []
    for node in nodes_of(case, mutation):
        block = case["blocks"][case["nodes"].index(node)]
        if mutation == "block_free_skipped":
            has_block = False
        elif mutation == "block_test_inverted":
            has_block = not block
        else:
            has_block = bool(block)
        if mutation == "order_reversed" and has_block:
            records.append(record(node, NODE_LINE, mutation))
            records.append(record(block, BLOCK_LINE, mutation))
            continue
        if has_block:
            records.append(record(block, BLOCK_LINE, mutation))
        if mutation != "node_free_skipped":
            records.append(record(node, NODE_LINE, mutation))
    if mutation == "last_node_freed_twice" and case["nodes"]:
        records.append(record(case["nodes"][-1], NODE_LINE, mutation))
    return records


def tag_of(mutation):
    """The file string both frees carry."""
    return 0x6CC837 if mutation == "tag_string_wrong" else TAG_TEXT


def line_of(line, mutation):
    """The line that free pushes; each mutant sends one of them somewhere else."""
    if line == BLOCK_LINE and mutation == "first_line_wrong":
        return 0x57C
    if line == NODE_LINE and mutation == "second_line_wrong":
        return 0x580
    return line


def head_after(case, mutation=None):
    """What the head word holds once it returns."""
    return mask(case["head"]) if mutation == "head_not_cleared" else 0


def registers_of(case, mutation=None):
    """The registers it leaves: that free's last pointer and answer, everything else as it came."""
    outgoing = {name: incoming_of(case)[name] for name in REGISTERS}
    walked = nodes_of(case, mutation)
    if not walked:
        return outgoing                                        # an empty list touches none of them
    outgoing["eax"] = 0 if mutation == "answer_not_returned" else FREE_ANSWER
    outgoing["ecx"] = mask(walked[-1])                          # the node its last free took
    outgoing["edx"] = tag_of(mutation)
    if mutation == "esi_left_at_zero":
        outgoing["esi"] = 0                                      # what the walk left before that pop
    if mutation == "edi_clobbered":
        outgoing["edi"] = 0                                      # and the next node it held
    return outgoing


def last_return_word(case, mutation=None):
    """The return address that list's final free leaves, or None when it frees nothing."""
    records = frees_of(case, mutation)
    if not records:
        return None
    return RETURN_NODE_FREE if records[-1][3] == NODE_LINE else RETURN_BLOCK_FREE


def expected_window(case, mutation=None):
    """The window around this call's entry: its pattern and the words that walk leaves there."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    if mutation == "entry_window_unmodelled":
        return bytes(image)
    incoming = incoming_of(case)
    put(image, STACK_DEPTH, dword(emu.RET_MAGIC))                # this call's own return word ...
    put(image, STACK_DEPTH - 4, dword(incoming["esi"]))          # its own saved register ...
    if not nodes_of(case, mutation):
        if mutation == "empty_path_pushes_edi":
            put(image, STACK_DEPTH - 8, dword(incoming["edi"]))   # a save that path never makes
        return bytes(image)                                      # an empty list saves no more
    put(image, STACK_DEPTH - 8, dword(incoming["edi"]))          # ... and that one a list makes
    records = frees_of(case, mutation)
    last = records[-1] if records else None
    put(image, STACK_DEPTH - 0xC, dword(last[4]))                # then its free's two words ...
    put(image, STACK_DEPTH - 0x10, dword(last[3]))               # ... and the address that call left
    put(image, STACK_DEPTH - 0x14, dword(last_return_word(case, mutation)))
    return bytes(image)


MUTATIONS = ("block_free_skipped", "node_free_skipped", "block_test_inverted", "order_reversed",
             "first_line_wrong", "second_line_wrong", "tag_string_wrong", "next_offset_0x2c",
             "head_read_from_the_count_global", "head_not_cleared", "chain_walked_from_the_tail",
             "last_node_freed_twice", "esi_left_at_zero", "edi_clobbered", "answer_not_returned",
             "empty_path_pushes_edi", "entry_window_unmodelled", "esp_off_by_four")


class Rig:
    """One emulator with that free hooked; each case plants its own list and head."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.machine.hook(FREE, self.on_free, 2)

    def on_free(self, machine):
        """The debug free's own record: its pointer and tag in ECX and EDX, then both words."""
        mu = machine.mu
        self.calls.append(("free", mask(mu.reg_read(CONSTANTS["ecx"])), mask(mu.reg_read(CONSTANTS["edx"])),
                           mask(machine.arg(0)), mask(machine.arg(1))))
        return FREE_ANSWER

    def plant(self, case):
        """That chain, the head and the pattern around this call's entry."""
        machine = self.machine
        image = bytearray(pattern(CHAIN_NODES * NODE_STRIDE, mask(case["seed"])))
        for index, node in enumerate(case["nodes"]):
            put(image, node - case["chain"] + ALT_OFFSET, dword(NULL_WORD))
            put(image, node - case["chain"] + NEXT_OFFSET, dword(mask(case["nexts"][index])))
            put(image, node - case["chain"] + BLOCK_OFFSET, dword(mask(case["blocks"][index])))
        machine.mu.mem_write(case["chain"], bytes(image))
        machine.w32(HEAD_GLOBAL, mask(case["head"]))
        machine.w32(COUNT_GLOBAL, mask(case["count_neighbour"]))
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(2 * STACK_DEPTH, mask(case["seed"])))
        self.calls = []

    def run(self, case):
        """Plant the case, call and gather what this function leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        machine.call(FUNC, limit=CALL_LIMIT, regs=incoming_of(case))
        return {"calls": list(self.calls),
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "head": int.from_bytes(mu.mem_read(HEAD_GLOBAL, 4), "little"),
                "chain": bytes(mu.mem_read(case["chain"], CHAIN_NODES * NODE_STRIDE)),
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH)),
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def case_of(seed, length=1, blocks=None):
    """One list: that many nodes at that chain, with a block or not for each of them."""
    chain = emu.HEAP + 0x400000 + (mask(seed) % 64) * (CHAIN_NODES * NODE_STRIDE)
    blocks = [0] * length if blocks is None else list(blocks)
    nodes = [chain + index * NODE_STRIDE for index in range(length)]
    nexts = [mask(nodes[index + 1]) if index + 1 < length else NULL_NODE for index in range(length)]
    return {"seed": mask(seed), "length": length, "chain": chain, "nodes": nodes, "nexts": nexts,
            "blocks": [mask(block) for block in blocks], "head": mask(nodes[0]) if nodes else NULL_NODE,
            "count_neighbour": emu.HEAP + 0x1800000 + (mask(seed) % 64)}


def fixed_cases():
    """Lists of 0 to 4 nodes, their blocks set and unset."""
    return (case_of(1),
            case_of(2, length=0),
            case_of(3, length=1, blocks=(emu.HEAP + 0x900000,)),
            case_of(4, length=1, blocks=(0,)),
            case_of(5, length=2, blocks=(emu.HEAP + 0x910000, 0)),
            case_of(6, length=3, blocks=(0, emu.HEAP + 0x920000, emu.HEAP + 0x930000)),
            case_of(7, length=4, blocks=(emu.HEAP + 0x940000, emu.HEAP + 0x950000,
                                         emu.HEAP + 0x960000, emu.HEAP + 0x970000)))


def random_case(rng):
    """Any list up to that many nodes and any of them with a block."""
    length = rng.randrange(0, CHAIN_NODES + 1)
    return case_of(rng.getrandbits(24), length=length,
                   blocks=[rng.choice((0, emu.HEAP + 0x980000 + rng.randrange(16) * 0x100))
                           for _ in range(length)])


def describe_case(case):
    """One line naming the case's own inputs."""
    blocks = sum(1 for block in case["blocks"] if block)
    return f"nodes={case['length']} with_blocks={blocks}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        wanted = frees_of(case, mutation)
        where = f"case {number} FUN_{FUNC:08x} {describe_case(case)}"
        if got["calls"] != wanted:
            return f"{where} frees: got={got['calls'][:4]} want={wanted[:4]}"
        for name, expected_word in registers_of(case, mutation).items():
            if got["registers"][name] != expected_word:
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        planted = bytearray(pattern(CHAIN_NODES * NODE_STRIDE, mask(case["seed"])))
        for index, node in enumerate(case["nodes"]):
            put(planted, node - case["chain"] + ALT_OFFSET, dword(NULL_WORD))
            put(planted, node - case["chain"] + NEXT_OFFSET, dword(mask(case["nexts"][index])))
            put(planted, node - case["chain"] + BLOCK_OFFSET, dword(mask(case["blocks"][index])))
        if got["chain"] != bytes(planted):
            return f"{where} the nodes changed under the walk"
        if got["head"] != head_after(case, mutation):
            return f"{where} head: got={got['head']:#x} want={head_after(case, mutation):#x}"
        expected_image = expected_window(case, mutation)
        if got["window"] != expected_image:
            found = got["window"]
            position = next((offset for offset in range(len(expected_image))
                             if found[offset] != expected_image[offset]), -1)
            return (f"{where} window: byte {position:#x}: got={found[position]:#02x} "
                    f"want={expected_image[position]:#02x}")
        wanted_esp = ENTRY_ESP + 8 if mutation == "esp_off_by_four" else ESP_AFTER_RET
        if got["esp"] != wanted_esp:
            return f"{where} esp: got={got['esp']:#x} want={wanted_esp:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    arguments = parser.parse_args()
    if arguments.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = arguments.exe
    if exe is None:
        environment = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(environment) if environment else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    difference = check(rig, arguments.seed, arguments.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    fixed = len(fixed_cases())
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} light_list_free "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()