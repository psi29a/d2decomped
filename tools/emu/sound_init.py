# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005140d0 (sound_init) on game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python sound_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005140d0

The reading (Disasm 0x5140d0 0x514530, 2026-12-14; XrefsTo 0x5140d0 on the same
date gives one caller, FUN_00514530, and docs/research/re/game-calls.tsv lists
its sixteen callees):

    005140d0  PUSH EBP
    005140d1  MOV EBP,ESP
    005140d3  SUB ESP,0x68
    005140d6  CMP dword ptr [0x0088176c],0x0
    005140dd  JZ 0x005140ec
    005140df  CMP dword ptr [0x00881784],0x0
    005140e6  JNZ 0x00514456                 the plain return

The entry gate is that pair: DAT_0088176c and DAT_00881784 both nonzero leave
at 0x514456 with no call and no write. Then DAT_0088177c nonzero runs the
internal-error block (FUN_00408090 with 0x53, FUN_00408a60 with the empty
string 0x6cc837, ADD ESP 0xc, then FUN_00681e09 with -1, the CRT exit thunk of
names.tsv) and never comes back.

The body is the DirectSound bring-up. InitializeCriticalSection takes the lock
at DAT_0088174c through the IAT word 0x6cc210, DAT_0088177c takes 1, and the
DSOUND thunk 0x6b1344 is DirectSoundCreate8 with the three stack words (0,
&DAT_00881768, 0). Every HRESULT below is tested signed (TEST with JGE or JL);
a negative one moves into ECX for FUN_00513ed0 (ds_error_tag) and the tag goes
into FUN_00410610 (log_printf) with the format naming the step, then
FUN_00514060 (shutdown_881764) and the return. The steps and their formats:
0x6de7d8 for the create; [vtable +0x18] with (object, hwnd, 2) and 0x6de7a0
for the cooperative level, where FUN_004f59a0 answers the window handle and
pops nothing, so the PUSH 0x2 of 0x514161 stays for that call; 0x6de758 for
[vtable +0x0c] with (object, format, &DAT_00881748, 0); 0x6de71c for
[vtable +0x10] with (object, &DAT_008816e0) after DAT_008816e0 takes 0x60; and
0x6de674 for [vtable +0x38] on the buffer with the eighteen byte format the
frame builds (word 1, word 2, dword 0x5622, dword 0x15888, word 4, word 0x10),
whose failure also releases the buffer through [vtable +0x08].

