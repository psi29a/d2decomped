# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004331c0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python message_box_two_text.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004331c0

`message_box_two_text` raises the message box with a title and one or two
texts (0x4331c0..0x4332aa, ECX title, EDX text, stack the second text and
the callback, `ret 8`; frontend-mainmenus.md "Message boxes"):

    PUSH EBP ; MOV EBP,ESP ; PUSH ECX ; PUSH EBX ; PUSH ESI ; PUSH EDI
    [EBP-4] = title, EDI = text
    CALL 0x42f3f0                    ; frees the popup controls, empties the list
    ECX 0xeb ; CALL 0x42f3a0         ; the box record (485x290)
    (box, 1) to 0x4fa470             ; the modal setter
    (box, 1) to 0x4fa420             ; the +8 bit 3 setter
    ECX 0xec ; CALL 0x42f3a0 ; (ok, 1) to 0x4fa420
    ECX 0xed ; CALL 0x42f3a0 ; (title, 1) to 0x4fa420
    0x4330a0 with (title, colour 0, EDX title, EBX 0)   ; writes the title
    EAX = [EBP+8] the second text; null, or its first word 0:
        ECX 0xee record, (it, 1) enabled, 0x4330a0 (it, 0, EDX text, EBX 0)
    otherwise:
        ECX 0xef record, (it, 1) enabled, 0x4330a0 (it, 0, EDX text, EBX 0)
        ECX 0xf0 record, (it, 1) enabled, 0x4330a0 (it, colour 4, EDX the
          second text, EBX 0)
    [DAT_007795bc] = [EBP+0xc] the callback; RET 8

The five callees are hooked (0, 0, 2, 2 and 2 stack words): the popup
record builder answers a fresh record per call (0x510000 + 4 × the call
number), the setters and the text writer answer 0 and record what they
were handed (the text writer records the two stack words, EDX and EBX).
The fixtures seed DAT_007795bc per case and the second text as 0 or a
block whose first word the case sets (the function reads that word only).
The observables are the ordered call log and the callback global.

The fixed cases take the second text null and over the words 0, 1, 0xffff,
0x8000 and 0x100, the callback and the seeded global over 0 and
0xffffffff, and null title and text pointers (the function passes them on
without reading them). `--mutation-check` plants one defect per run; a
mutant must be caught by a fixed case.

