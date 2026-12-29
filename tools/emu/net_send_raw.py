# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0052ae50 (net_send_raw) of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python net_send_raw.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0052ae50

`FUN_0052ae50` (95 bytes, 0x52ae50..0x52aeb0) is the client transport's raw
send. net-join.md:110 documents it as `send(len, flag, buf)`; three stack words
and `RET 0xc`. `Disasm 0x52ae50 0x52aeb0` on 2026-12-22 gives the body:

    0052ae53  CMP dword ptr [0x00882b34],0x0 ; the receive buffer word
    0052ae5a  JNZ 0x0052ae62                 ; no buffer, no send
    0052ae5c  XOR EAX,EAX / RET 0xc          ; answers 0
    0052ae62  CALL 0x0052b7e0                ; the local-mode test
    0052ae69  JZ 0x0052aea0                  ; a remote mode goes to the socket
    0052ae6b  MOV EDX,[EBP + 0x8]            ; the length
    0052ae6e  CMP DX,0x204                   ; the largest packet
    0052ae73  JBE 0x0052ae94                 ; within it, deliver
    0052ae75  PUSH 0x1c6 / CALL 0x00408090   ; the internal-error path, line 0x1c6
    0052ae80  PUSH 0x6cc837 / CALL 0x00408a60
    0052ae8d  PUSH -0x1 / CALL 0x00681e09    ; exit(-1)
    0052ae94  MOV ECX,[EBP + 0x10]           ; the buffer
    0052ae97  CALL 0x0052b690                ; the local delivery, EDX keeps the length
    0052aea0  MOV EAX,[EBP + 0x8]            ; the length
    0052aea3  MOV ECX,[EBP + 0x10]           ; the buffer
    0052aea6  CALL 0x0052ae00                ; the socket send
    0052ae9c  POP EBP / RET 0xc

`XrefsTo 0x52ae50` on the same date lists nine call sites in eight functions:
`FUN_00477ee0`, `FUN_00478350` (the C->S packet sender net-packets.md
describes), the sites `0x477ebc` and `0x477fea` inside `d2d_c2s_ping` and
`d2d_c2s_join_request`, `FUN_00477ca0`, `FUN_004781d0` twice, `FUN_00477da0`
and `FUN_00478010` (`net_send_0x6a`, net-send-one-byte.md). None of those
callers has a names.tsv row; the two symbol names come from
net-send-one-byte.md:54.

The local-mode test `FUN_0052b7e0` (`Disasm 0x52b7e0 0x52b820`) reads the mode
word at `0x882d10` and answers 1 for mode 1, 1 for mode 2 and 0 otherwise, so
net-join.md:45's "modes 1 and 2 are local" is what the code shows. The local
delivery `FUN_0052b690` takes the buffer in ECX with the length in DX, checks
the same `0x204` bound (its own internal error is line `0x217`) and calls
`FUN_006bf370` (`qs_inject`, names.tsv) with the server handle at `0x882d08`,
the buffer, the zero-extended length and 0. The socket send `FUN_0052ae00`
pushes the socket word at `0x730ae0`, the buffer, the length, the flag and 0
and calls the `send` import through the thunk at `0x6b017a`; a `-1` answer runs
`WSAGetLastError` and, outside the local modes, clears the connected flag at
`0x882d04` under the lock at `0x882ce8`.

## The oracle

