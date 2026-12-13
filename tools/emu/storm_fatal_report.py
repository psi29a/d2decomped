# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0041d160 (storm_fatal_report) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python storm_fatal_report.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041d160

FUN_0041d160 is Storm's formatted fatal report. It takes a format string and
the area its arguments follow on the stack (cdecl; the two words the disassembly
reads are the format at [EBP+8] and the argument area at [EBP+0xc]). Under
Storm's error lock (FUN_0041c1a0 in, FUN_0041c1e0 out) it asks
GetCurrentThreadId and compares the answer with the thread at 0x7790c8, the
word `FUN_0041c2c0` keeps beside the pair at 0x7790c0/0x7790c4. When the two
read equal it keeps that pair and clears the three dwords at 0x7790c0 through
the memset wrapper FUN_0041d300; otherwise it keeps a pair of zeros. Then it
formats the text into a 1024-byte local at [EBP-0x404] through the CRT call at
0x682da1, reports error 0x85100084 with the pair, that text and the words 0
and 1 through FUN_0041caf0, and ends the process with ExitProcess(1). The six
report arguments are pushed onto the frame's own locals: the first push covers
the buffer's leading dword with the literal 1, so the text the report reads
starts with that word and the string ends at the NUL behind it. The process
ends, so the call carries no answer: the exit code is the last event.
`XrefsTo 0x41d160` on 2026-12-13 lists no reference, call or data.

The oracle hooks the lock, the clear, the formatter, the report and the two
imports, and compares the whole call log: the pointers handed to the formatter
and the text it writes there, the pair the report receives, the report's code
and tail words, and the exit code. The cookie frame is not claimed here: the
function stores [0x749de0] ^ EBP at [EBP-0x4] and runs no check before the
process ends.
"""
import argparse
import hashlib
import os
import random
import struct
from collections import namedtuple
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41D160
LOCK_ENTER = 0x41C1A0        # Storm's error lock, taken
LOCK_EXIT = 0x41C1E0         # Storm's error lock, released
CLEAR = 0x41D300             # the memset wrapper (destination, count), ret 8
FORMAT = 0x682DA1            # the CRT formatter (buffer, format, arguments)
REPORT = 0x41CAF0            # the fatal report, six stack words
THREAD_ID_IAT = 0x6CC20C     # GetCurrentThreadId
EXIT_IAT = 0x6CC2E0          # ExitProcess
SAVED_THREAD = 0x7790C8      # the thread FUN_0041c2c0 keeps
PAIR = 0x7790C0              # the two dwords beside it
ERROR_CODE = 0x85100084
TEXT_BYTES = 0x404           # the local the text is formatted into
WORDS = 2                    # the stack words the call reads: format, arguments
LIMIT = 200_000

# machine.call leaves RET_MAGIC plus the two arguments, so PUSH EBP lands EBP
# that base less the return address and the two words
FRAME = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + WORDS) - 4
BUFFER = FRAME - TEXT_BYTES  # the 1024-byte local

MUTATIONS = (
    "thread_compare_inverted",  # the pair is kept when the thread differs
    "thread_compare_missed",    # the pair is kept whatever the thread reads
    "saved_address_wrong",      # the thread compares against 0x7790cc
    "pair_order_swapped",       # ESI takes 0x7790c4 and EDI 0x7790c0
    "pair_base_wrong",          # the pair starts at 0x7790c4
    "lock_enter_missed",        # the error lock is not taken
    "lock_exit_missed",         # the error lock is not released
    "clear_missed",             # the saved pair is not cleared
    "clear_count_wrong",        # the clear covers eight bytes
    "clear_base_wrong",         # the clear starts at 0x7790c4
    "format_args_swapped",      # the formatter's buffer and format traded
    "format_buffer_wrong",      # the text is formatted four bytes below
    "error_code_wrong",         # the report's code is one above
    "report_tail_dropped",      # the report's 0 and 1 go out as 0 and 0
    "text_first_word_kept",     # the formatter's text reaches the report untouched
    "exit_code_wrong",          # the process ends with 0
)

Case = namedtuple("Case", "text thread saved pair format")


class ProcessEnd(RuntimeError):
    """The ExitProcess hook: the process ends and the call never answers."""


def override_import(machine, iat, handler):
    """Swap the handler behind an import's IAT slot; it returns (value, nstack)."""
    slot = machine.r32(iat)
    name, _ = machine.slots[slot]
    machine.slots[slot] = (name, handler)
    return name


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.state = None
        self.format = machine.alloc(32)
        self.arguments = machine.alloc(32)
        machine.hook(LOCK_ENTER, self.on_lock_in, 0)
        machine.hook(LOCK_EXIT, self.on_lock_out, 0)
        machine.hook(CLEAR, self.on_clear, 2)
        machine.hook(FORMAT, self.on_format, 3)
        machine.hook(REPORT, self.on_report, 6)
        override_import(machine, THREAD_ID_IAT, self.on_thread)
        override_import(machine, EXIT_IAT, self.on_exit)

    def on_lock_in(self, current):
        self.events.append(("lock_in",))
        return 0

    def on_lock_out(self, current):
        self.events.append(("lock_out",))
        return 0

    def on_thread(self, current):
        self.events.append(("thread",))
        return (self.state.thread, 0)

    def on_clear(self, current):
        destination, count = current.arg(0), current.arg(1)
        self.events.append(("clear", destination, count))
        current.mu.mem_write(destination, b"\0" * count)
        return destination

    def on_format(self, current):
        buffer, fmt, arguments = current.arg(0), current.arg(1), current.arg(2)
        self.events.append(("format", buffer, fmt, arguments))
        current.mu.mem_write(buffer, self.state.text + b"\0")
        return len(self.state.text)

    def on_report(self, current):
        self.events.append(("report", current.arg(0), current.arg(1), current.arg(2),
                            (current.arg(4), current.arg(5)), current.cstr(current.arg(3))))
        return 0

    def on_exit(self, current):
        self.events.append(("exit", current.arg(0)))
        raise ProcessEnd("the process ends")

    def run(self, case):
        machine = self.machine
        machine.w32(PAIR, case.pair[0])
        machine.w32(PAIR + 4, case.pair[1])
        machine.w32(SAVED_THREAD, case.saved)
        self.events = []
        self.state = case
        try:
            machine.call(ADDR, case.format, 0, limit=LIMIT)
        except ProcessEnd:
            pass
        return list(self.events)


