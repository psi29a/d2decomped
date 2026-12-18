# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004781d0 (character_save_upload) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python character_save_upload.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004781d0

`FUN_004781d0` (0x4781d0..0x478342, fastcall with ECX the progress flag,
plain RET) uploads the character save read by `character_save_read`
(FUN_00478040) to the network in 0xff-byte packets, loading-screen.md's
"bar upload" for game types 6..9 (the caller game_boot_init, FUN_0044e200,
passes ECX 1).

    buf = character_save_read()                    # the out word carries the length
    if !buf: fatal at line 0x232                    # 0x408090 runs, 0x408a60 halts
    if prog: bar_wait_frames(0, 0)                  # FUN_00478160, nstack 0
    total = length / 255 (signed)
    for i in 0 .. total-1 (when total > 0):
        header = { 0x6c, 0xff, length (dword) }     # six bytes in a stack local
        copy 0xff bytes of buf into the header + 6
        queue_send(0x106, 0, header)                # FUN_0052ae50, nstack 3
        DAT_0x7a6af8 += 0x106; DAT_0x7a6b00 += 1
        if prog: bar_wait_frames(i, total)
    rem = length - total * 255
    header = { 0x6c, rem (byte), length (dword) }   # the copy runs when rem > 0
    queue_send(rem + 7, 0, header)
    DAT_0x7a6af8 += rem + 7; DAT_0x7a6b00 += 1
    operator_delete(buf, ".\\GAME\\Msg.cpp", 0x262) # FUN_0040b3c0, nstack 2
    DAT_0x7bb3b4 = total * 256 / total = 256 when total != 0, else 0
    EAX at return = 256 on the total != 0 paths, the delete's answer when total == 0

The rig hooks the five callees (the save read answers a pre-seeded buffer or
0) and calls the real function; the observables are the ordered hook log
with each packet's six header bytes, the two counter deltas, the bar width,
the result (ret + EAX, or halt + file + address) and ESP. The header lives
in the function's stack frame at a fixed offset from the entry ESP, so the
model names its address. `--mutation-check` plants one defect per run in
the model; a mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

FUNC = 0x4781D0
NAME = "character_save_upload"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
SAVE_READ = 0x478040             # character_save_read, no stack words
BAR_WAIT = 0x478160              # bar_wait_frames (ECX, EDX), no stack words
SEND = 0x52AE50                  # queue sender (size, 0, header), three stack words
DELETE = 0x40B3C0                # operator delete (ptr, file, line, 0)
FATAL = 0x408A60                 # the internal-error reporter
FILE_FATAL = 0x6CC837            # the source-file string the fatal names
HALT_ADDR = 0x478203             # assert_caller_address returns its own return address
FREE_FILE = 0x6D722C             # the .\GAME\Msg.cpp string
FREE_LINE = 0x262
HDR_MARKER = 0x6C
CHUNK = 0xFF
PACKET_SIZE = 0x106
COUNTER_BYTES = 0x7A6AF8         # DAT_0x7a6af8, the byte counter
COUNTER_PKTS = 0x7A6B00          # DAT_0x7a6b00, the packet counter
BAR = 0x7BB3B4                   # DAT_0x7bb3b4, the loading bar width
LIMIT = 100000
KEYS = ("result", "log", "cbytes", "cpkts", "bar", "eax", "esp")
RET_FREE = 0x77
BUF_SIZE = 0x2000
# The header local sits at EBP - 0x114 and EBP is the entry ESP minus four.
HDR_OFF = 0x11c


class Halt(Exception):
    """game.exe took the fatal-error path; args[0] are (file, address)."""


def trunc_div(a, b):
    """The IDIV semantics: quotient and remainder truncate toward zero."""
    q = abs(a) // abs(b)
    if (a < 0) != (b < 0):
        q = -q
    return q, a - q * b


