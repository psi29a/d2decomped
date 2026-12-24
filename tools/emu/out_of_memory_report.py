# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x409020 out-of-memory report of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python out_of_memory_report.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00409020

`FUN_00409020` (0x409020..0x4091a1, plain RET) takes a format word at [EBP+8]
and its arguments above it — the va_list is the address of [EBP+0xc], so the
callers clean their words up themselves. The body formats that message with
the formatted-write wrapper at 0x682da1 into a frame buffer at FRAME-0x1024,
then logs, through log_printf_to (FUN_00410660, the empty-string log id
0x6cc837): a run of 56 dashes, "ERROR: Out of memory!", the message under
"%s", and after one stdcall GlobalMemoryStatus into FRAME-0x44 six labelled
lines whose values pass through FUN_00411540 (a comma-grouping unsigned
formatter, RET 8, the destination word back in EAX) over the six memory-status
fields; it ends with one more empty-message line and the usual cookie exchange.
The MEMORYSTATUS block sits at FRAME-0x1044 directly under the message buffer,
and __alloca_probe saves the incoming ECX at [FRAME-8], inside the last four
bytes of the destination slot. Each helper is hooked here: the wrapper leaves
its three words for the caller's ADD ESP, log_printf_to is cdecl, and the hook
caller's ADD ESP, log_printf_to is cdecl, and the hook stack counts mirror the
measured forms (0, 0 and 2). The six conversions reuse one 32-byte
destination at FRAME-0x24, so the frame model replays each write over the
previous one. `--mutation-check` plants one defect at a time in the model and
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


FUNC = 0x409020
NAME = "out_of_memory_report"
VSPRINTF = 0x682DA1                           # the message wrapper, caller keeps three words
LOGTO = 0x410660                              # log_printf_to: id, format, then the format's words
FMT8 = 0x411540                               # comma formatter: ECX dst, EDX width, RET 8
COOKIE_FN = 0x681A48                          # __security_check_cookie, plain RET
GMS_IAT = 0x6CC1F4                            # the GlobalMemoryStatus IAT word, stdcall one word
COOKIE_GLOBAL = 0x749DE0                      # __security_cookie's value
WINDOW_OFF = 0x1044                           # the observed window starts at FRAME - WINDOW_OFF
WINDOW_SIZE = 0x1044                          # ... and ends at [FRAME, so the canary is inside
STATUS_WIN = 0                                # the MEMORYSTATUS block: the window's first words
TEXT_WIN = 0x20                               # the message buffer sits at FRAME-0x1024
DST_WIN = 0x1020                              # the conversion destination sits at FRAME-0x24
PROBE_SAVE_WIN = 0x103C                       # __alloca_probe saves the incoming ECX at [FRAME-8]
CANARY_WIN = 0x1040                           # the cookie slot is [FRAME-4]
LABELS = (                                    # the six labelled lines, image order
    b"total physical:     %s",
    b"available physical: %s",
    b"total page:         %s",
    b"available page:     %s",
    b"total virtual:      %s",
    b"available virtual:  %s",
)
SEPARATOR = b"-" * 56                         # the image holds 56 of them at 0x6cd454
OOM_LINE = "ERROR: Out of memory!"
USER_FMT = "%s"                               # the message line's format, at 0x6ffc58
ID_EMPTY = ""                                 # the log id and the final message are the empty string
COOKIE_RET = 0x5A5A5A5A                       # what the cookie hook answers with
IN_EBX = 0x1A1A_1A1A                          # the incoming EBX/ECX/ESI/EDI, restored untouched
IN_ECX = 0x1357_9BDB                          # the incoming ECX, which the probe saves at [FRAME-8]
IN_ESI = 0x2B2B_2B2B
IN_EDI = 0x3C3C_3C3C
ALPHABET = "abcdefghijkmnopqrstuvwxyz0123456789 .,;:-_=+*/<>?"
CHUNKS = (b"pool", b"block", b"= ", b": ", b"(", b")", b" at ", b" size ",
          b"tag", b"code", b"count ", b"[", b"]")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def u32(value):
    return value & 0xFFFF_FFFF


def plant_pattern(seed, size):
    """The filler planted under the frame before each run."""
    return bytes(((i * 13 + seed) & 0x7F) | 0x80 for i in range(size))


