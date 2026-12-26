# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049d490 (the screen-message node free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python screen_message_node_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049d490

FUN_0049d490 frees one UI/text.cpp message node and its wrapped lines. The
node arrives in EDI from the caller (screen_message_add FUN_0049e5c0 drops the
oldest node when the queue exceeds two, chat_line_add FUN_0049e3a0 and
FUN_0049dbc0 call it too); there are no stack arguments and a plain RET. It
frees each non-zero dword at +0 through +0x14 (up to six line strings) through
the debug free FUN_0040b3c0 with the tag 0x6da13c ".\\UI\\text.cpp" in EDX and
the stack words 0x6b3 and 0, then the node itself with the same tag and the
words 0x6b6 and 0. ESI is saved across the walk; a node whose six slots are
all zero only frees the node. ui_client_helpers.py hooks it as a callee of its
client-function checks and ui_text_frontier.py runs screen_message_add but
never past one queued node, so no shipped oracle executes this body: this
harness does, planting nodes with planted line strings, running the real
function with the free hooked and logged, and checking the ordered log, ESI
restored to its incoming sentinel, the stack back where it started and the
node bytes untouched.

Mutants, each on the model side only: the first line expected skipped; the
last line expected kept out; zero slots expected freed anyway; the node's free
line expected 0x6b6 for the strings too; the node expected not freed; the tag
expected ".\\UI\\Party.cpp" (0x6da04c); ESI expected clobbered. Each must fail
some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x49D490
FREE_G = 0x40B3C0                   # debug free (ECX block, EDX file tag, ret 8)

NODE_SIZE = 0x26                    # the message node (ui-text-frontier.md:8)
LINE_TAG = 0x6DA13C                 # ".\UI\text.cpp"
LINE_WORD = 0x6B3                   # stack word of a line free
NODE_WORD = 0x6B6                   # stack word of the node free
PARTY_TAG = 0x6DA04C                # ".\UI\Party.cpp", for the wrong-tag mutant
M32 = 0xFFFFFFFF


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """The machine and the log of ordered free calls."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        machine.hook(FREE_G, self.free_, 2)

    def free_(self, machine):
        entry = ("free",
                 machine.mu.reg_read(emu.UC_X86_REG_ECX) & M32,
                 machine.mu.reg_read(emu.UC_X86_REG_EDX) & M32,
                 machine.arg(0) & M32,
                 machine.arg(1) & M32)
        self.log.append(entry)
        return 0


def plant(machine, case):
    """A junk-filled node with the case's line words and one block per non-zero line."""
    node = machine.alloc(NODE_SIZE + 0x10)
    junk = bytearray()
    for index in range((NODE_SIZE + 0x10) // 4):
        value = (case["junk"] ^ (index * 0x9E3779B1)) & M32
        junk += value.to_bytes(4, "little")
    machine.mu.mem_write(node, bytes(junk))
    strings = []
    for index in range(6):
        word = case["words"][index]
        if word:
            block = machine.alloc(0x10)
            machine.mu.mem_write(block, bytes([0xC3]) * 0x10)
            strings.append(block)
            machine.w32(node + index * 4, block)
        else:
            strings.append(0)
            machine.w32(node + index * 4, 0)                 # a real unused line slot holds zero
    return node, machine.read(node, NODE_SIZE), strings


def expected_log(case, node, strings, claim):
    entries = []
    for index in range(6):
        word = case["words"][index]
        if not word and claim != "zero_slots_freed":
            continue
        if (index == 0 and claim == "first_line_skipped") or (index == 5 and claim == "last_line_kept_out"):
            continue
        line = LINE_WORD if claim != "strings_at_node_line" else NODE_WORD
        tag = PARTY_TAG if claim == "tag_from_party" else LINE_TAG
        entries.append(("free", strings[index], tag, line, 0))
    if claim != "node_not_freed":
        tag = PARTY_TAG if claim == "tag_from_party" else LINE_TAG
        entries.append(("free", node, tag, NODE_WORD, 0))
    return entries


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    node, blob, strings = plant(machine, case)
    machine.call(FUNC, limit=50_000, regs={"EDI": node, "ESI": case["esi"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    want_esi = 0 if claim == "esi_clobbered" else case["esi"]
    got_esi = machine.mu.reg_read(emu.UC_X86_REG_ESI) & M32
    if got_esi != (want_esi & M32):
        problems.append(f"ESI {s32(got_esi):#x}, want {s32(want_esi):#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    want_log = expected_log(case, node, strings, claim)
    if rig.log != want_log:
        for index, (got_entry, expect) in enumerate(zip(rig.log, want_log)):
            if got_entry != expect:
                rendered = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in got_entry)
                wanted = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in expect)
                problems.append(f"call {index}: {rendered}, want {wanted}")
                break
        else:
            problems.append(f"{len(rig.log)} calls, want {len(want_log)}")
    after = bytes(machine.mu.mem_read(node, NODE_SIZE))
    for index in range(NODE_SIZE):
        if after[index] != blob[index]:
            problems.append(f"node byte {index:#x} is {after[index]:#02x}, want {blob[index]:#02x}")
            break
    return problems


def fixed_cases():
    def case(words, junk=0xA5A50000, esi=0xABCD1234):
        assert len(words) == 6
        return {"words": [w & M32 for w in words], "junk": junk, "esi": esi & M32}

    one = 0x30000000
    return [
        case([one + i for i in range(6)]),                     # six lines: six frees then the node
        case([one + 1, 0, one + 2, 0, one + 3, 0]),             # alternating holes: only three line frees
        case([0] * 6),                                          # all zero: only the node is freed
        case([one + 5] + [0] * 5),                              # a single first line
        case([0, one + 1, one + 2, one + 3, one + 4, 0], esi=0, junk=0),   # zeroed registers and junk
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        words = [rng.choice((0, 0, (rng.randrange(0x21000000, 0x40000000) | 1))) for _ in range(6)]
        cases.append({
            "words": words,
            "junk": rng.randrange(M32 + 1),
            "esi": (rng.randrange(M32 + 1) | 1),
        })
    return cases


CLAIMS = ("first_line_skipped", "last_line_kept_out", "zero_slots_freed",
          "strings_at_node_line", "node_not_freed", "tag_from_party", "esi_clobbered")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))
    for number, case in enumerate(cases):
        problems = verify(rig, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} screen_message_node_free")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, case in enumerate(cases):
                problems = verify(rig, case, claim)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()