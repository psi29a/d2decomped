# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0047aca0 of game.exe 1.14d, the IME status by mode and the handled message,
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python ime_message_status.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0047aca0

`FUN_0047aca0` (`0x47aca0..0x47ad06`, 103 bytes, `DumpBytes 0x47aca0 0x47ad07`,
2026-12-08):

    0047aca0  PUSH EBP                             ; 55
    0047aca1  MOV EBP,ESP                          ; 8b ec
    0047aca3  MOV EAX,[0x007bb5dc]                 ; a1 dc b5 7b 00   the IME mode
    0047aca8  XOR ECX,ECX                          ; 33 c9
    0047acaa  CMP EAX,0x9                          ; 83 f8 09
    0047acad  MOV EDX,0x1                          ; ba 01 00 00 00
    0047acb2  MOV byte ptr [0x007bb5e0],DL         ; 88 15 e0 b5 7b 00
    0047acb8  MOV word ptr [0x007bc850],CX         ; 66 89 0d 50 c8 7b 00
    0047acbf  MOV word ptr [0x007bb5f8],CX         ; 66 89 0d f8 b5 7b 00
    0047acc6  JNZ 0x0047ace5                       ; 75 1d            the mode is not 9
    0047acc8  MOV EAX,dword ptr [EBP + 0x8]        ; 8b 45 08         the message record
    0047accb  PUSH EAX                             ; 50
    0047accc  MOV dword ptr [0x007bb5f0],0x4       ; c7 05 f0 b5 7b 00 04 00 00 00
    0047acd6  MOV dword ptr [EAX + 0x18],EDX       ; 89 50 18
    0047acd9  MOV dword ptr [EAX + 0x1c],ECX       ; 89 48 1c
    0047acdc  CALL 0x00420290                      ; e8 af 55 fa ff
    0047ace1  POP EBP                              ; 5d
    0047ace2  RET 0x4                              ; c2 04 00
    0047ace5  CMP EAX,0x8                          ; 83 f8 08
    0047ace8  JNZ 0x0047acf4                       ; 75 0a
    0047acea  MOV dword ptr [0x007bb5f0],0x5       ; c7 05 f0 b5 7b 00 05 00 00 00
    0047acf4  MOV EAX,dword ptr [EBP + 0x8]        ; 8b 45 08
    0047acf7  PUSH EAX                             ; 50
    0047acf8  MOV dword ptr [EAX + 0x18],EDX       ; 89 50 18
    0047acfb  MOV dword ptr [EAX + 0x1c],ECX       ; 89 48 1c
    0047acfe  CALL 0x00420290                      ; e8 8d 55 fa ff
    0047ad03  POP EBP                              ; 5d
    0047ad04  RET 0x4                              ; c2 04 00

The frame is `PUSH EBP` / `MOV EBP,ESP`, so `EBP` is the entry ESP - 4 and the one
stack word sits at the entry ESP + 4; both arms push that word again at the entry ESP -
8, store the two dwords of the record it points at (`+0x18` takes `EDX`, the 1, and
`+0x1c` takes `ECX`, the 0), call the thunk `FUN_00420290` with the record in `EAX` and
as its one stack word -- the thunk is `PUSH EBP` / `MOV EBP,ESP` / `POP EBP` /
`JMP 0x426e80` to `break_cmd_add` (names.tsv `00426e80`), which reads its argument at
`[EBP+0x8]` and ends on `RET 0x4`, so the hook takes 1 -- then `POP EBP` and `RET 0x4`,
which leaves the entry ESP + 8. Before the branch the function writes the byte `1` to
`DAT_007bb5e0` (the low byte only, the other three of that dword stay), the zero word
to `DAT_007bc850` and the zero word to `DAT_007bb5f8`, both low words only; the mode it
read at `DAT_007bb5dc` picks the status: `DAT_007bb5f0` takes 4 when the mode is 9, 5
when it is 8 and nothing when it is any other value. The two arms differ in that store
and in the return address the `CALL` leaves (`0x47ace1` for the mode 9 arm, `0x47ad03`
for the other). `XrefsTo 0x47aca0` (2026-12-08) lists no reference, and
`build/gaps/functions.tsv` (2026-12-08) counts 0 callers and 1 callee.

