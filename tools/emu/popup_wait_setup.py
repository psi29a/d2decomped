# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x42f800 popup wait setup of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python popup_wait_setup.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0042f800

`FUN_0042f800` (122 bytes, 0x42f800..0x42f87a) is a straight-line setup
that ends on a tail `JMP 0x004fd060`, so it leaves no frame of its own.

    0042f800  PUSH ESI
    0042f801  CALL 0x0042f3f0                ; frees the popup controls
    0042f806  MOV ECX,0xde
    0042f80b  MOV dword ptr [0x00779954],0x1
    0042f815  MOV dword ptr [0x00779974],0x0
    0042f81f  CALL 0x0042f3a0                ; the popup record by index
    0042f824  MOV ESI,EAX
    0042f826  PUSH 0x0
    0042f828  PUSH ESI
    0042f829  CALL 0x004fa470                ; (control, flag): the modal control
    0042f82e  PUSH 0x1
    0042f830  PUSH ESI
    0042f831  CALL 0x004fa420                ; (control, on): +8 bit 3
    0042f836  MOV ECX,0xfc
    0042f83b  CALL 0x0042f3a0
    0042f840  PUSH 0x1
    0042f842  PUSH EAX
    0042f843  CALL 0x004fa420
    0042f848  MOV ECX,0xe0
    0042f84d  CALL 0x0042f3a0
    0042f852  MOV ESI,EAX
    0042f854  PUSH 0x1
    0042f856  PUSH ESI
    0042f857  CALL 0x004fa420
    0042f85c  MOV ECX,0xfb
    0042f861  CALL 0x0042f3a0
    0042f866  MOV ECX,0x147b
    0042f86b  CALL 0x00524a30                ; the TBL string, 0x147b PLEASE WAIT
    0042f870  MOV ECX,ESI
    0042f872  MOV EDX,EAX
    0042f874  POP ESI
    0042f875  JMP 0x004fd060                 ; the text line, control and text

The helpers are the ones frontend-mainmenus.md:29..35 names:
`FUN_0042f3a0(index)` is the popup list record, `FUN_0042f3f0` frees them,
`FUN_004fa470(control, flag)` sets the modal control and `FUN_004fa420(control,
on)` sets or clears its `+8` bit 3, and `FUN_00524a30(id)` is a TBL string.
`FUN_004fd060` is the 12-byte wrapper frontend-text-box.md:3 describes: the
control in `ECX`, the text in `EDX`, a colour 4 line. The two globals are
the ones the connecting screen sets (tcpip-menu.md, "Connecting screen"):
`DAT_00779954` to 1 and `DAT_00779974` to 0, the flag `FUN_0042f6d0`
returns. Only caller `FUN_00433810` (XrefsTo, 2026-12-11, `00433822`),
the account screen the CREATE NEW ACCOUNT path enters (frontend-mainmenus.md:265).

The emu stub writes `EAX` and leaves the other registers alone, so at the
return `EAX` is the tail call's answer, `ECX` the record 0xe0, `EDX` the
string answer, and `ESI`, `EBX`, `EDI` and `EBP` are what they came in
with. The observables are the ordered calls, the seven registers, the two
globals, `ESP` and the 0x10 bytes below the entry `ESP` (the saved `ESI`
and the last call's return word). `--mutation-check` plants one defect at
a time in the model and requires each of them to be caught. Checks game.exe
only.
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

FUNC = 0x42F800
NAME = "popup_wait_setup"
FREE = 0x42F3F0                             # frees the popup controls
GET = 0x42F3A0                              # the popup record by index (ECX)
MODAL = 0x4FA470                            # (control, flag), two stack words
FLAG = 0x4FA420                             # (control, on), two stack words
STRING = 0x524A30                           # the TBL string (ECX the id)
RIGHT = 0x4FD060                            # the colour 4 line, the tail jump
GLOBAL_ONE = 0x779954                       # set to 1
GLOBAL_TWO = 0x779974                       # set to 0
ID_POPUP = 0xDE                             # the modal record
ID_SECOND = 0xFC
ID_BOX = 0xE0                               # the record the tail adds to
ID_FOURTH = 0xFB
ID_TEXT = 0x147B                            # "PLEASE WAIT" (tcpip-menu.md)
CTRL = emu.HEAP + 0x10000                   # the fake popup records
CTRL_STRIDE = 0x400
CTRL_SIZE = 0x40000
TEXT = emu.HEAP + 0x30000                   # the fake string block
STRING_RETURN = 0x42F870                    # the address the string CALL left
FLAG_RETURN = 0x42F85C                      # the last flag CALL's return word
SAVED_ESI = 0x0C                            # ENTRY_ESP - 0x4, in the window
CALL_RETURN_WORD = 0x08                     # ENTRY_ESP - 0x8, in the window
SAVED_BOX = 0x04                            # ENTRY_ESP - 0xC, the pushed ESI
FLAG_WORD = 0x00                            # ENTRY_ESP - 0x10, the flag return
STACK_WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                     # machine.call reserves the return word
ESP_AFTER_RET = ENTRY_ESP + 4               # the tail JMP ends on the return word
CALL_LIMIT = 40000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("56"                  # PUSH ESI
                      "e8eafbffff"          # CALL 0x42f3f0
                      "b9de000000"          # MOV ECX,0xde
                      "c7055499770001000000"  # MOV dword ptr [0x779954],0x1
                      "c7057499770000000000"  # MOV dword ptr [0x779974],0x0
                      "e87cfbffff"          # CALL 0x42f3a0
                      "8bf0"                # MOV ESI,EAX
                      "6a00"                # PUSH 0x0
                      "56"                  # PUSH ESI
                      "e842ac0c00"          # CALL 0x4fa470
                      "6a01"                # PUSH 0x1
                      "56"                  # PUSH ESI
                      "e8eaab0c00"          # CALL 0x4fa420
                      "b9fc000000"          # MOV ECX,0xfc
                      "e860fbffff"          # CALL 0x42f3a0
                      "6a01"                # PUSH 0x1
                      "50"                  # PUSH EAX
                      "e8d8ab0c00"          # CALL 0x4fa420
                      "b9e0000000"          # MOV ECX,0xe0
                      "e84efbffff"          # CALL 0x42f3a0
                      "8bf0"                # MOV ESI,EAX
                      "6a01"                # PUSH 0x1
                      "56"                  # PUSH ESI
                      "e8c4ab0c00"          # CALL 0x4fa420
                      "b9fb000000"          # MOV ECX,0xfb
                      "e83afbffff"          # CALL 0x42f3a0
                      "b97b140000"          # MOV ECX,0x147b
                      "e8c0510f00"          # CALL 0x524a30
                      "8bce"                # MOV ECX,ESI
                      "8bd0"                # MOV EDX,EAX
                      "5e"                  # POP ESI
                      "e9e6d70c00")         # JMP 0x4fd060
assert len(STOCK) == 0x42F87A - FUNC, f"STOCK is {len(STOCK)} bytes"


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & 0xFFFFFFFF).to_bytes(4, "little")


