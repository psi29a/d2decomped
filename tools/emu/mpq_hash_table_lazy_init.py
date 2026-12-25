# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00415b90 (mpq_hash_table_lazy_init) of game.exe 1.14d against a
model transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python mpq_hash_table_lazy_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00415b90

`FUN_00415b90` (20 bytes, 0x415b90..0x415ba4) is the lazy-initialisation gate for
the block the MPQ name hash and the MPQ dword decryptor read through
`DAT_0x779048`. The listing below is `Disasm 0x415b90 0x415bb0` of 2026-12-22.

    00415b90  83 3d 48 90 77 00  CMP dword ptr [0x00779048],0x0
    00415b97  75 0a              JNZ 0x00415ba3                    ; the block already exists
    00415b99  b8 01 00 10 00     MOV EAX,0x100001
    00415b9e  e9 ed f7 ff ff     JMP 0x00415390                    ; tail jump, no stack words
    00415ba3  c3                 RET                               ; EAX left as the caller had it

The tail-jump target `FUN_00415390` (`Disasm 0x415390 0x415480`, same date) takes
that value in EAX, reads `DAT_0x779048` again, and when it is still null allocates
`0x1400` bytes through `FUN_00413020` (`storm_mem_alloc`, names.tsv: SFILE.CPP
line 0x340 — the file pointer at 0x6cf084 reads ".\SOURCE\SFILE.CPP") and stores
the block back; it then fills per-bucket values derived from EAX with the
multiplier 0x7d. So on the null path this gate answers whatever that function
answers, and on the set path it returns without touching EAX.

`XrefsTo 0x415b90` on 2026-12-22 lists four call sites: `d2d_sfile_open_plain` at
0x41bac9 (named in names.tsv), and `FUN_004192f0` at 0x419361, `FUN_00418390` at
0x4183c0 and `FUN_00419180` at 0x4191c7. Each one has just taken the file
critical section at 0x779068 through `[0x6cc218]`, and each drops the answer: the
call is there for its effect of making the block exist before the archive code
reads it.

