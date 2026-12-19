# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00435330 (bnet_login_screen) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python bnet_login_screen.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00435330

`FUN_00435330` (0x435330..0x435578) is the realm and login screen the docs
point at: frontend-menu-table.md:139 and :147 route BATTLE.NET and OTHER
MULTIPLAYER's OPEN BATTLE.NET here, frontend-mainmenus.md:273 and :345 send a
finished new account and a finished email change back to it, and
frontend-char-enter.md:21 names the interface method at DAT_0077abf0+0x68 it
starts with. `XrefsTo 0x435330` on 2026-12-18 lists nine sites.

    no arguments, plain RET; EBP frame, a 0x400 local at [ebp-0x400]
    00435342  DAT_00779954 = 1, then the method at [DAT_0077abf0]+0x68
    00435350  0 -> the realm block at 0x435362
    00435354  otherwise FUN_0043b840 (frontend_flag_77ac08_get); 0 -> 0x435374
    0043535d  otherwise FUN_0043b9a0 (the disconnect) falls into 0x435362
    00435362  the realm block: FUN_004336c0 (the title), then FUN_0043bf60
              (the connecting box); a 0 answer goes to the epilogue
    00435374  the body: DAT_0077958c, DAT_00779334, DAT_007795a8 and
              DAT_00779594 cleared, then FUN_0043c4f0 (tear down the
              last screen)
    00435392  records 0x15 and 0x16 through FUN_0042f430; record 0x1a gets
              the string 0x1468 (FUN_00524a30) as its text (FUN_004fd060)
    004353c5  record 0x1b gets the string 0x1469 the same way
    004353e4  FUN_00408f20 (the expansion test); 0 -> record 0x1f with the
              string 0x1454 through FUN_004fc9b0 and three pushed zeros
    0043540d  record 0x20 with the string 0x1455 the same way
    0043542f  record 0x22 becomes DAT_0077958c (the account box): +0x48 0x10,
              the callback 0x433be0 and the filter 0x42fde0 (sevt_char_classify)
    0043546a  record 0x23 becomes DAT_00779334 (the password box): +0x48 0xd,
              the callback 0x433be0 and the filter 0x42fe60
    004354a5  FUN_00414e50("Diablo II", "Last BNet", 0, local, 0x400)
    004354c1  1 -> FUN_004ffe10(account box, local) and the password box
              pushed; otherwise the account box is pushed. Either way
              FUN_004f91c0 (focus, one stack word)
    004354e4  FUN_004fddd0 twice: (account, password) then (password, account)
    00435506  records 0x24, 0x25 and 0x26, the 0x26 handle into DAT_00779594,
              then record 0x27, then FUN_004306c0
    00435538  DAT_00779980 nonzero -> record 0x28 with the string 0x2b62
    0043555f  FUN_00514d80 nonzero -> FUN_005148f0(1) (the frontend playlist)
    00435573  the epilogue: POP ESI, MOV ESP,EBP, POP EBP, RET

The record helper is `FUN_0042f430` (char-create-table.md:177: record N from
`0x708d10 + N*0x30`), the string resolver is `FUN_00524a30`, the text write is
`FUN_004fd060` and the line write is `FUN_004fc9b0` (frontend-menu-table.md
draws title-screen lines with it and char-create-table.md:340 records its
three pushed zeros). The four box setters are `editbox_set_48Kind`,
`editbox_set_26cKind`, `editbox_set_filterKind` and `editbox_set_narrow`;
`focus_control_set` takes one stack word (ret 4) and `editbox_pair_link`
links two boxes. `FUN_0043b840` is `frontend_flag_77ac08_get`
(src-frontier.md:53), `FUN_0043b9a0` the Battle.net disconnect
(frontend-menu-table.md:131), `FUN_004336c0` the title build
(frontend-menu-table.md:127), `FUN_0043bf60` the connecting box
(frontend-mainmenus.md:384), `FUN_0043c4f0` the screen teardown
(frontend-menu-table.md:133) and `FUN_00514d80`/`FUN_005148f0(1)` the
frontend playlist (frontend-menu-table.md:149).

The rig answers the interface method through a stub slot written into a fake
object at DAT_0077abf0 and hooks the rest. Record handles come back as
0x1000 + the record id and each string id gets one heap buffer holding
"tbl<id>", so the text the body writes is visible in the call log. The five
globals start at 0xDEAD0000, so a cleared box and an uncleared one differ.
The observables are the ordered calls, the five globals, the ESP read inside
the registry call and inside FUN_004306c0 (the two stack-word counts show
there), and EIP.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

