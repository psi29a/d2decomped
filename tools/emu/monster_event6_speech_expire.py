# SPDX-License-Identifier: GPL-3.0-or-later
r"""monster_event6_speech_expire against game.exe (FUN_005a7f00).

    cd tools/emu
    .venv/bin/python -u monster_event6_speech_expire.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 005a7f00

FUN_005a7f00 (0x5a7f00..0x5a7f62, 99 bytes; slot 6 of the unit event table
0x6e2490 per monster-ai.md, and draw.cpp's "0x580b70, 0x5a7f00: a player's
line, a monster's, over at its frame"). Custom convention: ECX a record, EDX a
container, two stack words it never reads, RET 8. It:

    if the container is null: return
    node = [container+0xa4]; if null: return
    if deref_second_dword(node) (FUN_006611D0, ret 4; the node's +4 word,
       its expiry frame) <= [record+0xa8]:
        free_word([record+0x1c], node)              ; FUN_006611A0, ret 8
        [container+0xa4] = 0
        cleanup(container)                          ; FUN_0064C040, ret 4
        [container+0xc4] |= 0x100
    else:
        dispatch(record, container, the expiry word, event type 6, 0, 0)
                                                    ; FUN_005417D0, ret 0x10

The observables are the ordered call log - what each hooked callee is handed,
the frame addresses being deterministic under machine.call's fixed stack - the
word left at container+0xc4 and EAX. The run returns to the sentinel with ESP
at its base: this function's RET 8 consumes its two words and each hooked
callee emulates its own ret N cleanup.

Eight mutants - the expiry slot read from +8, the record word read from +0xb0,
the comparison turned to jbe, the free's word read from +0x18 instead of the
record's +0x1c, the cleared node slot moved up a word, the flag bit widened to 0x200,
the event type bumped to 7 and the dispatch's container taken from +0xa8 -
each diverge on one of the five fixed cases (the self-check below proves it)
and are caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EDX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x5A7F00
NAME = "monster_event6_speech_expire"
DEREF = 0x6611D0                        # (the node on the stack); ret 4
FREE_WORD = 0x6611A0                    # ([record+0x1c], the node); ret 8
CLEANUP = 0x64C040                      # (the container on the stack); ret 4
DISPATCH = 0x5417D0                     # (record, container, expiry, type, 0, 0); ret 0x10
NODE_SLOT = 0xA4                        # the container's node pointer
FLAG_BIT = 0x100                        # the bit set at container+0xc4
EVENT_TYPE = 6
CALL_LIMIT = 4_000_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
# Two stack words: the return slot sits at BASE-12, and the prologue pushes
# three registers below it. The records are allocated per run; their addresses
# are handed to the plan through the rig.

RECORD_WORD = 0x1234_5600               # [record+0xa8], the frame compared against
FREE_ARG = 0xABCD_0001                  # [record+0x1c], the free's first argument
FLAG_PLANT = 0xFFFF_FCFF                # container+0xc4 before the run: bits 8 and 9 clear
DECOY_NODE = 0xDEAD_0002                # planted at container+0xa8, never read by stock code

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("node_slot_moved", 0x5A7F0D, 0xA4, 0xA8),           # reads [container+0xa8]
    ("record_word_slot_down", 0x5A7F1D, 0xA8, 0xB0),     # reads [record+0xb0]
    ("comparison_inverted", 0x5A7F21, 0x77, 0x76),       # jbe instead of ja
    ("free_word_from_plus_eighteen", 0x5A7F25, 0x1C, 0x18),   # reads [record+0x18]
    ("cleared_slot_up", 0x5A7F30, 0xA4, 0xA8),           # clears [container+0xa8]
    ("flag_bit_widened", 0x5A7F44, 0x01, 0x02),          # ors 0x200 instead of 0x100
    ("event_type_bumped", 0x5A7F53, 0x06, 0x07),         # dispatches type 7
    ("dispatch_container_from_record", 0x5A7F55, 0xD6, 0xD3),   # EDX becomes EBX
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


M32 = 0xFFFFFFFF

# A case is (container_null, node_null, expiry). The records and their fields
# are planted per run; the expiry is what the node's +4 word holds.


def plan(case):
    """The ordered call log for (container_null, node_null, expiry); a null
    container or node runs nothing at all."""
    container_null, node_null, expiry = case
    if container_null or node_null:
        return []
    log = [("deref", "node")]
    if expiry <= RECORD_WORD:
        return log + [("free", "node"), ("cleanup", "container")]
    return log + [("dispatch", expiry, EVENT_TYPE)]


class Rig:
    """One emulator; the four callees are recorders that answer with plants."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.expiry = 0
        self.node = 0
        self.record = 0
        self.container = 0
        machine.hook(DEREF, self._deref, 1)
        machine.hook(FREE_WORD, self._free_word, 2)
        machine.hook(CLEANUP, self._cleanup, 1)
        machine.hook(DISPATCH, self._dispatch, 4)

    def _ecx(self, machine):
        return machine.mu.reg_read(UC_X86_REG_ECX) & M32

    def _deref(self, machine):
        who = "node" if machine.arg(0) == self.node else machine.arg(0)
        self.log.append(("deref", who))
        return self.expiry

    def _free_word(self, machine):
        word = machine.arg(0)          # the last push is the record's +0x1c word
        node = machine.arg(1)
        if word == FREE_ARG and node == self.node:
            self.log.append(("free", "node"))
        else:
            self.log.append(("free", node, word))
        return 0

    def _cleanup(self, machine):
        arg = machine.arg(0)
        who = "container" if arg == self.container else arg
        self.log.append(("cleanup", who))
        return 0

    def _dispatch(self, machine):
        ecx = self._ecx(machine)
        edx = machine.mu.reg_read(UC_X86_REG_EDX) & M32
        event_type = machine.arg(0)    # the pushes: 6, the expiry word, 0, 0
        expiry = machine.arg(1)
        if ecx == self.record and edx == self.container:
            self.log.append(("dispatch", expiry, event_type))
        else:
            self.log.append(("dispatch", expiry, event_type, ecx, edx))
        return 0


