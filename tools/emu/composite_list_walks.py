# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004F9870 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python composite_list_walks.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004f9870

`FUN_004F9870` (0x4f9870..0x4f98dc, 109 bytes) walks the composite list three
times, once per draw pass.  It takes no argument and ends in `POP ESI` / `RET`:

    004f9870  PUSH ESI
    004f9871  CALL 0x00505150                ; composite_list_head
    004f9876  MOV ESI,EAX
    004f9878  TEST ESI,ESI
    004f987a  JZ 0x004f9893                  ; an empty list skips the pass
    004f9880  MOV ECX,ESI                    ; the loop top, ECX the composite
    004f9882  CALL 0x00503a50                ; composite_shadow_draw
    004f9887  PUSH ESI
    004f9888  CALL 0x00505160                ; composite_next
    004f988d  MOV ESI,EAX
    004f988f  TEST ESI,ESI
    004f9891  JNZ 0x004f9880
    004f9893  CALL 0x00505150                ; the second pass
    004f9898  MOV ESI,EAX
    004f989a  TEST ESI,ESI
    004f989c  JZ 0x004f98b6
    004f98a0  MOV ECX,ESI
    004f98a5  CALL 0x00503ba0                ; composite_draw
    004f98aa  PUSH ESI
    004f98ab  CALL 0x00505160
    004f98b0  MOV ESI,EAX
    004f98b2  TEST ESI,ESI
    004f98b4  JNZ 0x004f98a0
    004f98b6  CALL 0x00505150                ; the third pass
    004f98bb  MOV ESI,EAX
    004f98bd  TEST ESI,ESI
    004f98bf  JZ 0x004f98db
    004f98c1  MOV ECX,ESI
    004f98c3  CALL 0x00505810                ; composite_name_draw
    004f98c8  MOV ECX,ESI
    004f98ca  CALL 0x00505a80                ; composite_hover_draw
    004f98cf  PUSH ESI
    004f98d0  CALL 0x00505160
    004f98d5  MOV ESI,EAX
    004f98d7  TEST ESI,ESI
    004f98d9  JNZ 0x004f98c1
    004f98db  POP ESI
    004f98dc  RET

The list head is `DAT_0087e838`, which `composite_list_head` (`FUN_00505150`)
returns and `composite_next` (`FUN_00505160`) steps through with the node's
`+0xc4`; src-frontier.md:139 and :140 name both and record that this function is
their only caller.  The three passes are the shadow draw
(`composite_shadow_draw`, `FUN_00503A50`), the item and emblem draw
(`FUN_00503BA0`) and the name plus hover draw (`composite_name_draw`
`FUN_00505810` then `composite_hover_draw` `FUN_00505A80`), each of which reads
the composite's `+0` flag word against a mask at `0x6ce2xx` and draws or returns
accordingly (src-frontier.md:126, :152, :153).

`XrefsTo 0x4f9870` on 2026-12-22 lists one call site: `FUN_004F98E0`
(`d2win_frame_draw`) at `0x4f9a0d`, after the control callbacks whose `+8` has
bit 3 clear and before the alpha rectangle over the whole buffer
(d2win-messages.md "The controls' draws").

## The oracle

The oracle builds a chain of composite nodes in a fixed heap block, writes its
head into `DAT_0087e838`, hooks the four draw callees and the two list helpers,
and calls `FUN_004F9870`.  The model derives the ordered hook log, the final
ESI and the registers from the chain length alone.  Fixed cases cover an empty
list, a single node, two nodes, one node short of the region and the whole
region; random cases re-roll the chain length.

`--mutation-check` plants twelve defects one at a time and requires each of them
to be caught: the second and third passes swapped, the shadow, items, hover or
name draw dropped, the name and hover draws split into two passes, the last node
skipped, one step short of the end, the head read twice or not at all, the
chain's first link cleared, the node stride taken as 0x80 and ESI left at the
last node.  d2d has no counterpart: there is no Battle.net chat screen to draw
composites from.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP, \
    UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP, \
    UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F9870
NAME = "composite_list_walks"
LIST_HEAD = 0x87E838                        # DAT_0087e838, the chain's first node
HEAD_CALL = 0x505150                        # composite_list_head
SHADOW_DRAW = 0x503A50                      # composite_shadow_draw, fastcall
ITEM_DRAW = 0x503BA0                        # the item and emblem draw, fastcall
NAME_DRAW = 0x505810                        # composite_name_draw, fastcall
HOVER_DRAW = 0x505A80                       # composite_hover_draw, fastcall
LIST_NEXT = 0x505160                        # composite_next, one stack word
NEXT_OFF = 0xC4                             # the node's next pointer
NODE_SIZE = 0x100                           # the bytes one node owns
NODES = 0x10                                # the chain a case builds
POISON = 0xA7                               # the fill byte, with no zero in it
LIMIT = 20000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_TOP                          # a plain RET leaves ESP where it entered
CHAIN = emu.HEAP + 0x100000                 # the node chain
JUNK = {"eax": 0x1A1A0000, "ebx": 0x2B2B0000, "ecx": 0x3C3C0000,
        "edx": 0x4D4D0000, "esi": 0x5C5C0000, "edi": 0x6E6E0000,
        "ebp": 0x7E7E0000}
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
KEYS = ("log", "chain", "registers", "esp")


def node_at(index):
    """The address of chain node `index`, or 0 past the end."""
    return CHAIN + index * NODE_SIZE if index < NODES else 0


