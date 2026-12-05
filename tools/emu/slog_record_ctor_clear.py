# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041f950 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python slog_record_ctor_clear.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041f950

`FUN_0041f950` is the record initialiser plus the clearing of the object's
table at `0x41f950` (37 bytes, 14 instructions):

    PUSH ESI
    MOV ESI,ECX
    CALL 0x0041f4a0              ; the initialiser slog_record_forward forwards to
    LEA EAX,[ESI + 0x3474]
    MOV ECX,0x80
    0x41f963: MOV dword ptr [EAX],0x0
              ADD EAX,0xc
              SUB ECX,0x1
              JNZ 0x41f963
    MOV EAX,ESI
    POP ESI
    RET

The object is the block `FUN_0041f9e0` allocates for it (`MOV EAX,0x3a80`,
`CALL 0x6831b0` at 0x41f9e3, then `LEA ECX,[EBP - 0x3a80]` before this call):
the table runs from +0x3474 to +0x3a74, that is 0x80 entries of 0xc bytes.

Every case runs game.exe's own code with the initialiser `FUN_0041f4a0` hooked
(a plain `RET` at 0x41f507, so it pops nothing) and a fresh random answer per
case. The answer has nowhere to go: `MOV EAX,ESI` at 0x41f971 reloads EAX from
the object, so the model expects the object back, not the answer.