FUNC = 0x435330
NAME = "bnet_login_screen"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CLIENT = 0x77ABF0            # the interface object pointer
METHOD_OFF = 0x68            # the realm front-end method slot
FLAG_WORD = 0x779954         # set to 1 before the method call
BOX_ACCOUNT = 0x77958C
BOX_PASSWORD = 0x779334
BOX_VERIFY = 0x7795A8
BOX_FOURTH = 0x779594
EXTRA_WORD = 0x779980        # gates the 0x28 record; the body only reads it
GLOBALS = (FLAG_WORD, BOX_ACCOUNT, BOX_PASSWORD, BOX_VERIFY, BOX_FOURTH)
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000
JUNK = 0xDEAD0000            # what the rig leaves in the globals

METHOD_GET = 0x43B840        # frontend_flag_77ac08_get
DISCONNECT = 0x43B9A0
TITLE_BUILD = 0x4336C0
CONNECT_BOX = 0x43BF60
TEAR_DOWN = 0x43C4F0
ADD_RECORD = 0x42F430
STRING_TEXT = 0x524A30
SET_TEXT = 0x4FD060
EXPANSION = 0x408F20
ADD_LINE = 0x4FC9B0          # three stack words (ret 0xc)
BOX_KIND = 0x4FDD50          # editbox_set_48Kind
BOX_CALLBACK = 0x4FDB00      # editbox_set_26cKind
BOX_FILTER = 0x4FDAD0        # editbox_set_filterKind
BOX_NARROW = 0x4FFE10        # editbox_set_narrow
FOCUS_BOX = 0x4F91C0         # focus_control_set, one stack word (ret 4)
BOX_LINK = 0x4FDDD0          # editbox_pair_link
SCREEN_MORE = 0x4306C0
MUSIC_ON = 0x514D80
MUSIC_PLAY = 0x5148F0
REG_GET = 0x414E50           # the registry read, five stack words (ret 0x14)

KEY_TEXT = b"Diablo II"      # 0x6cc8b8
VALUE_TEXT = b"Last BNet"    # 0x6d4c6c
CALLBACK = 0x433BE0
FILTER_ACCOUNT = 0x42FDE0    # sevt_char_classify
FILTER_PASSWORD = 0x42FE60
ACCOUNT_KIND = 0x10
PASSWORD_KIND = 0xD
LOCAL_SIZE = 0x400
RECORD_BASE = 0x1000         # the handle the rig answers: base + the record id
SP_REG = 0x18                # ESP inside the registry call, from the method hook
SP_EXTRA = 4                 # ESP inside FUN_004306c0, from the method hook
LIMIT = 400000
KEYS = ("calls", "globals", "sp_reg", "sp_extra", "esp", "eip")


def handle_of(rid):
    """The record handle the rig answers for one record id."""
    return RECORD_BASE + rid


def tbl_text(sid):
    """The text the rig answers for one string-table id."""
    return ("tbl%04x" % sid).encode("latin-1")


def text_at(machine, at):
    """A string in emulated memory, as bytes."""
    return machine.cstr(at).encode("latin-1")


def text_of(chunk):
    """The bytes up to the first NUL."""
    end = chunk.find(b"\0")
    return bytes(chunk) if end < 0 else bytes(chunk[:end])


def clip(text, size):
    """The registry read's write into the frame local."""
    if size <= 0:
        return b""
    return bytes(text)[:size - 1] + b"\0"


