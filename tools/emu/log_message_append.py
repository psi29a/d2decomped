# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00410340 (log_message_append) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python log_message_append.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00410340

`FUN_00410340` (0x410340..0x410539) is the log queue entry log-record.md:79
names and log-manager.md:7 leaves to unnamed-frontier.md. `XrefsTo 0x410340`
on 2026-12-18 lists five call sites, each a log writer: `0041064a` in
`log_printf`, `004106a1` in `log_printf_to`, `004106f1` in `FUN_004106b0`,
`00410737` in `log_record_value` and `0041077e` in `FUN_00410740`.

    fastcall + three stack words, ret 0xc
    ECX        the tag string the record is filed under
    EDX        the writer's flag (1 for the printf family, 0 for the value one)
    [ebp+0x8]  newline   append "\n" to the formatted text when it is 1
    [ebp+0xc]  format    the printf format
    [ebp+0x10] va        the va_list

    if [0x75e830] != 0 or [0x75d2ec] == 0: skip the body
    FUN_00682f22(buffer, 0x1000, format, va)      ; the CRT vsnprintf
    buffer[0xfff] = 0                             ; the frame's last byte
    if newline == 1: FUN_00413800(buffer, "\n", 0x1000)
    size = strlen(tag) + 1 + strlen(buffer) + 1
    EnterCriticalSection(0x75e838)
    record = FUN_0040ff40(0, size, 0)             ; size + 0x24 bytes, links cleared
    LeaveCriticalSection(0x75e838)
    [record+0x08] = size + 0x24
    [record+0x0c] = 1
    [record+0x10] = (flag == 1)
    GetLocalTime(record + 0x14)                   ; the import at 0x6cc1d4
    FUN_004135d0(record + 0x24, tag, size)
    FUN_004135d0(record + 0x24 + strlen(tag) + 1, buffer, size)
    EnterCriticalSection(0x75e838); the unlink block at 0x4104be reads the
      two link dwords FUN_0040ff40 just cleared, so it does not run
    [record+0x00] = tail; [record+0x04] = [tail+0x04]
    [tail+0x04] = record; [0x75e86c] = record
    [0x75d140] += 1; [0x75d144] += size + 0x24
    LeaveCriticalSection(0x75e838)

The record is a `Message@LogManager` (log-manager.md, "The message list"):
`FUN_0040ff40` allocates `size + 0x24` bytes through `SMemAlloc` and clears
its two Storm list dwords, so the unlink block the compiler left in the body
has nothing to unlink. The tag and the formatted text follow the 0x24-byte
header, the header's +0x08 holding the record's own length and +0x14 the
SYSTEMTIME the import fills. `FUN_004135d0` copies a string and its NUL and
leaves the bytes past it alone; `FUN_00413750` is strlen and `FUN_00413800`
the bounded append.

The rig keeps the queue's globals installed (the shutdown word, the up word,
the tail pointer and the two counters), one tail node whose next word points
at a second node, and allocates the tag, the format, the va_list and the
record block per case. The CRT vsnprintf, `SMemAlloc` and
`__security_check_cookie` are hooked and the three imports above are answered
by the rig; `FUN_0040ff40`, the two string copies, the append, strlen,
`__chkstk` and the cookie stack probe run as game.exe wrote them. The
observables are the recorded calls, the record block, the tail's next word,
the queue head, the two counters, ESP and EIP.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x410340
NAME = "log_message_append"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
VSNPRINTF = 0x682F22           # the CRT vsnprintf, hooked: (dst, size, format, va)
MEM_ALLOC = 0x413020           # SMemAlloc(size, file, line, flags), ret 0x10
COOKIE_CHECK = 0x681A48        # __security_check_cookie, hooked
ENTER_SLOT = 0x6CC218          # the import pointer, EnterCriticalSection
LEAVE_SLOT = 0x6CC214          # the import pointer, LeaveCriticalSection
TIME_SLOT = 0x6CC1D4           # the import pointer, GetLocalTime
SHUTDOWN = 0x75E830            # the log thread is stopping
QUEUE_UP = 0x75D2EC            # the queue is initialised
QUEUE_HEAD = 0x75E86C          # the last record handed to the log thread
SECTION = 0x75E838             # the queue's critical section
MESSAGE_COUNT = 0x75D140       # records queued
MESSAGE_BYTES = 0x75D144       # bytes queued
MESSAGE_TAG = 0x708124         # SMemAlloc's tag string
MEM_LINE = -2                  # SMemAlloc's line word
MEM_FLAGS = 8                  # the flag FUN_0040ff40 ORs in
HEADER = 0x24                  # the record's header
SIZE_WORD = 0x8
COUNT_WORD = 0xC
FLAG_WORD = 0x10
TIME_WORD = 0x14
TEXT_OFFSET = 0x24
BUFFER_SIZE = 0x1000
COOKIE = 0x749DE0              # the security cookie the epilogue checks
COOKIE_ANSWER = 0x5A5A5A5A     # what the hooked check answers
NEWLINE = 1
LIMIT = 400000
M32 = 0xFFFFFFFF
KEYS = ("calls", "record", "queue", "counts", "esp", "eip")


