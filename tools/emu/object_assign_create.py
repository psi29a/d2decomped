# SPDX-License-Identifier: GPL-3.0-or-later
r"""object_assign_create against game.exe (FUN_00466300).

    cd tools/emu
    .venv/bin/python -u object_assign_create.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00466300

FUN_00466300 (0x466300..0x46635f, 96 bytes; the assign-object creator
collision.md batch 23 reads, reached from the packet 0x51 handler at
0x45cbd0). Fastcall: ECX is a unit id, EDX a class id; six stack words x, y,
type, unused, state and a byte, RET 0x18. It:

    obj = FUN_00620290(ECX the unit id, 0, type)      ; ret 8; null -> return 0
    u = FUN_00465FD0(the id, class, y, type, unused, state on the stack,
                     x in EBX)                        ; ret 0x18; null -> return 0
    store the byte argument at [u+0x14] + 4           ; u+0x14 is a data pointer
    push u; FUN_00621B00(u)                           ; ret 4; the shrine check
    if its answer is nonzero: ECX u, FUN_004BD6B0(u)  ; plain RET
    return u (or 0 from either failure)

The observables are the ordered call log - what each hooked callee is handed,
the x seen in EBX at the initialiser - the words around u+0x14 and data+4..5
after the call and EAX. The run returns to the sentinel with ESP at its base.

Eight mutants - the allocation's null test inverted, the initialiser's null
test inverted, the data pointer read from +0x18, the byte taken from the state
word instead of the byte argument, the store slot moved up one byte, the shrine
answer inverted, the allocation's zero argument turned into 1 and the shrine
follow-up given the unit id instead of the object - each diverge on one of the
four fixed cases (the self-check below proves it) and are caught at the
default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x466300
NAME = "object_assign_create"
ALLOCATE = 0x620290                    # (ECX the unit id, 0, type); ret 8
INITIALISE = 0x465FD0                  # (six stack words, x in EBX); ret 0x18
SHRINE_CHECK = 0x621B00                # (the object on the stack); ret 4
UNIT_POST = 0x4BD6B0                   # (ECX the object); plain RET
ALLOC_PLANT = 0x3133_7C0A              # what the allocator hook answers
DATA_PLANT = 0x5A                      # the planted byte at data+4
DATA_GUARD = 0xA5                      # the planted byte at data+5
CALL_LIMIT = 4_000_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("alloc_null_test_inverted", 0x466317, 0x75, 0x74),     # je returns on success
    ("init_null_test_inverted", 0x46633B, 0x74, 0x75),      # jne jumps past the work
    ("data_pointer_slot_up", 0x46633F, 0x14, 0x18),         # reads [u+0x18] instead
    ("byte_from_state_word", 0x466342, 0x1C, 0x18),         # stores the state word's byte
    ("byte_store_slot_up", 0x466346, 0x04, 0x05),           # stores at data+5
    ("shrine_result_inverted", 0x46634E, 0x74, 0x75),       # skips the follow-up on a yes
    ("alloc_arg_one", 0x46630B, 0x00, 0x01),                # the allocation's zero arg
    ("shrine_call_takes_id", 0x466351, 0xCE, 0xCF),         # ECX becomes EDI, the unit id
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


M32 = 0xFFFFFFFF

# A case is (unit_id, class, x, y, type, unused, state, byte, alloc_null,
# init_null, shrine). The object, its data block and a decoy are allocated per
# run; u+0x14 plants the data pointer and u+0x18 the decoy.


def plan(case):
    """The ordered call log for (unit_id, class, x, y, type, unused, state,
    byte, alloc_null, init_null, shrine); EAX is checked separately because a
    success returns the allocated object's address."""
    unit_id, cls, x, y, obj_type, unused, state, _byte, alloc_null, init_null, _shrine = case
    log = [("alloc", unit_id, 0, obj_type)]
    if alloc_null:
        return log
    log.append(("init", unit_id, cls, y, obj_type, unused, state, x))
    if init_null:
        return log
    log.append(("shrine_check",))
    if case[10]:
        log.append(("unit_post",))
    return log


