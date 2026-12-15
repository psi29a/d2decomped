# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004fd1b0 of game.exe 1.14d, the frame count of a kind 2 control, against
a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python image_frame_count.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004fd1b0

`FUN_004fd1b0` is 55 bytes. `Disasm 0x4fd1b0 0x4fd1e8` on 2026-12-10:

    004fd1b0  PUSH EBP
    004fd1b1  MOV EBP,ESP
    004fd1b3  MOV EAX,dword ptr [EBP + 0x8]
    004fd1b6  CMP dword ptr [EAX],0x2
    004fd1b9  JZ 0x004fd1da
    004fd1bb  PUSH 0xa9
    004fd1c0  CALL 0x00408090
    004fd1c5  PUSH EAX
    004fd1c6  PUSH 0x6cc837
    004fd1cb  CALL 0x00408a60
    004fd1d0  ADD ESP,0xc
    004fd1d3  PUSH -0x1
    004fd1d5  CALL 0x00681e09
    004fd1da  MOV EAX,dword ptr [EAX + 0x4]
    004fd1dd  PUSH EAX
    004fd1de  CALL 0x006019f0
    004fd1e3  POP EBP
    004fd1e4  RET 0x4

One stack word, a control, popped by the callee's `RET 0x4`. Its first word must be 2 or the internal error
raises (line 0xa9, `FUN_00408090` then `FUN_00408a60`, then `FUN_00681e09(-1)`).
Otherwise the control's `+4` goes to `FUN_006019f0` — the frame count
`chat_cels_set` (`FUN_00504d30`) reads for `DAT_0087e848` — and its answer is
the entry's. The `POP EBP` after the call only lands on the saved frame when
`FUN_006019f0` takes its word back, so the hook pops one.

`XrefsTo 0x4fd1b0` on 2026-12-10 lists two unconditional calls, at 0x42f93e in
`FUN_0042f890` and at 0x42f9bf in `FUN_0042f990`. The kind 2 controls are the
image controls of src-frontier.md, whose setters `image_set_4_and_48`
(`FUN_004fd070`) and `image_set_frame` (`FUN_004fd0b0`) check the same word.

The oracle hooks `FUN_006019f0` and the three error path calls, and gives the
entry a control whose first word the case seeds. The observables of a case: the
seven registers, the ESP, the call the hook recorded and the answer, the 0x20
bytes of the control, the 0x20 bytes under and above the entry ESP and a
0x20-byte guard. `--mutation-check` plants one defect at a time in the model:
an answer it would get wrong (`answer_is_zero`, `answer_is_the_control`,
`answer_is_word_4`), a forwarded word it would get wrong (`word_is_not_plus_four`,
`word_is_zero`, `frame_call_missing`), a wrong kind it would forward from
(`kind_check_skipped`), error path details it would get wrong (`site_is_wrong`,
`report_line_is_plus_one`, `report_name_is_wrong`, `address_call_missing`,
`report_call_missing`, `exit_code_is_zero`, `exit_esp_is_wrong`) and writes or
registers it would claim (`kind_cleared`, `control_window_rewritten`,
`below_written`, `above_written`, `guard_written`, `ebp_lost`, `ebx_lost`,
`esi_lost`, `edi_lost`, `esp_is_the_entry`, `esp_is_above_the_word`).