def format_value(value, width):
    """FUN_00411540's answer as a string: the digits least-significant first
    with a comma after each group of three, reversed into place; a value of
    zero leaves the empty string; a run past width-1 slots fills with stars."""
    if width > 0x20:
        width = 0x20
    if value == 0:
        return ""
    scratch = []
    rest = value
    group = 0
    cursor = 0
    while True:
        if cursor >= width - 1:               # the overflow branch replaces each digit
            return "*" * (width - 1)
        rest, digit = divmod(rest, 10)
        scratch.append(chr(digit + 0x30))
        cursor += 1
        group += 1
        if group == 3:
            if rest == 0:
                break
            scratch.append(",")
            cursor += 1
            group = 0
        if rest == 0:
            break
    return "".join(reversed(scratch))


def group_by(value, step):
    """The comma formatter generalised to a different group width."""
    if value == 0:
        return ""
    text = str(u32(value))
    parts = []
    while len(text) > step:
        parts.append(text[-step:])
        text = text[:-step]
    parts.append(text)
    return ",".join(reversed(parts))


def scan_conversions(fmts):
    """The conversion characters of a format, in order; "%%" consumes no word.
    Flags and widths are accepted and skipped."""
    kinds = []
    i = 0
    while i < len(fmts):
        if fmts[i] != 0x25:
            i += 1
            continue
        i += 1
        while i < len(fmts) and fmts[i] in b"+-#0 ':":
            i += 1
        while i < len(fmts) and 0x30 <= fmts[i] <= 0x39:
            i += 1
        if i >= len(fmts):
            raise ValueError("format ends on a partial conversion")
        kind = chr(fmts[i])
        if kind not in "sdu%":
            raise ValueError(f"unsupported conversion {kind!r}")
        kinds.append(kind)
        i += 1
    return kinds


def predict_message(fmts, args, mutation):
    """The model's own reading of the format over the case's arguments — the
    hook side formats from memory instead, so agreement is a real check."""
    out = bytearray()
    at = 0
    i = 0
    while i < len(fmts):
        if fmts[i] != 0x25:
            out.append(fmts[i])
            i += 1
            continue
        i += 1
        while i < len(fmts) and fmts[i] in b"+-#0 ':":
            i += 1
        while i < len(fmts) and 0x30 <= fmts[i] <= 0x39:
            i += 1
        kind = chr(fmts[i])
        if kind == "%":
            out.append(0x25)
            i += 1
            continue
        spec_kind, spec_value = args[at]
        at += 1
        if kind == "s":
            out += spec_value
        elif kind == "d":
            word = u32(spec_value)
            if mutation == "message_d_unsigned":
                out += str(word).encode()
            else:
                out += str(struct.unpack("<i", struct.pack("<I", word))[0]).encode()
        else:
            out += str(u32(spec_value)).encode()
        i += 1
    return bytes(out)


def fixed_cases():
    """Shapes over both message kinds, the empty message and the field extremes."""
    return [
        dict(index=0, fmt=b"(1) Pool Blocks overflowed at %d", args=[("int", 42)],
             status=(32, 0x5A, 0x0800_0000, 0x0400_0000, 0x0C00_0000,
                     0x0600_0000, 0x0A00_0000, 0x0200_0000),
             note="the pool_block_add failure message"),
        dict(index=1, fmt=b"Insufficient pre-allocated pool systems", args=[],
             status=(32, 7, 0x1000_0000, 0x2000_0000, 0x3000_0000,
                     0x4000_0000, 0x5000_0000, 0x6000_0000),
             note="the pool_system_create ceiling message, no arguments"),
        dict(index=2, fmt=b"%s%s%s",
             args=[("str", b"alpha"), ("str", b"bravo gamma"), ("str", b"")],
             status=(32, 1, 0xFFFF_FFFF, 0x8000_0000, 0x7FFF_FFFF,
                     0x8000_0001, 1, 0),
             note="three strings back to back, two of them high-bit and zero"),
        dict(index=3, fmt=b"vals %d %u %d %u",
             args=[("int", 0xFFFF_FFFF), ("int", 0x8000_0001), ("int", 0), ("int", 0x7FFF_FFFF)],
             status=(32, 2, 0xDEAD_BEEF, 0xFEED_FACE, 0x0000_FFFF,
                     0xFFFF_0000, 0x0000_FF80, 0x8000_007F),
             note="signed and unsigned words of many shapes"),
        dict(index=4, fmt=b"pct 50%% done by %s", args=[("str", b"the timer")],
             status=(32, 3, 0, 0, 0, 0, 0, 0),
             note="a doubled percent and six zero fields"),
        dict(index=5, fmt=b"", args=[],
             status=(32, 4, 1, 2, 3, 4, 5, 6),
             note="the empty message with tiny fields"),
        dict(index=6, fmt=b"the pre-allocated block list ran dry while inserting entry nine into "
                          b"a table whose capacity word still reads eight and whose free list "
                          b"head points one past the last slot of the exhausted section",
             args=[], status=(32, 5, 0xFFFF_FFFF, 0xFFFF_FFFF, 0xFFFF_FFFF,
                              0xFFFF_FFFF, 0xFFFF_FFFF, 0xFFFF_FFFF),
             note="a long literal message and ones-pattern fields"),
        dict(index=7, fmt=b"a %d b %s c %u d %% e",
             args=[("int", 0xFFFFFFFB), ("str", b"x"), ("int", 0x1234)],
             status=(32, 6, 0x9ABC_DEF0, 1, 0x2, 0xFFFF_FFFF, 0x8000_0000, 0x7FFFFFFF),
             note="a negative word, a pointer and the doubled percent at the end"),
        dict(index=8, fmt=b"%%", args=[], status=(32, 9, 5, 10, 15, 20, 25, 30),
             note="the whole message is one escaped percent"),
    ]


