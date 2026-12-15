# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0044bd20 of game.exe 1.14d, the net poll and ten-second watchdog
check against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python net_watchdog_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044bd20

`FUN_0044bd20` is 110 bytes. `Disasm 0x44bd20 0x44bd8e` on 2026-12-11:

    0044bd20  PUSH EBP
    0044bd21  MOV EBP,ESP
    0044bd23  SUB ESP,0x200
    0044bd29  CALL 0x004f6070
    0044bd2e  MOV EAX,[0x007a0610]
    0044bd33  TEST EAX,EAX
    0044bd35  JZ 0x0044bd3c
    0044bd37  CMP EAX,0x1
    0044bd3a  JNZ 0x0044bd41
    0044bd3c  CALL 0x0052cfe0
    0044bd41  PUSH 0x200
    0044bd46  LEA EAX,[EBP + 0xfffffe00]
    0044bd4c  PUSH EAX
    0044bd4d  CALL 0x0052a8b0
    0044bd52  MOV EDX,EAX
    0044bd54  LEA ECX,[EBP + 0xfffffe00]
    0044bd5a  CALL 0x0045c850
    0044bd5f  CALL dword ptr [0x006cc260]
    0044bd65  SUB EAX,dword ptr [0x007a045c]
    0044bd6b  CMP EAX,0x2710
    0044bd70  JBE 0x0044bd7d
    0044bd72  MOV EAX,0x1
    0044bd77  MOV ESP,EBP
    0044bd79  POP EBP
    0044bd7a  RET 0x4
    0044bd7d  XOR EAX,EAX
    0044bd7f  CMP dword ptr [0x007a0618],EAX
    0044bd85  SETZ AL
    0044bd88  MOV ESP,EBP
    0044bd8a  POP EBP
    0044bd8b  RET 0x4

Stdcall, one stack word the body never reads (`RET 0x4`). `FUN_004f6070`
runs first and its answer is dropped; the pump `FUN_0052cfe0` (net-join.md)
runs when the game type at `DAT_007a0610` is 0 or 1; then one packet is
read into a 0x200 stack buffer with `FUN_0052a8b0(buffer, 0x200)` — the
queue receiver that tail-jumps `FUN_0052b820` (`RET 0x8`, answering -1 when
the queue holds no packet) — and handed to `FUN_0045c850` with the length in
EDX. `FUN_0045c850` dispatches the packet's first byte over 0xaf..0xb4:
0xaf stores 1 at `DAT_007a0618`, 0xb0 stores 0, 0xb1 and 0xb2 do nothing, a
length of -1 does nothing and a byte outside the range does nothing
(net-join.md: 0xAF sets the connect flag, 0xB0 clears it). Then
`GetTickCount` (slot `0x6cc260`) minus `DAT_007a045c` is compared unsigned
with 0x2710: above it the answer is 1, otherwise the answer is
`DAT_007a0618 == 0`.

`XrefsTo 0x7a045c` on 2026-12-11 lists the read at `0x44bd65` and one write,
at `0x44bd9b` in the unanalyzed thunk at `0x44bd90`, which stores
`GetTickCount()` into it, loads `MOV ECX,0x44bd20` (the one data reference
`XrefsTo 0x44bd20` lists, at `0x44bd96`; no call) and runs `FUN_00451bb0`
with that callback, then for game types 0/1/6/8 calls `FUN_0052b2a0`
(qs_shutdown, net-join.md) before tail-jumping `0x44b480`.

The oracle hooks the three callees, takes the GetTickCount slot over, seeds
the three globals, and runs `FUN_0045c850` for real over a buffer the read
stub fills with the case's packet. The observables of a case: the seven
registers, the ESP, the 0x220 bytes under and above the entry ESP, a
0x20-byte guard and the three globals. `--mutation-check` plants one defect
at a time in the model and requires each of them to be caught. Checks
game.exe only.

`d2d` has no counterpart of this poll (not compared).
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

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0044BD20
NAME = "net_watchdog_check"
STOCK = ("558bec81ec00020000e842a30a00a110067a0085c0740583f8017505"
         "e89f120e0068000200008d8500feffff50e85eeb0d008bd08d8d00feffff"
         "e8f10a0100ff1560c26c002b055c047a003d10270000760bb801000000"
         "8be55dc2040033c0390518067a000f94c08be55dc20400")
