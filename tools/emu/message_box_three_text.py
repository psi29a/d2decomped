# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004332b0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python message_box_three_text.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004332b0

`message_box_three_text` raises the message box with a title and three
texts (0x4332b0..0x43337a, ECX title, EDX text, stack the second and
third text and the callback, `ret 0xc`; frontend-mainmenus.md "Message
boxes" — the 0xf1 485x290 box, OK 0xf2, title 0xf3 Font30, the texts
0xf4 / 0xf5 Font24 and 0xf6 in colour 4 Font16):

    PUSH EBP ; MOV EBP,ESP ; PUSH ECX ; PUSH EBX ; PUSH ESI ; PUSH EDI
    [EBP-4] = title, EDI = text
    CALL 0x42f3f0                    ; frees the popup controls, empties the list
    ECX 0xf1 ; CALL 0x42f3a0         ; the box record (485x290)
    (box, 1) to 0x4fa470             ; the modal setter
    (box, 1) to 0x4fa420             ; the +8 bit 3 setter
    ECX 0xf2 ; CALL 0x42f3a0 ; (ok, 1) to 0x4fa420
    ECX 0xf3 ; CALL 0x42f3a0 ; (title, 1) to 0x4fa420
    0x4330a0 with (title, colour 0, EDX title, EBX the incoming EBX with
      its low byte cleared by XOR BL,BL at 0x433309)     ; writes the title
    ECX 0xf4 ; CALL 0x42f3a0 ; (it, 1) to 0x4fa420 ; 0x4330a0 (it, 0,
      EDX the text, EBX as above)
    ECX 0xf5 ; CALL 0x42f3a0 ; (it, 1) to 0x4fa420 ; 0x4330a0 (it, 0,
      EDX [EBP+8] the second text, EBX as above)
    ECX 0xf6 ; CALL 0x42f3a0 ; (it, 1) to 0x4fa420 ; 0x4330a0 (it, 4,
      EDX [EBP+0xc] the third text, EBX as above)
    EAX = [EBP+0x10] the callback; [DAT_007795bc] = EAX; RET 0xc

The five callees are hooked (0, 0, 2, 2 and 2 stack words): the popup
record builder answers a fresh record per call (0x510000 + 4 x the call
number), the setters and the text writer answer 0 and record what they
were handed (the text writer records the two stack words, EDX and EBX).
The fixtures seed DAT_007795bc per case and pass the four texts and the
callback as pointers the function hands on without reading (it dereferences
none of them), and the incoming EBX anywhere in 32 bits (XOR BL,BL clears
its low byte only, so the text writes see that masked value). The
observables are the ordered call log, the callback global and the EAX the
RET keeps.

The fixed cases take the four texts and the callback over null, wild and
code-range pointers, the seeded global over 0 and 0xffffffff, and the
incoming EBX over a low byte set and clear. `--mutation-check` plants one
defect per run; a mutant must be caught by a fixed case.

