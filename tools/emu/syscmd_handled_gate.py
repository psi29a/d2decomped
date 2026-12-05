# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_0044c570 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python syscmd_handled_gate.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044c570

`FUN_0044c570` (`0x44c570..0x44c5b6`, 70 bytes, 24 instructions) takes one stack
argument - the record `P` at `[EBP + 0x8]`, the record whose `+0x18` is handled
and `+0x1c` the result (d2win-messages.md "The message record") - and reads its
code word:

    PUSH EBP ; MOV EBP,ESP ; PUSH ESI
    MOV ESI,[EBP + 0x8]           ; the record; the PUSH ESI above saved the
    MOV AX,word ptr [ESI + 0x8]   ; incoming ESI, not the record        ; the code word, its high half unread
    AND AX,0xfff0
    MOVZX EAX,AX
    CMP AX,0xf130 ; JZ 0x44c59d
    CMP AX,0xf100 ; JZ 0x44c59d
    CMP AX,0xf010 ; JNZ 0x44c5b1       ; the epilogue, nothing written
    CALL 0x004f5a30                    ; renderer_ready: no stack word, plain RET
    TEST EAX,EAX ; JZ 0x44c5b1
    0x44c59d: PUSH ESI                 ; the record
              MOV dword ptr [ESI + 0x18],0x1     ; handled
              MOV dword ptr [ESI + 0x1c],0x0     ; the result
              CALL 0x00420290                    ; break_cmd_add's thunk, RET 0x4
    0x44c5b1: POP ESI ; POP EBP ; RET 0x4

So the two dwords are stored and `FUN_00420290` runs only for a masked code of
0xf130 or 0xf100, or 0xf010 with `renderer_ready` answering nonzero (0x4f5a30,
`renderer_ready` in names.tsv); any other masked code ends at the epilogue with
nothing stored. `EAX` at the return is `FUN_00420290`'s answer on the stored path,
0 on the path `renderer_ready` refused, and the masked code on the other two.

Both callees are hooked: `0x4f5a30` with 0 stack words, `0x420290` with 1 (the
record its caller pushed, popped by `ret 0x4` at the end of `break_cmd_add`),
each answering a fresh per-case value. The observables of a case are the hook
events (which callee, the word it is entered with, the ESP and the return address
of its call site), the record block (`0x40` bytes with a guard on each side, of
which the code dword at `+0x8` was written before the call), a second block that
nothing may touch, `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EBP`, `ESP`,
`EIP == emu.RET_MAGIC` and the 0x60-byte stack region holding the `RET_MAGIC`
`emu.call` put there, the record word, the saved `EBP`, the pushed `ESI`, the
return addresses of the two call sites. The fixed cases put 13 code words (the
three compared ones, four of them one low bit off, and boundaries) against a
zero and a nonzero `renderer_ready` answer; `--mutation-check` plants one defect
at a time in the model.

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu
import structs

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44C570
READY = 0x4F5A30                # renderer_ready: no stack word, plain RET
BREAK = 0x420290                # the break_cmd_add thunk: its caller's word popped
BREAK_STACK = 1
CODE_FIELD = structs.FIELDS["storm_message"]["wparam"][0]     # the code dword of the record (structs.tsv)
HANDLED, RESULT = 0x18, 0x1C    # the two dwords the stored path writes
CODES = (0xF130, 0xF100, 0xF010)
MASK = 0xFFF0
SITE_READY, SITE_BREAK = 0x44C599, 0x44C5B1     # past their CALL
SLOTS = 8                              # dwords of the watched block
BLOCK = 4 * SLOTS
GUARD = 0x40                           # bytes on each side that nothing may touch
BELOW = 0x40                           # bytes of stack region watched under ESP
FRAME = 0x60                           # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8                # emu.call pushes RET_MAGIC and the record
ESP_AFTER_RET = ENTRY_ESP + 8          # RET 0x4 pops the return word and the record
OFF_RET, OFF_ARG = BELOW, BELOW + 4           # RET_MAGIC, the record word
OFF_EBP, OFF_ESI = BELOW - 4, BELOW - 8       # PUSH EBP, PUSH ESI (the record)
OFF_PUSH, OFF_BREAK = BELOW - 12, BELOW - 16  # the ready call's return word (or
                                              # PUSH ESI), then the break call's
HOOK_READY, HOOK_BREAK = -12, -16           # where the two hooks are entered
WORD = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))

