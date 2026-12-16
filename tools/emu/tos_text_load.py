# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00433810 (tos_text_load) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python tos_text_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00433810

FUN_00433810 (`0x433810..0x433bcb`, 956 bytes, no arguments, `RET`, EAX the
answer) loads one per-language text file and lays its lines out over UI text
boxes. The name is built in three pieces from the statics `tos-unicode_`
(0x6d48e8) and `.txt` (0x6d48e0) around the folder code that `FUN_00525260`
writes, so it reads `tos-unicode_<code>.txt`.

1. `DAT_0077932c` is cleared, `FUN_0042f800` runs (the screen reset) and the
   name is assembled in the buffer at `[EBP-0x94]`: a bounded copy of the
   prefix, then two appends (`FUN_004135d0` and `FUN_00413800`, three dwords
   each, size 0x80). The name length comes from an inline scan.
2. The interface struct at `DAT_0077abf0` gets its member at +0x50 called with
   (name, length) and `FUN_004fa590` registers the completion callback
   0x430400. A `DAT_0077932c` set by then sends the function to
   `FUN_0042f3f0` and 0.
3. The member at +0x68 answers; a zero answer means the name is not on its
   way, so string id 0x14e3 is looked up through `FUN_00524a30` (a wide-string
   pointer) and handed to `FUN_00433380` with the proc 0x4336c0; the function
   answers 0.
4. Otherwise `FUN_0042f3f0` and `FUN_00430390` run, records 0x4d and 0x4e are
   registered and the file is opened through `FUN_00406960` (CreateFileA,
   access 0x80000000, five further dwords 0, 0, 3, 0x8000000, 0). A -1 answer
   takes the same dialog path.
5. `GetFileSize` (IAT 0x6cc2f0, stdcall: the handle in EDI as the first dword,
   EBX = 0 as the high word) answers, a block comes from `FUN_0040b380` (tag
   `.\\Src\\MainMenus.cpp`, line 0xc4d), `FUN_004069b0` reads into it (handle,
   buffer, count, the byte-count out-pointer and 0, `ret 0xc`), the handle is
   closed through `FUN_004069a0` and the name is deleted through `FUN_00406990`
   (DeleteFileA), so the load consumes the file.
6. With the size equal to the bytes read and above 2, the first word picks the
   layout: 0xfeff leaves the body as UTF-16LE at +2 with `(size-2) >> 1`
   words, 0xfffe byteswaps those words through `FUN_0042e5d0`, and anything
   else copies the bytes to words through `FUN_00526f20` into a block of
   `2*size+1` bytes (line 0xc6b) and frees the first block (line 0xc6d). A
   size mismatch or a size of 2 or less leaves the count at 0.
7. The lines are cut at CR, LF and the end of the text: CR and LF write one
   space and end the line, TAB writes a space and is consumed, and the rest of
   the words are copied. After each word the line width goes through `FUN_00501820`
   and above 0x21c the line is trimmed instead: `FUN_00526d30` walks the source
   words down from the copy length while the word at that offset is not a
   character of its own, the copy is cut there, a trailing space is cleared and
   the scan resumes at the cut.
8. A line whose words are a single space value is dropped, the rest go to the
   record 0x4e box through `FUN_004fc9b0` with three zero dwords.
9. The text block is freed (line 0xcb4), the box is finished through
   `FUN_004fba30`, records 0x4f, 0x50 and 0x51 are registered, string id 0x143c
   is looked up through `FUN_00524a30` and its wide-string pointer goes to the
   record 0x51 box, records 0x52 and 0x53 follow and EAX is
   1.

## The oracle

The fixed list covers the three name layouts, the cancel and not-ready exits, an
open failure, a short read, a two-byte file, CRLF, tabs, a blank line, a long
line that shreds, a long line that trims, a line of spaces only, a width that sits
on the limit, a trim that stops on a space and a one-word file. Random cases
draw the text, the size against the bytes read, the width weight and the trim
predicate, and a third of them carry a UTF-16 BOM. The helpers named above are
hooks; `FUN_00526800`, `FUN_00526f20` and `FUN_0042e5d0` run as stock code.
Blocks come back zeroed, which is what the tail of `FUN_00526f20` and the
trim's source walk both read past the text.

