# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00478040 (character_save_read) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python character_save_read.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00478040

FUN_00478040 takes no stack argument and one custom-convention input: EBX holds the
address of an out word. The first byte at DAT_0x7a05c4, the character name, must be
set, else the abort trio runs at line 0x1eb. FUN_00407050 then fills a 0x400-byte
local with the save folder, the CRT formats "%s%s.d2s" from the folder and the name
into a second local, and 0x68239a opens that path "rb". A null handle returns 0.
0x684a2a seeks to the end (whence 2) and a non-zero answer closes the handle and
returns 0; otherwise 0x684935 (ftell) gives the file size, which is stored through
EBX, the handle is rewound to 0, the debug allocator FUN_0040b380 takes that many
bytes with ".\\GAME\\Msg.cpp" at line 0x1ff, crt_fread 0x684782 reads size bytes in
one item, 0x681fdc closes the handle, and the buffer comes back in EAX.

The oracle hooks the folder call, the formatter, the four CRT stream calls and the
allocator, so the path, the mode, the seek pair, the allocation and the read are
compared step by step, along with EAX, the out word and the bytes the read left in
the buffer.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x478040
SAVE_FOLDER = 0x407050    # (ECX buffer, EDX size): the save path, a register call
FORMAT = 0x6823FD         # the CRT's sprintf: dest, format, then the words
OPEN = 0x68239A           # fopen(path, mode)
SEEK = 0x684A2A           # fseek(stream, offset, whence)
TELL = 0x684935           # ftell(stream)
CLOSE = 0x681FDC          # fclose(stream)
ALLOC = 0x40B380          # the debug allocator: ECX size, EDX file, line, flag
READ = 0x684782           # crt_fread(dest, size, count, stream)
ASSERT_CALLER = 0x408090
DIAGNOSTIC = 0x408A60
FATAL_EXIT = 0x681E09
NAME_GLOBAL = 0x7A05C4    # the character name (automap.md, unnamed-frontier.md)
PATH_FORMAT = 0x6D4230    # "%s%s.d2s"
OPEN_MODE = 0x6CDC90      # "rb"
SOURCE_FILE = 0x6D722C    # ".\GAME\Msg.cpp"
FORMAT_TEXT = "%s%s.d2s"
MODE_TEXT = "rb"
SOURCE_TEXT = ".\\GAME\\Msg.cpp"
LOG_GLOBAL = 0x6CC837
ASSERT_RETURN = 0xDEAD1234
OUT_MARK = 0xDEAD0000
LINE_NAME = 0x1EB
LINE_ALLOC = 0x1FF
FOLDER_SIZE = 0x400
SEEK_END = 2
SEEK_SET = 0
LIMIT = 200_000


def shown(value):
    return f"{value:#x}" if isinstance(value, int) else str(value)


class Fatal(Exception):
    """game.exe's fatal exit, carrying the assert line and the diagnostic words."""

    def __init__(self, line, words):
        super().__init__(line)
        self.line = line
        self.words = words


class Case:
    """One run: the two strings, the file's length and the answers the CRT gives."""

    __slots__ = ("folder", "name", "size", "open_ok", "seek_answer", "payload")

    def __init__(self, folder, name, size, open_ok, seek_answer, payload):
        self.folder, self.name, self.size = folder, name, size
        self.open_ok, self.seek_answer = open_ok, seek_answer
        self.payload = payload


