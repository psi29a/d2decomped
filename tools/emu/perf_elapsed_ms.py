# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f6130 (the frame pacing clock, elapsed milliseconds as a double) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python perf_elapsed_ms.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f6130

The answer leaves in ST(0): on the first call (bit 0 of DAT_007c9358 clear) the
QueryPerformanceCounter import at 0x6cc25c is called with 0x7c9350 to set the
baseline and the flag bit is written; QueryPerformanceCounter then runs again
with a local, and the signed 64-bit difference (SUB then SBB over the halves)
divides by the QueryPerformanceFrequency at 0x6cc254 scaled by the double
1000.0 at 0x6db9d0 — milliseconds, video-drivers.md "Frame pacing". Both
imports pop their own word. ui_client_helpers.py replaces the first bytes with
a scripted fld and claims no conversion of its own; perf_frequency_float.py
verifies the sibling FUN_004f6110 only, so here both imports are hooked to
write this case's own qwords and ST(0) is drained with FSTP. The cases keep
every value under 2^53 where the float is exact, so the model's doubles match
the x87 chain bit for bit: elapsed / (freq / 1000.0) with freq = 1000 *
elapsed / R and R a power of two, which makes each step exact.

Mutants, each on the model side only: the baseline event expected missing; the
baseline call expected even when the flag is set; its pointer expected to be a
local; the flag expected left untouched; the halves subtracted without the
carry; the difference expected unsigned or reversed; 100 expected for 1000.0;
the elapsed float expected as the answer. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F6130
NAME = "perf_elapsed_ms"
QPC_IMPORT = 0x006CC25C               # the QueryPerformanceCounter slot, called through ESI
QPF_IMPORT = 0x006CC254               # the QueryPerformanceFrequency slot
BASE_GLOBAL = 0x007C9350              # the baseline qword
FLAG_GLOBAL = 0x007C9358              # bit 0: the baseline is set
SNIPPET = emu.STUB + 0x8000           # free stub room: FSTP qword ptr [buffer]
M64 = 0xFFFFFFFFFFFFFFFF
M32 = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # no stack word: the bare RET pops it alone
ESP_AFTER_RET = ENTRY_ESP + 4
NOW_LOCAL = ENTRY_ESP - 12            # [EBP - 8], where the second counter lands
FREQ_LOCAL = ENTRY_ESP - 0x14         # [EBP - 0x10], where the frequency lands
CALL_LIMIT = 2000
INCOMING = {"eax": 0x1A000000, "ebx": 0x2B000000, "ecx": 0x3C000000, "edx": 0x4D000000,
            "esi": 0x5E000000, "edi": 0x6F000000, "ebp": 0x7FFE0000}
PRESERVED = ("ebx", "esi", "edi", "ebp")


def s32(value):
    value &= M32
    return value - (1 << 32) if value >> 31 else value


def s64(value):
    value &= M64
    return value - (1 << 64) if value >> 63 else value


def fixed_cases():
    """(flag, base, elapsed, freq): fresh with a clean quotient; the flag set already;
    a borrow across the halves; a negative difference; a zero one."""
    freq_a = 10_000_000
    base_b = 0x3_FFFFFFE0
    elapsed_c = s64((0x4_0000_0004 - base_b))          # the low half borrows, the high carries
    freq_c = (1000 * elapsed_c) // 2
    base_d = 0x4_0000_0032
    elapsed_d = s64(0x3_0000_003C - base_d)            # now below the baseline
    freq_d = (1000 * elapsed_d) // -2
    return [
        (0, 123456789, 40000, freq_a),                 # first call: 4 ms at a 10 MHz clock
        (1, 5, 10000, freq_a),                         # flag set: no baseline call, 1 ms
        (1, base_b, elapsed_c, freq_c),                # borrow through SBB
        (1, base_d, elapsed_d, freq_d),                # a negative difference
        (1, 77, 0, -3_456_000),                        # zero elapsed
    ]


def random_case(rng):
    """(flag, base, elapsed, freq): |elapsed| under 2^42 so every float is exact, R a power of two."""
    flag = rng.choice((0, 1))
    elapsed = rng.randrange(-(1 << 42), 1 << 42) if rng.random() < 0.9 else 0
    if elapsed:
        quotient = rng.choice((2, 4, 8, -2, -4, -8))
        freq = (1000 * elapsed) // quotient            # exact: 1000 is divisible by 8
    else:
        freq = rng.choice((10_000_000, -3_456_000))
    base = rng.randrange(-(1 << 50), 1 << 50)
    return (flag, base, elapsed, freq)


