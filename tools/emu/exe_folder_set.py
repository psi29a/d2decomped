# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004164b0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python exe_folder_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004164b0

`exe_folder_set` stores a folder path into the exe-folder global `0x778f28`
(0x104 bytes, the buffer storm-file.md documents as "the exe's folder with a
trailing backslash"), one stack word, `RET 4` (0x4164b0..0x416567):

    MOV ESI,[EBP + 8]                  ; the path
    MOV EAX,ESI ; NEG EAX ; SBB EAX,EAX ; JNZ cont   ; the null cookie mask
      PUSH 0x57 ; CALL 0x0041c340      ; the error reporter, line 0x57
      XOR EAX,EAX ; RET 4              ; a null path answers 0
    cont: CMP byte ptr [ESI],0 ; PUSH EDI ; JNZ work
      MOV byte ptr [0x778f28],0        ; the empty path clears the global
      MOV EAX,1 ; RET 4
    work: CALL 0x00413750              ; the string length, EAX = length
      CMP byte ptr [EAX + ESI - 1],0x5c ; does the path end in a backslash?
      CALL 0x00413750                  ; the length again
      EDI = (ends in backslash)
      EAX = length + (no backslash) + 1
      CMP EAX,0x104 ; JBE ok
        PUSH 0xa1 ; CALL 0x0041c340    ; the reporter, line 0xa1
        POP EDI ; XOR EAX,EAX ; RET 4  ; too long answers 0
    ok: PUSH 0x779068 ; CALL [0x6cc218]      ; EnterCriticalSection
      PUSH 0x104 ; PUSH ESI ; PUSH 0x778f28
      CALL 0x004135d0                ; bounded copy (global, path, 0x104)
      TEST EDI,EDI ; JZ add
        (no backslash) PUSH 0x104 ; PUSH 0x6ff9b8 ; PUSH 0x778f28
                      CALL 0x00413800 ; bounded append of the "\" at 0x6ff9b8
      add: PUSH 0x779068 ; CALL [0x6cc214]  ; LeaveCriticalSection
      POP EDI ; MOV EAX,1 ; RET 4    ; a stored path answers 1

So the room a path needs is its length plus the terminator, plus one more word
when a backslash gets appended, and the bound is 0x104; the two reporter codes
are 0x57 (null) and 0xa1 (over the bound). The only caller carried is
`FUN_00406870` (storm_options_setup) with `0x6cca68` = `".\\"`.

The callees are hooked: the length hook (0x413750, 1 stack word) answers the
length of the string it is given; the reporter hook (0x41c340, 1 stack word)
records its code and leaves 0; the copy (0x4135d0) and append (0x413800) hooks
(3 stack words each) record their three words and touch no memory; the
Enter/LeaveCriticalSection slots (`0x6cc218` / `0x6cc214`, both taking the
section as their one word) are re-pointed at recording stubs.

The observables of a case are `EAX`, the ordered call trace and the 0x104
bytes of the global after the run (the pre-call pattern, except the empty path
which zeroes its first byte). The fixed cases pair a null path, the empty
path, short paths with and without a trailing backslash, a lone backslash and
the four bound cases around the 0x104 room; `--mutation-check` plants one
defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4164B0                 # exe_folder_set
LEN = 0x413750                  # (string), answers its length, pops 1
REPORT = 0x41C340               # (code), the error reporter, pops 1
COPY = 0x4135D0                 # (dst, src, size), pops 3
APPEND = 0x413800               # (dst, src, size), pops 3
ENTER_IMPORT = 0x6CC218         # the EnterCriticalSection slot
LEAVE_IMPORT = 0x6CC214         # the LeaveCriticalSection slot
BUF = 0x778F28                  # the exe-folder global
BUFSZ = 0x104                   # its size, and the copy/append bound
CS = 0x779068                   # the critical section object
BSLASH = 0x6FF9B8               # the "\" string the append takes
CODE_NULL, CODE_LONG = 0x57, 0xA1
BLOCK = 0x300                   # the buffer block holding the case path
CALL_LIMIT = 100000


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the path block and the global."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK)
        self.calls = None
        self.machine.hook(LEN, self.on_len, 1)
        self.machine.hook(REPORT, self.on_report, 1)
        self.machine.hook(COPY, self.on_copy, 3)
        self.machine.hook(APPEND, self.on_append, 3)
        stands = (emu.STUB + 16 * (len(self.machine.slots) + 1),
                  emu.STUB + 16 * (len(self.machine.slots) + 2))
        self.machine.slots[stands[0]] = ("EnterCriticalSection", self.on_enter)
        self.machine.slots[stands[1]] = ("LeaveCriticalSection", self.on_leave)
        self.machine.w32(ENTER_IMPORT, stands[0])
        self.machine.w32(LEAVE_IMPORT, stands[1])

    def on_len(self, e):
        """The string length hook: record the pointer, answer the length."""
        self.calls.append(("len", e.arg(0)))
        pointer = e.arg(0)
        for length in range(BLOCK):
            if e.mu.mem_read(pointer + length, 1) == b"\0":
                return length
        raise SystemExit("case string lacks a terminator inside the block")

    def on_report(self, e):
        """The error reporter: record its code, leave 0."""
        self.calls.append(("report", e.arg(0)))
        return 0

    def on_copy(self, e):
        """The bounded copy: record its three words, touch no memory."""
        self.calls.append(("copy", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_append(self, e):
        """The bounded append: record its three words, touch no memory."""
        self.calls.append(("append", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_enter(self, e):
        """EnterCriticalSection: record the section, leave 0 and pop one."""
        self.calls.append(("enter", e.arg(0)))
        return (0, 1)

    def on_leave(self, e):
        """LeaveCriticalSection: record the section, leave 0 and pop one."""
        self.calls.append(("leave", e.arg(0)))
        return (0, 1)

    def run(self, func, case):
        """(block, raw or None, seed): write the path, refill the global,
        call the function and return what it did and left behind."""
        (block, raw, seed) = case
        machine = self.machine
        self.calls = []
        if raw is None:
            path = 0
        else:
            machine.mu.mem_write(block, raw + b"\0")
            path = block
        machine.mu.mem_write(BUF, pattern(BUFSZ, (seed + 1) & 0x7F))
        machine.call(func, path, limit=CALL_LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return {
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "calls": list(self.calls),
            "buffer": bytes(machine.read(BUF, BUFSZ)),
        }


def fixed_cases(rig):
    """(block, raw or None, seed): null, empty, short with and without a
    trailing backslash, a lone backslash, and the four paths around the 0x104
    room (a trailing one needs length + 1, a plain one length + 2)."""
    a = b"A"
    return [
        (rig.block, None, 0),
        (rig.block, b"", 1),
        (rig.block, b"C:\\dk\\", 2),
        (rig.block, b"C:\\dk", 3),
        (rig.block, b"\\", 4),
        (rig.block, a * 0x102 + b"\\", 5),     # 0x103 long, trailing: room 0x104
        (rig.block, a * 0x103 + b"\\", 6),     # 0x104 long, trailing: room 0x105
        (rig.block, a * 0x102, 7),             # 0x102 long, plain: room 0x104
        (rig.block, a * 0x103, 8),             # 0x103 long, plain: room 0x105
    ]


def random_case(rng, rig):
    """A case with a random path of random length, a trailing backslash about
    a third of the time and a null path now and then."""
    if rng.randrange(32) == 0:
        return (rig.block, None, rng.getrandbits(8))
    length = rng.randrange(0, 0x120)
    raw = bytes(rng.choice(b"AB\\.:/") for _ in range(length))
    if rng.randrange(3) == 0:
        raw += b"\\"
    return (rig.block, raw, rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    (block, raw, seed) = case
    frame = pattern(BUFSZ, (seed + 1) & 0x7F)
    calls = []
    if raw is None:
        if mutation != "null_report_skipped":
            code = CODE_LONG if mutation == "null_code_wrong" else CODE_NULL
            calls.append(("report", code))
        return {"eax": 0, "calls": calls, "buffer": frame}
    if raw == b"" and mutation != "empty_not_handled":
        data = bytearray(frame)
        if mutation != "empty_zero_missing":
            data[0] = 0
        return {"eax": 1, "calls": calls, "buffer": bytes(data)}
    length = len(raw)
    trailing = raw[-1:] == b"\\"
    calls.append(("len", block))
    if mutation != "len_calls_collapsed":
        calls.append(("len", block))
    if mutation == "trailing_check_inverted":
        trailing = not trailing
    room = length + 1 + (0 if trailing else 1)
    if mutation == "length_total_no_extra":
        room = length + 1                         # the plain-path word dropped
    if mutation == "length_bound_off_by_one":
        over = room >= BUFSZ
    else:
        over = room > BUFSZ
    if over:
        calls.append(("report", CODE_LONG))
        return {"eax": 0, "calls": calls, "buffer": frame}
    if mutation != "cs_skipped":
        calls.append(("enter", CS))
    if mutation != "copy_not_called":
        size = 0x100 if mutation == "copy_n_wrong" else BUFSZ
        calls.append(("copy", BUF, block, size))
    if not trailing and mutation != "append_not_called":
        calls.append(("append", BUF, BSLASH, BUFSZ))
    if mutation != "cs_skipped":
        calls.append(("leave", CS))
    eax = 0 if mutation == "eax_zero_on_success" else 1
    return {"eax": eax, "calls": calls, "buffer": frame}


MUTATIONS = ("null_report_skipped", "null_code_wrong", "empty_not_handled",
             "empty_zero_missing", "trailing_check_inverted",
             "length_bound_off_by_one", "length_total_no_extra",
             "len_calls_collapsed", "copy_not_called", "copy_n_wrong",
             "append_not_called", "cs_skipped", "eax_zero_on_success")

OBSERVABLES = ("eax", "calls", "buffer")


def describe(key, got, want):
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig)
    while len(cases) < count:
        cases.append(random_case(rng, rig))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(FUNC, case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} exe_folder_set")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()