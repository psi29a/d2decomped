# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049d410 (the speech record free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python speech_record_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049d410

FUN_0049d410 frees one talk-box speech record, the argument on the stack
(`ret 4`; state-memory.md lists it among the list-and-free plumbing d2d's own C++
containers replace). With a null record it does nothing at all. Otherwise it loads
the record's first dword into EAX and calls FUN_0049d370 on it (the node-list free,
a thiscall on EAX), then frees the record itself through FUN_0040b3c0 with ECX the
record, EDX 0x6da13c and the two stack arguments 0x68e then 0 - npc-talk.md: "FUN_0049d370
(EAX = its first dword), FUN_0040b3c0 of it (line 0x68e)". The callers (FUN_004a0770
and FUN_004a08c0) clear the global themselves; ui_state.py only hooks this function
as a callee of the talk-box steps, so no shipped oracle runs its body.

The harness plants each record on the emulator heap with junk around the two words,
runs the real function with both callees hooked (logging EAX / ECX / EDX and the two
stack arguments in order) and checks: the ordered call log with every argument, the
record's bytes untouched afterwards, ESI restored to its incoming sentinel, the stack
back where it started, and the answer the real block free leaves in EAX (1 on the
frees, 0 for the null record, from the hooks' own return values).

Mutants, each on the model side only: a null record freed anyway; the list head read
from record +4; the two frees swapped; the block free's line tag off by one; its
second argument expected as 1; EDX's file tag expected dropped; ESI expected to end
zero. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x49D410
NODE_FREE_G = 0x49D370            # thiscall on EAX: frees the record's node list
BLOCK_FREE_G = 0x40B3C0           # pool free by line tag (0x409ab0 inside)

RECORD_SIZE = 0x20                # planted junk block; only +0 and +4 are read
FILE_TAG = 0x6DA13C               # the EDX constant both frees pass
LINE_TAG = 0x68E                  # npc-talk.md: the speech record's line
M32 = 0xFFFFFFFF


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """The machine, the hooks and the per-case log."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []                       # ordered callee entries with every argument
        machine.hook(NODE_FREE_G, self.node_free, 0)
        machine.hook(BLOCK_FREE_G, self.block_free, 2)

    def node_free(self, machine):
        value = machine.mu.reg_read(UC_X86_REG_EAX) & M32
        self.log.append(("node", value))
        return 0

    def block_free(self, machine):
        entry = ("block",
                 machine.mu.reg_read(UC_X86_REG_ECX) & M32,
                 machine.mu.reg_read(UC_X86_REG_EDX) & M32,
                 machine.arg(0) & M32,
                 machine.arg(1) & M32)
        self.log.append(entry)
        return 1                            # the real block free answers 1


def plant_record(machine, head, decoy, junk):
    """A junk-filled record block with the two read words placed; returns its address."""
    record = machine.alloc(RECORD_SIZE)
    blob = bytearray()
    for index in range(RECORD_SIZE // 4):
        blob += ((junk ^ (index * 0x1F1F1F1F)) & M32).to_bytes(4, "little")
    blob[0:4] = head.to_bytes(4, "little")
    blob[4:8] = decoy.to_bytes(4, "little")
    machine.mu.mem_write(record, bytes(blob))
    return record, bytes(blob)


def expected_log(case, claim):
    """The ordered callee entries the model expects; `claim` bends them."""
    head, decoy, record = case["head"], case["decoy"], case["record"]
    if record is None:
        return [("node", 0), ("block", 0, FILE_TAG, LINE_TAG, 0)] if claim == "null_freed_anyway" else []
    node_argument = head
    if claim == "head_from_plus_four":
        node_argument = decoy
    block_entry = ("block", record, 0 if claim == "file_tag_dropped" else FILE_TAG,
                   LINE_TAG + 1 if claim == "line_tag_wrong" else LINE_TAG,
                   1 if claim == "second_arg_one" else 0)
    node_entry = ("node", node_argument & M32)
    if claim == "swap_call_order":
        return [block_entry, node_entry]
    return [node_entry, block_entry]


def verify(rig, case, claim=None):
    record, image = case["record"], case["image"]
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    if record is None:
        null_pointer = 0
    else:
        null_pointer = record
    machine.call(FUNC, null_pointer, limit=50_000, regs={"ESI": case["sentinel"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    want_esi = 0 if claim == "esi_not_restored" else case["sentinel"]
    if (machine.mu.reg_read(UC_X86_REG_ESI) & M32) != (want_esi & M32):
        problems.append(f"ESI {s32(machine.mu.reg_read(UC_X86_REG_ESI)):#x}, want {s32(want_esi):#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    want_return = 0 if record is None else 1
    got_return = machine.mu.reg_read(UC_X86_REG_EAX) & M32
    if got_return != want_return:
        problems.append(f"EAX {got_return:#x}, want {want_return:#x}")
    want = expected_log(case, claim)
    if rig.log != want:
        def show(entry):
            return " ".join(v if isinstance(v, str) else f"{v:#x}" for v in entry)
        for index, (got, expect) in enumerate(zip(rig.log, want)):
            if got != expect:
                problems.append(f"call {index}: {show(got)}, want {show(expect)}")
                break
        else:
            problems.append(f"{len(rig.log)} calls, want {len(want)}")
    if record is not None:
        after = bytes(machine.mu.mem_read(record, RECORD_SIZE))
        if after != image:
            problems.append("the record's bytes changed")
    return problems


def fixed_cases(machine):
    def case(head, decoy, junk, sentinel=0xC0FFEE01, null=False):
        if null:
            return {"head": head, "decoy": decoy, "junk": junk, "record": None, "image": b"", "sentinel": sentinel}
        record, image = plant_record(machine, head, decoy, junk)
        return {"head": head, "decoy": decoy, "junk": junk, "record": record, "image": image, "sentinel": sentinel}

    return [
        case(0x11111111, 0x22222222, 0xA5A50000, null=True),                # the null record: nothing runs
        case(0x49D370, 0xDEADBEEF, 0x5BF03691, sentinel=0xABCD1234),        # head equals a code address
        case(0, 0x77777777, 0x00000000, sentinel=1),                        # null list head, low sentinel
        case(M32, M32, 0xFFFFFFFF, sentinel=M32 & 0x7FFFFFFF | 0x80000000), # all-ones words
        case(0x68E, 0x6DA13C, 0x12345678, sentinel=0),                      # tags planted as data; zero sentinel
    ]


def random_cases(machine, rng, count):
    cases = []
    for _ in range(count):
        head = rng.choice((0, M32, 0x68E, 0x6DA13C, rng.randrange(0x400000, 0x6CC000), rng.randrange(M32 + 1)))
        decoy = rng.randrange(M32 + 1)
        junk = rng.randrange(M32 + 1)
        sentinel = (rng.randrange(M32 + 1) | 1)          # never zero: the ESI mutant must see a difference
        if rng.random() < 0.25:
            cases.append(case_dict(machine, head, decoy, junk, sentinel, null=True))
        else:
            cases.append(case_dict(machine, head, decoy, junk, sentinel, null=False))
    return cases


def case_dict(machine, head, decoy, junk, sentinel, null):
    if null:
        return {"head": head, "decoy": decoy, "junk": junk, "record": None, "image": b"", "sentinel": sentinel}
    record, image = plant_record(machine, head, decoy, junk)
    return {"head": head, "decoy": decoy, "junk": junk, "record": record, "image": image, "sentinel": sentinel}


CLAIMS = ("null_freed_anyway", "head_from_plus_four", "swap_call_order", "line_tag_wrong",
          "second_arg_one", "file_tag_dropped", "esi_not_restored")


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
    fixed = fixed_cases(machine)
    cases = fixed + random_cases(machine, rng, args.count - len(fixed))
    for number, case in enumerate(cases):
        problems = verify(rig, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} speech_record_free")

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