`d2d` has its own message boxes (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4332B0                  # message_box_three_text
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec51535657" "8bfa894dfc")   # prologue to [EBP-4]
TAIL_AT = FUNC + 0xBC
TAIL = bytes.fromhex("8b45105f5ea3bc9577005b8be55dc2")  # the callback store
FREE_POPUPS = 0x42F3F0           # frees the popup controls, empties the list
POPUP_RECORD = 0x42F3A0          # (ECX an index): a popup-list record
SET_MODAL = 0x4FA470             # (control, flag): the modal control
SET_ENABLED = 0x4FA420           # (control, on): the +8 bit 3 setter
TEXT_WRITE = 0x4330A0            # (control, colour, EDX text, EBX): writes a text
CALLBACK_GLOBAL = 0x7795BC       # DAT_007795bc, the box callback
BOX_ID, OK_ID, TITLE_ID = 0xF1, 0xF2, 0xF3
TEXT1_ID, TEXT2_ID, TEXT3_ID = 0xF4, 0xF5, 0xF6
RECORD_BASE = 0x510000           # a fresh record per builder call
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
CALL_LIMIT = 100000


class Rig:
    """One emulator; each case seeds the callback global, and the hooks
    record what they were handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        if m.read(STOCK_AT, len(STOCK)) != STOCK \
                or m.read(TAIL_AT, len(TAIL)) != TAIL:
            raise SystemExit(f"{exe} is not the game.exe this oracle cites")
        self.calls = []
        self.made = 0
        self.eax = 0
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
        """A spec: the four texts, the callback, the seeded global and the
        incoming EBX. The function reads no argument memory."""
        self.machine.w32(CALLBACK_GLOBAL, spec["global_seed"])
        return spec

    def run(self, case):
        """The call; the function has no fatal path of its own."""
        m = self.machine
        self.calls = []
        self.made = 0
        self.eax = m.call(FUNC, case["second"], case["third"],
                          case["callback"], ecx=case["title"],
                          edx=case["text"], limit=CALL_LIMIT,
                          regs={"eax": case["eax"], "ebx": case["ebx"],
                                "esi": case["esi"], "edi": case["edi"]})
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        if esp != SP_INIT:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")

    def observe(self, case):
        return {"calls": list(self.calls),
                "state": (self.machine.r32(CALLBACK_GLOBAL),),
                "eax": (self.eax & 0xFFFFFFFF,)}


def case(title=0x400001, text=0x400002, second=0x400003, third=0x400004,
         callback=0x4336C0, global_seed=0xDEAD0001, ebx=0x0C000011,
         eax=0x60000011, esi=0x40000011, edi=0x10000011):
    return {"title": title, "text": text, "second": second, "third": third,
            "callback": callback, "global_seed": global_seed, "ebx": ebx,
            "eax": eax, "esi": esi, "edi": edi}


def fixed_cases():
    """The four texts and the callback over null, wild and code-range
    pointers; the seeded global over 0 and 0xffffffff; the incoming EBX
    with its low byte set and clear."""
    return [
        case(),                                                   # the defaults
        case(second=0),                                            # null second
        case(third=0),                                             # null third
        case(callback=0, global_seed=0),                           # null callback
        case(callback=0xFFFFFFFF, global_seed=0x7795BC00),         # wild callback
        case(title=0, text=0),                                     # null pair
        case(callback=1, global_seed=2),                           # small words
        case(title=0xFFFFFFFF, text=0x5000, second=0x80000001,
             third=0x100),                                         # wild texts
        case(ebx=0x11223300),                                      # EBX low byte clear
        case(global_seed=0xFFFFFFFF),                              # seeded global
        case(title=0x5000, text=0x5004, second=0x5008, third=0x500C,
             callback=0x510000, global_seed=1),                    # low pointers
        case(ebx=0xFFFFFF80, title=0x80000000),                    # sign words
    ]


def random_case(rng):
    """The four texts, the callback, the seeded global and the registers
    anywhere in 32 bits."""
    return case(title=rng.getrandbits(32), text=rng.getrandbits(32),
                second=rng.getrandbits(32), third=rng.getrandbits(32),
                callback=rng.getrandbits(32), global_seed=rng.getrandbits(32),
                ebx=rng.getrandbits(32), eax=rng.getrandbits(32),
                esi=rng.getrandbits(32), edi=rng.getrandbits(32))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    calls = []
    counter = [0]
    mask = 0xFFFFFFFF

    def rec():
        record = RECORD_BASE + 4 * counter[0]
        counter[0] += 1
        return record

    def add(label, *args):
        calls.append((label,) + args)

    # XOR BL,BL clears the low byte only; the text writes see this value
    ebx_now = case["ebx"] & 0xFFFFFF00
    if mutation == "title_ebx_kept":
        ebx_writes = case["ebx"] & mask
    else:
        ebx_writes = ebx_now

    def title_write(text, colour):
        add("text_write", title_rec, colour, text, ebx_writes)

    if mutation != "free_popups_dropped":
        add("free_popups")
    box = rec()
    add("popup_record", 0xF5 if mutation == "box_id_wrong" else BOX_ID)
    flag = 0 if mutation == "modal_flag_zero" else 1
    if mutation == "modal_after_enable":
        add("set_enabled", box, 1)
        add("set_modal", box, flag)
    else:
        if mutation != "modal_dropped":
            add("set_modal", box, flag)
        if mutation != "box_enable_dropped":
            add("set_enabled", box, 1)
    ok = rec()
    add("popup_record", 0xF3 if mutation == "ok_id_wrong" else OK_ID)
    if mutation != "ok_enable_dropped":
        add("set_enabled", ok, 1)
    title_rec = rec()
    add("popup_record", 0xF2 if mutation == "title_id_wrong" else TITLE_ID)
    if mutation != "title_enable_dropped":
        add("set_enabled", title_rec, 1)
    title_write(case["text"] if mutation == "title_text_is_main"
                else case["title"],
                4 if mutation == "title_color_four" else 0)
    t1 = rec()
    add("popup_record", 0xF3 if mutation == "fourth_id_wrong" else TEXT1_ID)
    if mutation != "fourth_enable_dropped":
        add("set_enabled", t1, 1)
    add("text_write", t1, 4 if mutation == "fourth_color_four" else 0,
        case["title"] if mutation == "fourth_text_is_title" else case["text"],
        ebx_writes)
    t2 = rec()
    add("popup_record", 0xF4 if mutation == "fifth_id_wrong" else TEXT2_ID)
    if mutation != "fifth_enable_dropped":
        add("set_enabled", t2, 1)
    add("text_write", t2, 4 if mutation == "fifth_color_four" else 0,
        case["third"] if mutation == "fifth_text_is_third" else case["second"],
        ebx_writes)
    if mutation != "sixth_block_dropped":
        t3 = rec()
        add("popup_record", 0xF5 if mutation == "sixth_id_wrong" else TEXT3_ID)
        add("set_enabled", t3, 1)
        add("text_write", t3, 0 if mutation == "sixth_color_zero" else 4,
            case["second"] if mutation == "sixth_text_is_second"
            else case["third"], ebx_writes)
    callback = case["callback"]
    if mutation == "callback_slot_is_third":
        callback = case["third"]
    state = case["global_seed"] if mutation == "callback_store_dropped" \
        else 0 if mutation == "callback_store_zeroed" else callback
    eax = case["third"] if mutation == "eax_is_third" else callback
    return {"calls": calls, "state": (state,), "eax": (eax & mask,)}


MUTATIONS = ("free_popups_dropped", "box_id_wrong", "modal_dropped",
             "modal_flag_zero", "modal_after_enable", "box_enable_dropped",
             "ok_id_wrong", "ok_enable_dropped", "title_id_wrong",
             "title_enable_dropped", "title_color_four", "title_text_is_main",
             "title_ebx_kept", "fourth_id_wrong", "fourth_enable_dropped",
             "fourth_color_four", "fourth_text_is_title", "fifth_id_wrong",
             "fifth_enable_dropped", "fifth_color_four", "fifth_text_is_third",
             "sixth_id_wrong", "sixth_block_dropped", "sixth_color_zero",
             "sixth_text_is_second", "callback_slot_is_third",
             "callback_store_dropped", "callback_store_zeroed",
             "eax_is_third")

OBSERVABLES = ("calls", "state", "eax")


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
    parser.add_argument("--seed", type=int, default=20261218)
    parser.add_argument("--count", type=int, default=40)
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
    fixed = len(fixed_cases())
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} "
          f"message_box_three_text ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, max(args.count, 12), mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} "
              f"message_box_three_text")


if __name__ == "__main__":
    main()