# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x624780 log line formatter of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python log_line_format.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00624780

`FUN_00624780` (0x624780..0x6248a9, RET 0x18) takes six stack words plus a
custom convention the word shuffle at `call_624780_word_shuffle` documents:
word 5 arrives in EBX, word 7 in ECX and the address of word 8 in EDX. Its two
callers are `log_line_locked` (0x6248e0) and the shuffle itself (0x6248b0).

The call stores its arguments into the frame first, then reads the gate at
DAT_0096ca4c: a zero gate leaves with just the cookie exchange done. With the
gate set it takes GetLocalTime's 16 bytes from the IAT word at [0x6cc1d4],
formats `"%02u:%02u:%02u.%03u\\t"` from four time words through FUN_00413a40,
then formats `"%01lu\\t%01lu\\t%01lu\\t%02lu\\t%.50s\\t%.5lu\\t"` with the four
remaining stack words plus the EBX word and the sixth one, then runs
FUN_00413a80 over the two saved register words, scans to the end of that
third piece, stores the two bytes at [0x6ffcb0] (the image holds `\\n\\0`)
there and hands the line from the frame base to _fwrite followed by _fflush,
with the first stack word as the stream. Each formatter is a wrapper whose
plain RET form was measured with Disasm; the hooks below replace them, script
their return lengths and write their bytes, so the scans run over modelled
content. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu


FUNC = 0x624780
NAME = "log_line_format"
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
N_STACK_WORDS = 6                              # w0..w4 and w6; word 5 rides EBX
ENTRY_ESP = BASE - 4 * (N_STACK_WORDS + 1)     # the return word plus six words
FRAME = ENTRY_ESP - 4                          # the function's EBP once pushed
SIZE_CAP = 0x1F4                               # the 500 bytes both stamps share
GATE_WORD = 0x96CA4C                           # a zero gate runs only the cookie
COOKIE_IAT = 0x749DE0                          # __security_cookie's value
TERM_GLOBAL = 0x6FFCB0                         # the two bytes stored at the line end
LOCAL_IAT = 0x6CC1D4                           # GetLocalTime, as in localtime_stamp_append
FMT_TIME = 0x6E8FEC                            # "%02u:%02u:%02u.%03u\t"
FMT_WORDS = 0x6E9004                           # "%01lu\t%01lu\t%01lu\t%02lu\t%.50s\t%.5lu\t"
STAMP = 0x413A40                               # the formatted write wrapper, plain RET
COORD = 0x413A80                               # the two-word formatter, plain RET
WRITE = 0x684449                               # _fwrite, plain RET
FLUSH = 0x688927                               # _fflush, plain RET
COOKIE_FN = 0x681A48                           # __security_check_cookie, plain RET
HEAD_WORDS = (0x0001, 0x0002, 0x0003, 0x0004)   # the date half GetLocalTime leaves
BUF_OFF = 0x1F8                                # the buffer base sits at FRAME - BUF_OFF
TIME_OFF = 0x214                               # the time block sits at FRAME - TIME_OFF
IMG_BUF = TIME_OFF - BUF_OFF                   # ... and at image offset IMG_BUF within
CALL_LIMIT = 100_000
COOKIE_RET = 0x5A5A5A5A                        # what the cookie hook answers with
WRITE_RET = 1                                  # what _fwrite answers with
IN_ESI = 0x1A1A_1A1A                           # the incoming ESI the exit POP restores
IN_EDI = 0x2B2B_2B2B                           # the incoming EDI likewise
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def u32(value):
    return value & 0xFFFF_FFFF


def seg_bytes(seed, segment, count):
    """Non-zero filler bytes, the same in the rig and in the model."""
    return bytes(((j * 7 + seed + 37 * segment) & 0x7F) | 0x80 for j in range(count))


def plant_pattern(seed, size):
    """The filler planted under the frame before each run."""
    return bytes(((i * 13 + seed) & 0x7F) | 0x80 for i in range(size))


def time_block(times):
    """The 16 bytes GetLocalTime leaves: the date half then the four fields."""
    return (b"".join(struct.pack("<H", v) for v in HEAD_WORDS)
            + b"".join(struct.pack("<H", v & 0xFFFF) for v in times))


def systemtime_words(case):
    return (case["hour"], case["minute"], case["second"], case["milli"])


