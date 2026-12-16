# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's roster life byte getter, FUN_0047a6b0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u roster_life_byte.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0047a6b0

FUN_0047a6b0 (`roster_life_byte`) takes the player id in ECX and a plain
`RET` (the PUSH ESI / PUSH EDI prologue is restored by the matching pops):
roster_find (FUN_004792e0, the id in both ECX and EDX) looks the record up,
client_player (FUN_00463dd0, no arguments) gives the local player whose
+0xc is the local id (-1 when there is no client), and the answer is the
record's +0x14 dword — the party life bar word that FUN_0047a690
(`roster_set_life`) writes and cursor-units.md:774 scales by 128/100 —
except that the local player's own id gives 0, and so does an id with no
record. roster_field_14 (FUN_0047a150) reads the same +0x14 word but has no
local-player check; measured side by side 2026-12-16. The callers are
`player_name_label` (FUN_00452af0) at 0x452b71 and `pet_owner_label`
(FUN_00452c70) at 0x452cc3.

The oracle hooks the two callees, hands the entry a record block and a
player block of distinguishable words, and checks the call order, the
returned dword, the preserved ESI/EDI and the ESP the plain `RET` settles
on. The mutants drop the local check, read the local id or the life word
from the wrong offset, treat a null client's id as 0 instead of -1, skip
the absent-record check, or miss the EDX passthrough.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x47A6B0
FIND = 0x4792E0                        # roster_find: ECX the id, EDX the id
PLAYER = 0x463DD0                      # client_player: no arguments
BLOCK_SIZE = 0x20
ENTRY_LOCAL_ID_OFF = 0xC               # the player's own id
ENTRY_ALT_OFF = 0x10                   # a distinguishable word beside the life word
LIFE_OFF = 0x14                        # the party life bar word
ENTRY_ALT = 0xAAAA1000
PLAYER_ALT = 0xBBBB1000
ESI_KEEP = 0x5E5E5E5E
EDI_KEEP = 0x7E7E7E7E


class CaseFailure(Exception):
    pass


class Case:
    """One call: the id, the record block (0 for none) and the player block (0 for none)."""

    def __init__(self, id_, entry, player, life, local_id):
        self.id = id_ & 0xFFFFFFFF
        self.entry = entry
        self.player = player
        self.life = life & 0xFFFFFFFF
        self.local_id = local_id & 0xFFFFFFFF


