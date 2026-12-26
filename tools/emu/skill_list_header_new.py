# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006438b0 (the new unit +0xa8 block) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_list_header_new.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006438b0

FUN_006438b0 is stdcall (ret 4) with one word. It takes the unit's +0xa8 block
from the pool named by that word: FUN_0040b430 with ECX = the word, EDX = 0x18,
and the stack tag ".\\SKILLS\\Skills.cpp" (0x6dab88), line 0x37f and flag 0; it
stores the word at +0 of the block, zeroes +4 through +0x14 and answers the
block. Every caller passes 0 and stores the answer at [unit+0xa8] (the unit's
skill list head in skills.md "Skill list"; client-monster-init.md:23 and
unit-player-trace.md:27 call it a path record). The unit-init callers, the stat
init FUN_00573cb0 and boss_level.py / valkyrie_seed_order.py /
client_monster_init.py all hook it as a callee; no shipped oracle executes this
body, so this harness does: it calls the real function with the pool allocator
hooked and logged, and checks the ordered alloc entry (pool, size, tag string,
line, flag), the returned block against the planted image, ESI restored to its
incoming sentinel and the stack back where it started.

Mutants, each on the model side only: the word expected not stored; the word
expected stored at +4 instead of +0; the last dword expected left unzeroed; the
size expected 0x1c; the line expected 0x380; the tag expected ".\\UI\\Party.cpp"
(0x6da04c); ESI expected clobbered. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x6438B0
ALLOC_G = 0x40B430                  # pool allocate (ECX pool, EDX size, stack: tag, line, flag)

BLOCK_SIZE = 0x18                   # six dwords: +0 the word, +4..+0x14 zeroed
LINE = 0x37F                        # Skills.cpp source line of the allocation
GARBAGE = 0xA5                      # what the hooked allocator fills the block with
PARTY_TAG = 0x6DA04C                # ".\UI\Party.cpp", for the wrong-tag mutant
M32 = 0xFFFFFFFF


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """The machine and the log of ordered pool calls."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        machine.hook(ALLOC_G, self.alloc_, 3)

    def alloc_(self, machine):
        entry = ("alloc",
                 machine.mu.reg_read(emu.UC_X86_REG_ECX) & M32,
                 machine.mu.reg_read(emu.UC_X86_REG_EDX) & M32,
                 machine.cstr(machine.arg(0)),
                 machine.arg(1) & M32,
                 machine.arg(2) & M32)
        self.log.append(entry)
        block = machine.alloc(BLOCK_SIZE, zero=False)
        machine.mu.mem_write(block, bytes([GARBAGE]) * BLOCK_SIZE)
        return block


def expected_log(case, claim):
    pool = 0 if claim == "pool_dropped" else case["word"]
    size = 0x1C if claim == "size_one_short" else BLOCK_SIZE
    tag = ".\\UI\\Party.cpp" if claim == "tag_from_party" else ".\\SKILLS\\Skills.cpp"
    line = 0x380 if claim == "line_off_by_one" else LINE
    return [("alloc", pool & M32, size, tag, line, 0)]


def expected_image(case, claim):
    image = bytearray(BLOCK_SIZE)                      # the function zeroes +4..+0x14
    if claim == "word_at_plus_4":
        image[4:8] = case["word"].to_bytes(4, "little")
    elif claim != "word_not_stored":
        image[0:4] = case["word"].to_bytes(4, "little")
    if claim == "last_dword_kept":
        image[0x14:] = bytes([GARBAGE]) * 4
    return bytes(image)


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    block = machine.call(FUNC, case["word"], limit=50_000, regs={"ESI": case["esi"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    if not emu.HEAP <= block < emu.HEAP + emu.HEAP_SIZE:
        problems.append(f"answer {s32(block):#x}, want a heap block address")
    want_esi = 0 if claim == "esi_clobbered" else case["esi"]
    got_esi = machine.mu.reg_read(emu.UC_X86_REG_ESI) & M32
    if got_esi != (want_esi & M32):
        problems.append(f"ESI {s32(got_esi):#x}, want {s32(want_esi):#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    want_log = expected_log(case, claim)
    if rig.log != want_log:
        rendered = " ".join(str(v) if isinstance(v, str) else f"{v:#x}" for v in (rig.log[0] if rig.log else ()))
        wanted = " ".join(str(v) if isinstance(v, str) else f"{v:#x}" for v in want_log[0])
        problems.append(f"alloc: {rendered}, want {wanted}")
    after = bytes(machine.mu.mem_read(block, BLOCK_SIZE))
    want_image = expected_image(case, claim)
    for index in range(BLOCK_SIZE):
        if after[index] != want_image[index]:
            problems.append(f"block byte {index:#x} is {after[index]:#02x}, want {want_image[index]:#02x}")
            break
    return problems


def fixed_cases():
    def case(word, esi=0xABCD1234):
        return {"word": word & M32, "esi": esi & M32}

    return [
        case(0),                                                 # what every shipped caller passes
        case(0x4D000000, esi=0),                                 # a nonzero pool word, zeroed ESI
        case(M32, esi=M32),                                      # all-ones words and sentinel
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        cases.append({
            "word": rng.choice((0, 0, rng.randrange(M32 + 1) | 1)),
            "esi": rng.randrange(M32 + 1),
        })
    return cases


CLAIMS = ("word_not_stored", "word_at_plus_4", "last_dword_kept", "size_one_short",
          "line_off_by_one", "tag_from_party", "esi_clobbered")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} skill_list_header_new")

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