def random_str(rng):
    length = rng.randrange(0, 33)
    return ("str", "".join(rng.choice(ALPHABET) for _ in range(length)).encode())


def random_int(rng):
    extremes = (0, 1, 0xFFFF_FFFF, 0x8000_0000, 0x7FFF_FFFF, 0xFFFF_FFF0, 0x8000_0001)
    if rng.random() < 0.25:
        return ("int", rng.choice(extremes))
    return ("int", rng.getrandbits(32))


def random_case(rng, index):
    kinds = [rng.choice("sdu%%") for _ in range(rng.randrange(1, 5))]
    fmt = bytearray()
    args = []
    for kind in kinds:
        if rng.random() < 0.6:
            fmt += rng.choice(CHUNKS)
        if kind == "%":
            fmt += b"%%"
        else:
            fmt += ("%" + kind).encode()
            args.append(random_str(rng) if kind == "s" else random_int(rng))
    if rng.random() < 0.5:
        fmt += rng.choice(CHUNKS)
    status = [rng.getrandbits(32) for _ in range(2)]
    status += [rng.choice((rng.getrandbits(32), rng.getrandbits(16), 0, 0xFFFF_FFFF))
               for _ in range(6)]
    return dict(index=index, fmt=bytes(fmt), args=args, status=tuple(status), note="random")


def expected_log(frame, cookie_value, user_text, strings, mutation):
    """The call sequence the run should log for one case."""
    dst_label_values = list(strings)
    entries = [
        ("LOG", ID_EMPTY, SEPARATOR.decode()),
        ("LOG", ID_EMPTY, OOM_LINE),
        ("LOG", ID_EMPTY, USER_FMT, user_text),
        ("GMS", u32(frame - WINDOW_OFF)),
    ]
    if mutation == "user_line_first":
        entries[1], entries[2] = entries[2], entries[1]
    if mutation == "user_line_dropped":
        del entries[2]
    labels = list(LABELS)
    if mutation == "labels_tail_swapped":
        labels[-2], labels[-1] = labels[-1], labels[-2]
    for label, value in zip(labels, dst_label_values, strict=True):
        entries.append(("LOG", ID_EMPTY, label.decode(), value))
    final = SEPARATOR.decode() if mutation == "final_line_is_separator" else ""
    entries.append(("LOG", ID_EMPTY, final))
    if mutation != "cookie_entry_missing":
        cookie = u32(frame) if mutation == "cookie_entry_is_frame" else u32(cookie_value)
        entries.append(("COOKIE", cookie))
    return tuple(tuple(entry) for entry in entries)


def expected_frame(case, frame, cookie_value, status_bytes, user_text, strings, mutation):
    """The 0x1048 bytes under the frame: planted filler plus what the call writes."""
    img = bytearray(plant_pattern(case["index"], WINDOW_SIZE))
    text = user_text.encode("latin-1") + b"\0"
    img[TEXT_WIN:TEXT_WIN + len(text)] = text
    canary = u32(cookie_value) if mutation == "canary_slot_raw_cookie" \
        else u32(cookie_value ^ frame)
    img[CANARY_WIN:CANARY_WIN + 4] = struct.pack("<I", canary)
    if mutation != "probe_save_not_modeled":
        img[PROBE_SAVE_WIN:PROBE_SAVE_WIN + 4] = struct.pack("<I", u32(IN_ECX))
    img[STATUS_WIN:len(status_bytes)] = status_bytes
    # the six conversions share one destination; each write lands over the previous,
    # and whatever no string covers keeps the planted filler
    for value in strings:
        chunk = value.encode("latin-1") + b"\0"
        img[DST_WIN:DST_WIN + len(chunk)] = chunk
    return bytes(img)