`d2d` has no counterpart of this count (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FD1B0
NAME = "image_frame_count"
STOCK = ("558bec8b4508833802741f68a9000000e8cbaef0ff506837c86c00"
         "e890b8f0ff83c40c6affe82f4c18008b400450e80d4810005dc20400")
KIND = 0x02                               # the control kind the entry demands
KIND_AT = 0x00                            # inside the control
FRAME_AT = 0x04                           # the control's frame count source
FRAME_CALL = 0x006019F0                   # FUN_006019f0, takes its word and pops it (the hook pops one)
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
SITE = 0x4FD1C5                           # the address FUN_00408090 hands back
LINE = 0xA9                               # the line the entry reports
REPORT_RETURN = 0x4FD1D0                  # the address the report CALL left
FRAME_RETURN = 0x4FD1E3                   # the address the frame CALL left
EXIT_RETURN = 0x4FD1DA                    # the address the exit CALL left
NAME_WORD = 0x6CC837                      # the file name word the entry pushes
CONTROL_SIZE = 0x20
WINDOW = 0x20
GUARD_SIZE = 0x20
GUARD = emu.HEAP + 0x40000                # a buffer the entry must not touch
MASK = 0xFFFFFFFF
CALL_LIMIT = 2000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                   # the return word plus one stack word
ESP_AFTER_RET = ENTRY_ESP + 8             # RET 0x4 pops the return and the word
SAVED_EBP = 0x1C                          # ENTRY_ESP - 0x4, the PUSH EBP
PUSHED_WORD = 0x18                        # ENTRY_ESP - 0x8, the PUSH EAX
FRAME_CALL_RETURN = 0x14                  # ENTRY_ESP - 0xc, the CALL's return word
EXIT_WORD = 0x18                          # ENTRY_ESP - 0x8, the PUSH -0x1
EXIT_CALL_RETURN = 0x14                   # ENTRY_ESP - 0xc, the exit CALL's word
TEXT_WORD = 0x10                          # ENTRY_ESP - 0x10, the file name
REPORT_RET_WORD = 0x0C                    # ENTRY_ESP - 0x14, the report CALL's word
CONTROL_WORD = ENTRY_ESP + 4              # the stack word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
ENTRY_REGISTERS = ("ebx", "esi", "edi", "ebp")   # what regs supplies

MUTATIONS = ("answer_is_zero", "answer_is_the_control", "answer_is_word_4",
             "word_is_not_plus_four", "word_is_zero", "frame_call_missing",
             "kind_check_skipped", "site_is_wrong", "report_line_is_plus_one",
             "report_name_is_wrong", "address_call_missing", "report_call_missing",
             "exit_code_is_zero", "exit_esp_is_wrong", "kind_cleared",
             "control_window_rewritten", "below_written", "above_written",
             "guard_written", "ebp_lost", "ebx_lost", "esi_lost", "edi_lost",
             "esp_is_the_entry", "esp_is_above_the_word")


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees beyond ECX and EDX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, kind, +4 word): the kind, another set, a wrong kind and a zero
    word."""
    return ((3, 0x00000002, 0x00000007), (5, 0x00000002, 0x7FFE0000),
            (7, 0x00000002, 0x00000000), (11, 0x00000001, 0x00000007),
            (13, 0x00000004, 0x00000009))


def random_case(rng):
    """A seed, the control's kind and its +4 word."""
    kind = KIND if rng.randrange(4) else rng.getrandbits(32)
    return (rng.getrandbits(16), kind, rng.getrandbits(32))


