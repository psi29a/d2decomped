# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x506a90 control type-9 video frame of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python control_type9_video_frame.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00506a90

`FUN_00506a90` (128 bytes, 0x506a90..0x506b10) is the control type-9 frame
step: the record in `ECX` must carry the kind 9 at `+0` or the internal
error path runs, the flag word at `+8` must set bits 0 and 2 (the words at
`0x6ce268` and `0x6ce270` are the first entries of the `1 << i` table, as
the sibling `control_type9_run_callback` FUN_00506b10 reads them), a pending
flag protocol at `DAT_0087e968` may run the image load `FUN_00506910`
(`RET 0xc`, three stack words: the record, `0x87e860`, the byte at
`0x87e964`), and the video frame entry `FUN_004f5e40` (`RET 0x4`, one stack
word) runs on the record's `+0x140` sub-object:

    00506a90  PUSH ESI
    00506a91  MOV ESI,ECX
    00506a93  CMP dword ptr [ESI],0x9          ; the kind
    00506a96  JZ 0x00506ab7
    00506a98  PUSH 0xa4                        ; line 164
    00506a9d  CALL 0x00408090                  ; assert_caller_address
    00506aa2  PUSH EAX
    00506aa3  PUSH 0x6cc837                    ; the module word
    00506aa8  CALL 0x00408a60                  ; the diagnostic
    00506aad  ADD ESP,0xc
    00506ab0  PUSH -0x1
    00506ab2  CALL 0x00681e09                  ; the fatal exit, no return
    00506ab7  MOV EAX,dword ptr [ESI + 0x8]    ; the flag word
    00506aba  TEST dword ptr [0x006ce270],EAX  ; bit 2
    00506ac0  JZ 0x00506b0c
    00506ac2  TEST dword ptr [0x006ce268],EAX  ; bit 0
    00506ac8  JZ 0x00506b0c
    00506aca  CMP dword ptr [0x0087e968],0x0   ; the pending flag
    00506ad1  JZ 0x00506af9
    00506ad3  CMP byte ptr [0x0087e860],0x0
    00506ada  JZ 0x00506aef
    00506adc  MOVZX EAX,byte ptr [0x0087e964]
    00506ae3  PUSH EAX
    00506ae4  PUSH 0x87e860
    00506ae9  PUSH ESI
    00506aea  CALL 0x00506910                  ; the image load, RET 0xc
    00506aef  MOV dword ptr [0x0087e968],0x0   ; the pending flag clears
    00506af9  ADD ESI,0x140
    00506aff  PUSH ESI
    00506b00  CALL 0x004f5e40                  ; the video frame, RET 0x4
    00506b05  MOV EAX,0x1
    00506b0a  POP ESI
    00506b0b  RET
    00506b0c  XOR EAX,EAX
    00506b0e  POP ESI
    00506b0f  RET

