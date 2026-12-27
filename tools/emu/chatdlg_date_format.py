# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0043e450 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python chatdlg_date_format.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043e450

`chatdlg_date_format` turns a FILETIME into the localized date string the
Battle.net chat queue shows (0x43e450..0x43e4bc, ESI the output buffer,
EBX its size, one stack word the FILETIME pointer, `ret 4`;
chatdlg.md "The functions"):

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x210 ; PUSH EDI
    [EBP-0x210..EBP-0x10) zeroed with STOSD.REP (ECX 0x80 dwords)
    ECX [EBP+8] the FILETIME; EAX &[EBP-0x10] a SYSTEMTIME
    CALL FileTimeToSystemTime        ; IAT 0x6cc334, (ft, &systemtime)
    PUSH EBX ; PUSH ESI ; PUSH 0 ; PUSH EDX(&systemtime) ; PUSH 2 ; PUSH 0x400
    CALL GetDateFormatA              ; IAT 0x6cc330; five words are consumed,
                                     ; the first push (EBX) stays below them
    PUSH 0x100 ; PUSH EAX(&[EBP-0x210]) ; PUSH -1 ; PUSH ESI ; PUSH 1
    CALL GetACP                      ; IAT 0x6cc32c, no arguments
    PUSH EAX (the code page) ; CALL MultiByteToWideChar   ; IAT 0x6cc29c:
                                     ; (GetACP(), 1, ESI text, -1, wide buf, 0x100)
    PUSH EBX ; EDX &[EBP-0x210] ; ECX ESI ; CALL FUN_005263e0  ; UTF-8 write
    POP EDI ; MOV ESP,EBP ; POP EBP ; RET 4

The four indirect calls resolve through the PE import table (hint tables
at 0x303638, 0x3038b0, 0x3038ba, 0x3038cc) to kernel32's FileTimeToSystemTime,
GetACP, GetDateFormatA and MultiByteToWideChar; the fixtures replace their
stub slots, script deterministic answers (a fixed SYSTEMTIME, the code page
1252, a Latin-1 widening like emu.py's default stub) and record what they
were handed. FUN_005263e0 - the UTF-16-to-UTF-8 writer named in
tbl-strings.md - is hooked directly (one stack word) and answers a case
chosen length; that answer is the function's own return value. The ESI
buffer is pre-filled per case, because with a null lpDateStr nothing else
writes a date into it. The observables are the ordered call log with
every argument slot (including the leftover EBX word below the five),
the 512-byte wide buffer afterwards, and the returned length.

The fixed cases take the caller's own size (FUN_0043e4c0 at 0x43e52c sets
EBX 0x40 and ESI a stack local), a zero size, an empty text, high-bit
bytes, a truncated long text, a size with its top bit set, and null-ish
answers; every mutant is caught by a fixed case, so `--count 1` proves the
same as the full run.

