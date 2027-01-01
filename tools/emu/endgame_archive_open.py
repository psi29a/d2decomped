# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00482e30 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python endgame_archive_open.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00482e30

`endgame_archive_open` tries path candidates until one opens, and hands back the
`SFileCloseFile` answer of the candidate that opened (0x482e30..0x482ee3, a
plain `RET`, frame `PUSH EBP` / `MOV EBP,ESP` / `SUB ESP,8`):

    PUSH 0 ; LEA EAX,[EBP - 4] ; PUSH EAX
    CALL 0x00525260                ; language-table string, (out, mode 0), pops 2
    PUSH EDI ; LEA ECX,[EBP - 4] ; PUSH ECX ; PUSH 0x6d41a8 ; PUSH EBX ; PUSH ESI
    CALL 0x006823fd                ; sprintf (dest, fmt, 0x6d41a8, &slot, EDI)
    ADD ESP,0x14                   ; the caller cleans the five words
    LEA EDX,[EBP - 8] ; PUSH EDX ; PUSH 0 ; PUSH ESI ; PUSH 0
    CALL 0x004192f0                ; SFileOpenFileEx (0, ESI, 0, &handle), pops 4
    TEST EAX,EAX ; JZ fallback
      MOV EAX,[EBP - 8] ; PUSH EAX ; CALL 0x004198d0   ; SFileCloseFile, pops 1
      RET                         ; the close's answer comes back in EAX
    fallback:
    CALL 0x00525150 ; TEST EAX,EAX ; PUSH EDI ; JZ third
      (id non-zero) PUSH 0x6d41a4 ; PUSH 0x6d41a8 ; PUSH EBX ; PUSH ESI
                   ; sprintf again with 0x6d41a4 in place of the language slot,
                   then the open/close pair above (0x482e7e..0x482eb0)
      (id zero)     PUSH 0x6d41a0 ; ... the same pair with 0x6d41a0
                   ; (0x482eb1..0x482ee3); a zero open answer RETs that zero

So the body runs one to three (sprintf, SFileOpenFileEx) rounds: the first with
the `0x525260` language string as the fourth sprintf word, the next two chosen
by the no-argument `0x525150` result, each with a constant (`0x6d41a4` or
`0x6d41a0`) in that word instead. The frame slot at `[EBP - 4]` receives the
language string pointer and `[EBP - 8]` the handle the open stored; the close
receives that handle and its answer is the function's `EAX` on success. On a
failure the `EAX` at the `ret` is the open's own zero. The only caller
`FUN_00482ef0` (game end) sets `ESI` = output buffer, `EBX` = 0x6d91c8 (the
format string) and `EDI` = a second buffer before each call.

The five callees are hooked (`machine.hook`, 2, 0, 4, 0 and 1 stack words): the
language hook records (out, mode) and stores a per-case pointer at out; the
sprintf hook records its five words; the open hook records its four words,
stores a per-case handle at the fourth when its per-case answer is non-zero and
leaves the answer; the id hook records the call and leaves a per-case value;
the close hook records the word it was handed and leaves a per-case answer.

