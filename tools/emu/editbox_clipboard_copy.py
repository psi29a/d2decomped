# SPDX-License-Identifier: GPL-3.0-or-later
r"""editbox_clipboard_copy against game.exe (FUN_004fdbb0).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u editbox_clipboard_copy.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004fdbb0

FUN_004fdbb0 copies text to the Windows clipboard (d2win-messages.md:111:
the edit box's Ctrl-Answer, and 0x18 then deletes the selection; the call
sites are 0x4feeb3 and 0x4fef08, E8 byte scan of .text on 2026-12-24).
`__fastcall`, ECX the text, plain RET. Flow from the disassembly
(0x4fdbb0..0x4fdc64):

- A block left in 0x841d80 by an earlier call is freed first
  (GlobalFree, [0x6cc370]) and the global zeroed.
- The owner window is FUN_004f59a0 (`MOV EAX,[0x7c8cbc]`, RET). OpenClipboard
  ([0x6cc524]) on it; a null answer returns 0 at once, clipboard closed or
  not yet opened. EmptyClipboard follows ([0x6cc530]).
- The text's length is its strlen; GlobalAlloc(0x2000, len+1)
  ([0x6cc36c]) lands in 0x841d80. A null block closes the clipboard
  (CloseClipboard, [0x6cc51c]) and returns 0.
- Otherwise GlobalLock hands the pointer, the game's own copy routine
  0x6829C0 moves len bytes into it, a NUL terminates, GlobalUnlock
  ([0x6cc364]) runs, SetClipboardData(1, block) - CF_TEXT - follows
  ([0x6cc52c]), CloseClipboard closes and the function returns 1.

The oracle rebinds those import slots to recording handlers and pre-sets
the owner global and any old block per case; the copy itself runs as
game.exe's code. Observables: the event trace, the final EAX, the copied
bytes read back from the block, the global afterwards, kept EBX/ESI/EDI and
ESP. Ten mutants - `old_block_kept`, `open_not_checked`, `empty_skipped`,
`alloc_flags_wrong`, `alloc_size_off`, `unlock_missing`, `format_wrong`,
`close_on_success_skipped`, `close_on_alloc_fail_skipped` and
`copy_short_by_one` - each diverge on a fixed case (the self-check proves
it) and are caught at the default count and at `--count 1`. Checks
game.exe only.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FDBB0                 # editbox_clipboard_copy: ECX the text, plain RET

BLOCK_GLOBAL = 0x841D80         # the block a previous call left behind
OWNER_GLOBAL = 0x7C8CBC         # FUN_004f59a0 hands this to OpenClipboard

OPEN_CLIPBOARD = 0x6CC524       # USER32.dll, per the PE import table
EMPTY_CLIPBOARD = 0x6CC530
CLOSE_CLIPBOARD = 0x6CC51C
SET_CLIPBOARD_DATA = 0x6CC52C
GLOBAL_ALLOC = 0x6CC36C         # KERNEL32.dll
GLOBAL_LOCK = 0x6CC368
GLOBAL_UNLOCK = 0x6CC364
GLOBAL_FREE = 0x6CC370

ALLOC_FLAGS = 0x2000            # the uFlags GlobalAlloc receives
CF_TEXT = 1

MASK = 0xFFFFFFFF
OWNER_SENTINEL = 0x00AB1234     # what the rig writes to 0x7c8cbc
TEXT_FILL = 0x4F                # bytes behind every fabricated text (no NULs)

ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
EBX_KEEP = 0xEB3EB3EB

# call() with no stack arguments leaves the return word at BASE - 4; a plain
# RET ends four bytes above it.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4
EXIT_ESP = ENTRY_SP + 4

CALL_LIMIT = 8192               # the strlen loop costs four instructions a byte


class CaseFailure(Exception):
    pass


def model(case, defect=None):
    """The events, the final EAX and the block's bytes; a claim bends one."""
    events = []
    text = case["text"]
    if case.get("old") and defect != "old_block_kept":
        events.append(("free", case["old"]))
    if not case["open_ok"]:
        events.append(("open", OWNER_SENTINEL))
        if defect != "open_not_checked":
            return events, 0, None
    else:
        events.append(("open", OWNER_SENTINEL))
    if defect != "empty_skipped":
        events.append(("empty",))
    length = len(text)
    size = length + (1 if defect != "alloc_size_off" else 0)
    flags = 0 if defect == "alloc_flags_wrong" else ALLOC_FLAGS
    events.append(("alloc", flags, size))
    if not case["alloc_ok"]:
        if defect != "close_on_alloc_fail_skipped":
            events.append(("close",))
        return events, 0, None
    events.append(("lock", None))
    if defect != "unlock_missing":
        events.append(("unlock", None))
    fmt = 0x300 if defect == "format_wrong" else CF_TEXT
    events.append(("set_data", fmt, None))
    if defect != "close_on_success_skipped":
        events.append(("close",))
    copied = text if defect != "copy_short_by_one" else text[:-1]
    return events, 1, copied + b"\0"