def simulate(case, frame, cookie_value, status_bytes, user_text, strings, mutation):
    registers = {
        "eax": COOKIE_RET,
        "ecx": u32(cookie_value ^ frame) if mutation == "final_ecx_is_stored" else u32(cookie_value),
        "edx": 0x20,
        "ebx": IN_EBX, "esi": IN_ESI, "edi": IN_EDI,
    }
    return {"log": expected_log(frame, cookie_value, user_text, strings, mutation),
            "frame": expected_frame(case, frame, cookie_value, status_bytes,
                                    user_text, strings, mutation),
            "registers": registers}


def plant(machine, case):
    """Resolve one case into machine memory: the format and its argument words."""
    words = [machine.put(case["fmt"] + b"\0")]
    for kind, value in case["args"]:
        if kind == "str":
            words.append(machine.put(value + b"\0"))
        else:
            words.append(u32(value))
    return words


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}"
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


def run_case(machine, rig, case, cookie_value, mutation):
    """Resolve and run one case, then compare the run with the model."""
    words = plant(machine, case)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (len(words) + 1)
    frame = entry_sp - 4                       # EBP once the prologue has pushed it
    machine.mu.mem_write(frame - WINDOW_OFF, plant_pattern(case["index"], WINDOW_SIZE))
    status_bytes = struct.pack("<8I", *[u32(word) for word in case["status"]])
    kinds = scan_conversions(case["fmt"])
    consuming = sum(1 for kind in kinds if kind != "%")
    if consuming != len(case["args"]):
        raise ValueError(f"case {case['index']}: format consumes {consuming}, arguments give {len(case['args'])}")
    rig.arm(status_bytes)
    machine.call(FUNC, *words, ecx=IN_ECX, regs={"ebx": IN_EBX, "esi": IN_ESI, "edi": IN_EDI},
                 limit=200_000)
    got_log = tuple(tuple(entry) for entry in rig.log)
    got_frame = bytes(machine.read(frame - WINDOW_OFF, WINDOW_SIZE))
    got_regs = {name: u32(machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                for name in ("eax", "ecx", "edx", "ebx", "esi", "edi")}
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    rig.log.clear()

    user_text = predict_message(case["fmt"], case["args"], mutation).decode("latin-1")
    if len(user_text.encode("latin-1")) >= 0xFF0:   # the buffer ends where the destination starts
        raise ValueError(f"case {case['index']}: message overflows the buffer")
    fields = case["status"][2:8]
    if mutation == "gms_field_offset_shifted":
        fields = case["status"][1:7]
    if mutation == "fields_rotate_one":
        strings = [format_value(v, 32) for v in fields]
        strings = strings[1:] + strings[:1]
    elif mutation == "commas_dropped":
        strings = [format_value(v, 32).replace(",", "") for v in fields]
    elif mutation == "comma_group_of_two":
        strings = [group_by(v, 2) for v in fields]
    elif mutation == "fields_signed_no_commas":
        strings = [str(struct.unpack("<i", struct.pack("<I", u32(v)))[0]) if v >= 0x8000_0000
                   else format_value(v, 32) for v in fields]
    elif mutation == "zero_field_renders_zero":
        strings = ["0" if v == 0 else format_value(v, 32) for v in fields]
    else:
        strings = [format_value(v, 32) for v in fields]
    want = simulate(case, frame, cookie_value, status_bytes, user_text, strings, mutation)
    note = f"case {case['index']} ({case['note']})"
    if got_log != want["log"]:
        return f"{note}: log — {describe('log', got_log, want['log'])}"
    if got_frame != want["frame"]:
        return f"{note}: frame — {describe('frame', got_frame, want['frame'])}"
    for name in want["registers"]:
        if got_regs[name] != want["registers"][name]:
            return f"{note}: registers — {describe('registers', got_regs, want['registers'])}"
    if esp != entry_sp + 4:                   # the plain RET pops its own return word
        return f"{note}: final ESP is 0x{esp:08x}, want 0x{entry_sp + 4:08x}"
    return None


class Rig:
    """One emulator with the five callees replaced and their answers scripted."""

    def __init__(self, machine):
        self.m = machine
        self.log = []
        self.status_bytes = b""
        stub = machine.r32(GMS_IAT)
        machine.slots[stub] = ("GlobalMemoryStatus", self.on_gms)
        for addr, handler, nstack in ((VSPRINTF, self.on_vsprintf, 0), (LOGTO, self.on_logto, 0),
                                      (FMT8, self.on_fmt8, 2), (COOKIE_FN, self.on_cookie, 0)):
            machine.hook(addr, handler, nstack)

    def arm(self, status_bytes):
        self.status_bytes = status_bytes

    def on_gms(self, e):
        """GlobalMemoryStatus: the block it was handed and the eight words to leave."""
        dst = u32(e.arg(0))
        self.log.append(("GMS", dst))
        e.mu.mem_write(dst, self.status_bytes)
        return (1, 1)                           # stdcall: the callee pops its word

    def on_vsprintf(self, e):
        """The message wrapper: format, va_list and the buffer to fill."""
        buf, fmt_ptr, va = u32(e.arg(0)), u32(e.arg(1)), u32(e.arg(2))
        fmts = self.m.cstr(fmt_ptr).encode("latin-1")
        count = sum(1 for kind in scan_conversions(fmts) if kind != "%")
        words = [u32(self.m.r32(va + 4 * k)) for k in range(count)]
        text = vsprintf_text(fmts, words, self.m.cstr)
        e.mu.mem_write(buf, text + b"\0")
        return len(text)

    def on_logto(self, e):
        """log_printf_to: the id and format strings, then the format's words."""
        fmts = self.m.cstr(u32(e.arg(1))).encode("latin-1")
        values = []
        for kind in scan_conversions(fmts):
            word = u32(e.arg(2 + len(values)))
            if kind == "s" and 0x4000_0000 <= word < 0x8000_0000:
                values.append(self.m.cstr(word))
            else:
                values.append(word)
        self.log.append(("LOG", self.m.cstr(u32(e.arg(0))), fmts.decode("latin-1"), *values))
        return 0

    def on_fmt8(self, e):
        """The comma formatter: it writes the destination and answers that pointer."""
        dst = u32(e.mu.reg_read(x86_const.UC_X86_REG_ECX))
        width = u32(e.mu.reg_read(x86_const.UC_X86_REG_EDX))
        lo, hi = u32(e.arg(0)), u32(e.arg(1))
        text = format_value((hi << 32) | lo, width)
        e.mu.mem_write(dst, text.encode("latin-1") + b"\0")
        return dst

    def on_cookie(self, e):
        self.log.append(("COOKIE", u32(e.mu.reg_read(x86_const.UC_X86_REG_ECX))))
        return COOKIE_RET


def vsprintf_text(fmts, words, text_of):
    """What the message buffer receives from memory: literal runs, "%%", "%s",
    "%d" and "%u"; a string word is read through text_of."""
    out = bytearray()
    at = 0
    i = 0
    while i < len(fmts):
        if fmts[i] != 0x25:
            out.append(fmts[i])
            i += 1
            continue
        i += 1
        while i < len(fmts) and fmts[i] in b"+-#0 ':":
            i += 1
        while i < len(fmts) and 0x30 <= fmts[i] <= 0x39:
            i += 1
        kind = chr(fmts[i])
        if kind == "%":
            out.append(0x25)
            i += 1
            continue
        word = u32(words[at])
        at += 1
        if kind == "s":
            out += text_of(word).encode("latin-1")
        elif kind == "d":
            out += str(struct.unpack("<i", struct.pack("<I", word))[0]).encode()
        else:
            out += str(word).encode()
        i += 1
    return bytes(out)


def check(seed, count, machine, rig, cookie_value, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng, len(cases)))
    for case in cases:
        message = run_case(machine, rig, case, cookie_value, mutation)
        if message:
            return message
    return None