The observables of a case are `EAX`, the ordered call trace and the two frame
slots after the run. The fixed cases pair a succeeding first open, the two
fallback arms and two double failures with distinct answers, so each arm and
each hook argument is compared; `--mutation-check` plants one defect at a time
in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x482E30                 # endgame_archive_open
LANG = 0x525260                 # (out, mode), pops 2 (tbl-strings.md)
SPRINTF = 0x6823FD              # (dest, fmt, w0, w1, w2), the caller cleans
OPEN = 0x4192F0                 # (archive, name, flags, &handle), pops 4
IDLOOKUP = 0x525150             # no arguments
CLOSE = 0x4198D0                # (handle), pops 1
A0, A4, A8 = 0x6D41A0, 0x6D41A4, 0x6D41A8   # the three pushed constants
FMT = 0x6D91C8                  # the format the caller loads into EBX
LANG_SENT = 0x6000001           # the pointer the language hook stores
HANDLE_SENTS = (0x6100001, 0x6100002)       # per-open-call handle values
BLOCK = 0x300                   # the buffer block (ESI low half, EDI high half)
FRAME = 0x40                    # bytes of stack region watched under the frame
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
LANG_OUT = SP_INIT - 12         # [EBP-4], EBP = SP_INIT-8 after PUSH EBP
HANDLE_SLOT = SP_INIT - 16      # [EBP-8], the open's handle target
OFF_LANG, OFF_HANDLE = FRAME - 12, FRAME - 16     # their offsets in the region
CALL_LIMIT = 100000
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the buffer block and the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK)
        self.machine.hook(LANG, self.on_lang, 2)
        self.machine.hook(SPRINTF, self.on_sprintf, 0)
        self.machine.hook(OPEN, self.on_open, 4)
        self.machine.hook(IDLOOKUP, self.on_id, 0)
        self.machine.hook(CLOSE, self.on_close, 1)
        self.calls = None

    def on_lang(self, e):
        """Stand in for the language getter: record (out, mode), store the
        per-case string pointer at out."""
        self.calls.append(("lang", e.arg(0), e.arg(1)))
        e.w32(e.arg(0), LANG_SENT)
        return 0

    def on_sprintf(self, e):
        """Stand in for sprintf: record the five words, touch nothing."""
        self.calls.append(("sprintf", e.arg(0), e.arg(1), e.arg(2),
                           e.arg(3), e.arg(4)))
        return 0

    def on_open(self, e):
        """Stand in for the archive search: record the four words, store a
        handle at the fourth when the answer is non-zero, leave the answer."""
        self.calls.append(("open", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        resp = self.resps[min(self.opens, len(self.resps) - 1)]
        self.opens += 1
        if resp:
            e.w32(e.arg(3), HANDLE_SENTS[min(self.opens - 1, 1)])
        return resp

    def on_id(self, e):
        """Stand in for the id lookup: record the call, leave the answer."""
        self.calls.append(("id",))
        return self.id_resp

    def on_close(self, e):
        """Stand in for the close: record the word it was handed."""
        self.calls.append(("close", e.arg(0)))
        return self.close_answer

    def run(self, func, case):
        """(block, open1, id, open2, close_answer, esi_off, edi_off, seed):
        call the function and return what it did and left behind."""
        (block, open1, id_resp, open2, close_answer,
         esi_off, edi_off, seed) = case
        machine = self.machine
        self.resps, self.opens = (open1, open2), 0
        self.id_resp, self.close_answer = id_resp, close_answer
        self.calls = []
        machine.mu.mem_write(self.block, pattern(BLOCK, seed & 0x7F))
        machine.mu.mem_write(SP_INIT - FRAME, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(func,
                     regs={"esi": block + esi_off, "ebx": FMT,
                           "edi": block + 0x100 + edi_off},
                     limit=CALL_LIMIT, require_return=True)
        return {
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "calls": list(self.calls),
            "slots": (machine.r32(LANG_OUT), machine.r32(HANDLE_SLOT)),
        }


def fixed_cases(rig):
    """(block, open1, id, open2, close_answer, esi_off, edi_off, seed): the
    first open succeeding, the two fallback arms with the second open
    succeeding, the two arms with the second open failing, and a first-open
    success whose unused answers are the largest of each kind."""
    return [
        (rig.block, 0x5150001, 0x5350001, 0x5150003, 0x5250001, 0, 0x40, 0),
        (rig.block, 0, 0x5350001, 0x5150002, 0x5250002, 3, 0x43, 1),
        (rig.block, 0, 0, 0x5150003, 0x5250003, 5, 0x45, 2),
        (rig.block, 0, 0x5350002, 0, 0x5250004, 7, 0x47, 3),
        (rig.block, 0, 0, 0, 0x5250005, 9, 0x49, 4),
        (rig.block, 0x5150002, 0x7FFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF, 11, 0x4B, 5),
    ]


def random_case(rng, rig):
    """A case with each answer zero or a random non-zero, buffers at random
    offsets inside the block, and a random close answer."""
    def resp():
        return 0 if rng.randrange(2) == 0 else (rng.getrandbits(32) or 1)
    return (rig.block, resp(), resp(), resp(), rng.getrandbits(32),
            rng.randrange(0, 0x80), rng.randrange(0x100, 0x180),
            rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    (block, open1, id_resp, open2, close_answer,
     esi_off, edi_off, seed) = case
    esi, edi = block + esi_off, block + 0x100 + edi_off
    frame = pattern(FRAME, (seed + 1) & 0x7F)

    def word(offset):
        return int.from_bytes(frame[offset:offset + 4], "little")

    calls = []
    if mutation != "lang_call_skipped":
        calls.append(("lang", LANG_OUT,
                      1 if mutation == "lang_mode_wrong" else 0))
    slot_word = A4 if mutation == "sprintf_path_wrong" else LANG_OUT
    calls.append(("sprintf", esi, FMT, A8, slot_word, edi))
    opened = bool(open1)
    if mutation == "first_open_ignored":
        opened = True
    calls.append(("open", 0, esi, 0, HANDLE_SLOT))
    lang_slot = word(OFF_LANG) if mutation == "lang_call_skipped" else LANG_SENT
    handle_slot = word(OFF_HANDLE)
    eax = 0
    if opened:
        handle_slot = HANDLE_SENTS[0]
        if mutation != "close_skipped":
            calls.append(("close",
                          0 if mutation == "close_handle_wrong"
                          else HANDLE_SENTS[0]))
            eax = 0 if mutation == "eax_zero_on_success" else close_answer
        else:
            eax = open1
    else:
        if mutation != "id_check_dropped":
            calls.append(("id",))
        arm_a4 = bool(id_resp)
        if mutation == "id_check_dropped":
            arm_a4 = False
        if mutation == "id_test_inverted":
            arm_a4 = not arm_a4
        const = A4 if arm_a4 else A0
        if mutation == "second_path_wrong" and arm_a4:
            const = A0
        elif mutation == "third_path_wrong" and not arm_a4:
            const = A4
        calls.append(("sprintf", esi, FMT, A8, const, edi))
        opened2 = bool(open2)
        if mutation == "second_open_ignored":
            opened2 = True
        calls.append(("open", 0, esi, 0, HANDLE_SLOT))
        if opened2:
            handle_slot = HANDLE_SENTS[1]
            if mutation != "close_skipped":
                calls.append(("close",
                              0 if mutation == "close_handle_wrong"
                              else HANDLE_SENTS[1]))
                eax = 0 if mutation == "eax_zero_on_success" else close_answer
            else:
                eax = open2
    return {"eax": eax, "calls": calls,
            "slots": (lang_slot, handle_slot & MASK)}


MUTATIONS = ("lang_call_skipped", "lang_mode_wrong", "sprintf_path_wrong",
             "second_path_wrong", "third_path_wrong", "id_check_dropped",
             "id_test_inverted", "first_open_ignored", "second_open_ignored",
             "close_skipped", "close_handle_wrong", "eax_zero_on_success")

OBSERVABLES = ("eax", "calls", "slots")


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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} endgame_archive_open")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()