`XrefsTo 0x506a90` on 2026-12-11 lists one data reference, the address
stored at `00506bde` inside `FUN_00506b70`. The stubs write `EAX`, `ESP`
and `EIP` only, so at the clean return `EAX` is 1 (or 0 when the flag word
misses a mask bit), `ESI` the incoming record the epilogue pops, and
`ECX`/`EDX`/`EBX`/`EBP`/`EDI` the incoming values. The load and the frame
leave their pushed words and return words in the window below the entry
`ESP` (the stubs pop the pointer but not the memory), so a run that loaded
leaves the load's return word `0x506aef` and the record at the bottom of
that window, and a run that reached the frame leaves the frame's return
word `0x506b05` and the `+0x140` sub-object on top of it. The kind miss
ends on the fatal exit with `ESI` the record, `EAX` 0 and the error words
in the window. `--mutation-check` plants one defect at a time in the model
and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x506A90
NAME = "control_type9_video_frame"
LOAD = 0x506910                            # FUN_00506910, the image load, RET 0xc
FRAME = 0x4F5E40                           # FUN_004f5e40, the video frame, RET 0x4
ADDRESS_CALL = 0x408090                    # FUN_00408090, hands back its call site
REPORT = 0x408A60                          # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                      # FUN_00681e09, exit(-1)
ERROR_LINE = 0xA4                          # line 164
ERROR_WORD = 0x6CC837                      # the module word
SITE = 0x506AA2                            # the address the CALL at 0x506a9d leaves
FATAL_RET = 0x506AB7                       # the address the CALL at 0x506ab2 leaves
REPORT_RET = 0x506AAD                      # the address the CALL at 0x506aa8 leaves
LOAD_RET = 0x506AEF                        # the address the CALL at 0x506aea leaves
FRAME_RET = 0x506B05                       # the address the CALL at 0x506b00 leaves
BIT_LOW = 0x6CE268                         # DAT_006ce268, the 1 << i table
BIT_HIGH = 0x6CE270                        # DAT_006ce270, three on
LOW_MASK = 1                               # bit 0
HIGH_MASK = 4                              # bit 2
PENDING = 0x87E968                         # DAT_0087e968, the pending flag
GATE_BYTE = 0x87E860                       # DAT_0087e860, the load gate byte
LOAD_BYTE = 0x87E964                       # DAT_0087e964, the load byte
TAG_KIND = 9
RECORD = emu.HEAP + 0x10000                # the fake record
R_FOUR = 0x04                              # the word no instruction reads
R_FLAGS = 0x08                             # the flag word
R_SUB = 0x140                              # the video sub-object
STACK_WINDOW = 0x18
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # no stack word
ESP_AFTER_RET = ENTRY_ESP + 4              # the bare RET ends on SP_INIT
EXIT_ESP = ENTRY_ESP - 0xC                 # the error path's deepest word
CALL_LIMIT = 200000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("56"                # PUSH ESI
                      "8bf1"              # MOV ESI,ECX
                      "833e09"            # CMP [ESI],0x9
                      "741f"              # JZ 0x506ab7
                      "68a4000000"        # PUSH 0xa4
                      "e8ee15f0ff"        # CALL 0x408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e8b31ff0ff"        # CALL 0x408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e852b31700"        # CALL 0x681e09
                      "8b4608"            # MOV EAX,[ESI + 0x8]
                      "850570e26c00"      # TEST [0x6ce270],EAX
                      "744a"              # JZ 0x506b0c
                      "850568e26c00"      # TEST [0x6ce268],EAX
                      "7442"              # JZ 0x506b0c
                      "833d68e9870000"    # CMP [0x87e968],0x0
                      "7426"              # JZ 0x506af9
                      "803d60e8870000"    # CMP byte [0x87e860],0x0
                      "7413"              # JZ 0x506aef
                      "0fb60564e98700"    # MOVZX EAX,byte [0x87e964]
                      "50"                # PUSH EAX
                      "6860e88700"        # PUSH 0x87e860
                      "56"                # PUSH ESI
                      "e821feffff"        # CALL 0x506910
                      "c70568e9870000000000"  # MOV [0x87e968],0x0
                      "81c640010000"      # ADD ESI,0x140
                      "56"                # PUSH ESI
                      "e83bf3feff"        # CALL 0x4f5e40
                      "b801000000"        # MOV EAX,0x1
                      "5e"                # POP ESI
                      "c3"                # RET
                      "33c0"              # XOR EAX,EAX
                      "5e"                # POP ESI
                      "c3")               # RET
assert len(STOCK) == 0x506B10 - FUNC, f"STOCK is {len(STOCK)} bytes"


class Fatal(Exception):
    """The fatal exit, which the real code does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & 0xFFFFFFFF).to_bytes(4, "little")


def low_of(case):
    (seed, _shape) = case
    return seed & 0xFFFF


def shape_of(case):
    return case[1]


def tag_of(case):
    """Shape 0's kind: 8 or 0, the miss the error path runs on."""
    (seed, shape) = case
    if shape == 0:
        return 8 if (seed >> 4) & 1 else 0
    return TAG_KIND


def flags_of(case):
    """Shape 1's flag word: the four miss combinations; the rest set both
    mask bits."""
    (seed, shape) = case
    if shape == 1:
        return (4, 1, 2, 6)[seed & 3]
    if shape == 0:
        return 0
    return HIGH_MASK | LOW_MASK


def pending_of(case):
    """DAT_0087e968: shape 2 leaves it 0, the others seed it non-zero."""
    (seed, shape) = case
    return 0 if shape == 2 else 0x77000000 + low_of(case)


