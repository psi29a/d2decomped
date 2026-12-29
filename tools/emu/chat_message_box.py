# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00440140 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python chat_message_box.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00440140

`FUN_00440140` (0x440140..0x4401b4, 117 bytes) opens the chat screen's
one-line message box.  ECX carries the text and EDX the callback; the function
takes no stack word and ends in a plain `RET`:

    00440140  PUSH EBX
    00440141  PUSH ESI
    00440142  PUSH EDI
    00440143  MOV EDI,EDX                      ; the callback
    00440145  MOV EBX,ECX                      ; the text
    00440147  CALL 0x0043ea20                  ; chatdlg_stack_free
    0044014c  MOV EAX,0x21
    00440151  CALL 0x0043e9d0                  ; the box of the message
    00440156  MOV ESI,EAX
    00440158  PUSH 0x0
    0044015a  PUSH ESI
    0044015b  CALL 0x004fa470                  ; (box, 0): not modal
    00440160  PUSH 0x1
    00440162  PUSH ESI
    00440163  CALL 0x004fa420                  ; (box, 1): bit 3 of +8 set
    00440168  MOV EAX,0x22
    0044016d  CALL 0x0043e9d0                  ; its button
    00440172  PUSH 0x1
    00440174  PUSH EAX
    00440175  CALL 0x004fa420
    0044017a  MOV EAX,0x24
    0044017f  CALL 0x0043e9d0                  ; its text
    00440184  MOV ESI,EAX
    00440186  PUSH 0x1
    00440188  PUSH ESI
    00440189  CALL 0x004fa420
    0044018e  PUSH 0x0
    00440190  PUSH 0x0
    00440192  PUSH 0x0
    00440194  MOV EDX,EBX                      ; the text
    00440196  MOV ECX,ESI                      ; the text control
    00440198  CALL 0x004fc9b0                  ; put the text in that control
    0044019d  TEST EDI,EDI
    0044019f  MOV dword ptr [0x0077bda4],EDI   ; the callback
    004401a5  JNZ 0x004401b1
    004401a7  MOV dword ptr [0x0077bda4],0x43eb00
    004401b1  POP EDI
    004401b2  POP ESI
    004401b3  POP EBX
    004401b4  RET

chatdlg.md:337 records it as "ECX text, EDX callback: frees the stacked controls,
then entries 0x21, 0x22 and 0x24 with the text" and :39 as the setter of the
callback `FUN_0043eb10` reads, with `0x43eb00` standing in when none is given.
`XrefsTo 0x440140` on 2026-12-22 lists ten call sites: `FUN_00440DE0`,
`FUN_004412A0`, `FUN_004413E0`, `FUN_00442180`, `FUN_004423B0`, `FUN_004428D0`,
`FUN_004439F0`, `FUN_00446A00`, `FUN_00448E30` and `FUN_00448F60`.

The five callees are hooked: `0x43ea20` (the control stack), `0x43e9d0` (the
control entry lookup, which pushes on the stack at `DAT_0077ADA8` and answers the
entry), `0x4fa470` and `0x4fa420` (the `+8` bit setters of chatdlg.md) and
`0x4fc9b0` (the text setter).  Each hook records what it was handed.  The
observables of a case are that ordered log, the control-stack region and count,
`DAT_0077BDA4`, `DAT_0077BBF0`, the three `+8` words, seven registers, ESP and
`EIP == emu.RET_MAGIC`.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP, \
    UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP, \
    UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x440140
