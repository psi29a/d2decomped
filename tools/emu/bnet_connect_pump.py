# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0043c180 (bnet_connect_pump) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python bnet_connect_pump.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0043c180

`FUN_0043c180` (0x43c180..0x43c4ca, read in full; `XrefsTo` on 2026-12-21 lists
three sites: FUN_00434a00 (`frontend_char_enter`, 0x434aa0 with ECX
`[DAT_007795d4]`, EDX 0 and a pushed 0), 0x435125 and 0x4361f6) is the
connection-state pump the character screens call while the battle.net client
is busy. This reads its body; frontend-char-enter.md:21 names it as the call
that runs after the connect box answers.

    fastcall + one stack word, ret 0x4
    ECX           rec — a record block whose +0x8d and +0xa5 words are used
                  as pointers into the same block (the model only uses the
                  offsets), whose 24 bytes at +0xa5 get zeroed by one path
    EDX           state — nonzero with a pending message runs the "advance"
                  block instead of the deep block
    [ebp+0x8]     p3 — read at three points, overwritten through a pointer

    r = client_m68()                                   ; DAT_0077abf0 slot table
    if r == 0:                                          ; the text branch
        FUN_00524a30(0x14e3); FUN_00433450(handle, TITLE 0x4336c0); return 0
    if DAT_0077ac08 != 0: return 1                      ; no call at all
    FUN_0042f6e0()                                      ; connect-screen setup
    local = client_m28(&local)                          ; writes an int out-param
    if state != 0 and local == 0:                       ; block A
        client_m60(&rec+0x8d, &rec+0xa5)
        FUN_004fa590(0x43b8e0)                          ; loop driver, label push
        if DAT_0077ac04 != 0: FUN_0042f880(); return 0  ; free the popups
        p3 = client_m64(&p3)
        if p3 != 0 and client_m68() != 0:               ; the message switch
            code = 0x14 + (p3 - 2) if (unsigned)(p3 - 2) <= 6 else 0x13
            FUN_0043bf40(code, NULL); return 0          ; box forwarder
    elif p3 != 0 and local == 0:                        ; block B, deep
        client_m9c(&rec+0x8d, 0x779550, &rec+0xa5 pushed)
        FUN_004fa590(0x43b940)
        if DAT_0077ac04 != 0: FUN_0042f880(); return 0
        p3 = client_ma0(&p3)
        if p3 == 1: pass                                ; the one answer skips on
        elif client_m68() != 0: FUN_0043bf40(0xe, NULL); return 0
    if (m68 at the merge) != 0 and local == 0:          ; the clear block
        client_m8(&rec+0x8d, &rec+0xa5)
        FUN_004fa590(0x43b890)
        zero rec +0xa5..+0xb9 (six words)
        if DAT_0077ac04 != 0 or read_dword_779974() != 0: FUN_0042f880(); return 0
    local = client_m28(&local)                          ; second out-param write
    FUN_0042f880()                                      ; free the popups
    if local != 0: return bnet_message_box(&local)      ; its EAX becomes the ret
    DAT_0077ac08 = 1
    if client_m68() == 0: goto tail_box                 ; the {0x12, 0} struct
    if client_mb4() != 0:                               ; the inner attempt
        FUN_00436d50(); FUN_004fa590(0x436e90); FUN_0042f880()
        if read_dword_7799d8() != 0:
            FUN_00449ad0(); client_m10(); FUN_004336c0(TITLE); return 0
        if client_m68() == 0: goto tail_box             ; the re-check after a
        FUN_0042ff10(0); return 1                       ; failed attempt, else quit
    else:                                               ; mb4 zero with a live m68
        FUN_0042ff10(0); return 1                       ; answers the same
    tail_box: bnet_message_box(&{0x12, 0}); return 0

