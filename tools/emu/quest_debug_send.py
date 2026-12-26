# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's quest debug relay (FUN_0054a930).

Run: cd tools/emu && .venv/bin/python quest_debug_send.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0054a930

FUN_0054a930 (fastcall, ECX passed through as FUN_0052ded0's `this`, EDX the
text to embed, one stack word whose low byte goes into the record; `ret 4`,
127 bytes 0x54a930..0x54a9ad) builds a host->client 0x26 "chat / overhead"
record (s2c_names.hpp names[0x26]) in its frame and hands it to the client
list walk:

    0054a961  MOV BYTE PTR [EBP-0x120],0x26     ; opcode
    0054a968  MOV BYTE PTR [EBP-0x11F],1
    0054a95e/8 MOV BYTE PTR [EBP-0x11E],0 / [EBP-0x11D],2
    0054a94c  MOV DWORD PTR [EBP-0x11C],0       ; +4..+7 zeroed
    0054a976  MOV BYTE PTR [EBP-0x118],BL       ; +8 = the stack argument byte
    0054a952  MOV BYTE PTR [EBP-0x116],CL(=0)   ; +10 = 0
            ; +9 and +11..+25 are never written: 16 bytes of frame, which
            ; this oracle pre-fills with 0xcc and asserts stay untouched
    0054a987  REPMOVSD (ECX=0x40)               ; EDX's raw 0x100 bytes to +26;
                                                 ; a NUL does not stop the copy
    0054a997  CALL 0x52DED0                     ; this=ECX, callback=EDX=0x54a5c0,
                                                 ; the record pushed (plrmsg-send-gate.md)

The walk calls its callback per client node; 0x54a5c0 is a one-instruction
`jmp 0x53c750`, so the model asserts the thunk address game.exe passes.
FUN_0052ded0 is hooked here to capture (this, callback, record) exactly as
c2s_builders.py captures a send; its walk semantics belong to
send_message_to_clients.py.  The three callers (XrefsTo in the decompiled C)
all test DAT_008846dc and push 4: FUN_00544070 passes its own ECX/EDX on,
FUN_00544350 sends `wsprintfA(local,"changing state to %d\\n",...)` (format
0x6e0bf8) with the game at [record+4], and FUN_00545cd0 sends the constant
string "Error attaching to unit" (0x6e0c10).  stubs.md lists this pair as
unreachable in play because nothing writes 0x8846dc; the relay itself is
what this oracle checks.

quest_level_warning.py registers this address under "runs" but only hooks it
as the logged "warning" callee (its line 22), and quest_state.py hooks it as
the "chat" builder (line 46): neither runs the body, so this is a dedicated
oracle.  No MPQs are read.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

FUNC = 0x54A930
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
WALK = 0x52DED0                     # client_list_each, ret 4 (names.tsv 0052ded0)
CALLBACK_THUNK = 0x54A5C0           # the address game.exe passes as the callback
CALLBACK_TARGET = 0x53C750          # where the thunk jumps; a wrong reading
RECORD_SPAN = 0x11A                 # 26 header bytes + the 0x100 copied bytes
NEVER_WRITTEN = (9, *range(11, 26))  # frame bytes no instruction in the body touches
BUFFER_ADDRESS = 0x2A100000         # high test block; mem_write is enough
CALL_LIMIT = 100_000
PREFILL_DEPTH = 0x180               # covers the whole frame from call()'s sp


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def fixed_cases():
    """Hand-picked inputs.  Each mutant below diverges on at least one of
    these: an argument other than the 4 all callers push, buffers whose NUL
    does not end the copy, and a buffer that mimics the prefill filler."""
    def fill(prefix, rest):
        return (prefix + rest)[:0x100].ljust(0x100, b"\x5a")

    return [
        {"arg": 4, "this": 0x2A200101,
         "buffer": fill(b"changing state to 3\n\0", bytes((i * 7 + 1) % 254 + 1 for i in range(0x100)))},
        {"arg": 0, "this": 0x2A200102, "buffer": b"\0" * 0x100},
        {"arg": 1, "this": 0x2A200103,
         "buffer": bytes(((i * 13 + 5) % 255) + 1 for i in range(0x100))},   # no NUL at all
        {"arg": 0xFF, "this": 0x2A200104,
         "buffer": fill(b"Error attaching to unit\0", b"\xA7\x5b\xc3" * 40)},
        {"arg": 2, "this": 0x2A200105, "buffer": b"\xCC\xC2\xC3\0" + b"\x9e" * 0xFC},
        {"arg": 4, "this": 0x2A200106, "buffer": b"\0" + b"\xEB" * 0xFF},
    ]


