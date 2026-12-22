# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's edit box change-callback setter FUN_004fdb00 against a model written from
its disassembly.

Run: cd tools/emu && ./.venv/bin/python editbox_set_26c.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 004fdb00

    004fdb00  TEST ECX,ECX                   ; a null control is an error, not an empty box
    004fdb02  JNZ 0x004fdb23
    004fdb04  PUSH 0x86                      ; line 0x86
    004fdb09  CALL 0x00408090                ; the file name for that line
    004fdb0e  PUSH EAX
    004fdb0f  PUSH 0x6cc837                  ; the source file's own name
    004fdb14  CALL 0x00408a60
    004fdb19  ADD ESP,0xc
    004fdb1c  PUSH -0x1
    004fdb1e  CALL 0x00681e09                ; the fatal exit; it does not come back here
    004fdb23  CMP dword ptr [ECX],0x1        ; the control has to be an edit box (kind 1)
    004fdb26  JZ 0x004fdb2f
    004fdb28  PUSH 0x88                      ; and line 0x88 says so
    004fdb2d  JMP 0x004fdb09
    004fdb2f  MOV dword ptr [ECX + 0x26c],EDX ; the change callback goes in
    004fdb35  RET

(`Disasm 004FDB00..004FDB80`, 128 bytes, read on 2026-12-21; the entry ends at the bare `RET` of
0x4fdb35 and FUN_004fdc70 follows at 0x4fdc70.) A thiscall with ECX the control and EDX the value, no
stack words of its own. A null ECX takes the assert path at line 0x86, any other control kind than 1
the one at line 0x88, and both reach the same three calls — `FUN_00408090` for the file name, then
`FUN_00408a60` with the string at `0x6cc837`, which cleans nothing since the code adds 0xc itself, then
`FUN_00681e09(-1)`. Otherwise the dword at `+0x26c` takes EDX and nothing else moves.

`XrefsTo 004fdb00` lists ten call sites, each in a screen that fills one edit box, and each of them
passes a code address: `0x436d40` twice in `FUN_00436d50` (0x436de9 and 0x436e2d, the register screen's
two boxes), `0x433be0` twice in `FUN_00435330`, `0x433bd0` in `FUN_00435580`, `0x43db90` in
`FUN_0043fc20` and `FUN_00441b70`, then `0x4456a0`, `0x4456b0` and `0x4456c0` in `FUN_00445ff0`.
d2win-messages.md:123 calls `+0x26c` the change callback; names.tsv:1722 and src-frontier.md:100 name
this `editbox_set_26c`, next to `editbox_set_filter` (`FUN_004fdad0`) at `+0x268`.