`--mutation-check` flips one expectation per defect: `cancel_check_dropped`,
`ready_gate_bent`, `open_fail_dialog_missing`, `release_skipped`,
`name_suffix_dropped`, `name_order_swapped`, `short_read_ignored`,
`bom_le_dropped`, `bom_be_swap_dropped`, `bom_strip_dropped`,
`narrow_tail_cleared`, `tab_kept`, `line_break_ignored`, `width_limit_bent`,
`trailing_space_kept`, `space_line_emitted`, `resume_index_dropped`,
`final_block_wrong_box`, `folder_count_bent`, `record_order_swapped`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x433810
UI_INIT = 0x42F800             # the screen reset before the name is built
FOLDER_CODE = 0x525260         # writes the language folder code
STR_COPY = 0x4135D0            # (dst, src, size)
STR_APPEND = 0x413800          # (dst, src, size), appends at the terminator
REGISTER_CB = 0x4FA590         # the completion callback holder
RELEASE_RECORDS = 0x42F3F0     # tears the live record list down
MENU_INIT = 0x430390
REGISTER_RECORD = 0x42F430     # register_record(N), the id in ECX
FILE_OPEN = 0x406960           # CreateFileA wrapper, ret 0x14
FILE_READ = 0x4069B0           # ReadFile wrapper, ret 0xc
CLOSE_HANDLE = 0x4069A0
DELETE_FILE = 0x406990         # DeleteFileA wrapper
MEM_ALLOC = 0x40B380           # (size, tag, line, flags), ret 8
MEM_FREE = 0x40B3C0            # (ptr, tag, line, flags), ret 8
MEMSET = 0x681EF0
TEXT_BY_ID = 0x524A30          # FUN_00524a30, string lookup by id (id in ECX)
MEASURE = 0x501820             # the line width in pixels
CHAR_TEST = 0x526D30           # (source words, index)
BOX_ADD = 0x4FC9B0             # D2WinTextBox append, three zero dwords
BOX_DONE = 0x4FBA30
DIALOG = 0x433380              # (block, proc, flag)
IAT_FILE_SIZE = 0x6CC2F0

G_FLAG = 0x77932C
G_IFACE = 0x77ABF0
IFACE_OPEN = 0x50
IFACE_READY = 0x68
NAME_PREFIX = b"tos-unicode_"
NAME_SUFFIX = b".txt"
NAME_SIZE = 0x80
FOLDER_WORDS = 2
DIALOG_SIZE = 0x14E3
DIALOG_PROC = 0x4336C0
BLOCK_SIZE = 0x143C
CB_FUNC = 0x430400
TAG_FILE = 0x6D41C0            # ".\Src\MainMenus.cpp"
LINE_READ = 0xC4D
LINE_WIDE = 0xC6B
LINE_FREE_OLD = 0xC6D
LINE_FREE = 0xCB4
OPEN_ACCESS = 0x80000000
OPEN_ARGS = (0, 0, 3, 0x8000000, 0)
WIDTH_LIMIT = 0x21C
LINE_WORDS = 200               # the line buffer holds 0x190 bytes
SPACE = 0x20
RECORD_IDS = (0x4D, 0x4E, 0x4F, 0x50, 0x51, 0x52, 0x53)
BOM_LE = b"\xff\xfe"              # a UTF-16LE file starts with this word
BOM_BE = b"\xfe\xff"              # a UTF-16BE file starts with this word
CALL_LIMIT = 400000
LOOP_CAP = 20000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _words(machine, ptr, cap):
    out = []
    for i in range(cap):
        w = machine.r16(_u32(ptr + 2 * i))
        if w == 0:
            break
        out.append(w)
    return out


