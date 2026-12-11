# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00610080 of game.exe 1.14d, a five-byte tail jump, against a model written
from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_records_free_thunk.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00610080

`FUN_00610080` (`0x610080..0x610085`, 5 bytes, `DumpBytes 0x610080 0x610085 0x5`,
2026-12-09):

    00610080  JMP 0x0060f950                  ; e9 cb f8 ff ff

The whole function is one `JMP`, so it reaches `0x60f950` with `ESP` where this
function took it, the caller's return address at `[ESP]` and its words above, and
no frame of its own: nothing is pushed, so the 0x20 bytes under the entry `ESP`
keep the bytes they came in with. `0x60f950` is the record-array unlinker this
oracle calls `stpl_records_free` in unnamed-frontier.md: `PUSH EBP; MOV EBP,ESP;
PUSH ECX; PUSH EBX; PUSH EDI`, then a loop over the `[EDI+4]` entries of the
`[EDI+8]` array at stride 0xC that unlinks the list node held at `entry+4`
through `FUN_0060ecb0` and the neighbouring nodes, and a closing
`CALL 0x00412650` on the array with the string at `0x7436ac`, `-2` and `0`. It
ends on `MOV ESP,EBP; POP EBP; RET` at `0x60f9cc`, a bare `RET` that pops only
the return word, so the callee cleans no word this function was given and the
hook takes 0 stack words. The one argument is `ECX`, the object.

XrefsTo (2026-12-09) finds one reference to `FUN_00610080`, the unwind table
entry at `0x6ca361`, and no call site. Its target `0x60f950` is called from
`FUN_00610550`, `FUN_00610780`, `FUN_006107b0` and `FUN_006107d0`.

The observables of a case: the hook event (the ESP the jump left, the return
address it carried, and `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP` as they
stand there), the 0x20-byte stack region under the entry ESP, the 4 bytes at the
entry ESP (`RET_MAGIC`), a heap buffer nothing may touch, `EAX`, `EBX`, `ECX`,
`EDX`, `ESI`, `EDI`, `EBP`, the ESP the callee's bare `RET` leaves and
`EIP == emu.RET_MAGIC`. The fixed cases move `ECX` over 0, 1 and both sign edges
and vary the answer, so a jump that dropped `ECX`, a frame that wrote under
`ESP`, a callee that answered something else or popped an extra word all differ.

`--mutation-check` plants one defect at a time in the model: the jump
(`tail_jump_not_taken`), `ECX` (`ecx_is_zero`, `ecx_is_one`), the answer
(`eax_is_zero`, `eax_is_return_word`), the registers and ESP (`ebp_cleared`,
`esi_not_kept`, `edx_is_zero`, `ebx_is_zero`, `edi_is_zero`, `esp_off_by_four`,
`esp_off_by_eight`), the stack (`return_word_missing`, `frame_word_written`) and
the heap sentinel (`heap_written`).

`d2d` has no counterpart of this thunk (not compared).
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

FUNC = 0x610080
NAME = "stpl_records_free_thunk"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("e9cbf8ffff")
TARGET = 0x60F950                # the record-array unlinker, bare RET at 0x60f9cf
TARGET_STACK = 0
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4               # emu.call pushes the return word and no arguments
ESP_AFTER_RET = SP_INIT               # the callee's bare RET over the return word only
BELOW, FRAME = 0x20, 0x20             # the watched stack region under the entry ESP
OFF_FRAME = 0x1C                      # the last word under the entry ESP
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with the tail target hooked; each case re-rolls the answer
    and refills the stack region and the sentinel."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(TARGET, self.on_target, TARGET_STACK)
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 0

    def on_target(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("tail", esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """(ecx, eax, ebx, edx, esi, edi, ebp, answer, seed): set the state, call
        the function, and return what it did and left behind."""
        (ecx_in, eax_in, ebx_in, edx_in, esi_in, edi_in, ebp_in,
         answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = answer, ()
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, seed & 0x7F))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """(ecx, eax, ebx, edx, esi, edi, ebp, answer, seed): ECX on 0, on 1, on each
    sign edge and on two mid values, each with a different answer, so a dropped
    or altered ECX differs."""
    edges = [0, 1, MASK, 0x80000000, 0x7FFFFFFF, 0x0060F950]
    return [(ecx, 0x0B000000 + index, 0x0C000000 + index, 0x20000000 + index,
             0x60000000 + index, 0x40000000 + index, 0x10000000 + index,
             0x50000000 + index * 16 + 3, index)
            for index, ecx in enumerate(edges)]


def random_case(rng):
    """A random ECX, one of them 0 or 1 once out of five times so the small
    values keep showing up, and an answer that differs from it."""
    ecx = rng.choice((0, 1)) if rng.randrange(5) == 0 else rng.getrandbits(32)
    return (ecx, rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0x7FFE1234, rng.getrandbits(32)]),
            0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def frame_image(seed, zero_word=False):
    """The stack under the entry ESP as the call should leave it: the pattern
    untouched, since the jump pushes nothing."""
    data = bytearray(pattern(FRAME, seed & 0x7F))
    if zero_word:
        data[OFF_FRAME:OFF_FRAME + 4] = dword(0)
    return bytes(data)


def stack_image(drop_return=False):
    """The word at the entry ESP as the call should leave it: the return address
    the caller pushed, which the callee pops."""
    return b"" if drop_return else dword(emu.RET_MAGIC)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the answer is an input of the model, never a value read back from the hook."""
    (ecx_in, eax_in, ebx_in, edx_in, esi_in, edi_in, ebp_in, answer,
     seed) = case
    called = mutation != "tail_jump_not_taken"
    ecx = ecx_in
    if mutation == "ecx_is_zero":
        ecx = 0
    elif mutation == "ecx_is_one":
        ecx = 1
    events = []
    if called:
        events.append(("tail", 0, emu.RET_MAGIC, eax_in, ebx_in, ecx, edx_in,
                       esi_in, edi_in, ebp_in))
    eax = emu.RET_MAGIC if mutation == "eax_is_return_word" else (answer if called else eax_in)
    if mutation == "eax_is_zero":
        eax = 0
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8
    return {
        "events": tuple(events),
        "frame": frame_image(seed, zero_word=mutation == "frame_word_written"),
        "stack": stack_image(drop_return=mutation == "return_word_missing"),
        "scratch": scratch,
        "eax": eax,
        "ebx": 0 if mutation == "ebx_is_zero" else ebx_in,
        "ecx": ecx,
        "edx": 0 if mutation == "edx_is_zero" else edx_in,
        "esi": 0x7A061C if mutation == "esi_not_kept" else esi_in,
        "edi": 0 if mutation == "edi_is_zero" else edi_in,
        "ebp": 0 if mutation == "ebp_cleared" else ebp_in,
        "esp": esp,
    }


OBSERVABLES = ("events", "frame", "stack", "scratch", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("tail_jump_not_taken", "ecx_is_zero", "ecx_is_one", "eax_is_zero",
             "eax_is_return_word", "ebp_cleared", "esi_not_kept", "edx_is_zero",
             "ebx_is_zero", "edi_is_zero", "esp_off_by_four", "esp_off_by_eight",
             "return_word_missing", "frame_word_written", "heap_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "stack", "scratch"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()