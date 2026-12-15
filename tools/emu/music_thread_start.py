# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x516510 music thread start of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python music_thread_start.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00516510

`FUN_00516510` (95 bytes, 0x516510..0x51656e) takes no argument and gives
nothing back. It guards on `DAT_00881810`, the thread handle, and otherwise
creates an event and a thread.

    00516510  PUSH EBP
    00516511  MOV EBP,ESP
    00516513  PUSH ECX
    00516514  CMP dword ptr [0x00881810],0x0    ; the thread handle
    0051651b  JZ 0x0051653c
    0051651d  PUSH 0xbc                         ; the line
    00516522  CALL 0x00408090                   ; the call site
    00516527  PUSH EAX
    00516528  PUSH 0x6cc837                     ; the empty file name
    0051652d  CALL 0x00408a60                   ; the diagnostic
    00516532  ADD ESP,0xc
    00516535  PUSH -0x1
    00516537  CALL 0x00681e09                   ; exit(-1)
    0051653c  PUSH 0x0                          ; lpName
    0051653e  PUSH 0x0                          ; bInitialState
    00516540  PUSH 0x1                          ; bManualReset
    00516542  PUSH 0x0                          ; lpEventAttributes
    00516544  CALL dword ptr [0x006cc228]       ; CreateEventA
    0051654a  MOV dword ptr [0x0088180c],EAX    ; the event handle
    0051654f  LEA EAX,[EBP - 0x4]               ; &local_8, the thread id slot
    00516552  PUSH EAX                          ; lpThreadId
    00516553  PUSH 0x0                          ; dwCreationFlags
    00516555  PUSH 0x0                          ; lpParameter
    00516557  PUSH 0x516250                     ; lpStartAddress
    0051655c  PUSH 0x0                          ; dwStackSize
    0051655e  PUSH 0x0                          ; lpThreadAttributes
    00516560  CALL dword ptr [0x006cc250]       ; CreateThread
    00516566  MOV dword ptr [0x00881810],EAX    ; the thread handle
    0051656b  MOV ESP,EBP
    0051656d  POP EBP
    0051656e  RET

`FUN_00408090` hands back the address its `CALL` left and `FUN_00408a60` is the
"Unrecoverable internal error" diagnostic (bit-buffer.md:20 names the trio with
`FUN_00681e09`); `DAT_006cc837` is the empty file name the other callers of the
trio push (arena-flag-apply.md:27, account_list_entry_add.py). Ghidra names the
two imports behind the `FF 15` slots: `DAT_0088180c = CreateEventA(NULL, 1, 0,
NULL)` and `DAT_00881810 = CreateThread(NULL, 0, FUN_00516250, NULL, 0,
&local_8)`. `FUN_00516250` is the frontend music thread, which wakes every
50 ms (sound.md:231 "Frontend music", repeated at src-frontier.md:155), and
`XrefsTo 0x516510` on 2026-12-10 lists the single caller `FUN_005140d0` at
0x51442f.

The `PUSH ECX` of 0x516513 lands on `[EBP - 0x4]`, the same slot the
`LEA EAX,[EBP - 0x4]` of 0x51654f hands to `CreateThread` as `lpThreadId`, so
the saved `ECX` is the slot the thread id is written into and the frame has no
`POP ECX`. The event's return address 0x51654a sits at `ESP - 0x1c` when
`CreateEventA` runs and the six `CreateThread` pushes overwrite it with their
own words, so only the thread's return address 0x516566 stays observable below
the entry `ESP`.