def model(case, mutation):
    """The calls and the answer FUN_00478040 should produce, from the case alone.

    Returns ("ok", eax, trace, (out, bytes)) or ("fatal", (line, words), trace, None).
    Mutations are defects planted in this expectation.
    """
    trace = []
    if not case.name and mutation != "name_gate_ignored":
        return ("fatal", (LINE_NAME, (LOG_GLOBAL, ASSERT_RETURN, LINE_NAME)), trace, None)
    trace.append(("folder", FOLDER_SIZE - 1 if mutation == "folder_size_wrong" else FOLDER_SIZE))
    folder, name = case.folder, case.name
    if mutation == "path_args_swapped":
        folder, name = name, folder
    tail = ".d2x" if mutation == "ext_wrong" else ".d2s"
    path = (folder + name + tail)[:FOLDER_SIZE - 1]
    trace.append(("format", FORMAT_TEXT, folder, name))
    trace.append(("open", path, "rb+" if mutation == "mode_wrong" else MODE_TEXT))
    if not case.open_ok and mutation != "null_open_ignored":
        return ("ok", 0, trace, (OUT_MARK, b""))
    trace.append(("seek", "stream", 0, SEEK_END if mutation != "whence_end_wrong" else SEEK_SET))
    if mutation != "seek_end_missed":
        if case.seek_answer and mutation != "seek_end_answer_ignored":
            trace.append(("close", "stream"))
            return ("ok", 0, trace, (OUT_MARK, b""))
    size = case.size
    if mutation == "size_zero":
        size = 0
    elif mutation == "size_off_by_one":
        size += 1
    trace.append(("tell", "stream"))
    trace.append(("seek", "stream", 0, SEEK_SET if mutation != "rewind_missed" else SEEK_END))
    alloc_size = size + 1 if mutation == "alloc_size_wrong" else size
    source = ".\\SRC\\FastCmp.cpp" if mutation == "alloc_file_wrong" else SOURCE_TEXT
    line = LINE_ALLOC - 1 if mutation == "alloc_line_wrong" else LINE_ALLOC
    trace.append(("alloc", alloc_size, source, line, 0))
    read_size, read_count = size, 1
    if mutation == "read_count_swapped":
        read_size, read_count = 1, size
    if mutation == "read_stream_wrong":
        trace.append(("read", "buffer", read_size, read_count, 0))
    else:
        trace.append(("read", "buffer", read_size, read_count, "stream"))
    if mutation != "close_missed":
        trace.append(("close", "stream"))
    out = 0 if mutation == "out_param_not_written" else size
    payload = case.payload[:-1] if mutation == "payload_short" else case.payload
    eax = 0 if mutation == "return_zero" else "buffer"
    return ("ok", eax, trace, (out, payload))


MUTATIONS = (
    "name_gate_ignored",       # an empty character name no longer aborts
    "folder_size_wrong",       # the folder call asked for one byte less
    "path_args_swapped",       # the name and the folder exchanged
    "ext_wrong",               # the tail ".d2x" instead of ".d2s"
    "mode_wrong",              # the handle opened "rb+"
    "null_open_ignored",       # a null handle taken as a stream
    "whence_end_wrong",        # the measure seek taken from the start
    "seek_end_missed",         # the file measured without the end seek
    "seek_end_answer_ignored", # a failed measure seek no longer gives up
    "size_zero",               # the length taken as 0
    "size_off_by_one",         # the length one byte long
    "rewind_missed",           # the rewind taken to the end instead
    "alloc_size_wrong",        # the block one byte larger
    "alloc_file_wrong",        # the allocator told another file
    "alloc_line_wrong",        # the allocator told the line above
    "read_count_swapped",      # the size and the item count exchanged
    "read_stream_wrong",       # the read pointed at no stream
    "close_missed",            # the handle left open
    "out_param_not_written",   # the out word left at its marker
    "return_zero",             # the buffer not handed back
    "payload_short",           # the readback one byte short
)


def fixed_cases():
    """Shapes that reach a different branch or land on a bound."""
    return [
        Case("C:\\Diablo II\\", "hero", 24, True, 0, bytes(range(1, 25))),      # the ordinary read
        Case("C:\\Diablo II\\", "", 24, True, 0, bytes(range(1, 25))),          # the name gate closed
        Case("C:\\Diablo II\\", "hero", 24, False, 0, b""),                     # no such file
        Case("C:\\Diablo II\\", "hero", 24, True, 1, b""),                      # the measure seek failed
        Case("C:\\Diablo II\\", "hero", 0, True, 0, b""),                       # an empty file
        Case("C:\\Diablo II\\", "hero", 0x1ff, True, 0, bytes(0x1ff)),          # the allocation's line bound
        Case("", "x", 3, True, 0, b"abc"),                                       # an empty folder
        Case("C:\\Diablo II\\save1\\", "hero12345678", 12, True, 0, b"0123456789ab"),
    ]