def narrow_words(data, count):
    """What FUN_00526f20 leaves in the destination for `data` and `count`.

    The bytes run to the first zero or to the count, then a zero word lands at
    the stop. The file buffer carries zeroed slack, so the byte the converter
    reads past the count is zero."""
    stop = 0
    while stop < count and stop < len(data) and data[stop]:
        stop += 1
    words = list(data[:stop]) + [0]
    words += [0] * max(0, count - len(words))
    return words[:count]


def body_words(data, count):
    """The UTF-16 body of a BOM file, zero filled to `count` words."""
    body = data[2:]
    words = [int.from_bytes(body[2 * i:2 * i + 2], "little") for i in range(len(body) // 2)]
    return words[:count] + [0] * max(0, count - len(words))


def read_bytes(cfg):
    """What ReadFile puts in the buffer: the file is `nread` bytes long and the
    read asks for `size`."""
    return cfg["text"][:min(cfg["size"], cfg["nread"], len(cfg["text"]))]


def layout(cfg):
    """The (kind, words, count) the file bytes turn into."""
    data = read_bytes(cfg)
    size = cfg["size"]
    if len(data) != size or size <= 2:
        return None, [], 0
    head = data[0] | (data[1] << 8)
    if head == 0xFEFF:
        return "le", body_words(data, (size - 2) >> 1), (size - 2) >> 1
    if head == 0xFFFE:
        swapped = [((w >> 8) | ((w & 0xFF) << 8))
                   for w in body_words(data, (size - 2) >> 1)]
        return "be", swapped, (size - 2) >> 1
    return "narrow", narrow_words(data, size), size


def run_lines(cfg, words, count, out, claim=None):
    """The line cut and the boxes it fills."""
    weight = cfg["weight"]
    breaks = set(cfg["breaks"])
    adds = []
    index = 0

    def wide_len(line):
        n = 0
        for w in line:
            if w == 0:
                break
            n += 1
        return n

    def measure(line):
        out["measure"] += 1
        return weight * wide_len(line)

    def char_ok(at):
        out["char_test"] += 1
        return (words[at] if 0 <= at < len(words) else 0) in breaks

    def flush(line):
        n = wide_len(line)
        keep = any(line[k] != SPACE for k in range(n)) if n > 0 else False
        if claim == "space_line_emitted":
            keep = n > 0
        if keep:
            adds.append((0x4E, tuple(line[:n]), (0, 0, 0)))

    if count <= 0:
        return adds
    for _ in range(LOOP_CAP):
        out["memset"] += 1
        line = [0] * (LINE_WORDS + 2)
        start = index
        filled = 0
        long_line = False
        while index < count:
            ch = words[index] if index < len(words) else 0
            if ch in (0x0D, 0x0A):
                if claim == "line_break_ignored":
                    line[filled] = ch
                    filled += 1
                else:
                    line[filled] = SPACE
                    filled = LINE_WORDS
                index += 1
            elif ch == 0x09:
                line[filled] = ch if claim == "tab_kept" else SPACE
                index += 1
                filled += 1
            else:
                line[filled] = ch
                filled += 1
                index += 1
            width = measure(line)
            limit = WIDTH_LIMIT - 1 if claim == "width_limit_bent" else WIDTH_LIMIT
            if width > limit:
                long_line = True
                break
            if filled >= LINE_WORDS:
                break
        if long_line:
            length = wide_len(line)
            if length > 1:
                while True:
                    if char_ok(start + length):
                        break
                    length -= 1
                    if length <= 1:
                        break
            line[length] = 0
            if length == 0:
                flush(line)
                index = start
            else:
                if claim != "trailing_space_kept" and line[length - 1] == SPACE:
                    line[length - 1] = 0
                flush(line)
                index = start if claim == "resume_index_dropped" else start + length
        else:
            flush(line)
        if not (index < count):
            break
    else:
        raise CaseFailure("the line walk did not finish")
    return adds


def model(cfg, ctx, claim=None):
    """What stock code leaves behind, with `claim` bent into a defect."""
    out = {"eax": 1, "flag": 0, "ui_init": 1, "copy": [], "append": [], "iface": [],
           "cb": [], "release": 0, "menu_init": 0, "records": [], "open": [],
           "size": [], "read": [], "close": [], "delete": [], "alloc": [],
           "free": [], "memset": 0, "measure": 0, "char_test": 0, "add": [],
           "done": [], "dialog": [], "new": [], "folder": [(FOLDER_WORDS,)]}
    path = NAME_PREFIX + cfg["folder"] + NAME_SUFFIX
    out["path"] = path
    if claim == "name_suffix_dropped":
        path = NAME_PREFIX + cfg["folder"]
    if claim == "name_order_swapped":
        path = cfg["folder"] + NAME_PREFIX + NAME_SUFFIX
        out["copy"] = [(cfg["folder"], NAME_SIZE)]
        out["append"] = [(NAME_PREFIX, NAME_SIZE), (NAME_SUFFIX, NAME_SIZE)]
    else:
        out["copy"] = [(NAME_PREFIX, NAME_SIZE)]
        out["append"] = [(cfg["folder"], NAME_SIZE), (NAME_SUFFIX, NAME_SIZE)]
        if claim == "name_suffix_dropped":
            out["append"] = [(cfg["folder"], NAME_SIZE)]
    out["iface"] = [("open", len(path))]
    out["cb"] = [CB_FUNC]
    if cfg["cancel"] and claim != "cancel_check_dropped":
        out["flag"] = 1
        out["release"] = 1
        out["eax"] = 0
        return out
    out["iface"].append(("ready", 0))
    if not cfg["ready"] and claim != "ready_gate_bent":
        out["new"] = [DIALOG_SIZE]
        out["dialog"] = [(DIALOG_PROC, 1)]
        out["eax"] = 0
        return out
    out["release"] = 0 if claim == "release_skipped" else 1
    out["menu_init"] = 1
    out["records"] = [0x4E, 0x4D] if claim == "record_order_swapped" else [0x4D, 0x4E]
    out["open"] = [(OPEN_ACCESS, OPEN_ARGS)]
    if not cfg["open_ok"] and claim != "open_fail_dialog_missing":
        out["new"] = [DIALOG_SIZE]
        out["dialog"] = [(DIALOG_PROC, 1)]
        out["eax"] = 0
        return out
    out["size"] = [(ctx["handle"], 0)]
    out["alloc"] = [(cfg["size"], LINE_READ)]
    data = read_bytes(cfg)
    out["read"] = [len(data)]
    out["close"] = [ctx["handle"]]
    out["delete"] = [path]
    kind, words, count = layout(cfg)
    if claim == "short_read_ignored" and kind is None:
        kind, words, count = "narrow", narrow_words(data, cfg["size"]), cfg["size"]
    if kind == "narrow":
        out["alloc"].append((2 * cfg["size"] + 1, LINE_WIDE))
        out["free"].append((LINE_FREE_OLD, 0))
        if claim == "narrow_tail_cleared" and words and len(data) >= count:
            words = list(words)
            words[-1] = 0
    if claim == "bom_le_dropped" and kind == "le":
        kind, words, count = "narrow", narrow_words(data, cfg["size"]), cfg["size"]
        out["alloc"].append((2 * cfg["size"] + 1, LINE_WIDE))
        out["free"].append((LINE_FREE_OLD, 0))
    if claim == "bom_be_swap_dropped" and kind == "be":
        count = (cfg["size"] - 2) >> 1
        words = body_words(data, count)
    if claim == "bom_strip_dropped" and kind in ("le", "be"):
        count = cfg["size"] >> 1
        words = ([0xFEFF] + list(words))[:count]
        words += [0] * max(0, count - len(words))
    out["add"] = run_lines(cfg, words, count, out, claim=claim)
    out["free"].append((LINE_FREE, 0))
    out["done"] = [(0x4E, 0)]
    out["records"] += [0x4F, 0x50, 0x51]
    out["new"] += [BLOCK_SIZE]
    box = 0x4E if claim == "final_block_wrong_box" else 0x51
    out["add"].append((box, (), (0, 0, 0)))
    out["records"] += [0x52, 0x53]
    return out


def build(machine, seed, **overrides):
    cfg = {"name": "", "folder": b"ENG", "cancel": False,
           "open_ok": True, "ready": 1, "text": b"first line\r\nsecond line\r\n",
           "nread": None, "size": None, "weight": 12, "breaks": (SPACE,)}
    cfg.update(overrides)
    if cfg["nread"] is None:
        cfg["nread"] = len(cfg["text"])
    if cfg["size"] is None:
        cfg["size"] = len(cfg["text"])
    return cfg


class Rig:
    def __init__(self, machine):
        self.m = machine
        self.log = {}
        self.pool = {}
        self.ids = {}
        self.handle = 0
        self.path_ptr = 0
        self.clear()

    def clear(self):
        self.log = {"ui_init": [], "folder": [], "copy": [], "append": [],
                    "iface": [], "cb": [], "release": [], "menu_init": [],
                    "records": [], "open": [], "size": [], "read": [],
                    "close": [], "delete": [], "alloc": [], "free": [],
                    "memset": [], "measure": [], "char_test": [], "add": [],
                    "done": [], "dialog": [], "new": []}

    def slot(self, name, handler):
        addr = emu.STUB + 16 * (len(self.m.slots) + 1)
        self.m.slots[addr] = (name, handler)
        return addr

    def install(self):
        m = self.m

        def ui_init(e):
            self.log["ui_init"].append(1)
            return 0

        def folder_code(e):
            dst, count = _u32(e.arg(0)), _u32(e.arg(1))
            self.log["folder"].append((count,))
            m.mu.mem_write(dst, self.folder + b"\0")
            return 0

        def string_call(kind):
            def call(e):
                dst, src, size = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
                data = bytes(m.read(src, size)).split(b"\0")[0]
                if kind == "copy":
                    self.log["copy"].append((dst, data, size))
                    m.mu.mem_write(dst, data + b"\0" * max(0, size - len(data) - 1))
                else:
                    end = 0
                    while m.read(dst + end, 1) != b"\0":
                        end += 1
                    piece = data[:max(0, size - end - 1)] + b"\0"
                    m.mu.mem_write(dst + end, piece)
                    self.log["append"].append((dst, data, size))
                return 0
            return call

        def register_cb(e):
            self.log["cb"].append(_u32(e.arg(0)))
            return 0

        def iface_open(e):
            self.log["iface"].append(("open", _u32(m.mu.reg_read(UC_X86_REG_EDX))))
            if self.cancel:
                m.w32(G_FLAG, 1)
            return (0, 0)

        def iface_ready(e):
            self.log["iface"].append(("ready", 0))
            return (self.ready, 0)

        def counter(key):
            def call(e):
                self.log[key].append(1)
                return 0
            return call

        def register_record(e):
            rid = _u32(m.mu.reg_read(UC_X86_REG_ECX))
            self.log["records"].append(rid)
            return self.pool[rid]

        def file_open(e):
            ptr = _u32(m.mu.reg_read(UC_X86_REG_ECX))
            access = _u32(m.mu.reg_read(UC_X86_REG_EDX))
            args = tuple(_u32(e.arg(i)) for i in range(5))
            self.log["open"].append((ptr, access, args))
            self.path_ptr = ptr
            return self.handle if self.open_ok else _u32(-1)

        def file_size(e):
            self.log["size"].append((_u32(e.arg(0)), _u32(e.arg(1))))
            return (self.size, 2)

        def file_read(e):
            count, out = _u32(e.arg(0)), _u32(e.arg(1))
            buf = _u32(m.mu.reg_read(UC_X86_REG_EDX))
            data = self.text[:min(count, self.nread, len(self.text))]
            m.mu.mem_write(buf, data)
            m.w32(out, len(data))
            self.log["read"].append((_u32(m.mu.reg_read(UC_X86_REG_ECX)), buf, count,
                                     out, len(data)))
            return 1

        def close_handle(e):
            self.log["close"].append(_u32(m.mu.reg_read(UC_X86_REG_ECX)))
            return 1

        def delete_file(e):
            ptr = _u32(m.mu.reg_read(UC_X86_REG_ECX))
            self.log["delete"].append((ptr, bytes(m.read(ptr, NAME_SIZE)).split(b"\0")[0]))
            return 1

        def mem_alloc(e):
            size = _u32(m.mu.reg_read(UC_X86_REG_ECX))
            block = m.alloc(size + 0x40)
            self.log["alloc"].append((block, size, _u32(m.mu.reg_read(UC_X86_REG_EDX)),
                                      _u32(e.arg(0)), _u32(e.arg(1))))
            return block

        def mem_free(e):
            self.log["free"].append((_u32(m.mu.reg_read(UC_X86_REG_ECX)),
                                     _u32(m.mu.reg_read(UC_X86_REG_EDX)),
                                     _u32(e.arg(0)), _u32(e.arg(1))))
            return 0

        def memset(e):
            dst, value, count = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
            m.mu.mem_write(dst, bytes(count))
            self.log["memset"].append((dst, value, count))
            return dst

        def text_by_id(e):
            string_id = _u32(m.mu.reg_read(UC_X86_REG_ECX))
            self.log["new"].append(string_id)
            return m.alloc(0x40)

        def measure(e):
            n = len(_words(m, _u32(m.mu.reg_read(UC_X86_REG_ECX)), LINE_WORDS + 2))
            self.log["measure"].append(n)
            return self.weight * n

        def char_test(e):
            ptr = _u32(m.mu.reg_read(UC_X86_REG_ECX))
            at = _u32(m.mu.reg_read(UC_X86_REG_EDX))
            ch = m.r16(_u32(ptr + 2 * at))
            self.log["char_test"].append((ptr, at, ch))
            return 1 if ch in self.breaks else 0

        def box_add(e):
            box = _u32(m.mu.reg_read(UC_X86_REG_ECX))
            text = _u32(m.mu.reg_read(UC_X86_REG_EDX))
            self.log["add"].append((self.ids.get(box, box),
                                    tuple(_words(m, text, LINE_WORDS + 2)),
                                    (_u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2)))))
            return 0

        def box_done(e):
            box = _u32(m.mu.reg_read(UC_X86_REG_ECX))
            self.log["done"].append((self.ids.get(box, box),
                                     _u32(m.mu.reg_read(UC_X86_REG_EDX))))
            return 0

        def dialog(e):
            self.log["dialog"].append((_u32(m.mu.reg_read(UC_X86_REG_EDX)), _u32(e.arg(0))))
            return 0

        m.hook(UI_INIT, ui_init, 0)
        m.hook(FOLDER_CODE, folder_code, 2)
        m.hook(STR_COPY, string_call("copy"), 3)
        m.hook(STR_APPEND, string_call("append"), 3)
        m.hook(REGISTER_CB, register_cb, 1)
        m.hook(RELEASE_RECORDS, counter("release"), 0)
        m.hook(MENU_INIT, counter("menu_init"), 0)
        m.hook(REGISTER_RECORD, register_record, 0)
        m.hook(FILE_OPEN, file_open, 5)
        m.hook(FILE_READ, file_read, 3)
        m.hook(CLOSE_HANDLE, close_handle, 0)
        m.hook(DELETE_FILE, delete_file, 0)
        m.hook(MEM_ALLOC, mem_alloc, 2)
        m.hook(MEM_FREE, mem_free, 2)
        m.hook(MEMSET, memset, 0)
        m.hook(TEXT_BY_ID, text_by_id, 0)
        m.hook(MEASURE, measure, 0)
        m.hook(CHAR_TEST, char_test, 0)
        m.hook(BOX_ADD, box_add, 3)
        m.hook(BOX_DONE, box_done, 0)
        m.hook(DIALOG, dialog, 1)
        m.slots[m.r32(IAT_FILE_SIZE)] = ("GetFileSize", file_size)

        self.iface = m.alloc(0x80)
        m.w32(self.iface + IFACE_OPEN, self.slot("iface_open", iface_open))
        m.w32(self.iface + IFACE_READY, self.slot("iface_ready", iface_ready))
        m.w32(G_IFACE, self.iface)
        self.handle = m.alloc(0x20)
        for rid in RECORD_IDS:
            self.pool[rid] = m.alloc(0x40)
        self.ids = {block: rid for rid, block in self.pool.items()}