The observables are the ordered calls with their words, whether the run
returned or exited, the seven registers, `ESP`, the two global dwords and the
0x28 bytes below the entry `ESP`. `--mutation-check` plants one defect at a
time in the model and requires each of them to be caught. Checks game.exe
only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x516510
NAME = "music_thread_start"
ADDRESS = 0x408090                             # FUN_00408090, hands back its call site
REPORT = 0x408A60                              # FUN_00408a60, the diagnostic
EXIT = 0x681E09                                # FUN_00681e09, exit(-1)
TEXT = 0x6CC837                                # DAT_006cc837, the empty file name
LINE = 0xBC                                    # the line the assert is given
EVENT_IAT = 0x6CC228                           # CreateEventA
THREAD_IAT = 0x6CC250                          # CreateThread
EVENT_GLOBAL = 0x88180C                        # DAT_0088180c, the event handle
THREAD_GLOBAL = 0x881810                       # DAT_00881810, the thread handle
MUSIC_THREAD = 0x516250                        # FUN_00516250, the music thread
ADDRESS_RETURN = 0x516527                      # the address the assert CALL left
REPORT_RETURN = 0x516532                       # the address the diagnostic CALL left
EXIT_RETURN = 0x51653C                         # the address the exit CALL left
EVENT_RETURN = 0x51654A                        # the address CreateEventA left, overwritten later
THREAD_RETURN = 0x516566                       # the address CreateThread left
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                        # no argument, only the return word
FRAME_EBP = ENTRY_ESP - 4                      # PUSH EBP; MOV EBP,ESP
THREAD_ID_SLOT = FRAME_EBP - 4                 # [EBP - 0x4], over the saved ECX
STACK_WINDOW = 0x28                            # the ten words down to the frame
BELOW_BASE = ENTRY_ESP - 0x28
ESP_AFTER_RET = ENTRY_ESP + 4                  # the MOV ESP,EBP / POP EBP / RET
EXIT_ESP = ENTRY_ESP - 0x10                    # ESP inside the FUN_00681e09 hook
CALL_LIMIT = 40000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
# the walk arm, from BELOW_BASE
W_THREAD_RETURN = 0x04                         # ENTRY_ESP - 0x24
W_THREAD_ATTRIBUTES = 0x08                     # ENTRY_ESP - 0x20
W_STACK_SIZE = 0x0C                            # ENTRY_ESP - 0x1c, over the event return
W_START_ADDRESS = 0x10                         # ENTRY_ESP - 0x18
W_PARAMETER = 0x14                             # ENTRY_ESP - 0x14
W_FLAGS = 0x18                                 # ENTRY_ESP - 0x10
W_THREAD_ID_POINTER = 0x1C                     # ENTRY_ESP - 0x0c
W_SAVED_ECX = 0x20                             # ENTRY_ESP - 0x08, the thread id
W_SAVED_EBP = 0x24                             # ENTRY_ESP - 0x04
# the error arm, from BELOW_BASE
W_REPORT_RETURN = 0x10                         # ENTRY_ESP - 0x18
W_TEXT = 0x14                                  # ENTRY_ESP - 0x14
W_EXIT_RETURN = 0x18                           # ENTRY_ESP - 0x10
W_EXIT_CODE = 0x1C                             # ENTRY_ESP - 0x0c
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"              # PUSH EBP, MOV EBP,ESP
                      "51"                  # PUSH ECX
                      "833d1018880000"      # CMP dword ptr [0x881810],0x0
                      "741f"                # JZ 0x51653c
                      "68bc000000"          # PUSH 0xbc
                      "e8691befff"          # CALL 0x408090
                      "50"                  # PUSH EAX
                      "6837c86c00"          # PUSH 0x6cc837
                      "e82e25efff"          # CALL 0x408a60
                      "83c40c"              # ADD ESP,0xc
                      "6aff"                # PUSH -0x1
                      "e8cdb81600"          # CALL 0x681e09
                      "6a00"                # PUSH 0x0
                      "6a00"                # PUSH 0x0
                      "6a01"                # PUSH 0x1
                      "6a00"                # PUSH 0x0
                      "ff1528c26c00"        # CALL dword ptr [0x6cc228]
                      "a30c188800"          # MOV dword ptr [0x88180c],EAX
                      "8d45fc"              # LEA EAX,[EBP-0x4]
                      "50"                  # PUSH EAX
                      "6a00"                # PUSH 0x0
                      "6a00"                # PUSH 0x0
                      "6850625100"          # PUSH 0x516250
                      "6a00"                # PUSH 0x0
                      "6a00"                # PUSH 0x0
                      "ff1550c26c00"        # CALL dword ptr [0x6cc250]
                      "a310188800"          # MOV dword ptr [0x881810],EAX
                      "8be5"                # MOV ESP,EBP
                      "5d"                  # POP EBP
                      "c3")                 # RET
assert len(STOCK) == 0x51656F - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the walk arm does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def incoming_of(case):
    """The registers the entry sees; the entry keeps ECX and the other five."""
    seed = case[0]
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x2A2A0000 + low}


def answers_of(case):
    """What the two imports answer; the thread answer doubles as the thread id."""
    seed = case[0]
    return {"event": 0xE1110000 + (seed & 0xFFFF),
            "thread": 0x7A7A0000 + (seed & 0xFFFF)}


def guard_of(case, mutation):
    """The CMP of 0x516514: the thread handle set means the error arm."""
    (_, thread_handle) = case
    if mutation == "guard_reads_the_event_global":
        return True                      # the run seeds the event global nonzero
    return thread_handle != 0