The three helpers and the three diagnostic callees are hooked with the nstacks
the call sites' cleanups imply, and the mode word, the buffer word, the socket
word and the server handle are seeded per case. Each case's observables are the
ordered helper call log, EAX, ESP and EIP. Fixed cases cover a null buffer
word, both local modes, a remote mode, a length at the bound and one above it,
and a mode word of 0. Random cases vary the mode, the buffer word, the length,
the flag and the helpers' answers. `--mutation-check` plants one defect at a
time in the model and requires each of them to be caught. Checks game.exe only;
d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x52AE50
NAME = "net_send_raw"
BUFFER_WORD = 0x882B34                       # the receive buffer; null answers 0
MODE_WORD = 0x882D10                         # the transport mode
SOCKET_WORD = 0x730AE0                       # the socket
SERVER_HANDLE = 0x882D08                     # the server handle the delivery uses
LOCAL_TEST = 0x52B7E0                        # FUN_0052b7e0, the local-mode test
LOCAL_DELIVER = 0x52B690                     # FUN_0052b690, the local delivery
SOCKET_SEND = 0x52AE00                       # FUN_0052ae00, the socket send
SEND_THUNK = 0x6B017A                        # JMP [0x6cc5b0], the send import
ASSERT_CALLER = 0x408090                     # FUN_00408090, the caller address
REPORT = 0x408A60                            # FUN_00408a60, the internal-error report
FATAL_EXIT = 0x681E09                        # FUN_00681e09, exit(-1)
DIAG_LINE = 0x1C6                            # the line this function pushes
REPORT_STRING = 0x6CC837                     # the empty string, then "Diablo 2.EXE"
LENGTH_BOUND = 0x204                         # the largest packet
ASSERT_RETURN = 0xCAFEBABE                   # what the caller-address hook answers
REPORT_RETURN = 0                            # what the report hook answers
FATAL_RETURN = 0xF00DBEEF                    # what the exit hook answers
DELIVER_RETURN = 0x11111111                  # what the local delivery answers
SEND_RETURN = 0x22222222                     # what the socket send answers
BUFFER = 0x30000000                          # a buffer address of its own
MASK = 0xFFFFFFFF
ENTRY_BYTES = 4                              # emu.call pushes one return word
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
CALL_LIMIT = 20_000


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks the helpers and the diagnostic callees; records the call order."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.mode = 1
        self.local_answer = 1
        self.deliver_answer = DELIVER_RETURN
        self.send_answer = SEND_RETURN
        machine.hook(LOCAL_TEST, self.on_local_test, 0)
        machine.hook(LOCAL_DELIVER, self.on_local_deliver, 0)
        machine.hook(SEND_THUNK, self.on_socket_send, 4)
        machine.hook(ASSERT_CALLER, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_fatal, 1)

    def on_local_test(self, machine):
        self.events.append(("local_test", self.mode))
        return self.local_answer

    def on_local_deliver(self, machine):
        """The delivery takes the buffer in ECX and the length in DX."""
        mu = machine.mu
        self.events.append(("deliver", mu.reg_read(UC_X86_REG_ECX),
                            mu.reg_read(UC_X86_REG_EDX) & 0xFFFF))
        return self.deliver_answer

    def on_socket_send(self, machine):
        """The send import receives the socket, the buffer, the length and the
        flags, in that order, as the four words FUN_0052ae00 pushes."""
        self.events.append(("socket_send", machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return self.send_answer

    def on_assert(self, machine):
        self.events.append(("assert", machine.arg(0)))
        return ASSERT_RETURN

    def on_report(self, machine):
        self.events.append(("report", machine.arg(0), machine.arg(1), machine.arg(2)))
        return REPORT_RETURN

    def on_fatal(self, machine):
        self.events.append(("fatal", machine.arg(0)))
        return FATAL_RETURN


class Case:
    """One send: the state it starts from and the answers its helpers give."""

    def __init__(self, buffer_word=BUFFER, mode=1, local_answer=1, length=1,
                 flag=0, deliver_answer=DELIVER_RETURN, send_answer=SEND_RETURN,
                 socket=0x1234, handle=0x5678, buffer_ptr=BUFFER):
        self.buffer_word = buffer_word
        self.mode = mode
        self.local_answer = local_answer
        self.length = length
        self.flag = flag
        self.deliver_answer = deliver_answer
        self.send_answer = send_answer
        self.socket = socket
        self.handle = handle
        self.buffer_ptr = buffer_ptr

    def arm(self, machine):
        machine.w32(BUFFER_WORD, self.buffer_word)
        machine.w32(MODE_WORD, self.mode)
        machine.w32(SOCKET_WORD, self.socket)
        machine.w32(SERVER_HANDLE, self.handle)


def simulate(case, machine_socket, machine_handle, mutation=None):
    """The calls a send makes and the answer it returns."""
    events = []
    if case.buffer_word == 0 and mutation != "null_buffer_ignored":
        return events, 0

    mode = case.mode
    local = case.local_answer
    if mutation == "local_answer_ignored":
        local = 1 if mode else 0
    events.append(("local_test", mode))

    if local:
        length = case.length
        if mutation == "bound_check_dropped":
            within = True
        elif mutation == "bound_check_off_by_one":
            within = length <= LENGTH_BOUND - 1
        elif mutation == "bound_word_widened":
            within = length <= LENGTH_BOUND          # the compare reads the whole word
        else:
            within = (length & 0xFFFF) <= LENGTH_BOUND
        if not within:
            events.append(("assert", DIAG_LINE))
            line = DIAG_LINE if mutation != "diagnostic_line_wrong" else DIAG_LINE - 1
            text = REPORT_STRING if mutation != "report_string_wrong" else 0
            events.append(("report", text, ASSERT_RETURN, line))
            status = MASK if mutation != "fatal_status_wrong" else 0
            events.append(("fatal", status))
        # the delivery takes the buffer pointer, not the buffer word
        buffer = case.buffer_ptr if mutation != "deliver_buffer_wrong" else case.buffer_ptr + 4
        if mutation != "deliver_dropped":
            events.append(("deliver", buffer, case.length & 0xFFFF))
        return events, case.deliver_answer

    length = case.length
    if mutation == "send_length_wrong":
        length = length + 1
    # the remote path passes the buffer pointer it was handed, not the buffer word
    buffer = case.buffer_ptr if mutation != "send_buffer_wrong" else case.buffer_ptr + 4
    if mutation != "socket_send_dropped":
        events.append(("socket_send", machine_socket, buffer, length, 0))
    return events, case.send_answer


def run_case(machine, rig, case, mutation=None):
    """One real send against the model; compares the log, EAX, ESP and EIP."""
    rig.events = []
    rig.mode = case.mode
    rig.local_answer = case.local_answer
    rig.deliver_answer = case.deliver_answer
    rig.send_answer = case.send_answer
    case.arm(machine)

    want_events, want_answer = simulate(case, machine.r32(SOCKET_WORD),
                                        machine.r32(SERVER_HANDLE), mutation)
    answer = machine.call(FUNC, case.length, case.flag, case.buffer_ptr, limit=CALL_LIMIT)

    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {rig.events}, the model wants {want_events}")
    if answer != want_answer & MASK:
        diffs.append(f"EAX {answer:#x} want {want_answer & MASK:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("the RET 0xc did not unwind to a real return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != STACK_BASE:
        diffs.append(f"ESP {esp:#x} want {STACK_BASE:#x}: the three stack words are gone")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


MUTATIONS = [
    "null_buffer_ignored",
    "local_answer_ignored",
    "bound_check_dropped",
    "bound_check_off_by_one",
    "bound_word_widened",
    "diagnostic_line_wrong",
    "report_string_wrong",
    "fatal_status_wrong",
    "deliver_buffer_wrong",
    "deliver_dropped",
    "socket_send_dropped",
    "send_length_wrong",
    "send_buffer_wrong",
]


def fixed_cases():
    """A null buffer word, both local modes, a remote mode, a length at the
    bound and one above it, and a mode word of 0; each bend diverges on at
    least one of them."""
    return [
        Case(buffer_word=0),                                  # no buffer: answers 0
        Case(mode=1, local_answer=1, length=1),               # local mode 1
        Case(mode=2, local_answer=1, length=LENGTH_BOUND),    # local mode 2, at the bound
        Case(mode=0, local_answer=0, length=1),               # remote: the socket send
        Case(mode=1, local_answer=1, length=LENGTH_BOUND + 1),  # over the bound
        Case(mode=0, local_answer=1, length=0),               # a local mode, no bytes
        Case(mode=3, local_answer=0, length=0x205),           # a mode outside 1 and 2
        Case(mode=1, local_answer=1, length=0x10204),         # a length whose high word clears the bound
    ]


def random_case(rng):
    """A send of any mode, buffer word, length, flag and helper answer."""
    return Case(buffer_word=rng.choice([BUFFER, 0, rng.getrandbits(32)]),
                buffer_ptr=rng.choice([BUFFER, BUFFER + 0x40, rng.getrandbits(32) & 0x7FFFFFFF]),
                mode=rng.choice([0, 1, 2, 3, rng.getrandbits(32)]),
                local_answer=rng.choice([0, 1]),
                length=rng.choice([0, 1, LENGTH_BOUND, LENGTH_BOUND + 1,
                                   rng.getrandbits(16), rng.getrandbits(32)]),
                flag=rng.choice([0, 1, 2, rng.getrandbits(32)]),
                deliver_answer=rng.getrandbits(32),
                send_answer=rng.getrandbits(32))


def describe(case):
    return (f"buffer word {case.buffer_word:#x}, pointer {case.buffer_ptr:#x}, "
            f"mode {case.mode}, local {case.local_answer}, length {case.length:#x}, "
            f"flag {case.flag:#x}")


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        try:
            run_case(machine, rig, case, mutation)
        except (CaseFailure, RuntimeError) as err:
            return f"case {number} FUN_{FUNC:08x} {describe(case)}: {err}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=50)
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
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()