def put32(image, offset, value):
    """One dword of the model's record image."""
    image[offset:offset + 4] = struct.pack("<I", value & M32)


def copy_string(text, limit):
    """FUN_004135d0: the string cut at `limit` bytes, then its NUL."""
    return (text[:limit - 1] + b"\0") if limit > 0 else b""


def text_size(tag, body, mutation):
    """The size the body passes to FUN_0040ff40: the tag and the text, each
    with its NUL."""
    if mutation == "size_tag_dropped":
        return len(body) + 1
    if mutation == "size_plus_one_dropped":
        return len(tag) + len(body)
    if mutation == "size_text_dropped":
        return len(tag) + 1
    return len(tag) + 1 + len(body) + 1


def parse(case, mutation, rig):
    """The model: the recorded calls, the record image, the queue and the counters."""
    (newline, text, tag, flag, stamp, shutdown, up, count0, total0) = case
    calls = []
    record = None
    tail_next = rig.tail_next
    head = rig.tail
    counts = (count0 & M32, total0 & M32)

    def finish():
        return {"calls": tuple(calls), "record": record, "queue": (tail_next, head),
                "counts": counts, "esp": None, "eip": None}

    def skipped():
        calls.append(("cookie", (rig.cookie,)))
        return finish()

    if mutation != "gate_shutdown_dropped" and shutdown != 0:
        return skipped()
    if mutation == "gate_shutdown_inverted" and shutdown == 0:
        return skipped()
    if mutation != "gate_up_dropped" and up == 0:
        return skipped()

    added = b"" if mutation == "newline_dropped" else (
        b"\n" if (newline == NEWLINE or mutation == "newline_always") else b"")
    body = bytes(text) + added
    size = text_size(tag, body, mutation)

    width = BUFFER_SIZE - 1 if mutation == "fmt_size_dropped" else BUFFER_SIZE
    va = 0 if mutation == "fmt_va_dropped" else rig.varargs
    calls.append(("vsnprintf", (rig.dst, width, rig.format, va)))
    if mutation != "first_enter_dropped":
        calls.append(("enter", (SECTION,)))
    line = 0 if mutation == "alloc_line_dropped" else (MEM_LINE & M32)
    flags = 0 if mutation == "alloc_flags_dropped" else MEM_FLAGS
    if mutation == "alloc_size_dropped":
        calls.append(("smemalloc", (size, size, MESSAGE_TAG, line, flags)))
    else:
        calls.append(("smemalloc", (size + HEADER, size + HEADER, MESSAGE_TAG,
                                    line, flags)))
    if mutation != "first_leave_dropped":
        calls.append(("leave", (SECTION,)))
    if mutation == "flag_word_inverted":
        flag_word = 0 if flag == NEWLINE else NEWLINE
    elif mutation == "flag_word_dropped":
        flag_word = 0
    else:
        flag_word = NEWLINE if flag == NEWLINE else 0
    at = rig.record + (TIME_WORD - 4 if mutation == "time_offset_wrong" else TIME_WORD)
    if mutation != "time_call_dropped":
        calls.append(("ltime", (at,)))
    if mutation != "second_enter_dropped":
        calls.append(("enter", (SECTION,)))
    if mutation != "second_leave_dropped":
        calls.append(("leave", (SECTION,)))
    calls.append(("cookie", (rig.cookie,)))

    total = TEXT_OFFSET + len(tag) + 1 + size
    image = bytearray(total)
    put32(image, 0, 0 if mutation == "node_prev_dropped" else rig.tail)
    put32(image, 4, 0 if mutation == "node_next_dropped" else rig.tail_next)
    if mutation == "end_word_dropped":
        pass
    elif mutation == "end_word_text_dropped":
        put32(image, SIZE_WORD, size)
    else:
        put32(image, SIZE_WORD, size + HEADER)
    if mutation != "count_word_dropped":
        put32(image, COUNT_WORD, 1)
    put32(image, FLAG_WORD, flag_word)
    if mutation != "time_call_dropped":
        at = TIME_WORD - 4 if mutation == "time_offset_wrong" else TIME_WORD
        image[at:at + 16] = struct.pack("<8H", *stamp)
    if mutation != "tag_copy_dropped":
        chunk = copy_string(tag, size)
        image[TEXT_OFFSET:TEXT_OFFSET + len(chunk)] = chunk
    if mutation != "text_copy_dropped":
        start = TEXT_OFFSET + len(tag) + 1
        if mutation == "text_offset_wrong":
            start = TEXT_OFFSET + len(tag)
        elif mutation == "text_offset_dropped":
            start = TEXT_OFFSET
        chunk = copy_string(body, size)
        image[start:start + len(chunk)] = chunk

    tail_next = rig.record
    head = rig.record
    if mutation == "head_store_dropped":
        head = rig.tail
    if mutation != "count_not_bumped":
        counts = ((count0 + 1) & M32, counts[1])
    if mutation == "bytes_not_added":
        pass
    elif mutation == "bytes_add_text":
        counts = (counts[0], (total0 + len(body) + 1) & M32)
    else:
        counts = (counts[0], (total0 + size + HEADER) & M32)
    if mutation == "tail_next_dropped":
        tail_next = rig.tail_next
    record = bytes(image)
    return finish()