def control_of(index):
    """The fake popup record the getter answers for an index."""
    return CTRL + CTRL_STRIDE * index


def incoming_of(case):
    """The registers the entry sees; the function reads none of them."""
    (seed,) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x2A2A0000 + low}


def text_of(case):
    (seed,) = case
    return TEXT + (seed & 0xFF)


def right_answer_of(case):
    (seed,) = case
    return 0x5A5A0000 + (seed & 0xFFFF)


def junk_one_of(case):
    (seed,) = case
    return 0x11111111 + seed


def junk_two_of(case):
    (seed,) = case
    return 0x22222222 + seed


def calls_of(case, mutation):
    """The ordered calls the entry should make."""
    (_,) = case
    ids = [ID_POPUP, ID_SECOND, ID_BOX, ID_FOURTH]
    if mutation == "first_id_not_de":
        ids[0] = ID_POPUP - 1
    if mutation == "second_id_not_fc":
        ids[1] = ID_SECOND - 1
    if mutation == "third_id_not_e0":
        ids[2] = ID_BOX - 1
    if mutation == "fourth_id_not_fb":
        ids[3] = ID_FOURTH - 1
    if mutation == "fourth_get_missing":
        ids = ids[:3]
    shift = 0x10 if mutation == "control_answer_shifted" else 0
    popup = control_of(ids[0]) + shift
    second = control_of(ids[1]) + shift
    box = control_of(ids[2]) + shift
    text = text_of(case)
    if mutation == "tail_text_not_string":
        text += 0x100
    tail = control_of(ids[2]) + shift
    if mutation == "tail_control_not_third":
        tail = control_of(ids[0]) + shift
    calls = []
    if mutation != "free_call_missing":
        calls.append(("free", ()))
    on = 0 if mutation == "flag_on_not_one" else 1
    flag = 1 if mutation == "modal_flag_not_zero" else 0
    for position, index in enumerate(ids):
        if mutation != "get_call_missing":
            calls.append(("get", (index,)))
        if position == 0:
            if mutation != "modal_call_missing":
                calls.append(("modal", (popup, flag)))
            if mutation != "flag_call_missing":
                calls.append(("flag", (popup, on)))
        elif position in (1, 2) and mutation != "flag_call_missing":
            control = (second, box)[position - 1]
            calls.append(("flag", (control, on)))
    if mutation != "string_call_missing":
        text_id = ID_TEXT + 1 if mutation == "text_id_not_147b" else ID_TEXT
        calls.append(("string", (text_id,)))
    if mutation != "right_call_missing":
        calls.append(("right", (tail, text)))
    if mutation == "modal_flag_swapped":
        for index, call in enumerate(calls):
            if call[0] == "modal":
                calls[index], calls[index + 1] = calls[index + 1], calls[index]
                break
    return tuple(calls)


