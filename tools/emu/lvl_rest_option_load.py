# SPDX-License-Identifier: GPL-3.0-or-later
r"""lvl_rest_option_load against game.exe (FUN_00445300).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u lvl_rest_option_load.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00445300

FUN_00445300 applies the registry's `Diablo II\LVL_REST` to the create-game
panel's level-difference controls (chatdlg.md "The create-game panel"). No
arguments, plain RET. Flow from the disassembly (0x445300..0x4453a9):

- The registry helper FUN_00414f10("Diablo II", "LVL_REST", 0, &slot) runs on
  the frame slot at [EBP-4], which the function presets to 4 first (a missing
  value is therefore stored as 4).
- When the helper answers 0 (missing), FUN_004150e0 writes the key back with
  the preset value and the function returns; the boxes are left alone.
- Otherwise the slot's value decides: 666 unticks the button DAT_00798c40
  (FUN_005009a0 with EDX 0), any other value is formatted with "%d" into the
  two-word buffer at [EBP-8] through FUN_00413a40 (the buffer preset to '4',
  0 first; size 4 on the stack, the caller clears its own words), goes to the
  box DAT_00798c3c as narrow text (FUN_004ffe10) and ticks the button (EDX 1).
  Both then run the panel refresh FUN_004451c0 and return its EAX.

The single caller is FUN_00445ff0 at 0x446426 (E8 byte scan of .text on
2026-12-24; chatdlg.md lists the same site). The oracle hooks the five
callees: the helper answers from the case (a found answer writes its value
through the out pointer, like the helper's success path), the format hook
writes the truncated decimal into the buffer itself so the narrow-text call
sees real content, and the rest record their arguments. The observables are
the call trace with every stack word, the frame slot and buffer read back
after the call, both control globals kept at their sentinels, the final EAX
(the write's or the panel refresh's answer), EIP/ESP and kept ESI/EDI. Ten
mutants - `miss_writes_zero`, `miss_also_panels`, `six_off_one`,
`tick_words_swapped`, `fmt_size_wrong`, `box_btn_swap`, `fmt_omitted`,
`truncation_off`, `eax_load_rides` and `write_type_seven` - each diverge on a
fixed case (the self-check proves it) and are caught at the default count and
at `--count 1`. Checks game.exe only: d2d has no counterpart yet.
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
FUNC = 0x445300                 # lvl_rest_option_load: no args, plain RET
REG_LOAD = 0x414F10             # ("Diablo II", name, flags, out*) helper, ret 0x10
REG_WRITE = 0x4150E0            # registry write of the four words, ret 0x10
FORMAT = 0x413A40               # "%d" into EDX's buffer, size on the stack
BOX_NARROW = 0x4FFE10           # editbox_set_narrow: ECX the box, EDX the text
BTN_SET = 0x5009A0              # the button's tick method: ECX the control, EDX
PANEL = 0x4451C0                # the level-difference panel refresh

KEY = 0x6CC8B8                  # "Diablo II" (read from game.exe)
NAME = 0x6D57CC                 # "LVL_REST"
FMT = 0x6D57BC                  # "%d"
BOX_GLOBAL = 0x798C3C           # the level-difference box's control pointer
BTN_GLOBAL = 0x798C40           # the level-difference button's control pointer
MISSING_VALUE = 4               # what a missing LVL_REST is stored as
SIX_SIX_SIX = 666               # the untick sentinel in the registry

MASK = 0xFFFFFFFF
BOX_SENT = 0xC1A0B0C1           # the two globals' sentinels; they must survive
BTN_SENT = 0xD1D0E0D1
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
BUF_PRESET = b"4\x00\x00\x00"   # the word pair 0x34, 0 the function stores

# call() with no stack word leaves the return word at BASE - 4; the prologue's
# PUSH EBP puts EBP eight bytes under the stack top.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4             # the return word alone above the entry ESP
EBP_VALUE = ENTRY_SP - 4        # the function's own EBP once it pushed it
VALUE_SLOT = EBP_VALUE - 4      # the preset-4 slot and the helper's out*
BUF_ADDR = EBP_VALUE - 8        # the two-word '%d' destination

CALL_LIMIT = 500                # six calls, no loops


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks the five callees; the helper and the formatter act like game.exe."""

    def __init__(self, machine):
        self.events = []
        self.found = False       # whether the registry holds LVL_REST
        self.value = 0           # the stored dword when found
        self.write_ret = 0       # the answer of the write-back path
        self.panel_ret = 0       # the answer of the panel refresh

        machine.hook(REG_LOAD, self.load, 4)
        machine.hook(REG_WRITE, self.write, 4)
        machine.hook(FORMAT, self.format, 0)
        machine.hook(BOX_NARROW, self.set_text, 0)
        machine.hook(BTN_SET, self.btn, 0)
        machine.hook(PANEL, self.panel, 0)

    def load(self, machine):
        self.events.append(("load", machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        if self.found:
            machine.w32(machine.arg(3), self.value & MASK)
            return 1
        return 0                 # a miss leaves the preset in the slot

    def write(self, machine):
        self.events.append(("write", machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return self.write_ret

    def format(self, machine):
        buf = machine.arg(0)
        size = machine.arg(1)
        value = machine.arg(3) & MASK
        signed = value - 0x100000000 if value >> 31 else value
        text = str(signed).encode()
        cut = text[:max(size - 1, 0)]
        machine.mu.mem_write(buf, cut)
        machine.mu.mem_write(buf + len(cut), b"\x00")   # one byte: the slot above
        self.events.append(("fmt", buf, size, machine.arg(2), value))
        return 0

    def set_text(self, machine):
        self.events.append(("settext",
                            machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def btn(self, machine):
        self.events.append(("btn",
                            machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def panel(self, machine):
        self.events.append(("panel",))
        return self.panel_ret


def fmt_bytes(value, size=4, mutation=None):
    """The buffer's bytes after the formatter: the preset with the text over it."""
    signed = value - 0x100000000 if value >> 31 else value
    text = str(signed).encode()
    keep = size if mutation == "truncation_off" else size - 1
    cut = text[:max(keep, 0)]
    out = bytearray(BUF_PRESET)
    out[:len(cut)] = cut
    if len(cut) < len(out):
        out[len(cut)] = 0
    return bytes(out)


def model(case, defect=None):
    """The events and the final EAX; a claim bends this prediction."""
    value = case["value"] & MASK
    events = [("load", KEY, NAME, 0, VALUE_SLOT)]
    if not case["found"]:
        write_value = 0 if defect == "miss_writes_zero" else MISSING_VALUE
        events.append(("write", KEY, NAME,
                       7 if defect == "write_type_seven" else 0, write_value))
        if defect == "miss_also_panels":
            events.append(("panel",))
        return events, case["write_ret"] & MASK
    six66 = value == (SIX_SIX_SIX + 1 if defect == "six_off_one"
                      else SIX_SIX_SIX)
    if six66:
        ticked = 1 if defect == "tick_words_swapped" else 0
        events.append(("btn", BTN_SENT, ticked))
    else:
        size = 3 if defect == "fmt_size_wrong" else 4
        box = BOX_SENT if defect != "box_btn_swap" else BTN_SENT
        if defect != "fmt_omitted":
            events.append(("fmt", BUF_ADDR, size, FMT, value))
        events.append(("settext", box, BUF_ADDR))
        ticked = 0 if defect == "tick_words_swapped" else 1
        events.append(("btn", BTN_SENT, ticked))
    events.append(("panel",))
    eax = case["load_ret"] & MASK if defect == "eax_load_rides" \
        else case["panel_ret"] & MASK
    return events, eax


def fixed_cases():
    """A miss, the 666 untick, a small found value and two that exercise the
    formatter's size-4 cut and its signed reading."""
    return [
        {"found": False, "value": 0, "load_ret": 0, "write_ret": 0x5C,
         "panel_ret": 3},
        {"found": True, "value": SIX_SIX_SIX, "load_ret": 1, "write_ret": 4,
         "panel_ret": 0x77},
        {"found": True, "value": 42, "load_ret": 1, "write_ret": 9,
         "panel_ret": 0xAB},
        {"found": True, "value": 1234567, "load_ret": 1, "write_ret": 0,
         "panel_ret": 1},
        {"found": True, "value": (MASK ^ 4) & MASK, "load_ret": 1,
         "write_ret": 2, "panel_ret": 6},
    ]


def random_case(rng):
    pool = [0, 1, 4, SIX_SIX_SIX, SIX_SIX_SIX - 1, SIX_SIX_SIX + 1,
            rng.getrandbits(32), rng.choice([-9, -5, -100, 7, 999]),
            rng.randrange(0, 1 << 31)]
    found = rng.random() < 0.75
    return {
        "found": found,
        "value": rng.choice(pool) & MASK if found else rng.getrandbits(32),
        "load_ret": 1 if found else 0,
        "write_ret": rng.choice([rng.getrandbits(32), 0, 1]),
        "panel_ret": rng.choice([rng.getrandbits(32), 0, 1]),
    }


def describe(case):
    state = "found" if case["found"] else "miss"
    return f"{state} value={case['value'] & MASK:#x}"


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when a claim is given."""
    machine.w32(BOX_GLOBAL, BOX_SENT)
    machine.w32(BTN_GLOBAL, BTN_SENT)
    machine.mu.mem_write(BUF_ADDR, BUF_PRESET)
    rig.events = []
    rig.found = case["found"]
    rig.value = case["value"] & MASK
    rig.write_ret = case["write_ret"] & MASK
    rig.panel_ret = case["panel_ret"] & MASK
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax = model(case, mutation)

    eax = machine.call(FUNC, regs={"esi": ESI_KEEP, "edi": EDI_KEEP},
                       limit=CALL_LIMIT)
    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")

    want_slot = (case["value"] & MASK) if case["found"] else MISSING_VALUE
    if machine.r32(VALUE_SLOT) != want_slot:
        raise CaseFailure(f"{label}: the slot is {machine.r32(VALUE_SLOT):#x},"
                          f" want {want_slot:#x}")
    six66 = case["value"] & MASK == SIX_SIX_SIX and case["found"]
    if case["found"] and not six66:
        want_buf = fmt_bytes(case["value"] & MASK, 4, mutation)
    else:
        want_buf = BUF_PRESET           # the buffer's words stay untouched
    got_buf = machine.read(BUF_ADDR, 4)
    if got_buf != want_buf:
        raise CaseFailure(f"{label}: the buffer is {got_buf!r}, want {want_buf!r}")
    for global_addr, sent in ((BOX_GLOBAL, BOX_SENT), (BTN_GLOBAL, BTN_SENT)):
        if machine.r32(global_addr) != sent:
            raise CaseFailure(f"{label}: the control global moved")
    for event in rig.events:
        if event[0] == "btn" and event[1] != BTN_SENT:
            raise CaseFailure(f"{label}: the button event carries {event[1]:#x}")
        if event[0] == "settext" and event[1] not in (BOX_SENT, BTN_SENT):
            raise CaseFailure(f"{label}: the box event carries {event[1]:#x}")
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
    "miss_writes_zero",
    "miss_also_panels",
    "six_off_one",
    "tick_words_swapped",
    "fmt_size_wrong",
    "box_btn_swap",
    "fmt_omitted",
    "truncation_off",
    "eax_load_rides",
    "write_type_seven",
)


def main():
    parser = argparse.ArgumentParser(description="the LVL_REST panel loader")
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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} lvl_rest_option_load")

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