class Rig:
    """One emulator; each case refills the two blocks, the record's code word and
    the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK + 2 * GUARD)
        self.other = self.machine.alloc(BLOCK + 2 * GUARD)
        self.record = self.block + GUARD
        self.machine.hook(READY, self.on_ready, 0)
        self.machine.hook(BREAK, self.on_break, BREAK_STACK)
        self.events = None
        self.answers = None

    def on_ready(self, machine):
        self.events.append(("ready", machine.mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP,
                            machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))))
        return self.answers[0]

    def on_break(self, machine):
        self.events.append(("break", machine.arg(0),
                            machine.mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP,
                            machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))))
        return self.answers[1]

    def run(self, case):
        """(record, code, high, ready, brk, esi, ebp, seed): set the record and
        the sentinels, call FUN_0044c570 and return what it did and left behind."""
        (_, code, high, ready, brk, esi_in, ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        record = self.block + GUARD
        self.events, self.answers = [], (ready, brk)
        for block in (self.block, self.other):
            machine.mu.mem_write(block, pattern(BLOCK + 2 * GUARD, seed & 0x7F))
        machine.view("storm_message", record).wparam = (high << 16) | code    # structs.tsv, by name
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(FUNC, record, regs={"esi": esi_in, "ebp": ebp_in},
                     limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "image": bytes(machine.read(self.block, BLOCK + 2 * GUARD)),
            "other": bytes(machine.read(self.other, BLOCK + 2 * GUARD)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def record_image(code, high, stored, seed, handled=1, result=0, dropped=()):
    """The record block as the call should leave it: the pattern with the code
    dword written before the call and, on the stored path, the two dwords."""
    data = bytearray(pattern(BLOCK + 2 * GUARD, seed & 0x7F))
    data[GUARD + CODE_FIELD:GUARD + CODE_FIELD + 4] = struct.pack(
        '<I', ((high << 16) | code) & WORD)
    if stored:
        for offset, value in ((GUARD + HANDLED, handled), (GUARD + RESULT, result)):
            if offset not in dropped:
                data[offset:offset + 4] = struct.pack('<I', value & WORD)
    return bytes(data)


def stack_writes(record, esi_in, ebp_in, ready_called, stored):
    """(offset, value) pairs the call leaves in the stack region, in order: the
    entry PUSH ESI saves the incoming ESI and the stored path pushes the record
    over the ready call's return word."""
    writes = [(OFF_RET, emu.RET_MAGIC), (OFF_ARG, record), (OFF_EBP, ebp_in),
              (OFF_ESI, esi_in)]
    if ready_called:
        writes.append((OFF_PUSH, SITE_READY))
    if stored:
        writes += [(OFF_PUSH, record), (OFF_BREAK, SITE_BREAK)]
    return writes