def model(case, mutation=None):
    """(events, flag_after, ecx, edx, eax, st0) from the inputs only."""
    (flag_in, base, elapsed, freq) = case
    qpc_queue = ([s64(base)] if flag_in == 0 else []) + [s64(base + elapsed)]
    now = s64(base + elapsed)
    pointers = [("qpc", NOW_LOCAL)] * len(qpc_queue)
    if flag_in == 0:
        if mutation != "init_pointer_is_the_local":    # the baseline call takes the global's address
            pointers[0] = ("qpc", BASE_GLOBAL)
        if mutation == "init_event_missing":
            pointers.pop(0)
    elif mutation == "init_runs_when_flag_set":
        pointers.insert(0, ("qpc", BASE_GLOBAL))
    pointers.append(("qpf", FREQ_LOCAL))

    if mutation == "base_now_swapped":
        value = -elapsed
    elif mutation == "unsigned_elapsed":
        value = (base + elapsed) & M64                 # no sign extension
    elif mutation == "borrow_ignored":
        low = ((now & M32) - (base & M32)) & M32       # the halves subtracted without the carry
        high = (((now >> 32) & M32) - ((base >> 32) & M32)) & M32
        value = s64(low | (high << 32))
    else:
        value = elapsed
    divisor = 100.0 if mutation == "thousand_wrong" else 1000.0
    result = float(value) / (float(freq) / divisor)
    if mutation == "st0_is_elapsed":
        result = float(value)
    flag_after = flag_in & M32 | 1
    if mutation == "flag_stays_zero":
        flag_after = flag_in & M32
    return {"events": tuple(pointers), "flag_after": flag_after,
            "ecx": (base & M32), "edx": ((base >> 32) & M32), "st0": struct.pack("<d", result)}


MUTATIONS = ("init_event_missing", "init_runs_when_flag_set", "init_pointer_is_the_local",
             "flag_stays_zero", "base_now_swapped", "unsigned_elapsed", "borrow_ignored",
             "thousand_wrong", "st0_is_elapsed")


class Rig:
    """One emulator; the two imports answer with this case's own qwords."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = []
        self.queue = []
        self.qpf_answer = 0
        self.buffer = machine.alloc(8)
        machine.mu.mem_write(SNIPPET, bytes.fromhex("dd1d") + struct.pack("<I", self.buffer) + b"\xf4")
        for at in (QPC_IMPORT, QPF_IMPORT):
            slot = machine.r32(at)
            machine.slots[slot] = ("perf_import", self.on_import)

    def on_import(self, _unused):
        """Answer the import: write the next scripted qword where asked, and pop its word."""
        mu = self.machine.mu
        pointer = self.machine.r32(mu.reg_read(UC_X86_REG_ESP) + 4)
        self.calls += 1
        kind = "qpc" if self.calls <= self.n_qpc else "qpf"
        self.events.append((kind, pointer))
        value = self.queue.pop(0) if self.queue else self.qpf_answer
        self.machine.w32(pointer, value & M32)
        self.machine.w32(pointer + 4, (value >> 32) & M32)
        return 0, 1

    def run(self, case):
        """Run the block once, drain ST(0), and read back every observable."""
        machine = self.machine
        mu = machine.mu
        (flag_in, base, elapsed, freq) = case
        self.events = []
        self.n_qpc = (1 if flag_in == 0 else 0) + 1    # the baseline call, then the "now" call
        self.calls = 0
        self.queue = ([s64(base)] if flag_in == 0 else []) + [s64(base + elapsed), freq]
        self.qpf_answer = 0x5A5A0000 + (elapsed & M32)
        machine.w32(BASE_GLOBAL, base & M32)
        machine.w32(BASE_GLOBAL + 4, (base >> 32) & M32)
        machine.w32(FLAG_GLOBAL, flag_in)
        mu.mem_write(self.buffer, b"\x00" * 8)
        machine.call(FUNC, limit=CALL_LIMIT, regs=dict(INCOMING))
        stopped = mu.reg_read(UC_X86_REG_EIP)          # before the drain snippet moves it
        esp_at_return = mu.reg_read(UC_X86_REG_ESP)
        result = {"events": tuple(self.events), "flag_after": machine.r32(FLAG_GLOBAL)}
        result["ecx"] = mu.reg_read(_reg("ECX"))
        result["edx"] = mu.reg_read(_reg("EDX"))
        for name in PRESERVED:
            if mu.reg_read(_reg(name.upper())) != INCOMING[name]:
                result[name] = mu.reg_read(_reg(name.upper()))
        mu.emu_start(SNIPPET, SNIPPET + 7, count=10)
        result["st0"] = bytes(mu.mem_read(self.buffer, 8))
        result["eip"] = stopped
        result["esp"] = esp_at_return
        return result


def _reg(name):
    from unicorn import x86_const
    return getattr(x86_const, "UC_X86_REG_" + name.upper())


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x}, want {ESP_AFTER_RET:08x}"
        for key in ("events", "flag_after", "ecx", "edx", "st0"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{seed:04x} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        for name in PRESERVED:
            if got.get(name) is not None:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{seed:04x} register {name}: "
                        f"got={got[name]:#08x}, want it preserved at {INCOMING[name]:#08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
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
        print("mutants ok")


if __name__ == "__main__":
    main()