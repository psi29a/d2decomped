# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6bc030 guarded record send of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python record_guarded_send.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006bc030

`FUN_006bc030` (128 bytes, 0x6bc030..0x6bc0b0) takes the record in `ECX`,
the buffer in `EDX` and one stack word (the count), cleaned by its `RET 0x4`.

    006bc035  MOV ESI,ECX
    006bc037  TEST ESI,ESI
    006bc03b  JZ 0x006bc0a7           ; a null record
    006bc03d  CMP dword ptr [ESI + 0x2c],0x0
    006bc041  JNZ 0x006bc0a7          ; the closing flag
    006bc043  PUSH EDI
    006bc044  LEA EDI,[ESI + 0xc]
    006bc048  CALL dword ptr [0x006cc218]      ; EnterCriticalSection
    006bc04e  MOV EAX,dword ptr [EBP + 0x8]    ; the count word
    006bc051  MOV ECX,dword ptr [ESI + 0x8]    ; the socket
    006bc054  PUSH 0x0
    006bc056  PUSH EAX
    006bc057  PUSH EBX
    006bc058  PUSH ECX
    006bc059  CALL 0x006b017a        ; send(handle, buf, count, 0)
    006bc05e  CMP EAX,-0x1
    006bc061  JNZ 0x006bc095          ; answered
    006bc063  CALL 0x006b0168        ; WSAGetLastError
    006bc068  CMP EAX,0x2733
    006bc06d  MOV dword ptr [ESI + 0x34],EAX
    006bc070  JNZ 0x006bc084          ; another error

A null record or a set `+0x2c` closing flag answers -1 at once. Past them
the section at `+0xc` is taken (`EnterCriticalSection`, the slot at
`0x6cc218`) and `send` runs through the thunk at `0x6b017a` on the socket
at `+8`, the buffer, the count and 0. An answer of -1 runs `WSAGetLastError`
through the thunk at `0x6b0168` and stores the code at `+0x34`;
`WSAEWOULDBLOCK` (0x2733) leaves the section and answers 0, another code
stores error kind 4 at `+0x30`, skips the leave and answers -1; otherwise
the section leaves and the send answer comes back. The would-block and
answered exits leave through the slot at `0x6cc214` and answer through `ESI`.

`XrefsTo 0x6bc030` on 2026-12-11 lists one reference, the call at
`006bc881 -> 006bc030 [UNCONDITIONAL_CALL] in FUN_006bc860`
(`member_110_call_guarded`).