class World:
    """Stands in for the two callees: records their arguments; the blocks are pre-written."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []                # one tuple per hooked call
        machine.hook(FIND, self._find, 0)
        machine.hook(PLAYER, self._player, 0)

    def _find(self, e):
        self.calls.append(("find", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                           e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF))
        return self.machine.case.entry if self.machine.case else 0

    def _player(self, e):
        self.calls.append(("player",))
        return self.machine.case.player if self.machine.case else 0


def make_blocks(machine, case):
    entry = 0
    if case.entry:
        entry = machine.alloc(BLOCK_SIZE)
        machine.mu.mem_write(entry, (bytes().join(
            (0xC0DE0000 + off).to_bytes(4, "little") for off in range(0, BLOCK_SIZE, 4))))
        machine.w32(entry + ENTRY_ALT_OFF, ENTRY_ALT)
        machine.w32(entry + LIFE_OFF, case.life)
    player = 0
    if case.player:
        player = machine.alloc(BLOCK_SIZE)
        machine.mu.mem_write(player, (bytes().join(
            (0xC0DE0000 + off).to_bytes(4, "little") for off in range(0, BLOCK_SIZE, 4))))
        machine.w32(player + ENTRY_LOCAL_ID_OFF, case.local_id)
        machine.w32(player + ENTRY_ALT_OFF, PLAYER_ALT)
        machine.w32(player + LIFE_OFF, (case.life + 1) & 0xFFFFFFFF)
    case.entry, case.player = entry, player
    return case


def model(case, claim=None):
    """The (call log, EAX) the entry produces: computed from the case alone."""
    calls = [("find", case.id, 0 if claim == "edx_passthrough_wrong" else case.id),
             ("player",)]
    local = 0 if claim == "null_player_id_zero" and case.player == 0 else (
        case.local_id if case.player else 0xFFFFFFFF)
    if claim == "local_id_offset_wrong" and case.player:
        local = PLAYER_ALT
    if claim == "local_check_dropped":
        local = (local + 1) & 0xFFFFFFFF          # the comparison no longer matches
    if case.id == local:
        return calls, 0
    eax = case.life
    if case.entry == 0:
        if claim == "entry_null_dropped":
            return calls, 0x1234                  # the absent record still "reads"
        return calls, 0
    if claim == "field_offset_wrong":
        eax = ENTRY_ALT
    return calls, eax


CLAIMS = (
    "local_check_dropped",
    "local_id_offset_wrong",
    "null_player_id_zero",
    "entry_null_dropped",
    "field_offset_wrong",
    "edx_passthrough_wrong",
)


def fixed_cases(machine):
    # A: a record and another player: the life word comes back
    a = Case(0x1234, 1, 1, 0xBB, 0x5678)
    # B: the id is the local player's: 0 even with a record
    b = Case(0x1234, 1, 1, 0xBB, 0x1234)
    # C: no record for a foreign id: 0
    c = Case(0x1234, 0, 1, 0xBB, 0x5678)
    # D: no client and id 0: the -1 sentinel is not 0, the record answers
    d = Case(0, 1, 0, 0xCC, 0)
    # E: no client and the -1 id: the sentinel path gives 0
    e = Case(0xFFFFFFFF, 0, 0, 0xDD, 0)
    return [make_blocks(machine, x) for x in (a, b, c, d, e)]


def random_cases(rng, count, machine):
    cases = []
    for _ in range(count):
        id_ = 0 if rng.random() < 0.1 else rng.randrange(1, 0x7FFFFFFF)
        if rng.random() < 0.3:
            id_ = 0xFFFFFFFF
        local_id = id_ if rng.random() < 0.3 else rng.randrange(1, 0x7FFFFFFF)
        case = Case(id_, 1 if rng.random() < 0.6 else 0,
                    1 if rng.random() < 0.7 else 0,
                    rng.getrandbits(32), local_id)
        cases.append(make_blocks(machine, case))
    return cases


def describe(case):
    return (f"id={case.id:#x} entry={case.entry:#x} player={case.player:#x} "
            f"life={case.life:#x} local={case.local_id:#x}")


def verify(machine, world, case, entry_sp, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.calls = []
    machine.case = case
    before = []
    for block in (case.entry, case.player):
        if block:
            before.append((block, machine.read(block, BLOCK_SIZE)))
    eax = machine.call(ADDR, ecx=case.id, regs={"esi": ESI_KEEP, "edi": EDI_KEEP}, limit=200)
    want = model(case, claim)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the call did not return")
    if world.calls != want[0]:
        raise CaseFailure(f"{describe(case)}: calls {world.calls}, model says {want[0]}")
    if eax != want[1]:
        raise CaseFailure(f"{describe(case)}: EAX {eax:#x}, model says {want[1]:#x}")
    for reg, name, keep in ((UC_X86_REG_ESI, "ESI", ESI_KEEP),
                            (UC_X86_REG_EDI, "EDI", EDI_KEEP)):
        got = machine.mu.reg_read(reg) & 0xFFFFFFFF
        if got != keep:
            raise CaseFailure(f"{describe(case)}: {name} {got:#x}, the prologue keeps {keep:#x}")
    for block, image in before:
        if machine.read(block, BLOCK_SIZE) != image:
            raise CaseFailure(f"{describe(case)}: the block at {block:#x} moved")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != entry_sp + 4:
        raise CaseFailure(f"{describe(case)}: ESP {sp:#x}, the plain RET wants {entry_sp + 4:#x}")
    return eax


def main():
    parser = argparse.ArgumentParser(description="the roster life byte getter")
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    machine.case = None
    world = World(machine)
    rng = random.Random(args.seed)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4       # the return word, no argument
    cases = fixed_cases(machine)
    cases += random_cases(rng, max(0, args.count - len(cases)), machine)

    for number, case in enumerate(cases):
        try:
            verify(machine, world, case, entry_sp)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} roster_life_byte")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, world, case, entry_sp, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{ADDR:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
