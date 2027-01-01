# SPDX-License-Identifier: GPL-3.0-or-later
r"""skill_cltst40_diablight against game.exe (FUN_004e18f0).

    cd tools/emu
    .venv/bin/python -u skill_cltst40_diablight.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004e18f0

FUN_004e18f0 (0x4e18f0..0x4e1965, 118 bytes). cltst 40 of skill-functions.md
("DiabLight": the selected skill's set-18 slot takes its calc1). ECX an
argument it carries through, EDX a skill id, one stack word; RET 4:

    if EDX < 0 or EDX >= [DAT_00744304 + 0xba0]: return 0   ; the count
    row = [DAT_00744304 + 0xb98] + EDX * 0x23c              ; stride table
    if row == 0: return 0
    node = SKILL_LOOKUP(ECX, ECX)             ; FUN_00620250, ret 4
    if !node: return 0                         ; its answer stands
    value = CALC(row[+0x114], ECX, ECX, EDX, row-word, stack word)
                                              ; FUN_00646ca0 (prgcalc), ret 0x10;
              ; the four pushed words are ECX, row[+0x114], EDX and the stack word
    SETTER(node, value)                      ; FUN_00644560, ret 8
    return 1

The observables are the ordered call log — each callee's registers and stack
words — and EAX. A case varies both arguments, the id against the planted
count, the table base, the row field and the two callees' answers; each of
the eight mutants diverges on one of the fixed cases (the self-check below
proves it) and is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4E18F0
NAME = "skill_cltst40_diablight"
TABLE_GLOBAL = 0x744304                   # the table pointer's home
TABLE_BASE_OFF = 0xB98                    # the rows' base address
TABLE_COUNT_OFF = 0xBA0                   # the row count
STRIDE = 0x23C                            # the row stride
FIELD_OFF = 0x114                         # the row field handed to the calc
SKILL_LOOKUP = 0x620250                   # answers a node or 0; ret 4
CALC = 0x646CA0                           # prgcalc; four stack words, ret 0x10
SETTER = 0x644560                         # takes (node, value); ret 8
CALL_LIMIT = 200_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
M32 = 0xFFFF_FFFF


# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("sign_gate_wrong", 0x4E18FD, 0x7C, 0x7E),      # id 0 is refused too
    ("count_gate_inverted", 0x4E190A, 0x7D, 0x7C),  # the count gate flips
    ("stride_wrong", 0x4E1910, 0x3C, 0x3D),         # rows are 0x23d apart
    ("zero_row_gate_inverted", 0x4E191A, 0x75, 0x74),  # a zero row runs on
    ("skill_gate_inverted", 0x4E1931, 0x75, 0x74),  # a null node runs on
    ("row_field_offset", 0x4E1941, 0x14, 0x15),     # the row field is read one byte along
    ("set_arg_from_calc", 0x4E1952, 0x53, 0x50),    # the setter takes the value twice
    ("return_wrong", 0x4E195B, 0x01, 0x00),         # returns 0 on the taken path
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


# A case is (ecx_arg, stack_word, idx, use_rows_base, count, field, node, value):
# the two carried arguments, the id tested against the planted count, which
# base the table points at (the rows allocation or zero), and the three answers
# the plants and callees give. verify() appends the resolved base address;
# plan() models the three gates and both lookup answers.

def plan(case):
    """(call log, EAX)."""
    ecx_arg, stack_word, idx, _use_rows_base, count, field, node, value, base = case
    if idx < 0:
        return [], 0
    row = (base + idx * STRIDE) & M32
    if row == 0:
        return [], 0
    if idx >= count:
        return [], 0
    log = [("skill", ecx_arg & M32, ecx_arg & M32)]
    if not node:
        return log, 0
    log.append(("calc", field & M32, ecx_arg & M32,
                ecx_arg & M32, field & M32, idx & M32, stack_word & M32))
    log.append(("set", node & M32, value & M32))
    return log, 1


class Rig:
    """One emulator; the three callees are recorders. The table and the rows
    allocation live here; their contents are planted per run."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.node_answer = 0
        self.calc_answer = 0
        self.table = machine.alloc(0xC00)
        self.rows = machine.alloc(0x1400)
        machine.hook(SKILL_LOOKUP, self.on_skill, 1)
        machine.hook(CALC, self.on_calc, 4)
        machine.hook(SETTER, self.on_set, 2)

    def on_skill(self, machine):
        self.log.append(("skill", machine.mu.reg_read(UC_X86_REG_ECX) & M32,
                         machine.arg(0)))
        return self.node_answer

    def on_calc(self, machine):
        self.log.append(("calc", machine.mu.reg_read(UC_X86_REG_ECX) & M32,
                         machine.mu.reg_read(UC_X86_REG_EDX) & M32,
                         machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3)))
        return self.calc_answer

    def on_set(self, machine):
        self.log.append(("set", machine.arg(0), machine.arg(1)))
        return 0


