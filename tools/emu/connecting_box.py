# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify connecting_box (FUN_00437550) against game.exe.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u connecting_box.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00437550

FUN_00437550 raises the Battle.net "Connecting" box (frontend-mainmenus.md:389;
its one caller is FUN_0043bf60, bnet-connect-step.md). The disassembly is
0x437550..0x437613: no arguments, and it ends in `POP ESI; JMP 0x436ad0` -
a tail jump to the box's updater.

In order it notes the time (GetTickCount into DAT_007799b8), frees the popup
controls (FUN_0042f3f0) and sets DAT_00779954 (FUN_0042e6b0 with 1); builds
five records with FUN_0042f3a0 - 0xe2 made modal by FUN_004fa470(record, 0),
then every record enabled by FUN_004fa420(record, 1) - the 0xe3 CANCEL, the
0xe4 title whose text comes from TBL string 0x1433 "Connecting to Battle.net"
through FUN_004fc9b0 with three zero stack words, 0xe5 stored at
DAT_007799a8 (Font24) and 0xe6 at DAT_007799ac (FontFormal12); sets
DAT_007799b0 := -1 and DAT_007799b4 := 0, keeps 0x43b810 as the box
callback (FUN_0042e6a0 -> DAT_007795bc) and jumps to the updater.

Every callee is hooked, including the tail jump; GetTickCount answers a knob.
The record handles come from one planted block per case so the model can
predict them. Observables: the event trace, EAX, seven globals read back
(DAT_007799b8/a8/ac/b0/b4, DAT_007795bc and DAT_00779954), kept EBX/ESI/EDI
plus ESP. Ten mutants - `record_id_wrong`, `modal_flag_wrong`,
`mask_flag_wrong`, `text_id_wrong`, `set_text_words_wrong`,
`tick_global_stale`, `state_globals_stale`, `order_swapped`,
`update_missing` and `clear_popups_skipped` - each diverge on a fixed case
(the self-check proves it) and are caught at the default count and at
`--count 1`. Checks game.exe only.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_EDX, UC_X86_REG_ECX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x437550                 # connecting_box: no arguments, tail-jumps

CLEAR_POPUPS = 0x42F3F0         # frees the stacked popup controls
SET_954 = 0x42E6B0              # stores its ECX at DAT_00779954
NEW_RECORD = 0x42F3A0           # makes record `id`, answers its handle
MODAL = 0x4FA470                # (record, flag), ret 8: the modal control
MASK = 0x4FA420                 # (record, flag), ret 8: +8 bit 3 either way
TBL = 0x524A30                  # the TBL text of a string id; stands in
SET_TEXT = 0x4FC9B0             # the record's text, three stack words
SET_CALLBACK = 0x42E6A0         # stores its ECX at DAT_007795bc
UPDATE = 0x436AD0               # the box updater, reached by tail jump

RECORD_BG = 0xE2                # the background record, made modal
RECORD_CANCEL = 0xE3            # the CANCEL button
RECORD_TITLE = 0xE4             # the title text
RECORD_STATE = 0xE5             # the state line (Font24), DAT_007799a8
RECORD_DOTS = 0xE6              # the dots line, DAT_007799ac
TEXT_ID = 0x1433                # "Connecting to Battle.net"
CALLBACK_AT = 0x43B810          # the box's callback

G_TICK = 0x7799B8               # when the box was raised
G_STATE = 0x7799A8              # the state line's handle
G_DOTS = 0x7799AC               # the dots line's handle
G_B0 = 0x7799B0                 # -1 while connecting, per the code
G_B4 = 0x7799B4                 # 0 here
G_CALLBACK = 0x7795BC           # the box callback slot
G_954 = 0x779954                # the modal flag slot

JUNK = 0xA5A5C3C3               # every global's value before a call
WORD_MASK = 0xFFFFFFFF

# No arguments and a tail jump: machine.call leaves the return word at BASE -
# 4, the stubbed updater pops it, and the run ends four bytes above.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4
EXIT_ESP = ENTRY_SP + 4

ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
EBX_KEEP = 0xEB3EB3EB

CALL_LIMIT = 4000


class CaseFailure(Exception):
    pass


def expected_events(case, plant_at, mutation=None):
    """The full trace; a claim bends one entry of it."""
    handles = case["handles"]
    ids = [RECORD_BG, RECORD_CANCEL, RECORD_TITLE, RECORD_STATE, RECORD_DOTS]
    if mutation == "record_id_wrong":
        ids[1] = RECORD_TITLE
    if mutation == "order_swapped":
        ids[3], ids[4] = ids[4], ids[3]

    events = []
    if mutation != "clear_popups_skipped":
        events.append(("clear",))
    events.append(("set_954", 1))
    for position, record in enumerate(ids):
        events.append(("create", record))
        if position == 0:
            flag = 1 if mutation == "modal_flag_wrong" else 0
            events.append(("modal", handles[position], flag))
        mask_flag = 0 if (mutation == "mask_flag_wrong" and position == 0) else 1
        events.append(("mask", handles[position], mask_flag))
        if position == 2:
            text_id = 0x1434 if mutation == "text_id_wrong" else TEXT_ID
            words = (1, 0, 0) if mutation == "set_text_words_wrong" else (0, 0, 0)
            events.append(("tbl", text_id))
            events.append(("text", handles[position], plant_at, *words))
    events.append(("callback", CALLBACK_AT))
    if mutation != "update_missing":
        events.append(("update",))
    return events


def prepare(machine, rig, case):
    """Plant the resolver text and pre-set every global to junk."""
    machine.mu.mem_write(rig.plant, b"C\x00o\x00n\x00\x00\x00")
    for spot in (G_TICK, G_STATE, G_DOTS, G_B0, G_B4, G_CALLBACK, G_954):
        machine.w32(spot, JUNK)