The interface is a table of plain functions at DAT_0077abf0; every slot used
here (+0x8, +0x10, +0x28, +0x60, +0x64, +0x68, +0x9c, +0xa0, +0xb4) is answered
from a scripted sequence that repeats its last word. The three out-param writes
(m28 twice per run at most, m64, ma0) are visible only through the branches, so
the model replays them. DAT_0077ac04 (the create-cancel dword,
src-frontier.md:51) and DAT_0077ac08 script the two flags; the function writes
DAT_0077ac08 to 1 on the inner path and that is read back afterwards.

The rig keeps a record block with a distinct pattern in every word, a fake
client object at DAT_0077abf0 whose slots are stub dispatches, the two globals
per case, and hooks FUN_00524a30 (its handle answers a fixed heap pointer),
FUN_00433450, FUN_004fa590 (the loop driver — the pushed label is an argument),
FUN_0042f6e0, FUN_0042f880, FUN_0042ff10, FUN_00436d50, FUN_00449ad0,
FUN_004336c0, the two global readers and the two box entries. Observables: the
recorded calls with their arguments, the return value, both flag dwords after
the run and the six record words the clear block zeroes. `--mutation-check`
plants one defect per run in the model; a mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x43C180
NAME = "bnet_connect_pump"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLIENT = 0x77ABF0              # the battle.net client: a table of plain functions
FLAG_CANCEL = 0x77AC04         # DAT_0077ac04, src-frontier.md:51
FLAG_CONNECT = 0x77AC08        # DAT_0077ac08, the connecting flag
TITLE = 0x4336C0               # the title screen function, also passed as data
TEXT_ID = 0x14E3               # the string id of the text branch
PATH_DATA = 0x779550           # the constant EDX of the deep block's m9c call
LABELS = {"a": 0x43B8E0, "b": 0x43B940, "c": 0x43B890, "inner": 0x436E90}

M8 = 0x8                       # client slots, by offset in the fake object
M10 = 0x10
M28 = 0x28                     # writes an int through its pointer argument
M60 = 0x60
M64 = 0x64                     # writes an int through its pointer argument
M68 = 0x68                     # the live gate, answered from a sequence
M9C = 0x9C                     # three arguments, one pushed on the stack
MA0 = 0xA0                     # writes an int through its pointer argument
MB4 = 0xB4

STR_TEXT = 0x524A30            # the TBL string resolver (bnet-login-screen.md)
FRONTEND_BACK = 0x433450       # names.tsv frontend_back
LOOP_DRIVER = 0x4FA590         # stores and runs a loop step (bn-poll.md)
CONNECT_SCREEN = 0x42F6E0      # blocking-top20.md:29
FREE_POPUPS = 0x42F880         # frontend-mainmenus.md:420
CALL_42FF10 = 0x42FF10         # no names.tsv name; cited by address
CALL_436D50 = 0x436D50         # no names.tsv name; cited by address
READ_7799D8 = 0x436EA0         # names.tsv read_dword_7799d8
CALL_449AD0 = 0x449AD0         # no names.tsv name; cited by address
BOX_FORWARDER = 0x43BF40       # forwards to the message box with a code in EAX
MESSAGE_BOX = 0x43B9F0         # names.tsv bnet_message_box, reads *its pointer
READ_779974 = 0x42F6D0         # names.tsv read_dword_779974

REC_SIZE = 0x100               # the record block; +0xa5..+0xb8 are the six words
CLEAR_START = 0xA5             # of the clear block zeroes them
CLEAR_COUNT = 6
PATTERN_BASE = 0xBEEF0000      # the pattern word value: base or index * 0x111
BOX_RESULT = 0x51EE            # what the message box hook answers on its tails

LIMIT = 200000
M32 = 0xFFFFFFFF
KEYS = ("calls", "ret", "flags", "rec_tail", "esp")


class Seq:
    """A scripted answer sequence that repeats its last word."""

    def __init__(self, values, default):
        self.values = list(values) if values else [default]

    def pop(self):
        return self.values.pop(0) if len(self.values) > 1 else self.values[0]


def pattern_word(index):
    """The distinct initial value of one record word."""
    return (PATTERN_BASE + index * 0x111) & M32