def parse(case, mutation, rig):
    """The model: the path game.exe takes, its calls and its globals."""
    method, flag, back, expand, reg, reg_text, extra, music = case
    calls = []
    boxes = [JUNK] * 5

    calls.append(("method", (method,)))
    if mutation != "flag_word_dropped":
        boxes[0] = 1
    body = False
    live = True if mutation == "method_gate_dropped" else method != 0
    if live:
        calls.append(("flag", (flag,)))
        closed = True if mutation == "flag_gate_dropped" else flag != 0
        if closed:
            if mutation != "disc_dropped":
                calls.append(("disc", ()))
        else:
            body = True
    if not body:
        if mutation != "title_dropped":
            calls.append(("title", ()))
        calls.append(("connect", (back,)))
        if back != 0 or mutation == "connect_gate_dropped":
            body = True
    if not body:
        return finish(rig, calls, boxes, None, None)

    if mutation != "clears_dropped":
        boxes[1] = boxes[2] = boxes[3] = boxes[4] = 0
    if mutation != "tear_dropped":
        calls.append(("tear", ()))

    first, second = (0x16, 0x15) if mutation == "rec_order_swap" else (0x15, 0x16)
    if mutation != "rec_15_dropped":
        calls.append(("rec", (first, handle_of(first))))
    if mutation != "rec_16_dropped":
        calls.append(("rec", (second, handle_of(second))))
    if mutation != "rec_1a_dropped":
        box = handle_of(0x1A)
        calls.append(("rec", (0x1A, box)))
        sid = 0x1469 if mutation == "text_1468_wrong" else 0x1468
        calls.append(("tbl", (sid, tbl_text(sid))))
        if mutation != "text_1a_dropped":
            calls.append(("text", (box, tbl_text(sid))))
    if mutation != "rec_1b_dropped":
        box = handle_of(0x1B)
        calls.append(("rec", (0x1B, box)))
        sid = 0x1468 if mutation == "text_1469_wrong" else 0x1469
        calls.append(("tbl", (sid, tbl_text(sid))))
        if mutation != "text_1b_dropped":
            calls.append(("text", (box, tbl_text(sid))))

    calls.append(("expand", (expand,)))
    skip = (expand == 0) if mutation == "expand_gate_dropped" else expand != 0
    if not skip:
        rid = 0x20 if mutation == "line_1f_id_wrong" else 0x1F
        sid = 0x1455 if mutation == "line_1454_wrong" else 0x1454
        if mutation != "rec_1f_dropped":
            calls.append(("rec", (rid, handle_of(rid))))
            calls.append(("tbl", (sid, tbl_text(sid))))
            words = (0, 0) if mutation == "line_words_wrong" else (0, 0, 0)
            if mutation != "line_1f_dropped":
                calls.append(("line", (handle_of(rid), words, tbl_text(sid))))

    rid = 0x20
    sid = 0x1454 if mutation == "line_1455_wrong" else 0x1455
    if mutation != "rec_20_dropped":
        calls.append(("rec", (rid, handle_of(rid))))
        calls.append(("tbl", (sid, tbl_text(sid))))
        if mutation != "line_20_dropped":
            calls.append(("line", (handle_of(rid), (0, 0, 0), tbl_text(sid))))

    rid = 0x22
    if mutation != "rec_22_dropped":
        calls.append(("rec", (rid, handle_of(rid))))
    if mutation != "account_store_dropped":
        boxes[1] = handle_of(rid)
    if mutation != "kind_account_dropped":
        value = 0x11 if mutation == "kind_account_wrong" else ACCOUNT_KIND
        calls.append(("kind", (boxes[1], value)))
    if mutation != "cb_account_dropped":
        calls.append(("cb", (boxes[1], CALLBACK)))
    if mutation != "filter_account_dropped":
        which = FILTER_PASSWORD if mutation == "filter_account_wrong" else FILTER_ACCOUNT
        calls.append(("filter", (boxes[1], which)))

    rid = 0x23
    if mutation != "rec_23_dropped":
        calls.append(("rec", (rid, handle_of(rid))))
    if mutation != "password_store_dropped":
        boxes[2] = handle_of(rid)
    if mutation != "kind_password_dropped":
        value = 0xC if mutation == "kind_password_wrong" else PASSWORD_KIND
        calls.append(("kind", (boxes[2], value)))
    if mutation != "cb_password_dropped":
        calls.append(("cb", (boxes[2], CALLBACK)))
    if mutation != "filter_password_dropped":
        which = FILTER_ACCOUNT if mutation == "filter_password_wrong" else FILTER_PASSWORD
        calls.append(("filter", (boxes[2], which)))

    key = b"" if mutation == "reg_key_dropped" else KEY_TEXT
    value = tbl_text(0x1468) if mutation == "reg_value_wrong" else VALUE_TEXT
    size = 0x100 if mutation == "reg_size_wrong" else LOCAL_SIZE
    calls.append(("reg", (key, value, 0, size, reg)))
    stored = clip(reg_text, size)
    if reg != 0 or mutation == "reg_gate_dropped":
        if mutation != "narrow_dropped":
            calls.append(("narrow", (boxes[1], text_of(stored))))
        focused = boxes[1] if mutation == "focus_account_used" else boxes[2]
    else:
        focused = boxes[1]
    if mutation != "focus_dropped":
        calls.append(("focus", (boxes[1], focused)))
    if mutation != "link_first_dropped":
        calls.append(("link", (boxes[1], boxes[2])))
    if mutation != "link_second_dropped":
        pair = (boxes[1], boxes[2]) if mutation == "link_second_order" else (boxes[2], boxes[1])
        calls.append(("link", pair))

    for rid, name in ((0x24, "rec_24_dropped"), (0x25, "rec_25_dropped"),
                      (0x26, "rec_26_dropped")):
        if mutation != name:
            calls.append(("rec", (rid, handle_of(rid))))
    if mutation == "fourth_store_wrong":
        boxes[4] = handle_of(0x27)
    elif mutation != "fourth_store_dropped":
        boxes[4] = handle_of(0x26)
    if mutation != "rec_27_dropped":
        calls.append(("rec", (0x27, handle_of(0x27))))
    if mutation != "more_dropped":
        calls.append(("more", ()))

    show = extra != 0
    if mutation == "extra_gate_dropped":
        show = True
    elif mutation == "extra_gate_inverted":
        show = extra == 0
    if show:
        if mutation != "rec_28_dropped":
            calls.append(("rec", (0x28, handle_of(0x28))))
            sid = 0x2B61 if mutation == "text_2b62_wrong" else 0x2B62
            calls.append(("tbl", (sid, tbl_text(sid))))
            if mutation != "text_28_dropped":
                calls.append(("text", (handle_of(0x28), tbl_text(sid))))

    calls.append(("music", (music,)))
    play = True if mutation == "music_gate_dropped" else music != 0
    if play and mutation != "play_dropped":
        calls.append(("play", (2 if mutation == "play_arg_wrong" else 1,)))
    return finish(rig, calls, boxes, rig.entry_esp - SP_REG, rig.entry_esp - SP_EXTRA)