def fixed_cases():
    """Shapes over both gate outcomes, zero-length pieces and boundary words."""
    def w(a, b, c, d, e, f):                    # the six stack words
        return (a, b, c, d, e, f)
    return [
        dict(index=0, gate=1, hour=23, minute=59, second=59, milli=999,
             words=w(0x1111_1111, 2, 3, 4, 5, 0x2222_2222), w5=0x3333_3333,
             w7=0x4444_4444, n1=12, n2=7, n3=5, note="gate set, typical line"),
        dict(index=1, gate=0, hour=1, minute=2, second=3, milli=4,
             words=w(0xA, 0xB, 0xC, 0xD, 0xE, 0xF), w5=0x5555_5555,
             w7=0x6666_6666, n1=12, n2=7, n3=5, note="zero gate: cookie only"),
        dict(index=2, gate=1, hour=0, minute=0, second=0, milli=0,
             words=w(0x7777_7777, 8, 9, 10, 11, 0x8888_8888), w5=0x9999_9999,
             w7=0xAAAA_AAAA, n1=0, n2=0, n3=0, note="three empty pieces"),
        dict(index=3, gate=1, hour=6, minute=7, second=8, milli=9,
             words=w(0xBBBB_BBBB, 1, 2, 3, 4, 0xCCCC_CCCC), w5=0xDDDD_DDDD,
             w7=0xEEEE_EEEE, n1=4, n2=0, n3=6, note="an empty middle piece"),
        dict(index=4, gate=1, hour=12, minute=34, second=56, milli=789,
             words=w(0x10, 0x20, 0x30, 0x40, 0x50, 0x60), w5=0x70, w7=0x80,
             n1=250, n2=120, n3=60, note="long pieces inside the cap"),
        dict(index=5, gate=1, hour=0xFFFF, minute=0xFFFF, second=0xFFFF, milli=0xFFFF,
             words=w(0xFFFF_FFFF, 0xFFFF_FFFF, 0xFFFF_FFFF, 0xFFFF_FFFF, 0xFFFF_FFFF,
                     0xFFFF_FFFF), w5=0xFFFF_FFFF, w7=0xFFFF_FFFF,
             n1=3, n2=2, n3=1, note="words at their widest values"),
        dict(index=6, gate=1, hour=10, minute=20, second=30, milli=40,
             words=w(0x8000_0000, 6, 7, 8, 9, 0x8000_0001), w5=0x8000_0002,
             w7=0x7FFF_FFFF, n1=9, n2=0, n3=0, note="only the first piece runs"),
        dict(index=7, gate=1, hour=48, minute=1, second=2, milli=3,
             words=w(0xDEAD_BEEF, 12, 13, 14, 15, 0xF00D_FACE), w5=0xBABE_FACE,
             w7=0xCAFE_FACE, n1=6, n2=11, n3=13, note="high-bit words everywhere"),
    ]


def random_case(rng, index):
    return dict(index=index, gate=rng.choice((1, 1, 1, 0)),
                hour=rng.randrange(0, 0x10000), minute=rng.randrange(0, 0x10000),
                second=rng.randrange(0, 0x10000), milli=rng.randrange(0, 0x10000),
                words=tuple(rng.getrandbits(32) for _ in range(N_STACK_WORDS)),
                w5=rng.getrandbits(32), w7=rng.getrandbits(32),
                n1=rng.randrange(0, 61), n2=rng.randrange(0, 61),
                n3=rng.randrange(0, 61), note="random")


def expected_log(case, cookie_value, w8_ptr, mutation):
    """The call sequence the run should log for one case."""
    words = case["words"]
    gate_on = case["gate"] != 0 or mutation == "gate_off_runs_body"
    if not gate_on:
        # the exit reloads [FRAME-4] and XORs EBP back in, so the check helper
        # receives the raw cookie value; the frame slot itself keeps the XORed one
        return [("COOKIE", u32(cookie_value))]
    n1, n2, n3 = case["n1"], case["n2"], case["n3"]
    times = systemtime_words(case)
    size1 = words[0] if mutation == "stamp_size_is_word_zero" else SIZE_CAP
    b = FRAME - BUF_OFF
    log = [("TIME", u32(FRAME - TIME_OFF))]
    log.append(("STAMP", u32(b), u32(size1), FMT_TIME) + times)
    if mutation == "time_args_rotated":
        hour, minute, second, milli = times[1], times[2], times[3], times[0]
        log[1] = ("STAMP", u32(b), u32(size1), FMT_TIME, hour, minute, second, milli)
    arg_order = (words[1], words[2], words[3], words[4], case["w5"], words[5])
    if mutation == "word_order_swapped":
        arg_order = (arg_order[0], arg_order[1], arg_order[2], arg_order[3],
                     arg_order[5], arg_order[4])
    log.append(("WORDS", u32(b + n1), u32(SIZE_CAP - n1), FMT_WORDS) + arg_order)
    xy = (u32(case["w7"]), u32(w8_ptr))
    if mutation == "coord_xy_swapped":
        xy = xy[::-1]
    size3 = SIZE_CAP - n2 if mutation == "fill_size_ignores_second_segment" \
        else (SIZE_CAP - n1) - n2
    log.append(("COORD", u32(b + n1 + n2), u32(size3), xy[0], xy[1]))
    total = n1 + n2 + n3
    stream = words[5] if mutation == "write_stream_is_word_six" else words[0]
    # the length loop steps EAX past the NUL before testing it, so the count
    # covers the stored terminator byte too: total plus one
    size = total if mutation == "write_len_loses_terminator" else total + 1
    entry_write = ("WRITE", u32(b), u32(size), 1, u32(stream))
    entry_flush = ("FLUSH", u32(stream))
    log.extend([entry_flush, entry_write] if mutation == "flush_before_write"
               else [entry_write, entry_flush])
    log.append(("COOKIE", u32(cookie_value)))
    return log


