# SPDX-License-Identifier: GPL-3.0-or-later
r"""objgroup_companion_populate against game.exe (FUN_00551690).

    cd tools/emu
    .venv/bin/python -u objgroup_companion_populate.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00551690

FUN_00551690 (0x551690..0x5516be, 47 bytes) is PopulateFn 6 of the table
at 0x731d00 that objects.md tabulates; d2d models it as objgroups.cpp's
`case 6: companion(scatter(id, density, 100))`. It takes ECX (the object
group's context) and EDX in registers plus three stack words (ret 0xc):
the objects.txt row index, the density byte and the probability word.

What the function does, read from its disassembly on 2026-12-29:

    EAX = [EBP+0x10]                     ; the third word (probability)
    ECX saved to EDI; EDX passes through untouched
    FUN_00551470(this, row index, density, probability)
        ; PopulateFn 3, the scatter populate (objgroup-scatter-populate.md);
        ; its RETs are ret 0xc here -> nstack 3, args pushed row, density, prob
    if the answer is zero: return it     ; no companion seek
    FUN_00551150(this, answer)           ; the companion (objgroups.cpp: "30 in
                                         ; 100, a body (103) where it stands");
        ; its only RET is ret 8 -> nstack 2, args pushed this, then the answer
    EAX = the scatter's answer           ; the companion's own answer is dropped

The observables are the two ordered call records - ECX and EDX at the
scatter stub, the three stack words at it, then the two stack words at the
companion stub - and the returned word: the run returns to the sentinel
with ESP at its base. A null scatter answer skips the companion call and
returns zero; a non-zero one seeks the companion and still returns the
scatter's answer.

Seven mutants - each pushed word reading another frame slot or register,
the scatter's ECX taking ESI, the zero-answer branch inverted and the
companion's first argument taking the answer - each diverge on a fixed
case (the self-check below proves it) and are caught at the default count
and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x551690
NAME = "objgroup_companion_populate"
SCATTER_FN = 0x551470                # PopulateFn 3, the scatter populate; ret 0xc here
COMPANION_FN = 0x551150              # the companion seek; ret 8 here
CALL_LIMIT = 4_000_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("third_word_takes_the_second_slot", 0x551695, 0x10, 0x0C),   # prob slot reads [EBP+0xc]
    ("second_word_takes_the_third_slot", 0x55169C, 0x0C, 0x10),   # density slot reads [EBP+0x10]
    ("second_slot_pushes_this", 0x5516A1, 0x51, 0x57),            # push edi where ecx (density) goes
    ("first_word_pushes_the_second", 0x5516A2, 0x50, 0x51),       # push ecx where eax (row index) goes
    ("callee_ecx_takes_esi", 0x5516A4, 0xCF, 0xCE),               # mov ecx,esi instead of edi
    ("null_answer_still_seeks_a_companion", 0x5516AE, 0x74, 0x75),  # the zero-answer branch inverted
    ("companion_first_argument_takes_the_answer", 0x5516B1, 0x57, 0x56),  # push esi where edi (this) goes
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


M32 = 0xFFFFFFFF


def plan(case):
    """The call records: the scatter always; the companion on a non-zero answer.
    The returned word is the scatter's answer either way."""
    answer = case["answer"] & M32
    log = [("scatter", case["this"], case["edx"], case["a1"], case["a2"], case["a3"])]
    if answer != 0:
        log.append(("companion", case["this"], answer))
    return {"log": log, "answer": answer}


class Rig:
    """One emulator; the two callees are recorders that answer with planted words."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.answer = 0
        self.companion_answer = 0
        machine.hook(SCATTER_FN, self._scatter, 3)
        machine.hook(COMPANION_FN, self._companion, 2)

    def _scatter(self, machine):
        self.log.append(("scatter", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_EDX),
                         machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.answer

    def _companion(self, machine):
        self.log.append(("companion", machine.arg(0), machine.arg(1)))
        return self.companion_answer


def verify(rig, case):
    """One real call against the model."""
    machine = rig.machine
    want = plan(case)
    rig.log.clear()
    rig.answer = case["answer"] & M32
    rig.companion_answer = case["companion_answer"] & M32
    machine.call(FUNC, case["a1"], case["a2"], case["a3"],
                 ecx=case["this"], edx=case["edx"], regs={"esi": case["esi"]},
                 limit=CALL_LIMIT)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX)
    if eax != want["answer"]:
        raise CaseFailure(f"EAX came back {eax:#x}, want the scatter's answer "
                          f"{want['answer']:#x}")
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


# A non-zero and a zero scatter answer (the companion sought in one, skipped
# in the other), each with six distinct incoming words and an answer apart
# from every marker - together every mutant diverges on one of these (fixed
# cases first so `--count 1` reaches each catch).
FIXED = [
    ("nonzero_answer_seeks_a_companion",
     {"this": 0x007A_0001, "a1": 0x1111_1111, "a2": 0x2222_2222, "a3": 0x3333_3333,
      "edx": 0x0D0D_0D0D, "esi": 0x5E5E_5E5E,
      "answer": 0x1234_5678, "companion_answer": 0x0BAD_F00D}),
    ("null_answer_skips_the_companion",
     {"this": 0x007A_0002, "a1": 0x2222_2223, "a2": 0x3333_3334, "a3": 0x4444_4445,
      "edx": 0x0D0D_0D0E, "esi": 0x5E5E_5E5F,
      "answer": 0, "companion_answer": 0x0BAD_F00D}),
    ("high_answer_seeks_a_companion",
     {"this": 0x007A_0003, "a1": 0x3333_3335, "a2": 0x4444_4446, "a3": 0x5555_5557,
      "edx": 0x0D0D_0D0F, "esi": 0x5E5E_5E60,
      "answer": -1, "companion_answer": 0x0BAD_F00D}),
]


def random_case(rng):
    """Any six distinct incoming words and any scatter answer, zero or not."""
    this, a1, a2, a3, edx, esi = rng.sample(range(1 << 32), 6)
    answer = rng.choice((0, 0, rng.randrange(1, 1 << 32)))
    return {"this": this, "a1": a1, "a2": a2, "a3": a3, "edx": edx, "esi": esi,
            "answer": answer, "companion_answer": rng.getrandbits(32)}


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