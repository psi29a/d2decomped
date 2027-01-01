# SPDX-License-Identifier: GPL-3.0-or-later
r"""beta_screens_next_on_key against game.exe (FUN_0044D0D0).

    cd tools/emu
    .venv/bin/python -u beta_screens_next_on_key.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: FUN_0044d0d0

FUN_0044D0D0 (0x44d0d0..0x44d0fd, 46 bytes) is the key-down handler of
the beta exit screens (net-join.md's table row for it; frontier-ring.md
names the step it feeds, FUN_0044d100 = beta_screens_step, and the index
it advances, DAT_007a060d). Fastcall-free: one stack word, the message,
with RET 4:

    EAX = the message at +8
    when bit 30 of the message's +0xc dword (the key's repeat bit,
        controls.md) is clear: DAT_007a060d += 1   ; on to the next screen
    the message's +0x18 := 1 and +0x1c := 0 either way   ; handled
    FUN_00420290(message)                  ; break_cmd_add via its tail jump;
                                           ; RET 4 on this path -> nstack 1
    returns the callee's answer            ; nothing reads EAX after it

The observables are the call record - the registers and the message word at
the stub - the index byte's step, the two stored words and the returned
word: the run returns to the sentinel with ESP at its base.

Seven mutants - the repeat mask 0x20000000, the repeat bit read from +8,
its branch inverted, the index incremented one byte higher, the step 2 and
each stored word's slot swapped - each diverges on a fixed case (the
self-check below proves it) and are caught at the default count and at
`--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x44D0D0
NAME = "beta_screens_next_on_key"
BREAK_CMD = 0x420290                 # break_cmd_add's entry (tail jump); RET 4 here
INDEX_GLOBAL = 0x7A060D              # the beta screen index's byte, inside a dword at -1
REPEAT_BIT = 0x40000000              # bit 30 of the message's +0xc dword

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("repeat_mask_bit29", 0x44D0DC, 0x40, 0x20),             # tests 0x20000000
    ("repeat_bit_from_plus_eight", 0x44D0D8, 0x0C, 0x08),    # reads the message's +8
    ("repeat_branch_inverted", 0x44D0E2, 0x75, 0x74),        # steps on a repeat
    ("index_one_byte_high", 0x44D0E6, 0x0D, 0x0E),           # adds into 0x7a060e
    ("step_of_two", 0x44D0DE, 0x01, 0x02),                   # DAT_007a060d += 2
    ("handled_stored_below", 0x44D0ED, 0x18, 0x1C),          # +0x1c gets the 1
    ("zero_stored_above", 0x44D0F0, 0x1C, 0x18),             # +0x18 gets the 0
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(case, message):
    """The one call record; the index steps unless the repeat bit is set."""
    step = 0 if case["lparam"] & REPEAT_BIT else 1
    return {"log": [("break_cmd", 1, 0, message)], "step": step}


class Rig:
    """One emulator; break_cmd_add is a recorder that answers with a planted word."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.answer = 0
        machine.hook(BREAK_CMD, self._break_cmd, 1)

    def _break_cmd(self, machine):
        self.log.append(("break_cmd", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return self.answer


def verify(rig, case):
    """One real call against the model."""
    machine = rig.machine
    message = machine.alloc(0x40)
    machine.w32(message + 0x8, case["wparam"])
    machine.w32(message + 0xc, case["lparam"])
    machine.w32(message + 0x18, case["handled_plant"])
    machine.w32(message + 0x1c, case["zero_plant"])
    machine.w32(INDEX_GLOBAL - 1, case["index_dword"])
    before = machine.r32(INDEX_GLOBAL - 1)
    want = plan(case, message)
    rig.log.clear()
    rig.answer = case["answer"] & 0xFFFFFFFF
    machine.call(FUNC, message, ecx=0, edx=0)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    after = machine.r32(INDEX_GLOBAL - 1)
    byte = (before >> 8) & 0xFF                        # the index's own byte, wrapping in place
    wanted_dword = (before & 0xFFFF00FF) | (((byte + want["step"]) & 0xFF) << 8)
    if after != wanted_dword:
        raise CaseFailure(f"the index dword went {before:#x} -> {after:#x}, want a step of "
                          f"{want['step']} in its byte")
    if machine.r32(message + 0x18) != 1:
        raise CaseFailure(f"the message's +0x18 came back {machine.r32(message + 0x18):#x}, "
                          f"want 1")
    if machine.r32(message + 0x1c) != 0:
        raise CaseFailure(f"the message's +0x1c came back {machine.r32(message + 0x1c):#x}, "
                          f"want 0")
    eax = machine.mu.reg_read(UC_X86_REG_EAX)
    if eax != rig.answer:
        raise CaseFailure(f"EAX came back {eax:#x}, want the callee's answer "
                          f"{rig.answer:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {BASE:#x}")


class PeCheck:
    """The pristine bytes of game.exe, so a mutation's original is re-checked
    against the file and never against a machine another mutant touched."""

    def __init__(self, exe):
        import pefile
        pe = pefile.PE(str(exe), fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.pe = pe

    def check(self, address, original):
        got = self.pe.get_data(address - self.base, 1)
        if bytes(got) != bytes([original]):
            raise SystemExit(f"game.exe has {got.hex()} at {address:08x}, want "
                             f"{original:02x} — the mutation table is stale")


# A repeat key-down and a plain one (the two words around the repeat bit
# disagree between them), each with plants that expose a swapped store, and
# an index byte that wraps in place - together every mutant diverges on one
# of these (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    ("repeat_key_does_not_step", {"wparam": 0x100, "lparam": REPEAT_BIT,
                                  "handled_plant": 0x77, "zero_plant": 0x33,
                                  "index_dword": 0xAA00, "answer": 0x12345678}),
    ("plain_key_steps", {"wparam": REPEAT_BIT, "lparam": 0,
                         "handled_plant": 0x77, "zero_plant": 0x33,
                         "index_dword": 0xFF00, "answer": -1}),
    ("wrapping_index_byte", {"wparam": 0, "lparam": 0,
                             "handled_plant": 0, "zero_plant": 0,
                             "index_dword": 0x00FF00, "answer": 7}),
]


def random_case(rng):
    """Any message words and index; the repeat bit set or not."""
    lparam = rng.choice((REPEAT_BIT, 0, REPEAT_BIT | rng.getrandbits(16),
                         rng.getrandbits(32)))
    return {"wparam": rng.getrandbits(32), "lparam": lparam,
            "handled_plant": rng.getrandbits(32), "zero_plant": rng.getrandbits(32),
            "index_dword": rng.choice((rng.getrandbits(16) << 8, rng.getrandbits(32))),
            "answer": rng.choice((-1, 0, 1, rng.getrandbits(32)))}


def probe(exe, address, broken, case):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. A mutant that faults has diverged too."""
    mrig = Rig(exe)
    mrig.machine.mu.mem_write(address, bytes([broken]))
    try:
        verify(mrig, case)
        return False
    except (CaseFailure, RuntimeError):
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261229)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    pe_check = PeCheck(exe)
    rig = Rig(exe)

    for name, case in FIXED:
        try:
            verify(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
    made = len(FIXED)
    rng = random.Random(args.seed)
    while made < args.count:
        case = random_case(rng)
        try:
            verify(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for entry in FIXED:                    # fixed cases first, so --count 1
                if probe(exe, address, broken, entry[1]):   # reaches it
                    caught = True
                    break
            if not caught:       # no fixed case sees it; random probes must
                index = 0
                while not caught and index < 60:
                    if probe(exe, address, broken,
                             random_case(random.Random(args.seed + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} at {address:08x} survived every case")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()