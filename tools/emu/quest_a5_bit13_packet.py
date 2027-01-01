# SPDX-License-Identifier: GPL-3.0-or-later
r"""quest_a5_bit13_packet against game.exe (FUN_0058de30).

    cd tools/emu
    .venv/bin/python -u quest_a5_bit13_packet.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0058de30

FUN_0058de30 (0x58de30..0x58de9e, 111 bytes). One of the passes over the
players when Baal dies (quests-act5.md's "Baal's death" section): a player
whose quest 0x28 carries bit 13 is told and its interact cleared. ECX the
unit (its +0x6D byte is the difficulty), EDX the object; one stack word,
RET 4:

    pdata = PLAYER_DATA(obj)               ; FUN_006221a0 on the pushed EDX
    flags = pdata[0x10 + 4 * unit[+0x6d]]
    if QUEST_BIT_TEST(flags, 0x28, 0xd):   ; FUN_0065c310, three words
        client = GET_CLIENT(obj, "0x6e1af0", 0x1d8)   ; FUN_005531c0, ret 4
        SEND_PKT(client, {0x5d, 0x24, 0x02, 0, 0, 0}) ; built on the frame,
                                            ; FUN_0053d710, plain ret
        UNIT_EVENT(obj, 0x53)              ; FUN_00553380, ret 4; interact cleared
    return 0

The observables are the ordered call log — each callee's pointers, stack
words and the six payload bytes — and EAX (0 on either path). A case varies
the object pointer, the difficulty byte, the four flag words, the bit-test
answer and the client answer; each of the eight mutants diverges on one of
the fixed cases (the self-check below proves it) and is caught at the
default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x58DE30
NAME = "quest_a5_bit13_packet"
PLAYER_DATA = 0x6221A0                   # the object's data; ret 4
QUEST_BIT_TEST = 0x65C310                # (flags word, quest, bit); three words
GET_CLIENT = 0x5531C0                    # the unit and a file string; ret 4
SEND_PKT = 0x53D710                      # fastcall ECX a client, EDX the bytes
UNIT_EVENT = 0x553380                    # (the unit, an event); ret 4
CLIENT_FILE = 0x6E1AF0                   # the source-file string's address
CLIENT_WORD = 0x1D8                      # the source line pushed above it
QUEST_ID = 0x28                          # the quest whose bit 13 is tested
BIT_NUM = 0x0D                           # the bit itself
EVENT_ID = 0x53                          # the interact-cleared event
PAYLOAD = bytes((0x5D, 0x24, 0x02, 0x00, 0x00, 0x00))
CALL_LIMIT = 200_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
M32 = 0xFFFF_FFFF
UNIT_PLANT_BYTES = 0x100                 # the unit allocation inside Rig


# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("lookup_arg_from_ecx", 0x58DE3A, 0x56, 0x57),     # the data lookup gets the unit
    ("diff_byte_offset", 0x58DE45, 0x6D, 0x6C),        # the difficulty byte is read at +0x6c
    ("flags_base_offset", 0x58DE49, 0x10, 0x14),       # the flag words start at +0x14
    ("bit_number_wrong", 0x58DE4B, 0x0D, 0x0C),        # bit 12 is tested
    ("quest_id_wrong", 0x58DE4D, 0x28, 0x29),          # quest 0x29 is tested
    ("gate_inverted", 0x58DE56, 0x74, 0x75),           # the packet goes when the bit is clear
    ("pkt_opcode_wrong", 0x58DE7A, 0x5D, 0x5C),        # the payload's opcode moves
    ("unit_event_wrong", 0x58DE8A, 0x53, 0x54),        # a different event is raised
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


# A case is (obj, diff, flags, bit, client): the object pointer handed to
# EDX, the difficulty byte planted at unit +0x6d (a decoy sits at +0x6c), the
# four flag words at pdata +0x10..+0x1c, what the bit test answers and what
# GET_CLIENT answers.

def plan(case):
    """The ordered call log; EAX is 0 on either path."""
    obj, diff, flags, bit, _client = case
    events = [
        ("pdata", obj & M32),
        ("bit_test", flags[diff] & M32, QUEST_ID, BIT_NUM),
    ]
    if bit:
        events.append(("get_client", obj & M32, CLIENT_FILE, CLIENT_WORD))
        events.append(("send_pkt", _client & M32, PAYLOAD))
        events.append(("unit_event", obj & M32, EVENT_ID))
    return events, 0


class Rig:
    """One emulator; the five callees are recorders. The unit and pdata
    allocations live here; their contents are planted per run."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.bit_answer = 0
        self.client_answer = 0
        self.unit = machine.alloc(UNIT_PLANT_BYTES)
        self.pdata = machine.alloc(0x100)
        machine.hook(PLAYER_DATA, self.on_pdata, 1)
        machine.hook(QUEST_BIT_TEST, self.on_bit_test, 3)
        machine.hook(GET_CLIENT, self.on_get_client, 1)
        machine.hook(SEND_PKT, self.on_send_pkt, 0)
        machine.hook(UNIT_EVENT, self.on_unit_event, 1)

    def on_pdata(self, machine):
        self.log.append(("pdata", machine.arg(0)))
        return self.pdata

    def on_bit_test(self, machine):
        self.log.append(("bit_test", machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.bit_answer

    def on_get_client(self, machine):
        self.log.append(("get_client", machine.mu.reg_read(UC_X86_REG_ECX) & M32,
                         machine.mu.reg_read(UC_X86_REG_EDX) & M32,
                         machine.arg(0)))
        return self.client_answer

    def on_send_pkt(self, machine):
        edx = machine.mu.reg_read(UC_X86_REG_EDX)
        self.log.append(("send_pkt", machine.mu.reg_read(UC_X86_REG_ECX) & M32,
                         bytes(machine.mu.mem_read(edx, len(PAYLOAD)))))
        return 0

    def on_unit_event(self, machine):
        self.log.append(("unit_event", machine.arg(0),
                         machine.mu.reg_read(UC_X86_REG_EDX) & M32))
        return 0


def verify(rig, case):
    """One real call against the model. The unit's two bytes and the pdata
    flag words are planted per run; nothing else is written here."""
    machine = rig.machine
    obj, diff, flags, bit, _client = case
    want_log, want_eax = plan(case)
    machine.w32(rig.unit + 0x6C, ((diff & 0xFF) << 8) | ((diff + 1) & 0xFF))
    for index, word in enumerate(flags):
        machine.w32(rig.pdata + 0x10 + index * 4, word)
    rig.log = []
    rig.bit_answer = bit
    rig.client_answer = _client
    answer = machine.call(FUNC, 0x5A5A_0001, ecx=rig.unit, edx=obj, limit=CALL_LIMIT)

    if rig.log != want_log:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want_log}")
    if answer & M32 != want_eax:
        raise CaseFailure(f"EAX came back {answer & M32:#x}, want {want_eax:#x}")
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


OBJ_RANGE = 0x1000_0000                  # the object pointer stays off the allocations

def make_case(rng):
    obj = rng.randrange(OBJ_RANGE, 0x7000_0000)
    diff = rng.randrange(3)
    flags = tuple(rng.randrange(1 << 24, 1 << 32) for _ in range(4))
    bit = rng.choice((0, 1))
    client = rng.randrange(OBJ_RANGE, 0x7000_0000)
    return (obj, diff, flags, bit, client)


# The two paths (the bit clear, the bit set) with different plants each time:
# every mutant reads a plant or writes a constant its own way, so each
# diverges on one of these (fixed cases first so `--count 1` reaches each
# catch).
FIXED = [
    (0x2A00_0001, 0, (0x1111_1111, 0x2222_2222, 0x3333_3333, 0x4444_4444),
     0, 0x5A5A_5A5A),
    (0x2B00_0002, 1, (0x5555_5555, 0x6666_6666, 0x7777_7777, 0x8888_8888),
     1, 0x6B6B_6B6B),
    (0x2C00_0003, 2, (0x9999_9999, 0xAAAA_AAAA, 0xBBBB_BBBB, 0xCCCC_CCCC),
     1, 0x7C7C_7C7C),
    (0x2D00_0004, 1, (0x1357_9BDF, 0x2468_ACE0, 0x0F1E_2D3C, 0x4B5A_6978),
     0, 0x8D8D_8D8D),
    (0x2E00_0005, 0, (0xDECADE_F00D, 0xFEED_FACE, 0x0123_4567, 0x89AB_CDEF),
     1, 0x9E9E_9E9E),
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
    parser.add_argument("--seed", type=int, default=20261230)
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