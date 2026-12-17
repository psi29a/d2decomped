# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00516a10 (sound_node_chain_free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sound_node_chain_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00516a10

FUN_00516a10 takes ECX as the address of a word holding a node-chain head (the
D2SoundUtil.cpp string at 0x6deb68 marks the area, and both callers pass an
address: sound_slot_free passes &slot+0x28 for its embedded list —
ui-module-frontier.md names it there — and FUN_004ba020 passes a stack local).
A zero head word returns without calls. Otherwise each round frees the chain's
current head through FUN_0040b3c0 (the debug free: ECX the node, EDX the file
string, stack words line 0xf1 then 0) and splices it out by storing its +4 over
the head word; the head matches the round's value test on the first compare,
so the chain drains in order until the head word reaches 0. ESI and EDI are
pushed and restored, plain RET. The oracle scripts chains of up to three
nodes in a fake arena, hooks the debug free, and checks the free log with its
node, file, line and extra words, the cleared head word, the post-call ESP and
the incoming ESI/EDI sentinels; six planted defects — one node only, reversed
order, the tail node unfreed, swapped stack words, a wrong file pointer and a
junk free for an empty chain — each diverge on a fixed case. Checks game.exe
only; d2d has no counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x516A10
DEBUG_FREE = 0x40B3C0           # ECX node, EDX file string, stack line then 0
FILE_STRING = 0x6DEB68          # reads ".\Src\D2SoundUtil.cpp"
OTHER_FILE = 0x6DB9A4           # a different source string, for the planted defect
LINE_WORD = 0xF1                # the free's first stack word (line 241)
EXTRA_WORD = 0                  # its second stack word
MASK32 = 0xFFFFFFFF
NODE_SIZE = 8                   # {key@0, next@4} — +4 is the link
JUNK_NODE = 0x5A5AF00D          # what an empty-chain defect would free
ESI_IN, EDI_IN = 0xF1F2F3F4, 0xFEEDFACE

MUTATIONS = ("one_node_only", "free_order_reversed", "tail_not_freed",
             "stack_words_swapped", "file_pointer_wrong", "empty_chain_frees_junk")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_cases():
    """Chains of zero to three nodes; the last case gives the keys pointer values."""
    return [
        {"nodes": 2, "junk_keys": False},
        {"nodes": 1, "junk_keys": False},
        {"nodes": 0, "junk_keys": False},
        {"nodes": 3, "junk_keys": False},
        {"nodes": 2, "junk_keys": True},
    ]


def random_case(rnd):
    """A chain of random length with sometimes pointer-valued keys."""
    return {"nodes": rnd.randrange(4), "junk_keys": rnd.random() < 0.5}


def model(nodes):
    """The free-log entries the code should produce for one scripted chain."""
    log = []
    for node in nodes:
        line, extra = ((EXTRA_WORD, LINE_WORD) if mutation == "stack_words_swapped"
                       else (LINE_WORD, EXTRA_WORD))
        file_string = OTHER_FILE if mutation == "file_pointer_wrong" else FILE_STRING
        log.append(("free", node, file_string, line, extra))
        if mutation == "one_node_only":
            break
    if mutation == "tail_not_freed" and log:
        del log[-1]
    if mutation == "free_order_reversed":
        log.reverse()
    return log


def empty_model():
    """What the model predicts for a chain with no nodes."""
    if mutation != "empty_chain_frees_junk":
        return []
    return [("free", JUNK_NODE, FILE_STRING, LINE_WORD, EXTRA_WORD)]


def check_one(machine, state, case):
    """Script one chain, run the function and compare with the model."""
    nodes = [state["arena"] + i * NODE_SIZE for i in range(case["nodes"])]
    for index, node in enumerate(nodes[:-1]):
        machine.w32(node, 0x1000 + index * 0x40 if case["junk_keys"] else index)
        machine.w32(node + 4, nodes[index + 1])
    if nodes:
        machine.w32(nodes[-1], 0x1000 + (len(nodes) - 1) * 0x40 if case["junk_keys"] else len(nodes) - 1)
        machine.w32(nodes[-1] + 4, 0)
    machine.w32(state["head"], nodes[0] if nodes else 0)
    state["log"].clear()
    machine.call(FUNC, ecx=state["head"], limit=2000,
                 regs={"esi": ESI_IN, "edi": EDI_IN})
    expect = model(nodes) if nodes else empty_model()
    if state["log"] != expect:
        raise CaseFailure(f"case {case!r}: free log {state['log']}, model {expect}")
    final_head = machine.r32(state["head"]) & MASK32
    if final_head:
        raise CaseFailure(f"case {case!r}: head word left at {final_head:#x}, expected 0")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"case {case!r}: post-call ESP {esp:#x}")
    for register, sentinel in ((UC_X86_REG_ESI, ESI_IN), (UC_X86_REG_EDI, EDI_IN)):
        actual = machine.mu.reg_read(register)
        if actual != sentinel:
            raise CaseFailure(f"case {case!r}: callee-saved register left at {actual:#x}")


def check(machine, count):
    """Run the fixed cases and random padding up to count; returns the case count."""
    state = {"log": [], "head": machine.alloc(8), "arena": machine.alloc(NODE_SIZE * 3)}

    def free(_emu):
        """The debug free: log node, file, line and extra words; returns 0."""
        state["log"].append(("free", _emu.mu.reg_read(UC_X86_REG_ECX) & MASK32,
                             _emu.mu.reg_read(UC_X86_REG_EDX) & MASK32,
                             _emu.arg(0), _emu.arg(1)))
        return 0

    machine.hook(DEBUG_FREE, free, 2)
    rnd = random.Random(20261217)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rnd))
    for entry in cases:
        check_one(machine, state, entry)
    return len(cases)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_cases()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_00516a10 sound_node_chain_free")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()