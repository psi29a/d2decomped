# SPDX-License-Identifier: GPL-3.0-or-later
r"""pkt_ab_heal against game.exe (FUN_0045f120).

    cd tools/emu
    .venv/bin/python -u pkt_ab_heal.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0045f120

FUN_0045f120 (0x45f120..0x45f188, 105 bytes). net-packets.md's S->C 0xab heal
handler: ECX a packet — +1 u8 the unit type, +2 u32 the id, +6 u8 life / 128 —
plain ret. It:

    unit = client_unit_find(id, type)                ; FUN_00463990, plain ret
    if !unit: return                                 ; EAX stays 0
    if unit == client_player_bno(): return           ; FUN_00463de0; EAX the bno
    flag = ([unit+0xc4] >> 9) & 1                    ; the bit equipment-check gates on
    if flag: return                                  ; EAX the bit's value, 1
    if [unit] == 1:                                  ; a monster (type 1)
        set_stat(unit, 6, life << 8, 0)              ; FUN_00627260, ret 0x10; EAX its answer
    else:                                            ; a player: the party bar
        party_life(id, (life * 100) >> 7)            ; FUN_0047a690; EAX its answer

The observables are the ordered call log — the finder's id and type, the bno
call, the stat quad (unit, 6, life << 8, 0) or the party pair (id, percent) —
and EAX on every path, including the three early returns that carry the
finder's 0, the bno answer and the tested bit. A case varies the packet's type,
id and life byte, whether the finder answers a unit, whether that unit is the
client player's own, the flag word planted at +0xc4 and its type word; each of
the eight mutants diverges on one of the fixed cases (the self-check below
proves it) and is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x45F120
NAME = "pkt_ab_heal"
FIND = 0x463990                         # client_unit_find(ECX the id, EDX the type); plain ret
BNO = 0x463DE0                          # client_player_bno; no args, plain ret
STAT = 0x627260                         # (unit, stat, value, flag); ret 0x10
PARTY = 0x47A690                        # (ECX the id, EDX the percent); plain ret
CALL_LIMIT = 200_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
M32 = 0xFFFF_FFFF
PKT_SIZE = 8                            # the 7 bytes net-packets.md lists, plus slack
UNIT_SIZE = 0x200
BNO_OTHER = 0x1357_2468                 # an answer that is no allocation's address
STAT_ANSWER = 0x5A5A_0001               # what the stat setter answers
PARTY_ANSWER = 0xA5A5_0002              # what the party-life bar answers

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("type_slot_moved", 0x45F12B, 0x01, 0x02),       # the type comes from +2, the id's first byte
    ("id_slot_moved", 0x45F12E, 0x02, 0x06),         # the id comes from +6, the life byte
    ("own_check_inverted", 0x45F141, 0x74, 0x75),    # jne instead of je on the bno
    ("flag_bit_wrong", 0x45F14B, 0x09, 0x08),        # tests bit 8 of +0xc4, not bit 9
    ("and_mask_wrong", 0x45F14E, 0x01, 0x02),        # ands bit 10's place, not bit 9's
    ("type_compare_zero", 0x45F153, 0x01, 0x00),     # the monster test compares against 0
    ("stat_number_wrong", 0x45F15E, 0x06, 0x07),     # sets stat 7
    ("percent_shift_wrong", 0x45F17D, 0x07, 0x06),   # shifts the percent right by 6
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


# A case is (pkt_type, pkt_id, life, find_null, own, flags, monster): the
# packet's type byte and id word and its life/128 byte; whether client_unit_find
# answers a unit at all; whether that unit is the client player's own; the flag
# word planted at the unit's +0xc4; and whether its type word is 1.

def plan(case, unit):
    """(call log, EAX) for a case; every path ends with an answer. The stat
    entry names this run's unit allocation."""
    pkt_type, pkt_id, life, find_null, own, flags, monster = case
    log = [("find", pkt_id & M32, pkt_type)]
    if find_null:
        return log, 0
    log.append(("bno",))
    if own:
        return log, unit                      # the run ends on the bno's answer
    if (flags >> 9) & 1:
        return log, 1
    if monster:
        return log + [("stat", unit, 6, (life << 8) & M32, 0)], STAT_ANSWER
    return log + [("party", pkt_id & M32, (life * 100) >> 7)], PARTY_ANSWER


