# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_00452090 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python clear_messages_handler.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00452090

`FUN_00452090` (`0x452090..0x4520b3`, 35 bytes, 10 instructions) takes one stack
argument - the record `P` at `[EBP + 0x8]`, the record whose `+0x18` is handled
and `+0x1c` the result (d2win-messages.md "The message record") - and has no test:

    PUSH EBP ; MOV EBP,ESP
    CALL 0x004a01e0                    ; the chat lines' time out (controls.md:172)
    MOV EAX,[EBP + 0x8]
    PUSH EAX                           ; the record
    MOV dword ptr [EAX + 0x18],0x1     ; handled
    MOV dword ptr [EAX + 0x1c],0x0     ; the result
    CALL 0x00420290                    ; break_cmd_add's thunk, RET 0x4
    POP EBP ; RET 0x4

So both calls run on each entry, in that order, and the two dwords are stored
whatever they held before; `EAX` at the return is `FUN_00420290`'s answer. There
is no `PUSH ESI`, so `ESI` keeps its incoming value and only `EBP` is restored.

Both callees are hooked: `0x4a01e0` takes no stack word and pops nothing (a plain
`RET`), `0x420290` pops the record its caller pushed (`ret 0x4` at the end of
`break_cmd_add`), so its hook is entered with 1 stack word; each answers a fresh
per-case value. The observables of a case are the hook events (which callee, the
word it is entered with, the ESP and the return address of its call site), the
record block (`0x40` bytes with a guard on each side, its `+0x18` and `+0x1c`
dwords preset by the case), a second block that nothing may touch, `EAX`, `EBX`,
`ECX`, `EDX`, `ESI`, `EBP`, `ESP`, `EIP == emu.RET_MAGIC` and the 0x60-byte stack
region holding the `RET_MAGIC` `emu.call` put there, the record word, the saved
`EBP`, the pushed record and the return addresses of the two call sites. The
fixed cases put the two dwords at (pattern, 0, 1, 0x80000000) and (0x7fffffff,
0x80000000) before the call, so the stores overwrite what was there;
`--mutation-check` plants one defect at a time in the model.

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
FUNC = 0x452090
CLEAR = 0x4A01E0                # the chat lines' time out: no stack word, plain RET
BREAK = 0x420290                # the break_cmd_add thunk: its caller's word popped
BREAK_STACK = 1
HANDLED = structs.FIELDS["storm_message"]["handled"][0]    # the two dwords the handler
RESULT = structs.FIELDS["storm_message"]["result"][0]        # writes (structs.tsv)
HANDLED_SIBLING, RESULT_SIBLING = 0x14, 0x20     # neighbours for a mutant
SITE_CLEAR, SITE_BREAK = 0x452098, 0x4520AF     # past their CALL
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
OFF_EBP, OFF_PUSH = BELOW - 4, BELOW - 8      # PUSH EBP, the record the call pushes
OFF_CLEAR, OFF_BREAK = BELOW - 8, BELOW - 12  # the clear call's return word, then
                                              # the record over it, then the break site
HOOK_CLEAR, HOOK_BREAK = -8, -12           # where the two hooks are entered
WORD = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))

class Rig:
    """One emulator; each case refills the two blocks, the record's two dwords
    and the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK + 2 * GUARD)
        self.other = self.machine.alloc(BLOCK + 2 * GUARD)
        self.record = self.block + GUARD
        self.machine.hook(CLEAR, self.on_clear, 0)
        self.machine.hook(BREAK, self.on_break, BREAK_STACK)
        self.events = None
        self.answers = None

    def on_clear(self, machine):
        self.events.append(("clear", machine.mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP,
                            machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))))
        return self.answers[0]

    def on_break(self, machine):
        self.events.append(("break", machine.arg(0),
                            machine.mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP,
                            machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))))
        return self.answers[1]

    def run(self, case):
        """(record, handled, result, clear, brk, esi, ebp, seed): set the record
        and the sentinels, call FUN_00452090 and return what it did and left."""
        (_, handled_in, result_in, clear, brk, esi_in, ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.answers = [], (clear, brk)
        for block in (self.block, self.other):
            machine.mu.mem_write(block, pattern(BLOCK + 2 * GUARD, seed & 0x7F))
        message = machine.view("storm_message", self.record)    # structs.tsv, by name
        message.handled, message.result = handled_in, result_in
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(FUNC, self.record, regs={"esi": esi_in, "ebp": ebp_in},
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


def record_image(handled, result, seed, dropped=()):
    """The record block as the call should leave it: the pattern with the two
    dwords the handler stores."""
    data = bytearray(pattern(BLOCK + 2 * GUARD, seed & 0x7F))
    for offset, value in ((GUARD + HANDLED, handled), (GUARD + RESULT, result)):
        if offset not in dropped:
            data[offset:offset + 4] = struct.pack('<I', value & WORD)
    return bytes(data)


def stack_writes(record, ebp_in):
    """(offset, value) pairs the call leaves in the stack region, in order: the
    clear call's return word and then the pushed record take the same word."""
    return [(OFF_RET, emu.RET_MAGIC), (OFF_ARG, record), (OFF_EBP, ebp_in),
            (OFF_CLEAR, SITE_CLEAR), (OFF_PUSH, record), (OFF_BREAK, SITE_BREAK)]