The mode global and the three words beside it are the IME state [chat.md](chat.md)
describes for `FUN_0047ae00`, `FUN_0047b010`, `FUN_0047b090` and `FUN_0047b2e0`, and
the two record stores are the pair `gated_record_setup` (names.tsv `0044c470`) makes
before the same thunk. The commented disassembly of `FUN_0047ae00` in chat.md calls
`+0x18` handled and `+0x1c` result; this oracle calls them the dwords at `+0x18` and
`+0x1c`, as `gated_record_setup.py` does.

Watched memory is the 0x40-byte global region at `0x7bb5c0` (the mode at +0x1c, which
the function reads and leaves, the byte at +0x20, the status at +0x30 and the word at
+0x38, with the dwords beside them as decoys), the 0x20-byte region at `0x7bc840` (the
word at +0x10), the 0x40-byte record block the case hands as the argument (the two
dwords at +0x18 and +0x1c written, the rest of the block a sentinel), the 0x40 bytes
of stack at the entry ESP - 0x20 (the `CALL` return word at +0x14, the pushed record at
+0x18, the saved `EBP` at +0x1c, the return word `emu.call` pushed at +0x20 and the
argument at +0x24, with the words below and above as decoys), the 0x20 bytes under that
frame, `EAX` and the registers the frame keeps, the `ESP` after the `RET 0x4`,
`EIP == emu.RET_MAGIC` and the call event (the record the thunk receives in `EAX` and
as its stack word, the two record dwords as they stand when the call runs, `ECX` 0 and
`EDX` 1, the `ESP` against the entry `ESP`, the return address, `EBX`, `ESI`, `EDI` and
`EBP` the frame pointer). The thunk answers one word per case and the model expects it
back in `EAX`; `ECX` comes back 0 and `EDX` comes back 1. The fixed cases run the mode
over `0x00..0x0f`, then on `0x7fffffff`, `0x80000000` and `0xffffffff`, so the two
comparisons and the store the mode picks are reached on both sides.

`--mutation-check` plants one defect at a time in the model: the call (`call_skipped`,
`argument_is_zero`, `eax_at_call_is_zero`, `return_site_is_arm_b`, `hook_esp_off_by_four`),
the globals (`enabled_byte_not_stored`, `enabled_byte_is_zero`,
`enabled_byte_is_dword`, `status_not_stored`, `status_is_five_in_mode_nine`,
`status_test_inverted`, `status_stored_in_other_mode`, `status_at_sibling`,
`mode_read_at_sibling`, `sentence_word_not_stored`, `sentence_word_is_dword`,
`keyword_word_not_stored`, `keyword_word_is_dword`), the record (`field_18_not_stored`,
`field_18_is_zero`, `field_18_at_plus_14`, `field_1c_not_stored`, `field_1c_is_one`,
`field_1c_at_plus_14`), the frame (`saved_ebp_missing`, `pushed_record_missing`,
`call_word_missing`, `return_word_missing`, `argument_word_missing`), the answer and the
registers (`answer_ignored`, `eax_is_zero`, `ecx_not_zeroed`, `edx_not_one`,
`ebp_not_restored`, `esi_not_kept`, `edi_not_kept`, `ebx_is_zero`), the stack
(`esp_off_by_four`) and the sentinels (`record_written`, `band_under_written`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x47ACA0
NAME = "ime_message_status"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558beca1dcb57b0033c983f809ba010000008815e0b57b00"
                      "66890d50c87b0066890df8b57b00751d8b450850c705f0b57b00"
                      "0400000089501889481ce8af55faff5dc2040083f808750ac705f0"
                      "b57b00050000008b45085089501889481ce88d55faff5dc20400")