def describe(case):
    return f"tick={case['tick']:#x} base={case['handles'][0]:#x}"


class Rig:
    """Answers the record maker and the import; records every call."""

    def __init__(self, machine):
        self.m = machine
        self.events = []
        self.plant = machine.alloc(0x20)
        self.handles = []
        self.tick = 0
        self.update_ret = 0

        machine.hook(CLEAR_POPUPS, self.clear_popups, 0)
        machine.hook(SET_954, self.set_954, 0)
        machine.hook(NEW_RECORD, self.new_record, 0)
        machine.hook(MODAL, self.modal, 2)
        machine.hook(MASK, self.mask, 2)
        machine.hook(TBL, self.on_text, 0)
        machine.hook(SET_TEXT, self.set_text, 3)
        machine.hook(SET_CALLBACK, self.set_callback, 0)
        machine.hook(UPDATE, self.update, 0)

        tick_slot = next(a for a, (name, _) in machine.slots.items()
                         if name == "GetTickCount")
        machine.slots[tick_slot] = ("GetTickCount", lambda e: (self.tick, 0))

    def reset(self, case):
        self.events = []
        self.handles = list(case["handles"])
        self.tick = case["tick"]
        self.update_ret = case["update_ret"]

    def clear_popups(self, m):
        self.events.append(("clear",))
        return 0

    def set_954(self, m):
        value = m.mu.reg_read(UC_X86_REG_ECX) & WORD_MASK
        self.events.append(("set_954", value))
        self.m.w32(G_954, value)
        return 0

    def new_record(self, m):
        record = m.mu.reg_read(UC_X86_REG_ECX) & WORD_MASK
        self.events.append(("create", record))
        return self.handles.pop(0) if self.handles else 0

    def modal(self, m):
        self.events.append(("modal", m.arg(0) & WORD_MASK, m.arg(1) & WORD_MASK))
        return 0

    def mask(self, m):
        self.events.append(("mask", m.arg(0) & WORD_MASK, m.arg(1) & WORD_MASK))
        return 0

    def on_text(self, m):
        self.events.append(("tbl", m.mu.reg_read(UC_X86_REG_ECX) & WORD_MASK))
        return self.plant

    def set_text(self, m):
        self.events.append(("text",
                            m.mu.reg_read(UC_X86_REG_ECX) & WORD_MASK,
                            m.mu.reg_read(UC_X86_REG_EDX) & WORD_MASK,
                            m.arg(0) & WORD_MASK, m.arg(1) & WORD_MASK,
                            m.arg(2) & WORD_MASK))
        return 0

    def set_callback(self, m):
        value = m.mu.reg_read(UC_X86_REG_ECX) & WORD_MASK
        self.events.append(("callback", value))
        self.m.w32(G_CALLBACK, value)
        return 0

    def update(self, m):
        self.events.append(("update",))
        return self.update_ret


def fixed_cases():
    """The branch runs; the rest varies per case."""
    base = {"tick": 0x1234ABCD, "update_ret": 0xD0D0D0D0}

    def make(**over):
        case = dict(base)
        for key, value in over.items():
            case[key] = value
        return case

    return [
        make(),                                     # a plain raise
        make(tick=0),                               # the clock at zero
        make(tick=0xFFFFFFFF),                      # the clock wrapped
        make(update_ret=0),                         # an empty updater answer
        make(tick=250, update_ret=1),               # one dot's worth of time
    ]


def random_case(rng):
    return {"tick": rng.getrandbits(32),
            "update_ret": rng.choice((0, 1, rng.getrandbits(31) | 1))}


def build(machine, rig, case):
    """One planted handle block per call; stable across mutation reruns."""
    if "handles" not in case:
        block = machine.alloc(0x60)
        case["handles"] = [block + step for step in range(0, 0x50, 0x10)]
    prepare(machine, rig, case)


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    build(machine, rig, case)
    rig.reset(case)
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events = expected_events(case, rig.plant, mutation)
    want_eax = 0 if mutation == "update_missing" else case["update_ret"]

    eax = machine.call(FUNC, limit=CALL_LIMIT,
                       regs={"esi": ESI_KEEP, "edi": EDI_KEEP, "ebx": EBX_KEEP})

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")

    swapped = mutation == "order_swapped"
    stale_globals = mutation == "state_globals_stale"
    want_globals = {
        G_TICK: JUNK if mutation == "tick_global_stale" else case["tick"],
        G_STATE: case["handles"][4] if swapped else case["handles"][3],
        G_DOTS: case["handles"][3] if swapped else case["handles"][4],
        G_B0: JUNK if stale_globals else 0xFFFFFFFF,
        G_B4: JUNK if stale_globals else 0,
        G_CALLBACK: CALLBACK_AT,
        G_954: 1,
    }
    for spot, want in want_globals.items():
        got = machine.r32(spot)
        if got != want & WORD_MASK:
            raise CaseFailure(f"{label}: {spot:#x} holds {got:#x}, "
                              f"model says {want & WORD_MASK:#x}")

    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP),
                      (UC_X86_REG_EBX, EBX_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != EXIT_ESP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, the stub wants {EXIT_ESP:#x}")


CLAIMS = (
    "record_id_wrong",
    "modal_flag_wrong",
    "mask_flag_wrong",
    "text_id_wrong",
    "set_text_words_wrong",
    "tick_global_stale",
    "state_globals_stale",
    "order_swapped",
    "update_missing",
    "clear_popups_skipped",
)


def main():
    parser = argparse.ArgumentParser(description="the Battle.net connecting box")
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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} connecting_box")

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