def verify(rig, case):
    """One real call against the model. The records and their fields are
    planted; nothing else is written here."""
    machine = rig.machine
    container_null, node_null, expiry = case
    container = 0 if container_null else machine.alloc(0x200)
    record = machine.alloc(0x200)
    node = 0 if node_null else machine.alloc(0x100)
    rig.log.clear()
    rig.expiry = expiry
    rig.node = node
    rig.record = record
    rig.container = container
    want_log = plan(case)
    machine.w32(record + 0xA8, RECORD_WORD)
    machine.w32(record + 0x1C, FREE_ARG)
    if container:
        machine.w32(container + 0xC4, FLAG_PLANT)
        machine.w32(container + NODE_SLOT, node)
        machine.w32(container + 0xA8, DECOY_NODE)
    if node:
        machine.w32(node + 4, expiry)
    machine.call(FUNC, 0x1111_0001, 0x2222_0002, ecx=record, edx=container,
                 limit=CALL_LIMIT)
    if rig.log != want_log:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want_log}")
    if container and not node_null and expiry <= RECORD_WORD:
        got_flag = machine.r32(container + 0xC4)
        if got_flag != (FLAG_PLANT | FLAG_BIT):
            raise CaseFailure(f"container+0xc4 came back {got_flag:#x}, "
                              f"want {FLAG_PLANT | FLAG_BIT:#x}")
        if machine.r32(container + NODE_SLOT) != 0:
            raise CaseFailure("the node slot was not cleared")
        if machine.r32(container + 0xA8) != DECOY_NODE:
            raise CaseFailure("the decoy at container+0xa8 moved")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & M32
    if eax != 0:
        raise CaseFailure(f"EAX came back {eax:#x}, want 0")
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


def make_case(rng):
    return (rng.choice((0, 0, 0, 1)),                # a null container
            rng.choice((0, 0, 0, 1)),                # a null node
            rng.choice((0, 1, RECORD_WORD - 1, RECORD_WORD, RECORD_WORD + 1,
                        0xFFFF_FFFF)))               # the expiry frame


# The drop, the boundary on both sides, a null node and a null container: each
# mutant diverges on one of them (fixed cases first so `--count 1` reaches each
# catch).
FIXED = [
    (0, 0, RECORD_WORD - 1),    # the line is over at its frame: dropped
    (0, 0, RECORD_WORD),        # equal frames still drop it
    (0, 0, RECORD_WORD + 1),    # one frame past: deferred to the dispatch
    (0, 1, RECORD_WORD - 1),    # no node: nothing runs
    (1, 0, RECORD_WORD - 1),    # no container: nothing runs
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