PRE_CALL = 0x004F6070                    # the first call, its answer dropped
PUMP = 0x0052CFE0                        # the pump of the game types 0 and 1
READ = 0x0052A8B0                        # the packet read, RET 8 through 0x52b820
TICK_IMPORT = 0x6CC260                   # the GetTickCount slot
GAME_TYPE = 0x007A0610                   # the game type (net-join.md)
TICK_BASE = 0x007A045C                   # the tick the thunk at 0x44bd90 stored
CONNECT_FLAG = 0x007A0618                # 0xAF sets 1, 0xB0 clears (net-join.md)
THRESHOLD = 0x2710                       # the ten seconds, unsigned
BUFFER_SIZE = 0x200
READ_RETURN = 0x0044BD52                 # the address the read CALL left
TICK_RETURN = 0x0044BD65                 # the address the tick CALL left
WINDOW = 0x220                           # covers the frame down to the read CALL
GUARD_SIZE = 0x20
GUARD = emu.HEAP + 0x40000               # a buffer the entry must not touch
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # one stack word: RET 4 plus the RET_MAGIC
ESP_AFTER_RET = ENTRY_ESP + 8
FRAME_EBP = ENTRY_ESP - 4                # the PUSH EBP; the buffer hangs from it
BUFFER_AT = FRAME_EBP - BUFFER_SIZE      # the 0x200 stack buffer
WIN_EBP_SAVE = WINDOW - 0x04             # the PUSH EBP word, by window offset
WIN_READ_RETURN = WINDOW - 0x210         # the read CALL's word
WIN_BUFFER_WORD = WINDOW - 0x20C         # the PUSH EAX (the buffer address)
WIN_TICK_RETURN = WINDOW - 0x208         # the tick CALL's word, over the 0x200 PUSH
WIN_BUFFER = WINDOW - 0x204              # the buffer's first byte
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
ENTRY_REGISTERS = ("ebx", "esi", "edi", "ebp")   # what regs supplies


MUTATIONS = ("pre_call_missing", "pump_missing", "pump_always",
             "pump_only_type_zero", "pump_only_type_one", "read_missing",
             "read_size_is_0x100", "read_buffer_is_plus_four", "handle_noop",
             "flag_set_never", "flag_set_is_zero", "flag_clear_never",
             "flag_clear_is_one", "noop_sets_flag", "out_of_range_sets_flag",
             "ecx_is_buffer_when_packet", "edx_is_the_first_byte",
             "elapsed_signed", "threshold_is_0x2711", "threshold_is_0x270f",
             "timeout_answer_zero", "timeout_answer_is_flag",
             "flag_test_inverted", "answer_is_always_one",
             "answer_is_always_zero", "ecx_is_zero_at_exit",
             "edx_is_cleared", "esi_is_cleared", "ebx_is_cleared",
             "ebp_is_the_frame", "esp_is_the_entry", "esp_is_entry_plus_four",
             "ebp_save_missing", "tick_return_missing", "buffer_word_missing",
             "read_return_missing", "packet_not_written", "packet_at_plus_four",
             "above_arg_missing", "guard_written", "tick_base_cleared")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def arg_of(seed):
    """The one stack word, which the body never reads but the window shows."""
    return (0x0BADF00D + seed * 7) & MASK


def incoming_of(seed):
    """The registers the entry sees beyond ECX and EDX, which it overwrites."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, game type, tick, tick base, flag, packet): the pump and the
    flag set, the pump and the flag clear, no packet, the timeout at
    0x2711, the wrapped subtraction, the boundary at 0x2710 with the flag
    set, the timeout over the flag set, an out-of-range byte and the
    boundary with the flag clear."""
    return ((1, 0, 0x00100064, 0x00100000, 0, (0xAF,)),
            (2, 1, 0x001000C8, 0x00100000, 1, (0xB0,)),
            (3, 2, 0x0010012C, 0x00100000, 1, None),
            (4, 3, 0x00102711, 0x00100000, 1, (0x41,)),
            (5, 9, 0x000FFFFF, 0x00100000, 1, (0xB1,)),
            (6, 0, 0x00102710, 0x00100000, 1, (0xB2,)),
            (7, 5, 0x00102711, 0x00100000, 0, (0xAF,)),
            (8, 1, 0x00100032, 0x00100000, 0, (0x00, 0x01)),
            (9, 1, 0x00102710, 0x00100000, 0, (0xB1,)))