def gate_of(case):
    """DAT_0087e860: shape 3 leaves the gate byte 0."""
    (seed, shape) = case
    return 0 if shape == 3 else 0x33


def load_byte_of(case):
    (seed, shape) = case
    if shape in (3, 4):
        return 0x2A + (seed & 0x0F)
    return 0x11


def four_of(case):
    (seed, shape) = case
    return 5 if shape >= 1 else 0x55550000 + low_of(case)


def incoming_of(case):
    low = low_of(case)
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": RECORD, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x4C000000 + low,
            "ebp": 0x2A2A0000 + low}


def plan(case, mutation):
    """What the run goes through: the error, the zero answer, the load and
    the frame, with the calls and the final pending flag."""
    (seed, shape) = case
    if tag_of(case) != TAG_KIND and mutation != "tag_check_missing":
        return {"error": True}
    flags_word = 5 if mutation == "flag_word_offset_wrong" else flags_of(case)
    if mutation == "mask_bits_inverted":
        zero = (flags_word & HIGH_MASK) != 0 or (flags_word & LOW_MASK) != 0
    else:
        zero = (flags_word & HIGH_MASK) == 0 or (flags_word & LOW_MASK) == 0
    if zero:
        return {"error": False, "zero": True, "calls": (),
                "eax": 1 if mutation == "eax_one_on_zero_path" else 0,
                "load": False, "frame": True}
    pending = pending_of(case)
    entered = pending != 0 or mutation == "pending_flag_check_missing"
    load = False
    calls = []
    if entered:
        gate = gate_of(case)
        if mutation == "byte_check_missing":
            do_load = True
        elif mutation == "byte_check_inverted":
            do_load = gate == 0
        else:
            do_load = gate != 0
        if do_load:
            load = True
            byte = load_byte_of(case)
            if mutation == "load_byte_from_flag_word":
                byte = pending & 0xFF
            if mutation == "load_args_swapped":
                calls.append(("load", (byte, GATE_BYTE, RECORD)))
            elif mutation == "load_second_arg_zero":
                calls.append(("load", (RECORD, 0, byte)))
            else:
                calls.append(("load", (RECORD, GATE_BYTE, byte)))
    final_pending = pending
    if entered and mutation != "pending_flag_never_cleared":
        final_pending = 0
    frame_arg = RECORD if mutation == "frame_arg_not_offset" \
        else RECORD + R_SUB
    if mutation != "frame_call_missing":
        calls.append(("frame", (frame_arg,)))
    return {"error": False, "zero": False, "calls": tuple(calls),
            "eax": 0 if mutation == "answer_not_one" else 1,
            "load": load, "frame": True, "entered": entered,
            "pending": final_pending}


def calls_of(case, mutation):
    plan_out = plan(case, mutation)
    if not plan_out["error"]:
        return plan_out["calls"]
    site = 0x506AA3 if mutation == "error_site_wrong" else SITE
    line = 0xA5 if mutation == "error_line_not_0xa4" else ERROR_LINE
    word = 0x6CC840 if mutation == "error_word_not_module" else ERROR_WORD
    verdict = 0 if mutation == "error_exit_not_minus_one" else 0xFFFFFFFF
    return (("address", (site,)), ("report", (word, site, line)),
            ("exit", (verdict,)))


def registers_of(case, mutation):
    incoming = incoming_of(case)
    registers = dict(incoming)
    plan_out = plan(case, mutation)
    if plan_out["error"]:
        registers["eax"] = SITE if mutation == "error_eax_not_zero" else 0
        registers["esi"] = incoming["esi"] if mutation == "error_esi_not_record" \
            else RECORD
        return registers
    registers["eax"] = plan_out["eax"]
    if not plan_out["zero"]:
        if mutation == "esi_not_popped":
            registers["esi"] = RECORD + R_SUB
        if mutation == "edx_clobbered":
            registers["edx"] = 0
        if mutation == "ecx_clobbered":
            registers["ecx"] = 0
        if mutation == "ebx_not_incoming":
            registers["ebx"] = RECORD
    return registers