def model(case, mutation):
    """What the call leaves, from the case's inputs alone."""
    compared = model.machine.r32(SAVED_THREAD + 4) if mutation == "saved_address_wrong" else case.saved
    kept = compared == case.thread
    if mutation == "thread_compare_inverted":
        kept = not kept
    if mutation == "thread_compare_missed":
        kept = True
    pair = case.pair
    if mutation == "pair_order_swapped":
        pair = (pair[1], pair[0])
    if mutation == "pair_base_wrong":
        pair = (case.pair[1], case.saved)

    log = []
    if mutation != "lock_enter_missed":
        log.append(("lock_in",))
    log.append(("thread",))
    if kept and mutation != "clear_missed":
        log.append(("clear",
                    PAIR + 4 if mutation == "clear_base_wrong" else PAIR,
                    8 if mutation == "clear_count_wrong" else 0xC))
    if mutation != "lock_exit_missed":
        log.append(("lock_out",))
    buffer = BUFFER - 4 if mutation == "format_buffer_wrong" else BUFFER
    arguments = FRAME + 0xC          # the formatter gets the address of the word after the format
    if mutation == "format_args_swapped":
        log.append(("format", case.format, buffer, arguments))
    else:
        log.append(("format", buffer, case.format, arguments))
    text = case.text if mutation == "text_first_word_kept" else reported_text(case.text)
    log.append(("report",
                0x85100085 if mutation == "error_code_wrong" else ERROR_CODE,
                pair[0] if kept else 0, pair[1] if kept else 0,
                (0, 0) if mutation == "report_tail_dropped" else (0, 1),
                text))
    log.append(("exit", 0 if mutation == "exit_code_wrong" else 1))
    return log


def reported_text(text):
    """What the report reads out of the buffer. The six argument pushes land on the
    frame's locals, and the first of them covers the buffer's leading dword with the
    literal 1, so the string ends at the NUL right behind it."""
    return (struct.pack("<I", 1) + text[4:]).split(b"\0", 1)[0].decode("latin-1")


def compare(number, case, got, want):
    """got is the call log from the real code, want the model's. Raises on a difference."""
    if got != want:
        raise SystemExit(f"case {number} thread={case.thread:#x} saved={case.saved:#x} "
                         f"pair={tuple(hex(v) for v in case.pair)}: call log {got}, want {want}")


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        # the calling thread is the one that saved the pair: the pair goes out and the slot clears
        Case(b"storm|%08x", 0x11, 0x11, (0xDEADBEEF, 0x12345678), 0x401000),
        # another thread: no clear, and the report carries a pair of zeros
        Case(b"other", 0x22, 0x11, (0xAAAAAAAA, 0x55555555), 0x403000),
        # thread 0 against a slot that reads 0: the equal side, with an empty pair
        Case(b"", 0, 0, (0, 0), 0x405000),
        # the pair set with a thread that differs: the zeros still win
        Case(b"mismatch", 7, 9, (1, 2), 0x407000),
        Case(b"x" * 40, 0xFFFFFFFF, 0xFFFFFFFF, (0xFFFFFFFF, 0), 0x409000),
    ]


ALPHABET = b"abcdef0123456789|._%+sxX"


def random_cases(rng, n):
    """Random text, threads and pairs. The saved slot reads the calling thread in
    three cases in four so both sides of the compare run often."""
    return [Case(bytes(rng.choice(ALPHABET) for _ in range(rng.randint(0, 48))),
                 thread, thread if rng.random() < 0.75 else rng.getrandbits(32),
                 (rng.getrandbits(32), rng.getrandbits(32)),
                 0x401000 + 0x1000 * rng.randrange(64))
            for thread in (rng.choice((0, 1, 2, 9, 0x7FFFFFFF, rng.getrandbits(32)))
                           for _ in range(n))]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    model.machine = rig.machine
    rng = random.Random(args.seed)
    cases = list(fixed_cases()) + random_cases(rng, args.count - len(fixed_cases()))

    def check(number, case, mutation):
        want = model(case, mutation)
        got = rig.run(case)
        compare(number, case, got, want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (storm_fatal_report)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()