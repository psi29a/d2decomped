# SPDX-License-Identifier: GPL-3.0-or-later
r"""missile_left_top_up against game.exe (FUN_004d4b80).

    cd tools/emu
    .venv/bin/python -u missile_left_top_up.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004d4b80

FUN_004d4b80 (0x4d4b80..0x4d4ba0, 33 bytes) is Missiles.txt's client
function 23: the pointer at 0x72a3f4 reaches it (game-calls.tsv), and
quests.md gives its role - the Den of Evil light beams' - "tops its life back
to 500 below 100: they stay" (d2d cites it at ambient.cpp's beam spawn).
Thiscall with ECX a client missile record and no stack word of its own; it
tail-jumps into the ordinary flight step, so the step's answer is its answer:

    left = FUN_0064a380(record)   ; the signed word +0x10 getter (left/frames)
    left < 100 (signed): FUN_0064a330(record, 500) - the setter clamps its
                         own range, which 500 never reaches
    JMP  FUN_004d30c0             ; the client's missile step, ECX the record

The oracle hooks all three callees as recorders that leave every register as
they found it: the getter's stack word, the setter's pair and the step's ECX
are each pinned by the log. The observables are the call log, the final EAX
(the step's scripted answer) and the frame: the run returns to the sentinel
with ESP at its base. Checks game.exe only; no callee's body runs here.

Six mutants - the top-up gate inverted, the 100 threshold becoming 101, the
top-up value becoming 501, the getter's argument pushed from EDX, the record
saved to EDI so zero is pushed and the tail gets a null ECX, and the tail's
ECX taken from EDI - each diverge on a fixed case (the self-check below
proves it) and are caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


MASK = 0xFFFFFFFF
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4D4B80
NAME = "missile_left_top_up"
LEFT_GET_F = 0x64A380               # the signed word +0x10 getter (one stack word, RET 4)
LEFT_SET_F = 0x64A330               # its setter (record, value), RET 8
FLIGHT_STEP_F = 0x4D30C0            # the client's missile step (ECX the record)
TOP_UP_TO = 500                     # the pushed constant
THRESHOLD = 100                     # CMP EAX,0x64

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("top_up_gate_inverted", 0x4D4B8C, 0x7D, 0x7C),      # a full beam tops up too
    ("threshold_101", 0x4D4B8B, 0x64, 0x65),             # left 100 now tops up
    ("top_up_value_wrong", 0x4D4B8F, 0xF4, 0xF5),        # the setter gets 501
    ("getter_arg_from_edx", 0x4D4B83, 0x56, 0x52),       # the getter's word pushed is EDX
    ("esi_save_to_edi", 0x4D4B82, 0xF1, 0xF9),           # MOV ESI,ECX becomes MOV EDI,ECX
    ("tail_ecx_from_edi", 0x4D4B9A, 0xCE, 0xCF),         # the step's ECX comes from EDI
]


def _u32(value):
    return value & MASK


def _s32(value):
    value &= MASK
    return value - 0x100000000 if value >= 0x80000000 else value


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(cfg):
    """The call log and the final EAX: the gate, the top-up and the tail."""
    log = [("left_get", cfg["record"])]
    if _s32(cfg["left"]) < THRESHOLD:
        log.append(("left_set", cfg["record"], TOP_UP_TO))
    log.append(("flight_step", cfg["record"]))
    return {"log": log, "eax": cfg["step_answer"]}


class Rig:
    """One emulator; the three callees are recorders that leave registers in place."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.cfg = None
        machine.hook(LEFT_GET_F, self._left_get, 1)
        machine.hook(LEFT_SET_F, self._left_set, 2)
        machine.hook(FLIGHT_STEP_F, self._flight_step, 0)

    def _left_get(self, machine):
        self.log.append(("left_get", _u32(machine.arg(0))))
        return self.cfg["left"] & MASK

    def _left_set(self, machine):
        self.log.append(("left_set", _u32(machine.arg(0)), _u32(machine.arg(1))))
        return 0

    def _flight_step(self, machine):
        self.log.append(("flight_step", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return self.cfg["step_answer"]


def verify(rig, case):
    """One real call against the model."""
    cfg = {"record": 0x123400, "left": 500, "step_answer": 0x77, **case}
    rig.cfg = cfg
    rig.log.clear()
    machine = rig.machine
    eax = machine.call(FUNC, ecx=cfg["record"])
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


# The gate on both sides of its boundary, a negative left (the getter's sign),
# the setter's value and two step answers - together every mutant diverges on
# one of these (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    ("no_top_up", {"left": 500}),
    ("top_ups_below", {"left": 99}),
    ("threshold_no_top_up", {"left": 100}),
    ("negative_left", {"left": -32768}),
    ("step_answers_zero", {"left": 99, "step_answer": 0}),
]


def random_case(rng):
    """Left anywhere in the getter's signed word range around both thresholds,
    and a step answer of either shape."""
    left = rng.choice([-32768, -1, 0, 98, 99, 100, 101, 499, 500, 32767,
                       rng.randrange(-32768, 32768)])
    return {"left": left,
            "step_answer": rng.choice([0, 1, rng.randrange(1 << 32)])}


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