With DAT_0088176c nonzero and DAT_0088170c below 0x10 the count message
0x6de6b8 goes out and the shutdown runs. Then DAT_00881774 takes 0 and
DAT_00881770 picks the 3D block: FUN_00516720 fills the frame blob with the
value 1, a second [vtable +0x0c] writes DAT_00881744 from a 20 byte block
(0x14, 0x12, 0x400, 0, the blob), and three vtable calls follow -- [vtable +0]
with the record 0x6de3d0 into DAT_00881740, [vtable +0] with 0x6de410 into
DAT_008816d8, and [vtable +0x14] on that last object with (object, 0x6de460,
EBX, &word). The word must come back with its low two bits set (AND 3, CMP 3)
and FUN_00513bc0 (sound_3d_flag_set) must answer nonzero with the mode 2; then
DAT_00881774 takes 2. A step failing instead runs FUN_00513af0 and retries
once with the record 0x6de480 and the value 0 instead of EBX's 1, and the
retry stores mode 1. When the retry fails too, 0x6de634 ("Unsupported EAX or
EAX emulation") goes out and the shutdown runs.

The tail asks [vtable +0x0c] of the buffer for a 20 byte block, hands [+0x08]
of it to FUN_00515300 (buffer_zero, RET 0x4), calls [vtable +0x30] with
(object, 0, 0, 1), then FUN_00516510, FUN_00514780 with ECX DAT_008816dc,
FUN_00514b60 and FUN_00515ce0 with ECX 0xff, and stores EBX at DAT_00881764.

The house convention shows up in every vtable call: ECX takes the table
(MOV ECX,[object]) and the object is pushed as the first stack word, so the
stub pops the object plus the arguments. FUN_00514060's Release pair proves
it: its POP ESI and RET only balance when the callee removes that word.

The oracle plants one fake object per interface with its own table, hooks the
sixteen callees and the import, scripts every global and every HRESULT, and
compares the call sequence with its words, the frame blocks (frame addresses
read as offsets from EBP), the globals the run leaves and the EAX of the
return. --mutation-check plants one defect at a time in the model and requires
each to be caught on some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EIP,
                               UC_X86_REG_EDX, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5140D0
NAME = "sound_init"
LIMIT = 400_000

# ---- the globals ----------------------------------------------------------
G_ON = 0x881764         # EBX (1) at the end of the finished path
G_LOCK = 0x88174C       # the critical section InitializeCriticalSection takes
G_CAPS = 0x8816E0       # 0x60 before the GetCaps call, the caps land there
G_MIXER = 0x8816DC      # ECX of FUN_00514780
G_3DC = 0x8816D8        # the second QueryInterface writes it
G_BUF = 0x881748        # the first CreateSoundBuffer writes it
G_3DA = 0x881744        # the 3D CreateSoundBuffer writes it
G_3DB = 0x881740        # the first QueryInterface writes it
G_70C = 0x88170C        # the buffer count the DAT_0088176c arm compares with 0x10
G_76C = 0x88176C        # entry gate half, the format tag and the count gate
G_DS = 0x881768         # DirectSoundCreate8 writes it
G_HELD = 0x88177C       # the lock flag: read at the entry, set to 1 before the create
G_770 = 0x881770        # the 3D gate
G_MODE = 0x881774       # sound_3d_mode: 0, then 2 or 1
G_784 = 0x881784        # the other half of the entry gate

# ---- the callees ----------------------------------------------------------
ASSERT = 0x408090       # assert_caller_address, cdecl, the caller cleans
REPORT = 0x408A60       # the internal-error report, cdecl, the caller cleans
LOG = 0x410610          # log_printf, cdecl, the caller cleans
EXIT = 0x681E09         # the CRT exit thunk, one stack word
CRIT_INIT = 0x6CC210    # the IAT word of InitializeCriticalSection
DS_CREATE = 0x6B1344    # the DSOUND thunk, three stack words
HWND = 0x4F59A0         # window_handle_get: MOV EAX,[0x7c8cbc]; RET
TAG = 0x513ED0          # ds_error_tag
SHUTDOWN = 0x514060     # shutdown_881764
FILL = 0x516720         # sound_format_fill, fastcall
MODE_FLAG = 0x513BC0    # sound_3d_flag_set, thiscall
BUFFER_ZERO = 0x515300  # buffer_zero, RET 0x4
TIMER = 0x516510
MIXER = 0x514780
OPTIONS = 0x514B60      # sound_options_load
VOLUME = 0x515CE0
UNDO = 0x513AF0

# the log formats and how many words each site pushes for them
LOG_ARGS = {0x6CC837: 2, 0x6DE7D8: 2, 0x6DE7A0: 2, 0x6DE758: 2, 0x6DE71C: 2,
            0x6DE674: 2, 0x6DE6B8: 3, 0x6DE634: 1}

# what the hooked game functions answer, so the model can predict the EAX the
# return leaves; only the last call before a RET shows there
RET_ASSERT = 0x0051_40FC
RET_LOG = 0x21
RET_TAG = 0x6DE4E8
RET_SHUTDOWN = 0x22
RET_FILL = 0x23
RET_ZERO = 0x24
RET_TIMER = 0x25
RET_MIXER = 0x26
RET_OPTIONS = 0x27
RET_VOLUME = 0x28
RET_UNDO = 0x29
RET_CRIT = 0x2A
RET_RELEASE = 0x2B
RET_REPORT = 0x2C

# the values the rig writes into the globals before the call
SEED = {G_ON: 0x1A1A_1A1A, G_LOCK: 0x2B2B_2B2B, G_CAPS: 0x6F6F_6F6F,
        G_MIXER: 0x7070_7070, G_3DC: 0xB4B4_B4B4, G_BUF: 0x5E5E_5E5E,
        G_3DA: 0x9292_9292, G_3DB: 0xA3A3_A3A3, G_HELD: 0x3C3C_3C3C,
        G_MODE: 0x8181_8181, G_DS: 0x4D4D_4D4D}

# the records the 3D chain passes and the buffer count the message names
GUID_A = 0x6DE3D0
GUID_B = 0x6DE410
GUID_C = 0x6DE460
GUID_D = 0x6DE480
NEEDED = 0x10

DS_OK = 0
DSERR_UNSUPPORTED = 0x80004001
DSERR_NOINTERFACE = 0x80004002
DSERR_GENERIC = 0x80004005
DSERR_INVALIDPARAM = 0x80070057
DSERR_ALREADYINITIALIZED = 0x88780082


class Terminated(Exception):
    """FUN_00681e09 does not return."""


def signed(word):
    return word - 0x1_0000_0000 if word & 0x8000_0000 else word


def word16(value):
    return int(value).to_bytes(2, "little")


def dword(value):
    return int(value).to_bytes(4, "little")


def wave():
    """The eighteen bytes the frame builds at [ebp - 0x18] for SetFormat."""
    out = bytearray(18)
    out[0:2] = word16(1)
    out[2:4] = word16(2)
    out[4:8] = dword(0x5622)
    out[8:12] = dword(0x15888)
    out[12:14] = word16(4)
    out[14:16] = word16(0x10)
    return bytes(out)


# ---- the cases ------------------------------------------------------------

BASE = {"g76c": 0, "g784": 0, "g77c": 0, "g770": 0, "g70c": 0x20,
        "hwnd": 0x00A1_00B0, "retaddr": RET_ASSERT,
        "hr_create": DS_OK, "hr_coop": DS_OK, "hr_cbuf": DS_OK,
        "hr_caps": DS_OK, "hr_setfmt": DS_OK,
        "hr_cbuf3": DS_OK, "hr_qi1": DS_OK, "hr_qi2": DS_OK, "hr_set3": DS_OK,
        "hr_cbuf3r": DS_OK, "hr_qi1r": DS_OK, "hr_qi2r": DS_OK, "hr_set3r": DS_OK,
        "out3": 3, "out3r": 3, "flag_a": 1, "flag_r": 1,
        "caps_val": 0x100, "block_val": 0x200}


def case_of(**overrides):
    out = dict(BASE)
    out.update(overrides)
    return out


def fixed_cases():
    """One case per gate and per failed step, so --count 1 still exercises the
    whole function."""
    return [
        case_of(),                                              # plain success
        case_of(g76c=1),                                        # the headless format tag
        case_of(g76c=1, g770=1),                                # headless and 3D
        case_of(g76c=1, g784=1),                                # the entry gate: nothing
        case_of(g76c=1, g784=1, g77c=1),                        # the gate wins over the block
        case_of(g77c=1),                                        # the internal-error block
        case_of(g77c=1, g76c=1),                                # the block after the gate
        case_of(hr_create=DSERR_ALREADYINITIALIZED),
        case_of(hr_create=0xFFFF_FFFF),                         # signed negative, unsigned huge
        case_of(hr_create=1),                                   # a positive result is a success
        case_of(hr_coop=DSERR_UNSUPPORTED),
        case_of(hr_cbuf=DSERR_GENERIC),
        case_of(hr_caps=DSERR_NOINTERFACE),
        case_of(hr_setfmt=DSERR_INVALIDPARAM),
        case_of(g76c=1, g70c=0),                                # the count message
        case_of(g76c=1, g70c=NEEDED - 1),
        case_of(g76c=1, g70c=NEEDED),                           # the boundary passes
        case_of(g76c=1, g70c=0xFFFF_FFFF),                      # unsigned compare passes
        case_of(g770=1),                                        # 3D, mode 2
        case_of(g770=1, hr_cbuf3=DSERR_UNSUPPORTED),
        case_of(g770=1, hr_qi1=DSERR_NOINTERFACE),
        case_of(g770=1, hr_qi2=DSERR_GENERIC),
        case_of(g770=1, hr_set3=DSERR_INVALIDPARAM),
        case_of(g770=1, out3=1),                                # the low bits are not 3
        case_of(g770=1, out3=0),
        case_of(g770=1, flag_a=0),
        case_of(g770=1, hr_cbuf3=DSERR_UNSUPPORTED, hr_cbuf3r=DSERR_GENERIC),
        case_of(g770=1, hr_qi1=DSERR_NOINTERFACE, hr_qi2r=DSERR_GENERIC),
        case_of(g770=1, hr_set3=DSERR_INVALIDPARAM, out3r=2),
        case_of(g770=1, out3=1, flag_r=0),
        case_of(g770=3),                                        # 3D on a gate above 1
        case_of(g76c=1, g770=1, out3=0xFFFF_FFFF),
    ]


def random_case(rng):
    """Random gates, HRESULTs and out words: mostly successes with a failure
    somewhere."""
    bad = (DSERR_UNSUPPORTED, DSERR_GENERIC, DSERR_NOINTERFACE, DSERR_INVALIDPARAM,
           DSERR_ALREADYINITIALIZED, 0xFFFF_FFFF, 1, 0x0001_0000,
           rng.getrandbits(31))
    def pick():
        return rng.choice((DS_OK, DS_OK, DS_OK, rng.choice(bad)))
    return case_of(
        g76c=rng.choice((0, 0, 0, 1, rng.getrandbits(32))),
        g784=rng.choice((0, 0, 0, 1, rng.getrandbits(32))),
        g77c=rng.choice((0, 0, 0, 0, 0, 1, rng.getrandbits(32))),
        g770=rng.choice((0, 0, 0, 1, 2, 3, rng.getrandbits(32))),
        g70c=rng.choice((0, NEEDED - 1, NEEDED, NEEDED + 1, 0xFFFF_FFFF,
                         rng.getrandbits(32))),
        hwnd=rng.choice((0, 0x00A1_00B0, rng.getrandbits(32))),
        hr_create=pick(), hr_coop=pick(), hr_cbuf=pick(), hr_caps=pick(),
        hr_setfmt=pick(), hr_cbuf3=pick(), hr_qi1=pick(), hr_qi2=pick(),
        hr_set3=pick(), hr_cbuf3r=pick(), hr_qi1r=pick(), hr_qi2r=pick(),
        hr_set3r=pick(),
        out3=rng.choice((0, 1, 2, 3, 3, 4, 0xFFFF_FFFF, rng.getrandbits(32))),
        out3r=rng.choice((0, 1, 2, 3, 3, 4, rng.getrandbits(32))),
        flag_a=rng.choice((0, 1, 1, 2)), flag_r=rng.choice((0, 1, 1, 2)),
        caps_val=rng.getrandbits(32), block_val=rng.getrandbits(32),
    )


def cases(seed, count):
    fixed = fixed_cases()
    rng = random.Random(seed)
    return fixed + [random_case(rng) for _ in range(max(count - len(fixed), 0))]


# ---- the model ------------------------------------------------------------

MUTATIONS = (
    "early_gate_ignored",     # the DAT_00881784 half of the entry gate never fires
    "diag_skipped",           # the DAT_0088177c block does not run
    "crit_missing",           # InitializeCriticalSection is not called
    "lock_flag_not_set",      # DAT_0088177c keeps its old value
    "create_zero_treated_bad",  # a create result of 0 counts as a failure
    "coop_args_swapped",      # the cooperative level and the handle exchanged
    "caps_skipped",           # GetCaps is not called
    "caps_limit_not_stored",  # DAT_008816e0 keeps its old value at the call
    "count_check_skipped",    # the buffer count is not compared
    "count_check_signed",     # the buffer count compared signed
    "setfmt_align_wrong",     # nBlockAlign 2 instead of 4
    "format_tag_always_one",  # the headless format tag never used
    "three_d_gate_inverted",  # the 3D block runs when DAT_00881770 is 0
    "mode_not_cleared",       # DAT_00881774 keeps its old value
    "retry_guid_swapped",     # the retry pushes 0x6de460 instead of 0x6de480
    "retry_arg_one",          # the retry passes 1 where the first pass passes 0
    "mode_flag_value_one",    # sound_3d_flag_set asked with 1 on the first pass
    "unsupported_log_missing",  # the EAX message does not go out
    "shutdown_missing",       # shutdown_881764 not called on a failed step
    "tail_order_swapped",     # sound_options_load before FUN_00514780
    "on_flag_not_set",        # DAT_00881764 keeps its old value
    "mode_two_is_one",        # the first-pass 3D success stores 1
    "qi_guids_swapped",       # the two QueryInterface records exchanged
    "out_test_any",           # the out word accepted whatever it holds
    "release_missing",        # the buffer is not released after a failed SetFormat
)


def mut(flag, flags):
    return flag in flags


class Model:
    """The calls, the globals and the return EAX FUN_005140d0 makes."""

    def __init__(self, case, places, flags=frozenset()):
        self.c = case
        self.p = places
        self.f = flags
        self.trace = []
        self.eax = 0
        self.g = dict(SEED)
        self.g.update({G_76C: case["g76c"], G_784: case["g784"],
                       G_HELD: case["g77c"], G_770: case["g770"],
                       G_70C: case["g70c"]})
        self.done = False

    def add(self, entry, answer):
        self.trace.append(entry)
        self.eax = answer

    def log(self, fmt, args):
        self.add(("log", fmt, tuple(args)), RET_LOG)

    def tag(self, code):
        self.add(("tag", code), RET_TAG)

    def shutdown(self):
        if not mut("shutdown_missing", self.f):
            self.add(("shutdown",), RET_SHUTDOWN)

    def fail(self):
        self.done = True

    def run(self):
        c = self.c
        if c["g76c"] and not mut("early_gate_ignored", self.f):
            if c["g784"]:
                self.fail()                       # the plain return at 0x514456
                return
        if c["g77c"] and not mut("diag_skipped", self.f):
            self.add(("assert", 0x53), RET_ASSERT)
            self.add(("report", 0x6CC837, RET_ASSERT), RET_REPORT)
            self.add(("exit", 0xFFFF_FFFF), None)
            raise Terminated()
        if not mut("crit_missing", self.f):
            self.add(("crit", G_LOCK), RET_CRIT)
        self.g[G_HELD] = 0 if mut("lock_flag_not_set", self.f) else 1
        hr = c["hr_create"]
        self.add(("create", 0, G_DS, 0), hr)
        bad = (signed(hr) <= 0) if mut("create_zero_treated_bad", self.f) else signed(hr) < 0
        if bad:
            self.tag(hr)
            self.log(0x6DE7D8, (RET_TAG,))
            self.shutdown()
            self.fail()
            return
        self.g[G_DS] = self.p["ds"]
        self.coop()
        if signed(c["hr_coop"]) < 0:
            self.tag(c["hr_coop"])
            self.log(0x6DE7A0, (RET_TAG,))
            self.shutdown()
            self.fail()
            return
        self.buffer()
        if signed(c["hr_cbuf"]) < 0:
            self.tag(c["hr_cbuf"])
            self.log(0x6DE758, (RET_TAG,))
            self.shutdown()
            self.fail()
            return
        self.caps()
        if signed(c["hr_caps"]) < 0:
            self.tag(c["hr_caps"])
            self.log(0x6DE71C, (RET_TAG,))
            self.shutdown()
            self.fail()
            return
        if c["g76c"] and not mut("count_check_skipped", self.f):
            count = c["g70c"]
            if mut("count_check_signed", self.f):
                under = signed(count) < NEEDED
            else:
                under = count < NEEDED
            if under:
                self.log(0x6DE6B8, (count, NEEDED))
                self.shutdown()
                self.fail()
                return
        self.set_format()
        if signed(c["hr_setfmt"]) < 0:
            self.tag(c["hr_setfmt"])
            self.log(0x6DE674, (RET_TAG,))
            if not mut("release_missing", self.f):
                self.add(("release", self.p["buf"]), RET_RELEASE)
            self.shutdown()
            self.fail()
            return
        if not mut("mode_not_cleared", self.f):
            self.g[G_MODE] = 0          # the store at 0x5142f5, before the gate
        if not self.three_d():
            self.tail()
        self.fail()

    def coop(self):
        handle, level = self.c["hwnd"], 2
        if mut("coop_args_swapped", self.f):
            handle, level = level, handle
        self.add(("coop", self.p["ds"], handle, level), self.c["hr_coop"])

    def buffer(self):
        tag = 1 if self.c["g76c"] == 0 else 0x11
        if mut("format_tag_always_one", self.f):
            tag = 1
        block = (0x14, tag, 0, 0, 0)
        hr = self.c["hr_cbuf"]
        self.add(("cbuf", self.p["ds"], block, G_BUF, 0), hr)
        if signed(hr) >= 0:
            self.g[G_BUF] = self.p["buf"]

    def caps(self):
        if mut("caps_skipped", self.f):
            return
        if not mut("caps_limit_not_stored", self.f):
            self.g[G_CAPS] = 0x60
        self.add(("caps", self.p["ds"], G_CAPS, self.g[G_CAPS]), self.c["hr_caps"])
        self.g[G_CAPS] = self.c["caps_val"]

    def set_format(self):
        block = bytearray(wave())
        if mut("setfmt_align_wrong", self.f):
            block[12:14] = word16(2)
        self.add(("setfmt", self.p["buf"], bytes(block)), self.c["hr_setfmt"])

    def three_d(self):
        gate = self.c["g770"] != 0
        if mut("three_d_gate_inverted", self.f):
            gate = not gate
        if not gate:
            return False
        self.add(("fill", 1, ("ebp", -0x2C)), RET_FILL)
        self.add(("cbuf3", self.p["ds"], (0x14, 0x12, 0x400, 0, ("ebp", -0x2C)),
                  G_3DA, 0), self.c["hr_cbuf3"])
        if signed(self.c["hr_cbuf3"]) >= 0:
            self.g[G_3DA] = self.p["3da"]
            if self.chain(True):
                return False
        self.add(("undo",), RET_UNDO)
        if self.g[G_MODE]:
            return False
        self.add(("cbuf3", self.p["ds"], (0x14, 0x12, 0x400, 0, ("ebp", -0x2C)),
                  G_3DA, 0), self.c["hr_cbuf3r"])
        if signed(self.c["hr_cbuf3r"]) >= 0:
            self.g[G_3DA] = self.p["3da"]
            if self.chain(False):
                return False
        self.add(("undo",), RET_UNDO)
        if self.g[G_MODE]:
            return
        if not mut("unsupported_log_missing", self.f):
            self.log(0x6DE634, ())
        self.shutdown()
        return True

    def chain(self, first):
        """One 3D attempt: the two QueryInterface calls and the [vtable +0x14]
        call. True when the attempt stored the mode."""
        c = self.c
        if mut("qi_guids_swapped", self.f):
            guid_a, guid_b = GUID_B, GUID_A
        else:
            guid_a, guid_b = GUID_A, GUID_B
        hr_a = c["hr_qi1"] if first else c["hr_qi1r"]
        hr_b = c["hr_qi2"] if first else c["hr_qi2r"]
        hr_c = c["hr_set3"] if first else c["hr_set3r"]
        out = c["out3"] if first else c["out3r"]
        flag = c["flag_a"] if first else c["flag_r"]

        self.add(("qi", self.p["3da"], guid_a, G_3DB), hr_a)
        if signed(hr_a) < 0:
            return False
        self.g[G_3DB] = self.p["3db"]
        self.add(("qi", self.p["3db"], guid_b, G_3DC), hr_b)
        if signed(hr_b) < 0:
            return False
        self.g[G_3DC] = self.p["3dc"]
        if first:
            guid, value = GUID_C, 1
        else:
            guid, value = GUID_D, 0
        if mut("retry_guid_swapped", self.f) and not first:
            guid = GUID_C
        if mut("retry_arg_one", self.f) and not first:
            value = 1
        self.add(("set3d", self.p["3dc"], guid, value, ("ebp", -0x4)), hr_c)
        if signed(hr_c) < 0:
            return False
        if (out & 3) != 3 and not mut("out_test_any", self.f):
            return False
        mode = 2 if first else 1
        if mut("mode_two_is_one", self.f) and first:
            mode = 1
        asked = 1 if (mut("mode_flag_value_one", self.f) and first) else mode
        self.add(("mode_flag", asked), flag)
        if not flag:
            return False
        self.g[G_MODE] = mode
        return True

    def tail(self):
        self.add(("caps_block", self.p["buf"], (0x14, 0, 0, 0, 0)), RET_TIMER)
        self.add(("buffer_zero", self.p["buf"], 0, self.c["block_val"]), RET_ZERO)
        self.add(("slot30", self.p["buf"], 0, 0, 1), RET_TIMER)
        self.add(("timer",), RET_TIMER)
        if mut("tail_order_swapped", self.f):
            self.add(("options",), RET_OPTIONS)
            self.add(("mixer", self.g[G_MIXER]), RET_MIXER)
        else:
            self.add(("mixer", self.g[G_MIXER]), RET_MIXER)
            self.add(("options",), RET_OPTIONS)
        self.add(("volume", 0xFF), RET_VOLUME)
        if not mut("on_flag_not_set", self.f):
            self.g[G_ON] = 1


# ---- the rig --------------------------------------------------------------

# how many stack words each table slot takes: the object plus the arguments
VTABLE_STACK = {("cbuf", 0x0C): 4, ("caps", 0x10): 2, ("coop", 0x18): 3,
                ("release", 0x08): 1, ("caps_block", 0x0C): 2,
                ("slot30", 0x30): 4, ("setfmt", 0x38): 2,
                ("qi", 0x00): 3, ("qi", 0x04): 3, ("set3d", 0x14): 4}

# the globals compared after the call, in address order
ORDER = (G_3DC, G_CAPS, G_MIXER, G_BUF, G_3DA, G_3DB, G_LOCK, G_70C, G_ON,
         G_76C, G_DS, G_HELD, G_770, G_MODE, G_784)


class Rig:
    """The emulator, the fake objects and their tables, and the scripted
    answers the stubs hand out."""

    def __init__(self, machine):
        self.m = machine
        self.case = None
        self.trace = []
        self.counts = {}
        self.objects = {}
        self.places = {}
        for name, size in (("ds", 0x1C), ("buf", 0x3C), ("3da", 0x04),
                           ("3db", 0x04), ("3dc", 0x18)):
            table = machine.alloc(size)
            self.places[name] = machine.alloc(4)
            machine.w32(self.places[name], table)
            self.objects[name] = table
        for slot, name in ((0x0C, "cbuf"), (0x10, "caps"), (0x18, "coop")):
            machine.w32(self.objects["ds"] + slot, self.stub(name, slot))
        for slot, name in ((0x08, "release"), (0x0C, "caps_block"),
                           (0x30, "slot30"), (0x38, "setfmt")):
            machine.w32(self.objects["buf"] + slot, self.stub(name, slot))
        machine.w32(self.objects["3da"], self.stub("qi", 0x00))
        machine.w32(self.objects["3db"], self.stub("qi", 0x04))
        machine.w32(self.objects["3dc"] + 0x14, self.stub("set3d", 0x14))
        for address, handler, stack in (
                (ASSERT, self.assert_caller_address, 0),
                (REPORT, self.report, 0),
                (LOG, self.log_printf, 0),
                (EXIT, self.exit, 1),
                (DS_CREATE, self.ds_create, 3),
                (HWND, self.window_handle_get, 0),
                (TAG, self.ds_error_tag, 0),
                (SHUTDOWN, self.shutdown, 0),
                (FILL, self.fill, 0),
                (MODE_FLAG, self.mode_flag, 0),
                (BUFFER_ZERO, self.buffer_zero, 1),
                (TIMER, self.timer, 0),
                (MIXER, self.mixer, 0),
                (OPTIONS, self.options, 0),
                (VOLUME, self.volume, 0),
                (UNDO, self.undo, 0)):
            machine.hook(address, handler, stack)
        crit = machine.alloc(8)
        machine.hook(crit, self.crit_init, 1)
        machine.w32(CRIT_INIT, crit)

    def stub(self, name, slot):
        """One stub address for one table slot; it records the call and hands
        out the scripted result."""
        address = self.m.alloc(8)

        def handler(e):
            return self.vtable_call(name, e)

        self.m.hook(address, handler, VTABLE_STACK[(name, slot)])
        return address

    def bump(self, kind):
        self.counts[kind] = self.counts.get(kind, 0) + 1
        return self.counts[kind] - 1

    def attempt(self):
        """Which 3D attempt the run is on, counted by the CreateSoundBuffer
        calls that write DAT_00881744."""
        return self.counts.get("3da", 0) - 1

    def point(self, e, value):
        """A pointer word, frame addresses read as offsets from EBP."""
        if emu.STACK <= value < emu.STACK + emu.STACK_SIZE:
            return ("ebp", value - e.mu.reg_read(UC_X86_REG_EBP))
        return value

    def words(self, e, pointer, count):
        """count dwords at pointer, frame addresses read as offsets from EBP."""
        ebp = e.mu.reg_read(UC_X86_REG_EBP)
        out = []
        for i in range(count):
            value = e.r32(pointer + 4 * i)
            if emu.STACK <= value < emu.STACK + emu.STACK_SIZE:
                value = ("ebp", value - ebp)
            out.append(value)
        return tuple(out)

    def vtable_call(self, name, e):
        c = self.case
        obj = e.arg(0)
        if name == "cbuf":
            out = e.arg(2)
            block = self.words(e, e.arg(1), 5)
            if out == G_BUF:
                hr, record = c["hr_cbuf"], "cbuf"
            else:
                self.bump("3da")
                hr = c["hr_cbuf3"] if self.attempt() == 0 else c["hr_cbuf3r"]
                record = "cbuf3"
            self.trace.append((record, obj, block, out, e.arg(3)))
            if signed(hr) >= 0:
                e.w32(out, self.places["buf"] if out == G_BUF
                        else self.places["3da"])
            return hr
        if name == "caps":
            self.trace.append(("caps", obj, e.arg(1), e.r32(e.arg(1))))
            e.w32(e.arg(1), c["caps_val"])
            return c["hr_caps"]
        if name == "coop":
            self.trace.append(("coop", obj, e.arg(1), e.arg(2)))
            return c["hr_coop"]
        if name == "setfmt":
            self.trace.append(("setfmt", obj, bytes(e.read(e.arg(1), 18))))
            return c["hr_setfmt"]
        if name == "release":
            self.trace.append(("release", obj))
            return RET_RELEASE
        if name == "caps_block":
            self.trace.append(("caps_block", obj, self.words(e, e.arg(1), 5)))
            e.w32(e.arg(1) + 8, c["block_val"])
            return RET_TIMER
        if name == "slot30":
            self.trace.append(("slot30", obj, e.arg(1), e.arg(2), e.arg(3)))
            return RET_TIMER
        if name == "qi":
            which = "qi1" if obj == self.places["3da"] else "qi2"
            hr = c[f"hr_{which}"] if self.attempt() == 0 else c[f"hr_{which}r"]
            self.trace.append(("qi", obj, e.arg(1), e.arg(2)))
            if signed(hr) >= 0:
                e.w32(e.arg(2), self.places["3db"] if which == "qi1"
                        else self.places["3dc"])
            return hr
        if name == "set3d":
            out = c["out3"] if self.attempt() == 0 else c["out3r"]
            hr = c["hr_set3"] if self.attempt() == 0 else c["hr_set3r"]
            self.trace.append(("set3d", obj, e.arg(1), e.arg(2),
                               self.point(e, e.arg(3))))
            e.w32(e.arg(3), out)
            return hr
        raise SystemExit(f"rig: unknown table slot {name}")

    def assert_caller_address(self, e):
        self.trace.append(("assert", e.arg(0)))
        return self.case["retaddr"]

    def report(self, e):
        self.trace.append(("report", e.arg(0), e.arg(1)))
        return RET_REPORT

    def log_printf(self, e):
        fmt = e.arg(0)
        count = LOG_ARGS.get(fmt)
        if count is None:
            raise SystemExit(f"rig: log_printf with the format 0x{fmt:x} "
                             f"from 0x{e.r32(e.mu.reg_read(UC_X86_REG_ESP)):x}")
        self.trace.append(("log", fmt, tuple(e.arg(i) for i in range(1, count))))
        return RET_LOG

    def exit(self, e):
        self.trace.append(("exit", e.arg(0)))
        raise Terminated()

    def crit_init(self, e):
        self.trace.append(("crit", e.arg(0)))
        return RET_CRIT

    def ds_create(self, e):
        hr = self.case["hr_create"]
        self.trace.append(("create", e.arg(0), e.arg(1), e.arg(2)))
        if signed(hr) >= 0:
            e.w32(e.arg(1), self.places["ds"])
        return hr

    def window_handle_get(self, e):
        return self.case["hwnd"]

    def ds_error_tag(self, e):
        self.trace.append(("tag", e.mu.reg_read(UC_X86_REG_ECX)))
        return RET_TAG

    def shutdown(self, e):
        self.trace.append(("shutdown",))
        return RET_SHUTDOWN

    def fill(self, e):
        self.trace.append(("fill", e.mu.reg_read(UC_X86_REG_EDX),
                           self.point(e, e.mu.reg_read(UC_X86_REG_ECX))))
        return RET_FILL

    def mode_flag(self, e):
        self.trace.append(("mode_flag", e.mu.reg_read(UC_X86_REG_ECX)))
        return self.case["flag_a"] if self.attempt() == 0 else self.case["flag_r"]

    def buffer_zero(self, e):
        self.trace.append(("buffer_zero", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return RET_ZERO

    def timer(self, e):
        self.trace.append(("timer",))
        return RET_TIMER

    def mixer(self, e):
        self.trace.append(("mixer", e.mu.reg_read(UC_X86_REG_ECX)))
        return RET_MIXER

    def options(self, e):
        self.trace.append(("options",))
        return RET_OPTIONS

    def volume(self, e):
        self.trace.append(("volume", e.mu.reg_read(UC_X86_REG_ECX)))
        return RET_VOLUME

    def undo(self, e):
        self.trace.append(("undo",))
        return RET_UNDO

    def run(self, case):
        self.case = case
        self.trace = []
        self.counts = {}
        for address, value in SEED.items():
            self.m.w32(address, value)
        for address, value in ((G_76C, case["g76c"]), (G_784, case["g784"]),
                               (G_HELD, case["g77c"]), (G_770, case["g770"]),
                               (G_70C, case["g70c"])):
            self.m.w32(address, value)
        eax, stopped = 0, False
        try:
            eax = self.m.call(FUNC, limit=LIMIT)
        except Terminated:
            stopped = True
        eip = self.m.mu.reg_read(UC_X86_REG_EIP)
        if stopped:
            if eip == emu.RET_MAGIC:
                raise SystemExit("rig: the exit thunk returned")
        elif eip != emu.RET_MAGIC:
            raise SystemExit(f"rig: did not return (EIP 0x{eip:x})")
        return list(self.trace), tuple(self.m.r32(a) for a in ORDER), \
            (None if stopped else eax)


def difference(got, want):
    """The first thing the run and the model disagree about."""
    g_trace, g_globals, g_eax = got
    w_trace, w_globals, w_eax = want
    if g_trace != w_trace:
        for i, (g, w) in enumerate(zip(g_trace, w_trace)):
            if g != w:
                return f"call {i} differs: got {g!r}, want {w!r}"
        return (f"call count differs: got {len(g_trace)} "
                f"({[c[0] for c in g_trace]}), want {len(w_trace)} "
                f"({[c[0] for c in w_trace]})")
    if g_globals != w_globals:
        for name, g, w in zip(ORDER, g_globals, w_globals):
            if g != w:
                return f"0x{name:x}: got 0x{g:08x}, want 0x{w:08x}"
    if g_eax != w_eax:
        return f"eax: got {g_eax!r}, want {w_eax!r}"
    return None


def check(exe, seed, count, flags=frozenset()):
    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    for number, case in enumerate(cases(seed, count)):
        got = rig.run(case)
        model = Model(case, rig.places, flags)
        try:
            model.run()
        except Terminated:
            pass
        want = (model.trace,
                tuple(model.g[a] & 0xFFFF_FFFF for a in ORDER),
                model.eax)
        found = difference(got, want)
        if found:
            return f"case {number}: {found}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    found = check(exe, args.seed, args.count)
    if found:
        raise SystemExit(f"FAIL {found}")
    print(f"ok: {max(args.count, fixed)} cases of FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for flag in MUTATIONS:
            caught = check(exe, args.seed, args.count, frozenset((flag,)))
            if not caught:
                raise SystemExit(f"FAIL mutation {flag} not caught")
            print(f"caught FUN_{FUNC:08x}.{flag}: {caught[:140]}")


if __name__ == "__main__":
    main()