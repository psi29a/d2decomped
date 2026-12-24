# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00415330 (mpq_name_hash) of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python mpq_name_hash.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00415330

`FUN_00415330` (91 bytes, 0x415330..0x41538a) is the MPQ name hash. It takes
the string in `EAX` and a seed word on the stack and cleans that word
(`RET 0x4`). The listing below is `Disasm 0x415330 0x415390` of 2026-12-22,
checked instruction by instruction against a register trace of one run.
`XrefsTo 0x415330` on the same date lists six call sites:
`FUN_004155d0` at 0x4155df/0x4155ea/0x4155f6 (the three seeds 0, 1 and 2 that
mpq-hash-lookup.md documents), `FUN_004192f0` at 0x4194b7 (SFileOpenFileEx's
member-name hash), and `FUN_0041b6b0` at 0x41b853/0x41b8cb, which hash the two
names "(hash table)" at 0x6cf1d8 and "(block table)" at 0x6cf1c8 with the
seed 3.

    00415330  55                PUSH EBP
    00415331  8b ec             MOV EBP,ESP
    00415333  53                PUSH EBX
    00415334  56                PUSH ESI
    00415335  8b d8             MOV EBX,EAX                    ; the string
    00415337  85 db             TEST EBX,EBX
    00415339  57                PUSH EDI
    0041533a  bf ed 7f ed 7f    MOV EDI,0x7fed7fed             ; the running hash
    0041533f  be ee ee ee ee    MOV ESI,0xeeeeeeee             ; the running seed
    00415344  74 3c             JZ 0x00415382                  ; a null string answers 0x7fed7fed
    00415346  8a 03             MOV AL,byte ptr [EBX]          ; the body, one character at a time
    00415348  84 c0             TEST AL,AL
    0041534a  74 36             JZ 0x00415382                  ; the NUL ends it
    0041534c  0f be c0          MOVSX EAX,AL
    0041534f  50                PUSH EAX
    00415350  e8 30 00 27 00    CALL 0x00685385                ; the character folded to its upper form
    00415355  8b 4d 08          MOV ECX,dword ptr [EBP + 0x8]  ; the seed word
    00415358  8b 15 48 90 77 00 MOV EDX,dword ptr [0x00779048] ; the table block
    0041535e  c1 e1 08          SHL ECX,8                      ; the seed word << 8
    00415361  0f b6 c0          MOVZX EAX,AL
    00415364  03 c8             ADD ECX,EAX                    ; + the character
    00415366  03 fe             ADD EDI,ESI                    ; hash += seed
    00415368  33 3c 8a          XOR EDI,dword ptr [EDX + ECX*4] ; hash ^= table[(seed << 8) + char]
    0041536b  8b ce             MOV ECX,ESI
    0041536d  c1 e1 05          SHL ECX,5                      ; the seed << 5
    00415370  03 c8             ADD ECX,EAX                    ; + the character
    00415372  83 c3 01          ADD EBX,0x1
    00415375  03 ce             ADD ECX,ESI                    ; + the seed
    00415377  83 c4 04          ADD ESP,0x4                    ; the pushed character is popped here
    0041537a  85 db             TEST EBX,EBX                   ; the loop runs while the pointer is nonzero
    0041537c  8d 74 39 03       LEA ESI,[ECX + EDI + 0x3]      ; seed = hash + seed * 33 + char + 3
    00415380  75 c4             JNZ 0x00415346
    00415382  8b c7             MOV EAX,EDI
    00415384  5f                POP EDI
    00415385  5e                POP ESI
    00415386  5b                POP EBX
    00415387  5d                POP EBP
    00415388  c2 04 00          RET 0x4

The table at `[0x779048]` is the same block storm-file.md:225 documents for the
MPQ dword decryptor `FUN_004152d0`, which uses it from `+0x1000`; this function
indexes it from `+0`. The index `(seed << 8) + char` picks a dword, so the
callers' seeds 0 to 3 reach the first 0x400 dwords of the block. The walk reads
the terminating NUL and then leaves, so that NUL is logged and left out of the
hash.

