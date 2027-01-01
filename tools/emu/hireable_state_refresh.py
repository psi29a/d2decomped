# SPDX-License-Identifier: GPL-3.0-or-later
r"""hireable_state_refresh against game.exe (FUN_00493430).

    cd tools/emu
    .venv/bin/python -u hireable_state_refresh.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00493430

FUN_00493430 (0x493430..0x4934a9, 122 bytes). UI/Hireables.cpp's frontier
(ui-hireables-frontier.md's family; the hireling pet-list type 7 lookup and
client_unit_find are the same pair FUN_004934d0 uses). One stack word the
state block; RET 4:

    if [DAT_007beecc] == 2:                 ; the portraits' special mode
        state[+0x18] = 1 ; state[+0x1c] = 0
        FUN_00420290(state)                ; break_cmd_add, RET 4; its answer unused here
    player = client_player()               ; [DAT_007a6a70], runs for real
    found = FUN_00478f20(player, 7, 0)     ; the pet-list lookup, RET 4
    if found != -1: state[+0x18] = 0; return found
    unit = FUN_00463990(-1, 1)             ; client_unit_find: `or ecx,-1` then EDX 1
    if unit == 0: state[+0x18] = 0; return 0
    FUN_00467410(player, unit, 1)          ; pet_colour_set, RET 4
    state[+0x18] = 1 ; state[+0x1c] = 0
    return FUN_00420290(state)             ; the break command's answer

The observables are the ordered call log — each callee's registers and stack
words — EAX (the lookup's answer, zero, or the break answer), and the two
state words it writes. A case varies the mode word against 2, the three
answers and the state sentinels; each of the ten mutants diverges on one of
the fixed cases (the self-check below proves it) and is caught at the default
count and at `--count 1`.

Hook rationale: FUN_00420290 (break_cmd_add), FUN_00478f20 (the pet-list
lookup), FUN_00463990 (client_unit_find) and FUN_00467410 (pet_colour_set)
are recorders because their own behaviour belongs to other claims
(unnamed-frontier.md, net-packets.md); the player global DAT_007a6a70 is
planted so client_player runs for real.

Re-check: Ghidra headless `Disasm 0x493430 0x4934a8`, `XrefsTo 0x493430`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x493430
NAME = "hireable_state_refresh"
MODE_GLOBAL = 0x7BEECC                  # the portraits' state word; 2 is special
PLAYER_GLOBAL = 0x7A6A70                # client_player's home
STATE_SIZE = 0x40                       # the state block; +0x18 and +0x1c are written
FLAG_OFF = 0x18                         # the word cleared or set per path
SECOND_OFF = 0x1C                       # zeroed beside it
PET_TYPE = 7                            # the pet-list type of a hireling
UNIT_TYPE = 1                           # client_unit_find's second argument
COLOUR_VALUE = 1                        # the pet colour value
BREAK = 0x420290                        # break_cmd_add(state); RET 4
FIND = 0x478F20                         # the pet-list lookup; ECX owner, EDX type, stack key; RET 4
UNIT_FIND = 0x463990                    # client_unit_find(ECX id, EDX type); plain ret
COLOUR = 0x467410                       # pet_colour_set(unit, pet, value); RET 4
CALL_LIMIT = 200_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
M32 = 0xFFFF_FFFF
SENTINEL = 0xA5A5_A5A5


# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("portrait_gate_flipped", 0x493442, 0x75, 0x74),     # another mode takes the branch
    ("portrait_value_wrong", 0x493440, 0x02, 0x03),      # the mode compared against 3
    ("find_cmp_inverted", 0x49346B, 0x74, 0x75),         # a found hireling runs on
    ("find_imm_wrong", 0x49346A, 0xFF, 0xFE),            # the miss compared against -2
    ("find_type_wrong", 0x49345D, 0x07, 0x08),           # another pet type is looked up
    ("unit_find_type_wrong", 0x493478, 0x01, 0x02),      # another unit type resolves
    ("unit_id_mask_wrong", 0x49347E, 0xFF, 0xFE),        # the lookup's id loses its low bit
    ("unit_gate_inverted", 0x493486, 0x74, 0x75),        # a resolved unit is dropped
    ("colour_value_wrong", 0x493489, 0x01, 0x00),        # the colour value zeroes
    ("state_flag_wrong", 0x493497, 0x01, 0x00),          # the last run leaves +0x18 clear
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


# A case is (mode_word, found_answer, unit_answer, break_answer): the state word
# against its special value and the three answers the plants and callees give.
# verify() appends the state block's address; plan() models the mode branch, the
# two gates and the stores each path leaves behind.

def plan(case):
    """(call log, EAX, the two state words' wanted values)."""
    mode_word, found, unit, _break_answer, state_ptr = case
    log = []
    flag_second_zero = SENTINEL
    if mode_word == 2:
        log.append(("break_cmd", state_ptr))
        flag_second_zero = 0
    player = PLAYER & M32
    log.append(("find", player, PET_TYPE, 0))
    if (found & M32) != M32:                  # any answer but -1 is a hit
        flag = 0
        return log, found & M32, (flag, flag_second_zero)
    log.append(("unit_find", M32, UNIT_TYPE))
    if unit == 0:
        return log, 0, (0, flag_second_zero)
    log.append(("colour", player, unit & M32, COLOUR_VALUE))
    log.append(("break_cmd", state_ptr))
    return log, _break_answer & M32, (1, 0)


PLAYER = 0x4A5A_5A5C                       # an even pointer shape the `or ecx,-1` arm exposes


class Rig:
    """One emulator; the four callees are recorders. The state block and the
    planted globals live here; their contents are set per run."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.state = machine.put(bytes([0xA5]) * STATE_SIZE)
        self.break_answer = 0
        self.find_answer = 0
        self.unit_answer = 0
        machine.hook(BREAK, self.on_break, 1)
        machine.hook(FIND, self.on_find, 1)
        machine.hook(UNIT_FIND, self.on_unit_find, 0)
        machine.hook(COLOUR, self.on_colour, 1)

    def on_break(self, machine):
        self.log.append(("break_cmd", machine.arg(0)))
        return self.break_answer

    def on_find(self, machine):
        self.log.append(("find", machine.mu.reg_read(UC_X86_REG_ECX) & M32,
                         machine.mu.reg_read(UC_X86_REG_EDX) & M32,
                         machine.arg(0)))
        return self.find_answer

    def on_unit_find(self, machine):
        self.log.append(("unit_find", machine.mu.reg_read(UC_X86_REG_ECX) & M32,
                         machine.mu.reg_read(UC_X86_REG_EDX) & M32))
        return self.unit_answer

    def on_colour(self, machine):
        self.log.append(("colour", machine.mu.reg_read(UC_X86_REG_ECX) & M32,
                         machine.mu.reg_read(UC_X86_REG_EDX) & M32,
                         machine.arg(0)))
        return 0


def verify(rig, case):
    """One real call against the model. The mode word, the player global and
    the state's sentinels are planted per run; nothing else is written here."""
    machine = rig.machine
    _mode_word, _found, _unit, _break_answer = case[:4]
    full = case + (rig.state,)
    want_log, want_eax, (want_flag, want_second) = plan(full)
    machine.w32(MODE_GLOBAL, full[0])
    machine.w32(PLAYER_GLOBAL, PLAYER)
    machine.mu.mem_write(rig.state, bytes([0xA5]) * STATE_SIZE)
    rig.log = []
    rig.break_answer = full[3]
    rig.find_answer = full[1]
    rig.unit_answer = full[2]
    answer = machine.call(FUNC, rig.state, limit=CALL_LIMIT)

    if rig.log != want_log:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want_log}")
    if answer & M32 != want_eax:
        raise CaseFailure(f"EAX came back {answer & M32:#x}, want {want_eax:#x}")
    for off, wanted in ((FLAG_OFF, want_flag), (SECOND_OFF, want_second)):
        got = machine.r32(rig.state + off)
        if got != wanted:
            raise CaseFailure(f"the state word at +{off:#x} holds {got:#x}, "
                              f"want {wanted:#x}")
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
    return (rng.choice((0, 1, 2, 2, rng.randrange(3, 32))),          # the mode word
            rng.choice((-1, -1, -2, rng.randrange(1, 9),             # the lookup's answer
                        rng.randrange(1 << 24, 1 << 32))),
            rng.choice((0, 0, rng.randrange(1, 9),                   # the resolved unit
                        rng.randrange(1 << 24, 1 << 32))),
            rng.randrange(1 << 24, 1 << 32))                         # the break answer


# The mode word on both sides of its gate, a found hireling, the miss with no
# unit and the miss with one: each mutant diverges on one of these (fixed cases
# first so `--count 1` reaches each catch).
FIXED = [
    (2, 5, 9, 0x0B10_5000),        # mode 2 and a found hireling: the branch runs, +0x18 clears
    (0, -1, 0, 0x0C20_6000),       # another mode, the miss and no unit: nothing but the lookups
    (7, -1, 4, 0x0D30_7000),       # the miss with a unit: the colour and the flag set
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