The rig hooks the two thunks and replaces both section import slots, so the
oracle records the socket, buffer, count and flags the send took, the
section each import ran on, the codes the record keeps and the 0x28 bytes
below the entry `ESP`. `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x6BC030
NAME = "record_guarded_send"
SEND_THUNK = 0x6B017A                        # JMP [0x6cc5b0], send
LASTERR_THUNK = 0x6B0168                     # JMP [0x6cc598], WSAGetLastError
ENTER_IAT = 0x006CC218                       # the EnterCriticalSection slot
LEAVE_IAT = 0x006CC214                       # the LeaveCriticalSection slot
WSAEWOULDBLOCK = 0x2733
SEND_RETURN = 0x6BC05E                       # the address the send CALL left
LASTERR_RETURN = 0x6BC068                    # the address the last-error CALL left
LEAVE_WOULD_BLOCK_RETURN = 0x6BC07B          # the would-block exit's leave CALL
LEAVE_ANSWERED_RETURN = 0x6BC09E             # the answered exit's leave CALL
SOCKET = 0x8                                 # the record's socket word
CLOSING = 0x2C                               # the record's closing flag
SECTION = 0xC                                # the record's critical section
KIND = 0x30                                  # the record's error kind word
CODE = 0x34                                  # the record's last-error code word
OBJ = emu.HEAP + 0x34000
OBJ_SIZE = 0x40
STACK_WINDOW = 0x28
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                      # machine.call reserves the return word
ESP_AFTER_RET = SP_INIT                      # the RET 0x4 pops it and the count
CALL_LIMIT = 200000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"               # PUSH EBP
                      "8bec"             # MOV EBP,ESP
                      "53"               # PUSH EBX
                      "56"               # PUSH ESI
                      "8bf1"             # MOV ESI,ECX
                      "85f6"             # TEST ESI,ESI
                      "8bda"             # MOV EBX,EDX
                      "746a"             # JZ 0x6bc0a7
                      "837e2c00"         # CMP dword ptr [ESI+0x2c],0x0
                      "7564"             # JNZ 0x6bc0a7
                      "57"               # PUSH EDI
                      "8d7e0c"           # LEA EDI,[ESI+0xc]
                      "57"               # PUSH EDI
                      "ff1518c26c00"     # CALL dword ptr [0x6cc218]
                      "8b4508"           # MOV EAX,[EBP+0x8]
                      "8b4e08"           # MOV ECX,[ESI+0x8]
                      "6a00"             # PUSH 0x0
                      "50"               # PUSH EAX
                      "53"               # PUSH EBX
                      "51"               # PUSH ECX
                      "e81c41ffff"       # CALL 0x6b017a
                      "83f8ff"           # CMP EAX,-0x1
                      "7532"             # JNZ 0x6bc095
                      "e80041ffff"       # CALL 0x6b0168
                      "3d33270000"       # CMP EAX,0x2733
                      "894634"           # MOV dword ptr [ESI+0x34],EAX
                      "7512"             # JNZ 0x6bc084
                      "57"               # PUSH EDI
                      "33f6"             # XOR ESI,ESI
                      "ff1514c26c00"     # CALL dword ptr [0x6cc214]
                      "5f"               # POP EDI
                      "8bc6"             # MOV EAX,ESI
                      "5e"               # POP ESI
                      "5b"               # POP EBX
                      "5d"               # POP EBP
                      "c20400"           # RET 0x4
                      "5f"               # POP EDI
                      "c7463004000000"   # MOV dword ptr [ESI+0x30],0x4
                      "5e"               # POP ESI
                      "83c8ff"           # OR EAX,0xffffffff
                      "5b"               # POP EBX
                      "5d"               # POP EBP
                      "c20400"           # RET 0x4
                      "57"               # PUSH EDI
                      "8bf0"             # MOV ESI,EAX
                      "ff1514c26c00"     # CALL dword ptr [0x6cc214]
                      "5f"               # POP EDI
                      "8bc6"             # MOV EAX,ESI
                      "5e"               # POP ESI
                      "5b"               # POP EBX
                      "5d"               # POP EBP
                      "c20400"           # RET 0x4
                      "5e"               # POP ESI
                      "83c8ff"           # OR EAX,0xffffffff
                      "5b"               # POP EBX
                      "5d"               # POP EBP
                      "c20400")          # RET 0x4
assert len(STOCK) == 0x6BC0B0 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def put(block, offset, value):
    """A dword at a negative window offset below the block's end."""
    out = bytearray(block)
    index = len(block) + offset
    out[index:index + 4] = dword(value)
    return bytes(out)


def values_of(case):
    """The record values the case carries: the object, the socket, the
    closing flag, the count word, the buffer, the send answer and the error
    code the rig feeds."""
    (seed, shape) = case
    low = seed & 0xFFFF
    return {"obj": 0 if shape == 0 else OBJ,
            "handle": (0x534F434B + low) & MASK,
            "closing": (1 + (low & 0xF)) if shape == 1 else 0,
            "word": (low * 7 + shape * 13) & 0xFFFF,
            "buf": (0x42554646 + low) & MASK,
            "answer": {2: 1 + (low & 0x3F), 3: -1, 4: -1, 5: 0}.get(shape, 0),
            "code": {3: WSAEWOULDBLOCK,
                     4: 0x2734 + (low & 0x3F)}.get(shape, 0)}


def incoming_of(case):
    """The registers the entry sees: the record in `ECX`, the buffer in
    `EDX`, the rest varied."""
    (seed, _) = case
    low = seed & 0xFFFF
    values = values_of(case)
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": values["obj"], "edx": values["buf"],
            "esi": 0x5E000000 + low, "edi": 0x4C000000 + low,
            "ebp": 0x2A2A0000 + low}


def route_of(case, mutation):
    """Which of the five routes the entry takes: an early -1 on a null
    record or the closing flag, an answered send, a would-block send and
    another send error."""
    (_, shape) = case
    if shape == 0 and mutation != "null_check_missing":
        return "early_null"
    if shape == 1 and mutation not in ("closing_check_missing",
                                       "closing_check_inverted"):
        return "early_closing"
    if shape in (0, 1):
        return "sent"            # the guard mutated away: the model walks in
    values = values_of(case)
    answer, code = values["answer"], values["code"]
    failed = (answer != -1) if mutation == "error_test_inverted" else (answer == -1)
    if not failed:
        return "sent"
    would_block = (code == WSAEWOULDBLOCK)
    if mutation == "wouldblock_not_handled":
        would_block = False
    if mutation == "wouldblock_value_wrong":
        would_block = (code == WSAEWOULDBLOCK + 1)
    return "wouldblock" if would_block else "other_error"


def initial_obj_of(case):
    """The record block as the rig seeds it: a pattern with the socket, the
    closing flag and the two sentinel words."""
    (seed, _) = case
    values = values_of(case)
    block = bytearray(pattern(OBJ_SIZE, seed))
    block[SOCKET:SOCKET + 4] = dword(values["handle"])
    block[CLOSING:CLOSING + 4] = dword(values["closing"])
    block[KIND:KIND + 4] = dword(0x66660000 + (seed & 0xFFFF))
    block[CODE:CODE + 4] = dword(0x66670000 + (seed & 0xFFFF))
    return bytes(block)


def obj_of(case, mutation):
    """The record block the entry should leave: the code at +0x34 on a
    failed send, the kind 4 at +0x30 on another error."""
    (seed, _) = case
    values = values_of(case)
    out = bytearray(initial_obj_of(case))
    route = route_of(case, mutation)
    if route in ("wouldblock", "other_error"):
        if mutation != "lasterr_code_not_stored":
            out[CODE:CODE + 4] = dword(values["code"])
        if route == "other_error":
            if mutation == "other_error_kind_not_4":
                out[KIND:KIND + 4] = dword(5)
            elif mutation != "other_error_kind_missing":
                out[KIND:KIND + 4] = dword(4)
    return bytes(out)


def window_of(case, mutation):
    """The 0x28 bytes below the entry ESP: the three saved registers of the
    prologue, then on a locked route the saved `EDI`, the send words and the
    return addresses the CALLs left. The section pointer and the leave
    return address land at -0x14 and -0x18 on the exits that leave."""
    (seed, _) = case
    values = values_of(case)
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "ebp_not_saved":
        below = put(below, -0x04, incoming["ebp"])
    below = put(below, -0x08, incoming["ebx"])
    below = put(below, -0x0C, incoming["esi"])
    route = route_of(case, mutation)
    if route in ("early_null", "early_closing"):
        return bytes(below)
    if mutation != "window_edi_missing":
        below = put(below, -0x10, incoming["edi"])
    if mutation != "window_send_words_missing":
        below = put(below, -0x1C, values["buf"])
        below = put(below, -0x20, values["handle"])
    below = put(below, -0x24, SEND_RETURN)
    if route == "sent":
        below = put(below, -0x14, values["obj"] + SECTION)
        below = put(below, -0x18, LEAVE_ANSWERED_RETURN)
    elif route == "wouldblock":
        below = put(below, -0x14, values["obj"] + SECTION)
        below = put(below, -0x18, LEAVE_WOULD_BLOCK_RETURN)
    else:
        below = put(below, -0x14, LASTERR_RETURN)
        below = put(below, -0x18, values["word"])
    return bytes(below)


def model(case, mutation=None):
    """What the entry should leave: the calls, the registers and `ESP`."""
    values = values_of(case)
    incoming = incoming_of(case)
    registers = dict(incoming)
    route = route_of(case, mutation)
    calls = []
    section = values["obj"] + SECTION
    if route in ("sent", "wouldblock", "other_error"):
        if mutation != "enter_call_missing":
            enter_arg = values["obj"] if mutation == "enter_arg_not_section" else section
            calls.append(("enter", (enter_arg,)))
        send_args = [values["handle"], values["buf"], values["word"], 0]
        if mutation == "send_handle_not_from_object":
            send_args[0] = 0
        if mutation == "send_args_swapped":
            send_args[0], send_args[1] = send_args[1], send_args[0]
        if mutation == "send_flags_not_zero":
            send_args[3] = 1
        calls.append(("send", tuple(send_args)))
        if route != "sent" and mutation != "lasterr_call_missing":
            calls.append(("lasterr", ()))
        if route in ("sent", "wouldblock"):
            if mutation != "leave_call_missing":
                leave_arg = 0 if mutation == "leave_arg_not_section" else section
                calls.append(("leave", (leave_arg,)))
        elif mutation == "leave_on_other_error":
            calls.append(("leave", (section,)))
    if route in ("early_null", "early_closing"):
        registers["eax"] = 0 if mutation == "eax_not_minus_one_on_early" else 0xFFFFFFFF
    elif route == "sent":
        registers["eax"] = 0 if mutation == "eax_answer_lost" else values["answer"]
    elif route == "wouldblock":
        registers["eax"] = 0
    else:
        registers["eax"] = 0xFFFFFFFF
    if route in ("sent", "wouldblock", "other_error"):
        registers["ecx"] = 0 if mutation == "ecx_not_handle" else values["handle"]
    if mutation == "edx_clobbered":
        registers["edx"] = 0
    if mutation == "ebx_not_incoming":
        registers["ebx"] = 0
    if mutation == "esi_clobbered_kept":
        registers["esi"] = values["obj"]
    if mutation == "edi_not_incoming":
        registers["edi"] = 0
    if mutation == "ebp_not_incoming":
        registers["ebp"] = 0
    esp = ENTRY_ESP if mutation == "esp_not_after_ret" else ESP_AFTER_RET
    return {"calls": tuple(calls), "ended": "return", "registers": registers,
            "esp": esp,
            "object": obj_of(case, mutation) if values["obj"] else b"",
            "below": window_of(case, mutation)}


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
    """One emulator with the send and last-error thunks hooked and both
    section import slots replaced."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.send_answer = 0
        self.lasterr_answer = 0
        for iat, name in ((ENTER_IAT, "enter"), (LEAVE_IAT, "leave")):
            stub = machine.r32(iat)
            machine.slots[stub] = (name, lambda current, kind=name: self.on_section(kind))
        machine.hook(SEND_THUNK, self.on_send, 4)
        machine.hook(LASTERR_THUNK, self.on_lasterr, 0)

    def on_section(self, kind):
        """Record the section the import ran on and answer 0, as the emu's
        own section stubs do."""
        self.calls.append((kind, (self.machine.arg(0),)))
        return 0, 1

    def on_send(self, current):
        """Record the four send words and answer the case's answer."""
        self.calls.append(("send", (current.arg(0), current.arg(1),
                                    current.arg(2), current.arg(3))))
        return self.send_answer

    def on_lasterr(self, current):
        """Record the call and answer the case's error code."""
        self.calls.append(("lasterr", ()))
        return self.lasterr_answer

    def run(self, case):
        """(the seed, the shape): the observables the entry leaves."""
        machine = self.machine
        mu = machine.mu
        (seed, _) = case
        values = values_of(case)
        if values["obj"]:
            mu.mem_write(values["obj"], initial_obj_of(case))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        self.calls = []
        self.send_answer = values["answer"]
        self.lasterr_answer = values["code"]
        incoming = incoming_of(case)
        machine.call(FUNC, values["word"], ecx=values["obj"], edx=values["buf"],
                     limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "object": bytes(mu.mem_read(values["obj"], OBJ_SIZE))
                          if values["obj"] else b"",
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}

MUTATIONS = ("null_check_missing", "closing_check_missing",
             "closing_check_inverted", "enter_call_missing",
             "enter_arg_not_section", "send_handle_not_from_object",
             "send_args_swapped", "send_flags_not_zero", "error_test_inverted",
             "lasterr_call_missing", "lasterr_code_not_stored",
             "wouldblock_not_handled", "wouldblock_value_wrong",
             "other_error_kind_not_4", "other_error_kind_missing",
             "leave_call_missing", "leave_arg_not_section",
             "leave_on_other_error", "eax_not_minus_one_on_early",
             "eax_answer_lost", "ecx_not_handle", "edx_clobbered",
             "ebx_not_incoming", "esi_clobbered_kept", "edi_not_incoming",
             "ebp_not_incoming", "ebp_not_saved", "window_edi_missing",
             "window_send_words_missing", "esp_not_after_ret")


def fixed_cases():
    """Six shapes: the null record, the closing flag, an answered send, a
    would-block send, another send error and a zero send answer, each twice
    under different seeds."""
    return [(801, 0), (802, 1), (803, 2), (804, 3), (805, 4), (806, 5),
            (807, 2), (808, 3), (809, 4), (810, 5), (811, 1), (812, 0)]


def random_case(rng):
    """The seed and one of the six shapes."""
    return (rng.getrandbits(24), rng.randrange(6))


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
                return (f"case {number} FUN_{FUNC:08x} shape={case[1]} "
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