`d2d` formats chat dates in its own way (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43E450                  # chatdlg_date_format
UTF8_COPY = 0x5263E0             # FUN_005263e0: ECX byte out, EDX units, stack capacity
SYSTEMTIME_BYTES = struct.pack("<8H", 2026, 12, 4, 24, 13, 45, 6, 789)
ACP = 1252                       # the code page GetACP answers with
WIDE_UNITS = 0x100               # cchWideChar passed to MultiByteToWideChar
WIDE_SIZE = WIDE_UNITS * 2       # the STOSD.REP zeroed frame buffer
CALL_LIMIT = 100000


def wide_expect(text):
    """The 512 bytes the wide buffer holds afterwards: the NUL-terminated
    text widened one byte per unit (the code passes 0x100 as the capacity,
    always above a chat date's length), zeros elsewhere - exactly what the
    stubbed MultiByteToWideChar writes over STOSD's zeros."""
    buf = bytearray(WIDE_SIZE)
    for index, byte in enumerate((text + b"\x00")[:WIDE_UNITS]):
        buf[2 * index] = byte
    return bytes(buf)


def conversion_length(text):
    """What the stubbed MultiByteToWideChar answers: the NUL-terminated
    length, or its part that fits the 0x100-unit capacity."""
    return min(len(text) + 1, WIDE_UNITS)


class Rig:
    """One emulator; each case pre-fills its buffers, and the stub slots
    and the UTF-8 writer record what they were handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.spec = None
        m = self.machine
        for address, (slot, _) in list(m.slots.items()):
            if slot == "FileTimeToSystemTime":
                m.slots[address] = (slot, self.on_fts)
            elif slot == "GetDateFormatA":
                m.slots[address] = (slot, self.on_gdaf)
            elif slot == "GetACP":
                m.slots[address] = (slot, self.on_acp)
            elif slot == "MultiByteToWideChar":
                m.slots[address] = (slot, self.on_mbtwc)
        m.hook(UTF8_COPY, self.on_copy, 1)

    def on_fts(self, c):
        ft, sys_ptr = c.arg(0), c.arg(1)
        low, high = c.r32(ft), c.r32(ft + 4)
        self.calls.append(("filetime_to_systemtime", ft, sys_ptr, low, high))
        c.mu.mem_write(sys_ptr, SYSTEMTIME_BYTES)
        return 1, 2

    def on_gdaf(self, c):
        self.calls.append(("get_date_format_a", c.arg(0), c.arg(1), c.arg(2),
                           c.arg(3), c.arg(4), c.arg(5)))
        return 0, 5               # a null lpDateStr writes nothing; the length is unused

    def on_acp(self, c):
        self.calls.append(("get_acp",))
        return ACP, 0

    def on_mbtwc(self, c):
        cp, flags = c.arg(0), c.arg(1)
        src, count, dst, size = c.arg(2), c.arg(3), c.arg(4), c.arg(5)
        signed_count = count - 0x100000000 if count >= 0x80000000 else count
        self.calls.append(("mbtowchar", cp, flags, src, signed_count, dst, size))
        if count == 0xFFFFFFFF:
            count = len(c.cstr(src)) + 1
        data = c.read(src, count) if count else b""
        if size:
            for index, byte in enumerate(data[:size]):
                c.mu.mem_write(dst + 2 * index, byte.to_bytes(2, "little"))
        return min(count, size), 6

    def on_copy(self, c):
        self.calls.append(("utf8_copy", c.mu.reg_read(UC_X86_REG_ECX),
                           c.mu.reg_read(UC_X86_REG_EDX), c.arg(0), c.arg(1)))
        return self.spec["copy_len"]

    def setup(self, spec):
        """Materialize the case: an output buffer holding its text and a
        FILETIME block; the pointers become part of the spec."""
        m = self.machine
        self.calls = []
        out = m.alloc(len(spec["text"]) + 17)
        m.mu.mem_write(out, spec["text"] + b"\x00" * (17))
        ft = m.alloc(16)
        m.mu.mem_write(ft, struct.pack("<Q", spec["ft_qword"]))
        self.spec = dict(spec, out=out, ft=ft)
        return self.spec

    def run(self, case):
        """The call; the function has no fatal path of its own."""
        m = self.machine
        answer = m.call(FUNC, case["ft"], regs={"esi": case["out"],
                                                "ebx": case["size"]},
                        limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        self.answer = answer

    def observe(self, case):
        wide_ptr = emu.STACK + emu.STACK_SIZE - 0x1000 - 12 - 0x210
        return {"calls": list(self.calls),
                "wide": self.machine.read(wide_ptr, WIDE_SIZE),
                "state": (self.answer,)}


def case(text=b"12/24/26", size=0x40, copy_len=7, ft_qword=0x01DBEDC5A4B30000):
    return {"text": text, "size": size, "copy_len": copy_len,
            "ft_qword": ft_qword}


def fixed_cases():
    """The caller's own size (FUN_0043e4c0 sets EBX 0x40); a zero size; an
    empty text with a null-ish answer; high-bit bytes; a truncated long
    text; a size with its top bit set; another short truncation; and a
    different FILETIME with an accented text."""
    return [
        case(),                                                   # the caller's own
        case(text=b"noon", size=0, copy_len=3),                    # nothing widened
        case(text=b"", size=1, copy_len=0),                        # empty text
        case(text=b"\x80\x9e\xff\xc0\xc1", size=0x40, copy_len=1),  # high bits
        case(text=b"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789abcd",
             size=8, copy_len=0x5A),                               # truncated
        case(text=b"x", size=0x80000040, copy_len=2),               # top bit set
        case(text=b"z" * 3, size=2, copy_len=0),                    # short answer
        case(text=b"\xc3\xa9\xc3\xbc", size=3, copy_len=0x7F,
             ft_qword=0xDEADBEEFCAFEF00D),                         # accented
    ]


def random_case(rng):
    """Alphabet of printable and high bytes, a text of any length up to
    0x50 (never an internal NUL), a size from the small set plus the
    caller's own, the answer anywhere in 16 bits."""
    alphabet = bytes(range(0x20, 0x7F)) + bytes(range(0x80, 0xFF))
    text = bytes(rng.choice(alphabet) for _ in range(rng.randrange(0, 0x51)))
    size = rng.choice([0, 1, 2, 3, 8, 0x3F, 0x40, 0x80])
    return case(text=text, size=size, copy_len=rng.getrandbits(16),
                ft_qword=rng.getrandbits(64))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    frame = base - 12                            # EBP once PUSH EBP has run
    sys_ptr = frame - 0x10
    wide_ptr = frame - 0x210
    if mutation == "wide_buffer_overlaps_systemtime":
        dst = wide_ptr + 0x10
    else:
        dst = wide_ptr

    ft, out = case["ft"], case["out"]
    size, text = case["size"], case["text"]
    calls = []

    qword = case["ft_qword"]
    words = (qword & 0xFFFFFFFF, qword >> 32)
    entry = ("filetime_to_systemtime", ft, sys_ptr) + words
    if mutation == "ft_arguments_swapped":
        entry = ("filetime_to_systemtime", sys_ptr, ft) + words
    calls.append(entry)

    locale = 0 if mutation == "gda_locale_not_default" else 0x400
    flags = 0 if mutation == "gda_flags_zero" else 2
    date_word = out if mutation == "gda_p3_gets_esI" else 0
    length_word = 0 if mutation == "gda_p4_zeroed" else out
    leftover = 0 if mutation == "residual_slot_cleared" else size
    calls.append(("get_date_format_a", locale, flags, sys_ptr, date_word,
                  length_word, leftover))

    calls.append(("get_acp",))

    code_page = 0 if mutation == "mbtwchar_codepage_is_zero" else ACP
    mb_flags = 0 if mutation == "mbtwchar_flags_zero" else 1
    source = wide_ptr if mutation == "mbtwchar_src_is_wide_buffer" else out
    count = size if mutation == "mbtwchar_count_is_size" else -1
    calls.append(("mbtowchar", code_page, mb_flags, source, count, dst,
                  WIDE_UNITS))

    ecx = wide_ptr if mutation == "utf8_copy_registers_swapped" else out
    edx = out if mutation == "utf8_copy_registers_swapped" else dst
    stack_size = 0x40 if mutation == "utf8_size_is_the_callers_frame" else size
    calls.append(("utf8_copy", ecx, edx, stack_size, size))

    answer = case["copy_len"]
    if mutation == "answer_is_the_conversion_length":
        answer = conversion_length(text)
    shift = 0x10 if mutation == "wide_buffer_overlaps_systemtime" else 0
    if mutation == "wide_buffer_not_widened":
        wide = b"\x00" * WIDE_SIZE
    else:
        converted = wide_expect(text)
        wide = b"\x00" * shift + converted[:WIDE_SIZE - shift]
    return {"calls": calls, "wide": wide, "state": (answer,)}


MUTATIONS = ("ft_arguments_swapped", "gda_locale_not_default",
             "gda_flags_zero", "gda_p3_gets_esI", "gda_p4_zeroed",
             "residual_slot_cleared", "mbtwchar_codepage_is_zero",
             "mbtwchar_flags_zero", "mbtwchar_src_is_wide_buffer",
             "mbtwchar_count_is_size", "utf8_copy_registers_swapped",
             "utf8_size_is_the_callers_frame", "answer_is_the_conversion_length",
             "wide_buffer_overlaps_systemtime", "wide_buffer_not_widened")

OBSERVABLES = ("calls", "wide", "state")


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
    parser.add_argument("--seed", type=int, default=20261224)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} chatdlg_date_format")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()