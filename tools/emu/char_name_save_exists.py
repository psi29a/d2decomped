# SPDX-License-Identifier: GPL-3.0-or-later
r"""char_name_save_exists against game.exe (FUN_00431f70).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u char_name_save_exists.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00431f70

FUN_00431f70 answers 1 when a save file exists for the character name typed
in the character-creation name box (frontend-mainmenus.md "a name already
taken"). No arguments, plain RET; its only caller is FUN_004365b0 at
0x4365ba (E8 byte scan of .text on 2026-12-24). Flow from the disassembly
(0x431f70..0x432017):

- save_path_resolve FUN_00407050 fills [EBP-0x704] (size 0x400) with the
  save folder; the name box DAT_0077934c's text comes from editbox_text
  FUN_004fdd90 (kind 1, the text at +0x5c) and is narrowed with capacity
  0x100 into [EBP-0x304] (FUN_005263e0, one stack word).
- Two CRT sprintf calls (FUN_006823fd): "%s" (0x6ffc58) copies the name to
  [EBP-0x100], then "%s%s.d2s" (0x6d4230) folds folder + that copy into the
  path at [EBP-0x204]; the caller clears its own seven words.
- FUN_00406960 (ECX the path, EDX 0x80000000, five stack words: 0, 0, 3 for
  OPEN_EXISTING, 0x8000000, 0) opens it; a handle other than -1 goes through
  the close FUN_004069a0 and the function answers 1, a failure answers 0.

The oracle hooks all six callees: the folder hook writes the case's folder,
the editbox hook returns a wide copy of the case's name from a fixed scratch
address, the narrow hook converts the wide string at EDX and applies its
capacity, the sprintf hooks
compose their results themselves and the open hook answers the case's handle.
The observables are the call trace with every argument, the four frame
buffers read back after the call (folder, narrowed name, the "%s" copy and
the final path), DAT_0077934c kept at its sentinel, EAX, EIP/ESP and kept
ESI/EDI. Ten mutants - `folder_not_resolved`, `extension_wrong`,
`sprintf_order_swapped`, `narrow_cap_double`, `open_words_wrong`,
`close_skipped`, `handle_check_inverted`, `path_overwrites_part`,
`save_path_size_wrong` and `close_handle_zero` - each diverge on a fixed case
(the self-check proves it) and are caught at the default count and at
`--count 1`. Checks game.exe only: d2d has no counterpart yet.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x431F70                 # char_name_save_exists: no args, plain RET
SAVE_PATH = 0x407050            # save_path_resolve: ECX buffer, EDX size
EDITBOX_TEXT = 0x4FDD90         # editbox_text kind 1: ECX the control
NARROW = 0x5263E0               # narrow with a capacity word (ret 4)
SPRINTF = 0x6823FD              # the CRT's sprintf (cdecl), plain RET
CREATE = 0x406960               # CreateFileA wrapper: ECX path, EDX + five words
CLOSE = 0x4069A0                # close the handle

BOX_GLOBAL = 0x77934C           # the character-creation name box's control
FMT_COPY = 0x6FFC58             # "%s"
FMT_PATH = 0x6D4230             # "%s%s.d2s"
OPEN_EDX = 0x80000000
OPEN_WORDS = (0, 0, 3, 0x8000000, 0)   # OPEN_EXISTING under the given flags

MASK = 0xFFFFFFFF
BOX_SENT = 0x5A5B0001           # the global's sentinel; it must survive
FOLDER_SENT = b"\x5A" * 32      # buffer presets so an unwritten byte shows
NAME_PRESET = b"\x6E" * 32
PART_PRESET = b"\x70" * 32
PATH_PRESET = b"\x61" * 32
NARROW_CAP = 0x100

ESI_KEEP = 0xE51E51E5           # neither register is saved by this function
EDI_KEEP = 0xED1ED1ED

# call() with no stack word leaves the return word at BASE - 4; the prologue's
# PUSH EBP puts EBP eight bytes under the stack top.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4             # the return word alone above the entry ESP
EBP_VALUE = ENTRY_SP - 4        # the function's own EBP once it pushed it
FOLDER_BUF = EBP_VALUE - 0x704  # the save folder (size 0x400)
NAME_BUF = EBP_VALUE - 0x304    # the narrowed name (capacity 0x100)
PATH_BUF = EBP_VALUE - 0x204    # the final "<folder><name>.d2s"
PART_BUF = EBP_VALUE - 0x100    # the "%s" copy of the name

CALL_LIMIT = 500                # six calls, no loops


class CaseFailure(Exception):
    pass


def cformat(fmt, values):
    """The one conversion these format strings use."""
    out, index = "", 0
    position = 0
    while position < len(fmt):
        char = fmt[position]
        if char != "%":
            out, position = out + char, position + 1
            continue
        out += values[index]
        index += 1
        position += 2
    return out


class Rig:
    """Hooks the six callees; each acts on the case's folder and name."""

    def __init__(self, machine):
        self.events = []
        self.folder = ""
        self.name = ""
        self.handle = 0
        self.scratch = machine.alloc(4096)   # where the wide copy lives

        machine.hook(SAVE_PATH, self.save_path, 0)
        machine.hook(EDITBOX_TEXT, self.editbox_text, 0)
        machine.hook(NARROW, self.narrow, 1)
        machine.hook(SPRINTF, self.sprintf, 0)
        machine.hook(CREATE, self.create, 5)
        machine.hook(CLOSE, self.close, 0)

    def save_path(self, machine):
        dest = machine.mu.reg_read(UC_X86_REG_ECX)
        size = machine.mu.reg_read(UC_X86_REG_EDX)
        machine.mu.mem_write(dest, self.folder.encode("latin-1") + b"\x00")
        self.events.append(("save_path", dest, size))
        return 0

    def editbox_text(self, machine):
        control = machine.mu.reg_read(UC_X86_REG_ECX)
        wide = self.name.encode("utf-16-le") + b"\x00\x00"
        machine.mu.mem_write(self.scratch, wide)
        self.events.append(("editbox", control))
        return self.scratch

    def narrow(self, machine):
        dest = machine.mu.reg_read(UC_X86_REG_ECX)
        source = machine.mu.reg_read(UC_X86_REG_EDX)
        capacity = machine.arg(0) & MASK
        raw = bytearray()
        for index in range(0x1000 // 2):
            unit = machine.read(source + 2 * index, 2)
            if unit == b"\x00\x00":
                break
            raw += unit
        text = bytes(raw).decode("utf-16-le").encode("latin-1")[:max(capacity - 1, 0)]
        machine.mu.mem_write(dest, text + b"\x00")
        self.events.append(("narrow", dest, capacity, source))
        return 0

    def sprintf(self, machine):
        dest = machine.arg(0)
        fmt = machine.cstr(machine.arg(1))
        values = [machine.cstr(machine.arg(index)) for index in range(2, 6)]
        text = cformat(fmt, values)
        machine.mu.mem_write(dest, text.encode("latin-1") + b"\x00")
        self.events.append(("sprintf", dest, text))
        return len(text)

    def create(self, machine):
        path = machine.cstr(machine.mu.reg_read(UC_X86_REG_ECX))
        attrs = machine.mu.reg_read(UC_X86_REG_EDX)
        words = tuple(machine.arg(index) & MASK for index in range(5))
        self.events.append(("open", path, attrs, *words))
        return self.handle & MASK

    def close(self, machine):
        self.events.append(("close", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0


def model(case, defect=None, source=None):
    """The events and the final EAX; a claim bends this prediction."""
    name = case["name"]
    cap = NARROW_CAP
    folder = case["folder"] if defect != "folder_not_resolved" else ""
    suffix = ".d2s" if defect != "extension_wrong" else ".sav"
    if defect == "narrow_cap_double":
        cap = NARROW_CAP * 2    # the claim bends the recorded capacity word
    events = [("save_path", FOLDER_BUF,
               0x100 if defect == "save_path_size_wrong" else 0x400),
              ("editbox", BOX_SENT),
              ("narrow", NAME_BUF, cap, source)]
    copy_name = name[:max(NARROW_CAP - 1, 0)]
    if defect != "path_overwrites_part":
        events.append(("sprintf", PART_BUF, copy_name))
    parts_order = ([copy_name, folder] if defect == "sprintf_order_swapped"
                   else [folder, copy_name])
    path = "".join(parts_order) + suffix
    dest_two = PATH_BUF if defect != "path_overwrites_part" else PART_BUF
    events.append(("sprintf", dest_two, path))
    words = OPEN_WORDS if defect != "open_words_wrong" else (0, 0, 1, 0x8000000, 0)
    failed = case["handle"] & MASK == MASK
    events.append(("open", path, OPEN_EDX, *words))
    if not failed and defect != "close_skipped":
        events.append(("close", 0 if defect == "close_handle_zero"
                       else case["handle"] & MASK))
    eax = (0 if failed else 1) if defect != "handle_check_inverted" \
        else (1 if failed else 0)
    return events, eax


def fixed_cases():
    """A found save, a missing one, the empty name and a name over the
    narrow capacity; handles keep the success answer away from 1-by-accident."""
    return [
        {"folder": "C:\\Save\\Hero\\", "name": "Warlord", "handle": 0x137},
        {"folder": "C:\\Save\\", "name": "Denied", "handle": MASK},
        {"folder": "D:\\Saves\\Diablo II\\", "name": "", "handle": 9},
        {"folder": "C:\\Save\\Hero\\", "name": "X" * 0x200, "handle": 0xC0DE},
    ]


def random_case(rng):
    letters = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_ "
    name_pool = ["", "A", rng.choice(letters),
                 "".join(rng.choice(letters) for _ in range(rng.randrange(1, 40))),
                 "Y" * rng.randrange(0x80, 0x220)]
    folder_pool = ["C:\\Save\\", "D:\\Saves\\Diablo II\\Hero\\",
                   "\\".join(["E:", "Program Files", "Saved Games", ""]) + "\\",
                   "".join(rng.choice(letters) for _ in range(rng.randrange(1, 20))) + "\\"]
    handle = rng.choice([MASK, 0, 1, 2, 0x100 + rng.randrange(8), MASK])
    return {"folder": rng.choice(folder_pool), "name": rng.choice(name_pool),
            "handle": handle}


def describe(case):
    return f"name={case['name'][:12]!r} folder={case['folder']!r}"


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when a claim is given."""
    machine.w32(BOX_GLOBAL, BOX_SENT)
    for addr, preset in ((FOLDER_BUF, FOLDER_SENT), (NAME_BUF, NAME_PRESET),
                         (PART_BUF, PART_PRESET), (PATH_BUF, PATH_PRESET)):
        machine.mu.mem_write(addr, preset)
    rig.events = []
    rig.folder = case["folder"]
    rig.name = case["name"]
    rig.handle = case["handle"] & MASK
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax = model(case, mutation, rig.scratch)

    eax = machine.call(FUNC, regs={"esi": ESI_KEEP, "edi": EDI_KEEP},
                       limit=CALL_LIMIT)
    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")

    name_cut = case["name"][:max(NARROW_CAP - 1, 0)]
    pred_folder = "" if mutation == "folder_not_resolved" else case["folder"]
    suffix = ".d2s" if mutation != "extension_wrong" else ".sav"
    order = [name_cut, pred_folder] if mutation == "sprintf_order_swapped" \
        else [pred_folder, name_cut]
    want_path = "".join(order) + suffix
    for addr, want in ((FOLDER_BUF, case["folder"]), (NAME_BUF, name_cut)):
        got = machine.cstr(addr)
        if got != want:
            raise CaseFailure(f"{label}: the buffer at {addr:#x} holds {got!r},"
                              f" want {want!r}")
    # a path longer than the 0x104 bytes below EBP spills over the copy buffer,
    # exactly as the unbounded sprintf does in game.exe
    part_want = name_cut
    if mutation == "path_overwrites_part":
        part_want = want_path
    elif len(want_path) + 1 > 0x104:
        part_want = want_path[0x104:]
    got = machine.cstr(PART_BUF)
    if got != part_want:
        raise CaseFailure(f"{label}: the copy buffer holds {got!r},"
                          f" want {part_want!r}")
    if mutation != "path_overwrites_part":
        got = machine.cstr(PATH_BUF)
        if got != want_path:
            raise CaseFailure(f"{label}: the path is {got!r}, want {want_path!r}")
    if machine.r32(BOX_GLOBAL) != BOX_SENT:
        raise CaseFailure(f"{label}: DAT_0077934c moved")
    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != ENTRY_SP + 4:
        raise CaseFailure(f"{label}: ESP {sp:#x}, a plain RET wants "
                          f"{ENTRY_SP + 4:#x}")


CLAIMS = (
    "folder_not_resolved",
    "extension_wrong",
    "sprintf_order_swapped",
    "narrow_cap_double",
    "open_words_wrong",
    "close_skipped",
    "handle_check_inverted",
    "path_overwrites_part",
    "save_path_size_wrong",
    "close_handle_zero",
)


def main():
    parser = argparse.ArgumentParser(description="the name-taken save probe")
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
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} char_name_save_exists")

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