`d2d` has its own message boxes (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4331C0                  # message_box_two_text
FREE_POPUPS = 0x42F3F0           # frees the popup controls, empties the list
POPUP_RECORD = 0x42F3A0          # (ECX an index): a popup-list record
SET_MODAL = 0x4FA470             # (control, flag): the modal control
SET_ENABLED = 0x4FA420           # (control, on): the +8 bit 3 setter
TEXT_WRITE = 0x4330A0            # (control, colour, EDX text, EBX): writes a text
CALLBACK_GLOBAL = 0x7795BC       # DAT_007795bc, the box callback
BOX_ID, OK_ID, TITLE_ID = 0xEB, 0xEC, 0xED
SINGLE_ID, FIRST_ID, SECOND_ID = 0xEE, 0xEF, 0xF0
RECORD_BASE = 0x510000           # a fresh record per builder call
SEED = 0x5A                      # the pattern seed of the second-text block
CALL_LIMIT = 100000


def pattern(size, seed=SEED):
    """A block with no zero byte in it, so a missed store shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case seeds the callback global and the second-text
    block, and the hooks record what they were handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.made = 0
        m = self.machine
        m.hook(FREE_POPUPS, self.on_free, 0)
        m.hook(POPUP_RECORD, self.on_record, 0)
        m.hook(SET_MODAL, self.on_modal, 2)
        m.hook(SET_ENABLED, self.on_enable, 2)
        m.hook(TEXT_WRITE, self.on_text, 2)

    def on_free(self, e):
        self.calls.append(("free_popups",))
        return 0

    def on_record(self, e):
        self.calls.append(("popup_record", e.mu.reg_read(UC_X86_REG_ECX)))
        record = RECORD_BASE + 4 * self.made
        self.made += 1
        return record

    def on_modal(self, e):
        self.calls.append(("set_modal", e.arg(0), e.arg(1)))
        return 0

    def on_enable(self, e):
        self.calls.append(("set_enabled", e.arg(0), e.arg(1)))
        return 0

    def on_text(self, e):
        self.calls.append(("text_write", e.arg(0), e.arg(1),
                           e.mu.reg_read(UC_X86_REG_EDX),
                           e.mu.reg_read(UC_X86_REG_EBX)))
        return 0

    def setup(self, spec):
        """A spec: the title, the text, the second text's first word (None
        for a null second text), the callback and the seeded global."""
        m = self.machine
        self.calls = []
        self.made = 0
        m.w32(CALLBACK_GLOBAL, spec["global_seed"])
        second = 0
        if spec["second_word"] is not None:
            second = m.alloc(8)
            m.mu.mem_write(second, struct.pack("<H", spec["second_word"])
                           + pattern(6, SEED + 5))
        return dict(spec, second=second)

    def run(self, case):
        """The call; the function has no fatal path of its own."""
        m = self.machine
        m.call(FUNC, case["second"], case["callback"], ecx=case["title"],
               edx=case["text"], limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")

    def observe(self, case):
        return {"calls": list(self.calls),
                "state": (self.machine.r32(CALLBACK_GLOBAL),)}


def case(title=0x400001, text=0x400002, second_word=None, callback=0x4336C0,
         global_seed=0xDEAD0001):
    return {"title": title, "text": text, "second_word": second_word,
            "callback": callback, "global_seed": global_seed}


def fixed_cases():
    """The second text null; over the words 0, 1, 0xffff, 0x8000 and 0x100;
    the callback and the seeded global over 0 and 0xffffffff; null title and
    text pointers."""
    return [
        case(),                                                   # null second
        case(second_word=0, global_seed=0x7795BC00),              # empty word
        case(second_word=1),                                      # 3 texts
        case(second_word=0xFFFF, callback=0xFFFFFFFF,
             global_seed=0),                                      # 3 texts
        case(second_word=0x8000, title=0x80000001, text=0),       # 3 texts
        case(second_word=0x100, callback=0, global_seed=1),       # 3 texts
        case(title=0, text=0, callback=0, global_seed=0),         # nulls
        case(second_word=0x1234, title=0xFFFFFFFF, text=0x5000),  # 3 texts
    ]


def random_case(rng):
    """The second text 6 times in 10, its word often 0 (the single-text
    path); the title, text, callback and the seeded global anywhere in
    32 bits."""
    second_word = None
    if rng.random() < 0.6:
        second_word = rng.choice([0, 0, 1, 0xFFFF, 0x8000, rng.getrandbits(16)])
    return case(title=rng.getrandbits(32), text=rng.getrandbits(32),
                second_word=second_word, callback=rng.getrandbits(32),
                global_seed=rng.getrandbits(32))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    calls = []
    counter = [0]

    def rec():
        record = RECORD_BASE + 4 * counter[0]
        counter[0] += 1
        return record

    def add(label, *args):
        calls.append((label,) + args)

    title, text = case["title"], case["text"]
    second, callback = case["second"], case["callback"]
    if mutation != "free_popups_dropped":
        add("free_popups")
    box = rec()
    add("popup_record", 0xEA if mutation == "box_id_wrong" else BOX_ID)
    flag = 0 if mutation == "modal_flag_zero" else 1
    if mutation == "modal_after_enable":
        add("set_enabled", box, 1)
        add("set_modal", box, flag)
    else:
        add("set_modal", box, flag)
        add("set_enabled", box, 1)
    ok = rec()
    add("popup_record", 0xED if mutation == "ok_id_wrong" else OK_ID)
    if mutation != "ok_enable_dropped":
        add("set_enabled", ok, 1)
    ti = rec()
    add("popup_record", TITLE_ID)
    add("set_enabled", ti, 1)
    add("text_write", ti, 1 if mutation == "title_color_one" else 0,
        second if mutation == "title_text_is_second" else title,
        1 if mutation == "title_ebx_one" else 0)
    three = second != 0 and case["second_word"] != 0
    if mutation == "second_word_check_dropped":
        three = second != 0
    if mutation == "second_branch_always_single":
        three = False
    if three:
        ef = rec()
        add("popup_record", 0xF1 if mutation == "ef_id_wrong" else FIRST_ID)
        add("set_enabled", ef, 1)
        add("text_write", ef, 0,
            second if mutation == "ef_text_is_second" else text, 0)
        f0 = rec()
        add("popup_record", SECOND_ID)
        add("set_enabled", f0, 1)
        add("text_write", f0, 0 if mutation == "f0_color_zero" else 4,
            title if mutation == "f0_text_is_main" else second, 0)
    else:
        ee = rec()
        add("popup_record", 0xEF if mutation == "ee_id_wrong" else SINGLE_ID)
        add("set_enabled", ee, 1)
        add("text_write", ee, 0, text, 0)
    state = case["global_seed"] if mutation == "callback_store_dropped" \
        else callback
    return {"calls": calls, "state": (state,)}


MUTATIONS = ("free_popups_dropped", "box_id_wrong", "modal_flag_zero",
             "modal_after_enable", "ok_id_wrong", "ok_enable_dropped",
             "title_color_one", "title_text_is_second", "title_ebx_one",
             "second_word_check_dropped", "second_branch_always_single",
             "ef_id_wrong", "ef_text_is_second", "f0_color_zero",
             "f0_text_is_main", "ee_id_wrong", "callback_store_dropped")

OBSERVABLES = ("calls", "state")


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            rig.run(case)
            got = rig.observe(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} message_box_two_text")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()