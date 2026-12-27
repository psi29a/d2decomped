#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006C4BC0: scmd_handle_token — one Storm command-line token, first case that fits wins.

# gaps-runs: 006c4bc0

    cd tools/emu && .venv/bin/python scmd_handle_token.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x6C4BC0 0x6C4C98`, 2026-12-24; storm-cmd.md:88
and :92): EAX the cursor word's address, ECX the state, EDX the token, and
three stack words — a quoted flag, an extra callback and an error callback —
`RET 0xC`. An `@` token when not quoted goes whole to FUN_006c3f50 (EAX the
rest of the token; the stack carries the state, the cursor word's address and
both callbacks) and its answer is returned. Otherwise the first byte is looked
for in the set at 0x6fcc48 (`-/\0`, read from the image) with FUN_00413490 —
the pushed word keeps the cursor's high bytes, only `MOV AL` replaced them —
and a `-` or `/` when not quoted clears the state word and calls
FUN_006c4a00 on the text after the first character with the error callback,
returning its answer. A nonzero state word then applies the token through
FUN_006c4980 (ESI the state; the consumed count goes out at this frame's
third stack slot) and returns that answer. With the cursor set,
FUN_006c4820 applies the token to the record (EBX it, EAX the text, EDX the
same out slot); a zero answer returns 0 with no report, otherwise the cursor
takes the record's +4 word — clamped to 0 when that is signed ≤ 0 — and 1 is
returned. With no cursor the extra callback gets the token and its answer is
returned; with neither callback 0x85100065 is reported through FUN_006c3e10
(EDI the code, EBX the token) and 0 returned. EBX/ESI/EDI are restored on
every path. Sole caller FUN_006c4ec0 (storm-cmd.md:261). Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x6C4BC0 0x6C4C98 /tmp/d.txt

Every callee is a recorded stand-in (the find mirrors the real scan of the
set bytes read from the image), so the events are the claim. The extra
callback is game code at a planted address, hooked like any other; the error
callback is only ever recorded. The state word and the cursor word are real
memory, so the clear before FUN_006c4a00 and the cursor's clamped advance are
observable too.

Checks game.exe only: no d2d counterpart can be claimed yet.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDI, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "at_quoted_not_skipped",
    "dash_quoted_not_skipped",
    "pending_not_cleared",
    "switch_text_no_dash_skip",
    "count_out_slot_wrong",
    "next_negative_kept",
    "apply_failure_not_zero",
    "extra_result_dropped",
    "error_code_wrong",
    "ebx_clobbered",
    "esi_clobbered",
    "edi_clobbered",
    "esp_not_adjusted",
    "char_word_stale_high_bits",
)

FUNC = 0x6C4BC0
NAME = "scmd_handle_token"
STR_FIND = 0x413490               # str_find_char(string, char), RET 8: a recorded stand-in
RESP = 0x6C3F50                   # the response-file reader (EAX the name; stack state, cursor, callbacks)
SWITCH_PARSE = 0x6C4A00           # parses a switch (EDX the text, ECX the error callback; stack the state)
PENDING_APPLY = 0x6C4980          # applies the pending switch (ESI the state; stack text and out pointer)
APPLY_RECORD = 0x6C4820           # applies a value to one record (EBX it, EAX the text, EDX the out point)
ERROR_REPORT = 0x6C3E10           # reports an error (EDI the code, EBX the text; stack the callback)
EXTRA_CB_ADDR = 0x681A48          # a planted callback slot: game code hooked like any other, stdcall
ERR_CB_ADDR = 0x408090            # recorded only, never run here
SET_ADDR = 0x6FCC48               # the "-/\0" set the first byte is looked for in (read from the image)
REPORT_CODE = 0x85100065          # "Invalid argument: %s"
SENTINEL_BX = 0xB0B0B0B0          # EBX, ESI and EDI are pushed at entry and restored on every path
SENTINEL_SI = 0xE51E51E5
SENTINEL_DI = 0xD1D1D1D1


def label_for(address, names):
    """The planted buffers become names; anything else stays an address."""
    if address in names:
        return names[address]
    return f"{address & 0xFFFFFFFF:#x}"


class CaseFailure(Exception):
    pass


def base():
    """The stack top machine.call starts at; the three arguments sit above it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class Rig:
    """Every callee recorded; the find mirrors the real scan of the set bytes."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.names = {}            # address -> label of the planted buffers
        self.ptrs = {}             # the case's planted addresses
        self.case = None           # the case being verified
        self.set_bytes = bytes(machine.read(SET_ADDR, 8).split(b"\0")[0])
        machine.hook(STR_FIND, self.on_find, 2)
        machine.hook(RESP, self.on_resp, 4)
        machine.hook(SWITCH_PARSE, self.on_switch, 1)
        machine.hook(PENDING_APPLY, self.on_pending, 2)
        machine.hook(APPLY_RECORD, self.on_apply, 0)
        machine.hook(ERROR_REPORT, self.on_report, 1)
        machine.hook(EXTRA_CB_ADDR, self.on_extra, 1)

    def on_find(self, machine):
        index = self.set_bytes.find(bytes([machine.arg(1) & 0xFF]))
        self.events.append(("find", label_for(machine.arg(0), self.names), machine.arg(1)))
        return SET_ADDR + index if index >= 0 else 0

    def on_resp(self, machine):
        self.events.append(("resp", label_for(machine.arg(0), self.names),
                            label_for(machine.arg(1), self.names),
                            label_for(machine.arg(2), self.names),
                            label_for(machine.arg(3), self.names),
                            machine.mu.reg_read(UC_X86_REG_EAX)))
        return self.case.resp_result

    def on_switch(self, machine):
        self.events.append(("switch", machine.mu.reg_read(UC_X86_REG_EDX),
                            label_for(machine.arg(0), self.names),
                            label_for(machine.mu.reg_read(UC_X86_REG_ECX), self.names),
                            machine.r32(self.ptrs["state"])))
        return self.case.switch_result

    def on_pending(self, machine):
        out = machine.arg(1)
        machine.w32(out, self.case.consumed & 0xFFFFFFFF)
        self.events.append(("pending", label_for(machine.mu.reg_read(UC_X86_REG_ESI), self.names),
                            label_for(machine.arg(0), self.names), out))
        return self.case.pending_result

    def on_apply(self, machine):
        out = machine.mu.reg_read(UC_X86_REG_EDX)
        machine.w32(out, self.case.consumed & 0xFFFFFFFF)
        self.events.append(("apply", label_for(machine.mu.reg_read(UC_X86_REG_EBX), self.names),
                            label_for(machine.mu.reg_read(UC_X86_REG_EAX), self.names), out,
                            label_for(machine.mu.reg_read(UC_X86_REG_ECX), self.names)))
        return self.case.apply_result

    def on_report(self, machine):
        self.events.append(("report", machine.mu.reg_read(UC_X86_REG_EDI),
                            label_for(machine.mu.reg_read(UC_X86_REG_EBX), self.names),
                            label_for(machine.arg(0), self.names)))
        return self.case.report_result

    def on_extra(self, machine):
        self.events.append(("extra", label_for(machine.arg(0), self.names)))
        return self.case.extra_result


class Case:
    """One run: the token, the quoted flag, the state word and the cursor chain."""

    def __init__(self, token=b"value", quoted=0, pending=0, cursor_on=True,
                 next_raw=0x2222, apply_result=1, switch_result=1, pending_result=1,
                 resp_result=1, extra_result=0x5A, report_result=0, consumed=3,
                 extra_addr=EXTRA_CB_ADDR, err_addr=ERR_CB_ADDR):
        self.token = token
        self.quoted = quoted
        self.pending = pending
        self.cursor_on = cursor_on
        self.next_raw = next_raw
        self.apply_result = apply_result
        self.switch_result = switch_result
        self.pending_result = pending_result
        self.resp_result = resp_result
        self.extra_result = extra_result
        self.report_result = report_result
        self.consumed = consumed
        self.extra_addr = extra_addr
        self.err_addr = err_addr

    def arm(self, machine, rig):
        """Plant the token, state, cursor word and record; return every address."""
        token = machine.put(self.token + b"\0")
        rig.names[token] = "tok"
        rig.names[SET_ADDR] = "set"
        rig.names[EXTRA_CB_ADDR] = "extra_cb"
        rig.names[ERR_CB_ADDR] = "err_cb"
        state = machine.alloc(16)
        machine.w32(state, self.pending & 0xFFFFFFFF)
        rig.names[state] = "state"
        record = machine.alloc(16)
        machine.w32(record + 4, self.next_raw & 0xFFFFFFFF)
        rig.names[record] = "record"
        cursor = machine.alloc(4)
        machine.w32(cursor, record if self.cursor_on else 0)
        rig.names[cursor] = "cursor"
        return {"token": token, "state": state, "cursor": cursor, "record": record}


def plan(case, rig, mutation=None):
    """The events, EAX, ESP, the state word and the cursor word a real run must produce.

    One expectation bends per claim; every bend is observable on some fixed case.
    """
    token = rig.ptrs["token"]
    state = rig.ptrs["state"]
    cursor = rig.ptrs["cursor"]
    record = rig.ptrs["record"]
    out_slot = base() - 4                    # this frame's third stack slot, handed out as an out pointer twice
    esp = base() - 12 if mutation == "esp_not_adjusted" else base()   # a plain RET leaves the arguments
    state_after = case.pending & 0xFFFFFFFF
    cursor_after = record if case.cursor_on else 0

    def label(address):
        return label_for(address, rig.names)

    char_word = (cursor & 0xFFFFFF00) | case.token[0]   # only MOV AL replaced the cursor's bytes
    if mutation == "char_word_stale_high_bits":
        char_word = case.token[0]

    events = []
    if case.token[0:1] == b"@" and (not case.quoted or mutation == "at_quoted_not_skipped"):
        events.append(("resp", label(state), label(cursor), label(case.extra_addr),
                       label(case.err_addr), token + 1))
        return events, case.resp_result, esp, state_after, cursor_after

    found = case.token[0] in b"-/"           # the set at 0x6fcc48 is "-/\0"
    events.append(("find", label(SET_ADDR), char_word))
    if found and (not case.quoted or mutation == "dash_quoted_not_skipped"):
        text = token if mutation == "switch_text_no_dash_skip" else token + 1
        observed = case.pending if mutation == "pending_not_cleared" else 0   # the game code clears first
        events.append(("switch", text, label(state), label(case.err_addr), observed))
        return events, case.switch_result, esp, 0, cursor_after

    if case.pending != 0:
        out = base() - 8 if mutation == "count_out_slot_wrong" else out_slot
        events.append(("pending", label(state), label(token), out))
        return events, case.pending_result, esp, state_after, cursor_after

    if case.cursor_on:
        events.append(("apply", label(record), label(token), out_slot, label(state)))
        if case.apply_result == 0:
            failed = 1 if mutation == "apply_failure_not_zero" else 0
            return events, failed, esp, state_after, cursor_after   # no report, the cursor untouched
        nxt = case.next_raw & 0xFFFFFFFF
        signed = nxt - (1 << 32) if nxt >= 0x80000000 else nxt
        want = nxt if mutation == "next_negative_kept" else (0 if signed <= 0 else nxt)
        return events, 1, esp, state_after, want

    if case.extra_addr:
        result = 1 if mutation == "extra_result_dropped" else case.extra_result
        events.append(("extra", label(token)))
        return events, result, esp, state_after, cursor_after
    if case.err_addr:
        code = 0x8510006D if mutation == "error_code_wrong" else REPORT_CODE
        events.append(("report", code, label(token), label(case.err_addr)))
        return events, 0, esp, state_after, cursor_after
    return events, 0, esp, state_after, cursor_after


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [str(v) if isinstance(v, (str, bool))
                           else f"{v & 0xFFFFFFFF:#x}" for v in event[1:]]) + ")"
                          for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    rig.names = {}
    rig.case = case
    ptrs = case.arm(machine, rig)
    rig.ptrs = ptrs
    want = plan(case, rig, claim)
    machine.call(FUNC, case.quoted, case.extra_addr, case.err_addr,
                 ecx=ptrs["state"], edx=ptrs["token"],
                 regs={"eax": ptrs["cursor"], "ebx": SENTINEL_BX, "esi": SENTINEL_SI,
                       "edi": SENTINEL_DI}, limit=50000)
    mu = machine.mu
    diffs = []
    if rig.events != want[0]:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want[0])}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    eax = mu.reg_read(UC_X86_REG_EAX)
    if eax != want[1] & 0xFFFFFFFF:
        diffs.append(f"EAX left at {eax:#x}, the model wants {want[1] & 0xFFFFFFFF:#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != want[2]:
        diffs.append(f"ESP left at {esp:#x}, the model wants {want[2]:#x}")
    state_now = machine.r32(ptrs["state"])
    if state_now != want[3] & 0xFFFFFFFF:
        diffs.append(f"the state word is {state_now:#x}, the model wants {want[3] & 0xFFFFFFFF:#x}")
    cursor_now = machine.r32(ptrs["cursor"])
    if cursor_now != want[4] & 0xFFFFFFFF:
        diffs.append(f"the cursor word is {cursor_now:#x}, the model wants {want[4] & 0xFFFFFFFF:#x}")
    for name, register, sentinel in (("ebx", UC_X86_REG_EBX, SENTINEL_BX),
                                     ("esi", UC_X86_REG_ESI, SENTINEL_SI),
                                     ("edi", UC_X86_REG_EDI, SENTINEL_DI)):
        expect = 0 if claim == f"{name}_clobbered" else sentinel
        got = mu.reg_read(register)
        if got != expect:
            diffs.append(f"{name.upper()} left at {got:#x}, the model wants {expect:#x}")
    if any(event[0] in ("pending", "apply") for event in rig.events):
        count = machine.r32(base() - 4)
        if count != case.consumed & 0xFFFFFFFF:
            diffs.append(f"the out slot holds {count:#x}, the model wants {case.consumed & 0xFFFFFFFF:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(token=b"value", pending=0, cursor_on=True, next_raw=0x2222),   # a plain positional value
        Case(token=b"@file", quoted=0, cursor_on=False),                    # @ unquoted: the response file
        Case(token=b"@file", quoted=1, cursor_on=False),                    # @ quoted: no response file
        Case(token=b"-cr", quoted=0, pending=7, cursor_on=False),           # a switch parse clears the word
        Case(token=b"-s", quoted=1, pending=5, cursor_on=False),            # a quoted dash is not a switch
        Case(token=b"v2", next_raw=-2),                                     # a negative +4 clamps to 0
        Case(token=b"v3", next_raw=0),                                      # the end of the chain stays 0
        Case(token=b"f", apply_result=0),                                   # a failed apply returns 0
        Case(token=b"z", cursor_on=False, pending=0),                       # the extra callback answers
        Case(token=b"q", cursor_on=False, extra_addr=0),                    # no extra: the report fires
        Case(token=b"w", cursor_on=False, extra_addr=0, err_addr=0),        # neither callback: 0 silently
    ]


def random_cases(rng, count):
    """Tokens, flags and record chains of their own."""
    tokens = [b"a", b"val", b"-sw", b"/s", b"@file", b"-", b"/", b"@", b"//x"]
    cases = []
    for _ in range(count):
        cursor_on = rng.randrange(2) == 0
        cases.append(Case(
            token=rng.choice(tokens),
            quoted=rng.choice([0, 1]),
            pending=rng.choice([0, 0, 5, 7, -1]),
            cursor_on=cursor_on,
            next_raw=rng.choice([0, 0x2345, -1, -2, 0x7FFFFFFF]) if cursor_on else 0,
            apply_result=rng.randrange(2),
            switch_result=rng.choice([0, 1, 3]),
            pending_result=rng.choice([0, 1, 3]),
            resp_result=rng.choice([0, 1, 3]),
            extra_result=rng.choice([1, 7, 0x5A]),
            consumed=rng.randrange(16)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"token {case.token!r}, quoted {case.quoted}, pending {case.pending}, "
            f"cursor {'on' if case.cursor_on else 'off'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()