def expected_frame(case, cookie_value, w8_ptr, term_bytes, mutation):
    """The 0x214 bytes under the frame: planted filler plus what the call writes."""
    img = bytearray(plant_pattern(case["index"], TIME_OFF))

    def put(offset, value):
        img[offset:offset + 4] = struct.pack("<I", u32(value))

    saved = mutation != "saved_slots_not_stored"
    cookie = cookie_value if mutation == "cookie_not_xored" else cookie_value ^ FRAME
    put(TIME_OFF - 4, cookie)                   # the cookie slot at [FRAME-4]
    put(0x10, w8_ptr if saved else 0)           # the saved EDX word
    put(0x14, case["w7"] if saved else 0)       # the saved ECX word
    put(0x18, case["words"][0] if saved else 0)  # the first stack word
    gate_on = case["gate"] != 0 or mutation == "gate_off_runs_body"
    if gate_on:
        img[0:16] = time_block(systemtime_words(case))
        n1, n2, n3 = case["n1"], case["n2"], case["n3"]
        for segment, (at, count) in enumerate(((IMG_BUF, n1), (IMG_BUF + n1, n2),
                                               (IMG_BUF + n1 + n2, n3))):
            img[at:at + count] = seg_bytes(case["index"], segment, count)
            img[at + count] = 0                 # each formatter leaves a NUL behind
        term = b"\r\x00" if mutation == "terminator_crlf" else term_bytes
        total = n1 + n2 + n3
        img[IMG_BUF + total:IMG_BUF + total + 2] = term
    return bytes(img)


def simulate(case, cookie_value, w8_ptr, term_bytes, mutation):
    """What the run should leave: the log, the frame bytes and the registers."""
    b = FRAME - BUF_OFF
    log = expected_log(case, cookie_value, w8_ptr, mutation)
    frame = expected_frame(case, cookie_value, w8_ptr, term_bytes, mutation)
    gate_on = case["gate"] != 0 or mutation == "gate_off_runs_body"
    # the shared tail reloads ECX with the stored canary and XORs the frame
    # pointer back out, so final ECX is the raw cookie value on either path;
    # the exit POPs restore the incoming ESI and EDI on both paths too
    registers = {"eax": COOKIE_RET, "ebx": u32(case["w5"]),
                 "ecx": u32(cookie_value),
                 "edx": u32(b + 1) if gate_on else u32(w8_ptr),
                 "esi": IN_ESI, "edi": IN_EDI}
    return {"log": log, "frame": frame, "registers": registers}


