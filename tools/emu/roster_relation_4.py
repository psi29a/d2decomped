# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's roster relation getter FUN_00479ca0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python roster_relation_4.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 00479ca0

    00479ca0  PUSH ESI
    00479ca1  MOV ESI,ECX                     ; a roster record
    00479ca3  TEST ESI,ESI
    00479ca5  JZ 0x00479cd2                   ; none: the answer is 0
    00479ca7  CALL 0x00463dd0                 ; the local player, DAT_007a6a70
    00479cac  TEST EAX,EAX
    00479cae  JNZ 0x00479cc1
    00479cb0  MOV EDX,dword ptr [ESI + 0x10]  ; and that record's id, either way
    00479cb3  OR EAX,0xffffffff               ; no local player: -1 for its own id
    00479cb6  PUSH 0x4                        ; the bit this getter asks about
    00479cb8  MOV ECX,EAX
    00479cba  CALL 0x004dc440
    00479cbf  POP ESI
    00479cc0  RET
    00479cc1  MOV EAX,dword ptr [EAX + 0xc]   ; with one, its id at +0xc
    00479cc4  MOV EDX,dword ptr [ESI + 0x10]
    00479cc7  PUSH 0x4
    00479cc9  MOV ECX,EAX
    00479ccb  CALL 0x004dc440
    00479cd0  POP ESI
    00479cd1  RET
    00479cd2  XOR EAX,EAX                     ; a null record answers 0

(`Disasm 00479C60..00479D00`, 160 bytes, read on 2026-12-21; this entry runs `00479ca0` to the
`RET` of 0x479cd1 and FUN_00479ce0 starts at 0x479ce0.) Fastcall ECX a roster record: nothing but 0 when it is
null, otherwise the answer of `FUN_004dc440` — which takes an id in ECX, another in EDX and the mask
on the stack (`Disasm 004DC440..004DC4A0`, `ret 4`, answering `[entry + 4] & mask` or 0) — asked with
the local player's own id, the record's `+0x10` and the mask 2. With no local player in
`DAT_007a6a70` it asks anyway, with -1 for its own id. `FUN_00463dd0` is the two-instruction read of
that global (`Disasm 00463DD0..00463E00`) and runs here as game.exe's own; only the relation call is
hooked, so its answer can be chosen. party.md's table (line 441) reads mask 4 as "squelched", beside the loot,
not-heard and hostile getters that differ from this one only in their mask; `XrefsTo 00479ca0`
lists three sites, all in roster code: `FUN_0049a090` at 0x49a16e, `FUN_0049b330` at 0x49b8f0
and `FUN_0049b990` at 0x49ba04.

The observables are the relation call's log — both ids and the mask it was given — EAX on the way out
(the record's answer, which for this mask is 0 or the mask), ECX and EDX (the two ids that were asked
with), EBX/ESI/EDI/EBP/ESP/EIP, and every byte of both blocks. `--mutation-check` plants one defect at
a time in the model: `null_record_answers_one`, `null_record_goes_on`, `local_player_skipped`,
`no_local_player_is_zero`, `local_id_from_the_wrong_offset`, `record_id_from_the_wrong_offset`,
`mask_is_four`, `answer_clobbered`, `esi_not_restored` and `stack_imbalanced`.

The record's id is read at +0x10 in both branches and the local player's at +0xc; a fixture plants
other words beside them so a wrong offset cannot pass for the right one.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x479CA0
LOCAL_PLAYER_GLOBAL = 0x7A6A70   # DAT_007a6a70, what FUN_00463dd0 reads
RELATION = 0x4DC440              # (ECX an id, EDX another, the mask on the stack); ret 4
MASK = 4                         # the bit this getter asks about
RECORD_ID_OFF = 0x10             # the record's own id
LOCAL_ID_OFF = 0xC               # the local player's id
RECORD_WORD_OFF = 0x4            # another word of the record, planted beside its id
LOCAL_WORD_OFF = 0x8             # and of the local player
BLOCK_SIZE = 0x80

MASK32 = 0xFFFFFFFF
NO_LOCAL_ID = 0xFFFFFFFF         # what stands in for the local player's own id when there is none
INCOMING_EDX = 0xBEEFBAAD        # a register value this function never reads before setting its own
RELATION_ANSWER = MASK           # what a hooked relation answers for one case
OTHER_WORD = 0xFEEDFACE
# Registers a caller leaves behind. This function saves ESI and restores it.
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x479C60A
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0xBEEFBAAD