class Rig:
    """One emulator; the finder, the bno and the two setters are recorders."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.find_answer = 0
        self.bno_answer = BNO_OTHER
        machine.hook(FIND, self.on_find, 0)
        machine.hook(BNO, self.on_bno, 0)
        machine.hook(STAT, self.on_stat, 4)
        machine.hook(PARTY, self.on_party, 0)

    def on_find(self, machine):
        entry = ("find",
                 machine.mu.reg_read(UC_X86_REG_ECX) & M32,
                 machine.mu.reg_read(UC_X86_REG_EDX) & M32)
        self.log.append(entry)
        return self.find_answer

    def on_bno(self, machine):
        self.log.append(("bno",))
        return self.bno_answer

    def on_stat(self, machine):
        self.log.append(("stat", machine.arg(0), machine.arg(1),
                         machine.arg(2), machine.arg(3)))
        return STAT_ANSWER

    def on_party(self, machine):
        self.log.append(("party",
                         machine.mu.reg_read(UC_X86_REG_ECX) & M32,
                         machine.mu.reg_read(UC_X86_REG_EDX) & M32))
        return PARTY_ANSWER


def verify(rig, case):
    """One real call against the model. The packet and the unit are planted per
    run; nothing else is written here."""
    pkt_type, pkt_id, life, find_null, own, flags, monster = case
    machine = rig.machine
    packet = machine.alloc(PKT_SIZE)
    machine.mu.mem_write(packet + 1, bytes([pkt_type & 0xFF]))
    machine.w32(packet + 2, pkt_id)
    machine.mu.mem_write(packet + 6, bytes([life & 0xFF]))
    unit = 0 if find_null else machine.alloc(UNIT_SIZE)
    if unit:
        machine.w32(unit, 1 if monster else 0)
        machine.w32(unit + 0xC4, flags)
    want_log, want_eax = plan(case, unit)
    rig.log = []
    rig.find_answer = unit
    rig.bno_answer = unit if own else BNO_OTHER
    answer = machine.call(FUNC, ecx=packet, limit=CALL_LIMIT)

    if rig.log != want_log:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want_log}")
    if answer & M32 != want_eax & M32:
        raise CaseFailure(f"EAX came back {answer & M32:#x}, want {want_eax & M32:#x}")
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


def run_case(exe, case, rig=None):
    """Call once and check against the model."""
    if rig is None:
        rig = Rig(exe)
    verify(rig, case)


FLAGS_PLANTS = (0x0000_0000, 0x0000_0100, 0x0000_0400, 0x0000_0500,
                0x0000_0200, 0x8000_0000)


def make_case(rng):
    return (rng.choice((0, 0, 1, 7)),                   # the packet's type byte
            rng.choice((0x0000_0023, 0x0040_0064, 0xDEAD_BEEF,
                        rng.getrandbits(32))),          # the id word at +2
            rng.choice((0, 1, 64, 100, 127, 128, 255)),  # the life/128 byte at +6
            rng.choice((0, 0, 0, 1)),                   # a null find
            rng.choice((0, 0, 0, 1)),                   # the client player's own unit
            rng.choice(FLAGS_PLANTS),                   # the flag word at +0xc4
            rng.choice((0, 1)))                         # the unit's type word


# One case per path and every mutant's divergence: a player's party bar, a
# monster's stat write, a null find, the client's own unit, and a unit whose
# flags carry bits 8 and 10 but not the tested bit 9 (both flag mutants leave
# it, the stock code runs on). Fixed cases first so `--count 1` reaches each
# catch.
FIXED = [
    (0, 0x0040_0023, 64, 0, 0, 0x0000_0000, 0),        # a player: the party bar at 50
    (1, 0x0000_0064, 128, 0, 0, 0x0000_0200, 1),       # a monster: stat 6 = 0x8000
    (0, 0x0000_0023, 12, 1, 0, 0x0000_0000, 0),        # the finder answers nothing
    (1, 0x0000_0064, 200, 0, 1, 0x0000_0200, 1),       # the client player's own unit
    (1, 0x0000_0064, 90, 0, 0, 0x0000_0500, 1),        # bits 8 and 10, bit 9 clear: runs on
]


def probe(exe, address, broken, case):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. A mutant that faults has diverged too."""
    mrig = Rig(exe)
    mrig.machine.mu.mem_write(address, bytes([broken]))
    try:
        run_case(exe, case, rig=mrig)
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

    made = 0
    for case in FIXED:
        try:
            run_case(exe, case, rig=rig)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        case = make_case(rng)
        try:
            run_case(exe, case, rig=rig)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for case in FIXED:                     # fixed cases first, so --count 1
                if probe(exe, address, broken, case):   # reaches it
                    caught = True
                    break
            if not caught:       # no fixed case sees it; random probes must
                index = 0
                while not caught and index < 60:
                    if probe(exe, address, broken,
                             make_case(random.Random(args.seed + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} at {address:08x} survived every case")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()