def random_case(rng):
    """A seed, a game type, two ticks, the flag and, five cases in six, a
    packet whose first byte the handle traces."""
    gtype = rng.choice((0, 1, 2, 3, 4, 5, 6, 8, 9))
    tick = rng.getrandbits(32)
    if rng.randrange(8) == 0:
        base = (tick + rng.getrandbits(16) + 1) & MASK   # the wrapped subtraction
    else:
        base = (tick - rng.getrandbits(16)) & MASK
    flag = rng.randrange(2)
    if rng.randrange(6) == 0:
        packet = None
    else:
        first = rng.choice((0xAF, 0xB0, 0xB1, 0xB2, 0x00, 0x41, 0xAE, 0xB5, 0xFF))
        packet = tuple([first] + [rng.getrandbits(8) for _ in range(rng.randrange(4))])
    return (rng.getrandbits(16), gtype, tick, base, flag, packet)


def model(case, mutation=None):
    """What the entry leaves: the calls, the flag the handle wrote, the
    timeout answer and the window its frame left."""
    (seed, gtype, tick, base, flag, packet) = case
    incoming = incoming_of(seed)

    calls = []
    if mutation != "pre_call_missing":
        calls.append(("4f6070", ()))
    pump = gtype in (0, 1)
    if mutation == "pump_missing":
        pump = False
    elif mutation == "pump_always":
        pump = True
    elif mutation == "pump_only_type_zero":
        pump = gtype == 0
    elif mutation == "pump_only_type_one":
        pump = gtype == 1
    if pump:
        calls.append(("52cfe0", ()))

    buffer = BUFFER_AT
    size = BUFFER_SIZE
    if mutation == "read_buffer_is_plus_four":
        buffer = BUFFER_AT + 4
    elif mutation == "read_size_is_0x100":
        size = 0x100
    if mutation != "read_missing":
        calls.append(("52a8b0", (buffer, size)))

    # the handle (FUN_0045C850, run for real) over the packet the read stub wrote
    flag_after = flag
    ecx_out = BUFFER_AT
    edx_out = 0xFFFFFFFF
    written = b""
    if packet is not None:
        first = packet[0]
        written = bytes(packet)
        ecx_out = first
        edx_out = (first - 0xAF) & MASK
        if first == 0xAF:
            flag_after = 1
        elif first == 0xB0:
            flag_after = 0
    if mutation == "handle_noop":
        flag_after, ecx_out, edx_out, written = flag, BUFFER_AT, 0xFFFFFFFF, b""
    elif mutation == "flag_set_never" and packet and packet[0] == 0xAF:
        flag_after = flag
    elif mutation == "flag_set_is_zero" and packet and packet[0] == 0xAF:
        flag_after = 0
    elif mutation == "flag_clear_never" and packet and packet[0] == 0xB0:
        flag_after = flag
    elif mutation == "flag_clear_is_one" and packet and packet[0] == 0xB0:
        flag_after = 1
    elif mutation == "noop_sets_flag" and packet and packet[0] in (0xB1, 0xB2):
        flag_after = 1
    elif (mutation == "out_of_range_sets_flag" and packet
          and packet[0] not in (0xAF, 0xB0, 0xB1, 0xB2)):
        flag_after = 1
    elif mutation == "ecx_is_buffer_when_packet" and packet:
        ecx_out = BUFFER_AT
    elif mutation == "edx_is_the_first_byte" and packet:
        edx_out = packet[0]

    elapsed = (tick - base) & MASK
    threshold = THRESHOLD
    if mutation == "threshold_is_0x2711":
        threshold = 0x2711
    elif mutation == "threshold_is_0x270f":
        threshold = 0x270F
    if mutation == "elapsed_signed":
        signed = elapsed - 0x100000000 if elapsed >= 0x80000000 else elapsed
        timeout = signed > threshold
    else:
        timeout = elapsed > threshold

    if timeout:
        answer = 1
        if mutation == "timeout_answer_zero":
            answer = 0
        elif mutation == "timeout_answer_is_flag":
            answer = 1 if flag_after == 0 else 0
    else:
        answer = 1 if flag_after == 0 else 0
        if mutation == "flag_test_inverted":
            answer = 0 if flag_after == 0 else 1
    if mutation == "answer_is_always_one":
        answer = 1
    elif mutation == "answer_is_always_zero":
        answer = 0

    registers = dict(incoming)
    registers["eax"] = answer
    registers["ecx"] = ecx_out
    registers["edx"] = edx_out
    if mutation == "ecx_is_zero_at_exit":
        registers["ecx"] = 0
    elif mutation == "edx_is_cleared":
        registers["edx"] = 0
    elif mutation == "esi_is_cleared":
        registers["esi"] = 0
    elif mutation == "ebx_is_cleared":
        registers["ebx"] = 0
    elif mutation == "ebp_is_the_frame":
        registers["ebp"] = FRAME_EBP

    esp = ESP_AFTER_RET
    if mutation == "esp_is_the_entry":
        esp = ENTRY_ESP
    elif mutation == "esp_is_entry_plus_four":
        esp = ENTRY_ESP + 4

    below = bytearray(pattern(WINDOW, seed))
    if mutation != "ebp_save_missing":
        below[WIN_EBP_SAVE:WIN_EBP_SAVE + 4] = dword(incoming["ebp"])
    if packet is not None and mutation != "packet_not_written":
        off = WIN_BUFFER + 4 if mutation == "packet_at_plus_four" else WIN_BUFFER
        below[off:off + len(written)] = written
    if mutation != "tick_return_missing":
        below[WIN_TICK_RETURN:WIN_TICK_RETURN + 4] = dword(TICK_RETURN)
    if mutation != "buffer_word_missing":
        below[WIN_BUFFER_WORD:WIN_BUFFER_WORD + 4] = dword(BUFFER_AT)
    if mutation != "read_return_missing":
        below[WIN_READ_RETURN:WIN_READ_RETURN + 4] = dword(READ_RETURN)

    above = dword(emu.RET_MAGIC)
    if mutation == "above_arg_missing":
        above += pattern(WINDOW, seed)[4:8]
    else:
        above += dword(arg_of(seed))
    above += pattern(WINDOW, seed)[8:]

    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = bytes(GUARD_SIZE)

    globals_seen = (gtype, base, flag_after)
    if mutation == "tick_base_cleared":
        globals_seen = (gtype, 0, flag_after)

    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "below": bytes(below), "above": above, "guard": guard,
            "globals": globals_seen}


