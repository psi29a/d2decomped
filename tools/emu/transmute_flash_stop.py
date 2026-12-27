# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0048a600 (the transmute flash stop) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python transmute_flash_stop.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0048a600

FUN_0048a600 stops the Horadric-staff flash the Cube's draw runs (menu.md:
"`FUN_0048a600` and the close `FUN_0048a050` stop it"; the sibling start is
transmute_flash_start, FUN_0048a540). It loads [0x7bcc1c], the loaded cel's pointer,
into ECX; when it is null nothing is freed, otherwise it calls FUN_00478a00 on it
(thiscall, no stack args) and clears the pointer. Then it zeroes 0x7bcc10 (the flash
flag), 0x7bcc14 (the frame counter) and 0x7bcc18 (the tick count) through ESI = 0,
restoring ESI at the end (plain `ret`, no argument). Its only caller is the panel
init FUN_00453d90; ui_state.py hooks it as a callee there (:36, :252), so no shipped
oracle runs its body.

The harness plants the four globals with junk around them and runs the real function
with the cel free hooked (logging ECX), then checks: the call log, the whole 16-byte
global block against the planted image with the four words cleared, ESI restored to
its incoming sentinel, and the stack back where it started.

Mutants, each on the model side only: a null pointer freed anyway; the free expected
with ECX zero instead of the planted pointer; the pointer kept after the call; the
frame counter kept; the tick count kept; ESI expected to end zero. Each must fail
some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x48A600
CEL_FREE_G = 0x478A00             # thiscall on ECX: frees the loaded cel (hooked)

FLASH_BASE = 0x7BCC10             # 0x7bcc10 flag, +4 frame, +8 tick, +0xc the cel pointer
BLOCK_SIZE = 0x10
M32 = 0xFFFFFFFF


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """The machine, the hook and the per-case log."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []                       # ordered ("free", ECX) entries
        machine.hook(CEL_FREE_G, self.cel_free, 0)

    def cel_free(self, machine):
        value = machine.mu.reg_read(UC_X86_REG_ECX) & M32
        self.log.append(("free", value))
        return 0


def plant(machine, case):
    """Junk around the four globals, then the case's pointer; returns the planted image."""
    image = bytearray()
    for index in range(BLOCK_SIZE // 4):
        word = (case["junk"] ^ (index * 0x1F1F1F1F) ^ case["pointer"]) & M32
        image += word.to_bytes(4, "little")
    image[0xC:0x10] = (case["pointer"] & M32).to_bytes(4, "little")
    machine.mu.mem_write(FLASH_BASE, bytes(image))
    return bytes(image)


def expected_image(case, claim):
    """The block after the run: every word zeroed; `claim` keeps one of them."""
    image = bytearray(BLOCK_SIZE)           # ESI = 0 stores: all four globals become 0
    if claim == "pointer_kept" and case["pointer"] != 0:
        image[0xC:0x10] = (case["pointer"] & M32).to_bytes(4, "little")
    elif claim == "frame_kept":
        word = (case["junk"] ^ (1 * 0x1F1F1F1F) ^ case["pointer"]) & M32
        image[4:8] = word.to_bytes(4, "little")
    elif claim == "tick_kept":
        word = (case["junk"] ^ (2 * 0x1F1F1F1F) ^ case["pointer"]) & M32
        image[8:0xC] = word.to_bytes(4, "little")
    return bytes(image)


def expected_log(case, claim):
    pointer = case["pointer"]
    if pointer != 0:
        argument = 0 if claim == "free_arg_zero" else pointer & M32
        return [("free", argument)]
    return [("free", 0)] if claim == "null_freed_anyway" else []


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    plant(machine, case)
    machine.call(FUNC, limit=50_000, regs={"ESI": case["sentinel"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    want_esi = 0 if claim == "esi_not_restored" else case["sentinel"]
    if (machine.mu.reg_read(UC_X86_REG_ESI) & M32) != (want_esi & M32):
        problems.append(f"ESI {s32(machine.mu.reg_read(UC_X86_REG_ESI)):#x}, want {s32(want_esi):#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    want = expected_log(case, claim)
    if rig.log != want:
        for index, (got, expect) in enumerate(zip(rig.log, want)):
            if got != expect:
                problems.append(f"call {index}: {got[0]}({got[1]:#x}), want {expect[0]}({expect[1]:#x})")
                break
        else:
            problems.append(f"{len(rig.log)} calls, want {len(want)}")
    after = bytes(machine.mu.mem_read(FLASH_BASE, BLOCK_SIZE))
    want_image = expected_image(case, claim)
    for index in range(BLOCK_SIZE):
        if after[index] != want_image[index]:
            problems.append(f"global byte {index:#x} is {after[index]:#02x}, want {want_image[index]:#02x}")
            break
    return problems


def fixed_cases():
    def case(pointer, junk, sentinel):
        return {"pointer": pointer & M32, "junk": junk, "sentinel": sentinel}

    return [
        case(0, 0xA5A50000, 0xC0FFEE01),                    # nothing loaded: no free, globals zeroed
        case(0x7BCC00, 0x5BF03691, 0xABCD1234),             # a heap pointer near the globals
        case(M32, 0xFFFFFFFF, M32),                          # all-ones junk and sentinel
        case(1, 0, 1),                                       # pointer one, zero junk
        case(0x7BCC1C, 0x12345678, 0x7FFFFFFF),              # the pointer global itself as data
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        pointer = 0 if rng.random() < 0.3 else rng.randrange(0x100000000)
        junk = rng.randrange(0x100000000)
        sentinel = (rng.randrange(0x100000000) | 1)         # never zero: the ESI mutant must see a difference
        cases.append({"pointer": pointer, "junk": junk, "sentinel": sentinel})
    return cases


CLAIMS = ("null_freed_anyway", "free_arg_zero", "pointer_kept", "frame_kept",
          "tick_kept", "esi_not_restored")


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
    saved = bytes(machine.mu.mem_read(FLASH_BASE, BLOCK_SIZE))
    try:
        rng = random.Random(args.seed)
        fixed = fixed_cases()
        cases = fixed + random_cases(rng, args.count - len(fixed))
        for number, case in enumerate(cases):
            problems = verify(rig, case)
            if problems:
                raise SystemExit(f"case {number}: " + "; ".join(problems))
        print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} transmute_flash_stop")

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
    finally:
        machine.mu.mem_write(FLASH_BASE, saved)


if __name__ == "__main__":
    main()