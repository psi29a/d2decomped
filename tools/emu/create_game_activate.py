# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's create-game panel handler FUN_004456d0 (ret 4, no frame arguments).

    cd tools/emu
    (ulimit -v 8000000; timeout 900 .venv/bin/python -u create_game_activate.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

The handler is the construction callback of the five edit boxes of the create-game
panel (the templates 0x70dbd0, 0x70dc00, 0x70dc30, 0x70dc60 and 0x70dc90 carry
0x4456d0 in their field +0x24) and of the create button itself (the template
0x70dcc0 carries it at +0x20). XrefsTo finds no caller, and a byte scan of the
image finds no call site and no pointer to it outside those six template fields
(measured 2026-12-14). It reads the panel, then
either sends a create-game request through the interface or writes the three panel
values back, and both then wait.

The reading, step by step:

1. `FUN_004f9710` on the create button `DAT_00798c28`: disabled returns 0 at once.
2. `FUN_004fdd90` (`editbox_text`) on the name box `DAT_00798c2c`: no text returns 1.
3. `FUN_00526f70` narrows that text into a 0xff buffer, at most 0xfe bytes. The
   scan measures the buffer, and an empty one returns 0.
4. `editbox_text` on the second box `DAT_00798c30` (EDI) and the third box
   `DAT_00798c34` (EBX), then `FUN_00449b30` (the connection check: the object
   `DAT_00798fb4` reads 16 bytes off its socket through `FUN_0040dee0`).
5. With the check nonzero the max-players box `DAT_00798c38` is read into
   `[EBP-0x8]`, the level-difference button `DAT_00798c40` asked with
   `FUN_00500960`, and its box `DAT_00798c3c` read only when the button is ticked.
   Both go through a 3-byte narrowing and `_atol` into the bytes `[EBP-0x13]` and
   `[EBP-0x12]` (a missing level difference stores 0xff). Nothing reads those
   three bytes again in this function; the calls they make are the observable part.
6. The name is narrowed into a 0x10 buffer, the second box into another 0x10 one
   and the third into a 0x20 one. `FUN_00411320` runs over the first two: the
   first letter of each word upper case, the rest lower case. The dword
   `[EBP-0x18]` is cleared, masked with 0xffff8fff and given `DAT_00798cd0 << 12`;
   nothing reads it again either. An empty 0x10 name buffer returns 0.
7. `FUN_00449b30` again. Nonzero takes the settings path: the max-players box is
   read once more, narrowed to 5 bytes and `_atol`d into `Diablo II\\MAX_PLAYER`,
   then `Diablo II\\DIFF_LEVEL` with the byte `DAT_00798cd0`, then the button is
   asked again and `Diablo II\\LVL_REST` takes the level-difference box narrowed
   the same way, or 666 when the button is unticked. Zero takes the request path.
8. The request path reads the frontend record `DAT_0077bbd8`: `+0x1ef` bit 2 sets
   bit 0x800 of `+0x209`, `+0x1ef` bit 5 sets bit 0x100000. One byte is built as
   `0x31 + DAT_00798cd0`, plus 3 when `+0x1ef` bit 2 is set, and the 0x20 buffer
   is copied after it with `FUN_004135d0`. The flags byte is `+0x210` (1 or 2)
   with bit 4 for `+0x1ef` bit 2 and bit 8 for `+0x1ef` bit 5. The interface slot
   `+0x34` is called with the name buffer and the second box buffer in ECX and
   EDX and those two on the stack.
9. Then a message box of the string 0x147b with no callback, the loop step
   `FUN_00443840` (the STARTADVEX3 reply) and `FUN_0043ea20`. The interface slot
   `+0x8c` is called with the out slot `[EBP-0x8]`; a zero leaves a second box of
   the string 0x1412 and returns 1 without closing the panel.
10. The tail runs `FUN_0040df60` and `FUN_0043fe40` over the name buffer and the
    path, then `FUN_00449b30` a third time. Nonzero clears `DAT_00798cc4`, shows
    the 0x147b box with the callback 0x443870, registers the loop step 0x443880
    and clears the tick, cancels with `FUN_0043f850` when `DAT_00798cc4` came
    back set, and then `FUN_00443220` and, when `FUN_00449e40` says a queue is
    up, `FUN_004453b0` (the create queue). Zero shows the 0x147b box with no
    callback. Both close the panel with `FUN_00443220`. The function returns 1.

## The oracle

The rig answers the control calls (enabled, text, ticked), the connection check,
the settings write, `operator new`, the message box, the loop step, the tick, the
path, the panel, the close, the queue flag, the queue and the cancel; the two
interface slots are synthetic stubs behind a fake vtable at `DAT_0077b09c`. The
narrowings, the capitaliser and the bounded copy run as game.exe's own code, and
`_atol` (0x681ebb) is answered by a model of its digits. No MPQ data is needed:
the CRT startup is left out. Each call is logged in order and compared with a
model of the steps above;
the record's raised bits and `DAT_00798cc4` are read back from memory.

The mutants below each bend one claim of that model; each one has to show up as
a mismatch on some case.
"""
# gaps-runs: 004456d0
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x4456D0

CONTROL_ENABLED = 0x4F9710
EDITBOX_TEXT = 0x4FDD90
BUTTON_TICKED = 0x500960
CONNECTION = 0x449B30
ATOL = 0x681EBB            # the CRT number parse the panel text goes through
SETTINGS_WRITE = 0x4150E0
OPERATOR_NEW = 0x524A30
MESSAGE_BOX = 0x4401C0
LOOP_STEP = 0x4FA590
TICK_CLEAR = 0x43EA20
MODULE_PATH = 0x40DF60
PANEL_TEXT = 0x43FE40
PANEL_CLOSE = 0x443220
QUEUE_FLAG = 0x449E40
QUEUE_SHOW = 0x4453B0
WAIT_CANCEL = 0x43F850

# the panel's controls and the two state bytes
GLOB_CREATE_BTN = 0x798C28
GLOB_NAME_BOX = 0x798C2C
GLOB_BOX_B = 0x798C30
GLOB_BOX_C = 0x798C34
GLOB_BOX_MAX = 0x798C38
GLOB_BOX_LEVEL = 0x798C3C
GLOB_LEVEL_BTN = 0x798C40
GLOB_DIFF = 0x798CD0
GLOB_WAIT = 0x798CC4
GLOB_RECORD = 0x77BBD8
GLOB_INTERFACE = 0x77B09C

REC_FLAGS = 0x1EF          # word: bit 2 hardcore, bit 5 expansion
REC_EXTRA = 0x209          # dword the request path raises bits in
REC_MODE = 0x210           # byte: 1 or 2

RECORD_SIZE = 0x300
VTABLE_SIZE = 0xC0
VT_CREATE = 0x34
VT_REPLY = 0x8C

BOX_SIZE = 0x147B
ERROR_SIZE = 0x1412
NO_LEVEL = 666
STEP_REPLY = 0x443840
STEP_QUEUE = 0x443880
BOX_CANCEL_CB = 0x443870
PATH_TEXT = b"C:\\Diablo II\\Game.exe"

NAME_LIMIT = 0x10
BOX_B_LIMIT = 0x10
BOX_C_LIMIT = 0x20
FULL_LIMIT = 0xFF
SETTINGS_LIMIT = 5
SPACE = 0x20

CALL_LIMIT = 400000


class CaseFailure(Exception):
    """A claim of the model that game.exe does not follow."""


def ecx(e):
    """The incoming ECX: the panel control or the first argument."""
    return e.mu.reg_read(UC_X86_REG_ECX)


def edx(e):
    """The incoming EDX."""
    return e.mu.reg_read(UC_X86_REG_EDX)


def wide(text):
    """A control's text as game.exe stores it: UTF-16LE, zero terminated."""
    return text.encode("utf-16-le") + b"\0\0"


def narrow(text, count):
    """FUN_00526F70: the low byte of at most count-1 words, then a zero."""
    out = []
    for ch in text:
        if len(out) >= count - 1:
            break
        out.append(ord(ch) & 0xFF)
    return bytes(out)


def capitalise(data):
    """FUN_00411320 in place: the first letter of each word upper, the rest lower."""
    out = bytearray(data)
    pending = True
    for i in range(len(out)):
        ch = out[i]
        if ch == SPACE:
            pending = True
            continue
        if pending:
            out[i] = ch - 0x20 if 0x61 <= ch <= 0x7A else ch
        else:
            out[i] = ch + 0x20 if 0x41 <= ch <= 0x5A else ch
        pending = False
    return bytes(out)


def as_text(data):
    """Narrow bytes as the log's text, the way cstr reads them back."""
    return data.decode("latin-1")


def atoi(text):
    """What FUN_00681EBB (_atol) answers for the narrow text the panel holds."""
    value = 0
    for ch in text:
        if not 0x30 <= ch <= 0x39:
            break
        value = value * 10 + (ch - 0x30)
    return value


def prefix_char(cfg):
    """The one byte in front of the third box's text: 0x31 + the difficulty byte."""
    value = 0x31 + cfg.diff
    if cfg.rec_flags & 4:
        value += 3
    return value & 0xFF


def request_flags(cfg):
    """The flags byte of the create request."""
    flags = 1 if cfg.rec_mode == 1 else (2 if cfg.rec_mode == 2 else 0)
    if cfg.rec_flags & 4:
        flags |= 4
    if cfg.rec_flags & 0x20:
        flags |= 8
    return flags


def extra_bits(cfg, claim=None):
    """The bits the request path raises in the record's +0x209."""
    bits = 0
    if cfg.rec_flags & 4 and claim != "hardcore_bit_dropped":
        bits |= 0x800
    if cfg.rec_flags & 0x20 and claim != "expansion_bit_dropped":
        bits |= 0x100000
    return bits


class Case:
    """One panel state."""

    def __init__(self, **fields):
        self.name = fields.get("name", "warrior")
        self.box_b = fields.get("box_b", "secret")
        self.box_c = fields.get("box_c", "lobby")
        self.max_players = fields.get("max_players", "4")
        self.level = fields.get("level", "3")
        self.enabled = fields.get("enabled", True)
        self.ticked = fields.get("ticked", True)
        self.connection = fields.get("connection", 1)
        self.diff = fields.get("diff", 1)
        self.rec_flags = fields.get("rec_flags", 0)
        self.rec_mode = fields.get("rec_mode", 1)
        self.rec_extra = fields.get("rec_extra", 0)
        self.reply = fields.get("reply", 1)
        self.wait_flag = fields.get("wait_flag", False)
        self.queue = fields.get("queue", 0)


def model(cfg, claim=None):
    """The log and the return value the steps above predict."""
    log = []

    def note(kind, *payload):
        log.append((kind,) + payload)

    note("enabled", GLOB_CREATE_BTN)
    if not cfg.enabled:
        if claim != "enabled_gate_dropped":
            return 0, log
    note("text", GLOB_NAME_BOX)
    if cfg.name is None:
        if claim != "null_name_as_empty":
            return 1, log
        name_box = ""
    else:
        name_box = cfg.name

    full = narrow(name_box, FULL_LIMIT)
    if claim == "short_name_dropped":
        pass
    elif len(full) < (2 if claim == "short_name_two" else 1):
        return 0, log

    if claim != "box_reads_skipped":
        note("text", GLOB_BOX_B)
        note("text", GLOB_BOX_C)
    note("connection")

    max_text = cfg.max_players
    if cfg.connection:
        note("text", GLOB_BOX_MAX)
        note("ticked", GLOB_LEVEL_BTN)
        if cfg.ticked or claim == "level_read_when_unticked":
            note("text", GLOB_BOX_LEVEL)

    name = capitalise(narrow(name_box, NAME_LIMIT))
    box_b = capitalise(narrow(cfg.box_b, BOX_B_LIMIT))
    box_c = narrow(cfg.box_c, BOX_C_LIMIT)
    if claim == "name_capitalise_dropped":
        name = narrow(name_box, NAME_LIMIT)
    if claim == "box_b_capitalise_dropped":
        box_b = narrow(cfg.box_b, BOX_B_LIMIT)
    if len(name) < 1 and claim != "second_length_dropped":
        return 0, log

    note("connection")
    on = cfg.connection
    if claim == "branch_swapped":
        on = not on

    if not on:
        char = prefix_char(cfg)
        if claim == "prefix_hardcore_dropped":
            char -= 3 if cfg.rec_flags & 4 else 0
        if claim == "prefix_diff_dropped":
            char -= cfg.diff
        desc = bytes([char]) + (box_c if claim != "desc_text_dropped" else b"")
        flags = request_flags(cfg)
        if claim == "flags_mode_dropped":
            flags = 0
        if claim == "flags_bits_dropped":
            flags &= 3
        note("create", as_text(name), as_text(box_b), as_text(desc), flags)
        note("new", BOX_SIZE)
        note("box", BOX_SIZE, 0)
        note("step", STEP_REPLY)
        note("tick")
        note("reply", cfg.reply)
        if cfg.reply == 0 or claim == "reply_ignored":
            note("new", ERROR_SIZE)
            note("box", ERROR_SIZE, 0)
            return 1, log
    else:
        note("text", GLOB_BOX_MAX)
        note("setting", "MAX_PLAYER", atoi(narrow(max_text, SETTINGS_LIMIT)))
        note("setting", "DIFF_LEVEL", cfg.diff)
        note("ticked", GLOB_LEVEL_BTN)
        level = NO_LEVEL
        if cfg.ticked or claim == "level_read_when_unticked":
            note("text", GLOB_BOX_LEVEL)
            level = atoi(narrow(cfg.level, SETTINGS_LIMIT))
        if claim == "lvl_rest_default_bent" and not cfg.ticked:
            level = 0
        note("setting", "LVL_REST", level)

    note("path")
    note("panel", as_text(name))
    note("connection")
    if on:
        note("new", BOX_SIZE)
        note("box", BOX_SIZE, BOX_CANCEL_CB)
        note("step", STEP_QUEUE)
        note("tick")
        if cfg.wait_flag and claim != "cancel_dropped":
            note("cancel")
    else:
        note("new", BOX_SIZE)
        note("box", BOX_SIZE, 0)
    note("close")
    if on:
        note("queue_get")
        if cfg.queue or claim == "queue_gate_bent":
            note("queue")
    return 1, log


class Rig:
    """The machine plus the values the handler reads and the calls it makes."""

    def __init__(self, machine):
        self.m = machine
        self.log = []
        self.sizes = {}
        self.controls = {}
        self.by_block = {}
        self.case = None
        self.record_block = 0
        self.install()

    # -- slots ----------------------------------------------------------
    def hook(self, addr, handler, nstack):
        self.m.hook(addr, handler, nstack)

    def slot(self, name, handler):
        addr = emu.STUB + 16 * (len(self.m.slots) + 1)
        self.m.slots[addr] = (name, handler)
        return addr

    def key_of(self, block):
        """The panel global a control block came from, so the log names the panel."""
        return self.by_block.get(block, block)

    def control(self, key, text, flag):
        block = self.m.alloc(16)
        self.m.w32(block, self.m.put(wide(text)) if text is not None else 0)
        self.m.w32(block + 4, 1 if flag else 0)
        self.controls[key] = block
        self.by_block[block] = key
        self.m.w32(key, block)
        return block

    def install(self):
        rig = self
        m = self.m

        def enabled(e):
            block = ecx(e)
            rig.log.append(("enabled", rig.key_of(block)))
            return e.r32(block + 4)

        def text(e):
            block = ecx(e)
            rig.log.append(("text", rig.key_of(block)))
            return e.r32(block)

        def ticked(e):
            block = ecx(e)
            rig.log.append(("ticked", rig.key_of(block)))
            return e.r32(block + 4)

        def connection(e):
            rig.log.append(("connection",))
            return rig.case.connection

        def atol(e):
            data = e.cstr(e.arg(0)).encode("latin-1")
            return atoi(data)

        def setting(e):
            rig.log.append(("setting", e.cstr(e.arg(1)), e.arg(3)))
            return 1

        def new(e):
            size = ecx(e)
            block = m.alloc(size)
            rig.sizes[block] = size
            rig.log.append(("new", size))
            return block

        def box(e):
            block = ecx(e)
            callback = edx(e)
            rig.log.append(("box", rig.sizes.get(block, 0), callback))
            if callback and rig.case.wait_flag:
                m.w32(GLOB_WAIT, 1)
            return 1

        def step(e):
            rig.log.append(("step", e.arg(0)))
            return 1

        def tick(e):
            rig.log.append(("tick",))
            return 0

        def path(e):
            rig.log.append(("path",))
            return m.put(PATH_TEXT + b"\0")

        def panel(e):
            rig.log.append(("panel", e.cstr(ecx(e))))
            return 1

        def close(e):
            rig.log.append(("close",))
            return 1

        def queue_get(e):
            rig.log.append(("queue_get",))
            return rig.case.queue

        def queue(e):
            rig.log.append(("queue",))
            return 1

        def cancel(e):
            rig.log.append(("cancel",))
            return 1

        def create(e):
            rig.log.append(("create", e.cstr(ecx(e)), e.cstr(edx(e)),
                            e.cstr(e.arg(0)), e.arg(1) & 0xFF))
            return 0, 2

        def reply(e):
            rig.log.append(("reply", rig.case.reply))
            m.w32(ecx(e), rig.case.reply)
            return 0, 0

        self.hook(CONTROL_ENABLED, enabled, 0)
        self.hook(EDITBOX_TEXT, text, 0)
        self.hook(BUTTON_TICKED, ticked, 0)
        self.hook(CONNECTION, connection, 0)
        self.hook(ATOL, atol, 0)
        self.hook(SETTINGS_WRITE, setting, 4)
        self.hook(OPERATOR_NEW, new, 0)
        self.hook(MESSAGE_BOX, box, 0)
        self.hook(LOOP_STEP, step, 1)
        self.hook(TICK_CLEAR, tick, 0)
        self.hook(MODULE_PATH, path, 0)
        self.hook(PANEL_TEXT, panel, 0)
        self.hook(PANEL_CLOSE, close, 0)
        self.hook(QUEUE_FLAG, queue_get, 0)
        self.hook(QUEUE_SHOW, queue, 0)
        self.hook(WAIT_CANCEL, cancel, 0)

        vtable = m.alloc(VTABLE_SIZE)
        m.w32(vtable + VT_CREATE, self.slot("create_api", create))
        m.w32(vtable + VT_REPLY, self.slot("reply_api", reply))
        m.w32(GLOB_INTERFACE, vtable)

    def prepare(self, case):
        """Fresh controls, record and state bytes for one case."""
        self.case = case
        self.log = []
        self.sizes = {}
        self.controls = {}
        self.by_block = {}
        self.control(GLOB_CREATE_BTN, "", case.enabled)
        self.control(GLOB_NAME_BOX, case.name, True)
        self.control(GLOB_BOX_B, case.box_b, True)
        self.control(GLOB_BOX_C, case.box_c, True)
        self.control(GLOB_BOX_MAX, case.max_players, True)
        self.control(GLOB_BOX_LEVEL, case.level, True)
        self.control(GLOB_LEVEL_BTN, "", case.ticked)
        self.m.mu.mem_write(GLOB_DIFF, bytes([case.diff & 0xFF]))
        self.m.w32(GLOB_WAIT, 0)
        block = self.m.alloc(RECORD_SIZE)
        self.m.w32(block + REC_EXTRA, case.rec_extra)
        self.m.mu.mem_write(block + REC_FLAGS,
                            bytes([case.rec_flags & 0xFF, (case.rec_flags >> 8) & 0xFF]))
        self.m.mu.mem_write(block + REC_MODE, bytes([case.rec_mode & 0xFF]))
        self.m.w32(GLOB_RECORD, block)
        self.record_block = block


def describe(case):
    return (f"name={case.name!r} box_b={case.box_b!r} box_c={case.box_c!r} "
            f"max={case.max_players!r} level={case.level!r} enabled={case.enabled} "
            f"ticked={case.ticked} conn={case.connection} diff={case.diff} "
            f"rec_flags={case.rec_flags:#x} rec_mode={case.rec_mode} "
            f"rec_extra={case.rec_extra:#x} reply={case.reply} "
            f"wait={case.wait_flag} queue={case.queue}")


def verify(machine, rig, case, claim=None):
    rig.prepare(case)
    got = machine.call(FUNC, 0, ecx=0, edx=0, limit=CALL_LIMIT)
    want_ret, want = model(case, claim)
    if got != want_ret:
        raise CaseFailure(f"return {got}, want {want_ret} ({describe(case)})")
    on = case.connection if claim != "branch_swapped" else not case.connection
    extra = extra_bits(case, claim) if not on else 0
    if machine.r32(rig.record_block + REC_EXTRA) != (case.rec_extra | extra):
        raise CaseFailure(f"record +0x209 {machine.r32(rig.record_block + REC_EXTRA):#x}, "
                          f"want {(case.rec_extra | extra):#x}")
    shown = any(entry[0] == "box" and entry[2] for entry in want)
    wait_want = 1 if (shown and case.wait_flag) else 0
    if machine.r32(GLOB_WAIT) != wait_want:
        raise CaseFailure(f"DAT_00798cc4 {machine.r32(GLOB_WAIT)}, want {wait_want}")
    if len(rig.log) != len(want):
        raise CaseFailure(f"{len(rig.log)} calls, want {len(want)}: {rig.log}")
    for i, (g, w) in enumerate(zip(rig.log, want)):
        if g != w:
            raise CaseFailure(f"call {i}: {g}, want {w} ({describe(case)})")


FIXED = (
    Case(name="warrior", box_b="secret", box_c="lobby", max_players="4", level="3"),
    Case(name="ab", box_b="", box_c="", max_players="1", level="0", ticked=False),
    Case(name="x", enabled=False),
    Case(name=None),
    Case(name="a"),
    Case(name="  ab  ", box_b=" ps ", max_players="08", level="07"),
    Case(name="magenta armor", box_b="A b c", box_c="LongLobbyNameHere"),
    Case(connection=0, name="local", box_b="pw", box_c="hall", max_players="8", level="12"),
    Case(connection=0, reply=0, name="local", rec_flags=0x24, rec_mode=2),
    Case(connection=0, name="local", rec_flags=4, rec_extra=0x100),
    Case(connection=0, name="local", rec_flags=0x20, rec_extra=0x80000),
    Case(connection=0, name="local", rec_flags=0x24, rec_extra=0, rec_mode=0),
    Case(connection=0, name="lo", box_c="", box_b=""),
    Case(connection=1, wait_flag=True, queue=1),
    Case(connection=1, wait_flag=True, queue=0),
    Case(connection=1, ticked=False, level="zz"),
    Case(connection=1, max_players="", level=""),
    Case(connection=1, diff=2, rec_flags=4, rec_mode=2),
    Case(connection=0, diff=2, rec_flags=4, rec_mode=1, name="second"),
)

NAMES = ("warrior", "ab", "a", "  cd ", "magenta", "x y z", "QwRt", "0123456789abcdef",
         "necromancer of blood")
BOXES = ("", "pw", "secret", "A b", "lobby name", "0123456789abcdefghij")
NUMBERS = ("", "0", "1", "4", "8", "12", "zz", "07")


def build(machine, seed, rng=None):
    rng = rng or random.Random(seed)
    return Case(
        name=rng.choice(NAMES),
        box_b=rng.choice(BOXES),
        box_c=rng.choice(BOXES),
        max_players=rng.choice(NUMBERS),
        level=rng.choice(NUMBERS),
        enabled=rng.random() < 0.8,
        ticked=rng.random() < 0.5,
        connection=rng.choice([0, 1]),
        diff=rng.choice([1, 2]),
        rec_flags=rng.choice([0, 4, 0x20, 0x24, 0x80]),
        rec_mode=rng.choice([0, 1, 2, 3]),
        rec_extra=rng.choice([0, 0x100, 0x80000, 0x80800]),
        reply=rng.choice([0, 1]),
        wait_flag=rng.random() < 0.3,
        queue=rng.choice([0, 1]),
    )


CLAIMS = (
    "enabled_gate_dropped",
    "null_name_as_empty",
    "short_name_dropped",
    "short_name_two",
    "box_reads_skipped",
    "level_read_when_unticked",
    "name_capitalise_dropped",
    "box_b_capitalise_dropped",
    "second_length_dropped",
    "branch_swapped",
    "hardcore_bit_dropped",
    "expansion_bit_dropped",
    "prefix_hardcore_dropped",
    "prefix_diff_dropped",
    "desc_text_dropped",
    "flags_mode_dropped",
    "flags_bits_dropped",
    "reply_ignored",
    "lvl_rest_default_bent",
    "cancel_dropped",
    "queue_gate_bent",
)


def main():
    parser = argparse.ArgumentParser(description="the create-game panel handler")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if not digest.startswith("631066c1"):
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    for case in FIXED:
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
    made = len(FIXED)
    rng = random.Random(args.seed)
    while made < args.count:
        case = build(machine, args.seed + made, rng)
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_004456d0 create_game_activate")

    if args.mutation_check:
        probes = random.Random(args.seed + 7777)
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 80:
                case = FIXED[probe] if probe < len(FIXED) \
                    else build(machine, args.seed + 9000 + probe, probes)
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004456d0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()