The observables of a case are the events of the hook (the ECX and EAX the
initialiser receives), the EAX of the return, the ESP the `RET` leaves, the ESI
the `PUSH ESI` / `POP ESI` pair restores, the 0x80 table dwords, the whole
object block and a guard block behind it. The loop has no input-driven arm, so
its boundaries are the table's own: entry 0, entry 0x7f and the dword at +0x3a74
just past the last one, which the block comparison keeps at its pattern on
every case. `--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41F950
INITIALISER = 0x41F4A0          # CALL 0x0041f4a0, a plain RET at 0x41f507
TABLE = 0x3474                  # LEA EAX,[ESI + 0x3474]
ENTRIES = 0x80                  # MOV ECX,0x80
STRIDE = 0xC                    # ADD EAX,0xc
OBJECT_SIZE = 0x3A80            # the block FUN_0041f9e0 allocates (0x41f9e3)
GUARD = 0x100                   # bytes behind the object nothing may touch
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts


def pattern_at(at, size, seed):
    """`size` pattern bytes as they sit at block offset `at`."""
    return bytes(((((at + i) * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return pattern_at(0, size, seed)


class Rig:
    """One emulator with the initialiser hooked.  Each case refills the object
    blocks with a fresh pattern and re-rolls the answer the hook gives."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answer = 0
        self.objects = [self.machine.alloc(OBJECT_SIZE + GUARD) for _ in range(4)]
        self.machine.hook(INITIALISER, self.initialise, 0)

    def initialise(self, machine):
        mu = machine.mu
        self.events.append((mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EAX)))
        return self.answer

    def run(self, obj, entry_eax, entry_esi, entry_edx, seed):
        """Call FUN_0041f950 on `obj`; return what it did and left behind."""
        machine = self.machine
        mu = machine.mu
        self.events = []
        self.answer = ((seed * 0x9E3779B1) ^ 0x5BF03635) & 0xFFFFFFFF
        block = pattern(OBJECT_SIZE + GUARD, seed & 0x7F)
        mu.mem_write(obj, block)
        machine.call(FUNC, ecx=obj, edx=entry_edx, limit=CALL_LIMIT,
                     regs={"eax": entry_eax, "esi": entry_esi, "edi": seed})
        return {
            "events": tuple(self.events),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "slots": tuple(machine.r32(obj + TABLE + k * STRIDE) for k in range(ENTRIES)),
            "image": bytes(machine.read(obj, OBJECT_SIZE)),
            "guard": bytes(machine.read(obj + OBJECT_SIZE, GUARD)),
        }


def fixed_cases(objects):
    """(object, entry eax, entry esi, entry edx, pattern seed): the entry
    register extremes on each of the four objects, and the table's first and
    last entry checked on each of them."""
    return [
        (objects[0], 0, 0, 0, 0),
        (objects[1], 0xDEADBEEF, 0x12345678, 0xFFFFFFFF, 1),
        (objects[2], 0x7FFFFFFF, 0x80000000, 1, 2),
        (objects[3], 1, 0xFFFFFFFF, 0x7FFFFFFF, 3),
        (objects[0], 0x80000000, 0x1, 0x80000000, 4),
        (objects[2], 0xFFFFFFFF, 0x7FFFFFFF, 0xDEADBEEF, 5),
        (objects[3], 0, 0x5A5A5A5A, 0x13579BDF, 6),
        (objects[1], 0x13579BDF, 0x5A5A5A5A, 0, 7),
    ]


def random_case(rng, objects):
    """The entry registers are free: only ECX has to name an object block."""
    return (rng.choice(objects), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(8))


def model(case, answer, mutation=None):
    """What FUN_0041f950 should do, from the disassembly only.  The expected
    values are built from the case and the hook answer, never from the run."""
    obj, entry_eax, entry_esi, entry_edx, seed = case
    table, stride, entries = TABLE, STRIDE, ENTRIES
    events = ((obj, entry_eax),)          # ECX the object, EAX as it came in
    returned = obj                        # MOV EAX,ESI at 0x41f971
    esi = entry_esi                       # POP ESI at 0x41f973
    esp = SP_INIT                         # PUSH ESI / POP ESI cancel, RET pops the return
    if mutation == "callee_skipped":
        events = ()                       # bug: the initialiser is not called
    elif mutation == "callee_twice":
        events = events + events          # bug: called a second time
    elif mutation == "callee_ecx_zero":
        events = ((0, entry_eax),)        # bug: ECX cleared before the call
    elif mutation == "callee_eax_zero":
        events = ((obj, 0),)              # bug: EAX reloaded with 0 before the call
    elif mutation == "returns_callee_answer":
        returned = answer                 # bug: the initialiser's answer is kept
    elif mutation == "returns_zero":
        returned = 0                      # bug: EAX cleared at the ret
    elif mutation == "returns_table_address":
        returned = obj + table            # bug: the LEA value is returned
    elif mutation == "esi_not_restored":
        esi = 0                           # bug: the POP ESI is dropped
    elif mutation == "frame_not_popped":
        esp = SP_INIT - 4                 # bug: the PUSH ESI is left on the stack
    elif mutation == "count_one_short":
        entries -= 1                      # bug: 0x7f entries cleared
    elif mutation == "count_one_long":
        entries += 1                      # bug: 0x81 entries cleared
    elif mutation == "stride_dword":
        stride = 4                        # bug: a contiguous dword array
    elif mutation == "stride_qword":
        stride = 8                        # bug: an 8-byte array
    elif mutation == "table_0x3470":
        table = 0x3470                    # bug: a neighbouring offset
    elif mutation == "table_0x3478":
        table = 0x3478                    # bug: a neighbouring offset
    block = bytearray(pattern(OBJECT_SIZE + GUARD, seed & 0x7F))
    for k in range(entries):
        at = table + k * stride
        block[at:at + 4] = b"\0\0\0\0"
    if mutation == "first_entry_kept":
        block[table:table + 4] = pattern_at(table, 4, seed & 0x7F)    # bug: entry 0 kept
    elif mutation == "last_entry_kept":
        last = table + (entries - 1) * stride
        block[last:last + 4] = pattern_at(last, 4, seed & 0x7F)       # bug: last entry kept
    elif mutation == "entry_past_table_cleared":
        at = table + ENTRIES * stride
        block[at:at + 4] = b"\0\0\0\0"                # bug: the dword at +0x3a74 too
    elif mutation == "writes_guard":
        block[OBJECT_SIZE:OBJECT_SIZE + 4] = b"\0\0\0\0"           # bug: one store past
    elif mutation == "initialiser_fields_written":
        for at in (0x3050, 0x3054, 0x3058, 0x305C, 0x3060, 0x3064, 0x3068):
            block[at:at + 4] = b"\0\0\0\0"     # bug: the hooked initialiser's fields
    slots = tuple(int.from_bytes(block[table + k * stride:table + k * stride + 4],
                                 "little") for k in range(entries))
    return {
        "events": tuple(events),
        "returned": returned,
        "esp": esp,
        "esi": esi,
        "slots": slots,
        "image": bytes(block[:OBJECT_SIZE]),
        "guard": bytes(block[OBJECT_SIZE:]),
    }


MUTATIONS = (
    "callee_skipped", "callee_twice", "callee_ecx_zero", "callee_eax_zero",
    "returns_callee_answer", "returns_zero", "returns_table_address",
    "esi_not_restored", "frame_not_popped", "first_entry_kept", "last_entry_kept",
    "count_one_short", "count_one_long", "entry_past_table_cleared",
    "stride_dword", "stride_qword", "table_0x3470", "table_0x3478",
    "writes_guard", "initialiser_fields_written",
)


OBSERVABLES = ("events", "returned", "esp", "esi", "slots", "image", "guard")


def describe(key, got, want):
    if key in ("image", "guard"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "slots":
        shared = min(len(got), len(want))
        i = next((k for k in range(shared) if got[k] != want[k]), shared)
        if i < shared:
            return f"slots[{i}]: got=0x{got[i]:08x} want=0x{want[i]:08x}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases(rig.objects)
    while len(cases) < count:
        cases.append(random_case(rng, rig.objects))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, rig.answer, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} slog_record_ctor_clear")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