def setup(machine, rig, cfg):
    machine.w32(G_FLAG, 0xBEEF)
    rig.folder = cfg["folder"]
    rig.cancel = cfg["cancel"]
    rig.ready = _u32(cfg["ready"])
    rig.open_ok = cfg["open_ok"]
    rig.text = cfg["text"]
    rig.nread = _u32(cfg["nread"])
    rig.size = _u32(cfg["size"])
    rig.weight = cfg["weight"]
    rig.breaks = set(cfg["breaks"])
    rig.path_ptr = 0
    rig.clear()
    return {"handle": rig.handle}


def verify(machine, rig, cfg, claim=None):
    ctx = setup(machine, rig, cfg)
    want = model(cfg, ctx, claim=claim)
    rig.clear()
    eax = _u32(machine.call(FUNC, limit=CALL_LIMIT))
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"target did not return: eip=0x{machine.mu.reg_read(UC_X86_REG_EIP):08x}")

    def require(label, got, expected):
        if got != expected:
            raise CaseFailure(f"{label}: got {got!r} want {expected!r}")

    require("return value", eax, want["eax"])
    require("cancel flag", machine.r32(G_FLAG), want["flag"])
    require("screen reset", len(rig.log["ui_init"]), want["ui_init"])
    require("folder code width", rig.log["folder"], want["folder"]
            if claim != "folder_count_bent" else [(FOLDER_WORDS + 1,)])
    require("name pieces", [(d, s) for (_p, d, s) in rig.log["copy"]], want["copy"])
    require("name appends", [(d, s) for (_p, d, s) in rig.log["append"]], want["append"])
    require("interface calls", rig.log["iface"], want["iface"])
    require("callback", rig.log["cb"], want["cb"])
    require("record release", len(rig.log["release"]), want["release"])
    require("menu init", len(rig.log["menu_init"]), want["menu_init"])
    require("records", rig.log["records"], want["records"])
    require("file opens", [(a, t) for (_p, a, t) in rig.log["open"]], want["open"])
    require("file sizes", rig.log["size"], want["size"])
    require("reads", [n for (_h, _b, _c, _o, n) in rig.log["read"]], want["read"])
    require("handle closes", rig.log["close"], want["close"])
    require("name deletes", [p for (_p, p) in rig.log["delete"]], want["delete"])
    require("allocations", [(s, l) for (_b, s, _t, l, _f) in rig.log["alloc"]], want["alloc"])
    blocks = [b for (b, _s, _t, _l, _f) in rig.log["alloc"]]
    free_lines = [l for (l, _n) in want["free"]]
    expected_frees = list(zip(blocks, free_lines, strict=True))
    require("frees", [(p, l) for (p, _t, l, _f) in rig.log["free"]], expected_frees)
    require("line clears", len(rig.log["memset"]), want["memset"])
    require("width queries", len(rig.log["measure"]), want["measure"])
    require("trim probes", len(rig.log["char_test"]), want["char_test"])
    require("box appends", rig.log["add"], want["add"])
    require("box finish", rig.log["done"], want["done"])
    require("dialog blocks", rig.log["dialog"], want["dialog"])
    require("string lookups", rig.log["new"], want["new"])
    if rig.path_ptr:
        head = machine.r16(rig.path_ptr)
        first = want["path"][0] | (want["path"][1] << 8) if len(want["path"]) >= 2 else 0
        require("name buffer first word", head, first)


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case {cfg['name']} failed: {err}") from None