BREAK = 0x420290                    # the thunk to break_cmd_add (names.tsv 00426e80)
BREAK_STACK = 1                     # its RET 0x4 pops the record word
MODE, ENABLED, STATUS = 0x7BB5DC, 0x7BB5E0, 0x7BB5F0
SENTENCE, KEYWORD = 0x7BB5F8, 0x7BC850
WATCH_A, SIZE_A = 0x7BB5C0, 0x40    # the region around the four globals above
WATCH_B, SIZE_B = 0x7BC840, 0x20    # the region around the keyword word
OFF_MODE, OFF_ENABLED = MODE - WATCH_A, ENABLED - WATCH_A
OFF_STATUS, OFF_SENTENCE = STATUS - WATCH_A, SENTENCE - WATCH_A
OFF_KEYWORD = KEYWORD - WATCH_B
SIBLING = MODE + 4                  # the dword above the mode, a decoy the mode is not read from
FIELD_18, FIELD_1C = 0x18, 0x1C     # the two record dwords the stores write
STATUS_NINE, STATUS_EIGHT, ENABLED_BYTE = 4, 5, 1
RECORD_SIZE = 0x40
ARM_A, ARM_B = FUNC + 0x41, FUNC + 0x63      # 0x47ace1 and 0x47ad03, the two CALL sites
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8             # emu.call pushes RET_MAGIC and the one argument
FRAME_EBP = ENTRY_ESP - 4           # PUSH EBP / MOV EBP,ESP
PUSHED = ENTRY_ESP - 8              # the record word the arms push
HOOK_ESP = ENTRY_ESP - 0xc          # the return word the CALL pushes
ESP_AFTER_RET = ENTRY_ESP + 8       # RET 0x4 over the return word and the argument
BELOW, FRAME, UNDER = 0x20, 0x40, 0x20    # the frame band above, and the band under it
OFF_CALL, OFF_PUSHED = BELOW - 0xc, BELOW - 8
OFF_EBP, OFF_RET, OFF_ARG = BELOW - 4, BELOW, BELOW + 4
CALL_LIMIT = 100000
MODE_ENUMERATION = tuple(range(0x10))            # the mode over a nibble, fixed cases
MODE_EDGES = (0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 7, 10, 12)
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CLOBBER = 0x7A061C                # what a callee could leave in a register it keeps


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def status_of(mode, mutation=""):
    """The status the mode picks: 4 for 9, 5 for 8, nothing for any other value."""
    if mutation == "status_test_inverted":
        mode = {8: 9, 9: 8}.get(mode, mode)
    elif mutation == "status_stored_in_other_mode":
        return STATUS_NINE if mode == 9 else STATUS_EIGHT
    if mode == 9:
        return STATUS_NINE
    if mode == 8:
        return STATUS_EIGHT
    return None


def image_a(seed, case, mutation=""):
    """The 0x40 bytes of the global region: the pattern with the mode the case put at
    +0x1c, the byte 1 at +0x20, the status the mode picks at +0x30 and the zero word at
    +0x38, with the planted defect of ``mutation``."""
    (mode, _incoming, _answer, _seed) = case
    data = bytearray(pattern(SIZE_A, seed & 0x7F))
    data[OFF_MODE:OFF_MODE + 4] = dword(mode)
    if mutation == "enabled_byte_not_stored":
        pass
    elif mutation == "enabled_byte_is_zero":
        data[OFF_ENABLED] = 0
    elif mutation == "enabled_byte_is_dword":
        data[OFF_ENABLED:OFF_ENABLED + 4] = dword(ENABLED_BYTE)
    else:
        data[OFF_ENABLED] = ENABLED_BYTE
    status = status_of(mode, mutation)
    if status is not None:
        if mutation == "status_not_stored":
            pass
        elif mutation == "status_is_five_in_mode_nine":
            data[OFF_STATUS:OFF_STATUS + 4] = dword(STATUS_EIGHT)
        elif mutation == "status_at_sibling":
            data[OFF_STATUS + 4:OFF_STATUS + 8] = dword(status)
        else:
            data[OFF_STATUS:OFF_STATUS + 4] = dword(status)
    if mutation == "sentence_word_not_stored":
        pass
    elif mutation == "sentence_word_is_dword":
        data[OFF_SENTENCE:OFF_SENTENCE + 4] = dword(0)
    else:
        data[OFF_SENTENCE:OFF_SENTENCE + 2] = b"\x00\x00"
    return bytes(data)


def image_b(seed, mutation=""):
    """The 0x20 bytes of the keyword region: the pattern with the zero word at +0x10."""
    data = bytearray(pattern(SIZE_B, (seed + 3) & 0x7F))
    if mutation == "keyword_word_not_stored":
        pass
    elif mutation == "keyword_word_is_dword":
        data[OFF_KEYWORD:OFF_KEYWORD + 4] = dword(0)
    else:
        data[OFF_KEYWORD:OFF_KEYWORD + 2] = b"\x00\x00"
    return bytes(data)