def verify(rig, case):
    """One real call against the model. The table pointer, its base and count
    and the row field are planted per run; nothing else is written here."""
    machine = rig.machine
    ecx_arg, stack_word, idx, use_rows_base, count, field, _node, _value = case
    base = rig.rows if use_rows_base else 0
    full = case + (base,)
    want_log, want_eax = plan(full)
    machine.w32(TABLE_GLOBAL, rig.table)
    machine.w32(rig.table + TABLE_BASE_OFF, base)
    machine.w32(rig.table + TABLE_COUNT_OFF, count)
    if idx >= 0 and base:
        machine.w32(base + idx * STRIDE + FIELD_OFF, field)
    rig.log = []
    rig.node_answer = _node
    rig.calc_answer = _value
    answer = machine.call(FUNC, stack_word, ecx=ecx_arg, edx=idx, limit=CALL_LIMIT)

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


def make_case(rng):
    use_rows_base = rng.choice((True, True, False))
    if use_rows_base:
        idx = rng.choice((-3, -1, 0, 0, 1, 2, 3, 5, 7, 9))
    else:
        # A zero base only passes the row gate at id 0 or below; a positive
        # id would make the row read land in unmapped low memory.
        idx = rng.choice((-3, -1, 0))
    count = rng.randrange(1, 10)
    return (rng.randrange(1 << 24, 1 << 32),      # ECX the argument carried through
            rng.randrange(1 << 24, 1 << 32),      # the stack word
            idx,                                   # the id under test
            use_rows_base,                         # which base the table points at
            count,                                 # the planted row count
            rng.randrange(1 << 24, 1 << 32),       # the row field
            rng.choice((0, rng.randrange(1 << 24, 1 << 32))),   # what the lookup answers
            rng.randrange(1 << 24, 1 << 32))       # what the calc answers


# The four gates (a negative id, an id at or past the count, a zero row) and
# both answers of the lookup, with taken runs whose plants all differ: each
# mutant diverges on one of these (fixed cases first so `--count 1` reaches
# each catch).
FIXED = [
    (0x2A00_0001, 0x3B00_0002, 0, True, 4, 0x1111_1111, 0x5A5A_5A5A, 0x6B6B_6B6B),
    (0x2C00_0003, 0x3D00_0004, 3, True, 8, 0x2222_2222, 0x7C7C_7C7C, 0x8D8D_8D8D),
    (0x2E00_0005, 0x0000_0100, -1, True, 4, 0x0000_0000, 0xDEAD_BEEF, 0xCAFE_F00D),
    (0x2A00_0001, 0x3B00_0002, 5, True, 4, 0x3333_3333, 0x9E9E_9E9E, 0x4F4F_4F4F),
    (0x2C00_0003, 0x3D00_0004, 0, False, 4, 0x4444_4444, 0x1212_1212, 0x3434_3434),
    (0x2E00_0005, 0x0000_0100, 1, True, 4, 0x5555_5555, 0, 0x9A9A_9A9A),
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