`CALL 0x685385` folds one character: it compares `DAT_0096dfe4` with 0 and, when
that word is 0, takes `[ESP+4] - 0x61`; while the result is at most 0x19 it
answers `value - 0x20`, which turns a lower-case letter into its upper-case form
and leaves every other byte alone. A nonzero `DAT_0096dfe4` diverts to
`PUSH 0; PUSH [ESP+8]; CALL 0x68526d`, a path the oracle does not take. The
folded character is what both the table index and the seed mix use.

## The oracle

The table is written into the emulator at `[0x779048]` and `DAT_0096dfe4` is
left at its loaded value 0, so the whole function runs as stock code and reads
no game data. Each case's observables are the answer and the string bytes the
run reads. Fixed cases cover an empty string, a NUL inside a name, upper-case
and high-byte names, the two names the callers hash, a seed of 0, seeds above
one byte and the widest seed the block covers. Random cases vary the string,
its length and the seed. `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught. Checks game.exe only; d2d
has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_HOOK_MEM_READ
from unicorn.x86_const import UC_X86_REG_EIP

import emu


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x415330
TABLE_PTR = 0x779048                         # the table block, shared with FUN_004152d0
FOLD_FLAG = 0x96DFE4                         # nonzero diverts the character fold
HASH_SEED = 0x7FED7FED
SEED_START = 0xEEEEEEEE
TABLE_SLOTS = 0x40000                        # the block holds 262144 dwords,
                                             # enough for a seed up to 0x3FF
STRING_WINDOW = 0x100                           # the bytes a case may read
LIMIT = 20_000
TABLE = []                                   # the table block, filled by Rig.install


def _u32(value):
    return value & 0xFFFFFFFF


def table_word(index):
    """One dword of the table block; `[EDX + ECX]` with ECX holding the index
    of a dword, so the index needs no scaling here."""
    return TABLE[index]


def fold(value, mutation=None):
    """The character fold at 0x685385: a lower-case letter becomes upper case."""
    if mutation == "fold_skipped":
        return value
    return value - 0x20 if 0x61 <= value <= 0x7A else value


def model(text, seed, mutation=None):
    """The answer and the characters read, with `mutation` bent into a defect.

    The walk reads the terminating NUL and then leaves, so the NUL is logged
    but never folded into the hash.
    """
    hash_word = HASH_SEED
    seed_word = SEED_START
    read = []
    for raw in bytes(text) + b"\0":
        read.append(raw)
        if raw == 0:                                   # the NUL ends the walk
            if mutation == "nul_mixed":                # bug: the NUL is mixed too
                hash_word = _u32(hash_word + seed_word)
                hash_word = _u32(hash_word ^ table_word((seed << 8) & 0xFFFFFFFF))
                seed_word = _u32(seed_word * 33 + hash_word + 3)
            break
        character = fold(raw, mutation)
        # the index reads the seed word from the stack, which does not move
        if mutation == "seed_shift_dropped":  # bug: the index drops the seed shift
            index = character
        elif mutation == "index_shifted":     # bug: the shift is one bit smaller
            index = (seed << 7) + character
        else:
            index = ((seed << 8) + character) & 0xFFFFFFFF
        hash_word = _u32(hash_word + seed_word)
        hash_word = _u32(hash_word ^ table_word(index))
        if mutation == "hash_before_seed":   # bug: the hash is mixed before it moves
            seed_word = _u32(seed_word + hash_word)
        else:
            seed_word = _u32(seed_word * 33 + character + hash_word + 3)
        if mutation == "seed_constant":      # bug: the seed never moves
            seed_word = SEED_START
        if mutation == "char_dropped":       # bug: the character leaves the seed mix
            seed_word = _u32(seed_word * 33 + hash_word + 3)
        if mutation == "plus_three_dropped":
            seed_word = _u32(seed_word * 33 + character + hash_word)
    return hash_word, read


class Rig:
    """One emulator for many cases: a table block behind [0x779048] and a string
    in the heap whose bytes the run reads are logged."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        self.reads = []
        self.slot = 0

    def install(self):
        machine = self.machine
        table = self.table = machine.alloc(TABLE_SLOTS * 4)
        self.slot = machine.alloc(STRING_WINDOW)     # the string lives past the table
        for index in range(TABLE_SLOTS):
            machine.w32(table + index * 4,
                        ((index * 0x9E3779B1) ^ (index << 13) ^ 0xA5A55A5A) & 0xFFFFFFFF)
        machine.w32(TABLE_PTR, table)
        machine.w32(FOLD_FLAG, 0)

        def watch(uc, access, address, size, value, user):
            """Log each string byte the function reads, then let it run on."""
            self.reads.append(uc.mem_read(address, 1)[0])

        machine.mu.hook_add(UC_HOOK_MEM_READ, watch, begin=self.slot,
                            end=self.slot + STRING_WINDOW - 1)

    def run(self, text, seed):
        """Write the string, call the entry and read back the answer."""
        machine = self.machine
        self.reads = []
        address = self.slot
        machine.mu.mem_write(address, bytes(text) + b"\0")
        # the seed word sits above the return address, which RET 0x4 pops
        answer = machine.call(FUNC, seed, regs={"eax": address}, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET 0x4 did not unwind to a real return")
        return _u32(answer), list(self.reads)


def describe(got, want):
    if got[0] != want[0]:
        return f"eax {got[0]:#010x} want {want[0]:#010x}"
    if got[1] != want[1]:
        return (f"the string bytes read are {got[1]!r} want {want[1]!r}")
    return "no difference"


MUTATIONS = ("fold_skipped", "seed_shift_dropped", "index_shifted", "hash_before_seed",
             "seed_constant", "char_dropped", "plus_three_dropped", "nul_mixed")


def fixed_cases():
    """An empty string, a name that starts NUL, upper-case and high-byte names,
    the two names the callers hash and two seed shapes."""
    return [
        (b"", 0),                                     # empty: the answer is the seed
        (b"", 3),                                     # empty with a caller seed
        (b"Unit", 0),                                 # plain lower case
        (b"UNITS", 0),                                # upper case, folded
        (b"Unit\\Levels\\Act 1\\Quests\\Decoy.qst", 2),
        (b"(hash table)", 3),                         # the name FUN_0041b6b0 hashes
        (b"(block table)", 3),                        # the other one
        (bytes(range(1, 256))[:0xF0], 0),              # a long run of bytes
        (b"\x80\xffUnit", 1),                         # high bytes
        (b"Unit", 0xFF),                             # a seed whose byte is all ones
        (b"Unit", 0x00FF),                           # the same seed, written wide
        (b"a\x00b", 0),                               # a NUL inside the string
        (b"a\x00b", 1),                               # the same string with another seed
        (b"Unit", 0x3FF),                             # the widest seed the block covers
    ]


def random_case(rng):
    """A string of printable and high bytes, sometimes upper case, sometimes
    with a NUL inside, and a seed of any shape."""
    length = rng.randrange(0, 24)
    alphabet = (b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                b"0123456789\\_. ")
    text = bytes(rng.choice(alphabet) for _ in range(length))
    if rng.randrange(4) == 0 and length:
        text = text.upper()
    if rng.randrange(6) == 0:
        text = bytes(rng.randrange(1, 256) for _ in range(length))
    if rng.randrange(8) == 0 and length:
        cut = rng.randrange(length)
        text = text[:cut] + text[cut + 1:]
    # the index (seed << 8) + char picks a dword, so a seed stays inside the block
    seed = rng.choice((0, 1, 2, 3, rng.getrandbits(8), rng.getrandbits(10)))
    return text, seed


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rig.install()
    global TABLE
    TABLE = [rig.machine.r32(rig.table + index * 4) for index in range(TABLE_SLOTS)]
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, (text, case_seed) in enumerate(cases):
        got = rig.run(text, case_seed)
        want = model(text, case_seed, mutation)
        if got != want:
            return (f"case {number} FUN_{FUNC:08x} text {text!r} seed {case_seed:#x}: "
                    f"{describe(got, want)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    print(f"clean run agrees on {max(args.count, fixed)} cases", flush=True)
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} mpq_name_hash "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()