def case(state=0, p3=0, ac04=0, ac08=0, m68=(5,), m28=(0,), m64=6, ma0=7,
         mb4=9, read779974=0, read7799d8=0, box_result=BOX_RESULT, cancel_midway=0):
    """One call: the record contents are always the pattern; the rest scripted.
    cancel_midway makes the clear block's loop step set DAT_0077ac04 itself."""
    return (state & M32, p3 & M32, ac04, ac08, tuple(m68), tuple(m28), m64 & M32,
            ma0 & M32, mb4 & M32, read779974 & M32, read7799d8 & M32, box_result,
            cancel_midway)


CLAIMS = (
    "entry_text_dropped",      # a zero m68 at the entry skips neither resolver nor back
    "connect_flag_ignored",    # DAT_0077ac08 set no longer returns 1 early
    "state_gate_dropped",      # block A also runs with state 0 when local is 0
    "m64_answer_ignored",      # block A keeps the original p3 instead of m64's write
    "switch_code_off_by_one",  # the message switch codes start at 0x15
    "ma0_result_ignored",      # block B keeps the original p3 instead of ma0's write
    "zeroing_dropped",         # the clear block leaves the six record words alone
    "clear_flag_ignored",      # the clear block ignores DAT_0077ac04 after the loop
    "inner_title_dropped",     # a successful inner attempt does not raise the title
    "tail_box_code_wrong",     # the tail struct carries 0x13 instead of 0x12
    "connect_flag_not_set",    # DAT_0077ac08 stays at its old value on the inner path
    "tail_result_zeroed",      # the &local message box's answer is not the ret
)


M10_ANSWER = 0x33              # what the +0x10 slot answers, a constant for both sides