def fill(size, step):
    """The bytes a block holds before the call: this function writes none of them."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """A record and its id, whether there is a local player and what the relation answers."""

    def __init__(self, record_id=0x11223344, has_local=True, local_id=0x55667788,
                 answer=RELATION_ANSWER, null_record=False):
        self.record_id = record_id & MASK32
        self.has_local = has_local and not null_record
        self.local_id = local_id & MASK32
        self.answer = answer & MASK32
        self.null_record = null_record

    def __repr__(self):
        record = "null" if self.null_record else f"id {self.record_id:#x}"
        local = "none" if not self.has_local else f"id {self.local_id:#x}"
        return f"record={record} local={local} answer={self.answer:#x}"


class Rig:
    """One emulator; the relation call is hooked and the local player global is planted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = ()
        self.answer = RELATION_ANSWER
        # ECX and EDX are in registers here and the mask on the stack, so nstack is 1.
        self.machine.hook(RELATION, lambda current: self.on_relation(current), 1)

    def on_relation(self, machine):
        self.calls += (("relation", machine.mu.reg_read(UC_X86_REG_ECX),
                        machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)),)
        return self.answer

    def run(self, case):
        """Plant the record and the local player, then call FUN_00479ca0 with the record."""
        machine = self.machine
        record = machine.alloc(BLOCK_SIZE + 16)
        data = bytearray(fill(BLOCK_SIZE, 0x2A))
        for offset, word in ((RECORD_WORD_OFF, OTHER_WORD), (RECORD_ID_OFF, case.record_id)):
            data[offset:offset + 4] = (word & MASK32).to_bytes(4, "little")
        machine.mu.mem_write(record, bytes(data))

        local = 0
        if case.has_local:
            local = machine.alloc(BLOCK_SIZE + 16)
            player = bytearray(fill(BLOCK_SIZE, 0x5A))
            for offset, word in ((LOCAL_WORD_OFF, OTHER_WORD), (LOCAL_ID_OFF, case.local_id)):
                player[offset:offset + 4] = (word & MASK32).to_bytes(4, "little")
            machine.mu.mem_write(local, bytes(player))
        machine.w32(LOCAL_PLAYER_GLOBAL, local)

        self.calls = ()
        self.answer = case.answer
        record_before = bytes(machine.read(record, BLOCK_SIZE))
        local_before = bytes(machine.read(local, BLOCK_SIZE)) if local else b""
        eax = machine.call(FUNC, ecx=0 if case.null_record else record, edx=INCOMING_EDX, limit=1000,
                           regs={"ebx": INCOMING_EBX, "esi": INCOMING_ESI, "edi": INCOMING_EDI,
                                 "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "record": record,
            "local": local,
            "record_before": record_before,
            "local_before": local_before,
            "calls": self.calls,
            "eax": eax,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "record_after": bytes(machine.read(record, BLOCK_SIZE)),
            "local_after": bytes(machine.read(local, BLOCK_SIZE)) if local else b"",
        }


# No stack words of its own and one it takes back: the stack ends where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def asked_ids(case, got, mutation=None):
    """The two ids the relation is asked with: the local player's own — or -1 when there is none —
    and that record's."""
    if case.null_record:
        return None, None
    if not case.has_local:
        mine = 0 if mutation == "no_local_player_is_zero" else NO_LOCAL_ID
    elif mutation == "local_id_from_the_wrong_offset":
        mine = OTHER_WORD
    else:
        mine = case.local_id
    theirs = (OTHER_WORD if mutation == "record_id_from_the_wrong_offset" else case.record_id) & MASK32
    return mine, theirs


def model(case, got, mutation=None):
    """What it does: 0 for a null record; otherwise the relation's answer, asked with the local
    player's id and this record's under the mask. ESI goes back and nothing is written."""
    stops = case.null_record or mutation == "null_record_goes_on"
    if mutation == "null_record_answers_one":
        stops = False

    mine, theirs = asked_ids(case, got, mutation)
    # One that never asks the relation is caught here even for a record with no local player.
    asks = not stops and not (mutation == "local_player_skipped" and not case.null_record)
    calls = (("relation", mine, theirs, 2 if mutation == "mask_is_two" else MASK),) if asks else ()

    answer = 0 if stops else (1 if mutation == "answer_clobbered" else case.answer)
    return {
        "calls": calls,
        "eax": answer,
        "ecx": mine if mine is not None else (0 if case.null_record else got["ecx"]),
        "edx": theirs if theirs is not None else INCOMING_EDX,
        "ebx": INCOMING_EBX,
        "esi": INCOMING_ESI if mutation != "esi_not_restored" else (case.record_id & MASK32),
        "edi": INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
        "eip": emu.RET_MAGIC,
        "record_after": got["record_before"],
        "local_after": got["local_before"],
    }


MUTATIONS = (
    "null_record_answers_one", "null_record_goes_on", "local_player_skipped",
    "no_local_player_is_zero", "local_id_from_the_wrong_offset", "record_id_from_the_wrong_offset",
    "mask_is_two", "answer_clobbered", "esi_not_restored", "stack_imbalanced",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "record_after",
        "local_after")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={_short(got[key])} want={_short(want[key])}")
    return None


def _short(value):
    """A value's ends, so a block difference still reads on one line."""
    if isinstance(value, (bytes, bytearray)):
        head, tail = bytes(value[:8]).hex(), bytes(value[-8:]).hex()
        return f"<{len(value)} bytes {head}...{tail}>"
    return repr(value)


def fixed_cases():
    """The bit set and not set, a record with no local player behind it, ids that are addresses or
    negative, and a null record."""
    return (
        Case(),                                       # the relation answers the mask: squelched
        Case(answer=0),                               # and 0 when the bit is not there
        Case(record_id=0),                            # a record whose id is none
        Case(record_id=MASK32),                       # one read as negative
        Case(local_id=0),                             # a local player with no id
        Case(has_local=False),                        # no local player at all: it asks with -1 anyway
        Case(has_local=False, answer=0),
        Case(has_local=False, record_id=MASK32),
        Case(null_record=True),                       # a null record answers 0 and asks nothing
        Case(null_record=True, has_local=False),
    )


def random_case(rng):
    return Case(
        record_id=rng.choice((0, 1, MASK32, rng.getrandbits(32))),
        has_local=rng.random() < 0.8,
        local_id=rng.choice((0, 1, NO_LOCAL_ID, rng.getrandbits(32))),
        answer=rng.choice((MASK, 0, rng.getrandbits(32))),
        null_record=rng.random() < 0.2,
    )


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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} roster_relation_4")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