def registers_of(case, mutation):
    """The seven registers at the return."""
    incoming = incoming_of(case)
    registers = dict(incoming)
    registers["eax"] = right_answer_of(case)   # the tail stub's answer
    registers["ecx"] = control_of(ID_BOX)      # MOV ECX,ESI before the JMP
    registers["edx"] = text_of(case)           # MOV EDX,EAX
    if mutation == "eax_not_right_answer":
        registers["eax"] = 0
    if mutation == "edx_not_text":
        registers["edx"] = 0
    if mutation == "ecx_not_third_control":
        registers["ecx"] = 0
    if mutation == "esi_not_restored":
        registers["esi"] = control_of(ID_BOX)
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebp_clobbered":
        registers["ebp"] = 0
    return registers


def globals_of(case, mutation):
    """The two globals: 1 at 0x779954 and 0 at 0x779974."""
    one = junk_one_of(case) if mutation == "global_one_not_set" else 1
    two = junk_two_of(case) if mutation == "global_two_not_set" else 0
    return (one, two)


def below_of(case, mutation):
    """The 0x10 bytes below the entry ESP, bottom to top: the last flag CALL's
    return word, the box record the last flag CALL's PUSH ESI left, the string
    CALL's return word, and the saved ESI."""
    (seed,) = case
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_esi_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "call_return_missing":
        below[CALL_RETURN_WORD:CALL_RETURN_WORD + 4] = dword(STRING_RETURN)
    below[FLAG_WORD:FLAG_WORD + 4] = dword(FLAG_RETURN)
    below[SAVED_BOX:SAVED_BOX + 4] = dword(control_of(ID_BOX))
    return bytes(below)


def model(case, mutation=None):
    """What the entry should leave."""
    one, two = globals_of(case, mutation)
    esp = ENTRY_ESP if mutation == "esp_not_after_ret" else ESP_AFTER_RET
    return {"calls": calls_of(case, mutation),
            "registers": registers_of(case, mutation),
            "global_one": one, "global_two": two, "esp": esp,
            "below": below_of(case, mutation)}


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the six helpers hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.case = None
        machine.hook(FREE, self.on_free, 0)
        machine.hook(GET, self.on_get, 0)
        machine.hook(MODAL, self.on_modal, 2)
        machine.hook(FLAG, self.on_flag, 2)
        machine.hook(STRING, self.on_string, 0)
        machine.hook(RIGHT, self.on_right, 0)

    def on_free(self, current):
        """The popup free: no arguments."""
        self.calls.append(("free", ()))
        return 0

    def on_get(self, current):
        """The record getter: ECX the index."""
        self.calls.append(("get", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return control_of(current.mu.reg_read(UC_X86_REG_ECX))

    def on_modal(self, current):
        """The modal control: the control and the flag on the stack."""
        self.calls.append(("modal", (current.arg(0), current.arg(1))))
        return 0

    def on_flag(self, current):
        """The +8 bit 3 setter: the control and the on flag on the stack."""
        self.calls.append(("flag", (current.arg(0), current.arg(1))))
        return 0

    def on_string(self, current):
        """The TBL string: ECX the id."""
        self.calls.append(("string", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return text_of(self.case)

    def on_right(self, current):
        """The tail: ECX the control, EDX the text."""
        self.calls.append(("right", (current.mu.reg_read(UC_X86_REG_ECX),
                                     current.mu.reg_read(UC_X86_REG_EDX))))
        return right_answer_of(self.case)

    def run(self, case):
        """The seed."""
        machine = self.machine
        mu = machine.mu
        self.calls = []
        self.case = case
        machine.w32(GLOBAL_ONE, junk_one_of(case))
        machine.w32(GLOBAL_TWO, junk_two_of(case))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[0]))
        incoming = incoming_of(case)
        machine.call(FUNC, limit=CALL_LIMIT, ecx=incoming["ecx"],
                     edx=incoming["edx"],
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        return {"calls": tuple(self.calls),
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "global_one": machine.r32(GLOBAL_ONE),
                "global_two": machine.r32(GLOBAL_TWO),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}

MUTATIONS = ("free_call_missing", "get_call_missing", "modal_call_missing",
             "flag_call_missing", "string_call_missing", "right_call_missing",
             "global_one_not_set", "global_two_not_set",
             "first_id_not_de", "second_id_not_fc", "third_id_not_e0",
             "fourth_id_not_fb", "text_id_not_147b", "modal_flag_not_zero",
             "flag_on_not_one", "tail_control_not_third",
             "tail_text_not_string", "eax_not_right_answer", "edx_not_text",
             "ecx_not_third_control", "esi_not_restored", "ebx_clobbered",
             "edi_clobbered", "ebp_clobbered", "esp_not_after_ret",
             "saved_esi_missing", "call_return_missing",
             "control_answer_shifted", "fourth_get_missing",
             "modal_flag_swapped")


def fixed_cases():
    """Four seeds; the function is straight-line, so every case walks the
    same calls with different incoming registers and answers."""
    return [(201,), (202,), (203,), (204,)]


def random_case(rng):
    """The seed."""
    return (rng.getrandbits(24),)


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed={case[0]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    raise SystemExit(main())