class Rig:
    """The emulated game with the queue's globals installed and the writer's
    helpers answered. `FUN_0040ff40`, the string copies, the append and strlen
    run for real on a record block the rig hands out."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        self.cookie = machine.r32(COOKIE)
        self.calls = []
        self.record = 0
        self.record_len = 0
        self.record_seen = False
        self.dst = 0
        self.format = 0
        self.varargs = 0
        self.tag = 0
        self.text = b""
        self.stamp = (0,) * 8
        self.tail = machine.alloc(0x40)
        self.tail_next = machine.alloc(0x40)
        machine.hook(VSNPRINTF, self.on_format, 0)
        machine.hook(MEM_ALLOC, self.on_alloc, 4)
        machine.hook(COOKIE_CHECK, self.on_cookie, 0)
        for slot, name in ((ENTER_SLOT, "enter"), (LEAVE_SLOT, "leave")):
            stub = machine.r32(slot)
            machine.slots[stub] = (machine.slots[stub][0], self.critical(name))
        stub = machine.r32(TIME_SLOT)
        machine.slots[stub] = ("GetLocalTime", self.on_time)
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000

    def critical(self, name):
        def handler(machine):
            self.calls.append((name, (machine.arg(0),)))
            return (0, 1)
        return handler

    def on_format(self, machine):
        self.dst = machine.arg(0)
        self.calls.append(("vsnprintf", (self.dst, machine.arg(1),
                                         machine.arg(2), machine.arg(3))))
        machine.mu.mem_write(self.dst, self.text + b"\0")
        return len(self.text)

    def on_alloc(self, machine):
        self.calls.append(("smemalloc", (machine.mu.reg_read(UC_X86_REG_ECX),
                                         machine.arg(0), machine.arg(1),
                                         machine.arg(2), machine.arg(3))))
        self.record_seen = True
        return self.record

    def on_cookie(self, machine):
        self.calls.append(("cookie", (machine.mu.reg_read(UC_X86_REG_ECX),)))
        return COOKIE_ANSWER

    def on_time(self, machine):
        self.calls.append(("ltime", (machine.arg(0),)))
        machine.mu.mem_write(machine.arg(0), struct.pack("<8H", *self.stamp))
        return (0, 1)

    def install(self, case):
        (newline, text, tag, flag, stamp, shutdown, up, count0, total0) = case
        machine = self.machine
        body = bytes(text) + (b"\n" if newline == NEWLINE else b"")
        self.record_len = TEXT_OFFSET + len(tag) + 1 + (len(tag) + 1 + len(body) + 1)
        self.text = bytes(text)
        self.stamp = stamp
        self.record = machine.alloc(self.record_len + 0x40)
        machine.mu.mem_write(self.record, bytes(self.record_len + 0x40))
        self.format = machine.put(b"%s|%d")
        self.varargs = machine.put(b"\x11\x22\x33\x00")
        self.tag = machine.put(tag + b"\0")
        machine.w32(SHUTDOWN, shutdown)
        machine.w32(QUEUE_UP, up)
        machine.w32(QUEUE_HEAD, self.tail)
        machine.w32(self.tail + 4, self.tail_next)
        machine.w32(MESSAGE_COUNT, count0)
        machine.w32(MESSAGE_BYTES, total0)
        self.calls = []
        self.record_seen = False
        self.dst = 0

    def run(self, case):
        self.install(case)
        (newline, text, tag, flag, stamp, shutdown, up, count0, total0) = case
        self.machine.call(FUNC, newline, self.format, self.varargs,
                          ecx=self.tag, edx=flag, limit=LIMIT)
        machine = self.machine
        return {"calls": tuple(self.calls),
                "record": machine.read(self.record, self.record_len) if self.record_seen else None,
                "queue": (machine.r32(self.tail + 4), machine.r32(QUEUE_HEAD)),
                "counts": (machine.r32(MESSAGE_COUNT), machine.r32(MESSAGE_BYTES)),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


def case(newline=NEWLINE, text=b"hit points 12", tag=b"Src\\LogManager.cpp",
         flag=NEWLINE, stamp=(2026, 12, 6, 18, 14, 5, 52, 123), shutdown=0,
         up=1, count0=3, total0=0x1000):
    return (newline, text, tag, flag, stamp, shutdown, up, count0, total0)


def fixed_cases():
    """The two gates, the newline append, the writer flags, the tag and text
    lengths, the queue counters and a record on a list that already holds one."""
    return [
        case(),                                             # a printf-family record
        case(newline=0),                                    # no appended newline
        case(text=b""),                                     # an empty formatted text
        case(tag=b""),                                      # an empty tag
        case(tag=b"", newline=0),                           # both empty
        case(flag=0),                                       # the value writer's flag
        case(flag=2),                                       # a flag that is not 1
        case(flag=0, newline=0),                            # neither
        case(text=b"x" * 40),                               # a long text
        case(tag=b"UNIT\\Monster.cpp", text=b"type 41"),     # another tag
        case(tag=b"a", text=b"b"),                          # a one-byte tag
        case(count0=0, total0=0),                           # the counters start at 0
        case(count0=M32, total0=M32 - 1),                   # the counters wrap
        case(shutdown=1),                                   # the thread is stopping
        case(up=0),                                         # the queue is down
        case(shutdown=1, up=0),                             # both words set
        case(stamp=(0,) * 8),                               # a zero SYSTEMTIME
        case(stamp=(0xFFFF,) * 8),                          # the SYSTEMTIME's top words
    ]


MUTATIONS = (
    "gate_shutdown_dropped", "gate_shutdown_inverted", "gate_up_dropped",
    "newline_dropped", "newline_always",
    "size_tag_dropped", "size_plus_one_dropped", "size_text_dropped",
    "fmt_size_dropped", "fmt_va_dropped",
    "alloc_size_dropped", "alloc_flags_dropped", "alloc_line_dropped",
    "end_word_dropped", "end_word_text_dropped", "count_word_dropped",
    "flag_word_dropped", "flag_word_inverted",
    "time_call_dropped", "time_offset_wrong",
    "tag_copy_dropped", "text_copy_dropped", "text_offset_wrong",
    "text_offset_dropped",
    "first_enter_dropped", "first_leave_dropped",
    "second_enter_dropped", "second_leave_dropped",
    "node_prev_dropped", "node_next_dropped", "tail_next_dropped",
    "head_store_dropped", "count_not_bumped", "bytes_not_added",
    "bytes_add_text",
)


def random_case(rng):
    """Random newline flags, tags, texts, writer flags, stamps and counters."""
    alphabet = b"ABCXYZ\\_.0123456789"
    return case(
        newline=rng.choice((0, 1)),
        text=bytes(rng.choice(alphabet) for _ in range(rng.randrange(0, 40))),
        tag=bytes(rng.choice(alphabet) for _ in range(rng.randrange(0, 24))),
        flag=rng.choice((0, 1, 1, 2, 0x7F)),
        stamp=tuple(rng.randrange(0, 0x10000) for _ in range(8)),
        shutdown=rng.choice((0, 0, 0, 0, 1)),
        up=rng.choice((1, 1, 1, 1, 0)),
        count0=rng.getrandbits(32), total0=rng.getrandbits(32))


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "record" and got is not None and want is not None:
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return (f"byte {index} (word {index // 4}): "
                        f"got={left if left is None else hex(left)} "
                        f"want={right if right is None else hex(right)}")
    if key == "calls":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"call {index}: got={left!r} want={right!r}"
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
        if got["record"] is not None and got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip={got['eip']:08x}")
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