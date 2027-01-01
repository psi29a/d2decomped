# SPDX-License-Identifier: GPL-3.0-or-later
r"""c2s_inferno_end against game.exe (FUN_0054a260).

    cd tools/emu
    .venv/bin/python -u c2s_inferno_end.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0054a260

FUN_0054A260 (0x54a260..0x54a281, 34 bytes) is the C->S 0x12 handler
(table `0x6e0d18`; player-frontier.md names it c2s_inferno_end). Fastcall:
ECX passes through unread, EDX is the player; two stack words (a packet
pointer and the length), `RET 8`. The body:

    if the length (the second stack word) is not 1: return 3
    unit_set_state_checked(player, 0xc, 0)   ; FUN_00639DB0, pops its three words
    return 0                                  ; the setter's answer is dropped

State 0xc is the inferno row of States.txt (player-frontier.md). The
observables are the call log (the setter's three words), the final EAX and the
frame: the run returns to the sentinel with ESP at its base. Neither the
packet bytes nor ECX are read here, so any value stands in for them.

Six mutants - the length compared against 2, the branch flipped, the refusal
becoming 2, the state pushed as 0xd, the flag pushed as 1 and the RET popping
four - each diverge on a fixed case (the self-check below proves it) and are
caught at the default count and at `--count 1`.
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

FUNC = 0x54A260
NAME = "c2s_inferno_end"
SET_STATE_F = 0x639DB0              # unit_set_state_checked(unit, state, on), pops 3
REQUIRED_LEN = 1
INFERNO_STATE = 0xC

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("length_compared_two", 0x54A266, 0x01, 0x02),      # the length must be 2
    ("branch_flipped", 0x54A267, 0x74, 0x75),           # JZ becomes JNE: the paths swap
    ("refusal_is_two", 0x54A26A, 0x03, 0x02),           # the refusal answer becomes 2
    ("state_is_thirteen", 0x54A275, 0x0C, 0x0D),        # state 0xd pushed instead of 0xc
    ("clear_flag_is_one", 0x54A273, 0x00, 0x01),        # the flag becomes 1
    ("ret_pops_four", 0x54A280, 0x08, 0x04),            # the frame leaves a word behind
]


def _u32(value):
    return value & MASK


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(cfg):
    """The call log and the final EAX: the clear when the length is 1, else 3."""
    if _u32(cfg["length"]) == REQUIRED_LEN:
        return {"log": [("set_state", cfg["player"], INFERNO_STATE, 0)], "eax": 0}
    return {"log": [], "eax": 3}


class Rig:
    """One emulator; the setter is a recorder that leaves registers in place."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        machine.hook(SET_STATE_F, self._set_state, 3)   # the real callee pops its words

    def _set_state(self, machine):
        self.log.append(("set_state", *(_u32(machine.arg(i)) for i in range(3))))
        return 0


def verify(rig, case):
    """One real call against the model."""
    cfg = {"player": 0x5150, "pkt": 0x626364, "length": REQUIRED_LEN, **case}
    rig.log.clear()
    machine = rig.machine
    eax = machine.call(FUNC, cfg["pkt"], cfg["length"], ecx=0x7A7A, edx=cfg["player"])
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


# One run with the length it wants (the clear path), one a byte off (the
# refusal - which the mutant that compares 2 also refuses, so it needs its own
# shape to diverge) and one whose player differs from every logged word -
# together every mutant diverges on one of these (fixed cases first so
# `--count 1` reaches each catch).
FIXED = [
    ("length_one", {}),
    ("length_two", {"length": 2}),
    ("another_player", {"player": 0xE51E51E5}),
]


def random_case(rng):
    """A packet pointer, a player and a length of any shape."""
    return {"pkt": rng.randrange(1 << 32),
            "player": rng.choice([rng.randrange(1, 1 << 32), rng.randrange(1 << 16)]),
            "length": rng.choice([REQUIRED_LEN, rng.randrange(0, 8)])}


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