def parse(case, mutation, sp_init, buf):
    """The model: the log, the counter deltas, the bar, EAX and the result."""
    length, prog, cb0, cp0, bar0, null = case
    hdr = sp_init - HDR_OFF
    log = []
    if mutation != "save_read_skipped":
        log.append(("save_read",))
    if null:
        addr = HALT_ADDR + 0xE if mutation == "halt_addr_wrong" else HALT_ADDR
        return {"result": ("halt", FILE_FATAL, addr), "log": tuple(log),
                "cbytes": 0, "cpkts": 0, "bar": bar0,
                "eax": None, "esp": None}
    # prog_guard_inverted flips the flag the bar_wait calls hang on.
    prog_on = (not prog) if mutation == "prog_guard_inverted" else bool(prog)
    if prog_on and mutation != "entry_bar_wait_dropped":
        log.append(("bar_wait", 0, 0))
    total, rem = trunc_div(length, CHUNK)
    if mutation == "quotient_unsigned":
        total = abs(total)
    iters = total if total > 0 else 0
    if mutation == "loop_bound_off_by_one" and total > 0:
        iters += 1
    if mutation == "loop_runs_when_negative" and total < 0:
        iters = -total
    marker = 0x78 if mutation == "header_marker_wrong" else HDR_MARKER
    rem_model = length - (total + 1) * CHUNK if mutation == "rem_complement" else rem
    tail_byte = CHUNK if mutation == "tail_size_byte_wrong" else rem_model & 0xFF
    len_dword = 0 if mutation == "header_len_dropped" else length & M32
    second = 1 if mutation == "arg1_nonzero" else 0
    loop_size = 0x100 if mutation == "loop_size_wrong" else PACKET_SIZE
    loop_header = bytes([marker, CHUNK]) + struct.pack("<I", len_dword)
    for index in range(iters):
        log.append(("send", loop_size, second, hdr, loop_header))
        if prog_on:
            idx = index + 1 if mutation == "chunk_index_wrong" else index
            tot = 255 if mutation == "chunk_total_wrong" else total
            log.append(("bar_wait", idx, tot))
    if mutation != "tail_send_dropped":
        tail_size = rem_model + 8 if mutation == "tail_size_wrong" else rem_model + 7
        tail_header = bytes([marker, tail_byte & 0xFF]) + struct.pack("<I", len_dword)
        log.append(("send", tail_size & M32, second, hdr, tail_header))
    if mutation != "free_dropped":
        line = 0x261 if mutation == "free_line_wrong" else FREE_LINE
        ffile = 0x6D712C if mutation == "free_file_wrong" else FREE_FILE
        log.append(("free", buf, ffile, line, 0))
    step = 0x100 if mutation == "loop_size_wrong" else PACKET_SIZE
    extra = rem_model + (8 if mutation == "bytes_seed_wrong" else 7)
    cbytes = (iters * step + extra) & M32
    cpkts = (iters if mutation == "pkts_off_by_one" else iters + 1) & M32
    if total != 0:
        bar = 0 if mutation == "bar_zero_when_full" else 256
        eax = 256
    else:
        bar = 256 if mutation == "bar_full_when_empty" else 0
        eax = 256 if mutation == "eax_final_wrong" else RET_FREE
    return {"result": ("ret", eax), "log": tuple(log),
            "cbytes": cbytes, "cpkts": cpkts, "bar": bar,
            "eax": eax, "esp": None}