def build(machine, case):
    """The owner global, the old block and the text; returns the text address."""
    machine.w32(OWNER_GLOBAL, OWNER_SENTINEL)
    machine.w32(BLOCK_GLOBAL, case.get("old", 0))
    text_at = machine.alloc(len(case["text"]) + 8)
    machine.mu.mem_write(text_at, case["text"] + b"\0" * 8)
    return text_at


class Rig:
    """Records every clipboard and global-memory import the function makes."""

    def __init__(self, machine):
        self.events = []
        self.open_ok = True
        self.alloc_ok = True
        self.block = None
        for address, name, handler in (
            (OPEN_CLIPBOARD, "OpenClipboard", self.open_handle),
            (EMPTY_CLIPBOARD, "EmptyClipboard", self.empty),
            (CLOSE_CLIPBOARD, "CloseClipboard", self.close),
            (SET_CLIPBOARD_DATA, "SetClipboardData", self.set_data),
            (GLOBAL_ALLOC, "GlobalAlloc", self.alloc),
            (GLOBAL_LOCK, "GlobalLock", self.lock),
            (GLOBAL_UNLOCK, "GlobalUnlock", self.unlock),
            (GLOBAL_FREE, "GlobalFree", self.free),
        ):
            machine.slots[machine.r32(address)] = (name, handler)

    def open_handle(self, machine):
        self.events.append(("open", machine.arg(0) & MASK))
        return (1 if self.open_ok else 0), 1

    def empty(self, machine):
        self.events.append(("empty",))
        return 1, 0

    def close(self, machine):
        self.events.append(("close",))
        return 1, 0

    def set_data(self, machine):
        self.events.append(("set_data", machine.arg(0) & MASK, None))
        return machine.arg(1), 2

    def alloc(self, machine):
        size = machine.arg(1) & MASK
        self.events.append(("alloc", machine.arg(0) & MASK, size))
        self.block = machine.alloc(size + 16) if self.alloc_ok else 0
        return self.block, 2

    def lock(self, machine):
        self.events.append(("lock", None))
        return machine.arg(0), 1

    def unlock(self, machine):
        self.events.append(("unlock", None))
        return 1, 1

    def free(self, machine):
        self.events.append(("free", machine.arg(0) & MASK))
        return 0, 1


def make_text(rng, high=24):
    length = rng.randrange(0, high + 1)
    return bytes(rng.randrange(TEXT_FILL, 0x7F) for _ in range(length))


def fixed_cases():
    """A carried-over block with a good copy, a refused open, a failed alloc,
    empty text and a long text."""
    return [
        {"old": "old", "open_ok": True, "alloc_ok": True,
         "text": b"Copied!"},
        {"old": 0, "open_ok": False, "alloc_ok": True, "text": b"kept"},
        {"old": "old", "open_ok": True, "alloc_ok": False, "text": b"doomed"},
        {"old": 0, "open_ok": True, "alloc_ok": True, "text": b""},
        {"old": 0, "open_ok": True, "alloc_ok": True,
         "text": bytes([TEXT_FILL]) * 200},
    ]


def random_case(rng):
    text = make_text(rng, rng.choice([24, 64, 300]))
    case = {"old": "old" if rng.random() < 0.4 else 0,
            "open_ok": rng.random() < 0.8, "alloc_ok": rng.random() < 0.85,
            "text": text}
    return case


def describe(case):
    return (f"len={len(case['text'])} old={bool(case.get('old'))} "
            f"open={case['open_ok']} alloc={case['alloc_ok']}")


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    if case.get("old") and not isinstance(case["old"], int):
        case["old"] = machine.alloc(0x20)
    text_at = build(machine, case)

    rig.events = []
    rig.open_ok = case["open_ok"]
    rig.alloc_ok = case["alloc_ok"]
    rig.block = None
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax, want_bytes = model(case, mutation)

    eax = machine.call(FUNC, ecx=text_at, limit=CALL_LIMIT,
                       regs={"esi": ESI_KEEP, "edi": EDI_KEEP,
                             "ebx": EBX_KEEP})

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")
    if want_bytes is not None and rig.block:
        got = machine.read(rig.block, len(want_bytes))
        if got != want_bytes:
            raise CaseFailure(
                f"{label}: block bytes {got!r}, model says {want_bytes!r}")
    want_global = rig.block if (want_eax == 1 and rig.block) else 0
    got_global = machine.r32(BLOCK_GLOBAL)
    if got_global != want_global:
        raise CaseFailure(
            f"{label}: global {got_global:#x}, model says {want_global:#x}")
    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP),
                      (UC_X86_REG_EBX, EBX_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != EXIT_ESP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, plain RET wants {EXIT_ESP:#x}")


CLAIMS = (
    "old_block_kept",
    "open_not_checked",
    "empty_skipped",
    "alloc_flags_wrong",
    "alloc_size_off",
    "unlock_missing",
    "format_wrong",
    "close_on_success_skipped",
    "close_on_alloc_fail_skipped",
    "copy_short_by_one",
)


def main():
    parser = argparse.ArgumentParser(
        description="the edit box's copy-selection-to-clipboard call")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(
                f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} editbox_clipboard_copy")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()