def model(case, mutation, rig):
    """What the entry should do, from the disassembly and the case inputs only."""
    (seed, kind, word) = case
    control = rig.control
    incoming = incoming_of(seed)
    forwards = kind == KIND or mutation == "kind_check_skipped"
    calls = ()
    exit_esp = 0
    answer = 0
    if forwards:
        calls = (("frame", (word,)),)
        answer = rig.answer
        if mutation == "answer_is_zero":
            answer = 0
        elif mutation == "answer_is_the_control":
            answer = control
        elif mutation == "answer_is_word_4":
            answer = rig.head
    else:
        calls = (("address", (SITE,)), ("report", (NAME_WORD, SITE, LINE)),
                 ("exit", (MASK,)))
        exit_esp = ENTRY_ESP - 0xC
        if mutation == "site_is_wrong":
            calls = (("address", (SITE + 1,)), ("report", (NAME_WORD, SITE + 1, LINE)),
                     ("exit", (MASK,)))
        elif mutation == "report_line_is_plus_one":
            calls = (("address", (SITE,)), ("report", (NAME_WORD, SITE, LINE + 1)),
                     ("exit", (MASK,)))
        elif mutation == "report_name_is_wrong":
            calls = (("address", (SITE,)), ("report", (NAME_WORD + 4, SITE, LINE)),
                     ("exit", (MASK,)))
        elif mutation == "address_call_missing":
            calls = (("report", (NAME_WORD, SITE, LINE)), ("exit", (MASK,)))
        elif mutation == "report_call_missing":
            calls = (("address", (SITE,)), ("exit", (MASK,)))
        elif mutation == "exit_code_is_zero":
            calls = (("address", (SITE,)), ("report", (NAME_WORD, SITE, LINE)),
                     ("exit", (0,)))

    registers = dict(incoming)
    registers["eax"] = answer
    if mutation == "ebp_lost":
        registers["ebp"] = 0
    elif mutation == "ebx_lost":
        registers["ebx"] = 0
    elif mutation == "esi_lost":
        registers["esi"] = 0
    elif mutation == "edi_lost":
        registers["edi"] = 0
    if not forwards:
        registers["ebp"] = ENTRY_ESP - 4   # the frame, which no POP EBP restores

    body = bytearray(pattern(CONTROL_SIZE, seed))
    body[KIND_AT:KIND_AT + 4] = dword(kind)
    body[FRAME_AT:FRAME_AT + 4] = dword(word)
    if mutation == "kind_cleared":
        body[KIND_AT:KIND_AT + 4] = dword(0)
    elif mutation == "control_window_rewritten":
        body = bytearray(pattern(CONTROL_SIZE, seed ^ 0x5A5A))

    below = bytearray(pattern(WINDOW, seed))
    below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if forwards:
        pushed = 0 if mutation == "word_is_zero" else word
        if mutation == "word_is_not_plus_four":
            pushed = rig.head
        below[PUSHED_WORD:PUSHED_WORD + 4] = dword(pushed)
        below[FRAME_CALL_RETURN:FRAME_CALL_RETURN + 4] = dword(FRAME_RETURN)
        if mutation == "frame_call_missing":
            below[FRAME_CALL_RETURN:FRAME_CALL_RETURN + 4] = pattern(4, seed)
    else:
        below[EXIT_WORD:EXIT_WORD + 4] = dword(MASK)
        below[EXIT_CALL_RETURN:EXIT_CALL_RETURN + 4] = dword(EXIT_RETURN)
        below[TEXT_WORD:TEXT_WORD + 4] = dword(NAME_WORD)
        below[REPORT_RET_WORD:REPORT_RET_WORD + 4] = dword(REPORT_RETURN)
    if mutation == "below_written":
        below = bytearray(dword(0) + bytes(below)[4:])

    above = dword(emu.RET_MAGIC) + dword(control) + pattern(WINDOW, seed)[8:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = bytes(GUARD_SIZE)

    if forwards:
        esp = ESP_AFTER_RET
        if mutation == "esp_is_the_entry":
            esp = ENTRY_ESP
        elif mutation == "esp_is_above_the_word":
            esp = ENTRY_ESP + 4
    else:
        esp = exit_esp
        if mutation == "exit_esp_is_wrong":
            esp = ENTRY_ESP - 4
    return {"ends": "return" if forwards else "exit", "calls": calls,
            "exit_esp": exit_esp, "registers": registers, "esp": esp,
            "control": bytes(body), "below": bytes(below), "above": above,
            "guard": guard}


OBSERVABLES = ("ends", "calls", "exit_esp", "registers", "esp", "control",
               "below", "above", "guard")
BYTES = ("control", "below", "above", "guard")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in BYTES:
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the entry over a control with the frame count and
    the three error path calls hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        want = bytes.fromhex(STOCK)
        if bytes(machine.read(FUNC, len(want))) != want:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        self.answer = 0
        self.head = 0
        machine.hook(FRAME_CALL, self.on_frame, 1)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        self.control = machine.alloc(CONTROL_SIZE)

    def on_frame(self, current):
        """FUN_006019f0: the pushed word, and a count of its own."""
        self.calls.append(("frame", (current.arg(0),)))
        return self.answer

    def on_address(self, current):
        """FUN_00408090: four bytes that hand back the address their CALL left."""
        site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, current):
        """FUN_00408a60: the file name, the call site and the line, and 0."""
        self.calls.append(("report", tuple(current.arg(index) for index in range(3))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def run(self, case):
        """(seed, kind, +4 word)."""
        (seed, kind, word) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        self.answer = 0x33000000 + (seed & 0xFFFF)
        self.head = int.from_bytes(pattern(4, seed), "little")
        mu.mem_write(self.control, pattern(CONTROL_SIZE, seed))
        machine.w32(self.control + KIND_AT, kind)
        machine.w32(self.control + FRAME_AT, word)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, dword(emu.RET_MAGIC) + dword(self.control)
                     + pattern(WINDOW, seed)[8:])
        ends = "return"
        try:
            machine.call(FUNC, self.control, limit=CALL_LIMIT,
                         ecx=incoming["ecx"], edx=incoming["edx"],
                         regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS))
        except Fatal:
            ends = "exit"
        return {"ends": ends, "calls": tuple(self.calls),
                "exit_esp": self.exit_esp,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ends == "exit"
                        else mu.reg_read(UC_X86_REG_ESP)),
                "control": bytes(mu.mem_read(self.control, CONTROL_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "eip": mu.reg_read(UC_X86_REG_EIP)}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation, rig)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:02x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["ends"] == "return" and got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{got['eip']:08x}")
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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())