def memory_of(case, mutation):
    (seed, shape) = case
    plan_out = plan(case, mutation)
    pending = pending_of(case)
    if not plan_out["error"] and not plan_out["zero"]:
        pending = plan_out["pending"]  # the run ends or answers 0 before
                                       # the pending flag is read otherwise
    return {"tag": tag_of(case), "four": four_of(case),
            "flags": flags_of(case), "bit_low": LOW_MASK,
            "bit_high": HIGH_MASK, "gate": gate_of(case),
            "load_byte": load_byte_of(case), "pending": pending}


def esp_of(case, mutation):
    if plan(case, mutation)["error"]:
        return EXIT_ESP + 4 if mutation == "error_esp_wrong" else EXIT_ESP
    return ENTRY_ESP if mutation == "esp_not_after_ret" else ESP_AFTER_RET


def ended_of(case, mutation):
    plan_out = plan(case, mutation)
    if plan_out["error"] and mutation != "error_not_fatal":
        return "exit"
    return "return"


def below_of(case, mutation):
    """The 0x18 bytes below the entry ESP: the pushed ESI on top, under it
    the frame's pushed word and return word, under them the load's, or the
    error path's four words when the run ends on the fatal exit."""
    (seed, shape) = case
    incoming = incoming_of(case)
    plan_out = plan(case, mutation)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "window_esi_missing":
        below[0x14:0x18] = dword(incoming["esi"])
    if plan_out["error"]:
        if mutation != "window_error_words_missing":
            below[0x04:0x08] = dword(REPORT_RET)
            below[0x08:0x0C] = dword(ERROR_WORD)
            below[0x0C:0x10] = dword(FATAL_RET)
            below[0x10:0x14] = dword(0xFFFFFFFF)
    elif not plan_out["zero"]:
        if mutation != "window_frame_words_missing":
            below[0x0C:0x10] = dword(FRAME_RET)
            below[0x10:0x14] = dword(RECORD + R_SUB)
        if plan_out["load"] and mutation != "window_load_words_missing":
            below[0x04:0x08] = dword(LOAD_RET)
            below[0x08:0x0C] = dword(RECORD)
    return bytes(below)


def model(case, mutation=None):
    """What the entry should leave."""
    return {"calls": calls_of(case, mutation),
            "registers": registers_of(case, mutation),
            "memory": memory_of(case, mutation),
            "esp": esp_of(case, mutation),
            "below": below_of(case, mutation),
            "ended": ended_of(case, mutation)}


def describe(key, got, want):
    return f"{key}: got={got!r} want={want!r}"


MUTATIONS = (
    "tag_check_missing", "error_line_not_0xa4", "error_word_not_module",
    "error_site_wrong", "error_exit_not_minus_one", "error_not_fatal",
    "error_esp_wrong", "window_error_words_missing", "error_esi_not_record",
    "error_eax_not_zero", "mask_bits_inverted", "eax_one_on_zero_path",
    "flag_word_offset_wrong", "pending_flag_check_missing",
    "pending_flag_never_cleared", "byte_check_missing", "byte_check_inverted",
    "load_byte_from_flag_word", "load_args_swapped", "load_second_arg_zero",
    "frame_arg_not_offset", "frame_call_missing", "answer_not_one",
    "esi_not_popped", "window_frame_words_missing", "window_load_words_missing",
    "window_esi_missing", "edx_clobbered", "ecx_clobbered",
    "ebx_not_incoming", "esp_not_after_ret",
)