The oracle builds a sentinel-filled control block between two guard bands, writes the case's kind word
over its first dword and calls with that block in ECX. Observables: every byte of the region after the
call (so `+0x26c` shows as changed and nothing else as), the assert log — the line each path pushes,
the string and file-name arguments of `FUN_00408a60` and the exit number — and on a passing case EAX
and EBX/ECX/EDX/ESI/EDI/EBP/ESP/EIP at the end. d2d has no edit box object, so there is nothing to
compare it against (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FDB00                     # editbox_set_26c: thiscall, no stack words of its own
KIND_OFF = 0x0                      # the control's kind word; 1 is an edit box
CALLBACK_OFF = 0x26C                # the change callback this function stores
FILTER_OFF = 0x268                  # the neighbouring setter's field (FUN_004fdad0)
BLOCK_SIZE = 0x2A0                  # covers +0x26c with slack past it
GUARD = 96                          # a band either side, to catch writes outside the block
EDITBOX_KIND = 1
NULL_LINE = 0x86                    # the line pushed when ECX is null
KIND_LINE = 0x88                    # and when the kind word is not 1
SOURCE_NAME = 0x6CC837              # the string FUN_00408a60 is handed
ASSERT_CALLER = 0x408090            # line number in, file name out; cleans nothing
ASSERT_MESSAGE = 0x408A60
FATAL_EXIT = 0x681E09
FILE_NAME_ANSWER = 0xCAFE5EED       # what a hooked FUN_00408090 hands back

MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
# Registers a caller leaves behind. This function saves nothing at all.
INCOMING_EAX = 0x5A10C0DE
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x4FDB00A
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0x7FFE0000


def mask(value):
    return value & MASK32


class Fatal(Exception):
    """game.exe's fatal exit, carrying the assert line that got there."""

    def __init__(self, line):
        super().__init__(line)
        self.line = line


class Case:
    """A control kind word, the value EDX carries and whether ECX points at one at all."""

    def __init__(self, kind=EDITBOX_KIND, value=0x436D40, null_control=False):
        self.kind = mask(kind)
        self.value = mask(value)
        self.null_control = null_control

    def __repr__(self):
        control = "null" if self.null_control else f"kind {self.kind:#x}"
        return f"control={control} value={self.value:#x}"


class Rig:
    """One emulator; the assert triad is hooked so a failure ends the call instead of running on."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = ()
        machine = self.machine
        # These three clean nothing: the code adds 0xc itself and the exit never returns.
        machine.hook(ASSERT_CALLER, lambda current: self.on_line(current), 0)
        machine.hook(ASSERT_MESSAGE, lambda current: self.on_message(current), 0)
        machine.hook(FATAL_EXIT, lambda current: self.on_exit(current), 0)

    def on_line(self, machine):
        self.events += (("line", machine.arg(0)),)
        return FILE_NAME_ANSWER

    def on_message(self, machine):
        self.events += (("message", machine.arg(0), machine.arg(1), machine.arg(2)),)
        return 0

    def on_exit(self, machine):
        self.events += (("exit", machine.arg(0)),)
        raise Fatal(self.events[-3][1] if len(self.events) >= 3 else -1)

    def run(self, case):
        """Fill a control block and call with it in ECX; return what the region and the log hold."""
        machine = self.machine
        region_size = GUARD * 2 + BLOCK_SIZE
        region = machine.alloc(region_size)
        data = bytearray((0x5B + 0x1F * offset) & 0xFF for offset in range(region_size))
        data[GUARD + KIND_OFF: GUARD + KIND_OFF + 4] = case.kind.to_bytes(4, "little")
        machine.mu.mem_write(region, bytes(data))

        self.events = ()
        control = 0 if case.null_control else region + GUARD
        got = {"control": control, "events": (), "stopped": False}
        try:
            eax = machine.call(FUNC, ecx=control, edx=case.value, limit=CALL_LIMIT,
                               regs={"eax": INCOMING_EAX, "ebx": INCOMING_EBX, "esi": INCOMING_ESI,
                                     "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
        except Fatal as stop:
            got["stopped"] = True
            got["line"] = stop.line
        else:
            read = machine.mu.reg_read
            got.update({
                "eax": eax,
                "ecx": read(UC_X86_REG_ECX),
                "edx": read(UC_X86_REG_EDX),
                "ebx": read(UC_X86_REG_EBX),
                "esi": read(UC_X86_REG_ESI),
                "edi": read(UC_X86_REG_EDI),
                "ebp": read(UC_X86_REG_EBP),
                "esp": read(UC_X86_REG_ESP),
                "eip": read(UC_X86_REG_EIP),
            })
        got["events"] = self.events
        got["after"] = bytes(machine.read(region, region_size))
        return got


# No stack words of its own and none it takes back: the stack ends where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000
RET_MAGIC_EIP = emu.RET_MAGIC


def block_for(case, mutation=None):
    """The bytes the region holds before and after a call that writes nothing."""
    data = bytearray((0x5B + 0x1F * offset) & 0xFF for offset in range(GUARD * 2 + BLOCK_SIZE))
    data[GUARD + KIND_OFF: GUARD + KIND_OFF + 4] = case.kind.to_bytes(4, "little")
    return bytes(data)


def stored_at(case, mutation=None):
    """Where EDX lands: at the callback field, unless a defect bends it."""
    return FILTER_OFF if mutation == "store_uses_the_filter_field" else CALLBACK_OFF


def stores(case, mutation=None):
    """Whether anything is written at all, and what."""
    if mutation == "store_skipped":
        return None
    if mutation == "stored_plus_one":
        return mask(case.value + 1)
    return case.value


def asserts_for(case, mutation=None):
    """The assert log one of the two failing paths leaves: its own line, the string and file name
    handed to FUN_00408a60 and the exit number."""
    if case.null_control and mutation != "null_object_not_fatal":
        line = 0x84 if mutation == "null_line_wrong" else NULL_LINE
    else:
        line = 0x8A if mutation == "kind_line_wrong" else KIND_LINE
    events = (("line", line), ("message", SOURCE_NAME, FILE_NAME_ANSWER, line), ("exit", MASK32))
    return {"stopped": True, "line": line, "events": () if mutation == "events_missing" else events,
            "after": block_for(case)}


def stops(case, mutation=None):
    """Whether the call ends at the fatal exit: a null control, or a kind word that is not 1."""
    if case.null_control:
        return mutation != "null_object_not_fatal"
    if case.kind != EDITBOX_KIND:
        return mutation not in ("kind_test_dropped", "kind_checked_against_two")
    return False


def outcome(case, got, mutation=None):
    """What it does: the assert path with its own line and no byte changed, or a stored callback and
    the registers a caller left behind."""
    if stops(case, mutation):
        return asserts_for(case, mutation)

    data = bytearray(block_for(case))
    value = stores(case, mutation)
    if value is not None:
        offset = GUARD + stored_at(case, mutation)
        data[offset: offset + 4] = value.to_bytes(4, "little")

    return {"stopped": False, "events": (), "after": bytes(data),
            "eax": 1 if mutation == "answer_clobbered" else INCOMING_EAX,
            "ecx": got["control"], "edx": case.value,
            "ebx": case.value if mutation == "ebx_clobbered" else INCOMING_EBX,
            "esi": case.value if mutation == "esi_clobbered" else INCOMING_ESI,
            "edi": case.value if mutation == "edi_clobbered" else INCOMING_EDI,
            "ebp": case.value if mutation == "ebp_clobbered" else INCOMING_EBP,
            "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
            "eip": RET_MAGIC_EIP}


MUTATIONS = (
    "null_object_not_fatal", "null_line_wrong", "kind_test_dropped", "kind_checked_against_two",
    "kind_line_wrong", "events_missing", "store_uses_the_filter_field", "store_skipped",
    "stored_plus_one", "answer_clobbered", "ebx_clobbered", "esi_clobbered", "edi_clobbered",
    "ebp_clobbered", "stack_imbalanced",
)

OK_KEYS = ("stopped", "events", "after", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip")
FATAL_KEYS = ("stopped", "line", "events", "after")


def model(case, got, mutation=None):
    """The expected observables for that control and value."""
    want = outcome(case, got, mutation)
    keys = OK_KEYS if not want["stopped"] else FATAL_KEYS
    return {key: want[key] for key in keys}


def differs(got, want):
    """A one-line report of the first observable that is not what the model expects."""
    for key, expected in want.items():
        found = got.get(key)
        if isinstance(expected, bytes):
            length = min(len(found or b""), len(expected))
            position = next((offset for offset in range(length) if found[offset] != expected[offset]), -1)
            if position < 0 and len(found or b"") != len(expected):
                position = length
            if position >= 0:
                return f"{key} differs at byte {position:#x}"
        elif found != expected:
            return f"{key}: got={found!r} want={expected!r}"
    return None


def fixed_cases():
    """Two callbacks its callers really pass, three other values, three control kinds that are not
    edit boxes and a null control."""
    return (
        Case(EDITBOX_KIND, 0x436D40),                 # what FUN_00436d50 passes at 0x436de9
        Case(EDITBOX_KIND, 0x433BE0),                 # and FUN_00435330 at 0x435455
        Case(EDITBOX_KIND, 0),
        Case(EDITBOX_KIND, MASK32),
        Case(0, 0x11111111),                          # a control of another kind
        Case(2, 0x433BE0),                            # and the control2 kind at +0x5c's setter
        Case(9, 0),
        Case(EDITBOX_KIND, 0x4456A0, null_control=True),
    )


def random_case(rng):
    """Mostly edit boxes with a random value; one case in eight of another kind, and one in eight
    with no control at all."""
    if rng.random() < 0.125:
        return Case(rng.getrandbits(32), rng.getrandbits(32), null_control=True)
    kind = EDITBOX_KIND if rng.random() < 0.75 else rng.choice((0, 2, 9, rng.getrandbits(32)))
    value = rng.choice((0x436D40, 0x433BE0, 0, MASK32, rng.getrandbits(32)))
    return Case(kind, value)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        difference = differs(got, model(case, got, mutation))
        if difference:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} {difference}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} editbox_set_26c")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()