class Rig:
    """One emulator; the four callees are recorders that answer with plants."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.answers = {"alloc": 0, "init": 0, "shrine": 0}
        self.object = 0
        machine.hook(ALLOCATE, self._allocate, 2)
        machine.hook(INITIALISE, self._initialise, 6)
        machine.hook(SHRINE_CHECK, self._shrine_check, 1)
        machine.hook(UNIT_POST, self._unit_post, 0)

    def _ecx(self, machine):
        return machine.mu.reg_read(UC_X86_REG_ECX) & M32

    def _allocate(self, machine):
        self.log.append(("alloc", self._ecx(machine), machine.arg(0), machine.arg(1)))
        return self.answers["alloc"]

    def _initialise(self, machine):
        x = machine.mu.reg_read(UC_X86_REG_EBX) & M32
        args = [machine.arg(i) for i in range(6)]
        self.log.append(("init",) + tuple(args) + (x,))
        return self.answers["init"]

    def _shrine_check(self, machine):
        if machine.arg(0) == self.object:
            self.log.append(("shrine_check",))
        else:
            self.log.append(("shrine_check", machine.arg(0)))
        return self.answers["shrine"]

    def _unit_post(self, machine):
        ecx = self._ecx(machine)
        if ecx == self.object:
            self.log.append(("unit_post",))
        else:
            self.log.append(("unit_post", ecx))
        return 0


def verify(rig, case, obj, data, decoy):
    """One real call against the model. The object record and its data block
    are planted by run_case; nothing else is written here."""
    machine = rig.machine
    unit_id, cls, x, y, obj_type, unused, state, byte, _alloc_null, _init_null, shrine = case
    want_log = plan(case)
    alloc_null, init_null = case[8], case[9]
    want_eax = 0 if (alloc_null or init_null) else obj
    rig.log.clear()
    rig.answers = {"alloc": ALLOC_PLANT if not alloc_null else 0,
                   "init": 0 if init_null else obj, "shrine": shrine}
    rig.object = obj
    machine.call(FUNC, x, y, obj_type, unused, state, byte,
                 ecx=unit_id, edx=cls, limit=CALL_LIMIT)
    if rig.log != want_log:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want_log}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & M32
    if eax != want_eax:
        raise CaseFailure(f"EAX came back {eax:#x}, want {want_eax:#x}")
    if not (alloc_null or init_null):
        if machine.r32(obj + 0x14) != data:
            raise CaseFailure("the object's data pointer moved")
        if machine.r32(obj + 0x18) != decoy:
            raise CaseFailure("the object's +0x18 word moved")
        got = machine.mu.mem_read(data + 4, 1)[0]
        if got != byte:
            raise CaseFailure(f"data+4 came back {got:#x}, want {byte:#x}")
        got_guard = machine.mu.mem_read(data + 5, 1)[0]
        if got_guard != DATA_GUARD:
            raise CaseFailure(f"data+5 came back {got_guard:#x}, "
                              f"want {DATA_GUARD:#x}")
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
    """Plant the records for one case, call once, and check against the model."""
    if rig is None:
        rig = Rig(exe)
    machine = rig.machine
    obj = machine.alloc(0x200)
    data = machine.alloc(0x100)
    decoy = machine.alloc(0x40)
    machine.w32(obj + 0x14, data)
    machine.w32(obj + 0x18, decoy)
    machine.mu.mem_write(data + 4, bytes([DATA_PLANT, DATA_GUARD]))
    verify(rig, case, obj, data, decoy)


def make_case(rng):
    return (rng.randrange(1, 64),                # the unit id
            rng.randrange(1, 64),                # the class id
            rng.randrange(0, 2048),              # x
            rng.randrange(0, 2048),              # y
            rng.choice((0, 1, 2, 3)),            # the type
            rng.randrange(0, 16),                # unused
            rng.randrange(0, 256),               # state
            rng.randrange(0, 256),               # the stored byte
            rng.choice((0, 0, 0, 1)),            # a failed allocation
            rng.choice((0, 0, 0, 0, 1)),         # a failed initialisation
            rng.choice((0, 1)))                  # the shrine check's answer


# The success path with the follow-up, and each failure: each mutant diverges
# on one of them (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    (3, 5, 100, 200, 1, 6, 0x07, 0xA1, 0, 0, 1),   # success, shrine fires
    (4, 6, 101, 201, 2, 7, 0x08, 0xA2, 1, 0, 1),   # the allocation fails
    (5, 7, 102, 202, 3, 8, 0x09, 0xA3, 0, 1, 1),   # the initialiser fails
    (6, 8, 103, 203, 1, 9, 0x0A, 0xA4, 0, 0, 0),   # the shrine check is clear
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