class Rig:
    """The emulated game with the five callees and the fatal path hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        machine = self.machine
        base = machine.alloc(BUF_SIZE)
        self.buf = base
        machine.mu.mem_write(base, bytes((i * 7 + 3) & 0xFF for i in range(BUF_SIZE)))
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000
        machine.hook(SAVE_READ, self.on_save_read, 0)
        machine.hook(BAR_WAIT, self.on_bar_wait, 0)
        machine.hook(SEND, self.on_send, 3)
        machine.hook(DELETE, self.on_delete, 2)
        machine.hook(FATAL, self.on_fatal, 0)

    def on_save_read(self, machine):
        self.events.append(("save_read",))
        ebx = machine.mu.reg_read(UC_X86_REG_EBX)
        machine.w32(ebx, self.answers["length"] & M32)
        return self.answers["buf"]

    def on_bar_wait(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        edx = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("bar_wait", ecx, edx))
        return 0

    def on_send(self, machine):
        ptr = machine.arg(2)
        self.events.append(("send", machine.arg(0), machine.arg(1), ptr,
                            bytes(machine.read(ptr, 6))))
        return 0

    def on_delete(self, machine):
        ptr = machine.mu.reg_read(UC_X86_REG_ECX)
        ffile = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("free", ptr, ffile, machine.arg(0), machine.arg(1)))
        return RET_FREE

    def on_fatal(self, machine):
        raise Halt((machine.arg(0), machine.arg(1)))

    def run(self, case):
        length, prog, cb0, cp0, bar0, null = case
        machine = self.machine
        self.events = []
        self.answers = {"length": length if length is not None else 0,
                        "buf": 0 if null else self.buf}
        machine.w32(COUNTER_BYTES, cb0 & M32)
        machine.w32(COUNTER_PKTS, cp0 & M32)
        machine.w32(BAR, bar0 & M32)
        cb_before = cb0 & M32
        cp_before = cp0 & M32
        try:
            machine.call(FUNC, ecx=prog, limit=LIMIT)
            eax = machine.mu.reg_read(UC_X86_REG_EAX)
            result = ("ret", eax)
        except Halt as halt:
            eax = None
            result = ("halt",) + halt.args[0]
        return {"result": result, "log": tuple(self.events),
                "cbytes": (machine.r32(COUNTER_BYTES) - cb_before) & M32,
                "cpkts": (machine.r32(COUNTER_PKTS) - cp_before) & M32,
                "bar": machine.r32(BAR),
                "eax": eax,
                "esp": None if eax is None else machine.mu.reg_read(UC_X86_REG_ESP),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


def case(length=600, prog=1, cb0=0, cp0=0, bar0=0, null=False):
    return (length, prog, cb0, cp0, bar0, null)


def fixed_cases():
    """(the case tuple): the chunked upload with and without the bar, the
    exact-multiple and short lengths, the empty buffer, the null read's
    fatal, and the negative-length signed edges."""
    return [
        case(),                                       # two chunks plus a 90-byte tail
        case(length=255),                             # one chunk, empty tail
        case(length=0),                               # the empty buffer: one 7-byte send
        case(length=256),                             # one chunk plus one byte
        case(length=254),                             # shorter than one chunk
        case(prog=0),                                 # no bar_wait calls
        case(cb0=0x1234, cp0=0x5678, bar0=0x9A),      # nonzero counter starts
        case(length=510),                             # two chunks, empty tail
        case(length=1),                               # one byte
        case(null=True),                              # the null read halts at 0x232
        case(length=2550),                            # ten chunks, empty tail
        case(length=-1),                              # signed edge: tail size 6
        case(length=-255),                            # signed edge: total -1
        case(length=1000),                            # three chunks plus 235
        case(length=4096),                            # sixteen chunks plus 16
        case(prog=1, bar0=256),                       # the bar starts at 256
        case(null=True, prog=1),                      # the fatal with the bar flag set
    ]


MUTATIONS = (
    "entry_bar_wait_dropped", "prog_guard_inverted", "chunk_index_wrong",
    "chunk_total_wrong", "loop_bound_off_by_one", "loop_size_wrong",
    "tail_send_dropped", "tail_size_wrong", "tail_size_byte_wrong",
    "header_marker_wrong", "header_len_dropped", "bar_zero_when_full",
    "bar_full_when_empty", "pkts_off_by_one", "bytes_seed_wrong",
    "free_line_wrong", "free_file_wrong", "free_dropped",
    "halt_addr_wrong", "save_read_skipped", "rem_complement",
    "eax_final_wrong", "arg1_nonzero", "quotient_unsigned",
    "loop_runs_when_negative",
)


def random_case(rng):
    """Random lengths (a negative one on one run in twenty), progress flags
    and counter starts."""
    length = rng.randrange(-600, 5000) if rng.randrange(20) == 0 \
        else rng.randrange(5000)
    return case(length=length, prog=rng.randrange(2),
                cb0=rng.getrandbits(32), cp0=rng.getrandbits(32),
                bar0=rng.getrandbits(32), null=rng.randrange(30) == 0)


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "log":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"step {index}: got={left!r} want={right!r}"
        return f"{len(got)} steps against {len(want)}"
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
        want = parse(spec, mutation, rig.sp_init, rig.buf)
        if got["result"][0] == "ret":
            want["esp"] = rig.sp_init
        for key in KEYS:
            if want[key] is not None and got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["result"][0] == "ret" and got["eip"] != emu.RET_MAGIC:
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