OBSERVABLES = ("calls", "registers", "esp", "below", "above", "guard", "globals")
BYTES = ("below", "above", "guard")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in BYTES:
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "registers":
        for name in REGISTERS:
            if got[name] != want[name]:
                return f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}"
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the entry with the three callees hooked, the
    GetTickCount slot taken over and the three globals seeded."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        want = bytes.fromhex(STOCK)
        if bytes(machine.read(FUNC, len(want))) != want:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.case = None
        machine.hook(PRE_CALL, self.on_pre, 0)
        machine.hook(PUMP, self.on_pump, 0)
        machine.hook(READ, self.on_read, 2)
        stand = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[stand] = ("GetTickCount", self.on_tick)
        machine.w32(TICK_IMPORT, stand)

    def on_pre(self, current):
        """The first call: no argument, its answer dropped by the entry."""
        self.calls.append(("4f6070", ()))
        return 0

    def on_pump(self, current):
        """The pump of the game types 0 and 1."""
        self.calls.append(("52cfe0", ()))
        return 0

    def on_read(self, current):
        """The packet read: the buffer and the size it is given, the case's
        packet written into the buffer and the length answered (-1 with no
        packet, the receiver cleaning the two words with its RET 8)."""
        self.calls.append(("52a8b0", (current.arg(0), current.arg(1))))
        packet = self.case[5]
        if packet is not None:
            current.mu.mem_write(current.arg(0), bytes(packet))
        return 0xFFFFFFFF if packet is None else len(packet)

    def on_tick(self, current):
        """GetTickCount: the case's tick, popping no stack word."""
        return (self.case[2], 0)

    def run(self, case):
        """(seed, game type, tick, tick base, flag, packet)."""
        self.case = case
        (seed, gtype, tick, base, flag, _) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.calls = []
        machine.w32(GAME_TYPE, gtype)
        machine.w32(TICK_BASE, base)
        machine.w32(CONNECT_FLAG, flag)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, dword(emu.RET_MAGIC) + pattern(WINDOW, seed)[4:])
        machine.call(FUNC, arg_of(seed), limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS))
        return {"calls": tuple(self.calls),
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "globals": (machine.r32(GAME_TYPE), machine.r32(TICK_BASE),
                            machine.r32(CONNECT_FLAG)),
                "eip": mu.reg_read(UC_X86_REG_EIP)}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:02x} "
                        f"gtype={case[1]} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{got['eip']:08x}")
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())