The oracle hooks `FUN_00415390` so the allocation and the seed fill stay out of
it, and compares the gate's behaviour — which path it took, what value it passed
down, the answer that comes back, the block pointer afterwards, the return word on
the stack and ESP — against the model above."""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x415B90
NAME = "mpq_hash_table_lazy_init"
TARGET = 0x415390                    # the tail-jump target: allocate and seed the block
TABLE_PTR = 0x779048                 # DAT_0x779048, the block mpq_name_hash reads
SEED_IN = 0x100001                   # the only value this gate hands down
BLOCK_SIZE = 0x1400                  # what FUN_00415390 allocates when the pointer is null

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("833d4890770000" "750a" "b801001000" "e9edf7ffff" "c3")
LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4              # machine.call writes the return word there
ESP_AFTER_RET = ENTRY_ESP + 4        # the tail jump and the stub both leave it balanced

NOT_SEEN = -1                        # the hook never ran: the gate took the other path


def _u32(value):
    """Register values are Python ints; keep them unsigned the way the code sees."""
    return value & 0xFFFFFFFF


def dword(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


class Rig:
    """One emulator; each case sets the block pointer, presets EAX and calls the
    gate with no stack arguments. The tail-jump target is hooked so its answer and
    the value it receives are what the oracle observes."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.seed_seen = NOT_SEEN
        self.answer = 0

        def seeded(entry):
            """Record the value FUN_00415390 receives and answer what the case chose."""
            self.seed_seen = _u32(entry.mu.reg_read(UC_X86_REG_EAX))
            return self.answer

        machine.hook(TARGET, seeded, 0)       # a tail jump: the gate's own frame is the caller's

    def run(self, block_in, preset_in, answer):
        """Set the state, call the gate and return what it left behind."""
        machine = self.machine
        self.seed_seen = NOT_SEEN
        self.answer = answer
        machine.w32(TABLE_PTR, block_in)
        answer_out = machine.call(FUNC, regs={"eax": preset_in}, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        return {
            "answer": _u32(answer_out),
            "seed_seen": self.seed_seen,
            "block_after": _u32(machine.r32(TABLE_PTR)),
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def model(block_in, preset_in, answer, mutation=None):
    """What the gate should do from the disassembly and the case inputs only."""
    null_block = block_in == 0
    seed_seen = NOT_SEEN
    if null_block:
        seed_seen = SEED_IN
        eax = answer
    else:
        eax = preset_in
    if mutation == "calls_when_initialised":              # the check reads backwards
        if not null_block:
            seed_seen = SEED_IN
            eax = answer
    elif mutation == "never_initialises":                 # the call never happens
        seed_seen = NOT_SEEN
        eax = preset_in if null_block else preset_in
    elif mutation == "seed_argument_wrong":
        seed_seen = 0x100000
    elif mutation == "seed_argument_zeroed":
        seed_seen = 0
    elif mutation == "seed_not_observed":
        seed_seen = NOT_SEEN if null_block else NOT_SEEN
    block_after = _u32(block_in)
    if mutation == "block_written_to_size":
        block_after = BLOCK_SIZE
    elif mutation == "block_cleared":
        block_after = 0
    elif mutation == "block_bumped_by_size":
        block_after = _u32((block_in or 1) + BLOCK_SIZE)
    if null_block and mutation == "answer_dropped":
        eax = 0
    elif not null_block and mutation == "eax_cleared_when_initialised":
        eax = 0
    stack = dword(emu.RET_MAGIC)
    if mutation == "entry_word_missing":
        stack = b""
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four_after":
        esp -= 4
    elif mutation == "esp_double_pop_after":
        esp -= 8
    return {
        "answer": _u32(eax),
        "seed_seen": seed_seen,
        "block_after": block_after,
        "stack": stack,
        "esp": esp,
    }


OBSERVABLES = ("answer", "seed_seen", "block_after", "stack", "esp")

MUTATIONS = ("calls_when_initialised", "never_initialises", "seed_argument_wrong",
             "seed_argument_zeroed", "seed_not_observed", "block_written_to_size",
             "block_cleared", "block_bumped_by_size", "answer_dropped",
             "eax_cleared_when_initialised", "entry_word_missing",
             "esp_off_by_four_after", "esp_double_pop_after")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "stack":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def fixed_cases():
    """Both branches of the check, a null-looking block and answers that could be
    mistaken for each other."""
    fake = emu.HEAP + 0x1234
    return [
        (0, 0x5A5AA5A5, 0x0C0FFEEE),          # the null block: the gate seeds and passes the answer up
        (fake, 0x5A5AA5A5, 0x0C0FFEEE),       # a set block: nothing runs, EAX comes back as it went in
        (0, 0x100001, 0x100001),              # an answer that equals the seed value
        (fake, 0x00000000, 0xFFFFFFFF),       # a zeroed EAX on the set path
        (0, 0xFFFFFFFF, 0x00000000),          # a null block whose init answers zero
    ]


def random_case(rng):
    """Random blocks, including 0 and pointers well inside the image, with preset
    EAX values that may themselves look like the seed."""
    block = rng.choice([0, emu.HEAP + rng.randrange(0x1000), rng.randrange(0x400000, 0x900000)])
    preset = rng.choice([rng.getrandbits(32), 0, SEED_IN, 0x100000])
    answer = rng.choice([rng.getrandbits(32), 0, SEED_IN])
    return block, preset, answer


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig = Rig(exe)
    cases = list(fixed_cases()) + [random_case(rng) for _ in range(max(count, 0))]
    for index, (block_in, preset_in, answer) in enumerate(cases):
        got = rig.run(block_in, preset_in, answer)
        want = model(block_in, preset_in, answer, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {index} FUN_{FUNC:08x} inputs={(block_in, preset_in, answer)} "
                        f"{key}: {describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())