def frame_image(record, esi_in, ebp_in, ready_called, stored, seed):
    """The stack region as the call should leave it: the pre-call pattern with
    each word the call writes."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    for offset, value in stack_writes(record, esi_in, ebp_in, ready_called, stored):
        data[offset:offset + 4] = struct.pack('<I', value & WORD)
    return bytes(data)


def keep_pattern(image, offset, seed):
    """The image with one dword left at the pattern byte it was filled with."""
    data = bytearray(image)
    data[offset:offset + 4] = pattern(FRAME, (seed + 1) & 0x7F)[offset:offset + 4]
    return bytes(data)


def poke(image, offset):
    """The image with one zero byte written where the mutant claims a write."""
    data = bytearray(image)
    data[offset] = 0
    return bytes(data)


CODE_WORDS = (0xF130, 0xF100, 0xF010, 0xF131, 0xF12F, 0xF101, 0xF011, 0xF0FF,
              0x0000, 0xFFFF, 0x7FF0, 0x8000, 0xF030)


def fixed_cases(record):
    """(record, code, high, ready, brk, esi, ebp, seed): the 13 code words
    against a zero and a nonzero renderer_ready answer, so each of the three
    comparisons and the ready test run on both sides and the mask's low nibble is
    pinned."""
    return [(record, code, 0xBEEF if step else 0x1234, ready, 0x20000 + index,
             0x60000000 + index, 0x7FFE0000 + index, index)
            for index, code in enumerate(CODE_WORDS)
            for step, ready in enumerate((0, 0x00AB0000 + index))]


def random_case(rng, record):
    """One of the three compared codes four times in five (so the stored path is
    the common one), a ready answer nonzero four times in five, and a random
    record word."""
    code = rng.choice(CODES) if rng.randrange(5) else rng.choice(CODE_WORDS)
    ready = 0 if rng.randrange(5) == 0 else rng.getrandbits(32)
    return (record, rng.getrandbits(16) if rng.randrange(8) == 0 else code,
            rng.getrandbits(16), ready, rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0, WORD, 0x7FFE1234, rng.getrandbits(32)]), rng.getrandbits(8))


def model(case, mutation=None):
    """What FUN_0044c570 should do, from the disassembly and the case only."""
    (record, code, high, ready, brk, esi_in, ebp_in, seed) = case
    masked = code & MASK
    if mutation == "code_mask_dropped":
        masked = code
    elif mutation == "code_mask_wide":
        masked = code & 0xFFFF
    elif mutation == "code_mask_low_bit":
        masked = code & 0xFFF1
    compared = CODES
    if mutation == "code_one_dropped":
        compared = (0xF130, 0xF100)
    elif mutation == "code_sibling_added":
        compared = CODES + (0xF030,)
    gate = masked in compared
    if mutation == "code_test_inverted":
        gate = masked not in compared
    ready_called = masked == 0xF010
    if mutation == "ready_not_called":
        ready_called = False
    elif mutation == "ready_always_called":
        ready_called = True
    if ready_called and mutation == "ready_answer_ignored":
        stored = gate
    elif ready_called and mutation == "ready_test_inverted":
        stored = gate and ready == 0
    elif ready_called and mutation == "ready_test_low_bit":
        stored = gate and bool(ready & 1)
    else:
        stored = gate and (not ready_called or ready != 0)
    events = [("ready", HOOK_READY, SITE_READY)] if ready_called else []
    if stored:
        arg = {"break_arg_is_zero": 0, "break_arg_is_code": masked}.get(mutation, record)
        events.append(("break", arg, HOOK_BREAK, SITE_BREAK))
    handled, result, dropped = 1, 0, ()
    if mutation == "handled_store_dropped":
        dropped = (GUARD + HANDLED,)
    elif mutation == "result_store_dropped":
        dropped = (GUARD + RESULT,)
    elif mutation == "handled_is_zero":
        handled = 0
    elif mutation == "result_is_one":
        result = 1
    elif mutation == "fields_swapped":
        handled, result = 0, 1
    image = record_image(code, high, stored, seed, handled, result, dropped)
    if mutation == "block_guard_written":
        image = poke(image, GUARD // 2)
    elif mutation == "record_word_written":
        image = poke(image, GUARD + 0x20)
    other = pattern(BLOCK + 2 * GUARD, seed & 0x7F)
    if mutation == "other_block_written":
        other = poke(other, GUARD + 8)
    frame = frame_image(record, esi_in, ebp_in, ready_called, stored, seed)
    if mutation == "ebp_save_dropped":
        frame = keep_pattern(frame, OFF_EBP, seed)
    elif mutation == "esi_push_dropped":
        frame = keep_pattern(frame, OFF_ESI, seed)
    elif mutation == "arg_word_dropped":
        frame = keep_pattern(frame, OFF_ARG, seed)
    elif mutation == "call_word_dropped":
        frame = keep_pattern(frame, OFF_BREAK, seed)
    elif mutation == "ready_word_written":
        frame = frame_image(record, esi_in, ebp_in, True, stored, seed)
    elif mutation == "frame_word_written":
        frame = poke(frame, BELOW - 24)
    broken = stored and mutation != "break_not_called"
    if broken:
        eax = brk
    elif ready_called:
        eax = ready
    else:
        eax = masked
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_ready":
        eax = ready
    elif mutation == "eax_is_record":
        eax = record
    return {"events": events, "image": image, "other": other, "frame": frame,
            "eax": eax, "ebx": 0x1234 if mutation == "ebx_set" else 0,
            "ecx": 0, "edx": 0,
            "esi": 0 if mutation == "esi_not_restored" else esi_in,
            "ebp": 0 if mutation == "ebp_not_restored" else ebp_in,
            "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
            "eip": emu.RET_MAGIC}


MUTATIONS = ("code_mask_dropped", "code_mask_wide", "code_mask_low_bit",
             "code_one_dropped", "code_sibling_added", "code_test_inverted",
             "ready_not_called", "ready_always_called", "ready_answer_ignored",
             "ready_test_inverted", "ready_test_low_bit", "handled_store_dropped",
             "result_store_dropped", "handled_is_zero", "result_is_one",
             "fields_swapped", "break_not_called", "break_arg_is_zero",
             "break_arg_is_code", "eax_is_zero", "eax_is_ready", "eax_is_record",
             "block_guard_written", "record_word_written", "other_block_written",
             "ebp_save_dropped", "esi_push_dropped", "arg_word_dropped",
             "call_word_dropped", "ready_word_written", "frame_word_written",
             "ebx_set", "esi_not_restored", "ebp_not_restored", "esp_off_by_four")

OBSERVABLES = ("events", "image", "other", "frame", "eax", "ebx", "ecx",
               "edx", "esi", "ebp", "esp")


def describe(key, got, want):
    if key in ("image", "other", "frame"):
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
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.record)
    cases.extend(random_case(rng, rig.record)
                 for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)                      # what the ok line reports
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
    parser.add_argument("--count", type=int, default=1000)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} syscmd_handled_gate")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