def calls_of(case, mutation):
    """The ordered calls the entry makes, with the words each one took."""
    calls = []
    answers = answers_of(case)
    if guard_of(case, mutation):
        site = 0 if mutation == "address_site_is_not_the_return_address" else ADDRESS_RETURN
        if mutation != "address_call_missing":
            calls.append(("address", (site,)))
        if mutation != "report_call_missing":
            text = 0 if mutation == "text_is_not_the_empty_file_name" else TEXT
            line = 0 if mutation == "line_is_not_0xbc" else LINE
            calls.append(("report", (text, site, line)))
        code = 0 if mutation == "exit_code_is_not_minus_one" else MASK
        if mutation != "exit_call_missing":
            calls.append(("exit", (code,)))
    else:
        if mutation != "event_call_missing":
            manual = 0 if mutation == "event_is_not_manual_reset" else 1
            name = THREAD_GLOBAL if mutation == "event_name_is_not_null" else 0
            calls.append(("event", (0, manual, 0, name)))
        if mutation != "thread_call_missing":
            start = 0 if mutation == "start_is_not_the_music_thread" else MUSIC_THREAD
            attributes = THREAD_GLOBAL if mutation == "thread_attributes_is_not_null" else 0
            flags = 1 if mutation == "creation_flags_is_not_zero" else 0
            pointer = 0 if mutation == "thread_id_pointer_is_not_the_slot" else THREAD_ID_SLOT
            event = dword(answers["event"])
            if mutation == "event_global_is_not_written":
                event = pattern(4, case[0])
            calls.append(("thread", (attributes, 0, start, 0, flags, pointer,
                                      int.from_bytes(event, "little"))))
    return tuple(calls)


def below_of(case, mutation):
    """The 0x28 bytes below the entry ESP: the words the arm that ran left."""
    seed = case[0]
    incoming = incoming_of(case)
    answers = answers_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))

    def put(offset, value):
        below[offset:offset + 4] = dword(value)

    if guard_of(case, mutation):
        if mutation != "report_return_missing":
            put(W_REPORT_RETURN, REPORT_RETURN)
        if mutation != "text_word_missing":
            put(W_TEXT, TEXT)
        if mutation != "exit_return_missing":
            put(W_EXIT_RETURN, EXIT_RETURN)
        if mutation != "exit_word_missing":
            put(W_EXIT_CODE, MASK)
        if mutation != "saved_ecx_slot_is_not_the_frame_word":
            put(W_SAVED_ECX, incoming["ecx"])
        if mutation != "saved_ebp_missing":
            put(W_SAVED_EBP, incoming["ebp"])
        return bytes(below)
    if mutation != "thread_return_missing":
        put(W_THREAD_RETURN, THREAD_RETURN)
    if mutation != "thread_attributes_word_missing":
        put(W_THREAD_ATTRIBUTES, 0)
    if mutation != "stack_size_word_missing":
        put(W_STACK_SIZE, 0)
    if mutation != "start_address_word_missing":
        put(W_START_ADDRESS, MUSIC_THREAD)
    if mutation != "parameter_word_missing":
        put(W_PARAMETER, 0)
    if mutation != "flags_word_missing":
        put(W_FLAGS, 0)
    if mutation != "thread_id_pointer_word_missing":
        put(W_THREAD_ID_POINTER, THREAD_ID_SLOT)
    if mutation != "thread_id_is_not_written_to_the_slot":
        put(W_SAVED_ECX, answers["thread"])
    if mutation != "saved_ebp_missing":
        put(W_SAVED_EBP, incoming["ebp"])
    return bytes(below)


def globals_of(case, mutation):
    """The two global dwords: the event handle and the thread handle."""
    seed = case[0]
    answers = answers_of(case)
    (_, thread_handle) = case
    event = pattern(4, seed)
    thread = dword(thread_handle)
    if not guard_of(case, mutation):
        if mutation != "event_global_is_not_written":
            event = dword(answers["event"])
        if mutation != "thread_global_is_not_written":
            thread = dword(answers["thread"])
    return event, thread