MUTATIONS = (
    "labels_tail_swapped",              # the two virtual lines trade their labels
    "fields_rotate_one",                # the field values reach one line later
    "commas_dropped",                   # the grouping commas disappear
    "comma_group_of_two",               # the groups are two digits wide
    "fields_signed_no_commas",          # a high-bit field renders as a signed plain decimal
    "zero_field_renders_zero",          # a zero field renders "0" instead of nothing
    "user_line_first",                  # the message line precedes the ERROR line
    "user_line_dropped",                # the message line is missing
    "final_line_is_separator",          # the closing empty line is another dash run
    "cookie_entry_is_frame",            # the cookie entry carries the frame pointer
    "cookie_entry_missing",             # the closing cookie exchange goes unlogged
    "message_d_unsigned",               # a %d argument renders unsigned in the model
    "gms_field_offset_shifted",         # the fields read one word earlier in the block
    "canary_slot_raw_cookie",           # the canary slot keeps the raw cookie value
    "final_ecx_is_stored",              # the final ECX keeps the stored, XORed cookie
    "probe_save_not_modeled",           # the probe's saved incoming ECX stays filler in the model
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261221)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cookie_value = machine.r32(COOKIE_GLOBAL)
    message = check(options.seed, options.count, machine, rig, cookie_value)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(options.seed, options.count, machine, rig, cookie_value, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":

    main()