def finish(rig, calls, boxes, sp_reg, sp_extra):
    """The observables of the run the rig just made."""
    machine = rig.machine
    return {"calls": tuple(calls), "globals": tuple(boxes),
            "sp_reg": sp_reg, "sp_extra": sp_extra,
            "esp": FINAL_ESP,
            "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


class Rig:
    """The emulated game with a fake client object and the screen helpers
    answered from the case. The body runs as game.exe wrote it."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        self.calls = []
        self.method = 1
        self.flag = 1
        self.back = 1
        self.expand = 1
        self.reg = 1
        self.reg_text = b""
        self.extra = 0
        self.music = 1
        self.texts = {}
        self.entry_esp = 0
        self.sp_reg = None
        self.sp_extra = None
        self.iface = machine.alloc(0x200)
        machine.w32(CLIENT, self.iface)
        slot = emu.STUB + 16 * len(machine.slots)
        machine.slots[slot] = ("realm_method", self.on_method)
        machine.w32(self.iface + METHOD_OFF, slot)
        machine.hook(METHOD_GET, self.on_flag_get, 0)
        machine.hook(DISCONNECT, self.on_disc, 0)
        machine.hook(TITLE_BUILD, self.on_title, 0)
        machine.hook(CONNECT_BOX, self.on_connect, 0)
        machine.hook(TEAR_DOWN, self.on_tear, 0)
        machine.hook(ADD_RECORD, self.on_record, 0)
        machine.hook(STRING_TEXT, self.on_string, 0)
        machine.hook(SET_TEXT, self.on_text, 0)
        machine.hook(EXPANSION, self.on_expand, 0)
        machine.hook(ADD_LINE, self.on_line, 3)
        machine.hook(BOX_KIND, self.on_kind, 0)
        machine.hook(BOX_CALLBACK, self.on_callback, 0)
        machine.hook(BOX_FILTER, self.on_filter, 0)
        machine.hook(BOX_NARROW, self.on_narrow, 0)
        machine.hook(FOCUS_BOX, self.on_focus, 1)
        machine.hook(BOX_LINK, self.on_link, 0)
        machine.hook(SCREEN_MORE, self.on_more, 0)
        machine.hook(MUSIC_ON, self.on_music_on, 0)
        machine.hook(MUSIC_PLAY, self.on_music_play, 0)
        machine.hook(REG_GET, self.on_reg, 5)

    # ---- the hooked helpers -----------------------------------------
    def on_method(self, machine):
        if machine.r32(FLAG_WORD) != 1:
            raise AssertionError(f"FLAG_WORD is {machine.r32(FLAG_WORD):#x}, not 1 at the method call")
        self.entry_esp = machine.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("method", (self.method,)))
        return (self.method, 0)

    def on_flag_get(self, machine):
        self.calls.append(("flag", (self.flag,)))
        return self.flag

    def on_disc(self, machine):
        self.calls.append(("disc", ()))
        return 1

    def on_title(self, machine):
        self.calls.append(("title", ()))
        return 1

    def on_connect(self, machine):
        self.calls.append(("connect", (self.back,)))
        return self.back

    def on_tear(self, machine):
        boxes = (machine.r32(BOX_ACCOUNT), machine.r32(BOX_PASSWORD),
                 machine.r32(BOX_VERIFY), machine.r32(BOX_FOURTH))
        if any(boxes):
            raise AssertionError(f"the four boxes are not cleared at the tear-down call: {boxes}")
        self.calls.append(("tear", ()))
        return 1

    def on_record(self, machine):
        rid = machine.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("rec", (rid, handle_of(rid))))
        return handle_of(rid)

    def on_string(self, machine):
        sid = machine.mu.reg_read(UC_X86_REG_ECX)
        text = tbl_text(sid)
        buf = self.texts.get(sid)
        if buf is None:
            buf = self.machine.alloc(len(text) + 4)
            self.texts[sid] = buf
            self.machine.mu.mem_write(buf, text + b"\0")
        self.calls.append(("tbl", (sid, text)))
        return buf

    def on_text(self, machine):
        box = machine.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("text", (box, text_at(self.machine, machine.mu.reg_read(UC_X86_REG_EDX)))))
        return 1

    def on_expand(self, machine):
        self.calls.append(("expand", (self.expand,)))
        return self.expand

    def on_line(self, machine):
        box = machine.mu.reg_read(UC_X86_REG_ECX)
        words = tuple(machine.arg(index) for index in range(3))
        text = text_at(self.machine, machine.mu.reg_read(UC_X86_REG_EDX))
        self.calls.append(("line", (box, words, text)))
        return 1

    def on_kind(self, machine):
        self.calls.append(("kind", (machine.mu.reg_read(UC_X86_REG_ECX),
                                    machine.mu.reg_read(UC_X86_REG_EDX))))
        return 1

    def on_callback(self, machine):
        self.calls.append(("cb", (machine.mu.reg_read(UC_X86_REG_ECX),
                                  machine.mu.reg_read(UC_X86_REG_EDX))))
        return 1

    def on_filter(self, machine):
        self.calls.append(("filter", (machine.mu.reg_read(UC_X86_REG_ECX),
                                      machine.mu.reg_read(UC_X86_REG_EDX))))
        return 1

    def on_narrow(self, machine):
        box = machine.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("narrow", (box, text_at(self.machine, machine.mu.reg_read(UC_X86_REG_EDX)))))
        return 1

    def on_focus(self, machine):
        self.calls.append(("focus", (machine.mu.reg_read(UC_X86_REG_ECX), machine.arg(0))))
        return 1

    def on_link(self, machine):
        self.calls.append(("link", (machine.mu.reg_read(UC_X86_REG_ECX),
                                    machine.mu.reg_read(UC_X86_REG_EDX))))
        return 1

    def on_more(self, machine):
        self.sp_extra = machine.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("more", ()))
        return 1

    def on_music_on(self, machine):
        self.calls.append(("music", (self.music,)))
        return self.music

    def on_music_play(self, machine):
        self.calls.append(("play", (machine.mu.reg_read(UC_X86_REG_ECX),)))
        return 1

    def on_reg(self, machine):
        self.sp_reg = machine.mu.reg_read(UC_X86_REG_ESP)
        args = tuple(text_at(self.machine, machine.arg(index)) if index < 2
                     else machine.arg(index) for index in range(5))
        self.calls.append(("reg", (args[0], args[1], args[2], args[4], self.reg)))
        if self.reg:
            self.machine.mu.mem_write(args[3], clip(self.reg_text, args[4]))
        return self.reg

    # ---- one run ------------------------------------------------------
    def run(self, case):
        """One run of FUN_00435330 with the case installed."""
        self.install(case)
        self.machine.call(FUNC, limit=LIMIT)
        machine = self.machine
        return {"calls": tuple(self.calls),
                "globals": tuple(machine.r32(at) for at in GLOBALS),
                "sp_reg": self.sp_reg, "sp_extra": self.sp_extra,
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}

    def install(self, case):
        method, flag, back, expand, reg, reg_text, extra, music = case
        machine = self.machine
        machine.mu.mem_write(emu.STACK + emu.STACK_SIZE - 0x4000, b"\0" * 0x4000)
        self.calls = []
        self.method = method
        self.flag = flag
        self.back = back
        self.expand = expand
        self.reg = reg
        self.reg_text = bytes(reg_text)
        self.extra = extra
        self.music = music
        self.texts = {}
        self.sp_reg = None
        self.sp_extra = None
        for at in GLOBALS:
            machine.w32(at, JUNK)
        machine.w32(EXTRA_WORD, extra)


def case(method=1, flag=1, back=1, expand=1, reg=1, reg_text=b"Yannick",
         extra=0, music=1):
    return (method, flag, back, expand, reg, bytes(reg_text), extra, music)


def fixed_cases():
    """The method gate, the flag gate, the connecting box answer, the
    expansion branch, the registry read, the extra record and the playlist."""
    return [
        case(),
        case(method=0),                                     # the realm block
        case(method=0, back=0),                             # the early epilogue
        case(flag=0),                                       # the disconnect
        case(flag=0, back=0),
        case(method=0, expand=0, reg=0, extra=1, music=0),
        case(expand=0),                                     # record 0x1f
        case(expand=0, reg=0, extra=1, music=0),
        case(reg=0),                                        # no stored name
        case(reg_text=b""),
        case(reg_text=b"BattleTag#12345"),
        case(extra=1),                                      # record 0x28
        case(extra=2, music=0),
        case(method=2, flag=1, expand=0, reg=0, extra=1, music=0),
    ]


MUTATIONS = (
    "method_gate_dropped", "flag_word_dropped", "flag_gate_dropped",
    "disc_dropped",
    "title_dropped", "connect_gate_dropped", "clears_dropped",
    "tear_dropped", "rec_order_swap", "rec_15_dropped", "rec_16_dropped",
    "rec_1a_dropped", "text_1468_wrong", "text_1a_dropped",
    "rec_1b_dropped", "text_1469_wrong", "text_1b_dropped",
    "expand_gate_dropped", "rec_1f_dropped", "line_1f_id_wrong",
    "line_1454_wrong", "line_words_wrong", "line_1f_dropped",
    "rec_20_dropped", "line_1455_wrong", "line_20_dropped",
    "rec_22_dropped", "account_store_dropped", "kind_account_dropped",
    "kind_account_wrong", "cb_account_dropped", "filter_account_dropped",
    "filter_account_wrong", "rec_23_dropped", "password_store_dropped",
    "kind_password_dropped", "kind_password_wrong", "cb_password_dropped",
    "filter_password_dropped", "filter_password_wrong",
    "reg_key_dropped", "reg_value_wrong", "reg_size_wrong",
    "reg_gate_dropped", "narrow_dropped", "focus_account_used",
    "focus_dropped", "link_first_dropped", "link_second_dropped",
    "link_second_order", "rec_24_dropped", "rec_25_dropped",
    "rec_26_dropped", "fourth_store_dropped", "fourth_store_wrong",
    "rec_27_dropped", "more_dropped", "extra_gate_dropped",
    "extra_gate_inverted", "rec_28_dropped", "text_2b62_wrong",
    "text_28_dropped", "music_gate_dropped", "play_dropped",
    "play_arg_wrong",
)


def random_case(rng):
    """Random answers for the method, the flag, the box, the read and the
    two gates at the tail."""
    alphabet = b"ABCXYZ_.0123456789"

    def text(top):
        return bytes(rng.choice(alphabet) for _ in range(rng.randrange(0, top)))

    return case(
        method=rng.choice((0, 1, 1, 1, 2)),
        flag=rng.choice((0, 1, 1, 1)),
        back=rng.choice((0, 1, 1, 1)),
        expand=rng.choice((0, 0, 1, 1, 1)),
        reg=rng.choice((0, 0, 1, 1, 1)),
        reg_text=text(40),
        extra=rng.choice((0, 0, 0, 1, 2, 7)),
        music=rng.choice((0, 0, 1, 1, 1)),
    )


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key in ("calls", "globals"):
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"{key} {index}: got={left!r} want={right!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, spec in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation, rig)
        for key in KEYS:
            if want[key] is not None and got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()