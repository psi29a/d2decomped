# SPDX-License-Identifier: GPL-3.0-or-later
r"""room_release_tiles_when_status4 against game.exe (FUN_0061B560).

    cd tools/emu
    .venv/bin/python -u room_release_tiles_when_status4.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0061b560

FUN_0061B560 (0x61b560..0x61b593, 52 bytes) is a room callback of the
leaving flow drlg.md describes around its depth table. Fastcall: ECX is
the room; EDX passes through unused. What the function does, read from
its disassembly on 2026-12-29:

    if byte[room+0x44] (the status) == 4: return        ; nothing to do
    FUN_0061B4F0(room in EAX and ECX)   ; room_status_recompute; its only
                                        ; RET is plain -> nstack 0. It sets
                                        ; the status to the shallowest set
                                        ; counter (or 4 when none is set).
    if byte[room+0x44] != 4: return     ; EAX carries the recompute's answer
    EAX = [room+0x58]                   ; the act record
    ECX = [EAX+0x1b4]                   ; its context pointer
    FUN_00642A00(ECX)                   ; bit 0 of [ECX+0x8c], the client
                                        ; flag drlg.md names; plain RET,
                                        ; nstack 0. Zero -> return with its
                                        ; answer in EAX.
    tail jmp FUN_0066F1A0(room, 0)      ; free_tiles after a jmp past the
                                        ; pop esi, so its answer is the
                                        ; function's; plain RET, nstack 0

The observables are the ordered call records - EAX and ECX at the
recompute stub (both the room), ECX at the bit-check stub (the context
read through room+0x58 then +0x1b4), ECX and EDX at the free-tiles stub -
and the returned word, which on each path is the incoming EAX, the
recompute's answer, the bit check's answer or the free-tiles' answer. The
run returns to the sentinel with ESP at its base on every path.

Eight mutants - each status constant and branch direction bent, the act
slot read one word lower, the context slot four bytes higher, the bit
branch inverted and the free-tiles ECX cleared - each diverge on a fixed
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

FUNC = 0x61B560
NAME = "room_release_tiles_when_status4"
RECOMPUTE_FN = 0x61B4F0              # room_status_recompute(EAX/ECX room); plain RET
BIT_CHECK_FN = 0x642A00              # bit 0 of [ECX+0x8c]; plain RET
FREE_TILES_FN = 0x66F1A0             # free_tiles(ECX room, EDX 0) by tail jmp; plain RET
CALL_LIMIT = 4_000_000

OFF_STATUS = 0x44                    # the room's status byte
OFF_ACT = 0x58                       # the act record pointer inside the room
OFF_CTX = 0x1B4                      # the context pointer inside the act record

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("entry_status_not_four", 0x61B566, 0x04, 0x03),           # compares the status with 3
    ("entry_branch_inverted", 0x61B567, 0x74, 0x75),           # skips the recompute on a 4
    ("recheck_status_not_five", 0x61B573, 0x04, 0x05),         # compares with 5 after it
    ("recheck_branch_inverted", 0x61B574, 0x75, 0x74),         # leaves when the status is 4
    ("act_slot_reads_plus_54", 0x61B578, 0x58, 0x54),          # one word lower than +0x58
    ("ctx_slot_reads_plus_1b8", 0x61B57B, 0xB4, 0xB8),         # four bytes past +0x1b4
    ("bit_branch_inverted", 0x61B586, 0x74, 0x75),             # frees tiles on a clear bit
    ("free_tiles_ecx_cleared", 0x61B58B, 0xD2, 0xC9),          # xor ecx,ecx before the jmp
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


M32 = 0xFFFFFFFF


def plan(case):
    """The call records and the returned word on each of the four paths."""
    if case["status"] & 0xFF == 4:
        return {"log": [], "answer": case["eax_in"]}
    log = [("recompute", case["room"], case["room"])]   # EAX and ECX both hold the room
    if case["status_after"] & 0xFF != 4:
        return {"log": log, "answer": case["callee1_answer"]}
    log.append(("bit_check", case["ctx"]))
    if case["bit_answer"] & M32 == 0:
        return {"log": log, "answer": 0}
    log.append(("free_tiles", case["room"], 0))
    return {"log": log, "answer": case["free_answer"]}


class Rig:
    """One emulator; the three callees are recorders with planted answers, and
    the recompute writes the case's new status into the room."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.room = 0
        self.status_after = 0
        self.callee1_answer = 0
        self.bit_answer = 0
        self.free_answer = 0
        machine.hook(RECOMPUTE_FN, self._recompute, 0)
        machine.hook(BIT_CHECK_FN, self._bit_check, 0)
        machine.hook(FREE_TILES_FN, self._free_tiles, 0)

    def _recompute(self, machine):
        self.log.append(("recompute", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_EAX)))
        machine.mu.mem_write(self.room + OFF_STATUS, bytes([self.status_after & 0xFF]))
        return self.callee1_answer

    def _bit_check(self, machine):
        self.log.append(("bit_check", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.bit_answer

    def _free_tiles(self, machine):
        self.log.append(("free_tiles", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.free_answer


def verify(rig, case):
    """One real call against the model."""
    machine = rig.machine
    room = machine.alloc(0x200)
    act = machine.alloc(0x400)
    ctx = machine.alloc(0x100)
    other_act = machine.alloc(0x400)      # what a +0x54 read would find
    other_ctx = machine.alloc(0x100)
    ctx_b = machine.alloc(0x100)          # what an act+0x1b8 read would find
    case = dict(case, room=room, act=act, ctx=ctx, other_act=other_act,
                other_ctx=other_ctx, ctx_b=ctx_b)
    machine.mu.mem_write(room + OFF_STATUS, bytes([case["status"] & 0xFF]))
    machine.w32(room + 0x54, other_act)
    machine.w32(room + OFF_ACT, act)
    machine.w32(act + OFF_CTX, ctx)
    machine.w32(act + OFF_CTX + 4, ctx_b)
    machine.w32(other_act + OFF_CTX, other_ctx)
    want = plan(case)
    rig.log.clear()
    rig.room = room
    rig.status_after = case["status_after"]
    rig.callee1_answer = case["callee1_answer"] & M32
    rig.bit_answer = case["bit_answer"] & M32
    rig.free_answer = case["free_answer"] & M32
    machine.call(FUNC, ecx=room, edx=case["edx_in"], regs={"eax": case["eax_in"]},
                 limit=CALL_LIMIT)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & M32
    if eax != want["answer"] & M32:
        raise CaseFailure(f"EAX came back {eax:#x}, want {want['answer'] & M32:#x}")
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


# One case per path: already at status 4 (nothing runs, the incoming EAX
# comes back), a recompute that stays below 4, one that reaches 4 with the
# act bit clear and one that reaches it with the bit set (the tiles are
# freed). Together every mutant diverges on one of these (fixed cases
# first so `--count 1` reaches each catch).
FIXED = [
    ("already_status4_returns",
     {"status": 4, "status_after": 4, "eax_in": 0x5A5A_5A5A, "edx_in": 0x3C3C_3C3C,
      "callee1_answer": 0x1111_1111, "bit_answer": 1, "free_answer": 0x3333_3333}),
    ("recompute_stays_below4",
     {"status": 2, "status_after": 1, "eax_in": 0x5A5A_5A5B, "edx_in": 0,
      "callee1_answer": 0x2222_2222, "bit_answer": 1, "free_answer": 0x3333_3333}),
    ("recompute_to4_bit_clear",
     {"status": 3, "status_after": 4, "eax_in": 0x5A5A_5A5C, "edx_in": 7,
      "callee1_answer": 0x4444_4444, "bit_answer": 0, "free_answer": 0x3333_3333}),
    ("recompute_to4_bit_set_frees",
     {"status": 3, "status_after": 4, "eax_in": 0x5A5A_5A5D, "edx_in": 0,
      "callee1_answer": 0x5555_5555, "bit_answer": 1, "free_answer": -1}),
]


def random_case(rng):
    """Any status pair and answers; the four paths come up by chance too."""
    return {"status": rng.choice((0, 1, 2, 3, 4, 4, rng.randrange(256))),
            "status_after": rng.choice((0, 1, 2, 3, 4, 4, rng.randrange(256))),
            "eax_in": rng.getrandbits(32), "edx_in": rng.getrandbits(32),
            "callee1_answer": rng.choice((-1, 0, rng.getrandbits(32))),
            "bit_answer": rng.choice((0, 0, 1, -1, rng.getrandbits(32))),
            "free_answer": rng.choice((-1, 0, rng.getrandbits(32)))}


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