def random_case(rng):
    """A random argument (the callers all push 4, the record does not have to)
    and a random buffer with NULs sprinkled in."""
    buffer = bytearray(rng.randrange(1, 256) for _ in range(0x100))
    for _ in range(rng.randrange(0, 6)):
        buffer[rng.randrange(0x100)] = 0
    return {"arg": rng.randrange(256), "this": rng.getrandbits(32) & 0xFFFFFFFC,
            "buffer": bytes(buffer)}


def model(case, mutation=None):
    """The record game.exe should hand the walk, plus the two registers.
    Mutants bend one detail each."""
    this = case["this"]
    callback = CALLBACK_TARGET if mutation == "callback_is_tail_target" else CALLBACK_THUNK
    header = bytearray(b"\x26\x01\x00\x02")
    header += b"\0\0\0\0"
    argument = 4 if mutation == "arg_byte_ignored" else case["arg"]
    header.append(argument)                                  # +8
    header.append(0xCC)                                      # +9, never written
    header.append(0xCC if mutation == "plus_ten_left_untouched" else 0)   # +10, written zero
    header += bytes((0xCC,)) * 15                            # +11..+25, never written
    data = case["buffer"]
    if mutation == "copy_stops_at_nul":
        end = data.find(b"\0")
        data = data[:end] + b"\xcc" * (len(data) - end)
    if mutation == "header_type_zero":
        header[3] = 0
    if mutation == "plus_ten_left_untouched":
        header[10] = 0xCC
    if mutation == "data_offset_plus_one":
        record = bytes(header[:26]) + b"\xcc" + data[:-1]
    else:
        record = bytes(header) + data
    return {"this": this, "callback": callback, "record": record}


MUTATIONS = ("arg_byte_ignored", "copy_stops_at_nul", "header_type_zero",
             "plus_ten_left_untouched", "data_offset_plus_one", "callback_is_tail_target")


def describe(key, got, want):
    """A short line naming the first difference."""
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"{key} first difference at byte {index}: "
                        f"got=0x{got[index]:02x} want=0x{want[index]:02x}")
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"{key} got=0x{got:08x} want=0x{want:08x}"
    return f"{key} got={got!r} want={want!r}"


class Rig:
    """One emulator; each case pre-fills the stack frame with 0xcc, writes a
    text buffer, calls FUN_0054a930 and captures what the walk is handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.captured = []

        def walker(current):
            """FUN_0052ded0 (this ECX, callback EDX, the record pushed)."""
            self.captured.append({"this": current.mu.reg_read(UC_X86_REG_ECX),
                                  "callback": current.mu.reg_read(UC_X86_REG_EDX),
                                  "record": bytes(current.mu.mem_read(current.arg(0), RECORD_SPAN))})
            return 0

        machine.hook(WALK, walker, 1)

    def run(self, case):
        machine = self.machine
        frame_top = emu.STACK + emu.STACK_SIZE - 0x1000     # call()'s entry sp
        machine.mu.mem_write(frame_top - PREFILL_DEPTH, b"\xCC" * PREFILL_DEPTH)
        machine.mu.mem_write(BUFFER_ADDRESS, case["buffer"])
        self.captured.clear()
        machine.call(FUNC, case["arg"], ecx=case["this"], edx=BUFFER_ADDRESS, limit=CALL_LIMIT)
        require(len(self.captured) == 1, f"FUN_{FUNC:08x} walked {len(self.captured)} client lists")
        got = dict(self.captured[0])
        untouched = all(got["record"][index] == 0xCC for index in NEVER_WRITTEN)
        require(untouched, "a frame byte inside the record was written; the layout claim is stale")
        got["eip"] = machine.mu.reg_read(UC_X86_REG_EIP)
        return got


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in ("this", "callback", "record"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} arg={case['arg']} this=0x{case['this']:08x}: "
                        + describe(key, got[key], want[key]))
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} quest_debug_send ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()