def chain_image(length, seed):
    """The bytes of the chain region: NODES patterned nodes, the first `length`
    of them linked together and the rest linked to nothing, then a poisoned
    tail."""
    out = bytearray()
    for index in range(NODES):
        body = bytearray(bytes((((i * 7 + seed + index) & 0x7F) | 0x80)
                               for i in range(NODE_SIZE)))
        linked = index + 1 < length
        struct.pack_into("<I", body, NEXT_OFF, node_at(index + 1) if linked else 0)
        out += body
    out += bytes([POISON]) * (NODE_SIZE * 2)
    return bytes(out)


def fixed_cases():
    """(the chain length, a label)."""
    return [
        (0, "an empty list"),
        (1, "a single node"),
        (2, "two nodes"),
        (NODES - 1, "one node short of the region"),
        (NODES, "the whole region"),
    ]


def random_case(rng):
    """(the chain length, a label)."""
    length = rng.choice([0, 1, 2, rng.randrange(NODES + 1),
                         rng.choice([NODES - 1, NODES])])
    return length, f"a chain of {length} nodes"


class Rig:
    """One emulator; every case rewrites the chain and its head and hooks the
    five callees."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.length = 0
        machine = self.machine
        machine.hook(HEAD_CALL, self.on_head, 0)
        machine.hook(LIST_NEXT, self.on_next, 1)
        machine.hook(SHADOW_DRAW, self.on_draw("shadow"), 0)
        machine.hook(ITEM_DRAW, self.on_draw("items"), 0)
        machine.hook(NAME_DRAW, self.on_draw("name"), 0)
        machine.hook(HOVER_DRAW, self.on_draw("hover"), 0)

    def on_head(self, machine):
        """composite_list_head hands back the head the case wrote."""
        self.log.append(("head", ()))
        return self.head

    def on_next(self, machine):
        """composite_next: the node's +0xc4, the callee popping the word."""
        node = machine.arg(0)
        self.log.append(("next", (node,)))
        return machine.r32(node + NEXT_OFF) if node else 0

    def on_draw(self, label):
        """A draw callee: ECX the composite, no stack word."""
        def handler(machine):
            self.log.append((label, (machine.mu.reg_read(UC_X86_REG_ECX),)))
            return 0
        return handler

    def run(self, length):
        machine = self.machine
        self.length = length
        self.log = []
        self.head = node_at(0) if length else 0
        machine.mu.mem_write(CHAIN, chain_image(length, length + 1))
        machine.w32(LIST_HEAD, self.head)
        machine.call(FUNC, limit=LIMIT)
        return {
            "log": tuple(self.log),
            "chain": machine.read(CHAIN, NODE_SIZE * (NODES + 2)),
            "registers": {name: machine.mu.reg_read(REGISTER[name])
                          for name in REGISTERS},
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


def model(length, mutation=None):
    """What FUN_004F9870 should do, from its disassembly.  The expectation is
    built from the chain length alone."""
    passes = ((("shadow", SHADOW_DRAW),),
              (("items", ITEM_DRAW),),
              (("name", NAME_DRAW), ("hover", HOVER_DRAW)))
    if mutation == "passes_swapped":
        passes = (passes[0], passes[2], passes[1])
    elif mutation == "shadow_pass_dropped":
        passes = passes[1:]
    elif mutation == "items_pass_dropped":
        passes = (passes[0], passes[2])
    elif mutation == "name_hover_split":
        passes = (passes[0], passes[1], (("name", NAME_DRAW),), (("hover", HOVER_DRAW),))
    elif mutation == "hover_dropped":
        passes = (passes[0], passes[1], (("name", NAME_DRAW),))
    if mutation == "head_skipped":
        passes = ()

    log = []
    for group in passes:
        log.append(("head", ()))
        if not length:
            continue
        for index in range(length):
            node = node_at(index)
            for label, _addr in group:
                if mutation == "last_node_skipped" and index == length - 1:
                    continue
                log.append((label, (node,)))
            stop = length - 1 if mutation == "one_step_short" else length
            if index < stop:
                log.append(("next", (node,)))
    if mutation == "head_taken_twice":
        log.insert(1, ("head", ()))

    chain = bytearray(chain_image(length, length + 1))
    if mutation == "node_size_wrong":
        for index in range(NODES):
            struct.pack_into("<I", chain, index * 0x80 + NEXT_OFF,
                             CHAIN + (index + 1) * 0x80 if index + 1 < length else 0)
    elif mutation == "chain_written":
        struct.pack_into("<I", chain, NEXT_OFF, 0)


    registers = {name: 0 for name in REGISTERS}
    if length:
        registers.update({"ecx": node_at(length - 1), "edx": 0xFFFFFFFF})
    if mutation == "esi_left_at_the_last_node":
        registers["esi"] = node_at(length - 1)
    return {"log": tuple(log), "registers": registers, "chain": bytes(chain),
            "esp": ENTRY_ESP}


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, dict):
        for name in want:
            if got[name] != want[name]:
                return f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}"
        return "the registers differ but no field does"
    if isinstance(got, (tuple, list)):
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"record {index}: got={left!r} want={right!r}"
        return "the records agree"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return (f"first difference at +0x{index:x}: got={left} "
                        f"want={right} (length {len(got)}/{len(want)})")
        return "the bytes agree"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, (length, label) in enumerate(cases):
        got = rig.run(length)
        want = model(length, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} ({label}) FUN_{FUNC:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} ({label}) FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


MUTATIONS = (
    "passes_swapped", "shadow_pass_dropped", "items_pass_dropped",
    "name_hover_split", "hover_dropped", "last_node_skipped",
    "one_step_short", "head_taken_twice", "head_skipped",
    "chain_written", "esi_left_at_the_last_node", "node_size_wrong",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"  caught: {mutation}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} ({NAME})")


if __name__ == "__main__":
    main()