def frame_image(record, ebp_in, seed, drop=()):
    """The stack region as the call should leave it: the pre-call pattern with
    each word the call writes."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    for offset, value in stack_writes(record, ebp_in):
        if offset not in drop:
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


PRESETS = ((0x11111111, 0x22222222), (0, 0), (1, 0), (0, 1), (1, 1),
           (0x7FFFFFFF, 0x80000000), (WORD, 0), (0, WORD))


def fixed_cases(record):
    """(record, handled, result, clear, brk, esi, ebp, seed): the two dwords the
    handler stores preset to eight values, both boundaries on each side, so the
    stores overwrite what was there and the pattern around them is watched."""
    return [(record, handled, result, 0x30000 + index, 0x40000 + index,
             0x60000000 + index, 0x7FFE0000 + index, index)
            for index, (handled, result) in enumerate(PRESETS)]


def random_case(rng, record):
    """Random answers, incoming ESI/EBP and a pair of dwords that is 0 or has its
    top bit set once in four, so the stores always overwrite something."""
    handled = rng.choice([0, 1, 0x80000000, WORD]) if rng.randrange(4) == 0 \
        else rng.getrandbits(32)
    result = rng.choice([0, 1, 0x80000000, WORD]) if rng.randrange(4) == 0 \
        else rng.getrandbits(32)
    return (record, handled, result, rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice([0, WORD, 0x7FFE1234, rng.getrandbits(32)]), rng.getrandbits(8))


def model(case, mutation=None):
    """What FUN_00452090 should do, from the disassembly and the case only."""
    (record, handled_in, result_in, clear, brk, esi_in, ebp_in, seed) = case
    clear_called = mutation != "clear_not_called"
    broken = mutation != "break_not_called"
    events = ([("clear", HOOK_CLEAR, SITE_CLEAR)] if clear_called else [])
    arg = {"break_arg_is_zero": 0, "break_arg_is_sibling": record + 4}.get(mutation, record)
    if broken:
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
    elif mutation == "handled_is_incoming":
        handled = handled_in
    elif mutation == "result_is_incoming":
        result = result_in
    image = record_image(handled, result, seed, dropped)
    if mutation == "block_guard_written":
        image = poke(image, GUARD // 2)
    elif mutation == "record_word_written":
        image = poke(image, GUARD + HANDLED_SIBLING)
    other = pattern(BLOCK + 2 * GUARD, seed & 0x7F)
    if mutation == "other_block_written":
        other = poke(other, GUARD + 8)
    frame = frame_image(record, ebp_in, seed)
    if mutation == "ebp_save_dropped":
        frame = keep_pattern(frame, OFF_EBP, seed)
    elif mutation == "push_word_dropped":
        frame = keep_pattern(frame, OFF_PUSH, seed)
    elif mutation == "clear_word_written":
        frame = frame_image(record, ebp_in, seed, drop=(OFF_PUSH,))
    elif mutation == "call_word_dropped":
        frame = keep_pattern(frame, OFF_BREAK, seed)
    elif mutation == "arg_word_dropped":
        frame = keep_pattern(frame, OFF_ARG, seed)
    elif mutation == "frame_word_written":
        frame = poke(frame, BELOW - 16)
    if broken:
        eax = brk
    elif clear_called:
        eax = clear
    else:
        eax = 0
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_clear":
        eax = clear
    elif mutation == "eax_is_record":
        eax = record
    return {"events": events, "image": image, "other": other, "frame": frame,
            "eax": eax, "ebx": 0x1234 if mutation == "ebx_set" else 0,
            "ecx": 0, "edx": 0,
            "esi": 0 if mutation == "esi_cleared" else esi_in,
            "ebp": 0 if mutation == "ebp_not_restored" else ebp_in,
            "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
            "eip": emu.RET_MAGIC}


MUTATIONS = ("clear_not_called", "break_not_called", "break_arg_is_zero",
             "break_arg_is_sibling", "handled_store_dropped",
             "result_store_dropped", "handled_is_zero", "result_is_one",
             "fields_swapped", "handled_is_incoming", "result_is_incoming",
             "eax_is_zero",
             "eax_is_clear", "eax_is_record", "block_guard_written",
             "record_word_written", "other_block_written", "ebp_save_dropped",
             "push_word_dropped", "clear_word_written", "call_word_dropped",
             "arg_word_dropped", "frame_word_written", "ebx_set", "esi_cleared",
             "ebp_not_restored", "esp_off_by_four")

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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} clear_messages_handler")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
