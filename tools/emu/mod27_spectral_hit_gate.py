# SPDX-License-Identifier: GPL-3.0-or-later
r"""mod27_spectral_hit_gate against game.exe (FUN_005a30b0).

    cd tools/emu
    .venv/bin/python -u mod27_spectral_hit_gate.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 005a30b0

FUN_005a30b0 (0x5a30b0..0x5a30d0, 33 bytes) is MonUMod row 27's mode-5 hook
(monsters.md "27 spectral hit": the row registers FUN_005a3040 for mode 0 and
this one for mode 5 - "at each mode change, and on a missile"). It takes two
stack words (`RET 8`) plus EDX an object pointer:

    arg1 null, EDX null, or the dword EDX points at not 3 (all tested in that
    order): returns arg1 untouched, calling nothing;
    through all three gates: FUN_005a3040(arg0, arg1) - the mode-0 roll that
    picks one of five elements from the table at 0x6e21b8 - and its answer is
    returned. The callee leaves the two words for this function's RET 8 to
    pop, so it is hooked here with no stack count.

The oracle hooks FUN_005a3040 as a recorder that leaves every register as it
found it, so the two words the roll receives are pinned by the log; the object
is a planted block whose first dword each case sets. The observables are the
call log, the final EAX (arg1 on every skipped path) and the frame: the run
returns to the sentinel with ESP at its base. Checks game.exe only; the roll's
body does not run here.

Six mutants - the arg1 gate inverted, the EDX gate inverted, the type constant
becoming 4, the type compare inverted, the first rolled word reloaded from the
second stack slot and the RET popping no words - each diverge on a fixed case
(the self-check below proves it) and are caught at the default count and at
`--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


MASK = 0xFFFFFFFF
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x5A30B0
NAME = "mod27_spectral_hit_gate"
MODE0_F = 0x5A3040                   # the row's mode-0 roll (two stack words, caller-cleaned)
TYPE_WORD = 3                        # CMP dword[EDX],3

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("arg1_gate_inverted", 0x5A30B8, 0x74, 0x75),        # a null arg1 rolls on
    ("edx_gate_inverted", 0x5A30BC, 0x74, 0x75),         # a null EDX reads through it
    ("type_constant_four", 0x5A30C0, 0x03, 0x04),        # the gate wants type 4
    ("type_gate_inverted", 0x5A30C1, 0x75, 0x74),        # a wrong type rolls, a right one skips
    ("first_word_from_second_slot", 0x5A30C6, 0x08, 0x0C),  # the roll's first word is arg1 twice
    ("ret_pops_nothing", 0x5A30CF, 0x08, 0x00),          # the frame leaves its words behind
]


def _u32(value):
    return value & MASK


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(cfg):
    """The call log and the final EAX: the three gates, then the roll."""
    if not cfg["arg1"] or not cfg["obj"] or cfg["type_word"] != TYPE_WORD:
        return {"log": [], "eax": _u32(cfg["arg1"])}
    return {"log": [("mode0", cfg["arg0"], cfg["arg1"])], "eax": _u32(cfg["mode0_answer"])}


class Rig:
    """One emulator; the roll is a recorder and the object a planted block."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.cfg = None
        self.obj = machine.alloc(64)
        machine.hook(MODE0_F, self._mode0, 2)   # the real callee pops its words (RET 8)

    def _mode0(self, machine):
        self.log.append(("mode0", _u32(machine.arg(0)), _u32(machine.arg(1))))
        return self.cfg["mode0_answer"]


def verify(rig, case):
    """One real call against the model."""
    cfg = {"arg0": 0x11, "arg1": 7, "obj": True, "type_word": TYPE_WORD,
           "mode0_answer": 0x55, **case}
    rig.cfg = cfg
    rig.log.clear()
    machine = rig.machine
    machine.w32(rig.obj, cfg["type_word"] & MASK)
    obj = rig.obj if cfg["obj"] else 0
    eax = machine.call(FUNC, cfg["arg0"], cfg["arg1"], ecx=0x22, edx=obj)
    want = plan(cfg)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {BASE:#x}")
    if _u32(eax) != want["eax"]:
        raise CaseFailure(f"eax: got {_u32(eax):#x} want {want['eax']:#x}")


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


# One case per gate on its failing side plus the run through all three, both
# shapes of the roll's answer - together every mutant diverges on one of these
# (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    ("gates_pass", {}),
    ("arg1_null", {"arg1": 0}),
    ("obj_null", {"obj": False, "arg1": 9}),
    ("type_mismatch", {"type_word": 4}),
    ("type_zero", {"type_word": 0}),
    ("roll_answers_zero", {"mode0_answer": 0}),
]


def random_case(rng):
    """Each gate independently failing or passing and words of any shape."""
    return {"arg0": rng.randrange(1 << 32),
            "arg1": rng.choice([0, 0, rng.randrange(1, 1 << 32)]),
            "obj": rng.choice([True, True, False]),
            "type_word": rng.choice([TYPE_WORD, TYPE_WORD, rng.randrange(1 << 32)]),
            "mode0_answer": rng.choice([0, rng.randrange(1 << 32)])}


def probe(exe, address, broken, case):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. A mutant that faults (the inverted EDX gate reads through the
    null pointer) has diverged too."""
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