NAME = "chat_message_box"
STACK_FREE = 0x43EA20             # no argument, pops nothing
ENTRY = 0x43E9D0                  # (EAX an entry id), pops nothing
MODAL = 0x4FA470                  # (control, flag), pops 2
ENABLE = 0x4FA420                 # (control, on), pops 2
TEXT = 0x4FC9B0                   # (ECX a control, EDX a string, three words), pops 3
ENTRIES = (0x21, 0x22, 0x24)
CLOSE = 0x43EB00                  # the callback that only closes the box
STACK_COUNT = 0x77BBE8            # DAT_0077bbe8, the number of stacked controls
STACK_BASE = 0x77ADA8             # DAT_0077ada8, the array of stacked controls
CALLBACK = 0x77BDA4               # DAT_0077bda4, the callback the button reads
STAMP = 0x77BBF0                  # DAT_0077bbf0, cleared by the stack free
FLAGS = 0x6CE274                  # the word 0x4fa420 ORs in on a nonzero flag
UNFLAGS = 0x6CE2F4                # the word it ANDs in on a zero flag
SLOTS = 8                         # the stacked-control slots a case may hold
STACK_REGION = 4 * SLOTS
FLAGS_REGION = 0x40
CALLBACK_REGION = 0x20
STAMP_REGION = 0x20
GUARD = 0x20
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_TOP - 4            # emu.call writes the return word and no argument
ESP_AFTER_RET = ENTRY_ESP + 4     # the three pushes, popped again before the RET
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
KEYS = ("calls", "stack", "flags", "callback", "stamp", "registers", "esp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored zero shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; every case refills the watched regions and calls the function."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.stack_at = self.machine.alloc(STACK_REGION + 2 * GUARD) + GUARD
        self.flags_at = self.machine.alloc(FLAGS_REGION + 2 * GUARD) + GUARD
        self.callback_at = self.machine.alloc(CALLBACK_REGION + 2 * GUARD) + GUARD
        self.stamp_at = self.machine.alloc(STAMP_REGION + 2 * GUARD) + GUARD
        self.image = {name: bytes(self.machine.read(at, size)) for name, at, size in
                      (("flags", FLAGS, FLAGS_REGION),
                       ("callback", CALLBACK, CALLBACK_REGION),
                       ("stamp", STAMP, STAMP_REGION))}
        self.machine.hook(STACK_FREE, self.on_stack_free, 0)
        self.machine.hook(ENTRY, self.on_entry, 0)
        self.machine.hook(MODAL, self.on_modal, 2)
        self.machine.hook(ENABLE, self.on_enable, 2)
        self.machine.hook(TEXT, self.on_text, 3)
        self.calls = None

    def on_stack_free(self, e):
        self.calls.append(("stack_free",))
        return 0

    def on_entry(self, e):
        index = e.mu.reg_read(UC_X86_REG_EAX)
        self.calls.append(("entry", index))
        control = self.controls[index] if index in self.controls else 0
        self.stacked.append(control)
        return control

    def on_modal(self, e):
        self.calls.append(("modal", e.arg(0), e.arg(1)))
        return 0

    def on_enable(self, e):
        self.calls.append(("enable", e.arg(0), e.arg(1)))
        return 0

    def on_text(self, e):
        self.calls.append(("text", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1),
                           e.arg(2)))
        return 0

    def run(self, case):
        """(stacked, count, seed): call FUN_00440140 and report what it did."""
        stacked, count, seed = case
        machine = self.machine
        # stacked always holds SLOTS words; the three entries are a prefix of it.
        self.controls = {index: value for index, value in zip(ENTRIES, stacked, strict=False)}
        self.stacked = []
        self.calls = []
        machine.mu.mem_write(self.stack_at, pattern(STACK_REGION + 2 * GUARD, seed))
        machine.mu.mem_write(FLAGS, struct.pack("<I", FLAGS))
        machine.mu.mem_write(self.callback_at, pattern(CALLBACK_REGION + 2 * GUARD, seed + 2))
        machine.mu.mem_write(self.stamp_at, pattern(STAMP_REGION + 2 * GUARD, seed + 3))
        machine.w32(STACK_COUNT, count)
        for index in range(SLOTS):
            machine.w32(STACK_BASE + 4 * index, stacked[index])
        machine.w32(CALLBACK, 0)
        machine.w32(STAMP, 0x5A5A0000 | (seed & 0xFF))
        machine.call(FUNC, ecx=self.case_text,
                     edx=self.case_callback, limit=CALL_LIMIT)
        return {
            "calls": list(self.calls),
            "stack": bytes(machine.read(STACK_BASE, STACK_REGION)),
            "flags": bytes(machine.read(FLAGS, FLAGS_REGION)),
            "callback": bytes(machine.read(CALLBACK, CALLBACK_REGION)),
            "stamp": bytes(machine.read(STAMP, STAMP_REGION)),
            "registers": {name: machine.mu.reg_read(REGISTER[name]) for name in REGISTERS},
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


CALL_LIMIT = 200000


def fixed_cases():
    """(the stacked controls, the count, a label).  The text and the callback
    ride along in the case tuple built by build_case."""
    return [
        ([0] * SLOTS, 0, "an empty control stack"),
        ([0x70D000] * SLOTS, 3, "three of eight slots stacked"),
        ([0x70D000, 0, 0x70D060, 0, 0, 0, 0, 0], 8, "eight slots with holes"),
        ([0xFFFFFFFF] * SLOTS, SLOTS, "eight slots of all ones"),
        ([0x70D000] * SLOTS, 1, "eight stacked, a count of one"),
        ([0x1234, 0x56789ABC, 0x80000000, 0x7FFFFFFF, 1, 2, 3, 4], 4,
         "mixed slot values"),
    ]


def random_case(rng):
    """A fresh set of stacked controls and a fresh count."""
    count = rng.randrange(0, SLOTS + 1)
    stacked = [rng.choice([0, 0x70D000, rng.getrandbits(32)]) for _ in range(SLOTS)]
    return stacked, count, f"{count} stacked controls"


def build_case(rng, stacked, count, seed):
    """Attach the text, the callback and the answers to a case."""
    return {
        "stacked": stacked,
        "count": count,
        "seed": seed,
        "text": rng.choice([0, 0x70CDA4, rng.getrandbits(32) | 0x80]),
        "callback": rng.choice([0, 0x4428B0, rng.getrandbits(32) | 0x80]),
    }


def model(case, mutation=None, image=None):
    """What FUN_00440140 should do, from the disassembly and the case alone."""
    stacked = case["stacked"]
    text, callback = case["text"], case["callback"]
    box, button, body = (list(stacked) + [0, 0, 0])[:3]

    calls = [("stack_free",), ("entry", ENTRIES[0]), ("modal", box, 0)]
    if mutation == "the_modal_flag_is_one":
        calls[-1] = ("modal", box, 1)
    elif mutation == "the_modal_call_dropped":
        del calls[-1]
    calls.append(("enable", box, 1))
    calls.append(("entry", ENTRIES[1]))
    if mutation == "the_button_entry_is_the_sibling":
        calls[-1] = ("entry", 0x23)
    calls.append(("enable", button, 1))
    if mutation == "the_button_enable_flag_is_zero":
        calls[-1] = ("enable", button, 0)
    elif mutation == "the_button_enable_dropped":
        del calls[-1]
    calls.append(("entry", ENTRIES[2]))
    if mutation == "the_text_entry_dropped":
        del calls[-1]
    calls.append(("enable", body, 1))
    if mutation == "the_body_enable_flag_is_zero":
        calls[-1] = ("enable", body, 0)
    calls.append(("text", body, text, 0, 0, 0))
    if mutation == "the_text_box_is_the_button":
        calls[-1] = ("text", button, text, 0, 0, 0)
    elif mutation == "the_text_words_are_ones":
        calls[-1] = ("text", body, text, 1, 1, 1)

    stored = list(stacked)
    if mutation == "the_slots_cleared_by_the_caller":
        stored = [0] * SLOTS
    elif mutation == "one_slot_left_stacked":
        stored = [0] + stored[1:]

    flags = bytearray(struct.pack("<I", FLAGS if mutation != "the_flag_word_is_undone"
                                  else UNFLAGS))
    flags += image["flags"][4:]

    answer = callback or CLOSE
    if mutation == "the_callback_is_stored_as_given":
        answer = callback
    elif mutation == "the_close_callback_is_always_used":
        answer = CLOSE

    out_stack = bytearray()
    for index in range(SLOTS):
        out_stack += stored[index].to_bytes(4, "little")

    out_callback = bytearray(image["callback"])
    out_callback[0:4] = answer.to_bytes(4, "little")

    out_stamp = bytearray(image["stamp"])
    if mutation != "the_stamp_left_alone":
        out_stamp[0:4] = (0x5A5A0000 | (case["seed"] & 0xFF)).to_bytes(4, "little")

    registers = {name: 0 for name in REGISTERS}
    registers["edx"] = text
    registers["ecx"] = body
    if mutation == "the_registers_left_at_the_frame":
        registers["ebp"] = ENTRY_ESP - 12
    return {
        "calls": calls,
        "stack": bytes(out_stack),
        "flags": bytes(flags),
        "callback": bytes(out_callback),
        "stamp": bytes(out_stamp),
        "registers": registers,
        "esp": ESP_AFTER_RET,
    }


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("stack", "flags", "callback", "stamp"):
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return (f"first difference at +0x{index:x}: got=0x{left:02x} "
                        f"want=0x{right:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "calls":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"call[{index}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}"
        return "the registers differ but no field does"
    return f"got={got!r} want={want!r}"


MUTATIONS = (
    "the_button_entry_is_the_sibling", "the_text_entry_dropped",
    "the_modal_flag_is_one", "the_modal_call_dropped",
    "the_button_enable_flag_is_zero", "the_button_enable_dropped",
    "the_body_enable_flag_is_zero", "the_text_box_is_the_button",
    "the_text_words_are_ones", "the_slots_cleared_by_the_caller",
    "one_slot_left_stacked", "the_flag_word_is_undone",
    "the_callback_is_stored_as_given", "the_close_callback_is_always_used",
    "the_stamp_left_alone", "the_registers_left_at_the_frame",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = [build_case(rng, stacked, size, seed + number)
             for number, (stacked, size, _) in enumerate(fixed_cases())]
    while len(cases) < count:
        stacked, size, _ = random_case(rng)
        cases.append(build_case(rng, stacked, size, rng.getrandbits(16)))
    rig.case_callback = 0
    rig.case_text = 0
    for number, case in enumerate(cases):
        rig.case_callback = case["callback"]
        rig.case_text = case["text"]
        got = rig.run((case["stacked"], case["count"], case["seed"]))
        want = model(case, mutation, rig.image)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261222)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, 6)} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"  caught: {mutation}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} ({NAME})")


if __name__ == "__main__":
    main()