FIXED = (
    ("plain", {}),
    ("unicode_le", {"text": BOM_LE + "café naïve\r\n".encode("utf-16-le"),
                    "folder": b"eng"}),
    ("unicode_be", {"text": BOM_BE + "hello world\r\nsecond\r\n".encode("utf-16-be")}),
    ("unicode_le_tabs", {"text": BOM_LE + "a\tb\r\nc d\r\n".encode("utf-16-le")}),
    ("cancelled", {"cancel": True}),
    ("not_ready", {"ready": 0}),
    ("open_fail", {"open_ok": False}),
    ("short_read", {"nread": 6}),
    ("two_bytes", {"text": b"ab"}),
    ("empty", {"text": b""}),
    ("crlf", {"text": b"a\r\n\r\nb\r\n"}),
    ("tabs", {"text": b"a\tb\tc\nd\te\r\n"}),
    ("long_line", {"text": b"x" * 60 + b"\r\nshort\r\n"}),
    ("long_trim", {"text": b"ab " * 16 + b"\r\ntail\r\n"}),
    ("all_spaces", {"text": b"    \r\nkept\r\n     "}),
    ("nul_inside", {"text": b"ab\x00cd\r\nef\r\n"}),
    ("width_edge", {"text": b"w" * 45 + b"\r\nshort\r\n"}),
    ("trim_space", {"text": b"a" * 45 + b"  \r\nrest\r\n"}),
    ("one_word", {"text": b"z"}),
)