class Rig:
    """One emulator with the callees replaced and their bytes scripted."""

    def __init__(self, machine):
        self.m = machine
        self.log = []
        self.script = {}
        self.times = (0, 0, 0, 0)
        stub = machine.r32(LOCAL_IAT)           # the import's stub, as localtime_stamp_append does
        machine.slots[stub] = ("GetLocalTime", self.on_time)
        for addr, handler in ((STAMP, self.on_stamp), (COORD, self.on_coord),
                              (WRITE, self.on_write), (FLUSH, self.on_flush),
                              (COOKIE_FN, self.on_cookie)):
            machine.hook(addr, handler, 0)

    def on_time(self, e):
        """GetLocalTime: the block it was handed and the four fields to leave."""
        handed = u32(e.arg(0))
        self.log.append(("TIME", handed))
        e.mu.mem_write(handed, time_block(self.times))
        return (1, 1)                           # stdcall: the callee pops its word

    def on_stamp(self, e):
        """The formatted write wrapper: one call formats the time, one the words."""
        dst, size, fmt = u32(e.arg(0)), u32(e.arg(1)), u32(e.arg(2))
        segment = 0 if fmt == FMT_TIME else 1
        values = tuple(u32(e.arg(i)) for i in range(3, 7 + segment * 2))
        self.log.append((("STAMP", "WORDS")[segment], dst, size, fmt) + values)
        count = self.script["n1"] if segment == 0 else self.script["n2"]
        e.mu.mem_write(dst, seg_bytes(self.script["seed"], segment, count))
        e.mu.mem_write(dst + count, b"\0")
        return count

    def on_coord(self, e):
        """The two-word formatter: the saved words plus a destination and a size."""
        args = tuple(u32(e.arg(i)) for i in range(4))
        self.log.append(("COORD",) + args)
        count = self.script["n3"]
        e.mu.mem_write(args[0], seg_bytes(self.script["seed"], 2, count))
        e.mu.mem_write(args[0] + count, b"\0")
        return count

    def on_write(self, e):
        self.log.append(("WRITE",) + tuple(u32(e.arg(i)) for i in range(4)))
        return WRITE_RET

    def on_flush(self, e):
        self.log.append(("FLUSH", u32(e.arg(0))))
        return 0

    def on_cookie(self, e):
        self.log.append(("COOKIE", u32(e.mu.reg_read(x86_const.UC_X86_REG_ECX))))
        return COOKIE_RET

    def plant(self, case):
        m = self.m
        m.w32(GATE_WORD, case["gate"])
        m.mu.mem_write(FRAME - TIME_OFF, plant_pattern(case["index"], TIME_OFF))
        w8_ptr = u32(m.alloc(16))
        m.mu.mem_write(w8_ptr, b"W8BLOCK\0\0")
        self.script = {"n1": case["n1"], "n2": case["n2"], "n3": case["n3"],
                       "seed": case["index"]}
        self.times = systemtime_words(case)
        return w8_ptr


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if key == "log":
        for number, (g, w) in enumerate(zip(got, want, strict=False)):
            if g != w:
                return f"entry {number}: got={g!r} want={w!r}"
        return f"{len(got)} logged calls, want {len(want)}"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


def check(seed, count, machine, rig, cookie_value, term_bytes, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng, len(cases)))
    for number, case in enumerate(cases):
        w8_ptr = rig.plant(case)
        want = simulate(case, cookie_value, w8_ptr, term_bytes, mutation)
        machine.call(FUNC, *case["words"], ecx=u32(case["w7"]), edx=w8_ptr,
                     regs={"ebx": u32(case["w5"]), "esi": IN_ESI, "edi": IN_EDI},
                     limit=CALL_LIMIT)
        got = {"log": tuple(tuple(entry) for entry in rig.log),
               "frame": bytes(machine.read(FRAME - TIME_OFF, TIME_OFF)),
               "registers": {name: u32(machine.mu.reg_read(getattr(
                   x86_const, "UC_X86_REG_" + name.upper())))
                   for name in want["registers"]}}
        rig.log.clear()
        want_log = tuple(want["log"])
        if got["log"] != want_log:
            return (f"case {number} gate={case['gate']} "
                    f"{describe('log', got['log'], want_log)}")
        if got["frame"] != want["frame"]:
            return (f"case {number} gate={case['gate']} "
                    f"frame: {describe('frame', got['frame'], want['frame'])}")
        for name in want["registers"]:
            if got["registers"][name] != want["registers"][name]:
                return (f"case {number} gate={case['gate']} "
                        f"{describe('registers', got['registers'], want['registers'])}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != BASE:
            return f"case {number}: final ESP is 0x{esp:08x}, want 0x{BASE:08x}"
    return None


MUTATIONS = (
    "time_args_rotated",                # the stamp records the time fields shifted
    "stamp_size_is_word_zero",          # the first size reads the stream word instead
    "word_order_swapped",               # the EBX word and the sixth one trade places
    "coord_xy_swapped",                 # the saved words reach the third formatter reversed
    "fill_size_ignores_second_segment", # the third budget forgets its own predecessor
    "write_len_loses_terminator",       # the write length forgets the newline byte
    "write_stream_is_word_six",         # the sixth word is the stream, not the first
    "flush_before_write",               # the flush entry precedes the write one
    "terminator_crlf",                  # the two stored bytes are a carriage return pair
    "gate_off_runs_body",               # a zero gate still formats and writes
    "cookie_not_xored",                 # the cookie slot keeps the raw value
    "saved_slots_not_stored",           # the three saved frame words stay planted filler
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2_GAME_EXE")
                              or Path(emu.data_path()) / "bin" / "game.exe")
    if not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cookie_value = machine.r32(COOKIE_IAT)
    term_bytes = bytes(machine.read(TERM_GLOBAL, 2))
    message = check(options.seed, options.count, machine, rig,
                    cookie_value, term_bytes)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(options.seed, options.count, machine, rig,
                            cookie_value, term_bytes, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":

    main()