def parse(case, mutation, rig):
    """The model: the recorded calls, the ret, the flags and the record words."""
    st = {"ret": 0, "flag": case[3], "cancel": case[2], "cleared": False, "local": 0}
    events = []

    def out():
        image = b"".join(struct.pack("<I", pattern_word(i)) for i in range(REC_SIZE // 4))
        tail = (bytes(CLEAR_COUNT * 4) if st["cleared"] and mutation != "zeroing_dropped"
                else image[CLEAR_START:CLEAR_START + CLEAR_COUNT * 4])
        return {"calls": tuple(events), "ret": st["ret"],
                "flags": (st["cancel"], st["flag"]), "rec_tail": tail,
                "esp": None, "eip": None}

    seqs = {"m68": Seq(case[4], 5), "m28": Seq(case[5], 0),
            "m64": Seq((case[6],), 6), "ma0": Seq((case[7],), 7),
            "mb4": Seq((case[8],), 9), "read779974": Seq((case[9],), 0),
            "read7799d8": Seq((case[10],), 0), "m10": Seq((M10_ANSWER,), M10_ANSWER)}

    def m68():
        answer = seqs["m68"].pop()
        events.append(("m68", answer))
        return answer

    def box_code(p3_value):
        delta = (p3_value - 2) & M32
        base = 0x15 if mutation == "switch_code_off_by_one" else 0x14
        return base + delta if delta <= 6 else 0x13

    def tail_box():
        events.append(("message_box",
                       0x13 if mutation == "tail_box_code_wrong" else 0x12))
        st["ret"] = 0

    def inner():
        answer = seqs["mb4"].pop()
        events.append(("mb4", answer))
        if answer == 0:                       # a live m68 with no mb4 answers the same
            events.append(("call_42ff10",))
            st["ret"] = 1
            return
        events.append(("call_436d50",))
        events.append(("loop", LABELS["inner"]))
        events.append(("free_popups",))
        read_answer = seqs["read7799d8"].pop()
        events.append(("read_7799d8", read_answer))
        if read_answer != 0:
            events.append(("call_449ad0",))
            events.append(("m10", seqs["m10"].pop()))
            if mutation != "inner_title_dropped":
                events.append(("title",))
            st["ret"] = 0
            return
        if m68() != 0:                        # the re-check after a failed attempt
            events.append(("call_42ff10",))
            st["ret"] = 1
        else:
            tail_box()

    def shared_tail():
        local = seqs["m28"].pop()
        events.append(("m28", local))
        events.append(("free_popups",))
        if local != 0:
            events.append(("message_box", local))
            st["ret"] = 0 if mutation == "tail_result_zeroed" else case[11]
            return
        st["flag"] = case[3] if mutation == "connect_flag_not_set" else 1
        if m68() == 0:
            tail_box()
        else:
            inner()

    def merge():
        """The clear block when it is live, then the shared tail."""
        if m68() != 0 and st["local"] == 0:
            events.append(("m8", 0x8D, 0xA5))
            events.append(("loop", LABELS["c"]))
            st["cleared"] = True
            if case[12] != 0:
                st["cancel"] = 1        # the loop step cancelled during the run
            if st["cancel"] != 0 and mutation != "clear_flag_ignored":
                events.append(("free_popups",))
                st["ret"] = 0
                return
            answer = seqs["read779974"].pop()
            events.append(("read_779974", answer))
            if answer != 0:
                events.append(("free_popups",))
                st["ret"] = 0
                return
        shared_tail()

    def block_a():
        events.append(("m60", 0x8D, 0xA5))
        events.append(("loop", LABELS["a"]))
        if case[2] != 0:
            events.append(("free_popups",))
            st["ret"] = 0
            return
        written = seqs["m64"].pop()
        events.append(("m64", written))
        used = case[1] if mutation == "m64_answer_ignored" else written
        if used != 0:
            answer = m68()
            if answer != 0:
                events.append(("box", box_code(used)))
                st["ret"] = 0
                return
        merge()

    def block_b():
        if case[1] == 0 or st["local"] != 0:
            merge()
            return
        events.append(("m9c", 0x8D, PATH_DATA, 0xA5))
        events.append(("loop", LABELS["b"]))
        if case[2] != 0:
            events.append(("free_popups",))
            st["ret"] = 0
            return
        written = seqs["ma0"].pop()
        events.append(("ma0", written))
        used = case[1] if mutation == "ma0_result_ignored" else written
        if used != 1:
            answer = m68()
            if answer != 0:
                events.append(("box", 0xE))
                st["ret"] = 0
                return
        merge()

    # ---- the entry gate ---------------------------------------------------
    if m68() == 0:
        if mutation != "entry_text_dropped":
            events.append(("str_text", TEXT_ID))
            events.append(("back", rig.text_handle, TITLE))
        st["ret"] = 0
        return out()
    if case[3] != 0 and mutation != "connect_flag_ignored":
        st["ret"] = 1
        return out()

    events.append(("connect_screen",))
    local = seqs["m28"].pop()
    events.append(("m28", local))
    st["local"] = local
    if (case[0] != 0 and local == 0) or (mutation == "state_gate_dropped"
                                         and local == 0):
        block_a()
    else:
        block_b()
    return out()


class Rig:
    """The emulated game with a fake client object and the record; every call
    recorded and answered from the case."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        self.calls = []
        self.text_handle = machine.alloc(0x40)          # what the resolver answers
        self.seqs = {}
        self.rec_base = None
        self.cancel_midway = 0
        self.iface = machine.alloc(0x200)
        machine.w32(CLIENT, self.iface)
        for off, name in ((M8, "m8"), (M10, "m10"), (M28, "m28"), (M60, "m60"),
                          (M64, "m64"), (M68, "m68"), (M9C, "m9c"), (MA0, "ma0"),
                          (MB4, "mb4")):
            a = emu.STUB + 16 * len(machine.slots)
            machine.slots[a] = (name, lambda e, n=name: (self.on_slot(e, n), POP[n]))
            machine.w32(self.iface + off, a)
        for addr, target, nstack in ((STR_TEXT, self.on_str_text, 0),
                                     (FRONTEND_BACK, self.on_back, 0),
                                     (LOOP_DRIVER, self.on_loop, 1),
                                     (CONNECT_SCREEN, self.on_plain, 0),
                                     (FREE_POPUPS, self.on_free_popups, 0),
                                     (READ_7799D8, self.on_read_7799d8, 0),
                                     (BOX_FORWARDER, self.on_box_forwarder, 0),
                                     (MESSAGE_BOX, self.on_message_box, 0),
                                     (READ_779974, self.on_read_779974, 0),
                                     (CALL_42FF10, "call_42ff10", 0),
                                     (CALL_436D50, "call_436d50", 0),
                                     (CALL_449AD0, "call_449ad0", 0),
                                     (TITLE, "title", 0)):
            if isinstance(target, str):
                machine.hook(addr, lambda e, n=target: self.on_named(e, n), nstack)
            else:
                machine.hook(addr, target, nstack)
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000

    def on_slot(self, e, name):
        if name == "m68":
            answer = self.seqs["m68"].pop()
            self.calls.append(("m68", answer))
            return answer
        if name in ("m28", "m64", "ma0"):
            value = self.seqs[name].pop()
            self.calls.append((name, value))
            e.w32(e.mu.reg_read(UC_X86_REG_ECX), value)   # the out-param write
            return 0
        if name == "m10":
            answer = self.seqs["m10"].pop()
            self.calls.append(("m10", answer))
            return answer
        if name == "mb4":
            answer = self.seqs["mb4"].pop()
            self.calls.append(("mb4", answer))
            return answer
        ecx = e.mu.reg_read(UC_X86_REG_ECX) - self.rec_base
        if name == "m9c":                     # EDX is the constant data address
            pushed = e.arg(0) - self.rec_base
            self.calls.append(("m9c", ecx,
                               e.mu.reg_read(UC_X86_REG_EDX), pushed))
            return 0
        edx = e.mu.reg_read(UC_X86_REG_EDX) - self.rec_base
        self.calls.append((name, ecx, edx))
        return 0

    def on_str_text(self, e):
        text_id = e.mu.reg_read(UC_X86_REG_ECX)         # the id travels in ECX
        self.calls.append(("str_text", text_id))
        return self.text_handle

    def on_back(self, e):
        self.calls.append(("back", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_loop(self, e):
        label = e.arg(0)
        self.calls.append(("loop", label))
        if label == LABELS["c"] and self.cancel_midway:
            self.machine.w32(FLAG_CANCEL, 1)   # the step cancels during the run
        return 0

    def on_plain(self, e):
        self.calls.append(("connect_screen",))
        return 0

    def on_free_popups(self, e):
        self.calls.append(("free_popups",))
        return 0

    def on_named(self, e, name):
        self.calls.append((name,))
        return 0

    def on_message_box(self, e):
        word = e.r32(e.mu.reg_read(UC_X86_REG_ECX))
        self.calls.append(("message_box", word))
        return self.box_result

    def on_box_forwarder(self, e):
        self.calls.append(("box", e.mu.reg_read(UC_X86_REG_EAX)))
        return 0

    def on_read_779974(self, e):
        answer = self.seqs["read779974"].pop()
        self.calls.append(("read_779974", answer))
        return answer

    def on_read_7799d8(self, e):
        answer = self.seqs["read7799d8"].pop()
        self.calls.append(("read_7799d8", answer))
        return answer

    def install(self, case):
        (state, p3, ac04, ac08, m68, m28, m64, ma0, mb4, read779974, read7799d8,
         box_result, cancel_midway) = case
        machine = self.machine
        self.calls = []
        self.cancel_midway = cancel_midway
        self.seqs = {"m68": Seq(m68, 5), "m28": Seq(m28, 0), "m64": Seq((m64,), 6),
                     "ma0": Seq((ma0,), 7), "mb4": Seq((mb4,), 9),
                     "read779974": Seq((read779974,), 0),
                     "read7799d8": Seq((read7799d8,), 0), "m10": Seq((M10_ANSWER,), 0x33)}
        self.box_result = box_result
        machine.w32(FLAG_CANCEL, ac04)
        machine.w32(FLAG_CONNECT, ac08)
        self.rec_base = machine.alloc(REC_SIZE)
        machine.mu.mem_write(self.rec_base,
                             b"".join(struct.pack("<I", pattern_word(i))
                                     for i in range(REC_SIZE // 4)))

    def run(self, case):
        self.install(case)
        machine = self.machine
        result = machine.call(FUNC, case[1], ecx=self.rec_base, edx=case[0], limit=LIMIT)
        tail = machine.read(self.rec_base + CLEAR_START, CLEAR_COUNT * 4)
        return {"calls": tuple(self.calls), "ret": result,
                "flags": (machine.r32(FLAG_CANCEL), machine.r32(FLAG_CONNECT)),
                "rec_tail": tail,
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


POP = {"m8": 0, "m10": 0, "m28": 0, "m60": 0, "m64": 0, "m68": 0,
       "m9c": 1, "ma0": 0, "mb4": 0}


def fixed_cases():
    """Every gate and both blocks of the pump."""
    return [
        ("entry_text_branch", case(m68=(0,))),            # resolver + back, ret 0
        ("connect_flag_returns_one", case(ac08=1, m68=(5, 4, 3))),   # no call but that
        ("block_a_message_switch", case(state=1, p3=0x99, m68=(5, 4), m64=6)),
        ("block_a_zero_to_merge_inner_fail",            # merge, clear, inner fails
         case(state=1, p3=7, m68=(5, 2), m64=0, m28=(0,), mb4=9, read7799d8=0)),
        ("deep_b_message_box_e", case(state=0, p3=9, m68=(5, 7), ma0=7)),
        ("deep_b_ma0_one_skips_box", case(state=0, p3=4, m68=(5, 2, 1), ma0=1, mb4=0)),
        ("state_live_local_busy_tail_box", case(state=1, m68=(5, 2), m28=(6, 3))),
        ("deep_b_needs_a_nonzero_p3", case(state=0, p3=0, m68=(5, 2), mb4=0)),
        ("m64_write_drives_the_switch", case(state=1, p3=0, m68=(5, 4), m64=5)),
        ("ma0_write_opens_the_box", case(state=0, p3=1, m68=(5, 7), ma0=7)),
        ("tail_struct_box_after_idle", case(state=0, p3=0, m68=(5, 0), mb4=9)),
        ("inner_success_raises_title", case(state=0, p3=0, m68=(5, 0, 5), mb4=9,
                                            read7799d8=9)),
        ("clear_block_cancel_midway", case(state=0, p3=0, m68=(5, 2), cancel_midway=1)),
        ("merge_read_flag_frees_the_popups", case(state=0, p3=0, m68=(5, 2),
                                                  read779974=4)),
    ]


def random_case(rng):
    """Random gates, sequences and flag pairs."""
    return case(state=rng.choice([0, 0, rng.randrange(1, 4)]),
                p3=rng.choice([0, 1, rng.randrange(2, 16)]),
                ac04=rng.choice([0, 0, 1]), ac08=rng.choice([0, 0, 1]),
                m68=[rng.randrange(0, 9) for _ in range(rng.randrange(1, 5))],
                m28=[rng.randrange(0, 9) for _ in range(rng.randrange(1, 4))],
                m64=rng.randrange(0, 12), ma0=rng.choice([0, 1, rng.randrange(2, 12)]),
                mb4=rng.choice([0, rng.randrange(1, 9)]),
                read779974=rng.choice([0, rng.randrange(1, 5)]),
                read7799d8=rng.choice([0, rng.randrange(1, 5)]),
                box_result=rng.choice([0, BOX_RESULT]),
                cancel_midway=rng.choice([0, 0, 1]))


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if isinstance(got, tuple) and isinstance(want, tuple):
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"call {index}: got={left!r} want={right!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append((f"random_{len(cases)}", random_case(rng)))
    for number, (name, spec) in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation, rig)
        want["esp"] = rig.sp_init
        for key in KEYS:
            if want[key] is not None and got[key] != want[key]:
                return (f"case {number} {name} FUN_{FUNC:08x}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} {name} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261221)
    parser.add_argument("--count", type=int, default=96)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for "
          f"FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in CLAIMS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(CLAIMS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()