def random_cfg(machine, rng, name):
    """A case whose knobs are drawn at random."""
    alphabet = b"ab cd\tef\n\rgh"
    length = rng.randrange(0, 0xE0)
    text = bytes(rng.choice(alphabet) for _ in range(length))
    if rng.randrange(5) == 0 and len(text) >= 2:
        mark = rng.randrange(len(text) - 1)
        text = text[:mark] + b"\x00" + text[mark + 1:]
    wide = rng.choice((0, 1, 2))
    if wide and length:
        text = (BOM_LE if wide == 1 else BOM_BE) \
            + text.decode("ascii").encode("utf-16-le" if wide == 1 else "utf-16-be")
    cfg = build(machine, rng.randrange(1 << 30), name=name)
    cfg["text"] = text
    cfg["folder"] = bytes(rng.choice(b"abcdefgh") for _ in range(rng.choice((2, 3))))
    cfg["weight"] = rng.choice((1, 6, 12, 40))
    cfg["breaks"] = rng.choice(((SPACE,), (SPACE, 0x09), (SPACE, 0x2E), ()))
    cfg["cancel"] = rng.randrange(6) == 0
    cfg["ready"] = 0 if rng.randrange(6) == 0 else 1
    cfg["open_ok"] = rng.randrange(8) != 0
    if text and rng.randrange(3) == 0:
        cfg["size"] = rng.randrange(1, len(text) + 8)
        cfg["nread"] = rng.randrange(0, len(text) + 1)
    return cfg


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, over in FIXED:
        run_case(machine, rig, build(machine, 9_000_401 + made * 101, name=name, **over))
        made += 1

    rng = random.Random(args.seed)
    while made < args.count:
        run_case(machine, rig, random_cfg(machine, rng, f"random {made}"))
        made += 1
    print(f"ok: {made} cases for FUN_00433810 tos_text_load")

    if args.mutation_check:
        probes = random.Random(args.seed + 7777)
        claims = ("cancel_check_dropped", "ready_gate_bent", "open_fail_dialog_missing",
                  "release_skipped", "name_suffix_dropped", "name_order_swapped",
                  "short_read_ignored", "bom_le_dropped", "bom_be_swap_dropped",
                  "bom_strip_dropped", "narrow_tail_cleared", "tab_kept",
                  "line_break_ignored", "width_limit_bent", "trailing_space_kept",
                  "space_line_emitted", "resume_index_dropped", "final_block_wrong_box",
                  "folder_count_bent", "record_order_swapped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 80:
                if probe < len(FIXED):
                    name, over = FIXED[probe]
                    cfg = build(machine, 9_000_401 + probe * 101, name=name, **over)
                else:
                    cfg = random_cfg(machine, probes, f"probe {probe}")
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00433810.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()