def random_cases(rng, n):
    out = []
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789_\\"
    while len(out) < n:
        folder = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
        name = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 24)))
        size = rng.randint(0, 0x40)
        payload = bytes(rng.getrandbits(8) for _ in range(size))
        out.append(Case(folder, name, size, rng.choice((True, True, True, False)),
                        rng.choice((0, 0, 0, 0, 1)), payload))
    return out


class Rig:
    """The hooks and the per-case strings, handles and buffer."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.folder = b""
        self.name = b""
        self.size = 0
        self.open_ok = True
        self.seek_answer = 0
        self.payload = b""
        self.handle = 0
        self.buffer = 0
        self.out_ptr = 0

        def on_folder(current):                     # FUN_00407050: the save folder
            self.trace.append(("folder", current.mu.reg_read(emu.UC_X86_REG_EDX)))
            current.mu.mem_write(current.mu.reg_read(emu.UC_X86_REG_ECX),
                                 self.folder.encode("latin-1") + b"\x00")
            return 0

        machine.hook(SAVE_FOLDER, on_folder, 0)     # a register call

        def on_format(current):                     # the CRT's sprintf
            dest, fmt = current.arg(0), current.cstr(current.arg(1))
            first, second = current.cstr(current.arg(2)), current.cstr(current.arg(3))
            self.trace.append(("format", fmt, first, second))
            text = (first + second + fmt.replace("%s", ""))[:FOLDER_SIZE - 1]
            current.mu.mem_write(dest, text.encode("latin-1") + b"\x00")
            return len(text)

        machine.hook(FORMAT, on_format, 0)          # cdecl: the caller cleans its words

        def on_open(current):                       # fopen(path, mode)
            self.trace.append(("open", current.cstr(current.arg(0)), current.cstr(current.arg(1))))
            self.handle = self.machine.alloc(16) if self.open_ok else 0
            return self.handle

        machine.hook(OPEN, on_open, 0)

        def on_seek(current):                       # fseek(stream, offset, whence)
            self.trace.append(("seek", self.tag(current.arg(0)), current.arg(1), current.arg(2)))
            return self.seek_answer

        machine.hook(SEEK, on_seek, 0)

        def on_tell(current):                       # ftell(stream)
            self.trace.append(("tell", self.tag(current.arg(0))))
            return self.size

        machine.hook(TELL, on_tell, 0)

        def on_close(current):                      # fclose(stream)
            self.trace.append(("close", self.tag(current.arg(0))))
            return 0

        machine.hook(CLOSE, on_close, 0)

        def on_alloc(current):                      # the debug allocator: ECX size, EDX file
            size = current.mu.reg_read(emu.UC_X86_REG_ECX)
            self.trace.append(("alloc", size, current.cstr(current.mu.reg_read(emu.UC_X86_REG_EDX)),
                               current.arg(0), current.arg(1)))
            self.buffer = self.machine.alloc(max(size, 1))
            return self.buffer

        machine.hook(ALLOC, on_alloc, 0)

        def on_read(current):                       # crt_fread(dest, size, count, stream)
            size = current.arg(1)
            self.trace.append(("read", self.tag(current.arg(0)), size, current.arg(2),
                               self.tag(current.arg(3))))
            current.mu.mem_write(current.arg(0), self.payload[:size])
            return 1 if size else 0

        machine.hook(READ, on_read, 0)

        def on_assert(current):                     # FUN_00408090: the line
            self.trace.append(("assert", current.arg(0)))
            return ASSERT_RETURN

        machine.hook(ASSERT_CALLER, on_assert, 0)   # cdecl: the caller cleans its word

        def on_diagnostic(current):                 # FUN_00408A60: log file, address, line
            self.trace.append(("diagnostic", current.arg(0), current.arg(1), current.arg(2)))
            return 0

        machine.hook(DIAGNOSTIC, on_diagnostic, 3)

        def on_fatal(current):                      # FUN_00681E09(-1): game.exe exits here
            words = next((t[1:] for t in reversed(self.trace) if t[0] == "diagnostic"), None)
            line = next((t[1] for t in reversed(self.trace) if t[0] == "assert"), -1)
            raise Fatal(line, words)

        machine.hook(FATAL_EXIT, on_fatal, 1)

    def tag(self, value):
        """Name the pointers the model cannot predict."""
        if value and value == self.handle:
            return "stream"
        if value and value == self.buffer:
            return "buffer"
        return value

    def prepare(self, case):
        self.trace = []
        self.folder, self.name, self.size = case.folder, case.name, case.size
        self.open_ok, self.seek_answer, self.payload = case.open_ok, case.seek_answer, case.payload
        self.handle = 0
        self.buffer = 0
        self.out_ptr = self.machine.alloc(4)
        self.machine.w32(self.out_ptr, OUT_MARK)
        self.machine.mu.mem_write(NAME_GLOBAL, case.name.encode("latin-1") + b"\x00")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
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

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    rig = Rig(machine)
    fixed = fixed_cases()
    cases = list(fixed) + random_cases(rng, args.count - len(fixed))

    def run_case(case):
        rig.prepare(case)
        try:
            eax = machine.call(ADDR, regs={"EBX": rig.out_ptr}, limit=LIMIT)
        except Fatal as err:
            steps = [t for t in rig.trace if t[0] not in ("assert", "diagnostic")]
            return ("fatal", (err.line, err.words), steps, None)
        eip_after = machine.mu.reg_read(emu.UC_X86_REG_EIP)
        if eip_after != emu.RET_MAGIC:
            raise SystemExit(f"case name={case.name!r}: did not return (EIP {eip_after:#x})")
        out = machine.r32(rig.out_ptr)
        data = machine.read(rig.buffer, len(case.payload)) if rig.buffer else b""
        return ("ok", rig.tag(eax), rig.trace, (out, data))

    errors = []

    def report(number, case, why, mutation):
        note = f"case {number}: {why}"
        errors.append(note if mutation is None else f"{mutation}: {note}")

    def compare(number, case, got, want, mutation):
        if got[0] != want[0]:
            report(number, case, f"path: got {got[0]}, want {want[0]}", mutation)
            return
        if got[0] == "fatal":
            if got[1] != want[1]:
                report(number, case, f"abort: got {got[1]}, want {want[1]}", mutation)
                return
        elif got[1] != want[1]:
            report(number, case, f"eax: got {shown(got[1])}, want {shown(want[1])}", mutation)
            return
        if got[2] != want[2]:
            for step, (g, e) in enumerate(zip(got[2], want[2])):
                if g != e:
                    report(number, case, f"call {step}: got {g}, want {e}", mutation)
                    return
            report(number, case, f"call count: got {len(got[2])}, want {len(want[2])}", mutation)
            return
        if got[3] != want[3]:
            report(number, case, f"out: got {shown(got[3][0])}, want {shown(want[3][0])}"
                                 if got[3][0] != want[3][0] else
                                 f"bytes: got {len(got[3][1])} bytes {got[3][1][:16].hex()}, "
                                 f"want {len(want[3][1])} bytes {want[3][1][:16].hex()}", mutation)

    def check_all(mutation):
        for number, case in enumerate(cases):
            compare(number, case, run_case(case), model(case, mutation), mutation)

    base = len(errors)
    check_all(None)
    for note in errors[base:]:
        print(f"FAIL {note}")
    failed = len(errors) > base
    if not failed:
        print(f"ok: {len(cases)} cases for FUN_00478040 (character_save_read)")

    caught = 0
    missed = 0
    if args.mutation_check:
        for mutation in MUTATIONS:
            before = len(errors)
            check_all(mutation)
            if len(errors) > before:
                caught += 1
                print(f"caught FUN_00478040.{mutation}: {errors[before]}")
            else:
                print(f"FAIL mutation {mutation} not caught")
                missed += 1
        print(f"ok: {caught} mutations caught for FUN_00478040" if caught == len(MUTATIONS)
              else f"FAIL: {caught} of {len(MUTATIONS)} mutations caught")
    # The caught mutants put their notes in errors; only a baseline failure or a
    # missed mutant is a failure of this run.
    raise SystemExit(1 if failed or missed else 0)


if __name__ == "__main__":
    main()
