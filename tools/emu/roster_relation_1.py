# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00479c20 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python roster_relation_1.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00479c20

`FUN_00479c20` (`0x479c20..0x479c56`, 54 bytes) is the loot relation read of
party.md's roster table: `ECX` a roster record, the answer is relation bit 1
(1 loot) from the local player to that record.

    PUSH ESI;  ESI = ECX
    ESI == 0  ->  XOR EAX,EAX; POP ESI; RET            ; no record, no read
    CALL FUN_00463dd0                                  ; client_player
    EAX == 0  ->  EDX = [ESI+0x10];  EAX = -1          ; no local player: the id -1 stands in
    else      ->  EAX = [EAX+0xc]                      ; the local record's id
    ECX = EAX;  PUSH 1;  CALL FUN_004dc440;  POP ESI;  RET

The record's unit id comes from `+0x10`, the local player's from `+0xc`, the
mask is the one stack dword `1`, and the returned `EAX` is whatever
`FUN_004dc440` hands back. `ESI` is pushed and popped, so the incoming `ESI`
survives the call, and both records are only read.

Both callees are hooked, so the run keeps the ordered list of `(ECX, EDX, mask)`
the relation read was given and answers with a value of its own. A case's
observables are that list, the returned `EAX`, `ESI` and the ESP after the
`ret`, plus the first 0x18 bytes of each record block, which stay as they were.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.

`d2d` has no counterpart of this function: the C++ port answers the loot flag
from its own roster.
"""
import argparse
import hashlib
import os
import random
import struct
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x479C20
CLIENT_PLAYER = 0x463DD0      # no stack arguments: the local player's record, 0 when there is none
RELATION_READ = 0x4DC440      # ECX the first id, EDX the second, one stack dword the mask
LOCAL_ID = 0xC                # the local record's unit id
RECORD_ID = 0x10              # a roster record's unit id
MASK = 1                      # the stack dword the function pushes: 1 loot
NO_LOCAL = 0xFFFF_FFFF        # OR EAX,0xffffffff on the null FUN_00463dd0 gives back
BLOCK = 0x40
WATCH = 0x18                  # how much of each record block the run compares
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ESP_AFTER_RET = SP_INIT         # the call takes no stack arguments and cleans none
KEYS = ("calls", "returned", "esi", "esp", "records")

Case = namedtuple("Case", "record_null has_local local_id local_decoy record_id record_decoy answer")


def _u32(value):
    return value & 0xFFFF_FFFF


def _block(first, second):
    """A record block's first WATCH bytes: the id dwords at their offsets, zeroes around them."""
    out = bytearray(WATCH)
    struct.pack_into("<I", out, LOCAL_ID, _u32(first))
    struct.pack_into("<I", out, RECORD_ID, _u32(second))
    return bytes(out)


class Rig:
    """One emulator with the two callees hooked; each case scripts the local player and the answer."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.local = self.machine.alloc(BLOCK)
        self.record = self.machine.alloc(BLOCK)
        self.has_local = False
        self.answer = 0
        self.calls = []
        self.machine.hook(CLIENT_PLAYER, self.client_player, 0)
        self.machine.hook(RELATION_READ, self.relation_read, 1)

    def client_player(self, machine):
        return self.local if self.has_local else 0

    def relation_read(self, machine):
        mu = machine.mu
        self.calls.append((mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return self.answer

    def run(self, case, esi):
        """Call FUN_00479c20 with the case's record in ECX; return what it did."""
        machine = self.machine
        self.calls = []
        self.has_local = bool(case.has_local)
        self.answer = _u32(case.answer)
        machine.w32(self.local + LOCAL_ID, _u32(case.local_id))
        machine.w32(self.local + RECORD_ID, _u32(case.local_decoy))
        machine.w32(self.record + LOCAL_ID, _u32(case.record_decoy))
        machine.w32(self.record + RECORD_ID, _u32(case.record_id))
        machine.call(FUNC, ecx=0 if case.record_null else self.record, regs={"esi": esi}, limit=CALL_LIMIT)
        mu = machine.mu
        return {"calls": tuple(self.calls),
                "returned": mu.reg_read(UC_X86_REG_EAX),
                "esi": mu.reg_read(UC_X86_REG_ESI),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "eip": mu.reg_read(UC_X86_REG_EIP),
                "records": (bytes(machine.read(self.local, WATCH)), bytes(machine.read(self.record, WATCH)))}