def record_image(seed, mutation=""):
    """The 0x40 bytes of the record block: the pattern with the 1 at +0x18 and the 0 at
    +0x1c, and the planted defect of ``mutation`` on the store it names."""
    data = bytearray(pattern(RECORD_SIZE, (seed + 6) & 0x7F))
    if mutation == "field_18_not_stored":
        pass
    elif mutation == "field_18_is_zero":
        data[FIELD_18:FIELD_18 + 4] = dword(0)
    elif mutation == "field_18_at_plus_14":
        data[FIELD_18 - 4:FIELD_18] = dword(ENABLED_BYTE)
    else:
        data[FIELD_18:FIELD_18 + 4] = dword(ENABLED_BYTE)
    if mutation == "field_1c_not_stored":
        pass
    elif mutation == "field_1c_is_one":
        data[FIELD_1C:FIELD_1C + 4] = dword(ENABLED_BYTE)
    elif mutation == "field_1c_at_plus_14":
        data[FIELD_1C - 4:FIELD_1C] = dword(0)
    else:
        data[FIELD_1C:FIELD_1C + 4] = dword(0)
    return bytes(data)


def frame_image(seed, record, case, mutation="", drop=()):
    """The stack region as the call should leave it: the pattern with the return word
    the arm's CALL leaves, the pushed record, the saved EBP, the return word emu.call
    pushed and the argument, all from the case inputs."""
    (mode, incoming, _answer, _seed) = case
    data = bytearray(pattern(FRAME, seed & 0x7F))
    writes = ((OFF_RET, emu.RET_MAGIC), (OFF_EBP, incoming["ebp"]),
              (OFF_PUSHED, record), (OFF_CALL, arm_site(mode, mutation)), (OFF_ARG, record))
    for offset, value in writes:
        if offset not in drop:
            data[offset:offset + 4] = dword(value)
    return bytes(data)


def arm_site(mode, mutation=""):
    """The return address the arm's CALL leaves: the mode 9 arm, or the other one."""
    if mutation == "return_site_is_arm_b" or mode != 9:
        return ARM_B
    return ARM_A