class Rig:
    """One emulator running the frame step with the load, the frame and the
    three error-path callees hooked; the fatal exit stops the run."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        if machine.r32(BIT_LOW) != LOW_MASK or machine.r32(BIT_HIGH) != HIGH_MASK:
            raise SystemExit(f"the bit table moved: [0x{BIT_LOW:x}]="
                             f"{machine.r32(BIT_LOW):#x} [0x{BIT_HIGH:x}]="
                             f"{machine.r32(BIT_HIGH):#x}")
        self.calls = []
        self.exit_esp = 0
        machine.hook(LOAD, self.on_load, 3)
        machine.hook(FRAME, self.on_frame, 1)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_load(self, current):
        """FUN_00506910: the record, 0x87e860 and the load byte."""
        self.calls.append(("load", tuple(current.arg(index)
                                         for index in range(3))))
        return 0

    def on_frame(self, current):
        """FUN_004f5e40: the +0x140 sub-object."""
        self.calls.append(("frame", (current.arg(0),)))
        return 0

    def on_address(self, current):
        """FUN_00408090: hands back the address its CALL left."""
        site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, current):
        """FUN_00408a60: the module word, the call site and the line word
        the PUSH 0xa4 left, and 0."""
        self.calls.append(("report", tuple(current.arg(index)
                                           for index in range(3))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def run(self, case):
        self.calls = []
        self.exit_esp = 0
        machine = self.machine
        (seed, shape) = case
        incoming = incoming_of(case)
        machine.mu.mem_write(RECORD, pattern(0x180, seed))
        machine.w32(RECORD, tag_of(case))
        machine.w32(RECORD + R_FOUR, four_of(case))
        machine.w32(RECORD + R_FLAGS, flags_of(case))
        machine.w32(PENDING, pending_of(case))
        machine.mu.mem_write(GATE_BYTE, bytes([gate_of(case)]))
        machine.mu.mem_write(LOAD_BYTE, bytes([load_byte_of(case)]))
        machine.mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, ecx=RECORD, limit=CALL_LIMIT,
                         regs=dict(incoming))
        except Fatal:
            ended = "exit"
        regs = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX,
                "ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX,
                "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
                "ebp": UC_X86_REG_EBP}
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": {r: machine.mu.reg_read(regs[r]) for r in REGISTERS},
                "memory": {"tag": machine.r32(RECORD),
                           "four": machine.r32(RECORD + R_FOUR),
                           "flags": machine.r32(RECORD + R_FLAGS),
                           "bit_low": machine.r32(BIT_LOW),
                           "bit_high": machine.r32(BIT_HIGH),
                           "gate": machine.read(GATE_BYTE, 1)[0],
                           "load_byte": machine.read(LOAD_BYTE, 1)[0],
                           "pending": machine.r32(PENDING)},
                "esp": (self.exit_esp if ended == "exit"
                        else machine.mu.reg_read(UC_X86_REG_ESP)),
                "below": machine.read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)}


def check(rig, case, want):
    got = rig.run(case)
    label = f"FUN_{FUNC:08x} seed={case[0]} shape={case[1]}"
    if got["ended"] != want["ended"]:
        return f"{label} ended: got={got['ended']} want={want['ended']}"
    if got["calls"] != want["calls"]:
        return f"{label} calls: got={got['calls']!r} want={want['calls']!r}"
    for name in REGISTERS:
        if got["registers"][name] != want["registers"][name]:
            return describe(f"{label} registers {name}",
                            got["registers"][name], want["registers"][name])
    for name, value in want["memory"].items():
        if got["memory"][name] != value:
            return describe(f"{label} memory {name}", got["memory"][name], value)
    if got["esp"] != want["esp"]:
        return describe(f"{label} esp", got["esp"], want["esp"])
    if got["below"] != want["below"]:
        for i, (a, b) in enumerate(zip(got["below"], want["below"], strict=False)):
            if a != b:
                return (f"{label} below: first difference at +0x{i:x}: "
                        f"got=0x{a:02x} want=0x{b:02x} "
                        f"(length {len(got['below'])}/{len(want['below'])})")
    if want["ended"] == "return":
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return f"{label} did not return: eip=0x{eip:08x}"
    return None


def fixed_cases():
    return [(601, 0), (609, 0), (602, 1), (604, 1), (613, 1),
            (605, 2), (606, 3), (607, 4), (611, 4)]


def random_case(rng):
    return (rng.getrandbits(24), rng.randrange(5))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--exe", default=os.environ.get("D2D_GAME_EXE"))
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if not args.exe:
        parser.error("pass --exe /path/to/game.exe")
    exe = Path(args.exe).resolve()
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not the expected game.exe (sha256 {digest})")
    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += [random_case(rng) for _ in range(max(0, args.count - len(cases)))]
    for case in cases:
        problem = check(rig, case, model(case))
        if problem:
            raise SystemExit(f"FAIL {problem}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = None
            for case in cases:
                problem = check(rig, case, model(case, mutation))
                if problem:
                    caught = problem
                    break
            if caught is None:
                raise SystemExit(f"MUTATION NOT CAUGHT: FUN_{FUNC:08x}.{mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()