def fixed_cases():
    """A null record, a missing local player, plain ids and the wrap of the id fields."""
    return [
        Case(True, False, 0, 0, 0x101, 0x202, 0),                 # no record: no read
        Case(False, False, 0, 0, 0x101, 0x202, 0x55),             # no local player: the id -1
        Case(False, True, 7, 9, 0x101, 0x202, 1),                 # a plain pair
        Case(False, True, 0xFFFF_FFFF, 0, 0, 0xFFFF_FFFF, 0xFFFF_FFFF),
        Case(False, True, 1, 2, 3, 4, 2),
        Case(True, True, 5, 6, 7, 8, 3),                          # a null record ignores the local player
        Case(False, True, 0x8000_0000, 0x7FFF_FFFF, 0x8000_0000, 0x7FFF_FFFF, 0x8000_0000),
        Case(False, True, 0x2A, 0x2A, 0x2A, 0x2A, 4),             # equal decoys: a wrong offset shows
    ]


def random_case(rng):
    words = [0, 1, 0xFFFF, 0x8000_0000, 0xFFFF_FFFF, rng.getrandbits(32)]
    pick = rng.choice
    return Case(pick([True, False]), pick([True, False]),
                pick(words), pick(words), pick(words), pick(words), pick(words))


def model(case, esi, record, mutation=None):
    """What FUN_00479c20 should do, from the disassembly only."""
    records = (_block(case.local_id, case.local_decoy), _block(case.record_decoy, case.record_id))
    if case.record_null:
        return {"calls": (), "returned": 1 if mutation == "null_returns_one" else 0,
                "esi": 0 if mutation == "esi_clobbered" else esi,
                "esp": ESP_AFTER_RET, "eip": emu.RET_MAGIC, "records": records}
    local_id = _u32(case.local_decoy) if mutation == "local_id_from_decoy" else _u32(case.local_id)
    record_id = _u32(case.record_decoy) if mutation == "record_id_from_decoy" else _u32(case.record_id)
    calls, returned = (), 0
    if case.has_local and mutation != "local_branch_skipped":
        mine, other = local_id, record_id
        if mutation == "ids_swapped":
            mine, other = other, mine
        calls = ((mine, other, 2 if mutation == "mask_is_two" else MASK),)
        if mutation == "call_duplicated":
            calls *= 2
        returned = _u32(case.answer)
    elif not case.has_local and mutation != "no_local_dropped":
        calls = ((0 if mutation == "no_local_is_zero" else NO_LOCAL, record_id, MASK),)
        returned = _u32(case.answer)
    if mutation == "answer_dropped":
        returned = 0
    if mutation == "answer_is_mask":
        returned = MASK
    return {"calls": calls, "returned": returned,
            "esi": record if mutation == "esi_clobbered" else esi,
            "esp": ESP_AFTER_RET, "eip": emu.RET_MAGIC, "records": records}


MUTATIONS = (
    "no_local_is_zero", "no_local_dropped", "local_branch_skipped", "local_id_from_decoy",
    "record_id_from_decoy", "mask_is_two", "ids_swapped", "answer_dropped", "answer_is_mask",
    "esi_clobbered", "null_returns_one", "call_duplicated",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        _answer = rig.rng.randrange(1, 1 << 32)
        esi = rig.rng.randrange(1, 1 << 32)
        got = rig.run(case, esi)
        want = model(case, esi, rig.record, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={tuple(case)!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (roster_relation_1)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()