def model(case, mutation=None):
    """What the entry should leave."""
    (_, _) = case
    incoming = incoming_of(case)
    answers = answers_of(case)
    registers = dict(incoming)
    ended = "return"
    if guard_of(case, mutation):
        registers["eax"] = 0                      # the diagnostic stub's answer
        registers["ebp"] = FRAME_EBP              # no POP EBP on this arm
        esp = EXIT_ESP
        ended = "exit"
    else:
        registers["eax"] = answers["thread"]      # the CreateThread stub's answer
        esp = ESP_AFTER_RET
    if mutation == "eax_is_not_the_thread_answer":
        registers["eax"] = 0
    if mutation == "ebp_is_not_the_frame_on_the_error_arm":
        registers["ebp"] = incoming["ebp"]
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "esp_is_not_after_ret":
        esp = ENTRY_ESP
    if mutation == "esp_is_not_the_exit_esp":
        esp = ENTRY_ESP - 0xC
    event, thread = globals_of(case, mutation)
    return {"calls": calls_of(case, mutation), "ended": ended,
            "registers": registers, "esp": esp,
            "event": event, "thread": thread,
            "below": below_of(case, mutation)}


MUTATIONS = ("guard_reads_the_event_global", "address_call_missing",
             "report_call_missing", "exit_call_missing", "event_call_missing",
             "thread_call_missing", "address_site_is_not_the_return_address",
             "text_is_not_the_empty_file_name", "line_is_not_0xbc",
             "exit_code_is_not_minus_one", "event_is_not_manual_reset",
             "event_name_is_not_null", "start_is_not_the_music_thread",
             "thread_attributes_is_not_null", "creation_flags_is_not_zero",
             "thread_id_pointer_is_not_the_slot", "report_return_missing",
             "exit_return_missing", "exit_word_missing",
             "text_word_missing", "thread_return_missing",
             "thread_attributes_word_missing", "stack_size_word_missing",
             "start_address_word_missing", "parameter_word_missing",
             "flags_word_missing", "thread_id_pointer_word_missing",
             "saved_ecx_slot_is_not_the_frame_word", "saved_ebp_missing",
             "thread_id_is_not_written_to_the_slot",
             "event_global_is_not_written", "thread_global_is_not_written",
             "eax_is_not_the_thread_answer", "ebp_is_not_the_frame_on_the_error_arm",
             "ebx_clobbered", "esi_clobbered", "edi_clobbered",
             "esp_is_not_after_ret", "esp_is_not_the_exit_esp")


def fixed_cases():
    """Four shapes: the thread handle clear or set, two seeds each."""
    return [(11, 0), (12, 0), (13, 0x5A5A0000), (14, 1)]


def random_case(rng):
    """The seed and the thread handle the guard reads."""
    return (rng.getrandbits(24), rng.choice((0, 0, 0, 1, 0x7A000000)))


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
    """One emulator with the three internal-error calls and both imports hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.answers = {}
        self.exit_esp = 0
        machine.hook(ADDRESS, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 0)
        for iat, name in ((EVENT_IAT, "event"), (THREAD_IAT, "thread")):
            stub = machine.r32(iat)
            machine.slots[stub] = (name, lambda current, kind=name: self.on_import(current, kind))

    def on_address(self, current):
        """FUN_00408090: the address its CALL left, and that address back."""
        site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, current):
        """FUN_00408a60: the file name, the call site, the line, and 0."""
        self.calls.append(("report", tuple(current.arg(index)
                                           for index in range(3))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the walk arm does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def on_import(self, current, kind):
        """CreateEventA or CreateThread: the words pushed, and a handle."""
        count = 4 if kind == "event" else 6
        words = tuple(current.arg(index) for index in range(count))
        if kind == "thread":
            words = words + (current.r32(EVENT_GLOBAL),)
        self.calls.append((kind, words))
        answer = self.answers[kind]
        if kind == "thread":
            slot = current.arg(5)
            if slot:
                current.mu.mem_write(slot, dword(answer))
        return (answer, count)

    def run(self, case):
        """(the seed, the thread handle the guard reads)."""
        machine = self.machine
        mu = machine.mu
        seed = case[0]
        incoming = incoming_of(case)
        self.calls = []
        self.exit_esp = 0
        self.answers = answers_of(case)
        mu.mem_write(EVENT_GLOBAL, pattern(4, seed))
        mu.mem_write(THREAD_GLOBAL, dword(case[1]))
        mu.mem_write(BELOW_BASE, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, limit=CALL_LIMIT,
                         regs=dict((name, incoming[name]) for name in REGISTERS))
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit"
                        else mu.reg_read(UC_X86_REG_ESP)),
                "event": bytes(mu.mem_read(EVENT_GLOBAL, 4)),
                "thread": bytes(mu.mem_read(THREAD_GLOBAL, 4)),
                "below": bytes(mu.mem_read(BELOW_BASE, STACK_WINDOW))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:06x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["ended"] != "return":
            continue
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
    main()