class Rig:
    """One emulator with the thunk hooked; each case re-rolls the mode, the incoming
    registers, the answer and the sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(BREAK, self.on_break, BREAK_STACK)
        self.mutation = mutation
        self.record = machine.alloc(RECORD_SIZE)
        self.events = ()
        self.answer = 0

    def on_break(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        record = machine.arg(0)
        self.events += (("break", record, machine.r32(record + FIELD_18),
                         machine.r32(record + FIELD_1C),
                         mu.reg_read(UC_X86_REG_EAX), esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EBX), mu.reg_read(UC_X86_REG_ESI),
                         mu.reg_read(UC_X86_REG_EDI), mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """(mode, incoming, answer, seed): set the state, call the function with the
        record as its one stack word, and return what it did and left behind."""
        (mode, incoming, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer = answer
        self.events = ()
        initial = bytearray(pattern(SIZE_A, seed & 0x7F))
        initial[OFF_MODE:OFF_MODE + 4] = dword(mode)     # the one input, not the stores
        machine.mu.mem_write(WATCH_A, bytes(initial))
        machine.mu.mem_write(WATCH_B, pattern(SIZE_B, (seed + 3) & 0x7F))
        machine.mu.mem_write(self.record, pattern(RECORD_SIZE, (seed + 6) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, seed & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW - UNDER, pattern(UNDER, (seed + 4) & 0x7F))
        machine.call(FUNC, self.record, regs=incoming, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "globals": bytes(machine.read(WATCH_A, SIZE_A)),
            "keyword": bytes(machine.read(WATCH_B, SIZE_B)),
            "record": bytes(machine.read(self.record, RECORD_SIZE)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "under": bytes(machine.read(ENTRY_ESP - BELOW - UNDER, UNDER)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def incoming_of(index):
    """The registers the case hands the function: one distinct value per register, and
    none of them 0 or 1 in ECX and EDX, so the two the frame sets show."""
    return dict(eax=0x30000000 + index, ebx=0x0C000000 + index, ecx=0xAABBCC00 + index,
                edx=0x11220000 + index, esi=0x40000000 + index,
                edi=0x10000000 + index, ebp=0x7FFE0000 + index)


def fixed_cases():
    """(mode, incoming, answer, seed): the mode over 0x00..0x0f, which reaches the
    mode 9 arm, the mode 8 arm and the arm with no store, then the sign edges and the
    values around the two the function compares against."""
    modes = MODE_ENUMERATION + MODE_EDGES
    return [(mode, incoming_of(index), 0x40000000 + index * 16 + 3, index)
            for index, mode in enumerate(modes)]


def random_case(rng):
    """A random mode, 8 or 9 four times out of five so the two stores the mode picks
    are the usual cases, random incoming registers and one answer."""
    if rng.randrange(5) < 4:
        mode = rng.choice((8, 9))
    else:
        mode = rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    return (mode, incoming, rng.getrandbits(32), rng.getrandbits(8))


def model(case, record, mutation=None):
    """What the function should do, from the disassembly and the case inputs only: the
    byte and the two words the frame stores, the status the mode picks, the record the
    thunk gets with its two dwords and the answer coming back in EAX."""
    (mode, incoming, answer, seed) = case
    read_mode = mode
    if mutation == "mode_read_at_sibling":
        read_mode = int.from_bytes(pattern(SIZE_A, seed & 0x7F)[SIBLING - WATCH_A:
                                                           SIBLING - WATCH_A + 4], "little")
    events = ()
    if mutation != "call_skipped":
        given = 0 if mutation == "argument_is_zero" else record
        eax_at_call = 0 if mutation == "eax_at_call_is_zero" else record
        delta = (HOOK_ESP - ENTRY_ESP) + (-4 if mutation == "hook_esp_off_by_four" else 0)
        events = (("break", given, 1, 0, eax_at_call, delta, arm_site(read_mode, mutation),
                   0, ENABLED_BYTE, incoming["ebx"], incoming["esi"], incoming["edi"],
                   FRAME_EBP),)
    eax = answer
    if mutation == "answer_ignored":
        eax = incoming["eax"]
    elif mutation == "eax_is_zero":
        eax = 0
    under = pattern(UNDER, (seed + 4) & 0x7F)
    block = record_image(seed, mutation)
    if mutation == "record_written":
        block = block[:0x20] + b"\x00" + block[0x21:]
    if mutation == "band_under_written":
        under = under[:0x10] + b"\x00" + under[0x11:]
    drop = ()
    for name, offset in (("saved_ebp_missing", OFF_EBP), ("pushed_record_missing", OFF_PUSHED),
                         ("call_word_missing", OFF_CALL), ("return_word_missing", OFF_RET),
                         ("argument_word_missing", OFF_ARG)):
        if mutation == name:
            drop = (offset,)
    return {
        "events": events,
        "globals": image_a(seed, case, mutation),
        "keyword": image_b(seed, mutation),
        "record": block,
        "frame": frame_image(seed, record, case, mutation, drop),
        "under": under,
        "eax": eax,
        "ebx": 0 if mutation == "ebx_is_zero" else incoming["ebx"],
        "ecx": incoming["ecx"] if mutation == "ecx_not_zeroed" else 0,
        "edx": incoming["edx"] if mutation == "edx_not_one" else ENABLED_BYTE,
        "esi": CLOBBER if mutation == "esi_not_kept" else incoming["esi"],
        "edi": CLOBBER if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "globals", "keyword", "record", "frame", "under", "eax",
               "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("call_skipped", "argument_is_zero", "eax_at_call_is_zero",
             "return_site_is_arm_b", "hook_esp_off_by_four", "enabled_byte_not_stored",
             "enabled_byte_is_zero", "enabled_byte_is_dword", "status_not_stored",
             "status_is_five_in_mode_nine", "status_test_inverted",
             "status_stored_in_other_mode", "status_at_sibling", "mode_read_at_sibling",
             "sentence_word_not_stored", "sentence_word_is_dword",
             "keyword_word_not_stored", "keyword_word_is_dword", "field_18_not_stored",
             "field_18_is_zero", "field_18_at_plus_14", "field_1c_not_stored",
             "field_1c_is_one", "field_1c_at_plus_14", "saved_ebp_missing",
             "pushed_record_missing", "call_word_missing", "return_word_missing",
             "argument_word_missing", "answer_ignored", "eax_is_zero", "ecx_not_zeroed",
             "edx_not_one", "ebp_not_restored", "esi_not_kept", "edi_not_kept",
             "ebx_is_zero", "esp_off_by_four", "record_written", "band_under_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("globals", "keyword", "record", "frame", "under"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference
    between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.record, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()